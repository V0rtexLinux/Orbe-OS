#!/usr/bin/env python3
"""
Orbe-OS · Simulador desktop nativo (Windows / Linux / macOS — SEM navegador).
Detecta automaticamente quando nao esta no Raspberry Pi e substitui apenas o
transporte hardware (serial /dev/ttyACM0, audio/PTT e botoes) mantendo 100%
das funcoes reais do projeto (core.Agent, modules/*, memory, health, web_setup).
"""
import ctypes
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time

LCD_SIZE = 466


def is_raspberry_pi():
    if sys.platform != "linux":
        return False
    for path in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                if "raspberry pi" in f.read().lower():
                    return True
        except OSError:
            pass
    return False


def is_simulator_mode(argv=None, env=None):
    """Ativa simulador automaticamente fora do Raspberry Pi (ou via --sim / ORBE_SIM=1)."""
    args = sys.argv[1:] if argv is None else list(argv)
    environ = os.environ if env is None else env
    if "--no-sim" in args or environ.get("ORBE_SIM") == "0":
        return False
    if "--sim" in args or environ.get("ORBE_SIM") == "1":
        return True
    return not is_raspberry_pi()


class NativeFirmwareBridge:
    """Carrega sim/orbe_eyes_native.dll (Windows) ou .so (Linux) compilado do firmware C++ real."""

    def __init__(self, repo_root=None):
        root = repo_root or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        ext = ".dll" if sys.platform == "win32" else ".so"
        lib_path = os.path.join(root, "sim", f"orbe_eyes_native{ext}")
        self.lib = None
        self.lib_path = lib_path
        if os.path.isfile(lib_path):
            try:
                lib = ctypes.CDLL(lib_path)
                lib.orbe_sim_init.argtypes = []
                lib.orbe_sim_set_state.argtypes = [ctypes.c_char_p]
                lib.orbe_sim_set_online.argtypes = [ctypes.c_int]
                lib.orbe_sim_step.argtypes = [ctypes.c_uint32]
                lib.orbe_sim_get_framebuffer.restype = ctypes.POINTER(ctypes.c_uint8)
                lib.orbe_sim_init()
                self.lib = lib
            except OSError:
                self.lib = None

    @property
    def available(self):
        return self.lib is not None

    def set_state(self, state):
        if self.lib is not None:
            self.lib.orbe_sim_set_state(str(state).encode("utf-8"))

    def set_online(self, online):
        if self.lib is not None:
            self.lib.orbe_sim_set_online(1 if online else 0)

    def step_ppm(self, dt_ms=16):
        """Avanca um frame na engine C++ real e retorna bytes PPM P6 (466x466 RGB888)."""
        self.lib.orbe_sim_step(int(max(1, dt_ms)))
        ptr = self.lib.orbe_sim_get_framebuffer()
        raw = ctypes.string_at(ptr, LCD_SIZE * LCD_SIZE * 3)
        return f"P6\n{LCD_SIZE} {LCD_SIZE}\n255\n".encode("ascii") + raw


