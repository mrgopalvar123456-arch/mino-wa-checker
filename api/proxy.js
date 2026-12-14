function parseCookies(cookieHeader = "") {
  const out = {};
  for (const part of cookieHeader.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    const v = part.slice(idx + 1).trim();
    if (k) {
      try {
        out[k] = decodeURIComponent(v);
      } catch {
        out[k] = v;
      }
    }
  }
  return out;
}

function normalizeBaseUrl(raw) {
  if (!raw || typeof raw !== "string") return "";
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (!/^https?:\/\/[a-zA-Z0-9.-]+(:\d+)?(\/.*)?$/i.test(trimmed)) return "";
  return trimmed;
}

function jsonResp(obj, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      ...extraHeaders,
    },
  });
}

export default {
  async fetch(request) {
    const reqUrl = new URL(request.url);
    const rawPath = (reqUrl.searchParams.get("__path") || "").replace(/^\/+/, "");
    reqUrl.searchParams.delete("__path");

    const cookies = parseCookies(request.headers.get("cookie") || "");
    const envBase = normalizeBaseUrl(process.env.BACKEND_URL || "");
    const cookieBase = normalizeBaseUrl(cookies.mino_engine_url || "");
    const activeBase = cookieBase || envBase;
    const isHttps = reqUrl.protocol === "https:" || request.headers.get("x-forwarded-proto") === "https";

    if (rawPath === "_vercel/engine-status") {
      return jsonResp({
        ok: true,
        configured: Boolean(activeBase),
        mode: cookieBase ? "cookie" : (envBase ? "env" : "none"),
        engine_url: cookieBase || "",
      });
    }

    if (rawPath === "_vercel/set-engine" && request.method === "POST") {
      let body = {};
      try {
        body = await request.json();
      } catch {
        return jsonResp({ ok: false, error: "Invalid JSON payload." }, 400);
      }

      const candidate = normalizeBaseUrl(body.url || "");
      if (!candidate) {
        return jsonResp({ ok: false, error: "Please enter a valid http:// or https:// Engine URL." }, 400);
      }

      try {
        const probe = await fetch(`${candidate}/api/auth/init-login`, {
          method: "GET",
          headers: { accept: "application/json" },
          signal: AbortSignal.timeout(10000),
        });
        if (!probe.ok) {
          return jsonResp({ ok: false, error: `Engine responded with HTTP ${probe.status}.` }, 502);
        }
        const probeData = await probe.json().catch(() => null);
        if (!probeData || !probeData.ok) {
          return jsonResp({ ok: false, error: "Target URL is not a valid MINO Engine server." }, 502);
        }
      } catch (err) {
        return jsonResp({ ok: false, error: `Cannot reach Engine Node: ${err?.message || "Connection failed"}` }, 502);
      }

      const secFlag = isHttps ? "; Secure" : "";
      return jsonResp(
        { ok: true, engine_url: candidate },
        200,
        {
          "set-cookie": `mino_engine_url=${encodeURIComponent(candidate)}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax${secFlag}`,
        }
      );
    }

    if (rawPath === "_vercel/clear-engine" && request.method === "POST") {
      const secFlag = isHttps ? "; Secure" : "";
      return jsonResp(
        { ok: true },
        200,
        {
          "set-cookie": `mino_engine_url=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax${secFlag}`,
        }
      );
    }

    if (!activeBase) {
      return jsonResp(
        {
          ok: false,
          setup_required: true,
          error: "Engine Node is not connected yet. Connect your Backend URL or set BACKEND_URL in Vercel.",
        },
        503
      );
    }

    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-headers": "Content-Type, Authorization, X-API-Key",
          "access-control-allow-methods": "GET, POST, OPTIONS",
        },
      });
    }

    const targetUrl = `${activeBase}/api/${rawPath}${reqUrl.search}`;

    const fwdHeaders = new Headers();
    for (const [k, v] of request.headers.entries()) {
      const lk = k.toLowerCase();
      if (["host", "connection", "content-length", "transfer-encoding", "keep-alive", "upgrade", "accept-encoding", "x-forwarded-host"].includes(lk)) {
        continue;
      }
      fwdHeaders.set(k, v);
    }

    const clientIp =
      request.headers.get("x-real-ip") ||
      (request.headers.get("x-forwarded-for") || "").split(",")[0].trim();
    if (clientIp) {
      fwdHeaders.set("x-forwarded-for", clientIp);
      fwdHeaders.set("x-real-ip", clientIp);
    }

    const hasBody = !["GET", "HEAD"].includes(request.method.toUpperCase());
    const fetchOpts = {
      method: request.method,
      headers: fwdHeaders,
      redirect: "manual",
    };

    if (rawPath !== "stream") {
      fetchOpts.signal = AbortSignal.timeout(55000);
    }

    if (hasBody) {
      try {
        const buf = await request.arrayBuffer();
        if (buf.byteLength > 0) {
          fetchOpts.body = buf;
        }
      } catch {}
    }

    let upstream;
    try {
      upstream = await fetch(targetUrl, fetchOpts);
    } catch (err) {
      return jsonResp(
        {
          ok: false,
          engine_unreachable: true,
          error: `Backend unreachable (${err?.message || "timeout"}). Check if backend/main.py is running.`,
        },
        502
      );
    }

    const respHeaders = new Headers();
    for (const [k, v] of upstream.headers.entries()) {
      const lk = k.toLowerCase();
      if (["content-encoding", "content-length", "transfer-encoding", "connection", "set-cookie"].includes(lk)) continue;
      respHeaders.set(k, v);
    }

    const setCookies = typeof upstream.headers.getSetCookie === "function"
      ? upstream.headers.getSetCookie()
      : (upstream.headers.get("set-cookie") ? [upstream.headers.get("set-cookie")] : []);

    for (const rawCookie of setCookies) {
      let cleaned = rawCookie.replace(/;\s*Domain=[^;]+/gi, "");
      if (isHttps && !/;\s*Secure/i.test(cleaned)) {
        cleaned += "; Secure";
      }
      respHeaders.append("set-cookie", cleaned);
    }

    return new Response(upstream.body, {
      status: upstream.status,
      headers: respHeaders,
    });
  },
};
