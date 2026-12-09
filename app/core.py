"""Núcleo do Pingente IA: config, áudio, voz (TTS), STT, LLM com ferramentas, GPS."""
import asyncio, datetime, importlib.util, glob, json, math, os, queue, re, shutil, signal, socket, struct, subprocess, tempfile, threading, time, wave
import requests

CFG_PATH = os.environ.get("PINGENTE_CONFIG", "/opt/pingente/config.json")
DEFAULT = {
    "stt": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "whisper-large-v3-turbo", "language": "pt"},
    "llm": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "llama-3.3-70b-versatile"},
    "vision": {"base_url": "https://api.groq.com/openai/v1", "api_key": "", "model": "meta-llama/llama-4-scout-17b-16e-instruct"},
    "tts_voice": "pt-BR-FranciscaNeural", "button_gpio": 17, "led_gpio": 27, "bt_mac": "", "gps": True,
    "home": {"lat": -15.7939, "lon": -47.8828, "cidade": "Brasília"},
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
        self.tq, self.pq = queue.Queue(), queue.Queue()
        self.gen, self.play, self.rec = 0, None, None
        threading.Thread(target=self._synth, daemon=True).start()
        threading.Thread(target=self._player, daemon=True).start()

    def beep(self, freq=880, dur=0.1):
        subprocess.run(["paplay", _beep_wav(freq, dur)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def say(self, text):
        for s in split_sentences(clean(text)):
            self.tq.put((self.gen, s))

    def wait(self):
        self.tq.join(); self.pq.join()

    def stop(self):
        self.gen += 1
        _drain(self.tq); _drain(self.pq)
        if self.play and self.play.poll() is None:
            self.play.kill()

    def _synth(self):
        import edge_tts
        while True:
            gen, text = self.tq.get()
            try:
                if gen == self.gen:
                    path = tempfile.mktemp(suffix=".mp3", dir="/tmp")
                    asyncio.run(edge_tts.Communicate(text, self.voice).save(path))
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