class PythonSmoothEyesFallback:
    """Espelho 1:1 da matematica SmoothEyes v2 (orbe_screen_bridge.ino) caso a DLL C++ nao esteja compilada."""

    COLORS = {
        "idle": (234, 228, 255),
        "listening": (160, 255, 220),
        "thinking": (255, 224, 150),
        "speaking": (220, 235, 255),
        "happy": (180, 255, 210),
        "curious": (234, 228, 255),
        "yawn": (140, 136, 180),
        "sleep": (140, 136, 180),
        "error": (255, 95, 95),
        "emergency": (255, 95, 95),
    }

    def __init__(self):
        self.state = "idle"
        self.is_online = True
        self.emergency_active = False
        self.phase = 0.0
        self.gaze_x = self.gaze_y = self.tgt_x = self.tgt_y = 0.0
        self.scale_w = self.scale_h = self.tgt_sw = self.tgt_sh = 1.0
        self.open_amt = self.tgt_open = 1.0
        self.happy = self.tgt_happy = 0.0
        self.top_lid = self.tgt_top_lid = 0.0
        self.angry = self.tgt_angry = 0.0
        self.color = list(self.COLORS["idle"])
        self.tgt_color = list(self.COLORS["idle"])
        self.next_blink = time.monotonic() + 2.4
        self.blink_start = 0.0
        self.blinking = False
        self.next_gaze = time.monotonic() + 1.8

    def set_state(self, s):
        s = (s or "idle").strip().lower()
        self.state = s
        self.emergency_active = (s == "emergency")
        self.tgt_open, self.tgt_sw, self.tgt_sh = 1.0, 1.0, 1.0
        self.tgt_happy = self.tgt_top_lid = self.tgt_angry = 0.0
        self.tgt_color = list(self.COLORS.get(s, self.COLORS["idle"]))
        if s == "listening":
            self.tgt_sw, self.tgt_sh, self.tgt_x, self.tgt_y = 1.08, 1.10, 0.0, -4.0
        elif s == "thinking":
            self.tgt_sw, self.tgt_sh, self.tgt_x, self.tgt_y, self.tgt_top_lid = 0.96, 0.92, 22.0, -14.0, 0.18
        elif s == "speaking":
            self.tgt_happy, self.tgt_x, self.tgt_y = 0.25, 0.0, 0.0
        elif s == "happy":
            self.tgt_happy, self.tgt_sw, self.tgt_sh, self.tgt_x, self.tgt_y = 1.0, 1.06, 0.96, 0.0, -4.0
        elif s == "sleep":
            self.tgt_open, self.tgt_sw, self.tgt_sh, self.tgt_x, self.tgt_y = 0.10, 1.04, 0.72, 0.0, 12.0
        elif s in ("error", "emergency"):
            self.tgt_angry, self.tgt_sw, self.tgt_sh, self.tgt_x, self.tgt_y = 1.0, 1.02, 0.88, 0.0, 0.0

    def step(self, dt):
        now = time.monotonic()
        self.phase += dt
        if self.state != "sleep" and not self.blinking and now >= self.next_blink:
            self.blinking = True
            self.blink_start = now
            self.next_blink = now + random.uniform(2.6, 5.6)
        blink_f = 1.0
        if self.blinking:
            e = (now - self.blink_start) * 1000.0
            if e < 65:
                blink_f = 1.0 - e / 65.0
            elif e < 95:
                blink_f = 0.05
            elif e < 190:
                blink_f = 0.05 + 0.95 * ((e - 95.0) / 95.0)
            else:
                self.blinking = False
        if self.state == "idle" and now >= self.next_gaze:
            self.tgt_x = random.uniform(-34.0, 34.0)
            self.tgt_y = random.uniform(-24.0, 24.0)
            self.next_gaze = now + random.uniform(1.6, 3.8)
        lerp = lambda c, t, sp: c + (t - c) * (1.0 - math.exp(-sp * dt))
        breath = 1.0 + 0.018 * math.sin(self.phase * (1.4 if self.state == "sleep" else 2.1))
        speak = (1.0 + 0.06 * math.sin(self.phase * 12.0)) if self.state == "speaking" else 1.0
        self.gaze_x = lerp(self.gaze_x, self.tgt_x, 7.0)
        self.gaze_y = lerp(self.gaze_y, self.tgt_y, 7.0)
        self.scale_w = lerp(self.scale_w, self.tgt_sw * breath, 8.0)
        self.scale_h = lerp(self.scale_h, self.tgt_sh * breath * speak, 8.0)
        self.open_amt = lerp(self.open_amt, self.tgt_open, 10.0)
        self.happy = lerp(self.happy, self.tgt_happy, 8.0)
        self.top_lid = lerp(self.top_lid, self.tgt_top_lid, 8.0)
        self.angry = lerp(self.angry, self.tgt_angry, 10.0)
        for i in range(3):
            self.color[i] = lerp(self.color[i], self.tgt_color[i], 6.0)
        return blink_f


