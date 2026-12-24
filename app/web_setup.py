"""Painel Web Local do Orbe-OS (porta 8081, sem dependências externas)."""
import html
import json
import os
import re
import urllib.parse
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import core
import health

DEFAULT_WEB_PORT = 8081
MAX_POST_BYTES = 65536  # 64 KB: protege a RAM do Pi Zero 2 W
SECRET_MASK = "***"
BT_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_TIMEZONE_LEN = 64
EYE_STATES = ("idle", "listening", "thinking", "speaking", "happy", "curious", "yawn", "sleep", "error", "emergency")


def _validate_timezone(raw_tz):
    if not isinstance(raw_tz, str):
        return None, False
    if _CTRL_RE.search(raw_tz):
        return None, False
    tz = raw_tz.strip()
    if not tz:
        return "", True
    if ".." in tz or len(tz) > MAX_TIMEZONE_LEN:
        return None, False
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return None, False
    return tz, True


def _is_new_secret(val):
    if not isinstance(val, str):
        return False
    s = val.strip()
    return bool(s) and s != SECRET_MASK and set(s) != {"*"}

HTML_PAGE = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Orbe-OS · Painel Local</title>
<style>
body{font-family:system-ui,sans-serif;background:#0e0e14;color:#eae4ff;max-width:720px;margin:24px auto;padding:0 16px}
h1{font-size:1.4rem} .card{background:#181824;border-radius:12px;padding:16px;margin:14px 0}
label{display:block;font-size:.85rem;margin:8px 0 4px;color:#b8b0d8}
input,select,textarea{width:100%;padding:8px;border-radius:8px;border:1px solid #303048;background:#0e0e14;color:#fff;box-sizing:border-box}
button{background:#6c5ce7;color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer;margin:4px 4px 0 0}
button:hover{background:#7d6ff0} .row{display:flex;flex-wrap:wrap;gap:6px}
pre{background:#09090d;padding:10px;border-radius:8px;overflow:auto;font-size:.85rem}
</style></head><body>
<h1>Orbe-OS · Painel Local</h1>
<div class="card"><h3>Saúde do Pi Zero 2 W</h3><pre id="status">Carregando...</pre></div>
<div class="card"><h3>Testar SmoothEyes v2 ao vivo</h3><div class="row" id="eyes"></div></div>
<div class="card"><h3>Configuração (chaves, modo e webhook)</h3>
<label>Modo (auto / online / offline)</label>
<select id="modo"><option value="auto">auto</option><option value="online">online</option><option value="offline">offline</option></select>
<label>XAI_API_KEY (LLM + Visão Grok)</label><input id="xai_key" type="password" placeholder="deixe vazio para manter">
<label>GROQ_API_KEY (STT Whisper)</label><input id="groq_key" type="password" placeholder="deixe vazio para manter">
<label>Grok Bot Webhook URL</label><input id="wb_url" placeholder="https://...">
<label>Grok Bot Webhook Secret</label><input id="wb_sec" type="password" placeholder="deixe vazio para manter">
<label>Fone Bluetooth (MAC)</label><input id="bt_mac" placeholder="AA:BB:CC:DD:EE:FF">
<label>Fuso horário (IANA, ex.: America/Sao_Paulo)</label><input id="timezone" placeholder="America/Sao_Paulo">
<button onclick="saveCfg()">Salvar config.json</button><span id="msg"></span></div>
<script>
const STATES = %STATES%;
document.getElementById('eyes').innerHTML = STATES.map(s => `<button onclick="eye('${s}')">${s}</button>`).join('');
async function loadStatus(){
  const r = await fetch('/api/status').then(x=>x.json());
  document.getElementById('status').textContent = JSON.stringify(r, null, 2);
}
async function loadCfg(){
  const c = await fetch('/api/config').then(x=>x.json());
  document.getElementById('modo').value = c.modo || 'auto';
  document.getElementById('wb_url').value = (c.grok_bot && c.grok_bot.webhook_url) || '';
  document.getElementById('bt_mac').value = c.bt_mac || '';
  document.getElementById('timezone').value = c.timezone || '';
}
async function eye(s){
  await fetch('/api/eyes', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({state:s})});
}
async function saveCfg(){
  const body = {
    modo: document.getElementById('modo').value,
    xai_api_key: document.getElementById('xai_key').value,
    groq_api_key: document.getElementById('groq_key').value,
    webhook_url: document.getElementById('wb_url').value,
    bt_mac: document.getElementById('bt_mac').value,
    timezone: document.getElementById('timezone').value,
    webhook_secret: document.getElementById('wb_sec').value
  };
  const r = await fetch('/api/config', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}).then(x=>x.json());
  document.getElementById('msg').textContent = r.ok ? ' Salvo!' : ' Erro: ' + r.error;
  loadStatus();
}
loadStatus(); loadCfg(); setInterval(loadStatus, 10000);
</script></body></html>""".replace("%STATES%", json.dumps(list(EYE_STATES)))


class _OrbeHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _ensure_dict(d, key):
    cur = d.get(key)
    if not isinstance(cur, dict):
        cur = {}
        d[key] = cur
    return cur


def create_server(cfg, screen=None, memory=None, cfg_path=None, host="0.0.0.0", port=DEFAULT_WEB_PORT):
    target_path = cfg_path or core.CFG_PATH
    cfg_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _json(self, code, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/" or path == "/index.html":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/status":
                with cfg_lock:
                    modo = cfg.get("modo", "auto")
                self._json(200, {
                    "cpu_temp_c": health.read_cpu_temp_c(),
                    "undervoltage": health.read_undervoltage(),
                    "mem_available_mb": health.read_mem_available_mb(),
                    "modo": modo,
                    "screen_connected": bool(getattr(screen, "fd", None) is not None),
                    "prefs": memory.get_prefs() if memory else {},
                })
                return
            if path == "/api/config":
                with cfg_lock:
                    llm_cfg = cfg.get("llm") if isinstance(cfg.get("llm"), dict) else {}
                    stt_cfg = cfg.get("stt") if isinstance(cfg.get("stt"), dict) else {}
                    gb_cfg = cfg.get("grok_bot") if isinstance(cfg.get("grok_bot"), dict) else {}
                    places_cfg = cfg.get("places") if isinstance(cfg.get("places"), dict) else {}
                    llm_has = bool(llm_cfg.get("api_key"))
                    stt_has = bool(stt_cfg.get("api_key"))
                    sec_has = bool(gb_cfg.get("webhook_secret"))
                    raw_mac = cfg.get("bt_mac")
                    safe_mac = raw_mac.strip() if isinstance(raw_mac, str) else ""
                    raw_tz = cfg.get("timezone")
                    safe_tz = raw_tz.strip() if isinstance(raw_tz, str) else ""
                    safe = {
                        "modo": cfg.get("modo", "auto"),
                        "bt_mac": safe_mac,
                        "timezone": safe_tz,
                        "llm_has_key": llm_has,
                        "stt_has_key": stt_has,
                        "xai_api_key": SECRET_MASK if llm_has else "",
                        "groq_api_key": SECRET_MASK if stt_has else "",
                        "grok_bot": {
                            "webhook_url": gb_cfg.get("webhook_url", ""),
                            "has_secret": sec_has,
                            "webhook_secret": SECRET_MASK if sec_has else "",
                        },
                        "places": dict(places_cfg),
                    }
                self._json(200, safe)
                return
            self._json(404, {"error": "not_found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len or 0)
                if length < 0:
                    raise ValueError("negative")
            except ValueError:
                self._json(400, {"error": "invalid_content_length"})
                return
            if length > MAX_POST_BYTES:
                self._json(413, {"error": "payload_too_large", "max_bytes": MAX_POST_BYTES})
                return
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except ValueError:
                self._json(400, {"error": "invalid_json"})
                return
            if not isinstance(body, dict):
                self._json(400, {"error": "invalid_json"})
                return

            if path == "/api/eyes":
                has_online = "online" in body
                if has_online and not isinstance(body["online"], bool):
                    self._json(400, {"error": "invalid_online"})
                    return
                res = None
                st = None
                if "state" in body or not has_online:
                    st = str(body.get("state", "idle"))
                    if st not in EYE_STATES:
                        self._json(400, {"error": "invalid_state"})
                        return
                    res = screen.set_state(st) if screen else {"ok": True, "screen": "eyes"}
                online_res = None
                if has_online:
                    online_res = screen.set_online(body["online"]) if screen else {"ok": True, "online": body["online"]}
                out = {"ok": True}
                if st is not None:
                    out["state"] = st
                    out["result"] = res
                if has_online:
                    out["online"] = body["online"]
                    out["online_result"] = online_res
                self._json(200, out)
                return

            if path == "/api/prefs":
                if memory is None:
                    self._json(503, {"error": "memory_unavailable"})
                    return
                raw_key = body.get("key")
                if not isinstance(raw_key, str) or not raw_key.strip():
                    self._json(400, {"error": "invalid_key"})
                    return
                key = raw_key.strip()
                if body.get("delete") is True:
                    deleted = memory.delete_pref(key)
                    self._json(200, {"ok": True, "deleted": deleted, "prefs": memory.get_prefs()})
                    return
                raw_val = body.get("value")
                if not isinstance(raw_val, str) or not raw_val.strip():
                    self._json(400, {"error": "invalid_value"})
                    return
                if not memory.set_pref(key, raw_val.strip()):
                    self._json(500, {"error": "save_failed"})
                    return
                self._json(200, {"ok": True, "prefs": memory.get_prefs()})
                return

            if path == "/api/config":
                if "modo" in body and body["modo"] not in ("auto", "online", "offline"):
                    self._json(400, {"error": "invalid_modo"})
                    return
                norm_wurl = None
                if "webhook_url" in body:
                    raw_wurl = body["webhook_url"]
                    if raw_wurl is not None and not isinstance(raw_wurl, str):
                        self._json(400, {"error": "invalid_webhook_url"})
                        return
                    wurl = (raw_wurl or "").strip()
                    if wurl:
                        parsed_wurl = urllib.parse.urlparse(wurl)
                        if (
                            parsed_wurl.scheme.lower() not in ("http", "https")
                            or not parsed_wurl.netloc
                            or _CTRL_RE.search(wurl)
                            or any(ch.isspace() for ch in wurl)
                        ):
                            self._json(400, {"error": "invalid_webhook_url"})
                            return
                    norm_wurl = wurl
                norm_mac = None
                if "bt_mac" in body:
                    raw_mac = body["bt_mac"]
                    if not isinstance(raw_mac, str):
                        self._json(400, {"error": "invalid_bt_mac"})
                        return
                    m = raw_mac.strip().upper()
                    if m and not BT_MAC_RE.match(m):
                        self._json(400, {"error": "invalid_bt_mac"})
                        return
                    norm_mac = m
                norm_places = None
                if "places" in body:
                    raw_places = body["places"]
                    if not isinstance(raw_places, dict):
                        self._json(400, {"error": "invalid_places"})
                        return
                    cleaned = {}
                    for pk, pv in raw_places.items():
                        if not isinstance(pk, str) or not isinstance(pv, str) or not pk.strip() or not pv.strip():
                            self._json(400, {"error": "invalid_places"})
                            return
                        cleaned[pk.strip()] = pv.strip()
                    norm_places = cleaned
                norm_tz = None
                if "timezone" in body:
                    tz_val, tz_ok = _validate_timezone(body["timezone"])
                    if not tz_ok:
                        self._json(400, {"error": "invalid_timezone"})
                        return
                    norm_tz = tz_val
                for sec_field in ("xai_api_key", "groq_api_key", "webhook_secret"):
                    if sec_field in body:
                        raw_sec = body[sec_field]
                        if raw_sec is not None and not isinstance(raw_sec, str):
                            self._json(400, {"error": "invalid_secret"})
                            return
                        if isinstance(raw_sec, str) and _CTRL_RE.search(raw_sec):
                            self._json(400, {"error": "invalid_secret"})
                            return
                tmp_path = None
                try:
                    with cfg_lock:
                        staged = json.loads(json.dumps(cfg, allow_nan=False))
                        if "modo" in body:
                            staged["modo"] = body["modo"]
                        if _is_new_secret(body.get("xai_api_key")):
                            key = body["xai_api_key"].strip()
                            _ensure_dict(staged, "llm")["api_key"] = key
                            _ensure_dict(staged, "vision")["api_key"] = key
                        if _is_new_secret(body.get("groq_api_key")):
                            _ensure_dict(staged, "stt")["api_key"] = body["groq_api_key"].strip()
                        if norm_wurl is not None:
                            _ensure_dict(staged, "grok_bot")["webhook_url"] = norm_wurl
                        if _is_new_secret(body.get("webhook_secret")):
                            _ensure_dict(staged, "grok_bot")["webhook_secret"] = body["webhook_secret"].strip()
                        if norm_mac is not None:
                            staged["bt_mac"] = norm_mac
                        if norm_places is not None:
                            staged["places"] = norm_places
                        if norm_tz is not None:
                            if norm_tz:
                                staged["timezone"] = norm_tz
                            else:
                                staged.pop("timezone", None)
                        parent = os.path.dirname(os.path.abspath(target_path))
                        if parent:
                            os.makedirs(parent, exist_ok=True)
                        with tempfile.NamedTemporaryFile(
                            mode="w", encoding="utf-8", dir=parent,
                            prefix=".config.", suffix=".tmp", delete=False
                        ) as f:
                            tmp_path = f.name
                            json.dump(staged, f, ensure_ascii=False, indent=2, allow_nan=False)
                            f.flush()
                            os.fsync(f.fileno())
                        os.chmod(tmp_path, 0o600)
                        os.replace(tmp_path, target_path)
                        tmp_path = None
                        cfg.clear()
                        cfg.update(staged)
                    self._json(200, {"ok": True})
                except (OSError, ValueError, TypeError) as e:
                    if tmp_path and os.path.exists(tmp_path):
                        try:
                            os.remove(tmp_path)
                        except OSError:
                            pass
                    self._json(500, {"error": str(e)})
                return

            self._json(404, {"error": "not_found"})

    return _OrbeHTTPServer((host, int(port)), Handler)


def _sanitize_port(val):
    if isinstance(val, bool):
        return DEFAULT_WEB_PORT
    try:
        p = int(val)
    except (TypeError, ValueError):
        return DEFAULT_WEB_PORT
    return p if 1 <= p <= 65535 else DEFAULT_WEB_PORT


def start_background(cfg, screen=None, memory=None):
    raw_ws = cfg.get("web_setup") if isinstance(cfg, dict) else None
    ws = raw_ws if isinstance(raw_ws, dict) else {}
    if not ws.get("enabled", True):
        return None
    port = _sanitize_port(ws.get("port", DEFAULT_WEB_PORT))
    try:
        srv = create_server(cfg, screen=screen, memory=memory, port=port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"Painel web local ativo em http://0.0.0.0:{port}")
        return srv
    except OSError as e:
        print("Painel web local não iniciou:", e)
        return None
