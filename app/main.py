#!/usr/bin/env python3
"""Pingente IA — segure o botão, fale, solte. Teste no PC: python3 main.py --teclado"""
import os, signal, sys, tempfile, threading, time
from types import SimpleNamespace
import requests
import core
import health
import memory
import sim
import web_setup


def main():
    cfg = core.load_cfg()
    sim_mode = sim.is_simulator_mode()
    screen = sim.SimScreen(cfg) if sim_mode else core.ScreenSerial(cfg)
    if not cfg["llm"]["api_key"]:
        print(f"AVISO: falta api_key em {core.CFG_PATH} (ou XAI_API_KEY / GROQ_API_KEY)")
    voice = sim.SimVoice(cfg) if sim_mode else core.Voice(cfg)
    if not sim_mode:
        core.connect_bt(cfg)
    state = {"modo": "normal", "materia": "", "traducao": "", "last_reply": ""}
    mem = memory.OrbeMemory(cfg.get("memory_path"))
    ctx = SimpleNamespace(cfg=cfg, say=voice.say, beep=voice.beep, state=state,
                          location=lambda: core.get_location(cfg), screen=screen.send, memory=mem)
    tools, funcs = core.load_modules(ctx, os.path.join(os.path.dirname(os.path.abspath(__file__)), "modules"))
    agent = core.Agent(cfg, tools, funcs, state)
    agent.ctx = ctx
    print("Módulos:", ", ".join(funcs))
    busy = threading.Lock()
    rec_lock = threading.Lock()
    stop_event = threading.Event()

    def _on_signal(signum, _frame):
        print(f"Sinal {signum} recebido, encerrando Pingente...")
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _on_signal)
        except (ValueError, OSError):
            pass

    def turno(path, offline):
        screen.set_state("thinking")
        texto = core.transcribe_local(cfg, path) if offline else core.transcribe(cfg, path)
        print("Você:", texto, "(offline)" if offline else "")
        if not texto:
            screen.set_state("error")
            voice.say("Não entendi, tente de novo.", offline)
            return
        reply = agent.ask_offline(texto) if offline else agent.ask(texto)
        state["last_reply"] = reply
        mem.add_turn(texto, reply)
        screen.set_online(not offline)
        screen.set_state("speaking")
        print("IA:", reply)
        voice.say(reply, offline)
        if hasattr(voice, "wait"):
            voice.wait()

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
                screen.set_state("error")
                voice.say("Deu um erro, tente de novo.", True)
            finally:
                screen.set_state("idle")
                try: os.remove(path)
                except OSError: pass

    rec = {"path": None, "t": 0.0}

    def on_press():
        start_recording(rec, rec_lock, busy, voice, screen, led)

    def on_release():
        with rec_lock:
            if not rec["path"]:
                return
            path, rec["path"] = rec["path"], None
            t_start = rec["t"]
        voice.rec_stop(); led(False)
        if time.monotonic() - t_start < 0.6:
            cleanup_short_press(path, screen)
            return
        threading.Thread(target=process, args=(path,), daemon=True).start()

    led = lambda on: None
    screen.set_state("idle")

    def on_health_alert(kind, msg):
        handle_health_alert(kind, msg, screen, voice, busy, rec=rec, rec_lock=rec_lock)

    threading.Thread(
        target=watch_screen_events,
        args=(screen, voice, led, busy, state, funcs, cfg),
        kwargs={"rec": rec, "rec_lock": rec_lock, "stop_event": stop_event},
        daemon=True,
    ).start()
    threading.Thread(target=health.watch_health, args=(cfg, on_health_alert, stop_event), daemon=True).start()
    web_setup.start_background(cfg, screen=screen, memory=mem)
    voice.say("Pingente pronto.")
    def process_text(texto):
        with busy:
            try:
                offline = core.want_offline(cfg)
                screen.set_state("thinking")
                try:
                    reply = agent.ask_offline(texto) if offline else agent.ask(texto)
                except requests.exceptions.RequestException:
                    if offline or cfg.get("modo", "auto") == "online":
                        raise
                    offline = True
                    reply = agent.ask_offline(texto)
                state["last_reply"] = reply
                mem.add_turn(texto, reply)
                screen.set_online(not offline)
                screen.set_state("speaking")
                print("IA:", reply)
                voice.say(reply, offline)
                if hasattr(voice, "wait"):
                    voice.wait()
            except Exception as e:
                print("erro:", e)
                screen.set_state("error")
                voice.say("Deu um erro, tente de novo.", True)
            finally:
                screen.set_state("idle")

    try:
        if sim_mode:
            print("Modo simulador desktop ativado (fora do Raspberry Pi). Abrindo janela nativa...")
            sim.run_sim_window(screen, voice, process_text, stop_event)
            return
        if "--teclado" in sys.argv:
            while not stop_event.is_set():
                try:
                    input("Enter para começar a falar... "); on_press()
                    input("Enter para terminar... "); on_release()
                except (EOFError, KeyboardInterrupt):
                    stop_event.set()
                    break
            return
        sysled = "/sys/class/leds/pingente/brightness"
        if os.path.exists(sysled):
            def led(on):
                try:
                    with open(sysled, "w", encoding="utf-8") as f:
                        f.write("1" if on else "0")
                except OSError: pass
        try:
            from gpiozero import Button, LED
        except ImportError:                      # Buildroot: botão vem do overlay gpio-key (/dev/input)
            watch_input(cfg.get("button_keycode", 183), on_press, on_release, stop_event=stop_event)
            return
        try:
            l = LED(cfg["led_gpio"]); led = lambda on: l.on() if on else l.off()
        except Exception:
            pass
        b = Button(cfg["button_gpio"], pull_up=True, bounce_time=0.05)
        b.when_pressed, b.when_released = on_press, on_release
        stop_event.wait()
    finally:
        shutdown_cleanly(stop_event, voice, screen, led, rec=rec, rec_lock=rec_lock)


