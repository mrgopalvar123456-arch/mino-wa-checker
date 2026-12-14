import importlib
import os
import platform
import shutil
import subprocess
import sys


# ==================== 1. AUTO-INSTALL PYTHON PACKAGES ====================
def auto_install_python_packages():
    required = [("flask", "flask>=3.0.0"), ("segno", "segno>=1.6.0")]
    missing = []
    for mod_name, pkg_spec in required:
        try:
            __import__(mod_name)
        except ImportError:
            missing.append(pkg_spec)

    if not missing:
        return

    print(f"[*] Installing missing Python packages: {', '.join(missing)} ...")
    try:
        import pip  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "ensurepip", "--upgrade"], check=False)
        if shutil.which("apt-get") and getattr(os, "geteuid", lambda: 1)() == 0:
            subprocess.run(["apt-get", "update", "-y"], check=False)
            subprocess.run(["apt-get", "install", "-y", "python3-pip"], check=False)

    cmds = [
        [sys.executable, "-m", "pip", "install", "--no-input", *missing],
        [sys.executable, "-m", "pip", "install", "--no-input", "--break-system-packages", *missing],
        [sys.executable, "-m", "pip", "install", "--no-input", "--user", *missing],
    ]
    for cmd in cmds:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            importlib.invalidate_caches()
            print("[+] Python requirements installed successfully!")
            return

    raise RuntimeError("Auto-install failed. Please run: pip install flask segno")


auto_install_python_packages()
# =========================================================================

import base64
import csv
import hashlib
import html as html_mod
import io
import json
import re
import secrets
import sqlite3
import tarfile
import threading
import time
import types
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

os.environ.setdefault("GODEBUG", "netdns=cgo")

try:
    import magic  # noqa: F401
except Exception:
    class _DummyMagic:
        def __init__(self, *args, **kwargs):
            pass

        def from_buffer(self, *args, **kwargs):
            return "application/octet-stream"

        def from_file(self, *args, **kwargs):
            return "application/octet-stream"

    _m = types.ModuleType("magic")
    _m.Magic = _DummyMagic
    _m.from_buffer = lambda *a, **kw: "application/octet-stream"
    _m.from_file = lambda *a, **kw: "application/octet-stream"
    sys.modules["magic"] = _m

import segno
from flask import Flask, Response, jsonify, make_response, request

# ==================== CORE CONFIG & ADMIN ====================
ADMIN_TG_ID = os.environ.get("ADMIN_TG_ID", "7940416120")
TG_BOT_TOKEN = os.environ.get(
    "TG_BOT_TOKEN",
    "9293811704:AAGYIsW-8YYJsIoQOattafyAh-U79FFTF9E",
)
SERVER_PORT = int(os.environ.get("PORT", "5000"))
# Default disabled so backend runs cleanly without Cloudflare Tunnel
ENABLE_TUNNEL = os.environ.get("ENABLE_TUNNEL", "0") == "1"

DEFAULT_SETTINGS = {
    "site_name": "MINO WhatsApp Number Checker",
    "hero_subtitle": "Private Telegram-verified workspace for fast WhatsApp availability checks and REST API automation.",
    "dev_tg": "@NETBOLDNETMAIR0",
    "footer_text": "©2026 ALL RIGHTS RESERVED BY MINO",
    "maintenance_mode": "0",
    "allow_registration": "1",
}

E = {
    "shield": ("5197288647275071607", "🛡️"),
    "user": ("5325971446625758812", "👤"),
    "id_badge": ("5334890573281114250", "🆔"),
    "key": ("6235270479079281272", "🔑"),
    "arrow_green": ("6305547117683283307", "↪️"),
    "alarm": ("5215394081911351762", "⏰"),
    "warn": ("6206174450765796040", "⚠️"),
    "tools": ("6021401276904905698", "🛠️"),
    "inbox": ("5443127283898405358", "📥"),
    "outbox": ("5445355530111437729", "📤"),
    "edit": ("5197269100878907942", "✍️"),
    "map": ("5330320040883411678", "🗺️"),
    "chat": ("5303138782004924588", "💬"),
    "receipt": ("5444856076954520455", "🧾"),
    "globe": ("5224450179368767019", "🌎"),
    "directory": ("5332724926216428039", "📇"),
    "timer": ("5382194935057372936", "⏱️"),
    "chart_down": ("5429518319243775957", "📉"),
    "up_right": ("5429651785352501917", "↗️"),
    "laptop": ("5193177581888755275", "💻"),
    "chart": ("5190806721286657692", "📊"),
    "swap": ("5271837459783638319", "↔️"),
    "scope": ("5379999674193172777", "🔭"),
    "rocket": ("5195033767969839232", "🚀"),
    "heart": ("5267102644886853973", "❤️"),
    "tag": ("5240228673738527951", "🏷️"),
    "bulb": ("5262844652964303985", "💡"),
}


def ce(name: str) -> str:
    eid, fb = E[name]
    return f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>'


def btn(text: str, callback_data: str | None = None, url: str | None = None, style: str | None = None, emoji: str | None = None) -> dict:
    b: dict = {"text": text}
    if callback_data is not None:
        b["callback_data"] = callback_data
    if url is not None:
        b["url"] = url
    if style in ("primary", "success", "danger"):
        b["style"] = style
    if emoji and emoji in E:
        b["icon_custom_emoji_id"] = E[emoji][0]
    return b


def rbtn(text: str, style: str | None = None, emoji: str | None = None) -> dict:
    b: dict = {"text": text}
    if style in ("primary", "success", "danger"):
        b["style"] = style
    if emoji and emoji in E:
        b["icon_custom_emoji_id"] = E[emoji][0]
    return b


DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.expanduser("~"), "mino_wa_platform"))
BIN_DIR = os.path.join(DATA_DIR, "bin")
NODE_DIR = os.path.join(DATA_DIR, "node")
SESSIONS_DIR = os.path.join(DATA_DIR, "sessions")
ENGINE_DIR = os.path.join(DATA_DIR, "wa_engine")
PLATFORM_DB = os.path.join(DATA_DIR, "mino_platform.db")
for _d in (DATA_DIR, BIN_DIR, NODE_DIR, SESSIONS_DIR, ENGINE_DIR):
    os.makedirs(_d, exist_ok=True)

os.environ["PATH"] = f"{BIN_DIR}{os.pathsep}{os.path.join(NODE_DIR, 'bin')}{os.pathsep}" + os.environ.get("PATH", "")


def load_frontend_html() -> str:
    base = os.path.dirname(os.path.abspath(__file__))
    for p in (
        os.path.join(base, "..", "public", "index.html"),
        os.path.join(base, "public", "index.html"),
        os.path.join(base, "index.html"),
    ):
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                return f.read()
    return "<!doctype html><html><body><h2>MINO Engine Online</h2><p>Place public/index.html or host on Vercel.</p></body></html>"


# ==================== 2. AUTO-INSTALL NODE.JS & CLOUDFLARED ====================
def _download_file(url: str, dest: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)


def is_termux() -> bool:
    return "com.termux" in os.environ.get("PREFIX", "")


def find_cloudflared() -> str | None:
    exe = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    for candidate in (shutil.which("cloudflared"), os.path.join(BIN_DIR, exe), "/usr/local/bin/cloudflared", "/usr/bin/cloudflared"):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def ensure_cloudflared() -> str | None:
    found = find_cloudflared()
    if found:
        return found

    print("[*] Auto-downloading cloudflared...")
    sys_name = platform.system().lower()
    arch = platform.machine().lower()

    if is_termux():
        subprocess.run(["pkg", "install", "-y", "cloudflared"], check=False)
        found = find_cloudflared()
        if found:
            return found

    if sys_name == "windows":
        fname, dest = "cloudflared-windows-amd64.exe", os.path.join(BIN_DIR, "cloudflared.exe")
    elif sys_name == "linux":
        if arch in ("x86_64", "amd64"):
            fname = "cloudflared-linux-amd64"
        elif arch in ("aarch64", "arm64"):
            fname = "cloudflared-linux-arm64"
        elif arch.startswith("armv7") or arch == "armhf":
            fname = "cloudflared-linux-arm"
        elif arch in ("i386", "i686", "x86"):
            fname = "cloudflared-linux-386"
        else:
            return None
        dest = os.path.join(BIN_DIR, "cloudflared")
    else:
        return None

    url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/{fname}"
    tmp_dest = dest + ".part"
    try:
        _download_file(url, tmp_dest)
        os.replace(tmp_dest, dest)
        if os.name != "nt":
            os.chmod(dest, 0o755)
            if os.access("/usr/local/bin", os.W_OK):
                try:
                    shutil.copy2(dest, "/usr/local/bin/cloudflared")
                    os.chmod("/usr/local/bin/cloudflared", 0o755)
                except Exception:
                    pass
        print(f"[+] cloudflared installed: {dest}")
        return dest
    except Exception as e:
        print(f"[!] cloudflared download failed: {e}")
        if os.path.exists(tmp_dest):
            try:
                os.remove(tmp_dest)
            except Exception:
                pass
        return None


def _node_major_version() -> int:
    node_bin = shutil.which("node")
    if not node_bin:
        return 0
    try:
        out = subprocess.check_output([node_bin, "-v"], text=True, timeout=5).strip()
        return int(out.lstrip("v").split(".")[0])
    except Exception:
        return 0


