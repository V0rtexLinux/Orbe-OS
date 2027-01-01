import urllib.error, urllib.request
import threading
"""Núcleo do Pingente IA: config, áudio, voz (TTS), STT, LLM com ferramentas, GPS."""
import asyncio, unicodedata, datetime, importlib.util, glob, json, math, os, queue, re, shutil, signal, socket, struct, subprocess, tempfile, threading, time, wave
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import requests
from screen_serial import ScreenSerial

def _default_cfg_path():
    env = os.environ.get("PINGENTE_CONFIG")
    if env:
        return env
    pi_cfg = "/opt/pingente/config.json"
    if os.path.exists(pi_cfg):
        return pi_cfg
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")


CFG_PATH = _default_cfg_path()
DEFAULT = {
    "stt": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "whisper-large-v3-turbo", "language": "pt"},
    "llm": {"base_url": "https://api.x.ai/v1", "api_key": "", "model": "grok-3-mini"},
    "vision": {"base_url": "https://api.x.ai/v1", "api_key": "", "model": "grok-2-vision-1212"},
    "grok_bot": {"webhook_url": "", "webhook_secret": "", "timeout": 15},
    "screen": {"devices": ["/dev/ttyACM0", "/dev/ttyUSB0"], "timeout": 2.0},
    "tts_voice": "pt-BR-FranciscaNeural", "xai_tts_voice": "eve", "xai_tts_language": "pt-BR", "button_gpio": 17, "led_gpio": 27, "bt_mac": "", "gps": True,
    "home": {"lat": -15.7939, "lon": -47.8828, "cidade": "Brasília"},
    "places": {},
    "modo": "auto",
    "offline": {
        "llm_url": "http://127.0.0.1:8080/v1",
        "whisper_exe": "whisper-cli",
        "whisper_model": "/opt/pingente/models/whisper.bin",
        "max_tokens": 120,
        # Voz natural offline (Piper). Se falhar, cai para espeak.
        "tts": "piper",
        "piper_exe": "/opt/piper/piper",
        "piper_model": "/opt/pingente/models/piper.onnx",
        "piper_config": "/opt/pingente/models/piper.onnx.json",
        "piper_espeak_data": "/opt/piper/espeak-ng-data",
        "piper_length_scale": 1.0,
        "espeak_voice": "pt",
        "cache_dir": "/opt/pingente/cache",
        "camera_ocr_lang": "por+eng",
    },
}


def load_cfg():
    cfg = json.loads(json.dumps(DEFAULT))
    if os.path.exists(CFG_PATH):
        raw_cfg = None
        try:
            with open(CFG_PATH, "r", encoding="utf-8") as f:
                raw_cfg = json.load(f)
        except (OSError, ValueError) as e:
            print(f"aviso: config.json inválido ou ilegível ({e}); usando padrão")
        if isinstance(raw_cfg, dict):
            for k, v in raw_cfg.items():
                if isinstance(cfg.get(k), dict):
                    if isinstance(v, dict):
                        cfg[k].update(v)
                else:
                    cfg[k] = v
        elif raw_cfg is not None:
            print("aviso: config.json não é um objeto JSON; usando padrão")
    for sec in ("stt", "llm", "vision"):
        if not cfg[sec].get("api_key"):
            base = (cfg[sec].get("base_url") or "").lower()
            if "api.x.ai" in base:
                cfg[sec]["api_key"] = cfg.get("xai_api_key") or os.environ.get("XAI_API_KEY", "")
            else:
                cfg[sec]["api_key"] = cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY", "")
    gb = cfg.setdefault("grok_bot", {})
    if not gb.get("webhook_url"):
        gb["webhook_url"] = os.environ.get("GROK_BOT_WEBHOOK_URL", "")
    if not gb.get("webhook_secret"):
        gb["webhook_secret"] = os.environ.get("GROK_BOT_WEBHOOK_SECRET", "")
    return cfg


