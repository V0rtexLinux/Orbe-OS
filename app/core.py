"""Núcleo do Pingente IA: config, áudio, voz (TTS), STT, LLM com ferramentas, GPS."""
import asyncio, unicodedata, datetime, importlib.util, glob, json, math, os, queue, re, shutil, signal, socket, struct, subprocess, tempfile, threading, time, wave
import requests
from screen_serial import ScreenSerial

CFG_PATH = os.environ.get("PINGENTE_CONFIG", "/opt/pingente/config.json")
DEFAULT = {
    "stt": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "whisper-large-v3-turbo", "language": "pt"},
    "llm": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "llama-3.3-70b-versatile"},
    "vision": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "meta-llama/llama-4-scout-17b-16e-instruct"},
    "tts_voice": "pt-BR-FranciscaNeural", "button_gpio": 17, "led_gpio": 27, "bt_mac": "", "gps": True,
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
        for k, v in json.load(open(CFG_PATH)).items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    for sec in ("stt", "llm", "vision"):
        if not cfg[sec].get("api_key"):
            cfg[sec]["api_key"] = os.environ.get("GROQ_API_KEY", "")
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


def _drain(q):
    try:
        while True:
            q.get_nowait(); q.task_done()
    except queue.Empty:
        pass


def _beep_wav(freq, dur):
    path = f"/tmp/beep_{int(freq)}_{int(dur * 1000)}.wav"
    if not os.path.exists(path):
        n = int(16000 * dur)
        with wave.open(path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * freq * i / 16000)
                                                         * min(1, i / 200, (n - i) / 200))) for i in range(n)))
    return path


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
        self.piper_length_scale = float(off.get("piper_length_scale", 1.0) or 1.0)
        self.tq, self.pq = queue.Queue(), queue.Queue()
        self.gen, self.play, self.rec = 0, None, None
        threading.Thread(target=self._synth, daemon=True).start()
        threading.Thread(target=self._player, daemon=True).start()

    def beep(self, freq=880, dur=0.1):
        subprocess.run(["paplay", _beep_wav(freq, dur)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def say(self, text, offline=None):
        if offline is None:
            offline = want_offline(self.cfg)
        for s in split_sentences(clean(text)):
            self.tq.put((self.gen, s, offline))

    def wait(self):
        self.tq.join(); self.pq.join()

    def stop(self):
        self.gen += 1
        _drain(self.tq); _drain(self.pq)
        if self.play and self.play.poll() is None:
            self.play.kill()

    def _espeak(self, text):
        path = tempfile.mktemp(suffix=".wav", dir="/tmp")
        subprocess.run(["espeak", "-v", self.espeak_voice, "-s", "150", "-w", path, text],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
        return path if os.path.exists(path) else None

    def _piper(self, text):
        """Voz neural offline (Piper): natural, não robótica."""
        if not (os.path.exists(self.piper_exe) and os.path.exists(self.piper_model)):
            return None
        path = tempfile.mktemp(suffix=".wav", dir="/tmp")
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
                    if not offline and edge_tts:
                        try:
                            path = tempfile.mktemp(suffix=".mp3", dir="/tmp")
                            asyncio.run(edge_tts.Communicate(text, self.voice).save(path))
                        except Exception as e:
                            print("TTS online falhou, usando voz local:", e); path = None
                    if path is None:
                        path = self._local_tts(text)
                    if path:
                        self.pq.put((gen, path))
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
                        self._play_mp3(path)
            finally:
                try: os.remove(path)
                except OSError: pass
                self.pq.task_done()

    def _play_mp3(self, path):
        if shutil.which("mpg123") and shutil.which("paplay"):      # Buildroot: mpg123 -> wav -> paplay
            wav = path[:-4] + ".wav"
            if subprocess.run(["mpg123", "-q", "-w", wav, path], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                self.play = _run(["paplay", wav]); self.play.wait()
            try: os.remove(wav)
            except OSError: pass
        else:
            self.play = _run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]); self.play.wait()

    def rec_start(self, path):
        self.rec = _run(["parecord", "--format=s16le", "--rate=16000", "--channels=1", "--file-format=wav", path])

    def rec_stop(self):
        if self.rec:
            self.rec.send_signal(signal.SIGINT)
            try: self.rec.wait(timeout=3)
            except subprocess.TimeoutExpired: self.rec.kill()
            self.rec = None


# ---------------- STT / LLM ----------------
def _auth(c):
    return {"Authorization": "Bearer " + c["api_key"]}


def transcribe(cfg, path):
    c = cfg["stt"]
    with open(path, "rb") as f:
        r = requests.post(c["base_url"].rstrip("/") + "/audio/transcriptions", headers=_auth(c),
                          files={"file": ("a.wav", f, "audio/wav")},
                          data={"model": c["model"], "language": c.get("language", "pt")}, timeout=30)
    r.raise_for_status()
    return r.json().get("text", "").strip()


def llm_chat(cfg, messages, tools=None):
    c = cfg["llm"]
    body = {"model": c["model"], "messages": messages, "temperature": 0.4, "max_tokens": 350}
    if tools:
        body["tools"], body["tool_choice"] = tools, "auto"
    r = requests.post(c["base_url"].rstrip("/") + "/chat/completions", headers=_auth(c), json=body, timeout=40)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]


DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


class Agent:
    def __init__(self, cfg, tools, funcs, state):
        self.cfg, self.tools, self.funcs, self.state, self.history = cfg, tools, funcs, state, []

    def system(self):
        n = datetime.datetime.now()
        s = ("Você é o Pingente, um assistente de voz vestível. Responda em português do Brasil, em no máximo 2 frases curtas, "
             "sem markdown, listas ou emojis, porque a resposta será falada em voz alta. "
             "Use as ferramentas quando precisar de dados reais (clima, hora, rota, notícias, câmera, lembretes, contas). "
             f"Agora: {DIAS[n.weekday()]}, {n:%d/%m/%Y}, {n:%H:%M}.")
        if self.state.get("modo") == "estudo":
            s += (" MODO ESTUDO: explique o raciocínio passo a passo, de forma simples, e só então dê a resposta. "
                  "Pode usar até 5 frases. Matéria: " + (self.state.get("materia") or "geral") + ".")
        if self.state.get("traducao"):
            s += f" MODO TRADUTOR: traduza tudo o que o usuário disser para {self.state['traducao']} e responda só com a tradução."
        return s

    def ask(self, text):
        self.history = (self.history + [{"role": "user", "content": text}])[-12:]
        msgs = [{"role": "system", "content": self.system()}] + self.history
        for _ in range(5):
            m = llm_chat(self.cfg, msgs, self.tools)
            calls = m.get("tool_calls")
            if not calls:
                reply = (m.get("content") or "").strip()
                self.history.append({"role": "assistant", "content": reply})
                return reply
            msgs.append({"role": "assistant", "content": m.get("content"), "tool_calls": calls})
            for c in calls:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    res = str(self.funcs[c["function"]["name"]](**args))
                except Exception as e:
                    res = f"erro: {e}"
                print("  ferramenta:", c["function"]["name"], "->", res[:120])
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": res[:1500]})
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
def get_location(cfg):
    if cfg.get("gps"):
        try:
            s = socket.create_connection(("127.0.0.1", 2947), timeout=2); s.settimeout(3)
            s.sendall(b'?WATCH={"enable":true,"json":true}\n')
            buf, t0 = b"", time.time()
            while time.time() - t0 < 4:
                buf += s.recv(4096)
                for line in buf.split(b"\n"):
                    try: d = json.loads(line)
                    except ValueError: continue
                    if d.get("class") == "TPV" and "lat" in d:
                        s.close()
                        return {"lat": d["lat"], "lon": d["lon"], "fonte": "gps"}
            s.close()
        except Exception:
            pass
    if online():
        try:
            d = requests.get("http://ip-api.com/json/?fields=status,lat,lon", timeout=4).json()
            if d.get("status") == "success":
                return {"lat": d["lat"], "lon": d["lon"], "fonte": "ip"}
        except Exception:
            pass
    h = cfg["home"]
    return {"lat": h["lat"], "lon": h["lon"], "fonte": "casa"}


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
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
_net = {"t": 0.0, "ok": False}


def online(cfg=None):
    """Tem internet de verdade? (cache de 8 s)"""
    if time.time() - _net["t"] < 8:
        return _net["ok"]
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=2).close(); ok = True
    except OSError:
        ok = False
    _net["t"], _net["ok"] = time.time(), ok
    return ok


def want_offline(cfg):
    m = cfg.get("modo", "auto")
    return True if m == "offline" else False if m == "online" else not online(cfg)


def transcribe_local(cfg, path):
    o = cfg["offline"]
    exe = o.get("whisper_exe", "whisper-cli")
    modelo = o.get("whisper_model", "/opt/pingente/models/whisper.bin")
    if not os.path.exists(modelo):
        raise RuntimeError("modelo do Whisper não encontrado em " + modelo)
    idioma = (cfg.get("stt") or {}).get("language", "pt")
    r = subprocess.run([exe, "-m", modelo, "-l", idioma, "-nt", "-np", "-t", "4", "-f", path],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "whisper-cli falhou")[-300:])
    return re.sub(r"[\[(].*?[\])]", "", r.stdout).strip()


def llm_local(cfg, messages):
    o = cfg["offline"]
    r = requests.post(o["llm_url"].rstrip("/") + "/chat/completions", timeout=180,
                      json={"model": "local", "messages": messages, "temperature": 0.5, "max_tokens": o.get("max_tokens", 120)})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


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