def watch_screen_events(screen, voice, led, busy, state, funcs, cfg,
                        rec=None, rec_lock=None, stop_event=None, poll_interval_s=0.1):
    """Escuta eventos do ESP32-S3 (toque CST9217 e emergência GPIO18) sem morrer em exceção."""
    while stop_event is None or not stop_event.is_set():
        try:
            ev = screen.poll_event()
            if ev:
                handle_screen_event(
                    ev, screen, voice, led, busy, state, funcs, cfg,
                    rec=rec, rec_lock=rec_lock,
                )
        except Exception as e:
            print("erro watch_screen_events:", e)
        if stop_event is not None:
            if stop_event.wait(poll_interval_s):
                break
        else:
            time.sleep(poll_interval_s)


def shutdown_cleanly(stop_event, voice, screen, led, rec=None, rec_lock=None):
    """Encerramento gracioso (SIGTERM/SIGINT): interrompe threads, áudio, gravação e coloca tela em sleep."""
    if stop_event is not None:
        stop_event.set()
    try:
        voice.stop()
    except Exception:
        pass
    try:
        voice.rec_stop()
    except Exception:
        pass
    try:
        led(False)
    except Exception:
        pass
    wav_path = None
    if isinstance(rec, dict):
        if rec_lock is not None:
            with rec_lock:
                wav_path, rec["path"] = rec.get("path"), None
        else:
            wav_path, rec["path"] = rec.get("path"), None
    if wav_path:
        try:
            if os.path.exists(wav_path):
                os.remove(wav_path)
        except OSError:
            pass
    try:
        screen.set_state("sleep")
    except Exception:
        pass
    try:
        screen.close()
    except Exception:
        pass


def start_recording(rec, rec_lock, busy, voice, screen, led):
    """Inicia gravação PTT de forma atômica, ignorando duplo on_press sem vazar .wav em /tmp."""
    voice.stop()
    if busy.locked():
        return None
    with rec_lock:
        if rec.get("path"):
            return None
        fd, wav_path = tempfile.mkstemp(suffix=".wav", dir="/tmp")
        os.close(fd)
        try:
            os.chmod(wav_path, 0o600)
        except OSError:
            pass
        rec["path"], rec["t"] = wav_path, time.monotonic()
    voice.beep(1000, 0.06)
    screen.set_state("listening")
    try:
        voice.rec_start(wav_path)
    except Exception:
        with rec_lock:
            if rec.get("path") == wav_path:
                rec["path"] = None
        try:
            if os.path.exists(wav_path):
                os.remove(wav_path)
        except OSError:
            pass
        try:
            led(False)
        except Exception:
            pass
        try:
            screen.set_state("idle")
        except Exception:
            pass
        return None
    led(True)
    return wav_path


def cleanup_short_press(path, screen):
    """Remove arquivo temporario de clique curto (< 0.6s) e devolve olhos para idle."""
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    screen.set_state("idle")


def _is_recording(rec, rec_lock=None):
    if not isinstance(rec, dict):
        return False
    if rec_lock is not None:
        with rec_lock:
            return bool(rec.get("path"))
    return bool(rec.get("path"))