def _resolve_latest_node_v22() -> str:
    try:
        req = urllib.request.Request("https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            txt = resp.read().decode("utf-8", errors="ignore")
        m = re.search(r"node-(v22\.\d+\.\d+)-linux-x64\.tar\.xz", txt)
        if m:
            return m.group(1)
    except Exception:
        pass
    return "v22.23.3"


def ensure_nodejs() -> bool:
    if shutil.which("node") and shutil.which("npm") and _node_major_version() >= 18:
        return True

    if is_termux():
        subprocess.run(["pkg", "install", "-y", "nodejs", "git"], check=False)
        return bool(shutil.which("node") and shutil.which("npm"))

    sys_name = platform.system().lower()
    arch = platform.machine().lower()
    if sys_name != "linux":
        return False

    if arch in ("x86_64", "amd64"):
        n_arch = "linux-x64"
    elif arch in ("aarch64", "arm64"):
        n_arch = "linux-arm64"
    elif arch.startswith("armv7"):
        n_arch = "linux-armv7l"
    else:
        return False

    node_ver = _resolve_latest_node_v22()
    tar_name = f"node-{node_ver}-{n_arch}.tar.xz"
    url = f"https://nodejs.org/dist/{node_ver}/{tar_name}"
    tmp_tar = os.path.join(DATA_DIR, tar_name)

    print(f"[*] Auto-downloading {tar_name}...")
    try:
        _download_file(url, tmp_tar)
        with tarfile.open(tmp_tar, "r:xz") as tf:
            top_prefix = f"node-{node_ver}-{n_arch}/"
            for member in tf.getmembers():
                if not member.name.startswith(top_prefix):
                    continue
                rel = member.name[len(top_prefix):]
                if not rel or ".." in rel.split("/"):
                    continue
                member.name = rel
                tf.extract(member, NODE_DIR)
        os.remove(tmp_tar)
        os.environ["PATH"] = f"{os.path.join(NODE_DIR, 'bin')}{os.pathsep}" + os.environ.get("PATH", "")
        print(f"[+] Node.js {node_ver} ready!")
        return bool(shutil.which("node") and shutil.which("npm"))
    except Exception as e:
        print(f"[!] Node.js install error: {e}")
        if os.path.exists(tmp_tar):
            try:
                os.remove(tmp_tar)
            except Exception:
                pass
        return False
# ==============================================================================


app = Flask(__name__)

db_lock = threading.Lock()
cache_lock = threading.Lock()
rt_lock = threading.Lock()
pending_lock = threading.Lock()
sse_lock = threading.Lock()
sse_cond = threading.Condition(sse_lock)
otp_lock = threading.Lock()
api_jobs_lock = threading.Lock()
tunnel_lock = threading.Lock()

active_engine_mode = "starting"
engine_status_msg = "Initializing WhatsApp engine..."
node_ready = False
node_proc: subprocess.Popen | None = None
pending_requests: dict[str, dict] = {}

tg_bot_info = {"username": "", "first_name": "MINO Bot", "ready": False}
start_time = time.time()
admin_pending_input: dict | None = None

tunnel_state = {"running": False, "url": "", "status": "Disabled (Direct Mode)", "proc": None}

mem_cache: dict[str, tuple[bool, str]] = {}
user_runtimes: dict[str, dict] = {}
sse_versions: dict[str, int] = {}
login_nonces: dict[str, dict] = {}
api_jobs: dict[str, dict] = {}

MANAGER_MJS = r"""
import fs from "fs";
import path from "path";
import readline from "readline";
import * as baileys from "baileys";

const makeWASocket = baileys.default?.default || baileys.default || baileys.makeWASocket;
const {
  DisconnectReason,
  fetchLatestWaWebVersion,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
  makeCacheableSignalKeyStore,
  Browsers,
} = baileys;

const SESSIONS_ROOT = process.argv[2] || "./sessions";

const silentLogger = {
  level: "silent",
  trace() {}, debug() {}, info() {}, warn() {}, error() {}, fatal() {},
  child() { return silentLogger; },
};

const BROWSER_PROFILES = [
  Browsers?.ubuntu ? Browsers.ubuntu("Chrome") : ["Ubuntu", "Chrome", "22.04.4"],
  Browsers?.macOS ? Browsers.macOS("Chrome") : ["Mac OS", "Chrome", "136.0.0"],
  Browsers?.windows ? Browsers.windows("Chrome") : ["Windows", "Chrome", "136.0.0"],
];

const sessions = new Map();
let cachedWaVersion = null;
let lastVersionFetch = 0;

function emit(obj) {
  process.stdout.write(JSON.stringify(obj) + "\n");
}

function cleanupSocket(sess) {
  if (sess.reconnectTimer) {
    clearTimeout(sess.reconnectTimer);
    sess.reconnectTimer = null;
  }
  if (sess.sock) {
    try { sess.sock.ev?.removeAllListeners?.(); } catch {}
    try { sess.sock.ws?.close?.(); } catch {}
    try { sess.sock.end?.(undefined); } catch {}
    sess.sock = null;
  }
}

async function getLiveWaVersion(forceRefresh = false) {
  const now = Date.now();
  if (cachedWaVersion && !forceRefresh && now - lastVersionFetch < 1800000) {
    return cachedWaVersion;
  }

  try {
    if (typeof fetchLatestWaWebVersion === "function") {
      const info = await fetchLatestWaWebVersion({ signal: AbortSignal.timeout(7000) });
      if (Array.isArray(info?.version) && info.version.length === 3) {
        cachedWaVersion = info.version;
        lastVersionFetch = now;
        emit({ type: "global_log", msg: `WA Web version: ${cachedWaVersion.join(".")}` });
        return cachedWaVersion;
      }
    }
  } catch {}

  try {
    if (typeof fetchLatestBaileysVersion === "function") {
      const info = await fetchLatestBaileysVersion();
      if (Array.isArray(info?.version) && info.version.length === 3) {
        cachedWaVersion = info.version;
        lastVersionFetch = now;
        emit({ type: "global_log", msg: `WA Baileys version: ${cachedWaVersion.join(".")}` });
        return cachedWaVersion;
      }
    }
  } catch {}

  try {
    const res = await fetch("https://web.whatsapp.com/sw.js", {
      headers: {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
      },
      signal: AbortSignal.timeout(6000),
    });
    const txt = await res.text();
    const m = txt.match(/client_revision["']?\s*[:=]\s*(\d+)/);
    if (m && m[1]) {
      cachedWaVersion = [2, 3000, Number(m[1])];
      lastVersionFetch = now;
      return cachedWaVersion;
    }
  } catch {}

  return undefined;
}

async function startSession(wsId, rotateProfile = false, forceFreshVersion = false) {
  let sess = sessions.get(wsId);
  if (!sess) {
    sess = {
      wsId, sock: null, isConnected: false, qrReady: false,
      starting: false, manualLogout: false, reconnectTimer: null,
      profileIdx: 0, failBeforeQrCount: 0, generation: 0,
      authDir: path.join(SESSIONS_ROOT, wsId),
    };
    sessions.set(wsId, sess);
  }
  if (sess.starting) return;
  sess.starting = true;
  sess.generation += 1;
  const myGen = sess.generation;

  cleanupSocket(sess);
  if (rotateProfile) sess.profileIdx = (sess.profileIdx + 1) % BROWSER_PROFILES.length;
  if (forceFreshVersion) cachedWaVersion = null;

  try {
    fs.mkdirSync(sess.authDir, { recursive: true });
    const { state, saveCreds } = await useMultiFileAuthState(sess.authDir);
    const version = await getLiveWaVersion(forceFreshVersion);

    sess.isConnected = false;
    sess.qrReady = false;

    const browserProfile = BROWSER_PROFILES[sess.profileIdx];
    emit({ type: "log", ws_id: wsId, msg: `Connecting WhatsApp socket (${browserProfile.join("/")})...` });

    const authConfig = typeof makeCacheableSignalKeyStore === "function"
      ? { creds: state.creds, keys: makeCacheableSignalKeyStore(state.keys, silentLogger) }
      : state;

    const sock = makeWASocket({
      ...(version ? { version } : {}),
      auth: authConfig,
      logger: silentLogger,
      browser: browserProfile,
      syncFullHistory: false,
      markOnlineOnConnect: false,
      qrTimeout: 120000,
      connectTimeoutMs: 30000,
      defaultQueryTimeoutMs: 30000,
    });
    sess.sock = sock;

    sock.ev.on("creds.update", saveCreds);

    sock.ev.on("connection.update", (update) => {
      if (sess.generation !== myGen) return;
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        sess.isConnected = false;
        sess.qrReady = true;
        sess.failBeforeQrCount = 0;
        emit({ type: "qr", ws_id: wsId, qr });
      }

      if (connection === "open") {
        sess.isConnected = true;
        sess.qrReady = false;
        sess.failBeforeQrCount = 0;
        const id = sock?.user?.id || "";
        const name = sock?.user?.name || "WhatsApp Account";
        const phone = id.split(":")[0].split("@")[0];
        emit({ type: "connected", ws_id: wsId, me: `${name} (+${phone})` });
      }

      if (connection === "close") {
        sess.isConnected = false;
        sess.qrReady = false;
        const code = lastDisconnect?.error?.output?.statusCode;
        const reason = lastDisconnect?.error?.message || "Connection closed";
        const hasCreds = Boolean(sock?.authState?.creds?.me?.id || sock?.authState?.creds?.registered);

        if (sess.manualLogout || code === DisconnectReason?.loggedOut || (!hasCreds && (code === 401 || code === 405))) {
          sess.manualLogout = false;
          try { fs.rmSync(sess.authDir, { recursive: true, force: true }); } catch {}
          if (code === 405) cachedWaVersion = null;
          emit({ type: "logged_out", ws_id: wsId, reason: `${reason} (code ${code || "?"})` });
          const delayMs = code === 405 ? Math.min(8000, 1500 + sess.failBeforeQrCount * 1500) : 1000;
          if (code === 405) sess.failBeforeQrCount += 1;
          sess.reconnectTimer = setTimeout(() => startSession(wsId, code === 405, code === 405), delayMs);
        } else {
          const shouldRotate = !hasCreds && (code === 428 || code === 405 || code === 400);
          if (shouldRotate) sess.failBeforeQrCount += 1;
          const waitMs = code === 515 ? 400 : (sess.failBeforeQrCount > 2 ? 4000 : 1500);
          emit({ type: "disconnected", ws_id: wsId, code, reason });
          sess.reconnectTimer = setTimeout(() => startSession(wsId, shouldRotate, code === 405), waitMs);
        }
      }
    });
  } catch (err) {
    emit({ type: "log", ws_id: wsId, msg: `Socket error: ${err?.message || err}` });
    sess.reconnectTimer = setTimeout(() => startSession(wsId, true, true), 3000);
  } finally {
    sess.starting = false;
  }
}

async function resetAndWaitReady(wsId, timeoutMs = 22000) {
  const sess = sessions.get(wsId);
  if (sess) {
    sess.manualLogout = false;
    cleanupSocket(sess);
    sess.isConnected = false;
    sess.qrReady = false;
  }
  try { fs.rmSync(path.join(SESSIONS_ROOT, wsId), { recursive: true, force: true }); } catch {}
  await startSession(wsId, false, false);
  const s = sessions.get(wsId);
  const deadline = Date.now() + timeoutMs;
  while (s && !s.qrReady && !s.isConnected && Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, 250));
  }
  return s;
}

try {
  if (fs.existsSync(SESSIONS_ROOT)) {
    for (const entry of fs.readdirSync(SESSIONS_ROOT, { withFileTypes: true })) {
      if (entry.isDirectory() && fs.existsSync(path.join(SESSIONS_ROOT, entry.name, "creds.json"))) {
        startSession(entry.name);
      }
    }
  }
} catch {}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
emit({ type: "ready" });

rl.on("line", async (line) => {
  const trimmed = line.trim();
  if (!trimmed) return;
  let cmd;
  try { cmd = JSON.parse(trimmed); } catch { return; }

  const reqId = cmd.req_id || null;
  const wsId = String(cmd.ws_id || "");

  if (cmd.cmd === "ensure") {
    if (wsId && !sessions.has(wsId)) {
      startSession(wsId);
    } else if (wsId && sessions.has(wsId)) {
      const s = sessions.get(wsId);
      if (s.isConnected && s.sock?.user) {
        const id = s.sock.user.id || "";
        const phone = id.split(":")[0].split("@")[0];
        emit({ type: "connected", ws_id: wsId, me: `${s.sock.user.name || "Account"} (+${phone})` });
      } else if (!s.sock && !s.starting) {
        startSession(wsId);
      }
    }
    if (reqId) emit({ type: "resp", req_id: reqId, ok: true });
    return;
  }

  if (cmd.cmd === "pair") {
    const phone = String(cmd.phone || "").replace(/\D/g, "");
    if (!phone || phone.length < 7) {
      emit({ type: "resp", req_id: reqId, ok: false, error: "Invalid phone number." });
      return;
    }

    let sess = sessions.get(wsId);
    if (!sess) {
      await startSession(wsId);
      sess = sessions.get(wsId);
    }

    if (sess?.isConnected) {
      emit({ type: "resp", req_id: reqId, ok: false, error: "Already connected. Unlink first to switch numbers." });
      return;
    }

    const creds = sess?.sock?.authState?.creds;
    if (creds?.registered) {
      emit({ type: "resp", req_id: reqId, ok: false, error: "Session already registered. Click Unlink first." });
      return;
    }
    if (creds?.me?.id && !creds?.registered) {
      emit({ type: "log", ws_id: wsId, msg: "Cleaning stale unpaired session automatically..." });
      sess = await resetAndWaitReady(wsId, 20000);
    }

    const deadline = Date.now() + 20000;
    while (sess && !sess.qrReady && !sess.isConnected && Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 250));
    }

    if (!sess || !sess.sock || !sess.qrReady) {
      sess = await resetAndWaitReady(wsId, 18000);
    }

    if (!sess || !sess.sock) {
      emit({ type: "resp", req_id: reqId, ok: false, error: "WhatsApp socket did not initialize in time. Please retry." });
      return;
    }

    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const rawCode = await sess.sock.requestPairingCode(phone);
        const formattedCode = String(rawCode || "").trim();
        const prettyCode = formattedCode.length === 8 && !formattedCode.includes("-")
          ? `${formattedCode.slice(0, 4)}-${formattedCode.slice(4)}`
          : formattedCode;
        emit({ type: "resp", req_id: reqId, ok: true, code: prettyCode });
        return;
      } catch (err) {
        const errMsg = err?.message || String(err);
        emit({ type: "log", ws_id: wsId, msg: `Pair attempt ${attempt} failed: ${errMsg}` });
        if (attempt === 1 && /closed|428|timeout|precondition/i.test(errMsg)) {
          sess = await resetAndWaitReady(wsId, 18000);
          continue;
        }
        emit({ type: "resp", req_id: reqId, ok: false, error: errMsg });
        return;
      }
    }
    return;
  }

  if (cmd.cmd === "check_batch") {
    const sess = sessions.get(wsId);
    if (!sess || !sess.sock || !sess.isConnected) {
      emit({ type: "resp", req_id: reqId, ok: false, error: "WhatsApp account is not linked/connected" });
      return;
    }
    try {
      const digitsList = Array.isArray(cmd.digits_list) ? cmd.digits_list : [];
      const jids = digitsList.map((d) => `${String(d).replace(/\D/g, "")}@s.whatsapp.net`);
      if (jids.length === 0) {
        emit({ type: "resp", req_id: reqId, ok: true, found: {} });
        return;
      }
      const res = await sess.sock.onWhatsApp(...jids);
      const found = {};
      if (Array.isArray(res)) {
        for (const item of res) {
          if (item && item.exists && item.jid) {
            const d = String(item.jid).split("@")[0].split(":")[0].replace(/\D/g, "");
            if (d) found[d] = item.jid;
          }
        }
      }
      emit({ type: "resp", req_id: reqId, ok: true, found });
    } catch (err) {
      emit({ type: "resp", req_id: reqId, ok: false, error: err?.message || String(err) });
    }
    return;
  }

  if (cmd.cmd === "reset") {
    const sess = sessions.get(wsId);
    if (sess) {
      sess.manualLogout = true;
      try { if (sess.sock && sess.isConnected) await sess.sock.logout(); } catch {}
      cleanupSocket(sess);
      sess.isConnected = false;
      sess.qrReady = false;
    }
    try { fs.rmSync(path.join(SESSIONS_ROOT, wsId), { recursive: true, force: true }); } catch {}
    setTimeout(() => startSession(wsId, false, false), 500);
    if (reqId) emit({ type: "resp", req_id: reqId, ok: true });
  }
});
"""


# ---------- Password & Email Security ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2$200000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        parts = (stored_hash or "").split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2":
            return False
        iters = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return secrets.compare_digest(dk, expected)
    except Exception:
        return False


def valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", (email or "").strip()))


# ---------- Database & Settings ----------
def init_db():
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS tg_users (
                tg_id TEXT PRIMARY KEY,
                username TEXT DEFAULT '',
                username_lower TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                email TEXT DEFAULT '',
                email_lower TEXT DEFAULT '',
                password_hash TEXT DEFAULT '',
                api_key TEXT UNIQUE NOT NULL,
                is_banned INTEGER NOT NULL DEFAULT 0,
                total_checks INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                last_login REAL DEFAULT 0,
                last_active REAL DEFAULT 0
            )"""
        )
        cols = {r[1] for r in conn.execute("PRAGMA table_info(tg_users)").fetchall()}
        for col_name, col_def in (
            ("email", "TEXT DEFAULT ''"),
            ("email_lower", "TEXT DEFAULT ''"),
            ("password_hash", "TEXT DEFAULT ''"),
        ):
            if col_name not in cols:
                conn.execute(f"ALTER TABLE tg_users ADD COLUMN {col_name} {col_def}")

        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tg_users_email_lower ON tg_users(email_lower) WHERE email_lower != ''")
        conn.execute("CREATE TABLE IF NOT EXISTS web_sessions (token TEXT PRIMARY KEY, tg_id TEXT NOT NULL, created_at REAL NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS otp_codes (tg_id TEXT PRIMARY KEY, otp_hash TEXT NOT NULL, expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)")
        conn.execute("CREATE TABLE IF NOT EXISTS otp_limits (rate_key TEXT PRIMARY KEY, timestamps_json TEXT NOT NULL DEFAULT '[]', blocked_until REAL NOT NULL DEFAULT 0)")
        conn.execute("CREATE TABLE IF NOT EXISTS number_cache (formatted TEXT PRIMARY KEY, exists_wa INTEGER NOT NULL, jid TEXT NOT NULL, checked_at REAL NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS site_settings (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS activity_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, tg_id TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL)")
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO site_settings (k, v) VALUES (?, ?)", (k, v))
        rows = conn.execute("SELECT formatted, exists_wa, jid FROM number_cache").fetchall()
        conn.commit()
        conn.close()

    with cache_lock:
        for fmt, ex, jid in rows:
            mem_cache[fmt] = (bool(ex), jid)


def get_settings() -> dict:
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        rows = conn.execute("SELECT k, v FROM site_settings").fetchall()
        conn.close()
    res = dict(DEFAULT_SETTINGS)
    for k, v in rows:
        res[k] = v
    return res


def update_setting(k: str, v: str):
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("INSERT OR REPLACE INTO site_settings (k, v) VALUES (?, ?)", (k, v))
        conn.commit()
        conn.close()
    broadcast_all_sse()


def log_activity(tg_id: str, action: str, details: str):
    now = time.time()
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("INSERT INTO activity_logs (ts, tg_id, action, details) VALUES (?, ?, ?, ?)", (now, str(tg_id), action, details[:250]))
        conn.execute("UPDATE tg_users SET last_active = ? WHERE tg_id = ?", (now, str(tg_id)))
        conn.execute("DELETE FROM activity_logs WHERE id NOT IN (SELECT id FROM activity_logs ORDER BY id DESC LIMIT 1000)")
        conn.commit()
        conn.close()


def increment_user_checks(tg_id: str, count: int):
    if count <= 0:
        return
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("UPDATE tg_users SET total_checks = total_checks + ?, last_active = ? WHERE tg_id = ?", (int(count), time.time(), str(tg_id)))
        conn.commit()
        conn.close()


def get_recent_activity(limit: int = 60) -> list[dict]:
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        rows = conn.execute(
            """SELECT a.ts, a.tg_id, COALESCE(u.username, ''), COALESCE(u.email, ''), a.action, a.details
               FROM activity_logs a LEFT JOIN tg_users u ON a.tg_id = u.tg_id
               ORDER BY a.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        conn.close()
    return [{"ts": r[0], "tg_id": r[1], "username": r[2], "email": r[3], "action": r[4], "details": r[5]} for r in rows]


def _row_to_user(row) -> dict:
    return {
        "tg_id": row[0], "username": row[1], "first_name": row[2],
        "email": row[3] or "", "email_lower": row[4] or "", "password_hash": row[5] or "",
        "api_key": row[6], "is_banned": bool(row[7]), "total_checks": row[8],
        "created_at": row[9], "last_login": row[10], "last_active": row[11],
    }


def upsert_tg_user(tg_id: str, username: str = "", first_name: str = "") -> dict:
    tg_id = str(tg_id).strip()
    uname = (username or "").lstrip("@").strip()
    uname_low = uname.lower()
    fname = (first_name or "User").strip()

    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        row = conn.execute(
            "SELECT tg_id, username, first_name, email, email_lower, password_hash, api_key, is_banned, total_checks, created_at, last_login, last_active FROM tg_users WHERE tg_id = ?",
            (tg_id,),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE tg_users SET username = ?, username_lower = ?, first_name = ? WHERE tg_id = ?",
                (uname or row[1], uname_low or row[1].lower(), fname or row[2], tg_id),
            )
            conn.commit()
            user = _row_to_user(row)
            user["username"] = uname or row[1]
            user["first_name"] = fname or row[2]
        else:
            api_key = "wsk_" + secrets.token_urlsafe(24)
            now = time.time()
            conn.execute(
                "INSERT INTO tg_users (tg_id, username, username_lower, first_name, email, email_lower, password_hash, api_key, is_banned, total_checks, created_at, last_login, last_active) VALUES (?, ?, ?, ?, '', '', '', ?, 0, 0, ?, 0, ?)",
                (tg_id, uname, uname_low, fname, api_key, now, now),
            )
            conn.commit()
            user = {
                "tg_id": tg_id, "username": uname, "first_name": fname,
                "email": "", "email_lower": "", "password_hash": "",
                "api_key": api_key, "is_banned": False, "total_checks": 0,
                "created_at": now, "last_login": 0, "last_active": now,
            }
        conn.close()
    return user


def get_tg_user_by_identifier(identifier: str) -> dict | None:
    ident = (identifier or "").strip()
    if not ident:
        return None
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        cols = "tg_id, username, first_name, email, email_lower, password_hash, api_key, is_banned, total_checks, created_at, last_login, last_active"
        if ident.isdigit():
            row = conn.execute(f"SELECT {cols} FROM tg_users WHERE tg_id = ?", (ident,)).fetchone()
        elif "@" in ident and "." in ident:
            row = conn.execute(f"SELECT {cols} FROM tg_users WHERE email_lower = ?", (ident.lower(),)).fetchone()
        else:
            row = conn.execute(f"SELECT {cols} FROM tg_users WHERE username_lower = ?", (ident.lstrip("@").lower(),)).fetchone()
        conn.close()
    return _row_to_user(row) if row else None


def get_user_by_email(email: str) -> dict | None:
    e_low = (email or "").strip().lower()
    if not e_low:
        return None
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        cols = "tg_id, username, first_name, email, email_lower, password_hash, api_key, is_banned, total_checks, created_at, last_login, last_active"
        row = conn.execute(f"SELECT {cols} FROM tg_users WHERE email_lower = ?", (e_low,)).fetchone()
        conn.close()
    return _row_to_user(row) if row else None


def set_user_credentials(tg_id: str, email: str, password: str, first_name: str = ""):
    e_clean = email.strip()
    e_low = e_clean.lower()
    pw_hash = hash_password(password)
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        if first_name.strip():
            conn.execute(
                "UPDATE tg_users SET email = ?, email_lower = ?, password_hash = ?, first_name = ? WHERE tg_id = ?",
                (e_clean, e_low, pw_hash, first_name.strip(), tg_id),
            )
        else:
            conn.execute(
                "UPDATE tg_users SET email = ?, email_lower = ?, password_hash = ? WHERE tg_id = ?",
                (e_clean, e_low, pw_hash, tg_id),
            )
        conn.commit()
        conn.close()


def update_user_password(tg_id: str, new_password: str):
    pw_hash = hash_password(new_password)
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("UPDATE tg_users SET password_hash = ? WHERE tg_id = ?", (pw_hash, tg_id))
        conn.commit()
        conn.close()


def delete_user_record(tg_id: str):
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("DELETE FROM web_sessions WHERE tg_id = ?", (tg_id,))
        conn.execute("DELETE FROM otp_codes WHERE tg_id = ?", (tg_id,))
        conn.execute("DELETE FROM otp_limits WHERE rate_key = ?", (f"tg:{tg_id}",))
        conn.execute("DELETE FROM tg_users WHERE tg_id = ?", (tg_id,))
        conn.commit()
        conn.close()
    ws_id = f"tg_{tg_id}"
    with rt_lock:
        user_runtimes.pop(ws_id, None)
    if active_engine_mode == "baileys":
        send_node_cmd({"cmd": "reset", "ws_id": ws_id}, wait_resp=False)
    log_activity(ADMIN_TG_ID, "ADMIN_DELETE_USER", f"Deleted user {tg_id}")


def list_all_users(offset: int = 0, limit: int = 200) -> tuple[list[dict], int]:
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        total = conn.execute("SELECT COUNT(*) FROM tg_users").fetchone()[0]
        rows = conn.execute(
            "SELECT tg_id, username, first_name, email, is_banned, total_checks, last_active, created_at FROM tg_users ORDER BY last_active DESC, created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        conn.close()
    return [
        {
            "tg_id": r[0], "username": r[1], "first_name": r[2], "email": r[3] or "",
            "is_banned": bool(r[4]), "total_checks": r[5], "last_active": r[6], "created_at": r[7],
        }
        for r in rows
    ], int(total)


def get_all_user_ids() -> list[str]:
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        rows = conn.execute("SELECT tg_id FROM tg_users WHERE is_banned = 0").fetchall()
        conn.close()
    return [r[0] for r in rows]


def set_user_banned(tg_id: str, banned: bool):
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("UPDATE tg_users SET is_banned = ? WHERE tg_id = ?", (1 if banned else 0, tg_id))
        if banned:
            conn.execute("DELETE FROM web_sessions WHERE tg_id = ?", (tg_id,))
        conn.commit()
        conn.close()
    log_activity(ADMIN_TG_ID, "ADMIN_BAN" if banned else "ADMIN_UNBAN", f"Target TG: {tg_id}")
    notify_ws(f"tg_{tg_id}")


def clear_user_otp_block(tg_id: str):
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("DELETE FROM otp_limits WHERE rate_key = ?", (f"tg:{tg_id}",))
        conn.commit()
        conn.close()
    log_activity(ADMIN_TG_ID, "ADMIN_UNBLOCK_OTP", f"Cleared OTP block for {tg_id}")


def find_user_by_apikey(api_key: str) -> dict | None:
    if not api_key:
        return None
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        row = conn.execute("SELECT tg_id, username, first_name, email, api_key, is_banned FROM tg_users WHERE api_key = ?", (api_key.strip(),)).fetchone()
        conn.close()
    if not row or row[5]:
        return None
    return {"tg_id": row[0], "username": row[1], "first_name": row[2], "email": row[3] or "", "api_key": row[4], "is_banned": False}


def regenerate_user_apikey(tg_id: str) -> str:
    new_key = "wsk_" + secrets.token_urlsafe(24)
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("UPDATE tg_users SET api_key = ? WHERE tg_id = ?", (new_key, tg_id))
        conn.commit()
        conn.close()
    ws_id = f"tg_{tg_id}"
    rt = get_runtime(ws_id, tg_id)
    rt["api_key"] = new_key
    notify_ws(ws_id)
    return new_key


def create_web_session(tg_id: str) -> str:
    token = secrets.token_urlsafe(32)
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("INSERT INTO web_sessions (token, tg_id, created_at) VALUES (?, ?, ?)", (token, tg_id, time.time()))
        conn.execute("UPDATE tg_users SET last_login = ?, last_active = ? WHERE tg_id = ?", (time.time(), time.time(), tg_id))
        conn.commit()
        conn.close()
    return token


def get_session_user(token: str | None) -> dict | None:
    if not token:
        return None
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        row = conn.execute(
            """SELECT u.tg_id, u.username, u.first_name, u.email, u.api_key, u.is_banned
               FROM web_sessions s JOIN tg_users u ON s.tg_id = u.tg_id WHERE s.token = ?""",
            (token,),
        ).fetchone()
        conn.close()
    if not row or row[5]:
        return None
    return {"tg_id": row[0], "username": row[1], "first_name": row[2], "email": row[3] or "", "api_key": row[4]}


def delete_web_session(token: str | None):
    if not token:
        return
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("DELETE FROM web_sessions WHERE token = ?", (token,))
        conn.commit()
        conn.close()


def save_cache_batch(entries: list[tuple[str, bool, str]]):
    if not entries:
        return
    now = time.time()
    with cache_lock:
        for fmt, ex, jid in entries:
            mem_cache[fmt] = (ex, jid)
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.executemany(
            "INSERT OR REPLACE INTO number_cache (formatted, exists_wa, jid, checked_at) VALUES (?, ?, ?, ?)",
            [(fmt, 1 if ex else 0, jid, now) for fmt, ex, jid in entries],
        )
        conn.commit()
        conn.close()


# ---------- Telegram Bot API + Custom Emoji / Style Safe Wrapper ----------
def tg_raw(method: str, payload: dict | None = None, timeout: int = 15) -> dict:
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        try:
            return json.loads(raw)
        except Exception:
            return {"ok": False, "description": raw or str(e)}
    except Exception as e:
        return {"ok": False, "description": str(e)}


def strip_custom_emojis_payload(payload: dict) -> dict:
    p = json.loads(json.dumps(payload))
    if "text" in p:
        p["text"] = re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", p["text"])
    rm = p.get("reply_markup")
    if isinstance(rm, dict):
        for key in ("inline_keyboard", "keyboard"):
            if isinstance(rm.get(key), list):
                for row in rm[key]:
                    for b in row:
                        if isinstance(b, dict):
                            b.pop("icon_custom_emoji_id", None)
    return p


def strip_styles_payload(payload: dict) -> dict:
    p = json.loads(json.dumps(payload))
    rm = p.get("reply_markup")
    if isinstance(rm, dict):
        for key in ("inline_keyboard", "keyboard"):
            if isinstance(rm.get(key), list):
                for row in rm[key]:
                    for b in row:
                        if isinstance(b, dict):
                            b.pop("style", None)
    return p


def tg_call_smart(method: str, payload: dict, timeout: int = 15) -> dict:
    res = tg_raw(method, payload, timeout=timeout)
    if res.get("ok"):
        return res
    desc = (res.get("description") or "").lower()
    if "not modified" in desc:
        return {"ok": True}
    if any(k in desc for k in ("emoji", "document_invalid", "premium", "custom_emoji", "parse", "entity")):
        p2 = strip_custom_emojis_payload(payload)
        res2 = tg_raw(method, p2, timeout=timeout)
        if res2.get("ok"):
            return res2
        return tg_raw(method, strip_styles_payload(p2), timeout=timeout)
    if "style" in desc:
        return tg_raw(method, strip_styles_payload(payload), timeout=timeout)
    return res


def tg_send(chat_id: str | int, text: str, reply_markup: dict | None = None) -> dict:
    payload: dict = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_call_smart("sendMessage", payload)


def tg_edit(chat_id: str | int, message_id: int, text: str, reply_markup: dict | None = None) -> dict:
    payload: dict = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    res = tg_call_smart("editMessageText", payload)
    if not res.get("ok") and "message to edit not found" in (res.get("description") or "").lower():
        return tg_send(chat_id, text, reply_markup=reply_markup)
    return res


# ---------- OTP System ----------
def hash_otp(tg_id: str, code: str) -> str:
    return hashlib.sha256(f"{tg_id}:{code}".encode("utf-8")).hexdigest()


def check_otp_rate_only(rate_keys: list[str]) -> tuple[bool, int, str]:
    now = time.time()
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        for rk in rate_keys:
            row = conn.execute("SELECT timestamps_json, blocked_until FROM otp_limits WHERE rate_key = ?", (rk,)).fetchone()
            if row and row[1] > now:
                rem = int(row[1] - now) + 1
                conn.close()
                mins, secs = divmod(rem, 60)
                return False, rem, f"Too many attempts. Blocked for {mins}m {secs}s."

            ts_list = json.loads(row[0]) if row else []
            recent = [t for t in ts_list if now - t <= 120.0]
            if len(recent) >= 4:
                conn.execute("INSERT OR REPLACE INTO otp_limits (rate_key, timestamps_json, blocked_until) VALUES (?, '[]', ?)", (rk, now + 300.0))
                conn.commit()
                conn.close()
                if rk.startswith("tg:"):
                    log_activity(rk.replace("tg:", ""), "OTP_SPAM_BLOCK", "5-minute block triggered (>4 OTP requests)")
                return False, 300, "OTP spam detected! Blocked for 5 minutes."

            if recent and (now - recent[-1]) < 15.0:
                wait_s = int(15.0 - (now - recent[-1])) + 1
                conn.close()
                return False, wait_s, f"Please wait {wait_s}s before generating a new OTP."
        conn.close()
    return True, 0, ""


def record_otp_sent(rate_keys: list[str]):
    now = time.time()
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        for rk in rate_keys:
            row = conn.execute("SELECT timestamps_json FROM otp_limits WHERE rate_key = ?", (rk,)).fetchone()
            ts_list = json.loads(row[0]) if row else []
            recent = [t for t in ts_list if now - t <= 120.0]
            recent.append(now)
            conn.execute("INSERT OR REPLACE INTO otp_limits (rate_key, timestamps_json, blocked_until) VALUES (?, ?, 0)", (rk, json.dumps(recent)))
        conn.commit()
        conn.close()


def set_spam_block(rate_keys: list[str], seconds: int = 300):
    blocked_until = time.time() + seconds
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        for rk in rate_keys:
            conn.execute("INSERT OR REPLACE INTO otp_limits (rate_key, timestamps_json, blocked_until) VALUES (?, '[]', ?)", (rk, blocked_until))
        conn.commit()
        conn.close()


def _valid_public_ip(ip: str) -> bool:
    return bool(ip) and ip not in ("127.0.0.1", "::1", "localhost")


def send_login_otp(tg_id: str, username: str = "", first_name: str = "", client_ip_addr: str = "", title_lbl: str = "Verification Code") -> tuple[bool, int, str]:
    u_row = get_tg_user_by_identifier(tg_id)
    if u_row and u_row.get("is_banned"):
        return False, 0, "Your account has been suspended by the Administrator."

    rate_keys = [f"tg:{tg_id}"]
    if _valid_public_ip(client_ip_addr):
        rate_keys.append(f"ip:{client_ip_addr}")

    with otp_lock:
        allowed, retry_s, err_msg = check_otp_rate_only(rate_keys)
        if not allowed:
            return False, retry_s, err_msg

        code = str(secrets.randbelow(900000) + 100000)
        otp_h = hash_otp(tg_id, code)

        cfg = get_settings()
        disp_user = f"@{html_mod.escape(username)}" if username else html_mod.escape(first_name or "User")
        msg_html = (
            f"{ce('shield')} <b>{html_mod.escape(cfg['site_name'])}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{ce('user')} <b>Account:</b> {disp_user}\n"
            f"{ce('id_badge')} <b>Telegram ID:</b> <code>{tg_id}</code>\n"
            f"{ce('key')} <b>{html_mod.escape(title_lbl)}:</b>\n"
            f"{ce('arrow_green')} <code>{code}</code>  <i>(tap to copy)</i>\n"
            f"{ce('alarm')} Valid for <b>5 minutes</b> • Single-use only.\n"
            f"{ce('warn')} Never share this code with anyone.\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{ce('tools')} Developer: {html_mod.escape(cfg['dev_tg'])}"
        )

        resp = tg_send(tg_id, msg_html)
        if not resp.get("ok"):
            desc = resp.get("description", "Failed to send Telegram message")
            if any(k in desc.lower() for k in ("initiate", "chat not found", "blocked")):
                return False, 0, "Please open our Telegram bot and press /start first so it can send your verification code."
            return False, 0, f"Telegram Bot Error: {desc}"

        with db_lock:
            conn = sqlite3.connect(PLATFORM_DB)
            conn.execute("INSERT OR REPLACE INTO otp_codes (tg_id, otp_hash, expires_at, attempts) VALUES (?, ?, ?, 0)", (tg_id, otp_h, time.time() + 300.0))
            conn.commit()
            conn.close()
        record_otp_sent(rate_keys)

    log_activity(tg_id, "OTP_SENT", f"{title_lbl} sent to {disp_user}")
    return True, 15, "A fresh 6-digit verification code has been sent to your Telegram!"


def verify_login_otp(tg_id: str, code_input: str, client_ip_addr: str = "") -> tuple[bool, int, str]:
    now = time.time()
    code_clean = re.sub(r"\D", "", code_input or "")
    rate_keys = [f"tg:{tg_id}"] + ([f"ip:{client_ip_addr}"] if _valid_public_ip(client_ip_addr) else [])

    with otp_lock:
        with db_lock:
            conn = sqlite3.connect(PLATFORM_DB)
            for rk in rate_keys:
                b_row = conn.execute("SELECT blocked_until FROM otp_limits WHERE rate_key = ?", (rk,)).fetchone()
                if b_row and b_row[0] > now:
                    rem = int(b_row[0] - now) + 1
                    conn.close()
                    mins, secs = divmod(rem, 60)
                    return False, rem, f"Blocked for {mins}m {secs}s due to OTP spam."

            row = conn.execute("SELECT otp_hash, expires_at, attempts FROM otp_codes WHERE tg_id = ?", (tg_id,)).fetchone()
            if not row:
                conn.close()
                return False, 0, "No active code found. Please request a new verification code."

            otp_h, expires_at, attempts = row
            if now > expires_at:
                conn.execute("DELETE FROM otp_codes WHERE tg_id = ?", (tg_id,))
                conn.commit()
                conn.close()
                return False, 0, "Code expired (5 minutes). Request a new one."

            if not secrets.compare_digest(hash_otp(tg_id, code_clean), otp_h):
                attempts += 1
                if attempts >= 5:
                    conn.execute("DELETE FROM otp_codes WHERE tg_id = ?", (tg_id,))
                    conn.commit()
                    conn.close()
                    set_spam_block(rate_keys, 300)
                    log_activity(tg_id, "OTP_FAIL_BLOCK", "5 wrong OTP attempts -> 5m block")
                    return False, 300, "5 wrong code attempts! Blocked for 5 minutes."
                conn.execute("UPDATE otp_codes SET attempts = ? WHERE tg_id = ?", (attempts, tg_id))
                conn.commit()
                conn.close()
                return False, 0, f"Invalid code. {5 - attempts} attempts remaining."

            conn.execute("DELETE FROM otp_codes WHERE tg_id = ?", (tg_id,))
            for rk in rate_keys:
                conn.execute("DELETE FROM otp_limits WHERE rate_key = ?", (rk,))
            conn.commit()
            conn.close()

    return True, 0, "Verified"


# ---------- Cloudflare Tunnel Auto-Manager (Optional / Disabled by Default) ----------
def stop_tunnel():
    with tunnel_lock:
        proc = tunnel_state.get("proc")
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        tunnel_state["proc"] = None
        tunnel_state["running"] = False
        tunnel_state["url"] = ""
        tunnel_state["status"] = "Stopped"


def start_tunnel(notify_admin: bool = True):
    stop_tunnel()
    with tunnel_lock:
        tunnel_state["running"] = True
        tunnel_state["url"] = ""
        tunnel_state["status"] = "Checking / Installing cloudflared..."

    def runner():
        cf_bin = ensure_cloudflared()
        if not cf_bin:
            with tunnel_lock:
                tunnel_state["running"] = False
                tunnel_state["status"] = "Failed to auto-install cloudflared"
            if notify_admin:
                tg_send(ADMIN_TG_ID, f"{ce('warn')} Failed to auto-download <b>cloudflared</b> on this system.")
            return

        with tunnel_lock:
            tunnel_state["status"] = "Starting Cloudflare Tunnel..."

        try:
            proc = subprocess.Popen(
                [cf_bin, "tunnel", "--url", f"http://127.0.0.1:{SERVER_PORT}", "--no-autoupdate"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            with tunnel_lock:
                tunnel_state["proc"] = proc

            notified = False
            assert proc.stdout is not None
            for line in proc.stdout:
                m = re.search(r"(https://[a-zA-Z0-9-]+\.trycloudflare\.com)", line)
                if m:
                    url = m.group(1)
                    with tunnel_lock:
                        tunnel_state["url"] = url
                        tunnel_state["status"] = "Online"
                    print(f"[+] Public Cloudflare Tunnel URL (use in Vercel BACKEND_URL): {url}")
                    if notify_admin and not notified:
                        notified = True
                        send_tunnel_to_admin(url)
            proc.wait()
        except Exception as e:
            with tunnel_lock:
                tunnel_state["status"] = f"Error: {e}"
        finally:
            with tunnel_lock:
                tunnel_state["running"] = False
                tunnel_state["proc"] = None

    threading.Thread(target=runner, daemon=True).start()
    return True


def send_tunnel_to_admin(url: str):
    cfg = get_settings()
    txt = (
        f"{ce('rocket')} <b>ENGINE TUNNEL LINK READY</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{ce('globe')} <b>Website:</b> {html_mod.escape(cfg['site_name'])}\n"
        f"{ce('map')} <b>Engine URL (for Vercel BACKEND_URL):</b>\n<code>{url}</code>\n\n"
        f"<i>Paste this HTTPS URL in Vercel Environment Variables (BACKEND_URL) or directly on your Vercel site!</i>"
    )
    markup = {"inline_keyboard": [
        [btn("Open Engine Direct", url=url, style="primary", emoji="up_right")],
        [btn("Admin Panel", callback_data="adm:home", style="success", emoji="shield")],
    ]}
    tg_send(ADMIN_TG_ID, txt, reply_markup=markup)


# ---------- Telegram Admin Panel ----------
def admin_reply_keyboard() -> dict:
    return {
        "keyboard": [
            [rbtn("Admin Panel", style="primary", emoji="shield"), rbtn("All Users", style="primary", emoji="directory")],
            [rbtn("Live Activity", style="success", emoji="receipt"), rbtn("Tunnel Link", style="success", emoji="rocket")],
            [rbtn("Edit Website", emoji="edit"), rbtn("Broadcast", style="danger", emoji="outbox")],
        ],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def render_admin_home() -> tuple[str, dict]:
    cfg = get_settings()
    _, total_users = list_all_users(0, 1)
    linked_wa = sum(1 for rt in user_runtimes.values() if rt.get("connected"))
    running_jobs = sum(1 for rt in user_runtimes.values() if rt["job"].get("running"))
    with cache_lock:
        c_size = len(mem_cache)

    up_s = int(time.time() - start_time)
    up_h, rem = divmod(up_s, 3600)
    up_m, _ = divmod(rem, 60)

    t_url = tunnel_state["url"] or tunnel_state["status"]
    maint_lbl = "ON (Locked)" if cfg["maintenance_mode"] == "1" else "OFF (Public)"
    reg_lbl = "OPEN" if cfg["allow_registration"] == "1" else "CLOSED"

    table_block = (
        f"Users      : {total_users}\n"
        f"Linked WA  : {linked_wa}\n"
        f"Active Jobs: {running_jobs}\n"
        f"Cache Size : {c_size} numbers\n"
        f"WA Engine  : {active_engine_mode}\n"
        f"Uptime     : {up_h}h {up_m}m\n"
        f"Site Mode  : {maint_lbl}\n"
        f"Signup     : {reg_lbl}"
    )

    text = (
        f"{ce('shield')} <b>MINO ADMIN CONTROL PANEL</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{ce('globe')} <b>Site:</b> {html_mod.escape(cfg['site_name'])}\n"
        f"{ce('tools')} <b>Dev:</b> {html_mod.escape(cfg['dev_tg'])}\n"
        f"{ce('map')} <b>Tunnel:</b> <code>{html_mod.escape(t_url)}</code>\n\n"
        f"{ce('chart')} <b>System Overview</b>\n"
        f"<pre>{table_block}</pre>\n"
        f"<blockquote expandable>{ce('bulb')} <b>Web Admin Control</b>\n"
        f"Log in on your website using Telegram ID <code>{ADMIN_TG_ID}</code> (or register your Gmail on it) to use the full Web Admin Control Center directly in browser!</blockquote>"
    )

    markup = {"inline_keyboard": [
        [
            btn("Users", callback_data="adm:users:0", style="primary", emoji="directory"),
            btn("Live Activity", callback_data="adm:activity", style="primary", emoji="receipt"),
        ],
        [
            btn("Cloudflare Tunnel", callback_data="adm:tunnel", style="success", emoji="rocket"),
            btn("Edit Website", callback_data="adm:edit", style="primary", emoji="edit"),
        ],
        [
            btn("Broadcast All", callback_data="adm:broadcast", style="danger", emoji="outbox"),
            btn("Refresh", callback_data="adm:home", style="success", emoji="swap"),
        ],
    ]}
    return text, markup


def render_admin_users(page: int = 0) -> tuple[str, dict]:
    per_page = 6
    users, total = list_all_users(page * per_page, per_page)
    lines = [f"{'ID':<11} {'User/Gmail':<15} {'WA':<3} {'Chk':<5} {'St'}", "-" * 41]
    user_btns = []
    for u in users:
        rt = user_runtimes.get(f"tg_{u['tg_id']}")
        wa_ok = "ON" if (rt and rt.get("connected")) else "--"
        st = "BAN" if u["is_banned"] else "OK"
        lbl = u["email"] or (("@" + u["username"]) if u["username"] else u["first_name"])
        lines.append(f"{u['tg_id']:<11} {lbl[:14]:<15} {wa_ok:<3} {u['total_checks']:<5} {st}")
        user_btns.append([btn(f"{lbl[:20]} ({u['tg_id']})", callback_data=f"adm:user:{u['tg_id']}", style="primary", emoji="user")])

    table_str = "\n".join(lines) if users else "No users registered yet."
    text = (
        f"{ce('directory')} <b>REGISTERED USERS ({total})</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<pre>{html_mod.escape(table_str)}</pre>\n"
        f"<i>Tap a user below to view details or control their account:</i>"
    )

    nav_row = []
    if page > 0:
        nav_row.append(btn("Prev", callback_data=f"adm:users:{page - 1}", style="primary"))
    if (page + 1) * per_page < total:
        nav_row.append(btn("Next", callback_data=f"adm:users:{page + 1}", style="primary"))
    if nav_row:
        user_btns.append(nav_row)
    user_btns.append([
        btn("Search User", callback_data="adm:search_user", style="success", emoji="scope"),
        btn("Back Home", callback_data="adm:home", style="danger", emoji="shield"),
    ])
    return text, {"inline_keyboard": user_btns}


def render_admin_user_detail(tg_id: str) -> tuple[str, dict]:
    u = get_tg_user_by_identifier(tg_id)
    if not u:
        return f"{ce('warn')} User <code>{tg_id}</code> not found.", {"inline_keyboard": [[btn("Back", callback_data="adm:users:0", style="primary")]]}

    rt = user_runtimes.get(f"tg_{u['tg_id']}")
    wa_me = rt["me"] if (rt and rt.get("connected")) else "Not Linked"
    wa_job = rt["job"]["message"] if rt else "Idle"
    uname = f"@{u['username']}" if u["username"] else "None"
    last_act = time.strftime("%Y-%m-%d %H:%M", time.localtime(u["last_active"])) if u["last_active"] else "Never"

    details = (
        f"Telegram ID : {u['tg_id']}\n"
        f"Gmail       : {u['email'] or 'Not set'}\n"
        f"Username    : {uname}\n"
        f"Name        : {u['first_name']}\n"
        f"Status      : {'BANNED' if u['is_banned'] else 'ACTIVE'}\n"
        f"Total Checks: {u['total_checks']}\n"
        f"WhatsApp    : {wa_me}\n"
        f"Last Active : {last_act}"
    )

    text = (
        f"{ce('user')} <b>USER ACCOUNT INSPECTOR</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<pre>{html_mod.escape(details)}</pre>\n"
        f"{ce('key')} <b>API Key:</b> <code>{u['api_key']}</code>\n"
        f"{ce('timer')} <b>Job Status:</b> {html_mod.escape(wa_job)}"
    )

    ban_btn = (
        btn("Unban User", callback_data=f"adm:unban:{u['tg_id']}", style="success", emoji="heart")
        if u["is_banned"]
        else btn("Ban User", callback_data=f"adm:ban:{u['tg_id']}", style="danger", emoji="chart_down")
    )

    markup = {"inline_keyboard": [
        [ban_btn, btn("Unlink WhatsApp", callback_data=f"adm:unlink_wa:{u['tg_id']}", style="danger", emoji="laptop")],
        [
            btn("Clear OTP Block", callback_data=f"adm:unblock_otp:{u['tg_id']}", style="primary", emoji="key"),
            btn("Reset API Key", callback_data=f"adm:reset_key:{u['tg_id']}", style="primary", emoji="swap"),
        ],
        [
            btn("Users List", callback_data="adm:users:0", style="primary", emoji="directory"),
            btn("Admin Home", callback_data="adm:home", style="success", emoji="shield"),
        ],
    ]}
    return text, markup


def render_admin_activity() -> tuple[str, dict]:
    logs = get_recent_activity(15)
    lines = [f"{'Time':<8} {'TG ID':<11} {'Action':<14} {'Info'}", "-" * 46]
    for row in logs:
        t_str = time.strftime("%H:%M:%S", time.localtime(row["ts"]))
        lines.append(f"{t_str:<8} {row['tg_id'][:10]:<11} {row['action'][:13]:<14} {row['details'][:22]}")
    table_txt = "\n".join(lines) if logs else "No activity recorded yet."

    text = (
        f"{ce('receipt')} <b>LIVE PLATFORM ACTIVITY</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<blockquote expandable><pre>{html_mod.escape(table_txt)}</pre></blockquote>"
    )
    markup = {"inline_keyboard": [[
        btn("Refresh Activity", callback_data="adm:activity", style="primary", emoji="swap"),
        btn("Admin Home", callback_data="adm:home", style="success", emoji="shield"),
    ]]}
    return text, markup


def render_admin_tunnel() -> tuple[str, dict]:
    with tunnel_lock:
        running = tunnel_state["running"]
        url = tunnel_state["url"]
        status = tunnel_state["status"]

    text = (
        f"{ce('rocket')} <b>CLOUDFLARE TUNNEL MANAGER</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{ce('laptop')} <b>Status:</b> {html_mod.escape(status)}\n"
        f"{ce('globe')} <b>Engine HTTPS URL:</b>\n<code>{html_mod.escape(url or 'Not active (Direct Hosting Mode)')}</code>\n\n"
        f"<i>Exposes port {SERVER_PORT} if you don't have a direct HTTPS server URL.</i>"
    )
    rows = []
    if url:
        rows.append([btn("Open Engine URL", url=url, style="primary", emoji="up_right")])
    rows.append([
        btn("Start / Restart Tunnel" if running else "Start Tunnel", callback_data="adm:tunnel_start", style="success", emoji="rocket"),
        btn("Stop Tunnel", callback_data="adm:tunnel_stop", style="danger", emoji="chart_down"),
    ])
    rows.append([
        btn("Refresh", callback_data="adm:tunnel", style="primary", emoji="swap"),
        btn("Admin Home", callback_data="adm:home", style="primary", emoji="shield"),
    ])
    return text, {"inline_keyboard": rows}


def render_admin_edit() -> tuple[str, dict]:
    cfg = get_settings()
    maint = "ON" if cfg["maintenance_mode"] == "1" else "OFF"
    reg = "OPEN" if cfg["allow_registration"] == "1" else "CLOSED"
    text = (
        f"{ce('edit')} <b>WEBSITE SETTINGS EDITOR</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{ce('tag')} <b>Site Name:</b> {html_mod.escape(cfg['site_name'])}\n"
        f"{ce('tools')} <b>Developer TG:</b> {html_mod.escape(cfg['dev_tg'])}\n"
        f"{ce('bulb')} <b>Hero Text:</b> {html_mod.escape(cfg['hero_subtitle'][:80])}...\n"
        f"{ce('receipt')} <b>Footer:</b> {html_mod.escape(cfg['footer_text'])}\n"
        f"{ce('shield')} <b>Maintenance Mode:</b> {maint}\n"
        f"{ce('inbox')} <b>New User Signup:</b> {reg}"
    )
    markup = {"inline_keyboard": [
        [
            btn("Edit Site Name", callback_data="adm:set:site_name", style="primary", emoji="edit"),
            btn("Edit Footer", callback_data="adm:set:footer_text", style="primary", emoji="edit"),
        ],
        [
            btn("Edit Hero Text", callback_data="adm:set:hero_subtitle", style="primary", emoji="bulb"),
            btn("Edit Dev TG", callback_data="adm:set:dev_tg", style="primary", emoji="tools"),
        ],
        [
            btn(f"Maintenance: {maint}", callback_data="adm:toggle:maintenance_mode", style="danger" if maint == "ON" else "success", emoji="warn"),
            btn(f"Signup: {reg}", callback_data="adm:toggle:allow_registration", style="success" if reg == "OPEN" else "danger", emoji="user"),
        ],
        [
            btn("Clear Number Cache", callback_data="adm:clear_cache", style="danger", emoji="chart_down"),
            btn("Admin Home", callback_data="adm:home", style="success", emoji="shield"),
        ],
    ]}
    return text, markup


def handle_admin_callback(cq: dict):
    global admin_pending_input
    cq_id = cq["id"]
    from_id = str(cq["from"]["id"])
    data = cq.get("data", "")
    msg = cq.get("message") or {}
    chat_id = msg.get("chat", {}).get("id", from_id)
    msg_id = msg.get("message_id")

    if from_id != ADMIN_TG_ID:
        tg_raw("answerCallbackQuery", {"callback_query_id": cq_id, "text": "Access Denied: Admin Only!", "show_alert": True})
        return

    tg_raw("answerCallbackQuery", {"callback_query_id": cq_id})

    if data == "adm:home":
        admin_pending_input = None
        txt, mk = render_admin_home()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:users:"):
        txt, mk = render_admin_users(int(data.split(":")[-1]))
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:user:"):
        txt, mk = render_admin_user_detail(data.split(":")[-1])
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:ban:"):
        uid = data.split(":")[-1]
        set_user_banned(uid, True)
        txt, mk = render_admin_user_detail(uid)
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:unban:"):
        uid = data.split(":")[-1]
        set_user_banned(uid, False)
        txt, mk = render_admin_user_detail(uid)
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:unlink_wa:"):
        uid = data.split(":")[-1]
        ws_id = f"tg_{uid}"
        rt = get_runtime(ws_id, uid)
        rt["connected"] = False
        rt["me"] = ""
        if active_engine_mode == "baileys":
            send_node_cmd({"cmd": "reset", "ws_id": ws_id}, wait_resp=False)
        log_activity(ADMIN_TG_ID, "ADMIN_UNLINK_WA", f"Unlinked WA for {uid}")
        notify_ws(ws_id)
        txt, mk = render_admin_user_detail(uid)
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:unblock_otp:"):
        uid = data.split(":")[-1]
        clear_user_otp_block(uid)
        tg_send(chat_id, f"{ce('heart')} OTP spam block cleared for <code>{uid}</code>.")
    elif data.startswith("adm:reset_key:"):
        uid = data.split(":")[-1]
        regenerate_user_apikey(uid)
        log_activity(ADMIN_TG_ID, "ADMIN_RESET_KEY", f"Reset API key for {uid}")
        txt, mk = render_admin_user_detail(uid)
        tg_edit(chat_id, msg_id, txt, mk)
    elif data == "adm:activity":
        txt, mk = render_admin_activity()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data == "adm:tunnel":
        txt, mk = render_admin_tunnel()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data == "adm:tunnel_start":
        start_tunnel(notify_admin=True)
        txt, mk = render_admin_tunnel()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data == "adm:tunnel_stop":
        stop_tunnel()
        txt, mk = render_admin_tunnel()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data == "adm:edit":
        admin_pending_input = None
        txt, mk = render_admin_edit()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:toggle:"):
        key = data.split(":")[-1]
        cfg = get_settings()
        update_setting(key, "0" if cfg.get(key) == "1" else "1")
        txt, mk = render_admin_edit()
        tg_edit(chat_id, msg_id, txt, mk)
    elif data.startswith("adm:set:"):
        key = data.split(":")[-1]
        admin_pending_input = {"action": "set_setting", "key": key}
        tg_send(chat_id, f"{ce('edit')} Send the new value for <b>{key}</b> (or send /cancel):")
    elif data == "adm:broadcast":
        admin_pending_input = {"action": "broadcast"}
        tg_send(chat_id, f"{ce('outbox')} Send the broadcast message (HTML supported) to deliver to all users (or /cancel):")
    elif data == "adm:search_user":
        admin_pending_input = {"action": "search_user"}
        tg_send(chat_id, f"{ce('scope')} Send the Telegram ID, Gmail, or @username to inspect (or /cancel):")
    elif data == "adm:clear_cache":
        with cache_lock:
            mem_cache.clear()
        with db_lock:
            conn = sqlite3.connect(PLATFORM_DB)
            conn.execute("DELETE FROM number_cache")
            conn.commit()
            conn.close()
        log_activity(ADMIN_TG_ID, "ADMIN_CLEAR_CACHE", "Cleared all cached numbers")
        tg_send(chat_id, f"{ce('heart')} Number cache cleared successfully!")


def process_admin_text_input(chat_id: str, text: str) -> bool:
    global admin_pending_input
    if text == "/cancel":
        admin_pending_input = None
        tg_send(chat_id, f"{ce('shield')} Action cancelled.", reply_markup=admin_reply_keyboard())
        return True
    if text in ("/admin", "Admin Panel"):
        admin_pending_input = None
        txt, mk = render_admin_home()
        tg_send(chat_id, txt, reply_markup=mk)
        return True
    if text == "All Users":
        admin_pending_input = None
        txt, mk = render_admin_users(0)
        tg_send(chat_id, txt, reply_markup=mk)
        return True
    if text == "Live Activity":
        admin_pending_input = None
        txt, mk = render_admin_activity()
        tg_send(chat_id, txt, reply_markup=mk)
        return True
    if text == "Tunnel Link":
        admin_pending_input = None
        txt, mk = render_admin_tunnel()
        tg_send(chat_id, txt, reply_markup=mk)
        return True
    if text == "Edit Website":
        admin_pending_input = None
        txt, mk = render_admin_edit()
        tg_send(chat_id, txt, reply_markup=mk)
        return True
    if text == "Broadcast":
        admin_pending_input = {"action": "broadcast"}
        tg_send(chat_id, f"{ce('outbox')} Send the broadcast message to all users (or /cancel):")
        return True

    if admin_pending_input:
        act = admin_pending_input["action"]
        if act == "set_setting":
            key = admin_pending_input["key"]
            admin_pending_input = None
            update_setting(key, text)
            txt, mk = render_admin_edit()
            tg_send(chat_id, f"{ce('heart')} Updated <b>{key}</b>!")
            tg_send(chat_id, txt, reply_markup=mk)
            return True
        if act == "search_user":
            admin_pending_input = None
            u = get_tg_user_by_identifier(text)
            if not u:
                tg_send(chat_id, f"{ce('warn')} User <code>{html_mod.escape(text)}</code> not found.")
                return True
            txt, mk = render_admin_user_detail(u["tg_id"])
            tg_send(chat_id, txt, reply_markup=mk)
            return True
        if act == "broadcast":
            admin_pending_input = None
            uids = get_all_user_ids()
            sent, fail = 0, 0
            for uid in uids:
                res = tg_send(uid, f"{ce('chat')} <b>MINO ANNOUNCEMENT</b>\n━━━━━━━━━━━━━━━━━━━━━━\n{text}")
                if res.get("ok"):
                    sent += 1
                else:
                    fail += 1
                time.sleep(0.05)
            log_activity(ADMIN_TG_ID, "ADMIN_BROADCAST", f"Sent={sent}, Failed={fail}")
            tg_send(chat_id, f"{ce('outbox')} Broadcast completed!\nSent: <b>{sent}</b> | Failed: <b>{fail}</b>")
            return True
    return False


def tg_poller_loop():
    me = tg_raw("getMe")
    if me.get("ok") and me.get("result"):
        tg_bot_info["username"] = me["result"].get("username", "")
        tg_bot_info["first_name"] = me["result"].get("first_name", "MINO Bot")
        tg_bot_info["ready"] = True
        print(f"[+] Telegram Bot Ready: @{tg_bot_info['username']}")
        tg_raw("setMyCommands", {
            "commands": [
                {"command": "start", "description": "Verify Account / Get OTP"},
                {"command": "id", "description": "Show your Telegram ID"},
                {"command": "admin", "description": "Admin Control Panel (Owner Only)"},
            ]
        })

    tg_raw("deleteWebhook", {"drop_pending_updates": False})
    offset = 0

    while True:
        try:
            res = tg_raw("getUpdates", {"offset": offset, "timeout": 20, "allowed_updates": ["message", "callback_query"]}, timeout=25)
            if not res.get("ok"):
                time.sleep(3)
                continue

            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                if "callback_query" in upd:
                    handle_admin_callback(upd["callback_query"])
                    continue

                msg = upd.get("message") or {}
                frm = msg.get("from") or {}
                if not frm or frm.get("is_bot"):
                    continue

                tg_id = str(frm["id"])
                uname = frm.get("username", "")
                fname = frm.get("first_name", "User")
                text = (msg.get("text") or "").strip()

                cfg = get_settings()
                existing = get_tg_user_by_identifier(tg_id)
                if not existing and cfg["allow_registration"] != "1" and tg_id != ADMIN_TG_ID:
                    tg_send(tg_id, f"{ce('warn')} New user registration is currently closed by Admin.")
                    continue

                upsert_tg_user(tg_id, uname, fname)

                if tg_id == ADMIN_TG_ID:
                    if text == "/start":
                        txt, mk = render_admin_home()
                        tg_send(tg_id, f"{ce('shield')} <b>Welcome Admin!</b> Keyboard menu enabled below.", reply_markup=admin_reply_keyboard())
                        tg_send(tg_id, txt, reply_markup=mk)
                        continue
                    if process_admin_text_input(tg_id, text):
                        continue
                elif text.startswith("/admin"):
                    tg_send(tg_id, f"{ce('warn')} <b>Access Denied.</b> This command is restricted to the platform Administrator.")
                    continue

                if text.startswith("/start"):
                    parts = text.split(maxsplit=1)
                    arg = parts[1].strip() if len(parts) > 1 else ""
                    if arg.startswith("login_"):
                        nonce = arg[6:].strip()
                        with otp_lock:
                            if nonce in login_nonces:
                                login_nonces[nonce]["tg_id"] = tg_id
                                login_nonces[nonce]["username"] = uname
                                login_nonces[nonce]["first_name"] = fname
                        ok, _, status_msg = send_login_otp(tg_id, uname, fname, title_lbl="Verification Code")
                        if not ok:
                            tg_send(tg_id, f"{ce('warn')} {html_mod.escape(status_msg)}")
                    else:
                        welcome = (
                            f"{ce('shield')} <b>Welcome to {html_mod.escape(cfg['site_name'])}</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{ce('heart')} Your Telegram account is ready for verification.\n"
                            f"{ce('id_badge')} <b>Telegram ID:</b> <code>{tg_id}</code>\n"
                            f"{ce('user')} <b>Username:</b> {'@' + html_mod.escape(uname) if uname else 'Not set'}\n\n"
                            f"Enter your Telegram ID (<code>{tg_id}</code>) on the website to verify your account.\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━\n"
                            f"{ce('tools')} Developer: {html_mod.escape(cfg['dev_tg'])}"
                        )
                        tg_send(tg_id, welcome)
                elif text.startswith("/id"):
                    tg_send(tg_id, f"{ce('id_badge')} Your Telegram ID: <code>{tg_id}</code>")
        except Exception as e:
            print(f"[!] TG Poller error: {e}")
            time.sleep(3)


# ---------- Per-User Runtime & SSE ----------
def get_runtime(ws_id: str, tg_id: str) -> dict:
    with rt_lock:
        if ws_id not in user_runtimes:
            user = get_tg_user_by_identifier(tg_id) or upsert_tg_user(tg_id)
            user_runtimes[ws_id] = {
                "ws_id": ws_id,
                "tg_id": tg_id,
                "api_key": user["api_key"],
                "connected": False,
                "ensure_sent": False,
                "me": "",
                "qr_b64": None,
                "pair_code": None,
                "status_text": engine_status_msg,
                "error_banner": "",
                "logs": [],
                "job": {
                    "running": False, "stop_requested": False,
                    "total": 0, "checked": 0, "active": 0, "inactive": 0,
                    "errors": 0, "cached_hits": 0, "elapsed_ms": 0, "speed_nps": 0,
                    "message": "Ready", "results": [],
                },
            }
        rt = user_runtimes[ws_id]

    if node_ready and not rt["ensure_sent"] and not rt["connected"]:
        rt["ensure_sent"] = True
        send_node_cmd({"cmd": "ensure", "ws_id": ws_id}, wait_resp=False)
    return rt


def notify_ws(ws_id: str):
    with sse_cond:
        sse_versions[ws_id] = sse_versions.get(ws_id, 0) + 1
        sse_cond.notify_all()


def broadcast_all_sse():
    with rt_lock:
        keys = list(user_runtimes.keys())
    with sse_cond:
        for k in keys:
            sse_versions[k] = sse_versions.get(k, 0) + 1
        sse_cond.notify_all()


def set_global_engine_status(msg: str, is_error: bool = False):
    global engine_status_msg
    engine_status_msg = msg
    ts = time.strftime("%H:%M:%S")
    with rt_lock:
        for rt in user_runtimes.values():
            if not rt["connected"] and not rt["qr_b64"]:
                rt["status_text"] = msg
                if is_error:
                    rt["error_banner"] = msg
            rt["logs"].append(f"[{ts}] {msg}")
            if len(rt["logs"]) > 60:
                del rt["logs"][:-60]
    broadcast_all_sse()


def add_ws_log(ws_id: str, tg_id: str, msg: str):
    ts = time.strftime("%H:%M:%S")
    rt = get_runtime(ws_id, tg_id)
    rt["logs"].append(f"[{ts}] {msg}")
    if len(rt["logs"]) > 60:
        del rt["logs"][:-60]
    notify_ws(ws_id)


def make_qr_b64(qr_data: str | bytes) -> str:
    if isinstance(qr_data, (bytes, bytearray)) and qr_data.startswith(b"\x89PNG"):
        return base64.b64encode(qr_data).decode("ascii")
    buf = io.BytesIO()
    segno.make_qr(qr_data).save(buf, kind="png", scale=6, border=2)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ---------- Baileys Multi-Session Node Engine ----------
def ensure_baileys_installed():
    pkg_json_path = os.path.join(ENGINE_DIR, "package.json")
    with open(pkg_json_path, "w", encoding="utf-8") as f:
        json.dump({"name": "mino-wa-engine", "version": "1.0.0", "type": "module", "dependencies": {"baileys": "^7.2.0"}}, f, indent=2)
    with open(os.path.join(ENGINE_DIR, "manager.mjs"), "w", encoding="utf-8") as f:
        f.write(MANAGER_MJS.strip() + "\n")

    baileys_pkg = os.path.join(ENGINE_DIR, "node_modules", "baileys", "package.json")
    need_install = True
    if os.path.isfile(baileys_pkg):
        try:
            with open(baileys_pkg, "r", encoding="utf-8") as f:
                ver = json.load(f).get("version", "")
            if ver.startswith("7."):
                need_install = False
        except Exception:
            need_install = True

    if need_install:
        set_global_engine_status("Installing Baileys v7 WhatsApp engine (20-45s)...")
        print("[*] Auto-installing Baileys v7 WhatsApp engine...")
        shutil.rmtree(os.path.join(ENGINE_DIR, "node_modules"), ignore_errors=True)
        lock_file = os.path.join(ENGINE_DIR, "package-lock.json")
        if os.path.exists(lock_file):
            try:
                os.remove(lock_file)
            except Exception:
                pass
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        proc = subprocess.run([npm_cmd, "install", "--no-audit", "--no-fund"], cwd=ENGINE_DIR, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "npm install failed")[-400:])
        print("[+] Baileys v7 installed successfully!")


def send_node_cmd(payload: dict, wait_resp: bool = True, timeout: float = 30.0) -> dict:
    global node_proc
    if node_proc is None or node_proc.poll() is not None or node_proc.stdin is None:
        return {"ok": False, "error": engine_status_msg or "WhatsApp engine is still starting."}

    req_id = secrets.token_hex(8)
    payload["req_id"] = req_id
    ev = threading.Event()
    if wait_resp:
        with pending_lock:
            pending_requests[req_id] = {"event": ev, "data": None}

    try:
        node_proc.stdin.write(json.dumps(payload) + "\n")
        node_proc.stdin.flush()
    except Exception as e:
        if wait_resp:
            with pending_lock:
                pending_requests.pop(req_id, None)
        return {"ok": False, "error": str(e)}

    if not wait_resp:
        return {"ok": True}
    if not ev.wait(timeout):
        with pending_lock:
            pending_requests.pop(req_id, None)
        return {"ok": False, "error": "Engine request timed out."}

    with pending_lock:
        entry = pending_requests.pop(req_id, None)
    return entry["data"] if entry and entry["data"] else {"ok": False, "error": "Empty response"}


def node_reader_loop(proc: subprocess.Popen):
    global node_ready
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            print(f"[Node] {line}")
            set_global_engine_status(f"Engine: {line[:180]}", is_error=("error" in line.lower() or "err_" in line.lower()))
            continue

        mtype = msg.get("type")
        if mtype == "ready":
            node_ready = True
            set_global_engine_status("WhatsApp engine ready. Generating QR...")
            with rt_lock:
                items = list(user_runtimes.items())
            for w_id, rt in items:
                rt["ensure_sent"] = True
                send_node_cmd({"cmd": "ensure", "ws_id": w_id}, wait_resp=False)
            continue

        if mtype == "global_log":
            set_global_engine_status(msg.get("msg", ""))
            continue

        if mtype == "resp":
            req_id = msg.get("req_id")
            with pending_lock:
                if req_id in pending_requests:
                    pending_requests[req_id]["data"] = msg
                    pending_requests[req_id]["event"].set()
            continue

        ws_id = msg.get("ws_id", "")
        if not ws_id.startswith("tg_"):
            continue
        tg_id = ws_id[3:]
        rt = get_runtime(ws_id, tg_id)

        if mtype == "qr":
            rt["connected"] = False
            rt["qr_b64"] = make_qr_b64(msg.get("qr", ""))
            rt["error_banner"] = ""
            if not rt["pair_code"]:
                rt["status_text"] = "QR ready! Scan in WhatsApp or request a phone link code."
            add_ws_log(ws_id, tg_id, "QR ready for linking.")
        elif mtype == "connected":
            rt["connected"] = True
            rt["qr_b64"] = None
            rt["pair_code"] = None
            rt["error_banner"] = ""
            rt["me"] = msg.get("me", "WhatsApp Account")
            rt["status_text"] = f"Connected as {rt['me']}"
            log_activity(tg_id, "WA_LINKED", rt["me"])
            add_ws_log(ws_id, tg_id, f"Connected as {rt['me']}")
        elif mtype == "disconnected":
            rt["connected"] = False
            rt["status_text"] = f"Disconnected ({msg.get('code', '')}). Reconnecting..."
            add_ws_log(ws_id, tg_id, f"Disconnected ({msg.get('code', '')}): {msg.get('reason', '')}")
        elif mtype == "logged_out":
            rt["connected"] = False
            rt["me"] = ""
            rt["qr_b64"] = None
            rt["pair_code"] = None
            rt["status_text"] = "Generating fresh session for linking..."
            log_activity(tg_id, "WA_UNLINKED", "WhatsApp session cleared")
            add_ws_log(ws_id, tg_id, f"Session reset: {msg.get('reason', '')}")
        elif mtype == "log":
            add_ws_log(ws_id, tg_id, msg.get("msg", ""))
        notify_ws(ws_id)


def start_baileys_loop():
    global node_proc, node_ready, active_engine_mode
    while True:
        node_ready = False
        try:
            set_global_engine_status("Checking Node.js 22+ runtime...")
            if not ensure_nodejs():
                active_engine_mode = "none"
                set_global_engine_status("Node.js 18+ not found. Please install Node.js 20+.", is_error=True)
                time.sleep(10)
                continue

            active_engine_mode = "baileys"
            ensure_baileys_installed()
            set_global_engine_status("Starting WhatsApp WebSocket manager...")
            proc = subprocess.Popen(
                ["node", "manager.mjs", SESSIONS_DIR],
                cwd=ENGINE_DIR,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            node_proc = proc
            threading.Thread(target=node_reader_loop, args=(proc,), daemon=True).start()
            rc = proc.wait()
            node_ready = False
            set_global_engine_status(f"WhatsApp engine exited ({rc}). Restarting...", is_error=True)
        except Exception as e:
            node_ready = False
            print(f"[!] Baileys error: {e}")
            set_global_engine_status(f"Engine error: {e}", is_error=True)
        time.sleep(3)


def init_engine():
    threading.Thread(target=start_baileys_loop, daemon=True).start()


# ---------- Unlimited High-Speed Checker ----------
def normalize_number(raw: str, default_cc: str = "880") -> str | None:
    cleaned = re.sub(r"[^\d+]", "", (raw or "").strip())
    if not cleaned:
        return None
    cc = re.sub(r"\D", "", default_cc or "")
    if cleaned.startswith("+"):
        digits = re.sub(r"\D", "", cleaned)
        return f"+{digits}" if len(digits) >= 7 else None
    if cleaned.startswith("00"):
        digits = re.sub(r"\D", "", cleaned[2:])
        return f"+{digits}" if len(digits) >= 7 else None
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 6:
        return None
    if cc:
        if digits.startswith("0"):
            return f"+{cc}{digits.lstrip('0')}"
        if digits.startswith(cc) and len(digits) > len(cc) + 6:
            return f"+{digits}"
        return f"+{cc}{digits}"
    return f"+{digits}"


def live_batch_query(ws_id: str, items: list[tuple[str, str]]) -> list[dict]:
    if not items:
        return []
    if active_engine_mode == "baileys":
        digits_list = [re.sub(r"\D", "", fmt) for _, fmt in items]
        resp = send_node_cmd({"cmd": "check_batch", "ws_id": ws_id, "digits_list": digits_list}, wait_resp=True, timeout=25.0)
        if resp.get("ok"):
            found_map: dict[str, str] = resp.get("found", {})
            out, cache_entries = [], []
            for (raw, fmt), d in zip(items, digits_list):
                if d in found_map:
                    jid = found_map[d]
                    out.append({"raw": raw, "formatted": fmt, "whatsapp": True, "status": "Available", "jid": jid, "cached": False})
                    cache_entries.append((fmt, True, jid))
                else:
                    out.append({"raw": raw, "formatted": fmt, "whatsapp": False, "status": "Not Available", "jid": "-", "cached": False})
                    cache_entries.append((fmt, False, "-"))
            save_cache_batch(cache_entries)
            return out

        if len(items) > 25 and "not linked" not in resp.get("error", "").lower():
            mid = len(items) // 2
            return live_batch_query(ws_id, items[:mid]) + live_batch_query(ws_id, items[mid:])

        err = resp.get("error", "Query error")
        return [{"raw": raw, "formatted": fmt, "whatsapp": None, "status": "Error", "jid": err, "cached": False} for raw, fmt in items]

    return [{"raw": raw, "formatted": fmt, "whatsapp": None, "status": "Error", "jid": engine_status_msg, "cached": False} for raw, fmt in items]


def fast_check_numbers(ws_id: str, parsed: list[tuple[str, str]], batch_size: int = 300, concurrency: int = 6, use_cache: bool = True, on_progress=None) -> list[dict]:
    results_map: dict[int, dict] = {}
    uncached: list[tuple[int, str, str]] = []

    if use_cache:
        with cache_lock:
            for idx, (raw, fmt) in enumerate(parsed):
                hit = mem_cache.get(fmt)
                if hit is not None:
                    ex, jid = hit
                    results_map[idx] = {
                        "raw": raw, "formatted": fmt, "whatsapp": ex,
                        "status": "Available" if ex else "Not Available", "jid": jid, "cached": True,
                    }
                else:
                    uncached.append((idx, raw, fmt))
    else:
        uncached = [(idx, raw, fmt) for idx, (raw, fmt) in enumerate(parsed)]

    if on_progress and results_map:
        on_progress(list(results_map.values()))

    if uncached:
        chunks = [uncached[i : i + batch_size] for i in range(0, len(uncached), batch_size)]

        def run_chunk(chunk):
            res_list = live_batch_query(ws_id, [(r, f) for _, r, f in chunk])
            out = []
            for (orig_idx, _, _), r_obj in zip(chunk, res_list):
                results_map[orig_idx] = r_obj
                out.append(r_obj)
            return out

        with ThreadPoolExecutor(max_workers=max(1, min(8, concurrency))) as pool:
            for batch_res in pool.map(run_chunk, chunks):
                if on_progress and on_progress(batch_res):
                    break

    increment_user_checks(ws_id[3:], len(results_map))
    return [results_map[i] for i in range(len(parsed)) if i in results_map]


def ui_bulk_worker(ws_id: str, parsed: list[tuple[str, str]], batch_size: int, concurrency: int, use_cache: bool):
    tg_id = ws_id[3:]
    rt = get_runtime(ws_id, tg_id)
    job = rt["job"]
    t0 = time.time()

    def progress_cb(new_items: list[dict]) -> bool:
        if job["stop_requested"]:
            return True
        for r in new_items:
            job["results"].append(r)
            job["checked"] += 1
            if r["cached"]:
                job["cached_hits"] += 1
            if r["status"] == "Available":
                job["active"] += 1
            elif r["status"] == "Not Available":
                job["inactive"] += 1
            else:
                job["errors"] += 1
        elapsed = max(0.001, time.time() - t0)
        job["elapsed_ms"] = int(elapsed * 1000)
        job["speed_nps"] = round(job["checked"] / elapsed, 1)
        job["message"] = f"Checking {job['checked']}/{job['total']} ({job['speed_nps']} num/s)"
        notify_ws(ws_id)
        return False

    try:
        fast_check_numbers(ws_id, parsed, batch_size=batch_size, concurrency=concurrency, use_cache=use_cache, on_progress=progress_cb)
        elapsed = max(0.001, time.time() - t0)
        job["elapsed_ms"] = int(elapsed * 1000)
        job["speed_nps"] = round(job["checked"] / elapsed, 1)
        job["message"] = (
            "Stopped by user." if job["stop_requested"]
            else f"Done: {job['checked']} numbers in {elapsed:.2f}s ({job['speed_nps']} num/s)"
        )
        log_activity(tg_id, "BULK_CHECK", f"Checked {job['checked']} numbers ({job['active']} active)")
    finally:
        job["running"] = False
        notify_ws(ws_id)


# ---------- Auth & CORS Helpers ----------
@app.after_request
def add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Key"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


def current_auth_user() -> dict | None:
    return get_session_user(request.cookies.get("mino_session"))


def client_ip() -> str:
    return (
        request.headers.get("CF-Connecting-IP", "").strip()
        or request.headers.get("X-Real-IP", "").strip()
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or request.remote_addr
        or ""
    )


def set_session_cookie(resp, token: str):
    resp.set_cookie("mino_session", token, max_age=86400 * 30, httponly=True, samesite="Lax", path="/")
    return resp


def build_user_payload(user: dict) -> dict:
    tg_id = user["tg_id"]
    ws_id = f"tg_{tg_id}"
    rt = get_runtime(ws_id, tg_id)
    job = rt["job"]
    cfg = get_settings()
    with cache_lock:
        c_size = len(mem_cache)
    return {
        "authenticated": True,
        "settings": cfg,
        "user": {
            "tg_id": tg_id,
            "username": user["username"],
            "first_name": user["first_name"],
            "email": user.get("email", ""),
            "is_admin": tg_id == ADMIN_TG_ID,
        },
        "api_key": rt["api_key"],
        "cache_count": c_size,
        "wa": {
            "connected": rt["connected"],
            "engine": "Baileys v7 Engine" if active_engine_mode == "baileys" and node_ready else engine_status_msg,
            "engine_ready": bool(node_ready),
            "me": rt["me"],
            "qr_b64": rt["qr_b64"],
            "pair_code": rt["pair_code"],
            "status_text": rt["status_text"],
            "error_banner": rt["error_banner"],
        },
        "logs": list(rt["logs"][-40:]),
        "job": {
            "running": job["running"], "total": job["total"], "checked": job["checked"],
            "active": job["active"], "inactive": job["inactive"], "errors": job["errors"],
            "cached_hits": job["cached_hits"], "elapsed_ms": job["elapsed_ms"],
            "speed_nps": job["speed_nps"], "message": job["message"],
            "results": job["results"][-500:],
        },
    }


def resolve_api_user() -> dict | None:
    key = (
        request.args.get("key")
        or request.headers.get("X-API-Key")
        or (request.headers.get("Authorization", "").replace("Bearer ", "").strip())
    )
    if not key and request.is_json:
        body = request.get_json(silent=True) or {}
        key = body.get("key")
    return find_user_by_apikey(str(key or ""))


# ---------- Public Auth Routes (Sign In + Create Account + Reset + Quick TG) ----------
@app.route("/")
def index():
    return Response(load_frontend_html(), mimetype="text/html")


@app.route("/api/health-ping", methods=["GET"])
def api_health_ping():
    return jsonify({"ok": True, "engine": active_engine_mode, "ready": node_ready})


@app.route("/api/auth/init-login", methods=["GET"])
def api_auth_init_login():
    cfg = get_settings()
    user = current_auth_user()
    if user:
        if cfg["maintenance_mode"] == "1" and user["tg_id"] != ADMIN_TG_ID:
            return jsonify({"ok": True, "authenticated": False, "maintenance": True, "settings": cfg})
        return jsonify({"ok": True, "authenticated": True, "user": user, "settings": cfg})

    nonce = secrets.token_hex(8)
    with otp_lock:
        cutoff = time.time() - 600
        for k in [k for k, v in login_nonces.items() if v["created_at"] < cutoff]:
            login_nonces.pop(k, None)
        login_nonces[nonce] = {"tg_id": None, "username": "", "first_name": "", "created_at": time.time()}

    bot_u = tg_bot_info["username"]
    return jsonify({
        "ok": True, "authenticated": False,
        "maintenance": cfg["maintenance_mode"] == "1",
        "settings": cfg, "nonce": nonce, "bot_username": bot_u,
        "deep_link": f"https://t.me/{bot_u}?start=login_{nonce}" if bot_u else "",
    })


@app.route("/api/auth/check-nonce", methods=["GET"])
def api_auth_check_nonce():
    nonce = request.args.get("nonce", "").strip()
    with otp_lock:
        entry = login_nonces.get(nonce)
    if not entry or not entry.get("tg_id"):
        return jsonify({"ok": True, "linked": False})
    return jsonify({
        "ok": True, "linked": True,
        "tg_id": entry["tg_id"],
        "username": entry.get("username", ""),
        "first_name": entry.get("first_name", ""),
    })


@app.route("/api/auth/login-password", methods=["POST"])
def api_auth_login_password():
    cfg = get_settings()
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip()
    password = str(data.get("password", ""))

    if not valid_email(email) or not password:
        return jsonify({"ok": False, "error": "Please enter a valid Gmail address and password."}), 400

    user = get_user_by_email(email)
    if not user or not user.get("password_hash") or not verify_password(password, user["password_hash"]):
        return jsonify({"ok": False, "error": "Invalid Gmail or password."}), 401
    if user.get("is_banned"):
        return jsonify({"ok": False, "error": "Your account has been suspended by the Administrator."}), 403
    if cfg["maintenance_mode"] == "1" and user["tg_id"] != ADMIN_TG_ID:
        return jsonify({"ok": False, "error": "Website is currently under maintenance."}), 503

    token = create_web_session(user["tg_id"])
    get_runtime(f"tg_{user['tg_id']}", user["tg_id"])
    log_activity(user["tg_id"], "LOGIN_GMAIL", f"Signed in with {user['email']}")
    resp = make_response(jsonify({"ok": True}))
    return set_session_cookie(resp, token)


@app.route("/api/auth/send-otp", methods=["POST"])
def api_auth_send_otp():
    cfg = get_settings()
    data = request.get_json(silent=True) or {}
    ident = str(data.get("tg_identifier", "")).strip()
    purpose = str(data.get("purpose", "")).strip()
    email = str(data.get("email", "")).strip()

    if not ident:
        return jsonify({"ok": False, "error": "Please enter your Telegram ID or @username."}), 400

    if purpose == "signup":
        if email:
            if not valid_email(email):
                return jsonify({"ok": False, "error": "Please enter a valid Gmail/Email address."}), 400
            if get_user_by_email(email):
                return jsonify({"ok": False, "error": "This Gmail is already registered. Please Sign In instead."}), 400

    user = get_tg_user_by_identifier(ident)
    if user and purpose == "signup" and user.get("email_lower"):
        return jsonify({"ok": False, "error": "This Telegram account already has a registered Gmail. Please Sign In or Reset Password."}), 400

    if cfg["maintenance_mode"] == "1" and (not user or user["tg_id"] != ADMIN_TG_ID) and ident != ADMIN_TG_ID:
        return jsonify({"ok": False, "error": "Website is currently under maintenance."}), 503

    if not user:
        if cfg["allow_registration"] != "1" and ident != ADMIN_TG_ID:
            return jsonify({"ok": False, "error": "New registrations are currently closed."}), 403
        if ident.isdigit():
            user = upsert_tg_user(ident)
        else:
            bot_u = tg_bot_info["username"]
            return jsonify({"ok": False, "error": f"Please start @{bot_u} in Telegram first or tap the Telegram Bot button above."}), 400

    title_lbl = "Account Verification Code" if purpose == "signup" else "Your Fresh Login OTP"
    ok, retry_s, msg = send_login_otp(user["tg_id"], user["username"], user["first_name"], client_ip(), title_lbl=title_lbl)
    if not ok:
        return jsonify({"ok": False, "retry_after": retry_s, "error": msg}), (429 if retry_s > 0 else 400)
    return jsonify({"ok": True, "tg_id": user["tg_id"], "cooldown": retry_s, "message": msg})


@app.route("/api/auth/register", methods=["POST"])
def api_auth_register():
    cfg = get_settings()
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip()
    password = str(data.get("password", ""))
    ident = str(data.get("tg_identifier", "")).strip()
    otp_code = str(data.get("otp", "")).strip()

    if not valid_email(email):
        return jsonify({"ok": False, "error": "Please enter a valid Gmail/Email address."}), 400
    if len(password) < 6:
        return jsonify({"ok": False, "error": "Password must be at least 6 characters long."}), 400
    if get_user_by_email(email):
        return jsonify({"ok": False, "error": "This Gmail is already registered. Please Sign In."}), 400

    user = get_tg_user_by_identifier(ident)
    if not user:
        return jsonify({"ok": False, "error": "Telegram account not found. Request a Telegram verification code first."}), 400
    if user.get("is_banned"):
        return jsonify({"ok": False, "error": "Your account has been banned by the Administrator."}), 403
    if user.get("email_lower"):
        return jsonify({"ok": False, "error": "This Telegram account is already linked to a Gmail. Please Sign In."}), 400
    if cfg["maintenance_mode"] == "1" and user["tg_id"] != ADMIN_TG_ID:
        return jsonify({"ok": False, "error": "Website is currently under maintenance."}), 503
    if cfg["allow_registration"] != "1" and user["tg_id"] != ADMIN_TG_ID:
        return jsonify({"ok": False, "error": "New registrations are currently closed by Admin."}), 403

    ok, retry_s, msg = verify_login_otp(user["tg_id"], otp_code, client_ip())
    if not ok:
        return jsonify({"ok": False, "retry_after": retry_s, "error": msg}), (429 if retry_s > 0 else 400)

    set_user_credentials(user["tg_id"], email, password, name)
    token = create_web_session(user["tg_id"])
    get_runtime(f"tg_{user['tg_id']}", user["tg_id"])
    log_activity(user["tg_id"], "REGISTER", f"Account created ({email})")

    resp = make_response(jsonify({"ok": True}))
    return set_session_cookie(resp, token)


@app.route("/api/auth/send-reset-otp", methods=["POST"])
def api_auth_send_reset_otp():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip()
    if not valid_email(email):
        return jsonify({"ok": False, "error": "Please enter a valid Gmail address."}), 400
    user = get_user_by_email(email)
    if not user:
        return jsonify({"ok": False, "error": "No account found with this Gmail address."}), 404
    if user.get("is_banned"):
        return jsonify({"ok": False, "error": "Account is suspended by Administrator."}), 403

    ok, retry_s, msg = send_login_otp(user["tg_id"], user["username"], user["first_name"], client_ip(), title_lbl="Password Reset Code")
    if not ok:
        return jsonify({"ok": False, "retry_after": retry_s, "error": msg}), (429 if retry_s > 0 else 400)
    return jsonify({"ok": True, "cooldown": retry_s, "message": "Password reset code sent to your linked Telegram!"})


@app.route("/api/auth/reset-password", methods=["POST"])
def api_auth_reset_password():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip()
    otp_code = str(data.get("otp", "")).strip()
    new_pw = str(data.get("new_password", ""))

    if len(new_pw) < 6:
        return jsonify({"ok": False, "error": "New password must be at least 6 characters."}), 400
    user = get_user_by_email(email)
    if not user:
        return jsonify({"ok": False, "error": "Account not found."}), 404
    if user.get("is_banned"):
        return jsonify({"ok": False, "error": "Account is suspended."}), 403

    ok, retry_s, msg = verify_login_otp(user["tg_id"], otp_code, client_ip())
    if not ok:
        return jsonify({"ok": False, "retry_after": retry_s, "error": msg}), (429 if retry_s > 0 else 400)

    update_user_password(user["tg_id"], new_pw)
    token = create_web_session(user["tg_id"])
    get_runtime(f"tg_{user['tg_id']}", user["tg_id"])
    log_activity(user["tg_id"], "PASSWORD_RESET", f"Reset password via Telegram OTP ({email})")

    resp = make_response(jsonify({"ok": True}))
    return set_session_cookie(resp, token)


@app.route("/api/auth/verify-otp", methods=["POST"])
def api_auth_verify_otp():
    cfg = get_settings()
    data = request.get_json(silent=True) or {}
    ident = str(data.get("tg_identifier", "")).strip()
    otp_code = str(data.get("otp", "")).strip()

    user = get_tg_user_by_identifier(ident)
    if not user:
        return jsonify({"ok": False, "error": "Telegram account not found. Request an OTP first."}), 400
    if user.get("is_banned"):
        return jsonify({"ok": False, "error": "Your account has been banned by the Administrator."}), 403
    if cfg["maintenance_mode"] == "1" and user["tg_id"] != ADMIN_TG_ID:
        return jsonify({"ok": False, "error": "Website is currently under maintenance."}), 503

    ok, retry_s, msg = verify_login_otp(user["tg_id"], otp_code, client_ip())
    if not ok:
        return jsonify({"ok": False, "retry_after": retry_s, "error": msg}), (429 if retry_s > 0 else 400)

    token = create_web_session(user["tg_id"])
    get_runtime(f"tg_{user['tg_id']}", user["tg_id"])
    log_activity(user["tg_id"], "LOGIN_TG_OTP", "Logged in via Telegram OTP")
    resp = make_response(jsonify({"ok": True}))
    return set_session_cookie(resp, token)


@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    delete_web_session(request.cookies.get("mino_session"))
    resp = make_response(jsonify({"ok": True}))
    resp.delete_cookie("mino_session", path="/")
    return resp


# ---------- Protected User Workspace Routes ----------
@app.route("/api/status")
def api_status():
    user = current_auth_user()
    if not user:
        return jsonify({"authenticated": False}), 401
    return jsonify(build_user_payload(user))


@app.route("/api/stream")
def api_stream():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    tg_id = user["tg_id"]
    ws_id = f"tg_{tg_id}"
    get_runtime(ws_id, tg_id)

    def event_stream():
        last_ver = -1
        while True:
            with sse_cond:
                cur_ver = sse_versions.get(ws_id, 0)
                if cur_ver == last_ver:
                    sse_cond.wait(timeout=12.0)
                    cur_ver = sse_versions.get(ws_id, 0)
            if cur_ver != last_ver:
                last_ver = cur_ver
                yield f"data: {json.dumps(build_user_payload(user))}\n\n"
            else:
                yield ": keepalive\n\n"

    return Response(event_stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/pair", methods=["POST"])
def api_pair():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    tg_id = user["tg_id"]
    ws_id = f"tg_{tg_id}"
    rt = get_runtime(ws_id, tg_id)

    data = request.get_json(silent=True) or {}
    norm = normalize_number(str(data.get("phone", "")), str(data.get("cc", "")))
    if not norm:
        return jsonify({"ok": False, "error": "Please enter a valid WhatsApp phone number."}), 400

    digits = re.sub(r"\D", "", norm)
    rt["pair_code"] = None
    rt["error_banner"] = ""
    rt["status_text"] = f"Generating pairing code for +{digits}..."
    notify_ws(ws_id)

    if active_engine_mode == "baileys" and node_ready:
        resp = send_node_cmd({"cmd": "pair", "ws_id": ws_id, "phone": digits}, wait_resp=True, timeout=45.0)
        if resp.get("ok"):
            code = str(resp.get("code", ""))
            rt["pair_code"] = code
            rt["status_text"] = f"Pairing code ready for +{digits}. Enter it in WhatsApp Linked Devices."
            add_ws_log(ws_id, tg_id, f"Pairing code for +{digits}: {code}")
            notify_ws(ws_id)
            return jsonify({"ok": True, "code": code})
        err = resp.get("error", "Failed to generate pairing code.")
        rt["error_banner"] = err
        notify_ws(ws_id)
        return jsonify({"ok": False, "error": err}), 400

    return jsonify({"ok": False, "error": engine_status_msg or "WhatsApp engine starting..."}), 400


@app.route("/api/logout-wa", methods=["POST"])
def api_logout_wa():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    tg_id = user["tg_id"]
    ws_id = f"tg_{tg_id}"
    rt = get_runtime(ws_id, tg_id)
    if rt["job"]["running"]:
        return jsonify({"ok": False, "error": "Stop the running check job first."}), 400

    rt["connected"] = False
    rt["me"] = ""
    rt["qr_b64"] = None
    rt["pair_code"] = None
    rt["error_banner"] = ""
    rt["status_text"] = "Resetting WhatsApp session & generating fresh QR..."
    notify_ws(ws_id)
    if active_engine_mode == "baileys":
        send_node_cmd({"cmd": "reset", "ws_id": ws_id}, wait_resp=True, timeout=12.0)
    return jsonify({"ok": True})


@app.route("/api/regen-key", methods=["POST"])
def api_regen_key():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    new_key = regenerate_user_apikey(user["tg_id"])
    log_activity(user["tg_id"], "REGEN_API_KEY", "User regenerated API key")
    return jsonify({"ok": True, "api_key": new_key})


@app.route("/api/check", methods=["POST"])
def api_check():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    tg_id = user["tg_id"]
    ws_id = f"tg_{tg_id}"
    rt = get_runtime(ws_id, tg_id)

    if not rt["connected"]:
        return jsonify({"ok": False, "error": "Please link your WhatsApp account first."}), 400
    if rt["job"]["running"]:
        return jsonify({"ok": False, "error": "A verification job is already running."}), 400

    text_input = request.form.get("numbers_text", "")
    default_cc = request.form.get("default_cc", "880")
    use_cache = request.form.get("use_cache", "1") == "1"
    try:
        batch_size = max(10, min(1000, int(request.form.get("batch_size", "300"))))
    except ValueError:
        batch_size = 300
    try:
        concurrency = max(1, min(8, int(request.form.get("concurrency", "6"))))
    except ValueError:
        concurrency = 6

    uploaded = request.files.get("file")
    if uploaded and uploaded.filename:
        text_input += "\n" + uploaded.read().decode("utf-8", errors="ignore")

    tokens = re.split(r"[\r\n,;]+", text_input)
    seen = set()
    parsed = []
    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue
        norm = normalize_number(tok, default_cc)
        if norm and norm not in seen:
            seen.add(norm)
            parsed.append((tok, norm))

    if not parsed:
        return jsonify({"ok": False, "error": "No valid phone numbers found."}), 400

    rt["job"].update({
        "running": True, "stop_requested": False, "total": len(parsed),
        "checked": 0, "active": 0, "inactive": 0, "errors": 0, "cached_hits": 0,
        "elapsed_ms": 0, "speed_nps": 0,
        "message": f"Starting verification for {len(parsed)} numbers...", "results": [],
    })
    notify_ws(ws_id)

    threading.Thread(
        target=ui_bulk_worker,
        args=(ws_id, parsed, batch_size, concurrency, use_cache),
        daemon=True,
    ).start()
    return jsonify({"ok": True, "total": len(parsed)})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    ws_id = f"tg_{user['tg_id']}"
    get_runtime(ws_id, user["tg_id"])["job"]["stop_requested"] = True
    notify_ws(ws_id)
    return jsonify({"ok": True})


@app.route("/api/download/<mode>")
def api_download(mode: str):
    user = current_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    results = list(get_runtime(f"tg_{user['tg_id']}", user["tg_id"])["job"]["results"])
    if mode == "active":
        lines = [r["formatted"] for r in results if r["status"] == "Available"]
        return Response("\n".join(lines), mimetype="text/plain",
                        headers={"Content-Disposition": "attachment; filename=mino_whatsapp_active.txt"})
    if mode == "inactive":
        lines = [r["formatted"] for r in results if r["status"] == "Not Available"]
        return Response("\n".join(lines), mimetype="text/plain",
                        headers={"Content-Disposition": "attachment; filename=mino_whatsapp_not_found.txt"})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Input", "Formatted", "Status", "WhatsApp JID", "Cached"])
    for r in results:
        w.writerow([r["raw"], r["formatted"], r["status"], r["jid"], r.get("cached", False)])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=mino_whatsapp_results.csv"})


# ---------- Web Admin Control Center API Routes (Owner Only) ----------
def require_web_admin() -> dict | None:
    user = current_auth_user()
    if not user or user["tg_id"] != ADMIN_TG_ID:
        return None
    return user


@app.route("/api/admin/overview", methods=["GET"])
def api_admin_overview():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden: Admin Only"}), 403

    users, total_users = list_all_users(0, 250)
    enriched = []
    linked_wa = 0
    running_jobs = 0
    total_checks = 0
    for u in users:
        rt = user_runtimes.get(f"tg_{u['tg_id']}")
        wa_conn = bool(rt and rt.get("connected"))
        wa_me = rt["me"] if wa_conn else ""
        if wa_conn:
            linked_wa += 1
        if rt and rt["job"].get("running"):
            running_jobs += 1
        total_checks += int(u.get("total_checks") or 0)
        enriched.append({**u, "wa_connected": wa_conn, "wa_me": wa_me})

    with cache_lock:
        c_size = len(mem_cache)
    with tunnel_lock:
        t_info = {"running": tunnel_state["running"], "url": tunnel_state["url"], "status": tunnel_state["status"]}

    return jsonify({
        "ok": True,
        "stats": {
            "total_users": total_users,
            "linked_wa": linked_wa,
            "running_jobs": running_jobs,
            "total_checks": total_checks,
            "cache_count": c_size,
        },
        "users": enriched,
        "activity": get_recent_activity(60),
        "settings": get_settings(),
        "tunnel": t_info,
    })


@app.route("/api/admin/user/<tg_id>", methods=["GET"])
def api_admin_user_detail(tg_id: str):
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    u = get_tg_user_by_identifier(tg_id)
    if not u:
        return jsonify({"ok": False, "error": "User not found"}), 404
    rt = user_runtimes.get(f"tg_{u['tg_id']}")
    return jsonify({
        "ok": True,
        "user": {
            "tg_id": u["tg_id"],
            "username": u["username"],
            "first_name": u["first_name"],
            "email": u["email"],
            "is_banned": u["is_banned"],
            "total_checks": u["total_checks"],
            "api_key": u["api_key"],
            "wa_connected": bool(rt and rt.get("connected")),
            "wa_me": rt["me"] if (rt and rt.get("connected")) else "",
            "job_message": rt["job"]["message"] if rt else "Idle",
            "logs": list(rt["logs"][-25:]) if rt else [],
        },
    })


@app.route("/api/admin/user-action", methods=["POST"])
def api_admin_user_action():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    body = request.get_json(silent=True) or {}
    tg_id = str(body.get("tg_id", "")).strip()
    action = str(body.get("action", "")).strip()
    if not tg_id:
        return jsonify({"ok": False, "error": "Missing tg_id"}), 400

    if action == "ban":
        if tg_id == ADMIN_TG_ID:
            return jsonify({"ok": False, "error": "Cannot ban Admin account."}), 400
        set_user_banned(tg_id, True)
        return jsonify({"ok": True, "message": f"User {tg_id} banned"})
    if action == "unban":
        set_user_banned(tg_id, False)
        return jsonify({"ok": True, "message": f"User {tg_id} unbanned"})
    if action == "unlink_wa":
        ws_id = f"tg_{tg_id}"
        rt = get_runtime(ws_id, tg_id)
        rt["connected"] = False
        rt["me"] = ""
        if active_engine_mode == "baileys":
            send_node_cmd({"cmd": "reset", "ws_id": ws_id}, wait_resp=False)
        log_activity(ADMIN_TG_ID, "ADMIN_UNLINK_WA", f"Unlinked WA for {tg_id}")
        notify_ws(ws_id)
        return jsonify({"ok": True, "message": "WhatsApp unlinked"})
    if action == "unblock_otp":
        clear_user_otp_block(tg_id)
        return jsonify({"ok": True, "message": "OTP block cleared"})
    if action == "reset_key":
        regenerate_user_apikey(tg_id)
        log_activity(ADMIN_TG_ID, "ADMIN_RESET_KEY", f"Reset API key for {tg_id}")
        return jsonify({"ok": True, "message": "API Key regenerated"})
    if action == "set_password":
        pw = str(body.get("password", ""))
        if len(pw) < 6:
            return jsonify({"ok": False, "error": "Password must be at least 6 characters"}), 400
        update_user_password(tg_id, pw)
        log_activity(ADMIN_TG_ID, "ADMIN_SET_PW", f"Updated password for {tg_id}")
        return jsonify({"ok": True, "message": "Password updated"})
    if action == "delete":
        if tg_id == ADMIN_TG_ID:
            return jsonify({"ok": False, "error": "Cannot delete Admin account."}), 400
        delete_user_record(tg_id)
        return jsonify({"ok": True, "message": f"User {tg_id} deleted"})

    return jsonify({"ok": False, "error": "Unknown action"}), 400


@app.route("/api/admin/settings", methods=["POST"])
def api_admin_settings():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    body = request.get_json(silent=True) or {}
    allowed_keys = ("site_name", "dev_tg", "footer_text", "hero_subtitle", "maintenance_mode", "allow_registration")
    for k in allowed_keys:
        if k in body:
            update_setting(k, str(body[k]))
    log_activity(ADMIN_TG_ID, "ADMIN_SETTINGS", "Updated website settings via Web Admin")
    return jsonify({"ok": True})


@app.route("/api/admin/clear-cache", methods=["POST"])
def api_admin_clear_cache():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    with cache_lock:
        mem_cache.clear()
    with db_lock:
        conn = sqlite3.connect(PLATFORM_DB)
        conn.execute("DELETE FROM number_cache")
        conn.commit()
        conn.close()
    log_activity(ADMIN_TG_ID, "ADMIN_CLEAR_CACHE", "Cleared all cached numbers via Web Admin")
    return jsonify({"ok": True})


@app.route("/api/admin/broadcast", methods=["POST"])
def api_admin_broadcast():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    body = request.get_json(silent=True) or {}
    msg = str(body.get("message", "")).strip()
    if not msg:
        return jsonify({"ok": False, "error": "Message cannot be empty"}), 400

    uids = get_all_user_ids()
    sent, fail = 0, 0
    for uid in uids:
        res = tg_send(uid, f"{ce('chat')} <b>MINO ANNOUNCEMENT</b>\n━━━━━━━━━━━━━━━━━━━━━━\n{msg}")
        if res.get("ok"):
            sent += 1
        else:
            fail += 1
        time.sleep(0.05)
    log_activity(ADMIN_TG_ID, "ADMIN_BROADCAST", f"Web Broadcast: Sent={sent}, Failed={fail}")
    return jsonify({"ok": True, "sent": sent, "fail": fail})


@app.route("/api/admin/tunnel", methods=["POST"])
def api_admin_tunnel():
    if not require_web_admin():
        return jsonify({"ok": False, "error": "Forbidden"}), 403
    body = request.get_json(silent=True) or {}
    act = str(body.get("action", "")).strip()
    if act == "start":
        start_tunnel(notify_admin=True)
        return jsonify({"ok": True})
    if act == "stop":
        stop_tunnel()
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": "Invalid action"}), 400


# ---------- Public REST API v1 ----------
@app.route("/api/v1/health", methods=["GET", "OPTIONS"])
def api_v1_health():
    if request.method == "OPTIONS":
        return ("", 204)
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized: Invalid or missing API key"}), 401
    ws_id = f"tg_{user['tg_id']}"
    rt = get_runtime(ws_id, user["tg_id"])
    with cache_lock:
        c_size = len(mem_cache)
    return jsonify({
        "ok": True, "owner_tg_id": user["tg_id"],
        "connected": rt["connected"], "account": rt["me"],
        "limits": "unlimited", "cache_entries": c_size,
    })


@app.route("/api/v1/check", methods=["GET", "POST", "OPTIONS"])
def api_v1_check():
    if request.method == "OPTIONS":
        return ("", 204)
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    ws_id = f"tg_{user['tg_id']}"
    rt = get_runtime(ws_id, user["tg_id"])
    if not rt["connected"]:
        return jsonify({"ok": False, "error": "WhatsApp session is not linked for this account"}), 503

    if request.is_json:
        body = request.get_json(silent=True) or {}
        raw_num, cc = str(body.get("number", "")), str(body.get("cc", "880"))
        use_cache = str(body.get("fresh", "0")) != "1"
    else:
        raw_num, cc = request.args.get("number", ""), request.args.get("cc", "880")
        use_cache = request.args.get("fresh", "0") != "1"

    norm = normalize_number(raw_num, cc)
    if not norm:
        return jsonify({"ok": False, "error": "Invalid phone number"}), 400

    t0 = time.time()
    res = fast_check_numbers(ws_id, [(raw_num, norm)], batch_size=1, concurrency=1, use_cache=use_cache)[0]
    log_activity(user["tg_id"], "API_CHECK", f"{res['formatted']} -> {res['status']}")
    return jsonify({
        "ok": res["status"] in ("Available", "Not Available"),
        "input": res["raw"], "formatted": res["formatted"],
        "whatsapp": res["whatsapp"], "status": res["status"],
        "jid": res["jid"], "cached": res["cached"],
        "elapsed_ms": round((time.time() - t0) * 1000, 2),
    }), (200 if res["status"] != "Error" else 503)


@app.route("/api/v1/bulk", methods=["POST", "OPTIONS"])
def api_v1_bulk():
    if request.method == "OPTIONS":
        return ("", 204)
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    ws_id = f"tg_{user['tg_id']}"
    rt = get_runtime(ws_id, user["tg_id"])
    if not rt["connected"]:
        return jsonify({"ok": False, "error": "WhatsApp session is not linked"}), 503

    body = request.get_json(silent=True) or {}
    nums = body.get("numbers", [])
    cc = str(body.get("cc", "880"))
    use_cache = not bool(body.get("fresh", False))
    batch_size = max(10, min(1000, int(body.get("batch_size", 300))))
    concurrency = max(1, min(8, int(body.get("concurrency", 6))))
    if not isinstance(nums, list) or not nums:
        return jsonify({"ok": False, "error": "Provide 'numbers' as a JSON array"}), 400

    parsed, invalid, seen = [], [], set()
    for raw in nums:
        norm = normalize_number(str(raw), cc)
        if not norm:
            invalid.append({"input": raw, "formatted": None, "whatsapp": None, "status": "Invalid"})
        elif norm not in seen:
            seen.add(norm)
            parsed.append((str(raw), norm))

    t0 = time.time()
    res_list = fast_check_numbers(ws_id, parsed, batch_size=batch_size, concurrency=concurrency, use_cache=use_cache)
    log_activity(user["tg_id"], "API_BULK", f"Checked {len(res_list)} numbers via API")
    return jsonify({
        "ok": True, "total_submitted": len(nums), "valid_checked": len(res_list),
        "active_count": sum(1 for r in res_list if r["status"] == "Available"),
        "elapsed_ms": round((time.time() - t0) * 1000, 2),
        "results": res_list + invalid,
    })


@app.route("/api/v1/bulk-async", methods=["POST", "OPTIONS"])
def api_v1_bulk_async():
    if request.method == "OPTIONS":
        return ("", 204)
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    ws_id = f"tg_{user['tg_id']}"
    rt = get_runtime(ws_id, user["tg_id"])
    if not rt["connected"]:
        return jsonify({"ok": False, "error": "WhatsApp session is not linked"}), 503

    body = request.get_json(silent=True) or {}
    nums = body.get("numbers", [])
    cc = str(body.get("cc", "880"))
    use_cache = not bool(body.get("fresh", False))
    if not isinstance(nums, list) or not nums:
        return jsonify({"ok": False, "error": "Provide 'numbers' as a JSON array"}), 400

    parsed, seen = [], set()
    for raw in nums:
        norm = normalize_number(str(raw), cc)
        if norm and norm not in seen:
            seen.add(norm)
            parsed.append((str(raw), norm))

    job_id = "job_" + secrets.token_hex(8)
    job_rec = {"job_id": job_id, "tg_id": user["tg_id"], "status": "running", "total": len(parsed), "checked": 0, "active": 0, "elapsed_ms": 0, "results": []}
    with api_jobs_lock:
        api_jobs[job_id] = job_rec

    def worker():
        t0 = time.time()
        def prog(items):
            job_rec["checked"] += len(items)
            job_rec["active"] += sum(1 for x in items if x["status"] == "Available")
            job_rec["elapsed_ms"] = round((time.time() - t0) * 1000, 2)
            return False

        res_list = fast_check_numbers(ws_id, parsed, batch_size=300, concurrency=6, use_cache=use_cache, on_progress=prog)
        job_rec["results"] = res_list
        job_rec["elapsed_ms"] = round((time.time() - t0) * 1000, 2)
        job_rec["status"] = "completed"
        log_activity(user["tg_id"], "API_ASYNC_DONE", f"Job {job_id}: {len(res_list)} checked")

    threading.Thread(target=worker, daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id, "total": len(parsed), "poll_url": f"/api/v1/job/{job_id}"})


@app.route("/api/v1/job/<job_id>", methods=["GET", "OPTIONS"])
def api_v1_job(job_id: str):
    if request.method == "OPTIONS":
        return ("", 204)
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    with api_jobs_lock:
        job_rec = api_jobs.get(job_id)
    if not job_rec or job_rec["tg_id"] != user["tg_id"]:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    return jsonify({
        "ok": True, "job_id": job_id, "status": job_rec["status"],
        "total": job_rec["total"], "checked": job_rec["checked"],
        "active": job_rec["active"], "elapsed_ms": job_rec["elapsed_ms"],
        "results": job_rec["results"] if job_rec["status"] == "completed" else [],
    })


@app.route("/api/v1/download/<job_id>", methods=["GET"])
def api_v1_download(job_id: str):
    user = resolve_api_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    with api_jobs_lock:
        job_rec = api_jobs.get(job_id)
    if not job_rec or job_rec["tg_id"] != user["tg_id"]:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    fmt = request.args.get("format", "txt")
    flt = request.args.get("filter", "active")
    rows = job_rec["results"] if flt != "active" else [r for r in job_rec["results"] if r["status"] == "Available"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Input", "Formatted", "Status", "WhatsApp JID", "Cached"])
        for r in rows:
            w.writerow([r["raw"], r["formatted"], r["status"], r["jid"], r["cached"]])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={job_id}.csv"})
    return Response("\n".join(r["formatted"] for r in rows), mimetype="text/plain",
                    headers={"Content-Disposition": f"attachment; filename={job_id}.txt"})


if __name__ == "__main__":
    print("=== MINO Platform Engine Starting ===")
    init_db()
    threading.Thread(target=tg_poller_loop, daemon=True).start()
    init_engine()
    if ENABLE_TUNNEL:
        start_tunnel(notify_admin=True)
    print(f"[+] MINO Engine running at: http://0.0.0.0:{SERVER_PORT}")
    print(f"[+] Data Dir: {DATA_DIR}")
    print(f"[+] Admin TG ID: {ADMIN_TG_ID}")
    app.run(host="0.0.0.0", port=SERVER_PORT, debug=False, use_reloader=False, threaded=True)