class SimScreen:
    """Substituto drop-in de core.ScreenSerial para o modo simulador desktop."""

    def __init__(self, cfg=None, repo_root=None):
        self.cfg = cfg or {}
        self.native = NativeFirmwareBridge(repo_root=repo_root)
        self.fallback = PythonSmoothEyesFallback()
        self.events = queue.Queue()
        self.overlay_text = ""
        self.screen_mode = "eyes"
        self.last_state = "idle"
        self.is_online = True
        self._lock = threading.Lock()

    def send(self, screen, data=None, timeout=1.5):
        data = data or {}
        with self._lock:
            self.screen_mode = screen
            if screen == "eyes":
                st = data.get("state")
                if st:
                    self.last_state = str(st)
                    self.native.set_state(self.last_state)
                    self.fallback.set_state(self.last_state)
                if "online" in data:
                    self.is_online = bool(data["online"])
                    self.native.set_online(self.is_online)
                    self.fallback.is_online = self.is_online
                self.overlay_text = ""
            elif screen in ("text", "home", "status"):
                title = str(data.get("title") or "")
                body = str(data.get("text") or data.get("subtitle") or "")
                self.overlay_text = f"{title}\n{body}".strip()
                self.fallback.emergency_active = False
            elif screen == "clear":
                self.overlay_text = ""
                self.fallback.emergency_active = False
        return {"ok": True, "screen": screen, "sim": True}

    def set_state(self, state):
        return self.send("eyes", {"state": state})

    def set_online(self, online):
        return self.send("eyes", {"online": bool(online)})

    def emit_touch(self, action="tap"):
        with self._lock:
            if action == "tap" and not self.fallback.emergency_active:
                self.last_state = "happy"
                self.native.set_state("happy")
                self.fallback.set_state("happy")
        self.events.put({"event": "touch", "action": action})

    def emit_emergency(self):
        with self._lock:
            self.last_state = "emergency"
            self.native.set_state("emergency")
            self.fallback.set_state("emergency")
        self.events.put({"event": "emergency", "gpio": 18})

    def poll_event(self, timeout=0.0):
        try:
            return self.events.get(timeout=max(0.0, float(timeout)))
        except queue.Empty:
            return None

    def close(self):
        pass