def handle_health_alert(kind, msg, screen, voice, busy, rec=None, rec_lock=None):
    """Exibe e fala alerta de saúde sem atropelar turno ativo ou gravação PTT."""
    print(f"ALERTA SAUDE ({kind}): {msg}")
    if _is_recording(rec, rec_lock) or not busy.acquire(blocking=False):
        return False
    try:
        screen.set_state("error")
        voice.say(msg, True)
        if hasattr(voice, "wait"):
            voice.wait()
    finally:
        if not _is_recording(rec, rec_lock):
            screen.set_state("idle")
        busy.release()
    return True


def handle_screen_event(ev, screen, voice, led, busy, state, funcs, cfg,
                        tap_reset_s=1.5, rec=None, rec_lock=None):
    """Processa eventos assincronos vindos do ESP32-S3 (emergency e touch)."""
    if not isinstance(ev, dict):
        return None
    kind = ev.get("event")
    if kind == "emergency":
        print("EMERGENCIA acionada no GPIO", ev.get("gpio"))
        for step in (
            lambda: screen.set_state("emergency"),
            lambda: voice.stop(),
            lambda: voice.rec_stop(),
            lambda: led(False),
        ):
            try:
                step()
            except Exception:
                pass
        wav_path = None
        if isinstance(rec, dict):
            if rec_lock is not None:
                with rec_lock:
                    wav_path, rec["path"] = rec.get("path"), None
            else:
                wav_path, rec["path"] = rec.get("path"), None
        if wav_path:
            try:
                if os.path.exists(wav_path):
                    os.remove(wav_path)
            except OSError:
                pass
        if isinstance(funcs, dict):
            for key in ("parar_navegacao", "cancelar_lembretes"):
                if key in funcs:
                    try:
                        funcs[key]()
                    except Exception:
                        pass
        try:
            voice.say("Parada de emergência acionada.", True)
        except Exception:
            pass
    elif kind == "touch":
        action = ev.get("action")
        if action == "tap":
            if busy.locked() or _is_recording(rec, rec_lock):
                return None
            screen.set_state("happy")
            def _back_idle():
                if not busy.locked() and not _is_recording(rec, rec_lock):
                    screen.set_state("idle")
            t = threading.Timer(tap_reset_s, _back_idle)
            t.daemon = True
            t.start()
            return t
        elif action == "long_press":
            if _is_recording(rec, rec_lock) or not busy.acquire(blocking=False):
                return None

            def _speak_long_press():
                try:
                    last_reply = state.get("last_reply") if isinstance(state, dict) else None
                    fallback = funcs["hora_data"]() if (isinstance(funcs, dict) and "hora_data" in funcs) else "Pingente ativo."
                    msg = last_reply or fallback
                    screen.set_state("speaking")
                    voice.say(msg, core.want_offline(cfg))
                finally:
                    screen.set_state("idle")
                    busy.release()

            t = threading.Thread(target=_speak_long_press, daemon=True)
            t.start()
            return t
    return None


def watch_input(code, on_press, on_release, max_loops=None, stop_event=None, select_timeout_s=0.5):
    import glob, select, struct
    fmt = struct.Struct("llHHi")
    loops = 0
    while (max_loops is None or loops < max_loops) and (stop_event is None or not stop_event.is_set()):
        loops += 1
        devs = []
        try:
            for p in sorted(glob.glob("/dev/input/event*")):
                try:
                    devs.append(open(p, "rb", buffering=0))
                except OSError:
                    pass
            if not devs:
                wait_s = 0.1 if max_loops is not None else 2
                if stop_event is not None:
                    if stop_event.wait(wait_s):
                        break
                else:
                    time.sleep(wait_s)
                continue
            while stop_event is None or not stop_event.is_set():
                ready = select.select(devs, [], [], select_timeout_s)[0]
                if not ready:
                    continue
                for f in ready:
                    data = f.read(fmt.size)
                    if not data:
                        raise OSError("input_device_eof")
                    if len(data) < fmt.size:
                        continue
                    _, _, typ, cod, val = fmt.unpack(data)
                    if typ == 1 and cod == code:
                        try:
                            if val == 1:
                                on_press()
                            elif val == 0:
                                on_release()
                        except Exception as e:
                            print("erro callback watch_input:", e)
        except (OSError, ValueError):
            wait_s = 0.05 if max_loops is not None else 1
            if stop_event is not None:
                if stop_event.wait(wait_s):
                    break
            else:
                time.sleep(wait_s)
        finally:
            for f in devs:
                try:
                    f.close()
                except OSError:
                    pass


if __name__ == "__main__":
    main()