# ---------------- Bluetooth ----------------
def ensure_hfp():
    """Coloca o fone no perfil com microfone (HFP)."""
    try:
        out = subprocess.run(["pactl", "list", "cards", "short"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if "bluez" in line:
                card = line.split()[1]
                for prof in ("headset-head-unit", "headset-head-unit-msbc"):
                    if subprocess.run(["pactl", "set-card-profile", card, prof], capture_output=True).returncode == 0:
                        return True
    except Exception:
        pass
    return False


def connect_bt(cfg):
    try:
        if cfg.get("bt_mac"):
            subprocess.run(["bluetoothctl", "connect", cfg["bt_mac"]], capture_output=True, timeout=20)
        time.sleep(2)
    except Exception:
        pass
    return ensure_hfp()


# ---------------- Voz / áudio ----------------
def _run(cmd):
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def clean(t):
    t = re.sub(r"[*_`#>|~]+", "", t or "")
    return re.sub(r"[^\w\s.,;:!?%$/()+\-°'\"]", "", t).strip()


def split_sentences(t):
    out = []
    for p in re.split(r"(?<=[.!?])\s+", t):
        if out and len(out[-1]) < 25:
            out[-1] += " " + p
        else:
            out.append(p)
    return [p for p in out if p.strip()]


def _drain(q, on_item=None):
    try:
        while True:
            item = q.get_nowait()
            if on_item:
                on_item(item)
            q.task_done()
    except queue.Empty:
        pass


def _safe_remove(path):
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def _mktemp_0600(suffix):
    fd, path = tempfile.mkstemp(suffix=suffix, dir="/tmp")
    os.close(fd)
    os.chmod(path, 0o600)
    return path


def _beep_wav(freq, dur):
    path = f"/tmp/beep_{int(freq)}_{int(dur * 1000)}.wav"
    if not os.path.exists(path):
        n = int(16000 * dur)
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * freq * i / 16000)
                                                         * min(1, i / 200, (n - i) / 200))) for i in range(n)))
    return path


def _sanitize_positive_float(val, default=1.0):
    if isinstance(val, bool) or val is None:
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f) or f <= 0:
        return default
    return f


def _valid_coords(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        return None
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(la) and math.isfinite(lo)):
        return None
    if not (-90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0):
        return None
    return la, lo


def synthesize_xai_tts(text, cfg, codec="wav", timeout=25):
    """Sintetiza voz natural via API xAI TTS (POST /v1/tts). Retorna path temporário ou None."""
    msg = clean(text)
    if not msg:
        return None
    key = ((cfg or {}).get("xai_api_key") or os.environ.get("XAI_API_KEY") or "").strip()
    if not key:
        return None
    voice_id = str((cfg or {}).get("xai_tts_voice") or "eve").strip().lower()
    language = str((cfg or {}).get("xai_tts_language") or "pt-BR").strip() or "auto"
    url = str((cfg or {}).get("xai_tts_url") or "https://api.x.ai/v1/tts").strip()
    ext = ".wav" if codec == "wav" else ".mp3"
    payload = json.dumps({
        "text": msg[:15000],
        "voice_id": voice_id,
        "language": language,
        "output_format": {"codec": codec, "sample_rate": 24000},
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "audio/wav" if codec == "wav" else "audio/mpeg",
            "User-Agent": "Orbe-OS/1.0",
        },
        method="POST",
    )
    path = _mktemp_0600(ext)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if data and len(data) > 44:
            with open(path, "wb") as f:
                f.write(data)
            return path
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace").strip()[:300]
        except Exception:
            pass
        print(f"xAI TTS falhou (HTTP {e.code} {e.reason}): {body}")
    except Exception as e:
        print("xAI TTS falhou, usando fallback:", e)
    _safe_remove(path)
    return None