class SimVoice:
    """Substituto drop-in de core.Voice com voz natural (xAI TTS) e fallback nativo no Windows/Linux."""

    def __init__(self, cfg=None, on_log=None):
        self.cfg = cfg or {}
        self.on_log = on_log
        self._lock = threading.Lock()
        self._proc = None
        self._thread = None

    def beep(self, freq=800, dur=0.08):
        if sys.platform == "win32":
            try:
                import winsound
                winsound.Beep(int(freq), int(dur * 1000))
            except Exception:
                pass

    def _play_wav(self, path):
        try:
            if sys.platform == "win32":
                import winsound
                winsound.PlaySound(path, winsound.SND_FILENAME)
                return True
            if sys.platform == "darwin":
                cmd = ["afplay", path]
            else:
                import shutil
                if shutil.which("paplay"):
                    cmd = ["paplay", path]
                elif shutil.which("aplay"):
                    cmd = ["aplay", "-q", path]
                elif shutil.which("ffplay"):
                    cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]
                else:
                    return False
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with self._lock:
                self._proc = proc
            proc.wait(timeout=60)
            return True
        except Exception:
            return False
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def _piper_offline(self, msg):
        """Sintetiza voz natural offline via Piper (mesmo motor do Raspberry Pi)."""
        import shutil
        import tempfile
        off = (self.cfg.get("offline") or {}) if isinstance(self.cfg, dict) else {}
        exe = off.get("piper_exe") or shutil.which("piper") or ""
        model = off.get("piper_model") or ""
        if not (exe and model and os.path.exists(exe) and os.path.exists(model)):
            return None
        exe_dir = os.path.dirname(os.path.abspath(exe))
        tmp_dir = tempfile.gettempdir()
        if (sys.platform == "win32" or not tmp_dir.isascii()) and exe_dir and os.path.isdir(exe_dir):
            try:
                fd, path = tempfile.mkstemp(suffix=".wav", prefix="orbe_sim_piper_", dir=exe_dir)
            except OSError:
                fd, path = tempfile.mkstemp(suffix=".wav", prefix="orbe_sim_piper_")
        else:
            fd, path = tempfile.mkstemp(suffix=".wav", prefix="orbe_sim_piper_")
        os.close(fd)
        cmd = [exe, "--model", model, "--output_file", path]
        cfg_json = off.get("piper_config") or (model + ".json")
        if cfg_json and os.path.exists(cfg_json):
            cmd += ["--config", cfg_json]
        espeak_data = off.get("piper_espeak_data") or ""
        if espeak_data and os.path.isdir(espeak_data):
            cmd += ["--espeak-data", espeak_data]
        try:
            r = subprocess.run(
                cmd,
                input=(msg + "\n").encode("utf-8"),
                cwd=exe_dir or None,
                capture_output=True,
                timeout=60,
            )
            if r.returncode == 0 and os.path.exists(path) and os.path.getsize(path) > 44:
                return path
        except Exception:
            pass
        try:
            os.remove(path)
        except OSError:
            pass
        return None

    def _fallback_speak(self, msg):
        wav = self._piper_offline(msg)
        if wav and self._play_wav(wav):
            return
        if sys.platform == "win32":
            safe = msg.replace("'", "''")
            cmd = [
                "powershell", "-NoProfile", "-Command",
                f"Add-Type -AssemblyName System.Speech; "
                f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')",
            ]
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with self._lock:
                    self._proc = proc
                proc.wait(timeout=30)
            except Exception:
                pass

    def say(self, text, offline=False):
        msg = str(text or "").strip()
        if not msg:
            return
        print(f"[SIM-VOZ] {msg}")
        if callable(self.on_log):
            try:
                self.on_log("IA", msg)
            except Exception:
                pass

        def _worker():
            wav_path = None
            if not offline:
                try:
                    import core
                    wav_path = core.synthesize_xai_tts(msg, self.cfg, codec="wav")
                except Exception:
                    wav_path = None
            if wav_path:
                if self._play_wav(wav_path):
                    return
            self._fallback_speak(msg)

        t = threading.Thread(target=_worker, daemon=True)
        with self._lock:
            self._thread = t
        t.start()

    def stop(self):
        if sys.platform == "win32":
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def wait(self):
        with self._lock:
            t = self._thread
        if t is not None:
            t.join(timeout=20)

    def rec_start(self, path):
        pass

    def rec_stop(self):
        pass


