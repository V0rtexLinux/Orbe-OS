#!/usr/bin/env python3
"""Pingente IA — segure o botão, fale, solte. Teste no PC: python3 main.py --teclado"""
import os, sys, tempfile, threading, time
from types import SimpleNamespace
import requests
import core


def main():
    cfg = core.load_cfg()
    screen = core.ScreenSerial(cfg)
    if not cfg["llm"]["api_key"]:
        print("AVISO: falta api_key em /opt/pingente/config.json (ou variável GROQ_API_KEY)")
    voice = core.Voice(cfg)
    core.connect_bt(cfg)
    state = {"modo": "normal", "materia": "", "traducao": ""}
    ctx = SimpleNamespace(cfg=cfg, say=voice.say, beep=voice.beep, state=state,
                          location=lambda: core.get_location(cfg), screen=screen.send)
    tools, funcs = core.load_modules(ctx, os.path.join(os.path.dirname(os.path.abspath(__file__)), "modules"))
    agent = core.Agent(cfg, tools, funcs, state)
    agent.ctx = ctx
    print("Módulos:", ", ".join(funcs))
    busy = threading.Lock()

    def turno(path, offline):
        texto = core.transcribe_local(cfg, path) if offline else core.transcribe(cfg, path)
        print("Você:", texto, "(offline)" if offline else "")
        if not texto:
            voice.say("Não entendi, tente de novo.", offline); return
        reply = agent.ask_offline(texto) if offline else agent.ask(texto)
        screen.send("text", {"text": reply})
        print("IA:", reply)
        voice.say(reply, offline)

    def process(path):
        with busy:
            try:
                offline = core.want_offline(cfg)
                try:
                    turno(path, offline)
                except requests.exceptions.RequestException:
                    if offline or cfg.get("modo", "auto") == "online":
                        raise
                    print("internet falhou no meio, usando o modo offline")
                    turno(path, True)
            except requests.exceptions.RequestException:
                voice.say("Estou sem conexão com a internet.", True)
            except Exception as e:
                print("erro:", e)
                voice.say("Deu um erro, tente de novo.", True)
            finally:
                try: os.remove(path)
                except OSError: pass

    rec = {"path": None, "t": 0.0}

    def on_press():
        voice.stop()
        if busy.locked():
            return
        rec["path"], rec["t"] = tempfile.mktemp(suffix=".wav", dir="/tmp"), time.time()
        voice.beep(1000, 0.06)
        voice.rec_start(rec["path"])
        led(True)

    def on_release():
        if not rec["path"]:
            return
        voice.rec_stop(); led(False)
        path, rec["path"] = rec["path"], None
        if time.time() - rec["t"] < 0.6:
            return
        threading.Thread(target=process, args=(path,), daemon=True).start()

    led = lambda on: None
    voice.say("Pingente pronto.")
    if "--teclado" in sys.argv:
        while True:
            input("Enter para começar a falar... "); on_press()
            input("Enter para terminar... "); on_release()
    sysled = "/sys/class/leds/pingente/brightness"
    if os.path.exists(sysled):
        def led(on):
            try: open(sysled, "w").write("1" if on else "0")
            except OSError: pass
    try:
        from gpiozero import Button, LED
    except ImportError:                      # Buildroot: botão vem do overlay gpio-key (/dev/input)
        watch_input(cfg.get("button_keycode", 183), on_press, on_release)
        return
    try:
        l = LED(cfg["led_gpio"]); led = lambda on: l.on() if on else l.off()
    except Exception:
        pass
    b = Button(cfg["button_gpio"], pull_up=True, bounce_time=0.05)
    b.when_pressed, b.when_released = on_press, on_release
    threading.Event().wait()


def watch_input(code, on_press, on_release):
    import glob, select, struct
    fmt = struct.Struct("llHHi")
    while True:
        devs = [open(p, "rb", buffering=0) for p in glob.glob("/dev/input/event*")]
        if not devs:
            time.sleep(2); continue
        while True:
            for f in select.select(devs, [], [])[0]:
                data = f.read(fmt.size)
                if len(data) < fmt.size: continue
                _, _, typ, cod, val = fmt.unpack(data)
                if typ == 1 and cod == code:
                    if val == 1: on_press()
                    elif val == 0: on_release()


if __name__ == "__main__":
    main()