class Voice:
    """Fila de fala: sintetiza a próxima frase enquanto toca a atual."""
    def __init__(self, cfg):
        self.voice = cfg["tts_voice"]
        self.cfg = cfg
        off = cfg.get("offline") or {}
        self.offline_tts = (off.get("tts") or "piper").lower()
        self.espeak_voice = off.get("espeak_voice", "pt")
        self.piper_exe = off.get("piper_exe", "/opt/piper/piper")
        self.piper_model = off.get("piper_model", "/opt/pingente/models/piper.onnx")
        self.piper_config = off.get("piper_config", self.piper_model + ".json")
        self.piper_espeak_data = off.get("piper_espeak_data", "/opt/piper/espeak-ng-data")
        self.piper_length_scale = _sanitize_positive_float(off.get("piper_length_scale", 1.0), 1.0)
        self.tq, self.pq = queue.Queue(), queue.Queue()
        self.gen, self.play, self.rec = 0, None, None
        threading.Thread(target=self._synth, daemon=True).start()
        threading.Thread(target=self._player, daemon=True).start()

    def beep(self, freq=880, dur=0.1):
        try:
            subprocess.run(
                ["paplay", _beep_wav(freq, dur)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def say(self, text, offline=None):
        if offline is None:
            offline = want_offline(self.cfg)
        for s in split_sentences(clean(text)):
            self.tq.put((self.gen, s, offline))

    def wait(self):
        self.tq.join(); self.pq.join()

    def stop(self):
        self.gen += 1
        _drain(self.tq)
        _drain(self.pq, on_item=lambda item: _safe_remove(item[1]) if isinstance(item, tuple) and len(item) > 1 else None)
        p = self.play
        if p and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass

    def _espeak(self, text):
        path = _mktemp_0600(".wav")
        try:
            r = subprocess.run(["espeak", "-v", self.espeak_voice, "-s", "150", "-w", path, text],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
            if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 44:
                return path
        except Exception:
            pass
        _safe_remove(path)
        return None

    def _piper(self, text):
        """Voz neural offline (Piper): natural, não robótica."""
        if not (os.path.exists(self.piper_exe) and os.path.exists(self.piper_model)):
            return None
        path = _mktemp_0600(".wav")
        cmd = [self.piper_exe, "--model", self.piper_model,
               "--output_file", path, "--length_scale", str(self.piper_length_scale)]
        if self.piper_config and os.path.exists(self.piper_config):
            cmd += ["--config", self.piper_config]
        if self.piper_espeak_data and os.path.isdir(self.piper_espeak_data):
            cmd += ["--espeak-data", self.piper_espeak_data]
        env = dict(os.environ)
        libdir = os.path.dirname(self.piper_exe)
        env["LD_LIBRARY_PATH"] = libdir + ((":" + env["LD_LIBRARY_PATH"]) if env.get("LD_LIBRARY_PATH") else "")
        try:
            r = subprocess.run(cmd, input=text + "\n", text=True, capture_output=True,
                               timeout=180, env=env)
            if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 44:
                return path
            print("piper falhou:", (r.stderr or "")[-300:])
        except Exception as e:
            print("piper erro:", e)
        try:
            os.remove(path)
        except OSError:
            pass
        return None

    def _local_tts(self, text):
        """Piper (natural) com espeak apenas como último recurso."""
        if self.offline_tts != "espeak":
            p = self._piper(text)
            if p:
                return p
        if shutil.which("espeak"):
            return self._espeak(text)
        return None

    def _synth(self):
        try:
            import edge_tts
        except ImportError:
            edge_tts = None
        while True:
            gen, text, offline = self.tq.get()
            try:
                if gen == self.gen:
                    path = None
                    if not offline:
                        path = synthesize_xai_tts(text, self.cfg, codec="wav")
                    if path is None and not offline and edge_tts:
                        try:
                            path = _mktemp_0600(".mp3")
                            asyncio.run(edge_tts.Communicate(text, self.voice).save(path))
                        except Exception as e:
                            print("TTS online falhou, usando voz local:", e)
                            _safe_remove(path)
                            path = None
                    if path is None and gen == self.gen:
                        path = self._local_tts(text)
                    if path:
                        if gen == self.gen:
                            self.pq.put((gen, path))
                        else:
                            _safe_remove(path)
            except Exception as e:
                print("erro TTS:", e)
            finally:
                self.tq.task_done()

    def _player(self):
        while True:
            gen, path = self.pq.get()
            try:
                if gen == self.gen:
                    if path.endswith(".wav"):
                        self.play = _run(["paplay", path]); self.play.wait()
                    else:
                        self._play_mp3(path, gen)
            finally:
                try: os.remove(path)
                except OSError: pass
                self.pq.task_done()

    def _play_mp3(self, path, gen=None):
        if shutil.which("mpg123") and shutil.which("paplay"):      # Buildroot: mpg123 -> wav -> paplay
            wav = path[:-4] + ".wav"
            try:
                if subprocess.run(["mpg123", "-q", "-w", wav, path], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=60).returncode == 0:
                    if gen is None or gen == self.gen:
                        self.play = _run(["paplay", wav]); self.play.wait()
            finally:
                _safe_remove(wav)
        else:
            if gen is None or gen == self.gen:
                self.play = _run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]); self.play.wait()

    def rec_start(self, path):
        self.rec = _run(["parecord", "--format=s16le", "--rate=16000", "--channels=1", "--file-format=wav", path])

    def rec_stop(self):
        p = self.rec
        if not p:
            return
        try:
            if p.poll() is None:
                try:
                    p.send_signal(signal.SIGINT)
                except OSError:
                    pass
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    p.kill()
                except OSError:
                    pass
                try:
                    p.wait(timeout=2)
                except (OSError, subprocess.SubprocessError):
                    pass
            except OSError:
                pass
        finally:
            self.rec = None


# ---------------- STT / LLM ----------------
_API_CTRL_RE = re.compile(r"[\x00-\x1f\x7f\s]")
_TZ_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def _auth(c):
    return {"Authorization": "Bearer " + c["api_key"]}


def _validate_api_base_url(url):
    if not isinstance(url, str):
        raise ValueError("invalid_base_url")
    if _TZ_CTRL_RE.search(url):
        raise ValueError("invalid_base_url")
    u = url.strip()
    if not u or _API_CTRL_RE.search(u):
        raise ValueError("invalid_base_url")
    parsed = urlparse(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("invalid_base_url")
    return u.rstrip("/")


def _now_for_cfg(cfg):
    raw_tz = cfg.get("timezone") if isinstance(cfg, dict) else None
    if isinstance(raw_tz, str) and not _TZ_CTRL_RE.search(raw_tz):
        tz = raw_tz.strip()
        if tz and ".." not in tz and len(tz) <= 64:
            try:
                return datetime.datetime.now(ZoneInfo(tz))
            except (ZoneInfoNotFoundError, KeyError, ValueError):
                pass
    return datetime.datetime.now()


def transcribe(cfg, path):
    c = cfg["stt"]
    base_url = _validate_api_base_url(c.get("base_url"))
    with open(path, "rb") as f:
        with requests.post(base_url + "/audio/transcriptions", headers=_auth(c),
                           files={"file": ("a.wav", f, "audio/wav")},
                           data={"model": c["model"], "language": c.get("language", "pt")},
                           timeout=30, allow_redirects=False) as r:
            sc = getattr(r, "status_code", 200)
            if isinstance(sc, int) and 300 <= sc < 400:
                raise ValueError("unexpected_redirect")
            r.raise_for_status()
            data = r.json()
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str):
        raise ValueError("invalid_stt_response")
    return text.strip()


def llm_chat(cfg, messages, tools=None):
    c = cfg["llm"]
    base_url = _validate_api_base_url(c.get("base_url"))
    body = {"model": c["model"], "messages": messages, "temperature": 0.4, "max_tokens": 350}
    if tools:
        body["tools"], body["tool_choice"] = tools, "auto"
    with requests.post(base_url + "/chat/completions", headers=_auth(c), json=body,
                       timeout=40, allow_redirects=False) as r:
        sc = getattr(r, "status_code", 200)
        if isinstance(sc, int) and 300 <= sc < 400:
            raise ValueError("unexpected_redirect")
        r.raise_for_status()
        data = r.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("invalid_llm_response")
    msg = choices[0].get("message")
    if not isinstance(msg, dict):
        raise ValueError("invalid_llm_response")
    return msg


DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


class Agent:
    def __init__(self, cfg, tools, funcs, state):
        self.cfg, self.tools, self.funcs, self.state, self.history = cfg, tools, funcs, state, []
        self.ctx = None

    def _memory_summary(self):
        mem = getattr(self.ctx, "memory", None)
        if not mem or not hasattr(mem, "summary"):
            return ""
        try:
            return (mem.summary() or "").strip()[:400]
        except Exception:
            return ""

    def system(self):
        n = _now_for_cfg(self.cfg)
        s = ("Você é o Pingente, um assistente de voz vestível. Responda em português do Brasil, em no máximo 2 frases curtas, "
             "sem markdown, listas ou emojis, porque a resposta será falada em voz alta. "
             "Use as ferramentas quando precisar de dados reais (clima, hora, rota, notícias, câmera, lembretes, contas). "
             f"Agora: {DIAS[n.weekday()]}, {n:%d/%m/%Y}, {n:%H:%M}.")
        if self.state.get("modo") == "estudo":
            s += (" MODO ESTUDO: explique o raciocínio passo a passo, de forma simples, e só então dê a resposta. "
                  "Pode usar até 5 frases. Matéria: " + (self.state.get("materia") or "geral") + ".")
        if self.state.get("traducao"):
            s += f" MODO TRADUTOR: traduza tudo o que o usuário disser para {self.state['traducao']} e responda só com a tradução."
        mem_sum = self._memory_summary()
        if mem_sum:
            s += " " + mem_sum
        return s

    def ask(self, text):
        base = (self.history + [{"role": "user", "content": text}])[-12:]
        msgs = [{"role": "system", "content": self.system()}] + base
        for _ in range(5):
            m = llm_chat(self.cfg, msgs, self.tools)
            calls = m.get("tool_calls")
            if not isinstance(calls, list) or not calls:
                reply = (m.get("content") or "").strip()
                self.history = (base + [{"role": "assistant", "content": reply}])[-12:]
                return reply
            msgs.append({"role": "assistant", "content": m.get("content"), "tool_calls": calls})
            for c in calls:
                if not isinstance(c, dict):
                    continue
                call_id = c.get("id")
                if not isinstance(call_id, str) or not call_id.strip():
                    continue
                fn = c.get("function")
                fn_name = fn.get("name") if isinstance(fn, dict) else None
                if not isinstance(fn_name, str) or not fn_name.strip():
                    msgs.append({"role": "tool", "tool_call_id": call_id, "content": "erro: ferramenta inválida"})
                    continue
                try:
                    raw_args = fn.get("arguments")
                    if raw_args is None or raw_args == "":
                        args = {}
                    elif isinstance(raw_args, dict):
                        args = raw_args
                    elif isinstance(raw_args, str):
                        args = json.loads(raw_args)
                    else:
                        raise TypeError("arguments inválido")
                    if not isinstance(args, dict):
                        raise TypeError("arguments deve ser objeto JSON")
                    res = str(self.funcs[fn_name](**args))
                except Exception as e:
                    res = f"erro: {e}"
                print("  ferramenta:", fn_name, "->", res[:120])
                msgs.append({"role": "tool", "tool_call_id": call_id, "content": res[:1500]})
        return "Não consegui concluir isso."

    def ask_offline(self, text):
        direct = offline_route(text, self.funcs, self.state, self.ctx)
        if direct:
            self.history = (self.history + [{"role": "user", "content": text}, {"role": "assistant", "content": direct}])[-8:]
            return direct
        sysmsg = ("Você é o Pingente, um assistente de voz. Responda em português do Brasil, "
                  "em no máximo 2 frases curtas, sem listas nem emojis.")
        if self.state.get("modo") == "estudo":
            sysmsg += " Explique de forma simples, passo a passo."
        mem_sum = self._memory_summary()
        if mem_sum:
            sysmsg += " " + mem_sum
        self.history = (self.history + [{"role": "user", "content": text}])[-6:]
        try:
            reply = llm_local(self.cfg, [{"role": "system", "content": sysmsg}] + self.history)
        except requests.exceptions.RequestException:
            return "O modelo local ainda está carregando. Tente de novo em instantes."
        except Exception as e:
            print("LLM local falhou:", e)
            return "O modelo local falhou. Tente de novo em instantes."
        self.history.append({"role": "assistant", "content": reply})
        return reply


def load_modules(ctx, folder):
    """Cada arquivo em modules/ define register(ctx) -> lista de ferramentas."""
    tools, funcs = [], {}
    for f in sorted(glob.glob(os.path.join(folder, "*.py"))):
        name = os.path.basename(f)[:-3]
        if name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location("mod_" + name, f)
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            for t in m.register(ctx):
                tools.append({"type": "function", "function": {
                    "name": t["name"], "description": t["description"],
                    "parameters": t.get("parameters", {"type": "object", "properties": {}})}})
                funcs[t["name"]] = t["run"]
        except Exception as e:
            print("módulo", name, "falhou:", e)
    return tools, funcs


# ---------------- Localização ----------------
GPSD_MAX_BUF_BYTES = 65536


def get_location(cfg):
    if cfg.get("gps"):
        try:
            with socket.create_connection(("127.0.0.1", 2947), timeout=2) as s:
                s.settimeout(3)
                s.sendall(b'?WATCH={"enable":true,"json":true}\n')
                buf, t0 = b"", time.monotonic()
                while time.monotonic() - t0 < 4:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                    if len(buf) > GPSD_MAX_BUF_BYTES:
                        buf = buf[-GPSD_MAX_BUF_BYTES:]
                    lines = buf.split(b"\n")
                    buf = lines.pop()
                    for line in lines:
                        if not line.strip():
                            continue
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(d, dict) and d.get("class") == "TPV" and "lat" in d and "lon" in d:
                            coords = _valid_coords(d.get("lat"), d.get("lon"))
                            if coords is not None:
                                return {"lat": coords[0], "lon": coords[1], "fonte": "gps"}
        except Exception:
            pass
    if online():
        try:
            with requests.get("http://ip-api.com/json/?fields=status,lat,lon", timeout=4) as r:
                r.raise_for_status()
                d = r.json()
            if isinstance(d, dict) and d.get("status") == "success":
                coords = _valid_coords(d.get("lat"), d.get("lon"))
                if coords is not None:
                    return {"lat": coords[0], "lon": coords[1], "fonte": "ip"}
        except Exception:
            pass
    h = cfg.get("home") if isinstance(cfg, dict) else None
    coords = _valid_coords(h.get("lat"), h.get("lon")) if isinstance(h, dict) else None
    if coords is None:
        dh = DEFAULT["home"]
        coords = (float(dh["lat"]), float(dh["lon"]))
    return {"lat": coords[0], "lon": coords[1], "fonte": "casa"}


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    a = min(1.0, max(0.0, a))
    return 6371000 * 2 * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2):
    """Ângulo (0-360) da direção de origem para destino."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(graus):
    """Converte o rumo em uma direção falada."""
    nomes = ["norte", "nordeste", "leste", "sudeste", "sul", "sudoeste", "oeste", "noroeste"]
    return nomes[int(((graus + 22.5) % 360) // 45)]


# ---------------- Modo offline ----------------
_net = {"t": None, "ok": False}
_net_lock = threading.Lock()


def online(cfg=None):
    """Tem internet de verdade? (cache de 8 s com clock monotônico)"""
    with _net_lock:
        now = time.monotonic()
        if _net["t"] is not None and (now - _net["t"]) < 8:
            return _net["ok"]
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=2):
            ok = True
    except OSError:
        ok = False
    with _net_lock:
        _net["t"], _net["ok"] = time.monotonic(), ok
    return ok


def want_offline(cfg):
    raw = cfg.get("modo", "auto") if isinstance(cfg, dict) else "auto"
    m = raw.strip().lower() if isinstance(raw, str) and raw.strip() else "auto"
    return True if m == "offline" else False if m == "online" else not online(cfg)


def transcribe_local(cfg, path):
    o = cfg.get("offline") if isinstance(cfg, dict) else None
    if not isinstance(o, dict):
        raise ValueError("invalid_offline_config")
    raw_exe = o.get("whisper_exe", "whisper-cli")
    exe = raw_exe.strip() if isinstance(raw_exe, str) and raw_exe.strip() else "whisper-cli"
    raw_mod = o.get("whisper_model", "/opt/pingente/models/whisper.bin")
    if not isinstance(raw_mod, str) or not raw_mod.strip():
        raise ValueError("invalid_whisper_model")
    modelo = raw_mod.strip()
    if not os.path.exists(modelo):
        raise RuntimeError("modelo do Whisper não encontrado em " + modelo)
    stt_cfg = cfg.get("stt")
    raw_lang = stt_cfg.get("language", "pt") if isinstance(stt_cfg, dict) else "pt"
    idioma = raw_lang.strip() if isinstance(raw_lang, str) and raw_lang.strip() else "pt"
    r = subprocess.run([exe, "-m", modelo, "-l", idioma, "-nt", "-np", "-t", "4", "-f", path],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "whisper-cli falhou")[-300:])
    return re.sub(r"[\[(].*?[\])]", "", r.stdout).strip()


def _sanitize_max_tokens(val, default=120):
    if isinstance(val, bool) or val is None:
        return default
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return n if 1 <= n <= 2048 else default


def llm_local(cfg, messages):
    o = cfg.get("offline") if isinstance(cfg, dict) else None
    if not isinstance(o, dict):
        raise ValueError("invalid_offline_config")
    raw_url = o.get("llm_url")
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("invalid_local_llm_url")
    max_tokens = _sanitize_max_tokens(o.get("max_tokens", 120), 120)
    with requests.post(raw_url.strip().rstrip("/") + "/chat/completions", timeout=180,
                       json={"model": "local", "messages": messages, "temperature": 0.5, "max_tokens": max_tokens}) as r:
        r.raise_for_status()
        data = r.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("invalid_local_llm_response")
    msg = choices[0].get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(content, str):
        raise ValueError("invalid_local_llm_response")
    return content.strip()


def _norm(t):
    return unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()


_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
        "oito": 8, "nove": 9, "dez": 10, "quinze": 15, "vinte": 20, "trinta": 30, "meia": 0.5}


def offline_route(text, funcs, state, ctx):
    """Resolve sem LLM o que da: hora, contas, lembretes, modos e cache local.

    Devolve None quando é papo livre (aí o modelo local responde).
    """
    t = _norm(text)

    def chama(nome, **kw):
        f = funcs.get(nome)
        if not f:
            return None
        try:
            return f(**kw)
        except Exception as e:
            return f"Não consegui fazer isso agora: {e}"

    if re.search(r"que horas|horas sao|que dia|data de hoje|hora atual", t):
        return chama("hora_data")
    m = re.search(r"(timer|lembre|lembrete|avise|alarme).*?(\d+|" + "|".join(_NUM) + r")\s*(minutos?|min|segundos?|horas?)", t)
    if m:
        n = float(m.group(2)) if m.group(2).isdigit() else _NUM[m.group(2)]
        u = m.group(3)
        minutos = n / 60 if u.startswith("seg") else n * 60 if u.startswith("hora") else n
        return chama("lembrete", minutos=minutos, texto="seu tempo acabou")
    if re.search(r"cancel\w*.*(timer|lembrete|alarme)", t):
        return chama("cancelar_lembretes")
    if re.search(r"\b(listar|quais)\b.*(lembrete|timer|alarme)", t):
        return chama("listar_lembretes")
    if "modo estudo" in t:
        on = not re.search(r"desativ|deslig|sair|para(r)?\b", t)
        return chama("modo_estudo", ativo=on)
    if "modo tradutor" in t or "modo traducao" in t or "traduzir tudo" in t:
        on = not re.search(r"desativ|deslig|sair|para(r)?\b", t)
        return chama("modo_traducao", ativo=on, idioma="inglês")
    if re.search(r"\b(clima|previsao|vai chover|temperatura|temperaturas)\b", t):
        return chama("clima")
    if re.search(r"\b(noticia|noticias|manchete|manchetes)\b", t):
        return chama("noticias")
    if re.search(r"\b(camera|foto|fotografa|fotografar|tira foto|o que e isso)\b", t):
        return chama("olhar_camera")
    if re.search(r"\b(parar|cancelar|encerrar)\b.*(navegac|rota)", t):
        return chama("parar_navegacao")
    if re.search(r"(o que (voce|vc) lembra|minhas preferencias|ver memoria|minha memoria)", t):
        return chama("ver_memoria")
    m_esq = re.search(r"\b(?:esquec\w*|apag\w*|remov\w*)\s+(?:a\s+|minha\s+)?preferencia(?:\s+(?:de|do|da))?\s+(.+)$", t)
    if m_esq:
        chave = m_esq.group(1).strip(" .?!,")
        if chave:
            return chama("esquecer_preferencia", chave=chave)
    if re.search(r"\b(rota|navegar|navegacao|como chego|me leva|ir para)\b", t):
        m2 = re.search(r"(?:para|pra|ate)\s+(?:o |a |os |as )?(.+)$", t)
        if m2:
            return chama("navegar", destino=m2.group(1).strip())
        return "Diga para onde você quer ir, por exemplo: navegar para a farmácia."
    if re.search(r"quanto (e|da|fica)|calcul|resultado de", t) and re.search(r"\d", t):
        e = t
        for a, b in ((" mais ", "+"), (" menos ", "-"), (" vezes ", "*"), (" multiplicado por ", "*"),
                     (" dividido por ", "/"), (" elevado a ", "**"), (" x ", "*")):
            e = e.replace(a, b)
        e = re.sub(r"[^0-9+\-*/().,]", "", e).replace(",", ".")
        try:
            r = funcs["calcular"](expressao=e)
            return "O resultado é " + r.replace(".", " vírgula ")
        except Exception:
            return None
    if re.search(r"onde (eu )?estou|minha localizacao", t):
        return chama("onde_estou")
    return None