def run_sim_window(screen, voice, on_text_turn, stop_event):
    """Abre janela nativa no Windows/Linux/macOS (Tkinter — NAO navegador) mostrando a tela AMOLED 466x466."""
    import tkinter as tk

    root = tk.Tk()
    engine_label = "C++ FIRMWARE REAL" if screen.native.available else "Python SmoothEyes v2"
    root.title(f"Orbe-OS Simulador ({engine_label})")
    root.configure(bg="#111118")
    root.resizable(False, False)

    canvas = tk.Canvas(root, width=LCD_SIZE, height=LCD_SIZE, bg="#111118", highlightthickness=0)
    canvas.pack(padx=12, pady=(12, 6))

    touch_t0 = {"t": 0.0}
    def _on_press(_ev):
        touch_t0["t"] = time.monotonic()
    def _on_release(_ev):
        dur_ms = (time.monotonic() - touch_t0["t"]) * 1000.0
        screen.emit_touch("long_press" if dur_ms >= 700 else "tap")
    canvas.bind("<ButtonPress-1>", _on_press)
    canvas.bind("<ButtonRelease-1>", _on_release)

    btn_frame = tk.Frame(root, bg="#111118")
    btn_frame.pack(fill="x", padx=12, pady=4)
    tk.Button(btn_frame, text="Tap Tela", command=lambda: screen.emit_touch("tap"), bg="#262638", fg="#EAE4FF").pack(side="left", expand=True, fill="x", padx=2)
    tk.Button(btn_frame, text="Segurar Tela", command=lambda: screen.emit_touch("long_press"), bg="#262638", fg="#EAE4FF").pack(side="left", expand=True, fill="x", padx=2)
    tk.Button(btn_frame, text="Emergência (GPIO18)", command=screen.emit_emergency, bg="#7A1C1C", fg="#FFFFFF").pack(side="left", expand=True, fill="x", padx=2)

    log_var = tk.StringVar(value=f"Engine: {engine_label} | Clique na tela ou digite abaixo.")
    tk.Label(root, textvariable=log_var, bg="#111118", fg="#B8B2D8", wraplength=450, justify="left").pack(padx=12, pady=4, fill="x")

    voice.on_log = lambda who, txt: root.after(0, lambda: log_var.set(f"{who}: {txt[:140]}"))

    entry_frame = tk.Frame(root, bg="#111118")
    entry_frame.pack(fill="x", padx=12, pady=(2, 12))
    entry = tk.Entry(entry_frame, bg="#1E1E2E", fg="#FFFFFF", insertbackground="#FFFFFF")
    entry.pack(side="left", expand=True, fill="x", padx=(0, 6))

    def _send_text(_ev=None):
        txt = entry.get().strip()
        if not txt:
            return
        entry.delete(0, "end")
        log_var.set(f"Você: {txt}")
        threading.Thread(target=on_text_turn, args=(txt,), daemon=True).start()

    entry.bind("<Return>", _send_text)
    tk.Button(entry_frame, text="Falar", command=_send_text, bg="#3B3366", fg="#FFFFFF").pack(side="right")

    photo_ref = {"img": None}
    last_t = {"t": time.monotonic()}

    def _tick():
        if stop_event.is_set():
            root.destroy()
            return
        now = time.monotonic()
        dt = min(0.05, max(0.004, now - last_t["t"]))
        last_t["t"] = now
        if screen.native.available and screen.screen_mode == "eyes":
            ppm = screen.native.step_ppm(int(dt * 1000))
            img = tk.PhotoImage(data=ppm)
            photo_ref["img"] = img
            canvas.delete("all")
            canvas.create_image(0, 0, anchor="nw", image=img)
        else:
            blink_f = screen.fallback.step(dt)
            canvas.delete("all")
            canvas.create_oval(2, 2, LCD_SIZE - 2, LCD_SIZE - 2, fill="#000000", outline="#2E2A44", width=2)
            if screen.screen_mode != "eyes" and screen.overlay_text:
                canvas.create_text(233, 233, text=screen.overlay_text, fill="#EAE4FF", width=320, font=("Segoe UI", 14))
            else:
                r, g, b = (int(max(0, min(255, c))) for c in screen.fallback.color)
                col = f"#{r:02x}{g:02x}{b:02x}"
                for side in (-1, 1):
                    ew = 118.0 * screen.fallback.scale_w
                    eh = max(10.0, 138.0 * screen.fallback.scale_h * screen.fallback.open_amt * blink_f)
                    cx = 233.0 + side * (118.0 * 0.5 + 46.0 * 0.5) + screen.fallback.gaze_x
                    cy = 233.0 + screen.fallback.gaze_y
                    canvas.create_oval(cx - ew / 2, cy - eh / 2, cx + ew / 2, cy + eh / 2, fill=col, outline="")
                    if screen.fallback.happy > 0.02 and eh > 24:
                        my = cy + eh * (0.95 - 0.52 * screen.fallback.happy)
                        mr = ew * 0.62
                        canvas.create_oval(cx - mr, my - mr, cx + mr, my + mr, fill="#000000", outline="")
                    if screen.fallback.angry > 0.02:
                        drop = eh * 0.36 * screen.fallback.angry
                        x0, y0, x1 = cx - ew / 2 - 2, cy - eh / 2 - 2, cx + ew / 2 + 2
                        pts = (x0, y0, x1, y0, x1, y0 + drop) if side < 0 else (x0, y0, x1, y0, x0, y0 + drop)
                        canvas.create_polygon(*pts, fill="#000000", outline="")
                dot = "#A0FFDC" if screen.is_online else "#8C88B4"
                canvas.create_oval(228, 429, 238, 439, fill=dot, outline="")
        root.after(16, _tick)

    def _on_close():
        stop_event.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.after(16, _tick)
    root.mainloop()
