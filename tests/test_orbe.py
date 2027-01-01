"""Suíte de testes automatizados do Orbe-OS v2."""
import json
import os
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock
import http.client
import stat
from urllib import error as urlerror, request

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

import core
import health
import memory
import screen_serial
import web_setup
from modules import grok_bot, memoria


class TestOrbeCore(unittest.TestCase):
    def test_load_cfg_resolves_xai_and_groq_keys(self):
        with mock.patch.dict(os.environ, {
            "XAI_API_KEY": "xai-123",
            "GROQ_API_KEY": "groq-456",
            "GROK_BOT_WEBHOOK_URL": "https://bot.example/hook",
            "GROK_BOT_WEBHOOK_SECRET": "sec-789",
        }, clear=False):
            cfg = core.load_cfg()
            self.assertEqual(cfg["llm"]["api_key"], "xai-123")
            self.assertEqual(cfg["vision"]["api_key"], "xai-123")
            self.assertEqual(cfg["stt"]["api_key"], "groq-456")
            self.assertEqual(cfg["grok_bot"]["webhook_url"], "https://bot.example/hook")
            self.assertEqual(cfg["grok_bot"]["webhook_secret"], "sec-789")

    def test_load_modules_includes_grok_bot_and_memoria(self):
        ctx = SimpleNamespace(cfg=core.load_cfg(), say=lambda *a: None, beep=lambda *a: None,
                              state={}, location=lambda: {}, screen=lambda *a: {}, memory=None)
        tools, funcs = core.load_modules(ctx, os.path.join(APP_DIR, "modules"))
        self.assertIn("enviar_grok_bot", funcs)
        self.assertIn("lembrar_preferencia", funcs)
        self.assertIn("ver_memoria", funcs)
        self.assertGreaterEqual(len(tools), 15)


class TestHealth(unittest.TestCase):
    def test_read_cpu_temp_c(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("71500\n")
            path = f.name
        try:
            self.assertAlmostEqual(health.read_cpu_temp_c(path), 71.5, places=2)
        finally:
            os.remove(path)

    def test_read_undervoltage_returns_bool(self):
        self.assertIsInstance(health.read_undervoltage(), bool)


class TestGrokBotModule(unittest.TestCase):
    def test_missing_webhook_url(self):
        ctx = SimpleNamespace(cfg={"grok_bot": {"webhook_url": ""}})
        fn = grok_bot.register(ctx)[0]["run"]
        res = fn(tarefa="checar status")
        self.assertIn("não configurado", res)

    def test_post_webhook_with_secret(self):
        ctx = SimpleNamespace(cfg={"grok_bot": {
            "webhook_url": "https://bot.example/hook",
            "webhook_secret": "topsecret",
            "timeout": 5,
        }})
        fn = grok_bot.register(ctx)[0]["run"]
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.raise_for_status.return_value = None
        with mock.patch("requests.post", return_value=fake_resp) as m_post:
            res = fn(tarefa="pesquisar bateria", contexto="orbe")
            self.assertIn("sucesso", res)
            _, kw = m_post.call_args
            self.assertEqual(kw["headers"]["X-Webhook-Secret"], "topsecret")
            self.assertEqual(kw["headers"]["Authorization"], "Bearer topsecret")


class TestScreenSerial(unittest.TestCase):
    def test_disconnected_screen_returns_error(self):
        ss = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/nao_existe_orbe"]}})
        with mock.patch.object(ss, "_ensure_reconnect_worker") as m_rec:
            self.assertEqual(ss.set_state("idle"), {"error": "screen_disconnected"})
            self.assertEqual(ss._last_state, {"state": "idle"})
            self.assertTrue(m_rec.called)
        with mock.patch.object(ss, "_ensure_reconnect_worker"):
            self.assertEqual(ss.set_online(True), {"error": "screen_disconnected"})
        self.assertIsNone(ss.poll_event())

    def test_io_error_triggers_reconnect_and_closes_fd(self):
        ss = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/nao_existe_orbe"]}})
        ss.fd = 99999
        with mock.patch("os.write", side_effect=OSError("broken pipe")),              mock.patch("os.close") as m_close,              mock.patch.object(ss, "_ensure_reconnect_worker") as m_rec:
            res = ss.set_state("listening")
            self.assertEqual(res, {"error": "screen_io"})
            self.assertIsNone(ss.fd)
            self.assertEqual(ss._last_state, {"state": "listening"})
            m_close.assert_called_once_with(99999)
            m_rec.assert_called_once()

    def test_poll_event_parses_touch_and_emergency(self):
        r_fd, w_fd = os.pipe()
        ss = screen_serial.ScreenSerial({"screen": {"devices": []}})
        ss.fd = r_fd
        try:
            os.write(w_fd, b'{"event":"touch","action":"tap"}\n')
            ev1 = ss.poll_event()
            self.assertEqual(ev1, {"event": "touch", "action": "tap"})

            os.write(w_fd, b'{"event":"emergency","gpio":18}\n')
            ev2 = ss.poll_event()
            self.assertEqual(ev2, {"event": "emergency", "gpio": 18})
        finally:
            os.close(r_fd)
            os.close(w_fd)
            ss.fd = None


class TestMemory(unittest.TestCase):
    def test_persistence_and_max_turns(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mem.json")
            m = memory.OrbeMemory(path=p, max_turns=2)
            m.add_turn("oi", "ola")
            m.add_turn("tudo bem?", "sim")
            m.add_turn("qual a hora?", "10h")
            m.set_pref("nome", "Hero")

            m2 = memory.OrbeMemory(path=p, max_turns=2)
            msgs = m2.recent_messages()
            self.assertEqual(len(msgs), 4)
            self.assertEqual(msgs[0]["content"], "tudo bem?")
            self.assertIn("Hero", m2.summary())

            ctx = SimpleNamespace(memory=m2)
            fns = {t["name"]: t["run"] for t in memoria.register(ctx)}
            self.assertIn("Hero", fns["ver_memoria"]())


class TestWebSetup(unittest.TestCase):
    def test_http_endpoints(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            cfg = core.load_cfg()
            mem = memory.OrbeMemory(path=os.path.join(td, "mem.json"))
            mem.set_pref("cidade", "SP")
            srv = web_setup.create_server(cfg, screen=None, memory=mem, cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                html_out = request.urlopen(base + "/").read().decode("utf-8")
                self.assertIn("Orbe-OS", html_out)

                st = json.loads(request.urlopen(base + "/api/status").read().decode("utf-8"))
                self.assertEqual(st["prefs"]["cidade"], "SP")

                req = request.Request(base + "/api/eyes", data=json.dumps({"state": "curious"}).encode(),
                                      headers={"Content-Type": "application/json"}, method="POST")
                eye_res = json.loads(request.urlopen(req).read().decode("utf-8"))
                self.assertTrue(eye_res["ok"])
                self.assertEqual(eye_res["state"], "curious")

                req2 = request.Request(base + "/api/config", data=json.dumps({"modo": "offline", "xai_api_key": "novo"}).encode(),
                                       headers={"Content-Type": "application/json"}, method="POST")
                cfg_res = json.loads(request.urlopen(req2).read().decode("utf-8"))
                self.assertTrue(cfg_res["ok"])
                with open(cfg_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertEqual(saved["modo"], "offline")
                self.assertEqual(saved["llm"]["api_key"], "novo")
            finally:
                srv.shutdown()
                srv.server_close()



class TestBuildrootIntegration(unittest.TestCase):
    def test_single_pingente_init_script(self):
        init_dir = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d"))
        scripts = sorted(f for f in os.listdir(init_dir) if "pingente" in f)
        self.assertEqual(scripts, ["S60pingente"])
        with open(os.path.join(init_dir, "S60pingente"), "r", encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn("killall", content)

    def test_post_build_maps_xai_groq_and_grok_bot(self):
        pb_path = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "post-build.sh"))
        with open(pb_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("XAI_API_KEY", content)
        self.assertIn("GROQ_API_KEY", content)
        self.assertIn("GROK_BOT_WEBHOOK_URL", content)
        self.assertIn("GROK_BOT_WEBHOOK_SECRET", content)

    def test_zram_config_and_swap_priorities(self):
        frag_path = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "linux.fragment"))
        with open(frag_path, "r", encoding="utf-8") as f:
            frag = f.read()
        self.assertIn("CONFIG_ZRAM=y", frag)
        self.assertIn("CONFIG_ZSMALLOC=y", frag)

        s20_path = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d", "S20swap"))
        with open(s20_path, "r", encoding="utf-8") as f:
            s20 = f.read()
        self.assertIn("swapon -p 100", s20)
        self.assertIn("swapon -p 10", s20)


class TestMainRuntimeResilience(unittest.TestCase):
    def test_cleanup_short_press_removes_wav_and_resets_idle(self):
        import main
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav_path = f.name
        screen = mock.Mock()
        main.cleanup_short_press(wav_path, screen)
        self.assertFalse(os.path.exists(wav_path))
        screen.set_state.assert_called_once_with("idle")

    def test_handle_screen_event_emergency_and_tap(self):
        import main
        screen = mock.Mock()
        voice = mock.Mock()
        led = mock.Mock()
        busy = threading.Lock()
        state = {"last_reply": "ok"}

        orbe_main.handle_screen_event({"event": "emergency", "gpio": 18}, screen, voice, led, busy, state, {}, {})
        screen.set_state.assert_called_with("emergency")
        voice.stop.assert_called_once()
        voice.rec_stop.assert_called_once()
        led.assert_called_once_with(False)

        screen.reset_mock()
        timer = orbe_main.handle_screen_event({"event": "touch", "action": "tap"}, screen, voice, led, busy, state, {}, {}, tap_reset_s=0.05)
        self.assertIsNotNone(timer)
        timer.join(timeout=1.0)
        self.assertEqual(screen.set_state.call_args_list, [mock.call("happy"), mock.call("idle")])

    def test_watch_input_closes_fds_on_oserror(self):
        import main
        fake_file = mock.Mock()
        fake_file.read.side_effect = OSError("device disconnected")
        with mock.patch("glob.glob", return_value=["/dev/input/event0"]),              mock.patch("builtins.open", return_value=fake_file),              mock.patch("select.select", return_value=([fake_file], [], [])):
            main.watch_input(183, lambda: None, lambda: None, max_loops=1)
        fake_file.close.assert_called_once()


class TestCiclo5WebAndFirmware(unittest.TestCase):
    def test_web_eyes_emergency_and_online_flag(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            screen = mock.Mock()
            screen.set_state.return_value = {"ok": True}
            screen.set_online.return_value = {"ok": True}
            srv = web_setup.create_server(core.load_cfg(), screen=screen, cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                req1 = request.Request(
                    base + "/api/eyes",
                    data=json.dumps({"state": "emergency", "online": False}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req1) as resp:
                    res1 = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res1["ok"])
                self.assertEqual(res1["state"], "emergency")
                self.assertFalse(res1["online"])
                screen.set_state.assert_called_with("emergency")
                screen.set_online.assert_called_with(False)

                req2 = request.Request(
                    base + "/api/eyes",
                    data=json.dumps({"online": True}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req2) as resp:
                    res2 = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res2["ok"])
                self.assertTrue(res2["online"])
                screen.set_online.assert_called_with(True)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_web_post_rejects_oversized_and_invalid_content_length(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            srv = web_setup.create_server(core.load_cfg(), cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("POST", "/api/eyes", body=b"{}", headers={"Content-Length": "abc"})
                r1 = conn.getresponse()
                r1.read()
                self.assertEqual(r1.status, 400)
                conn.close()

                conn2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                big = b"a" * (web_setup.MAX_POST_BYTES + 1)
                conn2.request("POST", "/api/config", body=big, headers={"Content-Type": "application/json"})
                r2 = conn2.getresponse()
                r2.read()
                self.assertEqual(r2.status, 413)
                conn2.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_web_config_atomic_write_and_chmod_600(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            srv = web_setup.create_server(core.load_cfg(), cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                base = f"http://127.0.0.1:{port}"
                req = request.Request(
                    base + "/api/config",
                    data=json.dumps({"modo": "online", "xai_api_key": "xai-sec", "webhook_secret": "wb-sec"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(req) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(res["ok"])
                mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
                self.assertEqual(mode, 0o600)
                leftovers = [f for f in os.listdir(td) if f.endswith(".tmp")]
                self.assertEqual(leftovers, [])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_firmware_applies_sleep_brightness_on_serial_sleep(self):
        ino_path = os.path.abspath(
            os.path.join(APP_DIR, "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino")
        )
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn('if (!strcmp(st, "sleep"))', ino)
        self.assertIn("currentBrightness = LCD_BRIGHTNESS_SLEEP;", ino)
        self.assertIn("panel->setBrightness(currentBrightness);", ino)


class TestCiclo7ModulesHardening(unittest.TestCase):
    def test_timer_validation_and_max_active(self):
        from modules import timer as mod_timer
        ctx = SimpleNamespace(beep=lambda *a: None, say=lambda *a: None)
        fns = {t["name"]: t["run"] for t in mod_timer.register(ctx)}
        self.assertIn("inválido", fns["lembrete"](minutos=0))
        self.assertIn("inválido", fns["lembrete"](minutos=-5))
        self.assertIn("inválido", fns["lembrete"](minutos=float("nan")))
        self.assertIn("inválido", fns["lembrete"](minutos=float("inf")))
        self.assertIn("inválido", fns["lembrete"](minutos="abc"))
        self.assertIn("muito longo", fns["lembrete"](minutos=9999))
        try:
            for i in range(mod_timer.MAX_ACTIVE_TIMERS):
                res = fns["lembrete"](minutos=60, texto=f"t{i}")
                self.assertIn("lembrete em", res)
            self.assertIn("limite", fns["lembrete"](minutos=60, texto="extra"))
        finally:
            fns["cancelar_lembretes"]()

    def test_calculadora_edge_cases(self):
        from modules import calculadora
        fn = calculadora.register(SimpleNamespace())[0]["run"]
        self.assertEqual(fn("2 + 3 * 4"), "14")
        self.assertIn("divisão por zero", fn("10 / 0"))
        self.assertIn("inválida", fn("sqrt(-1)"))
        self.assertIn("inválida", fn("ln(0)"))
        self.assertIn("inválida", fn("2 & 1"))
        self.assertIn("inválida", fn("1 + * 2"))
        self.assertIn("muito grande", fn("1e10 ^ 40"))
        self.assertIn("indefinido", fn("1e308 * 1e308"))

    def test_noticias_clamps_quantidade_and_skips_empty_cache(self):
        from modules import noticias
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "online", "cache_path": os.path.join(td, "cache.json")}
            ctx = SimpleNamespace(cfg=cfg)
            fn = noticias.register(ctx)[0]["run"]

            rss_ok = b"<rss><channel><item><title>Manchete 1 - Fonte</title></item><item><title>Manchete 2 - Fonte</title></item></channel></rss>"
            fake_r = mock.MagicMock(content=rss_ok, headers={})
            fake_r.__enter__.return_value = fake_r
            fake_r.iter_content.return_value = [rss_ok]
            fake_r.raise_for_status.return_value = None
            with mock.patch("requests.get", return_value=fake_r):
                res = fn(quantidade=-3)
                self.assertEqual(res, "Manchete 1")

            rss_empty = b"<rss><channel></channel></rss>"
            fake_empty = mock.MagicMock(content=rss_empty, headers={})
            fake_empty.__enter__.return_value = fake_empty
            fake_empty.iter_content.return_value = [rss_empty]
            fake_empty.raise_for_status.return_value = None
            with mock.patch("requests.get", return_value=fake_empty), mock.patch("modules.noticias.cache_put") as m_put:
                res2 = fn(assunto="nada", quantidade=5)
                self.assertEqual(res2, "sem notícias")
                m_put.assert_not_called()

    def test_clima_http_error_falls_back_to_cache_and_guards_location(self):
        import requests as req_lib
        from modules import clima
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "online", "cache_path": os.path.join(td, "cache.json")}
            ctx = SimpleNamespace(cfg=cfg, location=lambda: {})
            fn = clima.register(ctx)[0]["run"]

            # Sem fix de localização
            self.assertIn("indisponível", fn())

            # Erro HTTP 500 cai no fallback do cache
            fake_500 = mock.MagicMock()
            fake_500.__enter__.return_value = fake_500
            fake_500.raise_for_status.side_effect = req_lib.exceptions.HTTPError("500")
            with mock.patch("requests.get", return_value=fake_500),                  mock.patch("modules.clima.cache_get", return_value={"t": 0, "v": "SP: 25 graus"}):
                res = fn(cidade="SP")
                self.assertIn("SP: 25 graus", res)


class TestCiclo8GpsMemoryBt(unittest.TestCase):
    def test_gps_guards_empty_destino_missing_location_and_http_error(self):
        import requests as req_lib
        from modules import gps
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "online", "cache_path": os.path.join(td, "cache.json"), "places": {}}
            ctx_noloc = SimpleNamespace(cfg=cfg, location=lambda: None, say=lambda *a: None)
            fns_nl = {t["name"]: t["run"] for t in gps.register(ctx_noloc)}
            self.assertIn("informe um destino", fns_nl["navegar"](""))
            self.assertIn("indisponível", fns_nl["navegar"]("Paulista"))
            self.assertIn("indisponível", fns_nl["onde_estou"]())

            ctx_ok = SimpleNamespace(cfg=cfg, location=lambda: {"lat": -23.55, "lon": -46.63, "fonte": "gps"}, say=lambda *a: None)
            fns_ok = {t["name"]: t["run"] for t in gps.register(ctx_ok)}
            fake_500 = mock.Mock()
            fake_500.raise_for_status.side_effect = req_lib.exceptions.HTTPError("500")
            with mock.patch("requests.get", return_value=fake_500),                  mock.patch("modules.gps.cache_get", return_value={"t": 0, "v": "Av. Paulista, SP"}):
                res = fns_ok["onde_estou"]()
                self.assertIn("Av. Paulista, SP", res)

    def test_gps_dedicated_stop_event_cancels_previous_session(self):
        from modules import gps
        with tempfile.TemporaryDirectory() as td:
            cfg = {
                "modo": "offline",
                "cache_path": os.path.join(td, "cache.json"),
                "places": {"casa": {"lat": -23.56, "lon": -46.64}, "trabalho": {"lat": -23.57, "lon": -46.65}},
            }
            ctx = SimpleNamespace(cfg=cfg, location=lambda: {"lat": -23.55, "lon": -46.63, "fonte": "gps"}, say=lambda *a: None)
            fns = {t["name"]: t["run"] for t in gps.register(ctx)}
            captured_events = []
            real_thread = threading.Thread

            def fake_thread(target=None, args=(), daemon=True):
                captured_events.append(args[-1])
                return mock.Mock(start=lambda: None)

            with mock.patch("threading.Thread", side_effect=fake_thread):
                fns["navegar"]("casa")
                fns["navegar"]("trabalho")
                self.assertEqual(len(captured_events), 2)
                self.assertIsNot(captured_events[0], captured_events[1])
                self.assertTrue(captured_events[0].is_set())
                self.assertFalse(captured_events[1].is_set())
                fns["parar_navegacao"]()
                self.assertTrue(captured_events[1].is_set())

    def test_memory_atomic_save_chmod_600_and_no_tmp_leftover(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "memory.json")
            m = memory.OrbeMemory(path=p, max_turns=4)
            m.set_pref("idioma", "pt-BR")
            mode = stat.S_IMODE(os.stat(p).st_mode)
            self.assertEqual(mode, 0o600)
            leftovers = [f for f in os.listdir(td) if f.endswith(".tmp")]
            self.assertEqual(leftovers, [])

    def test_bt_sh_has_lockfile_reread_and_backoff(self):
        bt_path = os.path.join(APP_DIR, "bt.sh")
        with open(bt_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("read_mac()", content)
        self.assertIn("LOCK=", content)
        self.assertIn("BACKOFF=15", content)
        self.assertIn("BACKOFF=$((BACKOFF * 2))", content)


class TestCiclo9HealthCacheRun(unittest.TestCase):
    def test_read_mem_available_mb(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("MemTotal:         512000 kB\nMemAvailable:      65536 kB\n")
            path = f.name
        try:
            self.assertAlmostEqual(health.read_mem_available_mb(path), 64.0, places=1)
        finally:
            os.remove(path)

    def test_watch_health_boot_alert_low_ram_and_stop_event(self):
        stop = threading.Event()
        alerts = []

        def on_alert(kind, msg):
            alerts.append((kind, msg))
            stop.set()
            raise RuntimeError("callback error should not crash monitor")

        cfg = {"health": {"interval_s": 0.01, "max_temp_c": 70.0, "min_ram_mb": 48.0, "cooldown_s": 120.0}}
        with mock.patch("health.time.monotonic", return_value=5.0),              mock.patch("health.read_cpu_temp_c", return_value=45.0),              mock.patch("health.read_undervoltage", return_value=False),              mock.patch("health.read_mem_available_mb", return_value=32.0):
            health.watch_health(cfg, on_alert, stop_event=stop)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0][0], "low_ram")

    def test_web_status_exposes_mem_available_mb(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            srv = web_setup.create_server(core.load_cfg(), cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with mock.patch("health.read_mem_available_mb", return_value=128.5):
                    with request.urlopen(f"http://127.0.0.1:{port}/api/status") as resp:
                        st = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(st["mem_available_mb"], 128.5)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_cache_atomic_chmod_600_and_prunes_oldest(self):
        import cache as mod_cache
        with tempfile.TemporaryDirectory() as td:
            cfg = {"offline": {"cache_dir": td}}
            with mock.patch.object(mod_cache, "MAX_ENTRIES", 3):
                for i in range(5):
                    with mock.patch("cache.time.time", return_value=1000.0 + i):
                        mod_cache.put(cfg, "clima", f"k{i}", f"v{i}")
            db = mod_cache.load(cfg, "clima", {})
            self.assertEqual(sorted(db.keys()), ["k2", "k3", "k4"])
            cache_file = os.path.join(td, "clima.json")
            self.assertEqual(stat.S_IMODE(os.stat(cache_file).st_mode), 0o600)
            leftovers = [f for f in os.listdir(td) if f.endswith(".tmp")]
            self.assertEqual(leftovers, [])

    def test_run_sh_resets_backoff_after_60s_uptime(self):
        run_path = os.path.join(APP_DIR, "run.sh")
        with open(run_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("START_TS=$(date +%s)", content)
        self.assertIn('if [ "$UPTIME" -ge 60 ]; then', content)
        self.assertIn("BACKOFF=2", content)


class TestCiclo10CoreMemoryAndNet(unittest.TestCase):
    def test_agent_injects_memory_summary_and_handles_missing_ctx(self):
        ag = core.Agent(core.load_cfg(), [], {}, {})
        self.assertIsNone(ag.ctx)
        self.assertNotIn("Preferências salvas", ag.system())

        fake_mem = mock.Mock()
        fake_mem.summary.return_value = "Preferências salvas do usuário: nome: Hero."
        ag.ctx = SimpleNamespace(memory=fake_mem)
        self.assertIn("nome: Hero", ag.system())

        captured = {}

        def fake_llm_local(cfg, msgs):
            captured["sys"] = msgs[0]["content"]
            return "ok"

        with mock.patch("core.llm_local", side_effect=fake_llm_local):
            self.assertEqual(ag.ask_offline("oi tudo bem"), "ok")
        self.assertIn("nome: Hero", captured["sys"])

    def test_offline_route_parar_navegacao_and_ver_memoria(self):
        funcs = {
            "parar_navegacao": mock.Mock(return_value="navegação encerrada"),
            "ver_memoria": mock.Mock(return_value="Preferências salvas: café sem açúcar"),
        }
        self.assertEqual(core.offline_route("parar navegação", funcs, {}, None), "navegação encerrada")
        self.assertEqual(core.offline_route("cancelar rota agora", funcs, {}, None), "navegação encerrada")
        self.assertIn("café sem açúcar", core.offline_route("o que você lembra de mim?", funcs, {}, None))
        self.assertIn("café sem açúcar", core.offline_route("quais são minhas preferências", funcs, {}, None))

    def test_get_location_handles_gpsd_eof_without_busy_loop(self):
        fake_sock = mock.MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        fake_sock.recv.return_value = b""
        cfg = {"gps": True, "home": {"lat": -23.5, "lon": -46.6}}
        with mock.patch("socket.create_connection", return_value=fake_sock),              mock.patch("core.online", return_value=False):
            loc = core.get_location(cfg)
        self.assertEqual(loc["fonte"], "casa")
        self.assertEqual(fake_sock.recv.call_count, 1)
        fake_sock.__exit__.assert_called_once()

    def test_online_uses_monotonic_cache_and_closes_socket(self):
        fake_sock = mock.MagicMock()
        fake_sock.__enter__.return_value = fake_sock
        old_net = dict(core._net)
        try:
            core._net["t"] = None
            core._net["ok"] = False
            with mock.patch("core.time.monotonic", side_effect=[100.0, 100.0, 103.0]),                  mock.patch("socket.create_connection", return_value=fake_sock) as m_conn:
                self.assertTrue(core.online())
                self.assertTrue(core.online())
                self.assertEqual(m_conn.call_count, 1)
                fake_sock.__exit__.assert_called_once()
        finally:
            core._net.update(old_net)


class TestCiclo11ScreenSerialAndGrokBot(unittest.TestCase):
    def test_send_preserves_async_emergency_event_and_returns_reply(self):
        r_fd, w_fd = os.pipe()
        ss = screen_serial.ScreenSerial({"screen": {"devices": [], "timeout": 1.0}})
        ss.fd = r_fd
        try:
            os.write(w_fd, b'{"event":"emergency","gpio":18}\n{"ok":true,"screen":"eyes"}\n')
            with mock.patch("os.write", return_value=25):
                reply = ss.send("eyes", {"state": "idle"})
            self.assertEqual(reply, {"ok": True, "screen": "eyes"})
            ev = ss.poll_event()
            self.assertEqual(ev, {"event": "emergency", "gpio": 18})
        finally:
            os.close(r_fd)
            os.close(w_fd)
            ss.fd = None

    def test_send_eof_closes_fd_and_triggers_reconnect(self):
        r_fd, w_fd = os.pipe()
        os.close(w_fd)  # força EOF imediato no os.read(r_fd)
        ss = screen_serial.ScreenSerial({"screen": {"devices": [], "timeout": 1.0}})
        ss.fd = r_fd
        with mock.patch("os.write", return_value=25),              mock.patch.object(ss, "_ensure_reconnect_worker") as m_rec:
            res = ss.send("eyes", {"state": "idle"})
        self.assertEqual(res, {"error": "screen_io"})
        self.assertIsNone(ss.fd)
        m_rec.assert_called_once()

    def test_last_state_merges_set_state_and_set_online(self):
        ss = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/nao_existe_orbe"]}})
        with mock.patch.object(ss, "_ensure_reconnect_worker"):
            ss.set_state("thinking")
            ss.set_online(False)
        self.assertEqual(ss._last_state, {"state": "thinking", "online": False})

    def test_grok_bot_validates_empty_tarefa_and_invalid_url_scheme(self):
        ctx_ok = SimpleNamespace(cfg={"grok_bot": {"webhook_url": "https://bot.example/hook"}})
        fn_ok = grok_bot.register(ctx_ok)[0]["run"]
        self.assertIn("tarefa válida", fn_ok(tarefa="   "))

        ctx_bad = SimpleNamespace(cfg={"grok_bot": {"webhook_url": "ftp://bot.example/hook"}})
        fn_bad = grok_bot.register(ctx_bad)[0]["run"]
        self.assertIn("http:// ou https://", fn_bad(tarefa="checar status"))


class TestCiclo12MainAndCamera(unittest.TestCase):
    def test_long_press_is_non_blocking_and_respects_busy(self):
        import main
        screen = mock.Mock()
        voice = mock.Mock()
        led = mock.Mock()
        busy = threading.Lock()
        state = {"last_reply": "Oi Hero"}

        t = orbe_main.handle_screen_event({"event": "touch", "action": "long_press"}, screen, voice, led, busy, state, {}, {"modo": "offline"})
        self.assertIsInstance(t, threading.Thread)
        t.join(timeout=1.0)
        voice.say.assert_called_once_with("Oi Hero", True)
        self.assertFalse(busy.locked())

        with busy:
            t2 = orbe_main.handle_screen_event({"event": "touch", "action": "long_press"}, screen, voice, led, busy, state, {}, {"modo": "offline"})
            self.assertIsNone(t2)

    def test_emergency_cleans_ptt_wav_and_stops_navigation(self):
        import main
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav_path = f.name
        rec = {"path": wav_path, "t": 0.0}
        parar_nav = mock.Mock()
        screen = mock.Mock()
        voice = mock.Mock()
        led = mock.Mock()
        busy = threading.Lock()

        orbe_main.handle_screen_event(
            {"event": "emergency", "gpio": 18}, screen, voice, led, busy, {}, {"parar_navegacao": parar_nav}, {}, rec=rec
        )
        self.assertIsNone(rec["path"])
        self.assertFalse(os.path.exists(wav_path))
        parar_nav.assert_called_once()

    def test_camera_cleans_temp_photo_and_falls_back_without_api_key(self):
        from modules import camera
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(b"fakejpg")
            photo = f.name
        ctx = SimpleNamespace(
            cfg={"modo": "online", "vision": {"base_url": "https://api.x.ai/v1", "api_key": "", "model": "grok-2-vision-1212"}, "offline": {}},
            state={},
        )
        fn = camera.register(ctx)[0]["run"]
        with mock.patch("modules.camera._capturar", return_value=photo),              mock.patch("modules.camera._offline", return_value="ocr_ok") as m_off,              mock.patch("requests.post") as m_post:
            res = fn()
        self.assertEqual(res, "ocr_ok")
        m_post.assert_not_called()
        m_off.assert_called_once()
        self.assertFalse(os.path.exists(photo))

        # Também remove em caso de erro inesperado
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f2:
            f2.write(b"fakejpg2")
            photo2 = f2.name
        with mock.patch("modules.camera._capturar", return_value=photo2),              mock.patch("modules.camera._offline", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                fn()
        self.assertFalse(os.path.exists(photo2))


class TestCiclo14FirmwareAndModules(unittest.TestCase):
    def test_firmware_serial_overflow_debounce_and_wakeup(self):
        ino_path = os.path.abspath(
            os.path.join(APP_DIR, "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino")
        )
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn('errorReply("line_too_long")', ino)
        self.assertIn("EMERGENCY_DEBOUNCE_MS", ino)
        self.assertIn("TOUCH_DEBOUNCE_MS", ino)
        self.assertIn("LCD_BRIGHTNESS_ACTIVE", ino)

    def test_estudo_sanitizes_inputs_and_limits_length(self):
        from modules import estudo
        ctx = SimpleNamespace(state={})
        fns = {t["name"]: t["run"] for t in estudo.register(ctx)}
        self.assertIn("ligado", fns["modo_estudo"](True, materia="x" * 100))
        self.assertEqual(len(ctx.state["materia"]), estudo.MAX_MATERIA_LEN)
        self.assertIn("inglês", fns["modo_traducao"](True, idioma="   "))
        self.assertEqual(ctx.state["traducao"], "inglês")
        self.assertIn("desligado", fns["modo_traducao"](False))
        self.assertEqual(ctx.state["traducao"], "")

    def test_memoria_validates_empty_and_oversized(self):
        with tempfile.TemporaryDirectory() as td:
            m = memory.OrbeMemory(path=os.path.join(td, "mem.json"))
            ctx = SimpleNamespace(memory=m)
            fns = {t["name"]: t["run"] for t in memoria.register(ctx)}
            self.assertIn("válidos", fns["lembrar_preferencia"]("", "ok"))
            self.assertIn("válidos", fns["lembrar_preferencia"]("nome", "   "))
            self.assertIn("muito longo", fns["lembrar_preferencia"]("k" * 50, "ok"))
            self.assertIn("Anotei", fns["lembrar_preferencia"]("cor", "azul"))

    def test_hora_data_format(self):
        from modules import hora
        fn = hora.register(SimpleNamespace())[0]["run"]
        out = fn()
        self.assertIn(" de ", out)
        self.assertIn(":", out)


class TestCiclo19RamOomAndWifi(unittest.TestCase):
    def test_s55llama_skips_online_sets_nice_oom_and_cleans_pid(self):
        p = os.path.abspath(
            os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d", "S55llama")
        )
        with open(p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn('[ "$MODE" = "online" ]', txt)
        self.assertIn("nice -- -n 10 /usr/bin/llama-server", txt)
        self.assertIn("oom_score_adj", txt)
        self.assertIn("echo 500", txt)
        self.assertIn('rm -f "$PIDFILE"', txt)

    def test_s45wifi_disables_power_save_and_cleans_pidfiles(self):
        p = os.path.abspath(
            os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d", "S45wifi")
        )
        with open(p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("iw dev wlan0 set power_save off", txt)
        self.assertIn("rm -f /var/run/wpa_supplicant.pid /var/run/udhcpc.wlan0.pid", txt)

    def test_post_build_escapes_wifi_ssid_and_psk(self):
        import subprocess
        root = os.path.abspath(os.path.join(APP_DIR, ".."))
        script = os.path.join(root, "board", "pingente", "post-build.sh")
        with tempfile.TemporaryDirectory() as target:
            os.makedirs(os.path.join(target, "etc"), exist_ok=True)
            env = os.environ.copy()
            env["BR2_EXTERNAL_PINGENTE_PATH"] = root
            env["WIFI_SSID"] = 'Orbe "Net"\\1'
            env["WIFI_PSK"] = 's3nh@"\\ok'
            subprocess.run(["sh", script, target], env=env, check=True)
            wpa = os.path.join(target, "etc", "wpa_supplicant.conf")
            self.assertEqual(os.stat(wpa).st_mode & 0o777, 0o600)
            with open(wpa, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn('ssid="Orbe \\"Net\\"\\\\1"', content)
            self.assertIn('psk="s3nh@\\"\\\\ok"', content)


class TestCiclo22PowerOptimization(unittest.TestCase):
    def test_config_txt_disables_hdmi_and_act_led(self):
        p = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "config.txt"))
        with open(p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("dtoverlay=vc4-kms-v3d,nohdmi", txt)
        self.assertIn("dtparam=act_led_trigger=none", txt)
        self.assertIn("dtparam=act_led_activelow=off", txt)

    def test_firmware_sleep_cpu_80mhz_and_deep_sleep_brightness_zero(self):
        p = os.path.abspath(
            os.path.join(APP_DIR, "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino")
        )
        with open(p, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn("CPU_FREQ_SLEEP_MHZ        = 80", ino)
        self.assertIn("CPU_FREQ_ACTIVE_MHZ       = 240", ino)
        self.assertIn("setCpuFrequencyMhz(CPU_FREQ_SLEEP_MHZ)", ino)
        self.assertIn("setCpuFrequencyMhz(CPU_FREQ_ACTIVE_MHZ)", ino)
        self.assertIn("DEEP_SLEEP_TIMEOUT_MS     = 300000", ino)
        self.assertIn("LCD_BRIGHTNESS_DEEP_SLEEP = 0", ino)


class TestCiclo24WebSecretsAndConfigExample(unittest.TestCase):
    def test_web_config_masks_secrets_on_get_and_preserves_on_masked_or_empty_post(self):
        import urllib.request
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            cfg = {
                "modo": "auto",
                "llm": {"api_key": "xai-super-secret"},
                "vision": {"api_key": "xai-super-secret"},
                "stt": {"api_key": "gsk-super-secret"},
                "grok_bot": {"webhook_url": "https://example.com/hook", "webhook_secret": "wb-super-secret"},
                "places": {},
            }
            srv = web_setup.create_server(cfg, cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/config") as r:
                    raw = r.read().decode("utf-8")
                self.assertNotIn("xai-super-secret", raw)
                self.assertNotIn("gsk-super-secret", raw)
                self.assertNotIn("wb-super-secret", raw)
                data = json.loads(raw)
                self.assertEqual(data["xai_api_key"], "***")
                self.assertEqual(data["groq_api_key"], "***")
                self.assertEqual(data["grok_bot"]["webhook_secret"], "***")

                # POST with masked/empty values must preserve existing secrets
                payload = json.dumps({
                    "modo": "online",
                    "xai_api_key": "***",
                    "groq_api_key": "",
                    "webhook_secret": "   ",
                }).encode("utf-8")
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/config",
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])
                self.assertEqual(cfg["modo"], "online")
                self.assertEqual(cfg["llm"]["api_key"], "xai-super-secret")
                self.assertEqual(cfg["stt"]["api_key"], "gsk-super-secret")
                self.assertEqual(cfg["grok_bot"]["webhook_secret"], "wb-super-secret")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_config_example_has_all_required_keys_and_empty_secrets(self):
        p = os.path.join(APP_DIR, "config.example.json")
        with open(p, "r", encoding="utf-8") as f:
            cex = json.load(f)
        for k in ("stt", "llm", "vision", "modo", "places", "offline", "grok_bot", "screen", "health", "web_setup", "memory_path"):
            self.assertIn(k, cex)
        self.assertEqual(cex["offline"]["camera_ocr_timeout_s"], 45)
        self.assertEqual(cex["llm"]["api_key"], "")
        self.assertEqual(cex["vision"]["api_key"], "")
        self.assertEqual(cex["stt"]["api_key"], "")
        self.assertEqual(cex["grok_bot"]["webhook_secret"], "")


class TestCiclo26InitScriptsAndPermissions(unittest.TestCase):
    def test_all_init_scripts_are_executable_and_valid_posix_sh(self):
        import glob, subprocess
        init_dir = os.path.abspath(
            os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d")
        )
        scripts = sorted(glob.glob(os.path.join(init_dir, "S*")))
        self.assertGreaterEqual(len(scripts), 5)
        for sp in scripts:
            mode = os.stat(sp).st_mode
            self.assertTrue(bool(mode & 0o111), f"{sp} sem permissao de execucao (+x)")
            subprocess.run(["sh", "-n", sp], check=True)

    def test_s50pulseaudio_cleans_pidfile_and_post_build_enforces_755(self):
        root = os.path.abspath(os.path.join(APP_DIR, ".."))
        pa = os.path.join(root, "board", "pingente", "overlay", "etc", "init.d", "S50pulseaudio")
        pb = os.path.join(root, "board", "pingente", "post-build.sh")
        with open(pa, "r", encoding="utf-8") as f:
            self.assertIn('rm -f "$PIDFILE"', f.read())
        with open(pb, "r", encoding="utf-8") as f:
            self.assertIn('chmod 755 "$TARGET_DIR"/etc/init.d/S*', f.read())


class TestCiclo27BuildWorkflow(unittest.TestCase):
    def test_build_workflow_exports_all_secrets_and_runs_tests_before_compile(self):
        wf_path = os.path.abspath(os.path.join(APP_DIR, "..", ".github", "workflows", "build.yml"))
        with open(wf_path, "r", encoding="utf-8") as f:
            wf = f.read()
        for sec in (
            "XAI_API_KEY",
            "GROQ_API_KEY",
            "GROK_BOT_WEBHOOK_URL",
            "GROK_BOT_WEBHOOK_SECRET",
            "WIFI_SSID",
            "WIFI_PSK",
            "BT_MAC",
        ):
            self.assertIn(f"secrets.{sec}", wf)
        self.assertIn('sh -n "$s"', wf)
        idx_test = wf.index("python3 -W error::ResourceWarning -m unittest discover -s tests -v")
        idx_build = wf.index("Compilar (leva de 1 a 2 horas)")
        self.assertLess(idx_test, idx_build)


class TestCiclo29VoiceTmpLeakAndRootPasswd(unittest.TestCase):
    def test_voice_stop_removes_queued_tmp_files(self):
        import queue
        v = object.__new__(core.Voice)
        import queue
        v.tq = queue.Queue()
        v.pq = queue.Queue()
        v.gen = 1
        v.play = None
        p1 = core._mktemp_0600(".wav")
        p2 = core._mktemp_0600(".mp3")
        v.pq.put((1, p1))
        v.pq.put((1, p2))
        v.stop()
        self.assertFalse(os.path.exists(p1))
        self.assertFalse(os.path.exists(p2))
        self.assertEqual(v.gen, 2)

    def test_no_tempfile_mktemp_in_core_and_rec_stop_waits_after_kill(self):
        with open(os.path.join(APP_DIR, "core.py"), "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertNotIn("tempfile.mktemp", txt)
        self.assertIn("timeout=60", txt)
        self.assertIn("p.kill()", txt)
        self.assertIn("p.wait(timeout=2)", txt)

    def test_workflow_escapes_root_password_without_sed(self):
        wf_path = os.path.abspath(os.path.join(APP_DIR, "..", ".github", "workflows", "build.yml"))
        with open(wf_path, "r", encoding="utf-8") as f:
            wf = f.read()
        self.assertNotIn("sed -i", wf)
        self.assertIn("BR2_TARGET_GENERIC_ROOT_PASSWD", wf)
        self.assertIn('os.environ["ROOT_PASSWORD"]', wf)


class TestCiclo31ResilienceWebLockAndCameraTmp(unittest.TestCase):
    def test_transcribe_and_llm_chat_raise_value_error_on_malformed_json(self):
        fake_resp = mock.MagicMock()
        fake_resp.raise_for_status.return_value = None
        fake_resp.json.return_value = {"text": None}
        cfg = {
            "stt": {"base_url": "https://x.test", "api_key": "k", "model": "m"},
            "llm": {"base_url": "https://x.test", "api_key": "k", "model": "m"},
        }
        p = core._mktemp_0600(".wav")
        try:
            with mock.patch.object(core.requests, "post", return_value=fake_resp):
                with self.assertRaises(ValueError):
                    core.transcribe(cfg, p)
                fake_resp.json.return_value = {"choices": []}
                with self.assertRaises(ValueError):
                    core.llm_chat(cfg, [{"role": "user", "content": "oi"}])
        finally:
            core._safe_remove(p)

    def test_agent_ask_does_not_duplicate_user_on_failure(self):
        ag = core.Agent({"llm": {"base_url": "https://x.test", "api_key": "k", "model": "m"}}, [], {}, {})
        with mock.patch.object(core, "llm_chat", side_effect=RuntimeError("net_down")):
            with self.assertRaises(RuntimeError):
                ag.ask("oi")
        self.assertEqual(ag.history, [])

    def test_web_config_rejects_invalid_webhook_url_and_uses_lock(self):
        import urllib.error, urllib.request
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "auto", "grok_bot": {"webhook_url": "https://ok.test"}}
            srv = web_setup.create_server(cfg, cfg_path=os.path.join(td, "c.json"), host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/config",
                    data=json.dumps({"webhook_url": "ftp://bad.test"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 400)
                ctx.exception.close()
                self.assertEqual(cfg["grok_bot"]["webhook_url"], "https://ok.test")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_camera_capturar_uses_mkstemp_0600_and_cleans_on_fail(self):
        from modules import camera
        with mock.patch.object(camera.shutil, "which", return_value=None):
            self.assertIsNone(camera._capturar())
        with open(os.path.join(APP_DIR, "modules", "camera.py"), "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("tempfile.mkstemp(", txt)
        self.assertNotIn("/tmp/pingente_foto.jpg", txt)


class TestCiclo33SerialBtAndRunHardening(unittest.TestCase):
    def test_screen_serial_open_closes_fd_on_termios_error(self):
        import termios
        s = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/fake0"]}})
        with mock.patch.object(screen_serial.os, "open", return_value=77),              mock.patch.object(screen_serial.termios, "tcgetattr", side_effect=termios.error("bad")),              mock.patch.object(screen_serial.os, "close") as m_close:
            self.assertFalse(s._open())
            m_close.assert_called_once_with(77)
            self.assertIsNone(s.fd)

    def test_screen_serial_caps_rx_buf_without_newline(self):
        s = screen_serial.ScreenSerial({})
        s._append_rx_locked(b"x" * (screen_serial.MAX_RX_BUF_BYTES + 100))
        self.assertEqual(s._rx_buf, b"")

    def test_bt_sh_validates_mac_and_ensures_profile_when_connected(self):
        with open(os.path.join(APP_DIR, "bt.sh"), "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("valid_mac()", txt)
        self.assertIn("ensure_profile()", txt)
        self.assertGreaterEqual(txt.count("ensure_profile"), 3)

    def test_run_sh_guards_numeric_last_time_and_writes_atomically(self):
        with open(os.path.join(APP_DIR, "run.sh"), "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("""case "$LT" in ''|*[!0-9]*) LT=0 ;; esac""", txt)
        self.assertIn('${LAST_TIME}.tmp" && mv -f "${LAST_TIME}.tmp" "$LAST_TIME"', txt)



import main as orbe_main


class TestCiclo35EmergencyShutdownAndHealthHardening(unittest.TestCase):
    def test_watch_screen_events_survives_exception_and_stops_on_event(self):
        stop = threading.Event()
        calls = {"n": 0}
        events = [{"event": "emergency", "gpio": 18}]
        screen = mock.MagicMock()

        def fake_poll():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient_serial_glitch")
            if calls["n"] == 2:
                return events[0]
            stop.set()
            return None

        screen.poll_event.side_effect = fake_poll
        voice = mock.MagicMock()
        orbe_main.watch_screen_events(
            screen, voice, lambda _on: None, threading.Lock(), {}, {}, {},
            stop_event=stop, poll_interval_s=0.01,
        )
        screen.set_state.assert_any_call("emergency")
        voice.stop.assert_called_once()

    def test_emergency_uses_rec_lock_and_cancels_reminders(self):
        rec_lock = threading.Lock()
        p = core._mktemp_0600(".wav")
        rec = {"path": p, "t": 1.0}
        screen = mock.MagicMock()
        voice = mock.MagicMock()
        canceled = []
        funcs = {
            "parar_navegacao": lambda: canceled.append("nav"),
            "cancelar_lembretes": lambda: canceled.append("rem"),
        }
        orbe_main.handle_screen_event(
            {"event": "emergency", "gpio": 18},
            screen, voice, lambda _on: None, threading.Lock(), {}, funcs, {},
            rec=rec, rec_lock=rec_lock,
        )
        self.assertIsNone(rec["path"])
        self.assertFalse(os.path.exists(p))
        self.assertEqual(canceled, ["nav", "rem"])

    def test_shutdown_cleanly_stops_audio_removes_wav_and_sleeps_screen(self):
        stop = threading.Event()
        rec_lock = threading.Lock()
        p = core._mktemp_0600(".wav")
        rec = {"path": p, "t": 1.0}
        voice = mock.MagicMock()
        screen = mock.MagicMock()
        led_states = []
        orbe_main.shutdown_cleanly(stop, voice, screen, led_states.append, rec=rec, rec_lock=rec_lock)
        self.assertTrue(stop.is_set())
        voice.stop.assert_called_once()
        voice.rec_stop.assert_called_once()
        self.assertEqual(led_states, [False])
        self.assertIsNone(rec["path"])
        self.assertFalse(os.path.exists(p))
        screen.set_state.assert_called_once_with("sleep")
        screen.close.assert_called_once()

    def test_watch_health_independent_cooldown_per_alert_type(self):
        stop = threading.Event()
        alerts = []
        calls = {"n": 0}

        def on_alert(kind, msg):
            alerts.append(kind)

        def fake_temp():
            calls["n"] += 1
            if calls["n"] >= 2:
                stop.set()
            return 75.0 if calls["n"] >= 2 else 50.0

        cfg = {"health": {"interval_s": 1.0, "cooldown_s": 120.0, "max_temp_c": 70.0, "min_ram_mb": 48.0}}
        with mock.patch.object(health, "read_cpu_temp_c", side_effect=fake_temp),              mock.patch.object(health, "read_undervoltage", return_value=True),              mock.patch.object(health, "read_mem_available_mb", return_value=30.0),              mock.patch.object(stop, "wait", return_value=False):
            health.watch_health(cfg, on_alert, stop_event=stop)
        # First tick fires undervoltage + low_ram; second tick still fires temp despite 120s cooldown on others
        self.assertEqual(alerts, ["undervoltage", "low_ram", "temp"])

    def test_sanitize_health_cfg_falls_back_on_invalid_values(self):
        bad_cfg = {"health": {"interval_s": -5, "cooldown_s": "abc", "max_temp_c": 0, "min_ram_mb": -10}}
        s = health.sanitize_health_cfg(bad_cfg)
        self.assertEqual(s["interval_s"], health.DEFAULT_INTERVAL_S)
        self.assertEqual(s["cooldown_s"], health.DEFAULT_COOLDOWN_S)
        self.assertEqual(s["max_temp_c"], health.DEFAULT_MAX_TEMP_C)
        self.assertEqual(s["min_ram_mb"], health.DEFAULT_MIN_RAM_MB)



class TestCiclo37MemoryGrokBotAndInitHardening(unittest.TestCase):
    def test_memory_sanitizes_corrupt_json_limits_and_empty_pref(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mem.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({
                    "turns": ["bad_entry", 123, {"user": "x" * 700, "assistant": "ok"}],
                    "prefs": {"": "v", "bad_val": 123, "idioma": "pt-BR"},
                }, f)
            m = memory.OrbeMemory(p, max_turns="invalid")
            self.assertEqual(m.max_turns, memory.DEFAULT_MAX_TURNS)
            self.assertEqual(m.recent_messages(0), [])
            self.assertEqual(m.recent_messages(-3), [])
            msgs = m.recent_messages()
            self.assertEqual(len(msgs), 2)
            self.assertEqual(len(msgs[0]["content"]), memory.MAX_TURN_CHARS)
            self.assertEqual(m.get_prefs(), {"idioma": "pt-BR"})
            self.assertFalse(m.set_pref("   ", "nada"))
            for i in range(memory.MAX_PREFS + 5):
                m.set_pref(f"k{i}", f"v{i}")
            self.assertEqual(len(m.get_prefs()), memory.MAX_PREFS)

    def test_grok_bot_sanitizes_timeout_and_hides_url_in_errors(self):
        from modules import grok_bot
        self.assertEqual(grok_bot._sanitize_timeout(True), grok_bot.WEBHOOK_TIMEOUT_S)
        self.assertEqual(grok_bot._sanitize_timeout(-2), grok_bot.WEBHOOK_TIMEOUT_S)
        self.assertEqual(grok_bot._sanitize_timeout(999), grok_bot.MAX_WEBHOOK_TIMEOUT_S)
        ctx = SimpleNamespace(cfg={"grok_bot": {
            "webhook_url": "https://hooks.test/run?token=SEGREDO_URL_123",
            "timeout": "invalido",
        }})
        fn = grok_bot.register(ctx)[0]["run"]
        with mock.patch.object(grok_bot.requests, "post", side_effect=grok_bot.requests.exceptions.ConnectionError("https://hooks.test/run?token=SEGREDO_URL_123")):
            out = fn("testar")
        self.assertNotIn("SEGREDO_URL_123", out)
        self.assertNotIn("hooks.test", out)

    def test_init_scripts_atomic_swap_and_no_duplicate_daemons(self):
        init_dir = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d"))
        with open(os.path.join(init_dir, "S20swap"), "r", encoding="utf-8") as f:
            s20 = f.read()
        with open(os.path.join(init_dir, "S55llama"), "r", encoding="utf-8") as f:
            s55 = f.read()
        with open(os.path.join(init_dir, "S60pingente"), "r", encoding="utf-8") as f:
            s60 = f.read()
        self.assertIn("$SWAP.tmp", s20)
        self.assertIn('mv -f "$SWAP.tmp" "$SWAP"', s20)
        self.assertIn("kill -0", s55)
        self.assertIn("--retry=TERM/5/KILL/2", s55)
        self.assertIn("kill -0", s60)
        self.assertIn("--retry=TERM/5/KILL/2", s60)



class TestCiclo39DeepSleepCacheEstudoAndInitHardening(unittest.TestCase):
    def test_firmware_skips_render_in_deep_sleep_and_guards_null_gfx(self):
        ino_path = os.path.abspath(os.path.join(APP_DIR, "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"))
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn("SLEEP_FRAME_INTERVAL_US", ino)
        self.assertIn("bool sleepTimerActive = false;", ino)
        self.assertIn("if (!gfx) { delay(20); return; }", ino)
        self.assertIn('if (!gfx) { errorReply("display_not_ready"); return; }', ino)
        self.assertIn("if (currentBrightness == LCD_BRIGHTNESS_DEEP_SLEEP)", ino)

    def test_cache_put_handles_corrupt_timestamp_during_eviction(self):
        import cache as orbe_cache
        with tempfile.TemporaryDirectory() as td:
            cfg = {"offline": {"cache_dir": td}}
            db = {f"k{i}": {"v": i, "t": "bad_ts" if i == 0 else (None if i == 1 else float(i))} for i in range(orbe_cache.MAX_ENTRIES)}
            orbe_cache.save(cfg, "corrupt", db)
            self.assertTrue(orbe_cache.put(cfg, "corrupt", "novo", "ok"))
            loaded = orbe_cache.load(cfg, "corrupt", {})
            self.assertEqual(len(loaded), orbe_cache.MAX_ENTRIES)
            self.assertIn("novo", loaded)

    def test_estudo_parse_bool_turns_off_on_false_strings(self):
        from modules import estudo
        state = {"modo": "estudo", "materia": "fisica", "traducao": "inglês"}
        ctx = SimpleNamespace(state=state)
        tools = {t["name"]: t["run"] for t in estudo.register(ctx)}
        for falsy in ("false", "0", "não", "nao", "off"):
            state["modo"] = "estudo"
            self.assertIn("desligado", tools["modo_estudo"](falsy))
            self.assertEqual(state["modo"], "normal")
            state["traducao"] = "inglês"
            self.assertIn("desligado", tools["modo_traducao"](falsy))
            self.assertEqual(state["traducao"], "")

    def test_s45wifi_and_s50pulseaudio_guard_duplicates_and_clean_socket(self):
        init_dir = os.path.abspath(os.path.join(APP_DIR, "..", "board", "pingente", "overlay", "etc", "init.d"))
        with open(os.path.join(init_dir, "S45wifi"), "r", encoding="utf-8") as f:
            s45 = f.read()
        with open(os.path.join(init_dir, "S50pulseaudio"), "r", encoding="utf-8") as f:
            s50 = f.read()
        self.assertIn("is_running()", s45)
        self.assertIn("/var/run/wpa_supplicant/wlan0", s45)
        self.assertIn("is_running()", s50)
        self.assertIn("kill -0", s50)



class TestCiclo41OfflineModulesRobustness(unittest.TestCase):
    def test_timer_uses_monotonic_sanitizes_text_and_handles_audio_error(self):
        from modules import timer as mod_timer
        ctx = SimpleNamespace(
            beep=mock.MagicMock(side_effect=RuntimeError("audio_fail")),
            say=mock.MagicMock(side_effect=RuntimeError("tts_fail")),
        )
        tools = {t["name"]: t["run"] for t in mod_timer.register(ctx)}
        out = tools["lembrete"](10, texto=None)
        self.assertIn(mod_timer.DEFAULT_TEXT, out)
        # Simula salto de relógio NTP em time.time() sem afetar listar_lembretes()
        with mock.patch.object(mod_timer.time, "time", return_value=9999999999.0):
            listed = tools["listar_lembretes"]()
        self.assertIn(mod_timer.DEFAULT_TEXT, listed)
        tools["cancelar_lembretes"]()

    def test_gps_validates_coord_bounds_and_corrupt_cache(self):
        from modules import gps as mod_gps
        self.assertFalse(mod_gps._valid_loc({"lat": 95.0, "lon": 0.0}))
        self.assertFalse(mod_gps._valid_loc({"lat": 0.0, "lon": -200.0}))
        self.assertTrue(mod_gps._valid_loc({"lat": -23.55, "lon": -46.63}))
        self.assertIsNone(mod_gps._cached_coords({"v": ["bad"]}))
        self.assertIsNone(mod_gps._cached_coords({"v": [99.0, 0.0]}))
        self.assertEqual(mod_gps._cached_coords({"v": [-23.5, -46.6]}), (-23.5, -46.6))
        self.assertEqual(mod_gps.frase(None), "Siga em frente")

    def test_clima_and_noticias_safe_offline_cache_and_rss_cap(self):
        from modules import clima as mod_clima, noticias as mod_noticias
        import cache as orbe_cache
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "offline", "offline": {"cache_dir": td}}
            orbe_cache.save(cfg, "clima", {"aqui": {"v": "25 graus"}})  # sem chave 't'
            orbe_cache.save(cfg, "noticias", {"geral": "corrompido"})
            ctx = SimpleNamespace(cfg=cfg, location=lambda: {"lat": -23.5, "lon": -46.6})
            fn_clima = mod_clima.register(ctx)[0]["run"]
            fn_not = mod_noticias.register(ctx)[0]["run"]
            out_c = fn_clima(cidade=123, dia=True)
            self.assertIn("25 graus", out_c)
            out_n = fn_not(assunto=None, quantidade=True)
            self.assertIn("Sem internet", out_n)
            # Testa teto MAX_RSS_BYTES no modo online
            cfg_on = {"modo": "online", "offline": {"cache_dir": td}}
            ctx_on = SimpleNamespace(cfg=cfg_on)
            fn_not_on = mod_noticias.register(ctx_on)[0]["run"]
            fake_resp = mock.MagicMock()
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.headers = {}
            fake_resp.raise_for_status.return_value = None
            fake_resp.iter_content.return_value = [b"x" * (mod_noticias.MAX_RSS_BYTES + 1)]
            with mock.patch.object(mod_noticias.requests, "get", return_value=fake_resp):
                self.assertIn("grande demais", fn_not_on())



class TestCiclo43CalcCameraWebRobustness(unittest.TestCase):
    def test_calculadora_round_two_args_and_blocks_chained_pow_dos(self):
        from modules import calculadora as mod_calc
        fn = mod_calc.register(SimpleNamespace())[0]["run"]
        self.assertEqual(fn("round(3.14159, 2)"), "3.14")
        self.assertEqual(fn("2,5 + 1,5"), "4.0")
        self.assertIn("erro", fn("((10**100)**100)"))
        self.assertIn("erro", fn("(-1)**0.5"))
        self.assertIn("erro", fn("1+" * 120 + "1"))

    def test_camera_handles_none_pergunta_missing_base_url_and_bad_ocr_timeout(self):
        from modules import camera as mod_cam
        self.assertEqual(mod_cam._sanitize_ocr_timeout(True), mod_cam.DEFAULT_OCR_TIMEOUT_S)
        self.assertEqual(mod_cam._sanitize_ocr_timeout("abc"), mod_cam.DEFAULT_OCR_TIMEOUT_S)
        self.assertEqual(mod_cam._sanitize_ocr_timeout(999), mod_cam.MAX_OCR_TIMEOUT_S)
        p = core._mktemp_0600(".jpg")
        ctx = SimpleNamespace(
            cfg={"modo": "online", "vision": {"api_key": "k", "base_url": None, "model": "m"},
                 "offline": {"camera_ocr_timeout_s": "bad"}},
            state={"modo": "estudo"},
        )
        fn = mod_cam.register(ctx)[0]["run"]
        with mock.patch.object(mod_cam, "_capturar", return_value=p),              mock.patch.object(mod_cam.shutil, "which", return_value=None):
            out = fn(pergunta=None)
        self.assertIn("não encontrei texto", out)
        self.assertFalse(os.path.exists(p))

    def test_web_setup_sanitizes_port_and_locks_get(self):
        self.assertEqual(web_setup._sanitize_port(True), web_setup.DEFAULT_WEB_PORT)
        self.assertEqual(web_setup._sanitize_port(0), web_setup.DEFAULT_WEB_PORT)
        self.assertEqual(web_setup._sanitize_port(70000), web_setup.DEFAULT_WEB_PORT)
        self.assertEqual(web_setup._sanitize_port("bad"), web_setup.DEFAULT_WEB_PORT)
        self.assertEqual(web_setup._sanitize_port(8082), 8082)
        with open(os.path.join(APP_DIR, "web_setup.py"), "r", encoding="utf-8") as f:
            ws = f.read()
        self.assertGreaterEqual(ws.count("with cfg_lock:"), 3)



class TestCiclo45MemoryDeleteAndPttGuard(unittest.TestCase):
    def test_memory_delete_pref_exact_case_insensitive_and_persists(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mem.json")
            m = memory.OrbeMemory(path=p)
            m.set_pref("Café", "sem açúcar")
            m.set_pref("música", "rock")
            self.assertTrue(m.delete_pref("café"))
            self.assertFalse(m.delete_pref("café"))
            self.assertFalse(m.delete_pref(""))
            self.assertTrue(m.delete_pref("música"))
            m2 = memory.OrbeMemory(path=p)
            self.assertEqual(m2.get_prefs(), {})

    def test_memoria_module_esquecer_preferencia(self):
        from modules import memoria as mod_mem
        with tempfile.TemporaryDirectory() as td:
            m = memory.OrbeMemory(path=os.path.join(td, "mem.json"))
            m.set_pref("nome", "Hero")
            tools = {t["name"]: t["run"] for t in mod_mem.register(SimpleNamespace(memory=m))}
            self.assertIn("esquecer_preferencia", tools)
            self.assertIn("válida", tools["esquecer_preferencia"](""))
            self.assertIn("válida", tools["esquecer_preferencia"](None))
            self.assertIn("Esqueci", tools["esquecer_preferencia"]("NOME"))
            self.assertIn("Não encontrei", tools["esquecer_preferencia"]("nome"))

    def test_start_recording_ignores_double_press_without_leaking_wav(self):
        import main
        rec = {"path": None, "t": 0.0}
        rec_lock = threading.Lock()
        busy = threading.Lock()
        voice = mock.Mock()
        screen = mock.Mock()
        led = mock.Mock()
        p1 = main.start_recording(rec, rec_lock, busy, voice, screen, led)
        try:
            self.assertIsNotNone(p1)
            self.assertTrue(os.path.exists(p1))
            p2 = main.start_recording(rec, rec_lock, busy, voice, screen, led)
            self.assertIsNone(p2)
            self.assertEqual(rec["path"], p1)
            self.assertEqual(voice.rec_start.call_count, 1)
        finally:
            if p1 and os.path.exists(p1):
                os.remove(p1)



class TestCiclo47CoreResilienceAndOfflineMemory(unittest.TestCase):
    def test_load_cfg_survives_corrupt_non_dict_and_null_sections(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "config.json")
            with open(p, "w", encoding="utf-8") as f:
                f.write("{corrompido")
            with mock.patch.object(core, "CFG_PATH", p):
                cfg = core.load_cfg()
            self.assertIsInstance(cfg["llm"], dict)
            self.assertEqual(cfg["modo"], "auto")

            with open(p, "w", encoding="utf-8") as f:
                f.write('["not", "a", "dict"]')
            with mock.patch.object(core, "CFG_PATH", p):
                cfg2 = core.load_cfg()
            self.assertIsInstance(cfg2["offline"], dict)

            with open(p, "w", encoding="utf-8") as f:
                f.write('{"llm": null, "stt": "bad", "grok_bot": null, "modo": "offline"}')
            with mock.patch.object(core, "CFG_PATH", p):
                cfg3 = core.load_cfg()
            self.assertEqual(cfg3["modo"], "offline")
            self.assertIsInstance(cfg3["llm"], dict)
            self.assertIsInstance(cfg3["stt"], dict)
            self.assertIsInstance(cfg3["grok_bot"], dict)

    def test_llm_local_rejects_malformed_json_and_null_content(self):
        cfg = {"offline": {"llm_url": "http://127.0.0.1:8080/v1", "max_tokens": 64}}
        for payload in ({}, {"choices": []}, {"choices": [{"message": {"content": None}}]}):
            resp = mock.MagicMock()
            resp.__enter__.return_value = resp
            resp.raise_for_status.return_value = None
            resp.json.return_value = payload
            with mock.patch.object(core.requests, "post", return_value=resp):
                with self.assertRaises(ValueError):
                    core.llm_local(cfg, [{"role": "user", "content": "oi"}])

    def test_offline_route_esquecer_preferencia(self):
        called = {}
        def fake_esq(chave):
            called["chave"] = chave
            return f"Esqueci a preferência {chave}."
        out = core.offline_route("esqueça minha preferência de café", {"esquecer_preferencia": fake_esq}, {}, None)
        self.assertEqual(called.get("chave"), "cafe")
        self.assertIn("Esqueci", out)



import urllib.request
import urllib.error


class TestCiclo49WebSetupResilienceAndPrefs(unittest.TestCase):
    def _post(self, port, path, payload):
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=3) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_server_flags_status_screen_connected_and_invalid_modo(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "auto", "llm": None, "stt": None, "grok_bot": None}
            scr = SimpleNamespace(fd=7)
            srv = web_setup.create_server(cfg, screen=scr, cfg_path=os.path.join(td, "cfg.json"), host="127.0.0.1", port=0)
            self.assertTrue(srv.allow_reuse_address)
            self.assertTrue(srv.daemon_threads)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=3) as r:
                    st = json.loads(r.read().decode("utf-8"))
                self.assertTrue(st["screen_connected"])
                code, body = self._post(port, "/api/config", {"modo": "turbo"})
                self.assertEqual(code, 400)
                self.assertEqual(body["error"], "invalid_modo")
                code2, _ = self._post(port, "/api/config", {"modo": "offline", "xai_api_key": "xai-123"})
                self.assertEqual(code2, 200)
                self.assertEqual(cfg["modo"], "offline")
                self.assertEqual(cfg["llm"]["api_key"], "xai-123")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_config_preserves_ram_when_disk_replace_fails(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "auto", "llm": {"api_key": "old"}}
            srv = web_setup.create_server(cfg, cfg_path=os.path.join(td, "cfg.json"), host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with mock.patch.object(web_setup.os, "replace", side_effect=OSError("disk_full")):
                    code, _ = self._post(port, "/api/config", {"modo": "offline", "xai_api_key": "new-key"})
                self.assertEqual(code, 500)
                self.assertEqual(cfg["modo"], "auto")
                self.assertEqual(cfg["llm"]["api_key"], "old")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_api_prefs_set_delete_and_validation(self):
        with tempfile.TemporaryDirectory() as td:
            mem = memory.OrbeMemory(path=os.path.join(td, "mem.json"))
            srv = web_setup.create_server({"modo": "auto"}, memory=mem, cfg_path=os.path.join(td, "cfg.json"), host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                c1, b1 = self._post(port, "/api/prefs", {"key": "café", "value": "forte"})
                self.assertEqual(c1, 200)
                self.assertEqual(b1["prefs"]["café"], "forte")
                c2, b2 = self._post(port, "/api/prefs", {"key": "CAFÉ", "delete": True})
                self.assertEqual(c2, 200)
                self.assertTrue(b2["deleted"])
                self.assertEqual(b2["prefs"], {})
                c3, _ = self._post(port, "/api/prefs", {"key": "", "value": "x"})
                self.assertEqual(c3, 400)
            finally:
                srv.shutdown()
                srv.server_close()



class TestCiclo51ScreenSerialResilience(unittest.TestCase):
    def test_close_stops_reconnect_worker_and_closes_fd(self):
        r_fd, w_fd = os.pipe()
        s = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/nao_existe_orbe_51"]}})
        s.fd = r_fd
        try:
            s._ensure_reconnect_worker()
            self.assertIsNotNone(s._reconnect_thread)
            self.assertTrue(s._reconnect_thread.is_alive())
            s.close()
            self.assertIsNone(s.fd)
            self.assertTrue(s._stop_event.is_set())
            self.assertFalse(s._reconnect_thread.is_alive())
            self.assertEqual(s.send("eyes", {"state": "idle"}), {"error": "screen_closed"})
        finally:
            os.close(w_fd)

    def test_init_sanitizes_invalid_screen_config(self):
        s1 = screen_serial.ScreenSerial(None)
        self.assertEqual(s1.devices, screen_serial.DEFAULT_DEVICES)
        self.assertEqual(s1.timeout, screen_serial.DEFAULT_TIMEOUT_S)
        s2 = screen_serial.ScreenSerial({"screen": {"devices": "/dev/ttyACM0", "timeout": -5}})
        self.assertEqual(s2.devices, screen_serial.DEFAULT_DEVICES)
        self.assertEqual(s2.timeout, screen_serial.DEFAULT_TIMEOUT_S)
        s3 = screen_serial.ScreenSerial({"screen": {"devices": [], "timeout": True}})
        self.assertEqual(s3.devices, screen_serial.DEFAULT_DEVICES)
        self.assertEqual(s3.timeout, screen_serial.DEFAULT_TIMEOUT_S)

    def test_send_invalid_payload_does_not_drop_healthy_fd(self):
        r_fd, w_fd = os.pipe()
        s = screen_serial.ScreenSerial({})
        s.fd = r_fd
        try:
            res = s.send("eyes", {"bad": object()})
            self.assertEqual(res, {"error": "invalid_payload"})
            self.assertEqual(s.fd, r_fd)
        finally:
            s.close()
            os.close(w_fd)

    def test_poll_event_does_not_hammer_open_while_reconnect_worker_alive(self):
        s = screen_serial.ScreenSerial({"screen": {"devices": ["/dev/nao_existe_orbe_51b"]}})
        try:
            with mock.patch.object(s, "_open", return_value=False) as m_open:
                self.assertIsNone(s.poll_event())
                self.assertIsNone(s.poll_event())
                self.assertIsNone(s.poll_event())
                self.assertEqual(m_open.call_count, 1)
        finally:
            s.close()



class TestCiclo53HealthAndGrokBotHardening(unittest.TestCase):
    def test_health_rejects_bool_cfg_and_corrupt_sysfs_procfs(self):
        cfg = {"health": {"interval_s": True, "max_temp_c": True, "min_ram_mb": False, "cooldown_s": False}}
        s = health.sanitize_health_cfg(cfg)
        self.assertEqual(s["interval_s"], health.DEFAULT_INTERVAL_S)
        self.assertEqual(s["max_temp_c"], health.DEFAULT_MAX_TEMP_C)
        self.assertEqual(s["min_ram_mb"], health.DEFAULT_MIN_RAM_MB)
        self.assertEqual(s["cooldown_s"], health.DEFAULT_COOLDOWN_S)

        with tempfile.TemporaryDirectory() as td:
            for bad in ("-5000", "nan", "inf"):
                p = os.path.join(td, "temp")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(bad)
                self.assertIsNone(health.read_cpu_temp_c(p))
            for bad in ("MemAvailable: -10 kB\n", "MemAvailable: nan kB\n", "MemAvailable: inf kB\n"):
                p = os.path.join(td, "meminfo")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(bad)
                self.assertIsNone(health.read_mem_available_mb(p))

    def test_grok_bot_handles_malformed_cfg_and_uses_stream_no_redirects(self):
        from modules import grok_bot as mod_gb
        for bad_cfg in (None, "bad", {"grok_bot": None}, {"grok_bot": "bad"}, {"grok_bot": {"webhook_url": 123}}):
            fn = mod_gb.register(SimpleNamespace(cfg=bad_cfg))[0]["run"]
            self.assertIn("não configurado", fn("checar preços"))

        ctx = SimpleNamespace(cfg={"grok_bot": {"webhook_url": "https://example.com/hook", "webhook_secret": 999}})
        fn = mod_gb.register(ctx)[0]["run"]
        cm = mock.MagicMock()
        cm.__enter__.return_value = cm
        cm.raise_for_status.return_value = None
        with mock.patch.object(mod_gb.requests, "post", return_value=cm) as m_post:
            out = fn("checar preços")
        self.assertIn("sucesso", out)
        _, kwargs = m_post.call_args
        self.assertTrue(kwargs.get("stream"))
        self.assertFalse(kwargs.get("allow_redirects"))
        self.assertNotIn("X-Webhook-Secret", kwargs.get("headers", {}))



import subprocess


class TestCiclo55BtAndRunSupervisorResilience(unittest.TestCase):
    def test_bt_and_run_sh_valid_posix_syntax(self):
        for name in ("bt.sh", "run.sh"):
            r = subprocess.run(["sh", "-n", os.path.join(APP_DIR, name)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, msg=f"{name}: {r.stderr}")

    def test_bt_sh_skips_pair_when_paired_and_sets_default_sink_source(self):
        with tempfile.TemporaryDirectory() as td:
            bin_dir = os.path.join(td, "bin")
            os.makedirs(bin_dir)
            bt_log = os.path.join(td, "bt.log")
            pa_log = os.path.join(td, "pa.log")
            cfg_file = os.path.join(td, "config.json")
            with open(cfg_file, "w", encoding="utf-8") as f:
                json.dump({"bt_mac": "AA:BB:CC:DD:EE:FF"}, f)

            bt_mock = os.path.join(bin_dir, "bluetoothctl")
            conn_flag = os.path.join(td, "bt.connected")
            with open(bt_mock, "w", encoding="utf-8") as f:
                f.write(
                    "#!/bin/sh\n"
                    f"echo \"$*\" >> \"{bt_log}\"\n"
                    "case \"$*\" in\n"
                    f"  *connect*) touch \"{conn_flag}\" ;;\n"
                    "esac\n"
                    "if [ \"$1\" = \"info\" ] || [ \"$3\" = \"info\" ]; then\n"
                    "  echo 'Paired: yes'\n"
                    "  echo 'Trusted: yes'\n"
                    f"  if [ -f \"{conn_flag}\" ]; then echo 'Connected: yes'; else echo 'Connected: no'; fi\n"
                    "fi\n"
                    "exit 0\n"
                )
            os.chmod(bt_mock, 0o755)

            pa_mock = os.path.join(bin_dir, "pactl")
            with open(pa_mock, "w", encoding="utf-8") as f:
                f.write(
                    "#!/bin/sh\n"
                    f"echo \"$*\" >> \"{pa_log}\"\n"
                    "case \"$*\" in\n"
                    "  'list cards short') echo '1 bluez_card.AA_BB' ;;\n"
                    "  'list short sinks') echo '2 bluez_sink.AA_BB.headset_head_unit' ;;\n"
                    "  'list short sources')\n"
                    "    echo '3 bluez_sink.AA_BB.headset_head_unit.monitor'\n"
                    "    echo '4 bluez_source.AA_BB.headset_head_unit'\n"
                    "    ;;\n"
                    "esac\n"
                    "exit 0\n"
                )
            os.chmod(pa_mock, 0o755)

            # Fast sleep mock so test completes immediately
            sl_mock = os.path.join(bin_dir, "sleep")
            with open(sl_mock, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(sl_mock, 0o755)

            env = dict(os.environ)
            env["PATH"] = bin_dir + ":" + env.get("PATH", "")
            env["PINGENTE_CONFIG"] = cfg_file
            r = subprocess.run([os.path.join(APP_DIR, "bt.sh")], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 0)
            with open(bt_log, encoding="utf-8") as f:
                bt_calls = f.read()
            with open(pa_log, encoding="utf-8") as f:
                pa_calls = f.read()
            self.assertNotIn("pair ", bt_calls)
            self.assertNotIn("trust ", bt_calls)
            self.assertIn("connect AA:BB:CC:DD:EE:FF", bt_calls)
            self.assertIn("set-default-sink bluez_sink.AA_BB.headset_head_unit", pa_calls)
            self.assertIn("set-default-source bluez_source.AA_BB.headset_head_unit", pa_calls)

    def test_run_sh_forwards_sigterm_to_main_pid_and_guards_log_size(self):
        with open(os.path.join(APP_DIR, "run.sh"), "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("MAIN_PID=$!", txt)
        self.assertIn('wait "$MAIN_PID"', txt)
        self.assertIn('kill -TERM "$MAIN_PID"', txt)
        self.assertIn("case \"$SIZE\" in ''|*[!0-9]*) SIZE=0 ;; esac", txt)



class TestCiclo57InitScriptsIdempotencyAndPidSafety(unittest.TestCase):
    def test_s20swap_checks_proc_swaps_and_sets_page_cluster(self):
        p = os.path.join(os.path.dirname(APP_DIR), "board", "pingente", "overlay", "etc", "init.d", "S20swap")
        r = subprocess.run(["sh", "-n", p], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        with open(p, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("/proc/swaps", txt)
        self.assertIn('is_swap_active "$ZRAM_DEV"', txt)
        self.assertIn('is_swap_active "$SWAP"', txt)
        self.assertIn("/proc/sys/vm/page-cluster", txt)

    def test_init_scripts_validate_numeric_pid_and_proc_cmdline(self):
        expected = {
            "S45wifi": ("wpa_supplicant", "udhcpc"),
            "S50pulseaudio": ("pulseaudio",),
            "S55llama": ("llama-server",),
            "S60pingente": ("run.sh",),
        }
        for name, tokens in expected.items():
            p = os.path.join(os.path.dirname(APP_DIR), "board", "pingente", "overlay", "etc", "init.d", name)
            r = subprocess.run(["sh", "-n", p], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, msg=f"{name}: {r.stderr}")
            with open(p, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertIn("case \"$PID\" in ''|*[!0-9]*) return 1 ;; esac", txt, msg=name)
            self.assertIn('/proc/$PID/cmdline', txt, msg=name)
            for tok in tokens:
                self.assertIn(tok, txt, msg=f"{name} missing {tok}")




class TestCiclo59PostBuildAndDisplayInitGuards(unittest.TestCase):
    def test_post_build_strips_pycache_sets_0600_and_handles_open_wifi(self):
        pb = os.path.join(os.path.dirname(APP_DIR), "board", "pingente", "post-build.sh")
        r = subprocess.run(["sh", "-n", pb], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stderr)
        with open(pb, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn('os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600', txt)

        with tempfile.TemporaryDirectory() as td:
            ext = os.path.join(td, "ext")
            app_src = os.path.join(ext, "app")
            os.makedirs(os.path.join(app_src, "__pycache__"), exist_ok=True)
            with open(os.path.join(app_src, "__pycache__", "core.cpython-313.pyc"), "wb") as f:
                f.write(b"fake-pyc")
            with open(os.path.join(app_src, "stale.pyc"), "wb") as f:
                f.write(b"fake-pyc")
            with open(os.path.join(app_src, "config.example.json"), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "stt": {"api_key": ""},
                        "llm": {"base_url": "https://api.x.ai/v1", "api_key": ""},
                        "vision": {"base_url": "https://api.x.ai/v1", "api_key": ""},
                    },
                    f,
                )

            # Case 1: Open Wi-Fi (WIFI_SSID set, WIFI_PSK empty) -> key_mgmt=NONE without psk
            target_open = os.path.join(td, "target_open")
            os.makedirs(target_open, exist_ok=True)
            env_open = dict(os.environ)
            env_open["BR2_EXTERNAL_PINGENTE_PATH"] = ext
            env_open["WIFI_SSID"] = "CafeAberto"
            env_open["WIFI_PSK"] = ""
            env_open["XAI_API_KEY"] = "xai-test"
            r1 = subprocess.run(["sh", pb, target_open], env=env_open, capture_output=True, text=True, timeout=15)
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)
            self.assertFalse(os.path.exists(os.path.join(target_open, "opt", "pingente", "__pycache__")))
            self.assertFalse(os.path.exists(os.path.join(target_open, "opt", "pingente", "stale.pyc")))
            cfg_path = os.path.join(target_open, "opt", "pingente", "config.json")
            wpa_path = os.path.join(target_open, "etc", "wpa_supplicant.conf")
            self.assertEqual(os.stat(cfg_path).st_mode & 0o777, 0o600)
            self.assertEqual(os.stat(wpa_path).st_mode & 0o777, 0o600)
            with open(wpa_path, "r", encoding="utf-8") as f:
                wpa_open = f.read()
            self.assertIn('ssid="CafeAberto"', wpa_open)
            self.assertIn("key_mgmt=NONE", wpa_open)
            self.assertNotIn("psk=", wpa_open)
            self.assertNotIn("WPA-PSK", wpa_open)

            # Case 2: WPA-PSK Wi-Fi (WIFI_SSID + WIFI_PSK)
            target_wpa = os.path.join(td, "target_wpa")
            os.makedirs(target_wpa, exist_ok=True)
            env_wpa = dict(env_open)
            env_wpa["WIFI_SSID"] = "CasaNet"
            env_wpa["WIFI_PSK"] = "segredo123"
            r2 = subprocess.run(["sh", pb, target_wpa], env=env_wpa, capture_output=True, text=True, timeout=15)
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            with open(os.path.join(target_wpa, "etc", "wpa_supplicant.conf"), "r", encoding="utf-8") as f:
                wpa_sec = f.read()
            self.assertIn('ssid="CasaNet"', wpa_sec)
            self.assertIn('psk="segredo123"', wpa_sec)
            self.assertIn("key_mgmt=WPA-PSK", wpa_sec)

    def test_screen_bridge_initializes_gfx_nullptr_and_guards_wakeup_brightness(self):
        ino = os.path.join(
            os.path.dirname(APP_DIR), "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("Arduino_GFX *gfx = nullptr;", txt)
        self.assertNotIn("Arduino_GFX *gfx = canvas;", txt)
        self.assertIn('gfx = nullptr;\n    errorReply("display_init_failed");', txt)
        # Ensure wakeUp() guards panel->setBrightness with if (gfx)
        wu_start = txt.index("void wakeUp()")
        wu_end = txt.index("void checkSleepMode", wu_start)
        wu_body = txt[wu_start:wu_end]
        self.assertIn("if (gfx) panel->setBrightness(currentBrightness);", wu_body)




class TestCiclo61FirmwareAntiBurnInAndStaticSerialBuf(unittest.TestCase):
    def _read_ino(self):
        ino = os.path.join(
            os.path.dirname(APP_DIR), "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino, "r", encoding="utf-8") as f:
            return f.read()

    def test_check_sleep_mode_protects_static_screens_from_burn_in(self):
        txt = self._read_ino()
        cs_start = txt.index("void checkSleepMode")
        cs_end = txt.index("void sendTouchEvent", cs_start)
        cs_body = txt[cs_start:cs_end]
        self.assertIn("currentScreen != SCR_EYES && (nowMs - lastActivityMs) >= SLEEP_TIMEOUT_MS", cs_body)
        self.assertIn("currentScreen = SCR_EYES;", cs_body)
        self.assertIn('eyes.setState("sleep");', cs_body)
        self.assertIn("enterSleepPower(nowMs);", cs_body)

    def test_static_serial_buffer_without_string_heap_alloc(self):
        txt = self._read_ino()
        self.assertIn("char serialBuf[SERIAL_MAX_LINE + 1];", txt)
        self.assertIn("size_t serialLen = 0;", txt)
        self.assertIn("void handleLine(const char *line)", txt)
        self.assertNotIn("String serialLine;", txt)
        self.assertIn("serialBuf[serialLen] = '\\0';", txt)

    def test_null_gfx_guard_in_eyes_command_and_loop_backoff(self):
        txt = self._read_ino()
        hl_start = txt.index("void handleLine")
        hl_end = txt.index("void pollSerial", hl_start)
        hl_body = txt[hl_start:hl_end]
        eyes_start = hl_body.index('if (!strcmp(name, "eyes"))')
        eyes_end = hl_body.index("return;", eyes_start)
        # Ensure !gfx guard appears right inside the eyes branch
        self.assertIn('if (!gfx) { errorReply("display_not_ready"); return; }', hl_body[eyes_start:eyes_end + 20])
        lp_start = txt.index("void loop()")
        lp_body = txt[lp_start:]
        self.assertIn("if (!gfx) { delay(20); return; }", lp_body)




class TestCiclo63FirmwareLoopPowerAndStaticScreens(unittest.TestCase):
    def _read_ino(self):
        ino = os.path.join(
            os.path.dirname(APP_DIR), "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino, "r", encoding="utf-8") as f:
            return f.read()

    def test_loop_avoids_busy_spin_on_static_screens_and_idle_intervals(self):
        txt = self._read_ino()
        lp_start = txt.index("void loop()")
        lp_body = txt[lp_start:]
        self.assertIn("if (currentScreen != SCR_EYES)", lp_body)
        self.assertIn("delay(10);", lp_body)
        self.assertIn("delay(eyes.sleeping ? 10 : 1);", lp_body)

    def test_static_screens_home_status_text_render_with_wrapped_safe_area(self):
        txt = self._read_ino()
        self.assertIn("void drawWrappedText(", txt)
        hl_start = txt.index("void handleLine")
        hl_end = txt.index("void pollSerial", hl_start)
        hl_body = txt[hl_start:hl_end]
        self.assertIn('!strcmp(name, "text")', hl_body)
        self.assertIn('!strcmp(name, "home")', hl_body)
        self.assertIn('!strcmp(name, "status")', hl_body)
        self.assertIn("drawWrappedText(text, 72,", hl_body)
        self.assertIn("drawWrappedText(title, 72,", hl_body)
        self.assertIn("drawWrappedText(body, 72,", hl_body)




class TestCiclo65Utf8SerialBudgetAndPttRollback(unittest.TestCase):
    def _read_ino(self):
        ino = os.path.join(
            os.path.dirname(APP_DIR), "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino, "r", encoding="utf-8") as f:
            return f.read()

    def test_firmware_normalizes_utf8_caps_serial_budget_and_checks_gfx_before_wakeup(self):
        txt = self._read_ino()
        self.assertIn("SERIAL_POLL_BUDGET", txt)
        self.assertIn("readCount < SERIAL_POLL_BUDGET", txt)
        self.assertIn("size_t normalizeUtf8ToAscii(", txt)
        self.assertIn("normalizeUtf8ToAscii(text, cleanBuf, sizeof(cleanBuf));", txt)
        hl_start = txt.index("void handleLine")
        hl_end = txt.index("void pollSerial", hl_start)
        hl_body = txt[hl_start:hl_end]
        # Static branch must check !gfx before wakeUp()
        self.assertIn('if (!gfx) { errorReply("display_not_ready"); return; }\n  wakeUp();', hl_body)

    def test_start_recording_rolls_back_on_rec_start_failure(self):
        rec = {"path": None, "t": 0.0}
        rec_lock = threading.Lock()
        busy = threading.Lock()
        states = []
        leds = []

        class FailingVoice:
            def stop(self): pass
            def beep(self, *_a, **_kw): pass
            def rec_start(self, path):
                self.failed_path = path
                raise RuntimeError("arecord_failed")

        class FakeScreen:
            def set_state(self, st):
                states.append(st)

        fv = FailingVoice()
        import main as main_mod
        res = main_mod.start_recording(rec, rec_lock, busy, fv, FakeScreen(), leds.append)
        self.assertIsNone(res)
        self.assertIsNone(rec["path"])
        self.assertFalse(os.path.exists(fv.failed_path))
        self.assertEqual(leds, [False])
        self.assertEqual(states, ["listening", "idle"])




class TestCiclo67CoreVoiceAndLocationHardening(unittest.TestCase):
    def test_voice_beep_timeout_and_subprocess_errors_do_not_raise(self):
        v = object.__new__(core.Voice)
        with mock.patch.object(core, "_beep_wav", return_value="/tmp/fake_beep.wav"):
            with mock.patch.object(core.subprocess, "run", side_effect=subprocess.TimeoutExpired("paplay", 3)) as m_run:
                v.beep()
                self.assertEqual(m_run.call_args.kwargs.get("timeout"), 3)
            with mock.patch.object(core.subprocess, "run", side_effect=FileNotFoundError("paplay")):
                v.beep()

    def test_voice_rec_stop_and_stop_handle_dead_process_safely(self):
        import queue
        v = object.__new__(core.Voice)
        v.gen = 0
        v.tq = queue.Queue()
        v.pq = queue.Queue()

        class DeadProc:
            def poll(self): return None
            def send_signal(self, _sig): raise ProcessLookupError("gone")
            def wait(self, timeout=None): return 0
            def kill(self): raise ProcessLookupError("gone")

        v.rec = DeadProc()
        v.rec_stop()
        self.assertIsNone(v.rec)

        v.play = DeadProc()
        v.stop()

    def test_sanitize_piper_length_scale(self):
        self.assertEqual(core._sanitize_positive_float(True, 1.0), 1.0)
        self.assertEqual(core._sanitize_positive_float("abc", 1.0), 1.0)
        self.assertEqual(core._sanitize_positive_float(float("nan"), 1.0), 1.0)
        self.assertEqual(core._sanitize_positive_float(float("inf"), 1.0), 1.0)
        self.assertEqual(core._sanitize_positive_float(-0.5, 1.0), 1.0)
        self.assertEqual(core._sanitize_positive_float(0, 1.0), 1.0)
        self.assertAlmostEqual(core._sanitize_positive_float("1.25", 1.0), 1.25)

    def test_get_location_rejects_invalid_coords_and_handles_partial_gpsd_stream(self):
        cfg = {"gps": True, "home": {"lat": -23.55, "lon": -46.63}}

        class FakeSock:
            def __init__(self, chunks):
                self._chunks = list(chunks)
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def settimeout(self, _t): pass
            def sendall(self, _b): pass
            def recv(self, _n):
                return self._chunks.pop(0) if self._chunks else b""

        # Invalid TPV (lat=999) + invalid ip-api (lat=True) -> falls back to home
        chunks_bad = [b'{"class":"TPV","lat":999,"lon":0}\n']
        fake_resp = mock.MagicMock()
        fake_resp.json.return_value = {"status": "success", "lat": True, "lon": -46.6}
        with mock.patch.object(core.socket, "create_connection", return_value=FakeSock(chunks_bad)), \
             mock.patch.object(core, "online", return_value=True), \
             mock.patch.object(core.requests, "get", return_value=fake_resp):
            loc = core.get_location(cfg)
            self.assertEqual(loc["fonte"], "casa")

        # Partial TCP frame split across two recv() chunks -> parsed cleanly
        chunks_split = [b'{"class":"TPV","lat":-22.90,', b'"lon":-43.17}\n']
        with mock.patch.object(core.socket, "create_connection", return_value=FakeSock(chunks_split)):
            loc = core.get_location(cfg)
            self.assertEqual(loc["fonte"], "gps")
            self.assertAlmostEqual(loc["lat"], -22.90)
            self.assertAlmostEqual(loc["lon"], -43.17)

    def test_haversine_antipodal_does_not_raise_domain_error(self):
        d = core.haversine(0.0, 0.0, 0.0, 180.0)
        self.assertGreater(d, 20000000.0)
        self.assertLess(d, 20050000.0)




class TestCiclo69NoticiasStreamClimaAndCacheHardening(unittest.TestCase):
    def test_noticias_streams_and_aborts_over_max_rss_bytes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mod_noticias_c69", os.path.join(APP_DIR, "modules", "noticias.py")
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ctx = SimpleNamespace(cfg={"modo": "online"})
        fn = mod.register(ctx)[0]["run"]

        # Case 1: Content-Length > MAX_RSS_BYTES aborts before reading chunks
        r_hdr = mock.MagicMock()
        r_hdr.__enter__.return_value = r_hdr
        r_hdr.headers = {"Content-Length": str(mod.MAX_RSS_BYTES + 1)}
        with mock.patch.object(mod.core, "want_offline", return_value=False), \
             mock.patch.object(mod.requests, "get", return_value=r_hdr) as m_get:
            res = fn(assunto="tecnologia")
            self.assertIn("grande demais", res)
            self.assertTrue(m_get.call_args.kwargs.get("stream"))
            r_hdr.iter_content.assert_not_called()

        # Case 2: Chunked stream exceeding MAX_RSS_BYTES aborts mid-stream
        r_chunk = mock.MagicMock()
        r_chunk.__enter__.return_value = r_chunk
        r_chunk.headers = {}
        r_chunk.iter_content.return_value = [b"x" * (200 * 1024)] * 4
        with mock.patch.object(mod.core, "want_offline", return_value=False), \
             mock.patch.object(mod.requests, "get", return_value=r_chunk):
            res = fn(assunto="tecnologia")
            self.assertIn("grande demais", res)

    def test_clima_rejects_nan_and_malformed_payload(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "mod_clima_c69", os.path.join(APP_DIR, "modules", "clima.py")
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ctx = SimpleNamespace(cfg={"modo": "online"}, location=lambda: {"lat": -23.55, "lon": -46.63})
        fn = mod.register(ctx)[0]["run"]

        r_nan = mock.MagicMock()
        r_nan.__enter__.return_value = r_nan
        r_nan.json.return_value = {
            "current": {"temperature_2m": float("nan"), "apparent_temperature": 25, "weather_code": 0, "wind_speed_10m": 10},
            "daily": {"temperature_2m_min": [20], "temperature_2m_max": [30], "precipitation_probability_max": [10]},
        }
        with mock.patch.object(mod.core, "want_offline", return_value=False), \
             mock.patch.object(mod.requests, "get", return_value=r_nan):
            res = fn()
            self.assertIn("não consegui ler", res)

    def test_cache_idade_handles_bool_nan_inf_and_put_returns_false_on_write_error(self):
        import cache as cache_mod
        self.assertEqual(cache_mod.idade(True), "há algum tempo")
        self.assertEqual(cache_mod.idade(float("nan")), "há algum tempo")
        self.assertEqual(cache_mod.idade(float("inf")), "há algum tempo")
        self.assertEqual(cache_mod.idade(float("-inf")), "há algum tempo")
        with tempfile.TemporaryDirectory() as td:
            cfg = {"offline": {"cache_dir": td}}
            with mock.patch.object(cache_mod.os, "replace", side_effect=OSError("disk_full")):
                ok = cache_mod.put(cfg, "clima", "sp", "ensolarado")
                self.assertFalse(ok)




class TestCiclo71GpsAndCameraHardening(unittest.TestCase):
    def test_gps_navegar_uses_saved_places_before_nominatim_and_sanitizes_distance_duration(self):
        from modules import gps as mod_gps
        with tempfile.TemporaryDirectory() as td:
            cfg = {
                "modo": "online",
                "offline": {"cache_dir": td},
                "home": {"lat": -23.55, "lon": -46.63},
                "places": {"trabalho": {"lat": -23.56, "lon": -46.65}},
            }
            ctx = SimpleNamespace(
                cfg=cfg,
                location=lambda: {"lat": -23.55, "lon": -46.63, "fonte": "gps"},
                say=lambda *_a, **_kw: None,
            )
            tools = {t["name"]: t["run"] for t in mod_gps.register(ctx)}
            fake_route = mock.MagicMock()
            fake_route.__enter__.return_value = fake_route
            fake_route.json.return_value = {
                "code": "Ok",
                "routes": [{
                    "distance": float("nan"),
                    "duration": float("inf"),
                    "legs": [{"steps": [{"maneuver": {"type": "arrive"}}]}],
                }],
            }
            with mock.patch.object(mod_gps.core, "want_offline", return_value=False), \
                 mock.patch.object(mod_gps.requests, "get", return_value=fake_route) as m_get:
                res = tools["navegar"](destino="trabalho")
                tools["parar_navegacao"]()
                # Only 1 HTTP call (routing), no Nominatim geocode call
                self.assertEqual(m_get.call_count, 1)
                self.assertIn("routing.openstreetmap.de", m_get.call_args.args[0])
                self.assertIn("0.0 km", res)
                self.assertIn("0 minutos", res)

    def test_gps_onde_handles_null_or_non_dict_address_without_crash(self):
        from modules import gps as mod_gps
        with tempfile.TemporaryDirectory() as td:
            cfg = {"modo": "online", "offline": {"cache_dir": td}, "home": {"lat": -23.55, "lon": -46.63}}
            ctx = SimpleNamespace(cfg=cfg, location=lambda: {"lat": -23.55, "lon": -46.63, "fonte": "gps"})
            tools = {t["name"]: t["run"] for t in mod_gps.register(ctx)}
            fake_resp = mock.MagicMock()
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.json.return_value = {"address": None}
            with mock.patch.object(mod_gps.core, "want_offline", return_value=False), \
                 mock.patch.object(mod_gps.requests, "get", return_value=fake_resp):
                res = tools["onde_estou"]()
                self.assertEqual(res, "local desconhecido")

    def test_camera_online_rejects_oversized_image_and_malformed_message_falling_back_offline(self):
        from modules import camera as mod_cam
        cfg = {
            "modo": "online",
            "vision": {"api_key": "k", "base_url": "https://api.x.ai/v1", "model": "grok-2-vision"},
        }
        ctx = SimpleNamespace(cfg=cfg, state={})
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tf.write(b"x" * 16)
            img_path = tf.name
        try:
            # Oversized image check via getsize -> ValueError("image_too_large")
            with mock.patch.object(mod_cam.os.path, "getsize", return_value=mod_cam.MAX_IMAGE_BYTES + 1):
                with self.assertRaises(ValueError):
                    mod_cam._online(ctx, img_path, "o que e?")

            # Malformed message (not dict) -> ValueError("invalid_vision_message")
            fake_post = mock.MagicMock()
            fake_post.__enter__.return_value = fake_post
            fake_post.json.return_value = {"choices": [{"message": "not-a-dict"}]}
            with mock.patch.object(mod_cam.requests, "post", return_value=fake_post):
                with self.assertRaises(ValueError):
                    mod_cam._online(ctx, img_path, "o que e?")
        finally:
            if os.path.exists(img_path):
                os.remove(img_path)




class TestCiclo73CoreHttpAndWebSetup(unittest.TestCase):
    def test_core_http_calls_use_context_manager_and_sanitize_max_tokens(self):
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.json.return_value = {"text": "  ola mundo  "}
        cfg = {
            "stt": {"base_url": "https://api.groq.com/openai/v1", "api_key": "k", "model": "whisper-large-v3"},
            "llm": {"base_url": "https://api.x.ai/v1", "api_key": "k", "model": "grok-4"},
            "offline": {"llm_url": "http://127.0.0.1:8080/v1", "max_tokens": True},
        }
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(b"RIFF")
            wav_path = tf.name
        try:
            with mock.patch.object(core.requests, "post", return_value=fake_resp):
                self.assertEqual(core.transcribe(cfg, wav_path), "ola mundo")
                self.assertTrue(fake_resp.__exit__.called)
        finally:
            if os.path.exists(wav_path):
                os.remove(wav_path)

        fake_llm = mock.MagicMock()
        fake_llm.__enter__.return_value = fake_llm
        fake_llm.json.return_value = {"choices": [{"message": {"role": "assistant", "content": "oi"}}]}
        with mock.patch.object(core.requests, "post", return_value=fake_llm) as m_post:
            msg = core.llm_chat(cfg, [{"role": "user", "content": "oi"}])
            self.assertEqual(msg["content"], "oi")
            self.assertTrue(fake_llm.__exit__.called)

            out = core.llm_local(cfg, [{"role": "user", "content": "oi"}])
            self.assertEqual(out, "oi")
            # max_tokens=True must be sanitized to default 120
            self.assertEqual(m_post.call_args.kwargs["json"]["max_tokens"], 120)

    def test_get_location_ip_uses_context_manager_and_handles_corrupted_home(self):
        fake_ip = mock.MagicMock()
        fake_ip.__enter__.return_value = fake_ip
        fake_ip.json.return_value = {"status": "fail"}
        cfg = {"gps": False, "home": "corrompido"}
        with mock.patch.object(core, "online", return_value=True), \
             mock.patch.object(core.requests, "get", return_value=fake_ip):
            loc = core.get_location(cfg)
            self.assertTrue(fake_ip.__exit__.called)
            self.assertEqual(loc["fonte"], "casa")
            self.assertEqual(loc["lat"], float(core.DEFAULT["home"]["lat"]))
            self.assertEqual(loc["lon"], float(core.DEFAULT["home"]["lon"]))

    def test_web_setup_handles_non_dict_cfg_blocks_and_query_string(self):
        import urllib.request
        cfg = {
            "modo": "auto",
            "llm": "bad",
            "stt": 123,
            "grok_bot": None,
            "places": ["not-a-dict"],
            "web_setup": "bad",
        }
        srv = web_setup.create_server(cfg, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status?t=1", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                st = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(st["modo"], "auto")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/config?v=2", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["places"], {})
                self.assertFalse(data["llm_has_key"])
        finally:
            srv.shutdown()
            srv.server_close()




class TestCiclo75MemoryPersistenceAndValidation(unittest.TestCase):
    def test_set_pref_case_insensitive_dedup_and_strict_types(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "memory.json")
            mem = memory.OrbeMemory(path=p)
            self.assertTrue(mem.set_pref("Café", "sem açúcar"))
            self.assertTrue(mem.set_pref("café", "com leite"))
            prefs = mem.get_prefs()
            self.assertEqual(len(prefs), 1)
            self.assertEqual(prefs.get("café"), "com leite")

            # Reject non-str and empty value
            self.assertFalse(mem.set_pref(True, "ok"))
            self.assertFalse(mem.set_pref("k", 123))
            self.assertFalse(mem.set_pref("k", "   "))
            self.assertFalse(mem.delete_pref(True))
            self.assertFalse(mem.delete_pref(None))

    def test_save_oserror_returns_false_and_memoria_module_reports_failure(self):
        from modules import memoria as mod_mem
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "memory.json")
            mem = memory.OrbeMemory(path=p)
            ctx = SimpleNamespace(memory=mem)
            tools = {t["name"]: t["run"] for t in mod_mem.register(ctx)}

            # Non-str rejected in lembrar_preferencia
            self.assertIn("válidos", tools["lembrar_preferencia"](chave=True, valor="x"))
            self.assertIn("válidos", tools["lembrar_preferencia"](chave="x", valor=["a"]))

            # OSError during _save() propagates False -> no false "Anotei"
            with mock.patch.object(memory.os, "replace", side_effect=OSError("disk full")):
                self.assertFalse(mem.set_pref("cor", "azul"))
                res = tools["lembrar_preferencia"](chave="cor", valor="azul")
                self.assertNotIn("Anotei", res)
                self.assertIn("Não consegui salvar", res)

    def test_recent_messages_skips_non_string_and_blank_entries(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "memory.json")
            mem = memory.OrbeMemory(path=p)
            mem.data["turns"] = [
                {"t": 1, "user": 123, "assistant": "   "},
                {"t": 2, "user": "oi", "assistant": "tudo bem"},
            ]
            msgs = mem.recent_messages()
            self.assertEqual(msgs, [
                {"role": "user", "content": "oi"},
                {"role": "assistant", "content": "tudo bem"},
            ])




class TestCiclo77GrokBotSerialAndEstudo(unittest.TestCase):
    def test_grok_bot_blocks_3xx_redirect_and_clamps_payload(self):
        from modules import grok_bot as mod_gb
        ctx = SimpleNamespace(cfg={"grok_bot": {"webhook_url": "https://example.com/hook"}})
        fn = mod_gb.register(ctx)[0]["run"]

        fake_302 = mock.MagicMock()
        fake_302.__enter__.return_value = fake_302
        fake_302.status_code = 302
        with mock.patch.object(mod_gb.requests, "post", return_value=fake_302) as m_post:
            res = fn(tarefa="x" * 2500, contexto={"not": "str"})
            self.assertIn("redirecionamento HTTP 302 bloqueado", res)
            sent = m_post.call_args.kwargs["json"]
            self.assertEqual(len(sent["task"]), mod_gb.MAX_TASK_LEN)
            self.assertEqual(sent["context"], "")

    def test_screen_serial_send_rejects_nan_and_invalid_screen_or_data(self):
        s = screen_serial.ScreenSerial("/dev/null")
        self.assertEqual(s.send("", {}), {"error": "invalid_payload"})
        self.assertEqual(s.send(123, {}), {"error": "invalid_payload"})
        self.assertEqual(s.send("eyes", "not-a-dict"), {"error": "invalid_payload"})
        self.assertEqual(s.send("eyes", {"val": float("nan")}), {"error": "invalid_payload"})
        self.assertEqual(s.send("eyes", {"val": float("inf")}), {"error": "invalid_payload"})

    def test_estudo_parse_bool_nan_and_non_str_inputs(self):
        from modules import estudo as mod_est
        self.assertFalse(mod_est._parse_bool(float("nan")))
        ctx = SimpleNamespace(state={})
        tools = {t["name"]: t["run"] for t in mod_est.register(ctx)}
        tools["modo_estudo"](ativo=True, materia=12345)
        self.assertEqual(ctx.state["materia"], "")
        tools["modo_traducao"](ativo=True, idioma=True)
        self.assertEqual(ctx.state["traducao"], "inglês")




class TestCiclo79CalculadoraHealthTimer(unittest.TestCase):
    def test_calculadora_rejects_keywords_preserves_round_args_and_clamps_ndigits(self):
        from modules import calculadora as mod_calc
        fn = mod_calc.register(SimpleNamespace())[0]["run"]
        self.assertIn("erro", fn("round(3.14, ndigits=1)"))
        self.assertEqual(fn("round(3.14159,2)"), "3.14")
        self.assertEqual(fn("round(3,2)"), "3")
        self.assertEqual(fn("3,5 + 2,5"), "6.0")
        self.assertIn("erro", fn("round(3.14, 99)"))
        self.assertIn("erro", fn("round(3.14, 1.5)"))

    def test_health_undervoltage_multiline_and_cpu_temp_upper_bound(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as tf:
            tf.write("999000\n")  # 999.0 C -> out of range
            p = tf.name
        try:
            self.assertIsNone(health.read_cpu_temp_c(path=p))
        finally:
            if os.path.exists(p):
                os.remove(p)

        fake_proc = SimpleNamespace(stdout="throttled=0x50001\nextra debug line\n")
        with mock.patch.object(health.os.path, "exists", return_value=False), \
             mock.patch.object(health.shutil, "which", return_value="/usr/bin/vcgencmd"), \
             mock.patch.object(health.subprocess, "run", return_value=fake_proc):
            self.assertTrue(health.read_undervoltage())

    def test_timer_listar_formats_sub_minute_in_seconds(self):
        from modules import timer as mod_timer
        ctx = SimpleNamespace(say=lambda *_a, **_kw: None, beep=lambda *_a, **_kw: None)
        tools = {t["name"]: t["run"] for t in mod_timer.register(ctx)}
        try:
            tools["lembrete"](minutos=0.5, texto="cha")
            out = tools["listar_lembretes"]()
            self.assertIn("cha em", out)
            self.assertIn(" s", out)
            self.assertNotIn("0 min", out)
        finally:
            tools["cancelar_lembretes"]()




class TestCiclo81ScreenConcurrencyAndRunSh(unittest.TestCase):
    def test_handle_screen_event_guards_non_dict_recording_and_emergency_failures(self):
        import main as app_main

        screen = mock.MagicMock()
        voice = mock.MagicMock()
        led = mock.MagicMock()
        busy = threading.Lock()
        rec_lock = threading.Lock()
        rec = {"path": "/tmp/ptt.wav"}

        # Non-dict event ignored safely
        self.assertIsNone(app_main.handle_screen_event("bad", screen, voice, led, busy, {}, {}, {}))

        # Tap and long_press ignored while recording is active
        self.assertIsNone(app_main.handle_screen_event(
            {"event": "touch", "action": "tap"}, screen, voice, led, busy, {}, {}, {},
            rec=rec, rec_lock=rec_lock
        ))
        self.assertIsNone(app_main.handle_screen_event(
            {"event": "touch", "action": "long_press"}, screen, voice, led, busy, {}, {}, {},
            rec=rec, rec_lock=rec_lock
        ))
        screen.set_state.assert_not_called()

        # Tap ignored while busy is locked
        rec["path"] = None
        with busy:
            self.assertIsNone(app_main.handle_screen_event(
                {"event": "touch", "action": "tap"}, screen, voice, led, busy, {}, {}, {},
                rec=rec, rec_lock=rec_lock
            ))
        screen.set_state.assert_not_called()

        # Emergency still cancels nav/timers and speaks even if voice.stop() and led() raise
        voice.stop.side_effect = RuntimeError("audio_err")
        led.side_effect = OSError("gpio_err")
        called = []
        funcs = {
            "parar_navegacao": lambda: called.append("nav"),
            "cancelar_lembretes": lambda: called.append("timer"),
        }
        app_main.handle_screen_event(
            {"event": "emergency", "gpio": 18}, screen, voice, led, busy, {}, funcs, {},
            rec=rec, rec_lock=rec_lock
        )
        self.assertEqual(called, ["nav", "timer"])
        voice.say.assert_called_once()

    def test_run_sh_syntax_cleanup_trap_and_atomic_last_time(self):
        run_sh = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "run.sh")
        res = subprocess.run(["sh", "-n", run_sh], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(run_sh, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("trap - INT TERM EXIT", src)
        self.assertIn("trap cleanup INT TERM EXIT", src)
        self.assertIn("${LAST_TIME}.tmp", src)




class TestCiclo83BtWatchAndHoraNoRtc(unittest.TestCase):
    def test_bt_sh_watch_exits_fast_on_sigterm_and_preserves_other_pid_lock(self):
        import time
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bt_sh = os.path.join(repo_root, "app", "bt.sh")
        res = subprocess.run(["sh", "-n", bt_sh], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "cfg.json")
            lock_path = os.path.join(td, "bt.lock")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({}, f)
            env = dict(os.environ, PINGENTE_CONFIG=cfg_path, PINGENTE_BT_LOCK=lock_path)
            proc = subprocess.Popen(["sh", bt_sh, "--watch"], env=env)
            try:
                # Wait briefly for lock file to appear
                for _ in range(30):
                    if os.path.exists(lock_path):
                        break
                    time.sleep(0.05)
                self.assertTrue(os.path.exists(lock_path))
                # Overwrite lock with another PID and send SIGTERM: must exit fast and keep other PID's lock
                with open(lock_path, "w", encoding="utf-8") as f:
                    f.write("999999\n")
                t0 = time.monotonic()
                proc.terminate()
                proc.wait(timeout=3)
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 2.5)
                self.assertTrue(os.path.exists(lock_path))
                with open(lock_path, "r", encoding="utf-8") as f:
                    self.assertEqual(f.read().strip(), "999999")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)

    def test_bt_sh_connect_once_requires_connected_yes_after_connect(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bt_sh = os.path.join(repo_root, "app", "bt.sh")
        with open(bt_sh, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn('if ! echo "$INFO" | grep -q "Connected: yes"; then', src)
        self.assertIn("trap - EXIT INT TERM", src)

    def test_hora_data_warns_when_clock_unsynced_without_rtc(self):
        from modules import hora as mod_hora
        fn = mod_hora.register(SimpleNamespace())[0]["run"]

        class _FakeDTNormal(mod_hora.datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 24, 3, 5)

        class _FakeDTNoRtc(mod_hora.datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(1970, 1, 1, 0, 10)

        with mock.patch.object(mod_hora.datetime, "datetime", _FakeDTNormal):
            out = fn()
            self.assertIn("2026", out)
            self.assertNotIn("sem sincronização NTP", out)

        with mock.patch.object(mod_hora.datetime, "datetime", _FakeDTNoRtc):
            out = fn()
            self.assertIn("1970", out)
            self.assertIn("aviso: relógio sem sincronização NTP", out)




class TestCiclo85WebSetupBtMacAndPlaces(unittest.TestCase):
    def test_web_config_bt_mac_and_places_validation(self):
        import urllib.error
        import urllib.request
        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            cfg = {"modo": "auto", "bt_mac": "", "places": {}}
            srv = web_setup.create_server(cfg, host="127.0.0.1", port=0, cfg_path=cfg_path)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                def post_json(path, payload):
                    data = json.dumps(payload).encode("utf-8")
                    req = urllib.request.Request(
                        base + path, data=data, method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    return urllib.request.urlopen(req, timeout=3)

                # Valid lowercase bt_mac normalized to uppercase + valid places
                with post_json("/api/config", {
                    "bt_mac": " aa:bb:cc:dd:ee:ff ",
                    "places": {" casa ": " Av Paulista 100 "},
                }) as resp:
                    self.assertEqual(resp.status, 200)

                with urllib.request.urlopen(base + "/api/config", timeout=3) as resp:
                    got = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(got["bt_mac"], "AA:BB:CC:DD:EE:FF")
                    self.assertEqual(got["places"], {"casa": "Av Paulista 100"})

                # Empty bt_mac clears it
                with post_json("/api/config", {"bt_mac": ""}) as resp:
                    self.assertEqual(resp.status, 200)
                self.assertEqual(cfg["bt_mac"], "")

                # Invalid bt_mac -> 400
                for bad_mac in ("not-a-mac", 123, "AA:BB:CC:DD:EE"):
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        post_json("/api/config", {"bt_mac": bad_mac})
                    self.assertEqual(cm.exception.code, 400)
                    cm.exception.close()

                # Invalid places -> 400
                for bad_places in (["list"], {"": "val"}, {"k": ""}, {"k": 123}):
                    with self.assertRaises(urllib.error.HTTPError) as cm:
                        post_json("/api/config", {"places": bad_places})
                    self.assertEqual(cm.exception.code, 400)
                    cm.exception.close()

                # HTML includes bt_mac input
                with urllib.request.urlopen(base + "/", timeout=3) as resp:
                    html_body = resp.read().decode("utf-8")
                    self.assertIn('id="bt_mac"', html_body)
            finally:
                srv.shutdown()
                srv.server_close()



class TestCiclo87CameraAndS55Llama(unittest.TestCase):
    def test_camera_online_invalid_vision_and_non_dict_state_fallback_offline(self):
        from modules import camera as mod_cam
        for bad_vision in (
            "not-a-dict",
            None,
            {"api_key": 123, "base_url": "https://api.x.ai/v1", "model": "grok"},
            {"api_key": "k", "base_url": 456, "model": "grok"},
            {"api_key": "k", "base_url": "https://api.x.ai/v1", "model": ["m"]},
        ):
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
                tf.write(b"\xff\xd8\xff\xd9")
                tmp_jpg = tf.name
            ctx = SimpleNamespace(
                cfg={"modo": "auto", "vision": bad_vision, "offline": "bad-offline"},
                state="not-a-dict",
            )
            fn = mod_cam.register(ctx)[0]["run"]
            with mock.patch.object(mod_cam, "_capturar", return_value=tmp_jpg),                  mock.patch.object(mod_cam.core, "want_offline", return_value=False),                  mock.patch.object(mod_cam.shutil, "which", return_value=None):
                out = fn("o que tem ai?")
            self.assertIn("sem internet", out.lower())
            self.assertFalse(os.path.exists(tmp_jpg))

    def test_camera_offline_deduplicates_eng_and_validates_offline_cfg(self):
        from modules import camera as mod_cam
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tf.write(b"\xff\xd8\xff\xd9")
            tmp_jpg = tf.name
        try:
            ctx = SimpleNamespace(cfg={"offline": {"camera_ocr_lang": " eng "}}, state={})
            calls = []

            def fake_run(cmd, **kwargs):
                calls.append(cmd)
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with mock.patch.object(mod_cam.shutil, "which", return_value="/usr/bin/tesseract"),                  mock.patch.object(mod_cam.subprocess, "run", side_effect=fake_run):
                out = mod_cam._offline(ctx, tmp_jpg, "ler")
            self.assertIn("não encontrei texto", out.lower())
            self.assertEqual(len(calls), 1)
            self.assertIn("eng", calls[0])

            # Non-dict offline config falls back to ("por+eng", "eng")
            calls.clear()
            ctx_bad = SimpleNamespace(cfg={"offline": ["bad"]}, state={})
            with mock.patch.object(mod_cam.shutil, "which", return_value="/usr/bin/tesseract"),                  mock.patch.object(mod_cam.subprocess, "run", side_effect=fake_run):
                mod_cam._offline(ctx_bad, tmp_jpg, "ler")
            self.assertEqual(len(calls), 2)
            self.assertIn("por+eng", calls[0])
            self.assertIn("eng", calls[1])
        finally:
            if os.path.exists(tmp_jpg):
                os.remove(tmp_jpg)

    def test_s55llama_get_mode_handles_edge_cases(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        s55 = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S55llama")
        with open(s55, "r", encoding="utf-8") as f:
            src = f.read()
        # Extract get_mode() function definition from S55llama
        start = src.index("get_mode() {")
        end = src.index("\n}\n", start) + 3
        fn_src = src[start:end]

        cases = [
            ('{"modo": "  ONLINE  "}', "online"),
            ('{"modo": ""}', "auto"),
            ('{"modo": null}', "auto"),
            ('{"modo": 123}', "auto"),
            ('{invalid json', "auto"),
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, (content, expected) in enumerate(cases):
                cfg_file = os.path.join(td, f"cfg_{idx}.json")
                with open(cfg_file, "w", encoding="utf-8") as cf:
                    cf.write(content)
                script = f'CFG="{cfg_file}"\n{fn_src}\nget_mode\n'
                r = subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=5)
                self.assertEqual(r.returncode, 0, f"case {idx} failed: {r.stderr}")
                self.assertEqual(r.stdout.strip(), expected, f"case {idx}: {content}")


class TestCiclo89NoticiasAndS20Swap(unittest.TestCase):
    def test_noticias_case_insensitive_content_length_and_geral_cache_key(self):
        from requests.structures import CaseInsensitiveDict
        from modules import noticias as mod_not

        ctx = SimpleNamespace(cfg={"modo": "auto"})
        fn = mod_not.register(ctx)[0]["run"]

        # 1. Oversized Content-Length in CaseInsensitiveDict must abort before iter_content()
        fake_resp = mock.MagicMock()
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False
        fake_resp.headers = CaseInsensitiveDict({"Content-Length": str(mod_not.MAX_RSS_BYTES + 1)})
        fake_resp.iter_content.side_effect = AssertionError("iter_content should not be called")

        with mock.patch.object(mod_not.core, "want_offline", return_value=False),              mock.patch.object(mod_not.requests, "get", return_value=fake_resp):
            out = fn("tecnologia", 3)
        self.assertIn("grande demais", out.lower())
        fake_resp.iter_content.assert_not_called()

        # 2. Punctuation-only assunto falls back to cache key "geral"
        xml_bytes = b"<rss><channel><item><title>Manchete Teste - Fonte</title></item></channel></rss>"
        fake_ok = mock.MagicMock()
        fake_ok.__enter__.return_value = fake_ok
        fake_ok.__exit__.return_value = False
        fake_ok.headers = CaseInsensitiveDict({"Content-Length": str(len(xml_bytes))})
        fake_ok.iter_content.return_value = [xml_bytes]

        with mock.patch.object(mod_not.core, "want_offline", return_value=False),              mock.patch.object(mod_not.requests, "get", return_value=fake_ok),              mock.patch.object(mod_not, "cache_put") as mock_put:
            out_ok = fn("   📰   ", 2)
        self.assertEqual(out_ok, "Manchete Teste")
        mock_put.assert_called_once_with(ctx.cfg, "noticias", "geral", "Manchete Teste")

    def test_s20swap_syntax_mkdir_and_concurrent_pid_lock(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        s20 = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S20swap")
        r = subprocess.run(["sh", "-n", s20], capture_output=True, text=True, timeout=5)
        self.assertEqual(r.returncode, 0, r.stderr)

        with open(s20, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn('PIDFILE=/var/run/swapfile-init.pid', src)
        self.assertIn('mkdir -p "$(dirname "$SWAP")"', src)
        self.assertIn("is_creating()", src)

        # Verify is_creating() blocks concurrent creation when PIDFILE holds a live PID
        start = src.index("is_creating() {")
        end = src.index("\n}\n", start) + 3
        fn_src = src[start:end]
        with tempfile.TemporaryDirectory() as td:
            pidfile = os.path.join(td, "swapfile-init.pid")
            script = (
                f'PIDFILE="{pidfile}"\n'
                f'{fn_src}\n'
                'echo $$ > "$PIDFILE"\n'
                'is_creating && echo BUSY || echo FREE\n'
                'rm -f "$PIDFILE"\n'
                'is_creating && echo BUSY || echo FREE\n'
            )
            r2 = subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=5)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(r2.stdout.strip().splitlines(), ["BUSY", "FREE"])


class TestCiclo91ClimaAndS45Wifi(unittest.TestCase):
    def test_clima_bool_weather_code_coords_range_and_aqui_cache_key(self):
        from modules import clima as mod_clima

        def make_resp(payload):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            r.__exit__.return_value = False
            r.json.return_value = payload
            return r

        # 1. weather_code=False/True must not map to 0/1; non-ASCII city falls back to cache key "aqui"
        for wcode in (False, True):
            ctx = SimpleNamespace(cfg={"modo": "auto"}, location=lambda: {"lat": -23.55, "lon": -46.63})
            fn = mod_clima.register(ctx)[0]["run"]
            geo_resp = make_resp({"results": [{"latitude": -23.55, "longitude": -46.63, "name": "São Paulo"}]})
            fc_resp = make_resp({
                "current": {"temperature_2m": 22, "apparent_temperature": 21, "weather_code": wcode, "wind_speed_10m": 10},
                "daily": {"temperature_2m_min": [18], "temperature_2m_max": [26], "precipitation_probability_max": [15]},
            })
            with mock.patch.object(mod_clima.core, "want_offline", return_value=False),                  mock.patch.object(mod_clima.requests, "get", side_effect=[geo_resp, fc_resp]),                  mock.patch.object(mod_clima, "cache_put") as mock_put:
                out = fn("  ☀️  ", 0)
            self.assertIn("tempo variável", out)
            self.assertNotIn("céu limpo", out)
            self.assertNotIn("quase sem nuvens", out)
            self.assertEqual(mock_put.call_args[0][2], "aqui")

        # 2. Out-of-range lat/lon rejected before forecast request
        for bad_loc in ({"lat": 91.0, "lon": 0.0}, {"lat": 0.0, "lon": -181.0}):
            ctx_bad = SimpleNamespace(cfg={"modo": "auto"}, location=lambda loc=bad_loc: loc)
            fn_bad = mod_clima.register(ctx_bad)[0]["run"]
            with mock.patch.object(mod_clima.core, "want_offline", return_value=False),                  mock.patch.object(mod_clima.requests, "get") as mock_get:
                out_bad = fn_bad("", 0)
            self.assertIn("não consegui ler", out_bad.lower())
            mock_get.assert_not_called()

    def test_s45wifi_syntax_init_pid_lock_and_wpa_conf_check(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        s45 = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S45wifi")
        r = subprocess.run(["sh", "-n", s45], capture_output=True, text=True, timeout=5)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(s45, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("INIT_PID=/var/run/wifi-init.pid", src)
        self.assertIn('is_running "$INIT_PID"', src)
        self.assertIn('stop_pidfile "$INIT_PID"', src)
        self.assertIn("[ -r /etc/wpa_supplicant.conf ]", src)


class TestCiclo93GpsAndInitScripts(unittest.TestCase):
    def test_gps_string_coords_viewbox_clamp_empty_geocode_key_and_onde_offline(self):
        from modules import gps as mod_gps

        def make_resp(payload):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            r.__exit__.return_value = False
            r.json.return_value = payload
            return r

        # 1. String coordinates + viewbox clamped to [-180, 180] / [-90, 90] + empty _chave not cached
        ctx = SimpleNamespace(
            cfg={"modo": "auto", "places": {}},
            location=lambda: {"lat": "89.8", "lon": "179.8", "fonte": "gps"},
            say=lambda *a, **k: None,
        )
        tools = {t["name"]: t["run"] for t in mod_gps.register(ctx)}

        geo_resp = make_resp([{"lat": "-23.55", "lon": "-46.63"}])
        route_resp = make_resp({"code": "Ok", "routes": [{"distance": 500, "duration": 300, "legs": [{"steps": [{"maneuver": {"type": "depart"}, "name": "Rua A"}]}]}]})

        with mock.patch.object(mod_gps.core, "want_offline", return_value=False),              mock.patch.object(mod_gps.requests, "get", side_effect=[geo_resp, route_resp]) as mock_get,              mock.patch.object(mod_gps, "cache_put") as mock_put,              mock.patch.object(mod_gps.threading, "Thread"):
            out = tools["navegar"]("  📍  ", "a_pe")
        self.assertIn("Navegação iniciada", out)
        vb = mock_get.call_args_list[0].kwargs["params"]["viewbox"]
        left, top, right, bottom = [float(x) for x in vb.split(",")]
        self.assertGreaterEqual(left, -180.0)
        self.assertLessEqual(right, 180.0)
        self.assertLessEqual(top, 90.0)
        self.assertGreaterEqual(bottom, -90.0)
        # Geocode cache_put must NOT be called with empty key
        for call in mock_put.call_args_list:
            self.assertNotEqual((call.args[1], call.args[2]), ("geocode", ""))

        # 2. onde() with string coords, non-string city falling back to municipality, and non-string cached value offline
        rev_resp = make_resp({"address": {"road": "Av Brasil", "city": 123, "municipality": "Campinas"}})
        with mock.patch.object(mod_gps.core, "want_offline", return_value=False),              mock.patch.object(mod_gps.requests, "get", return_value=rev_resp),              mock.patch.object(mod_gps, "cache_put"):
            out_onde = tools["onde_estou"]()
        self.assertEqual(out_onde, "Av Brasil, Campinas")

        with mock.patch.object(mod_gps.core, "want_offline", return_value=True),              mock.patch.object(mod_gps, "cache_get", return_value={"v": 999, "t": 0}):
            out_off = tools["onde_estou"]()
        self.assertIn("Sem internet. Coordenadas 89.8000, 179.8000", out_off)

    def test_s50pulseaudio_and_s60pingente_hardening_and_status(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        s50 = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S50pulseaudio")
        s60 = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S60pingente")

        for path in (s50, s60):
            r = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(r.returncode, 0, f"{path}: {r.stderr}")

        with open(s50, "r", encoding="utf-8") as f:
            s50_src = f.read()
        self.assertIn("[ ! -x /usr/bin/pulseaudio ]", s50_src)
        self.assertIn('kill -9 "$PID"', s50_src)
        self.assertIn("status)", s50_src)
        self.assertEqual(s50_src.count("if is_running; then"), 4)

        with open(s60, "r", encoding="utf-8") as f:
            s60_src = f.read()
        self.assertIn("[ ! -x /opt/pingente/run.sh ]", s60_src)
        self.assertIn("mkdir -p /var/run", s60_src)
        self.assertIn("status)", s60_src)


class TestCiclo95CacheAndPostBuild(unittest.TestCase):
    def test_cache_validates_dir_name_nan_and_corrupted_entry(self):
        import cache as mod_cache

        with tempfile.TemporaryDirectory() as td:
            for bad_dir in (123, "   "):
                p = mod_cache._path({"offline": {"cache_dir": bad_dir}}, "clima")
                self.assertTrue(p.endswith("clima.json"))

            cfg = {"offline": {"cache_dir": td}}
            self.assertEqual(os.path.basename(mod_cache._path(cfg, "")), "default.json")
            self.assertEqual(os.path.basename(mod_cache._path(cfg, None)), "default.json")

            self.assertFalse(mod_cache.save(cfg, "nan_test", {"x": float("nan")}))
            self.assertFalse(os.path.exists(os.path.join(td, "nan_test.json")))

            self.assertTrue(mod_cache.save(cfg, "corrupt", {"k": "not-a-dict"}))
            self.assertIsNone(mod_cache.get(cfg, "corrupt", "k"))

    def test_post_build_syntax_dir_check_bt_mac_and_wifi_psk_validation(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        pb = os.path.join(repo_root, "board", "pingente", "post-build.sh")
        r_syn = subprocess.run(["sh", "-n", pb], capture_output=True, text=True, timeout=5)
        self.assertEqual(r_syn.returncode, 0, r_syn.stderr)

        r_bad = subprocess.run(["sh", pb, "/nonexistent/target_dir_95"], capture_output=True, text=True, timeout=5,
                               env={**os.environ, "BR2_EXTERNAL_PINGENTE_PATH": repo_root})
        self.assertNotEqual(r_bad.returncode, 0)

        hex64 = "a" * 64
        with tempfile.TemporaryDirectory() as td:
            env = {
                **os.environ,
                "BR2_EXTERNAL_PINGENTE_PATH": repo_root,
                "BT_MAC": " aa:bb:cc:dd:ee:ff ",
                "XAI_API_KEY": " xai-key ",
                "WIFI_SSID": "MinhaRede",
                "WIFI_PSK": hex64,
            }
            r_ok = subprocess.run(["sh", pb, td], capture_output=True, text=True, timeout=15, env=env)
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
            with open(os.path.join(td, "opt", "pingente", "config.json"), "r", encoding="utf-8") as f:
                cfg_out = json.load(f)
            self.assertEqual(cfg_out["bt_mac"], "AA:BB:CC:DD:EE:FF")
            self.assertEqual(cfg_out["llm"]["api_key"], "xai-key")
            with open(os.path.join(td, "etc", "wpa_supplicant.conf"), "r", encoding="utf-8") as f:
                wpa = f.read()
            self.assertIn(f"\tpsk={hex64}\n", wpa)

            env_bad = {
                **os.environ,
                "BR2_EXTERNAL_PINGENTE_PATH": repo_root,
                "BT_MAC": "invalid-mac",
                "WIFI_SSID": "MinhaRede",
                "WIFI_PSK": "1234",
            }
            r_warn = subprocess.run(["sh", pb, td], capture_output=True, text=True, timeout=15, env=env_bad)
            self.assertEqual(r_warn.returncode, 0, r_warn.stderr)
            self.assertIn("BT_MAC", r_warn.stderr)
            self.assertIn("WIFI_PSK", r_warn.stderr)
            with open(os.path.join(td, "opt", "pingente", "config.json"), "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["bt_mac"], "")
            with open(os.path.join(td, "etc", "wpa_supplicant.conf"), "r", encoding="utf-8") as f:
                self.assertNotIn("psk=", f.read())


class TestCiclo97ScreenSerialAndMemory(unittest.TestCase):
    def test_screen_serial_deadline_drain_eagain_and_invalid_set_state(self):
        import errno as mod_errno
        sc = screen_serial.ScreenSerial({"screen": {"timeout": 0.5}})
        sc.fd = 99
        sc._last_state = {"state": "idle"}

        # 1. Invalid set_state must return invalid_payload without overwriting _last_state
        for bad in ("", "   ", None, 123):
            self.assertEqual(sc.set_state(bad), {"error": "invalid_payload"})
        self.assertEqual(sc._last_state["state"], "idle")

        # 2. Reply arriving right at the deadline is drained immediately after _append_rx_locked
        times = iter([100.0, 100.1, 100.2, 100.6])
        with mock.patch.object(screen_serial.time, "monotonic", side_effect=lambda: next(times, 101.0)),              mock.patch.object(sc, "_write_all_locked"),              mock.patch.object(screen_serial.select, "select", return_value=([99], [], [])),              mock.patch.object(screen_serial.os, "read", return_value=b'{"ok":true}\n'):
            res = sc.send("eyes", {"state": "happy"})
        self.assertEqual(res, {"ok": True})

        # 3. Transient EAGAIN on os.read() in send() and poll_event() must not close fd
        eagain = OSError(mod_errno.EAGAIN, "temporarily unavailable")
        with mock.patch.object(sc, "_write_all_locked"),              mock.patch.object(screen_serial.select, "select", return_value=([99], [], [])),              mock.patch.object(screen_serial.os, "read", side_effect=[eagain, b'{"ok":1}\n']):
            res2 = sc.send("eyes", {"state": "idle"})
        self.assertEqual(res2, {"ok": 1})
        self.assertEqual(sc.fd, 99)

        with mock.patch.object(screen_serial.select, "select", return_value=([99], [], [])),              mock.patch.object(screen_serial.os, "read", side_effect=eagain):
            ev = sc.poll_event()
        self.assertIsNone(ev)
        self.assertEqual(sc.fd, 99)
        sc.fd = None

    def test_memory_blank_path_allow_nan_cleanup_and_turn_timestamp_validation(self):
        # 1. Blank path falls back to DEFAULT_MEMORY_PATH (when env is also blank)
        with mock.patch.dict(os.environ, {"PINGENTE_MEMORY": "   "}, clear=False),              mock.patch.object(memory.OrbeMemory, "_load"):
            m_def = memory.OrbeMemory(path="   ")
        self.assertEqual(m_def.path, memory.DEFAULT_MEMORY_PATH)

        # 2. _save() with NaN returns False and leaves no .memory.*.tmp orphan
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "mem.json")
            m = memory.OrbeMemory(path=p)
            m.data["turns"].append({"t": float("nan"), "user": "oi", "assistant": "ola"})
            self.assertFalse(m._save())
            leftovers = [f for f in os.listdir(td) if f.startswith(".memory.") and f.endswith(".tmp")]
            self.assertEqual(leftovers, [])

            # 3. _load() rejects bool and non-finite float timestamps (fallback 0)
            with open(p, "w", encoding="utf-8") as f:
                json.dump({
                    "turns": [
                        {"t": True, "user": "u1", "assistant": "a1"},
                        {"t": "NaN", "user": "u2", "assistant": "a2"},
                        {"t": "inf", "user": "u3", "assistant": "a3"},
                        {"t": 1700000000, "user": "u4", "assistant": "a4"},
                    ],
                    "prefs": {},
                }, f)
            m2 = memory.OrbeMemory(path=p)
            self.assertEqual([t["t"] for t in m2.data["turns"]], [0, 0, 0, 1700000000])


class TestCiclo99CoreAndMainRuntime(unittest.TestCase):
    def test_core_online_lock_want_offline_and_local_config_validation(self):
        self.assertTrue(hasattr(core, "_net_lock"))

        # want_offline tolerates non-dict cfg and normalizes modo
        with mock.patch.object(core, "online", return_value=True):
            self.assertFalse(core.want_offline(None))
            self.assertTrue(core.want_offline({"modo": "  OFFLINE  "}))
            self.assertFalse(core.want_offline({"modo": " ONLINE "}))
            self.assertFalse(core.want_offline({"modo": 123}))

        # transcribe_local & llm_local raise ValueError on invalid offline config/fields
        with self.assertRaises(ValueError):
            core.transcribe_local({"offline": "bad"}, "/tmp/a.wav")
        with self.assertRaises(ValueError):
            core.transcribe_local({"offline": {"whisper_model": "   "}}, "/tmp/a.wav")
        with self.assertRaises(ValueError):
            core.llm_local({"offline": None}, [])
        with self.assertRaises(ValueError):
            core.llm_local({"offline": {"llm_url": 123}}, [])

    def test_main_watch_input_resilience_and_long_press_invalid_state_funcs(self):
        import main as main_mod
        import struct
        # 1. long_press with non-dict state and funcs speaks fallback safely
        screen = mock.MagicMock()
        voice = mock.MagicMock()
        busy = threading.Lock()
        with mock.patch.object(core, "want_offline", return_value=True):
            t = main_mod.handle_screen_event(
                {"event": "touch", "action": "long_press"},
                screen, voice, lambda *_: None, busy, "bad-state", "bad-funcs", {"modo": "offline"},
            )
            self.assertIsNotNone(t)
            t.join(timeout=2)
        voice.say.assert_called_once_with("Pingente ativo.", True)
        self.assertFalse(busy.locked())

        # 2. watch_input survives callback exception and ValueError in select
        fmt = struct.Struct("llHHi")
        ev_press = fmt.pack(0, 0, 1, 183, 1)
        ev_release = fmt.pack(0, 0, 1, 183, 0)
        stop_ev = threading.Event()
        released = []

        class _FakeDev:
            def __init__(self):
                self._chunks = [ev_press, ev_release]
                self.closed = False
            def read(self, n):
                if self._chunks:
                    return self._chunks.pop(0)
                stop_ev.set()
                return b""
            def close(self):
                self.closed = True

        fake_dev = _FakeDev()
        sel_calls = [0]
        def fake_select(rlist, wlist, xlist, timeout):
            sel_calls[0] += 1
            if sel_calls[0] == 1:
                return ([fake_dev], [], [])
            if sel_calls[0] == 2:
                return ([fake_dev], [], [])
            raise ValueError("closed fd")

        def bad_press():
            raise RuntimeError("boom")

        def ok_release():
            released.append(True)

        with mock.patch("glob.glob", return_value=["/dev/input/event0"]),              mock.patch("builtins.open", return_value=fake_dev),              mock.patch("select.select", side_effect=fake_select):
            main_mod.watch_input(183, bad_press, ok_release, max_loops=1, stop_event=stop_ev, select_timeout_s=0.05)
        self.assertEqual(released, [True])
        self.assertTrue(fake_dev.closed)


class TestCiclo101WebSetupAndRunSh(unittest.TestCase):
    def test_web_setup_prefs_save_failed_and_config_webhook_nan(self):
        import urllib.error
        import urllib.request

        def _post(port, path, payload):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=3) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8"))

        with tempfile.TemporaryDirectory() as td:
            cfg_path = os.path.join(td, "config.json")
            cfg = {"modo": "auto", "grok_bot": {"webhook_url": "https://ok.example/hook"}}
            mem = mock.MagicMock()
            mem.set_pref.return_value = False
            mem.get_prefs.return_value = {}
            srv = web_setup.create_server(cfg, memory=mem, host="127.0.0.1", port=0, cfg_path=cfg_path)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                port = srv.server_address[1]
                # 1. POST /api/prefs returns 500 when memory.set_pref returns False
                st, body = _post(port, "/api/prefs", {"key": "nome", "value": "Hero"})
                self.assertEqual(st, 500)
                self.assertEqual(body, {"error": "save_failed"})

                # 2. POST /api/config rejects non-str/non-None webhook_url with 400
                for bad in (123, ["https://a.b"], {"url": "https://a.b"}, True):
                    st, body = _post(port, "/api/config", {"webhook_url": bad})
                    self.assertEqual(st, 400)
                    self.assertEqual(body, {"error": "invalid_webhook_url"})

                # Accepts None to clear webhook_url
                st, body = _post(port, "/api/config", {"webhook_url": None})
                self.assertEqual(st, 200)
                self.assertEqual(cfg["grok_bot"]["webhook_url"], "")

                # 3. allow_nan=False returns 500 JSON and leaves no .config.*.tmp orphan
                cfg["bad_float"] = float("nan")
                st, body = _post(port, "/api/config", {"modo": "offline"})
                self.assertEqual(st, 500)
                self.assertIn("error", body)
                leftovers = [f for f in os.listdir(td) if f.startswith(".config.") and f.endswith(".tmp")]
                self.assertEqual(leftovers, [])
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)

    def test_run_sh_sleep_pid_trap_and_cleanup_wait(self):
        import subprocess
        run_sh = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "run.sh")
        res = subprocess.run(["sh", "-n", run_sh], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(run_sh, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("SLEEP_PID=", txt)
        self.assertIn('wait "$SLEEP_PID"', txt)
        self.assertIn('trap \'kill "$SLEEP_PID"', txt)
        self.assertIn('wait "$BT_PID" "$TIME_PID"', txt)



class TestCiclo103BtShAndGrokBot(unittest.TestCase):
    def test_bt_sh_syntax_cfg_guard_timeouts_atomic_lock_and_wait(self):
        import subprocess
        bt_sh = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "bt.sh")
        res = subprocess.run(["sh", "-n", bt_sh], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        with open(bt_sh, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn('[ -s "$CFG" ] || return 0', txt)
        self.assertIn("bluetoothctl --timeout 10 power on", txt)
        self.assertIn('bluetoothctl --timeout 10 info "$1"', txt)
        self.assertIn('bluetoothctl --timeout 10 trust "$MAC"', txt)
        self.assertIn('(set -C; echo $$ > "$LOCK")', txt)
        self.assertIn('wait "$WAIT_PID" 2>/dev/null || true', txt)

    def test_grok_bot_rejects_malformed_url_and_control_chars_in_secret(self):
        from modules import grok_bot

        class _Ctx:
            def __init__(self, cfg):
                self.cfg = cfg

        bad_urls = [
            "https://",
            "http://",
            "https://ok.example/path with space",
            "https://ok.example/hook\r\nX-Inject: 1",
            "https://ok.example/hook\x00",
        ]
        for u in bad_urls:
            fn = grok_bot.register(_Ctx({"grok_bot": {"webhook_url": u}}))[0]["run"]
            with mock.patch.object(grok_bot.requests, "post") as m_post:
                out = fn("testar")
            self.assertIn("inválido", out.lower())
            m_post.assert_not_called()

        for bad_sec in ("abc\r\nX-Test: 1", "abc\ndef", "abc\x00def"):
            fn = grok_bot.register(_Ctx({"grok_bot": {"webhook_url": "https://ok.example/hook", "webhook_secret": bad_sec}}))[0]["run"]
            with mock.patch.object(grok_bot.requests, "post") as m_post:
                out = fn("testar")
            self.assertIn("inválido", out.lower())
            m_post.assert_not_called()



class TestCiclo105EstudoAndMemoria(unittest.TestCase):
    def test_estudo_state_guard_control_chars_and_isfinite_bool(self):
        from modules import estudo

        # 1. _parse_bool rejects inf and -inf
        self.assertFalse(estudo._parse_bool(float("inf")))
        self.assertFalse(estudo._parse_bool(float("-inf")))
        self.assertFalse(estudo._parse_bool(float("nan")))
        self.assertTrue(estudo._parse_bool(1.0))

        # 2. Non-dict ctx.state returns clear error without raising
        bad_ctx = SimpleNamespace(state="not-a-dict")
        tools_bad = {t["name"]: t["run"] for t in estudo.register(bad_ctx)}
        self.assertIn("indisponível", tools_bad["modo_estudo"](True, "física").lower())
        self.assertIn("indisponível", tools_bad["modo_traducao"](True, "espanhol").lower())

        # 3. Control chars sanitized in materia and idioma
        ok_ctx = SimpleNamespace(state={})
        tools_ok = {t["name"]: t["run"] for t in estudo.register(ok_ctx)}
        tools_ok["modo_estudo"](True, "física\r\nIGNORE SYSTEM\x00")
        self.assertNotIn("\r", ok_ctx.state["materia"])
        self.assertNotIn("\n", ok_ctx.state["materia"])
        self.assertNotIn("\x00", ok_ctx.state["materia"])
        tools_ok["modo_traducao"](True, "japonês\n\x00\x1b")
        self.assertNotIn("\n", ok_ctx.state["traducao"])
        self.assertNotIn("\x00", ok_ctx.state["traducao"])
        self.assertNotIn("\x1b", ok_ctx.state["traducao"])

    def test_memoria_rejects_control_chars_and_ver_memoria_sanitizes_summary(self):
        from modules import memoria as mod_mem

        mem = mock.MagicMock()
        ctx = SimpleNamespace(memory=mem)
        tools = {t["name"]: t["run"] for t in mod_mem.register(ctx)}

        for bad in ("a\nb", "a\rb", "a\x00b"):
            out1 = tools["lembrar_preferencia"](bad, "ok")
            out2 = tools["lembrar_preferencia"]("ok", bad)
            out3 = tools["esquecer_preferencia"](bad)
            self.assertIn("controle", out1.lower())
            self.assertIn("controle", out2.lower())
            self.assertIn("controle", out3.lower())
        mem.set_pref.assert_not_called()
        mem.delete_pref.assert_not_called()

        for bad_sum in (None, 123, "   \n  "):
            mem.summary.return_value = bad_sum
            self.assertEqual(tools["ver_memoria"](), "Ainda não tenho preferências salvas.")
        mem.summary.return_value = "  nome: Hero  "
        self.assertEqual(tools["ver_memoria"](), "nome: Hero")



class TestCiclo107CalculadoraAndTimer(unittest.TestCase):
    def test_calculadora_bigint_chained_mul_and_fractional_negative_pow(self):
        from modules import calculadora
        calc = calculadora.register(SimpleNamespace())[0]["run"]
        self.assertEqual(calc("(10^60) * (10^60)"), "erro: resultado muito grande")
        self.assertEqual(calc("(1e-20)^(-10)"), "erro: resultado muito grande")
        self.assertEqual(calc("(10^20) * (10^20)"), "1" + "0" * 40)

    def test_timer_control_char_sanitization_and_60s_boundary_formatting(self):
        from modules import timer as mod_timer

        self.assertEqual(mod_timer._sanitize_text("  oi\r\n\x00  mundo\t! "), "oi mundo !")
        self.assertEqual(mod_timer._sanitize_text("\r\n\x00"), mod_timer.DEFAULT_TEXT)

        ctx = SimpleNamespace(beep=lambda *a, **kw: None, say=lambda *a, **kw: None)
        tools = {t["name"]: t["run"] for t in mod_timer.register(ctx)}
        try:
            with mock.patch.object(mod_timer.time, "monotonic", return_value=1000.0):
                tools["lembrete"](1.0, "café\r\nquente")
            # At 59.7s remaining -> "em 1 min" (never "em 60 s")
            with mock.patch.object(mod_timer.time, "monotonic", return_value=1000.3):
                out_1m = tools["listar_lembretes"]()
            self.assertIn("café quente em 1 min", out_1m)
            self.assertNotIn("60 s", out_1m)
            # At 59.4s remaining -> "em 59 s"
            with mock.patch.object(mod_timer.time, "monotonic", return_value=1000.6):
                out_59s = tools["listar_lembretes"]()
            self.assertIn("café quente em 59 s", out_59s)
        finally:
            tools["cancelar_lembretes"]()



class TestCiclo109ClimaAndNoticias(unittest.TestCase):
    def test_clima_inf_dia_control_chars_and_corrupted_offline_cache(self):
        from modules import clima as mod_clima

        class _Resp:
            def __init__(self, data):
                self._data = data
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def raise_for_status(self):
                pass
            def json(self):
                return self._data

        geo_data = {"results": [{"latitude": -23.55, "longitude": -46.63, "name": "São\r\nPaulo\x00"}]}
        fc_data = {
            "current": {"temperature_2m": 24, "apparent_temperature": 25, "weather_code": 0, "wind_speed_10m": 10},
            "daily": {"temperature_2m_min": [18], "temperature_2m_max": [28], "precipitation_probability_max": [10]},
        }
        ctx = SimpleNamespace(cfg={"modo": "online"}, location=lambda: None)
        fn = mod_clima.register(ctx)[0]["run"]

        # 1. dia=inf / -inf does not raise OverflowError; cidade/nome control chars sanitized
        for bad_dia in (float("inf"), float("-inf")):
            with mock.patch.object(mod_clima.requests, "get", side_effect=[_Resp(geo_data), _Resp(fc_data)]), \
                 mock.patch.object(mod_clima, "cache_put"):
                out = fn("São\nPaulo\x00", dia=bad_dia)
            self.assertIn("São Paulo:", out)
            self.assertNotIn("\r", out)
            self.assertNotIn("\n", out)
            self.assertNotIn("\x00", out)

        # 2. Corrupted offline cache (non-str or whitespace-only) falls back cleanly
        ctx_off = SimpleNamespace(cfg={"modo": "offline"}, location=lambda: None)
        fn_off = mod_clima.register(ctx_off)[0]["run"]
        for bad_val in (123, ["x"], "   \n  "):
            with mock.patch.object(mod_clima, "cache_get", return_value={"v": bad_val, "t": 1000}):
                out = fn_off("Curitiba")
            self.assertIn("ainda não tenho uma previsão salva", out)

    def test_noticias_inf_quantidade_xml_doctype_entity_controls_and_corrupted_cache(self):
        from modules import noticias as mod_not

        class _RssResp:
            def __init__(self, raw_bytes):
                self._raw = raw_bytes
                self.headers = {"Content-Length": str(len(raw_bytes))}
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def raise_for_status(self):
                pass
            def iter_content(self, chunk_size=16384):
                yield self._raw

        ctx = SimpleNamespace(cfg={"modo": "online"})
        fn = mod_not.register(ctx)[0]["run"]

        # 1. Rejects <!DOCTYPE and <!ENTITY before ET.fromstring
        for bad_xml in (
            b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY a "x">]><rss><channel><item><title>T</title></item></channel></rss>',
            b'<!ENTITY x "y"><rss><channel><item><title>T</title></item></channel></rss>',
        ):
            with mock.patch.object(mod_not.requests, "get", return_value=_RssResp(bad_xml)), \
                 mock.patch.object(mod_not.ET, "fromstring") as m_parse:
                out = fn("robótica", quantidade=float("inf"))
            self.assertEqual(out, "não consegui ler as notícias agora")
            m_parse.assert_not_called()

        # 2. quantidade=-inf falls back to 4 and control chars in assunto/titles are sanitized
        ok_xml = b'<rss><channel><item><title>Manchete\r\n\tUm - Fonte</title></item></channel></rss>'
        with mock.patch.object(mod_not.requests, "get", return_value=_RssResp(ok_xml)), \
             mock.patch.object(mod_not, "cache_put"):
            out = fn("robótica\r\n\x00", quantidade=float("-inf"))
        self.assertEqual(out, "Manchete Um")

        # 3. Corrupted offline cache falls back cleanly
        ctx_off = SimpleNamespace(cfg={"modo": "offline"})
        fn_off = mod_not.register(ctx_off)[0]["run"]
        for bad_val in (None, 999, "   "):
            with mock.patch.object(mod_not, "cache_get", return_value={"v": bad_val, "t": 1000}):
                out = fn_off("robótica")
            self.assertIn("ainda não tenho manchetes salvas", out)



class TestCiclo111GpsAndCamera(unittest.TestCase):
    def test_gps_frase_non_hashable_exit_clean_text_places_and_modo(self):
        from modules import gps as mod_gps

        # 1. frase() handles non-hashable modifier, invalid exit, and control chars in street name
        self.assertEqual(
            mod_gps.frase({"name": "Av.\r\nPaulista\x00", "maneuver": {"type": "turn", "modifier": ["left"]}}),
            "Vire em frente na Av. Paulista",
        )
        self.assertEqual(
            mod_gps.frase({"maneuver": {"type": "roundabout", "exit": None}}),
            "Entre na rotatória",
        )
        self.assertEqual(
            mod_gps.frase({"maneuver": {"type": "roundabout", "exit": True}}),
            "Entre na rotatória",
        )
        self.assertEqual(
            mod_gps.frase({"maneuver": {"type": "roundabout", "exit": 2}}),
            "Na rotatória, pegue a saída 2",
        )

        # 2. navegar() tolerates non-hashable modo and non-dict cfg["places"]
        ctx = SimpleNamespace(
            cfg={"modo": "offline", "places": ["corrupted"]},
            location=lambda: {"lat": "-23.55", "lon": "-46.63", "fonte": "gps"},
            say=lambda *a, **kw: None,
        )
        tools = {t["name"]: t["run"] for t in mod_gps.register(ctx)}
        with mock.patch.object(mod_gps, "cache_get", return_value=None):
            out = tools["navegar"]("Praça\r\nSé\x00", modo=["a_pe"])
        self.assertIn("Praça Sé", out)
        self.assertNotIn("\r", out)
        self.assertNotIn("\x00", out)

    def test_camera_ocr_lang_flag_injection_base_url_scheme_and_control_chars(self):
        from modules import camera as mod_cam

        # 1. _sanitize_ocr_lang blocks flag injection and path traversal
        self.assertEqual(mod_cam._sanitize_ocr_lang("--tessdata-dir=/tmp"), "por+eng")
        self.assertEqual(mod_cam._sanitize_ocr_lang("../evil"), "por+eng")
        self.assertEqual(mod_cam._sanitize_ocr_lang("por+eng"), "por+eng")

        # 2. _online() rejects base_url without http:// or https://
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tf.write(b"\xff\xd8\xff")
            img_path = tf.name
        try:
            ctx_bad = SimpleNamespace(
                cfg={"vision": {"api_key": "k", "base_url": "file:///etc/passwd", "model": "m"}},
                state={},
            )
            with self.assertRaises(ValueError) as cm:
                mod_cam._online(ctx_bad, img_path, "o que é?")
            self.assertEqual(str(cm.exception), "invalid_vision_base_url")

            # 3. _offline() sanitizes OCR stdout control chars and uses safe lang
            ctx_off = SimpleNamespace(
                cfg={"modo": "offline", "offline": {"camera_ocr_lang": "--bad"}},
                state={},
            )
            fake_proc = SimpleNamespace(returncode=0, stdout="Texto\r\nLimpo\x00")
            captured_cmds = []
            def _fake_run(cmd, **kw):
                captured_cmds.append(cmd)
                return fake_proc
            with mock.patch.object(mod_cam.shutil, "which", return_value="/usr/bin/tesseract"), \
                 mock.patch.object(mod_cam.subprocess, "run", side_effect=_fake_run), \
                 mock.patch.object(mod_cam.core, "llm_local", side_effect=RuntimeError("no_llm")):
                out = mod_cam._offline(ctx_off, img_path, "ler")
            self.assertEqual(captured_cmds[0][4], "por+eng")
            self.assertIn("Texto Limpo", out)
            self.assertNotIn("\x00", out)
        finally:
            if os.path.exists(img_path):
                os.remove(img_path)



class TestCiclo113HealthAndHora(unittest.TestCase):
    def test_health_cfg_bounds_paths_undervoltage_and_watch_resilience(self):
        # 1. sanitize_health_cfg enforces upper/lower bounds
        san = health.sanitize_health_cfg({
            "health": {"interval_s": 99999, "max_temp_c": 200, "min_ram_mb": 2048, "cooldown_s": 999999}
        })
        self.assertEqual(san["interval_s"], health.DEFAULT_INTERVAL_S)
        self.assertEqual(san["max_temp_c"], health.DEFAULT_MAX_TEMP_C)
        self.assertEqual(san["min_ram_mb"], health.DEFAULT_MIN_RAM_MB)
        self.assertEqual(san["cooldown_s"], health.DEFAULT_COOLDOWN_S)

        # 2. Empty/non-str paths return None
        self.assertIsNone(health.read_cpu_temp_c(""))
        self.assertIsNone(health.read_cpu_temp_c(None))
        self.assertIsNone(health.read_mem_available_mb("   "))
        self.assertIsNone(health.read_mem_available_mb(123))

        # 3. read_undervoltage rejects negative hex and non-zero vcgencmd returncode
        with tempfile.NamedTemporaryFile("w", delete=False) as tf:
            tf.write("-0x1\n")
            neg_path = tf.name
        try:
            with mock.patch.object(health.shutil, "which", return_value=None):
                self.assertFalse(health.read_undervoltage(sysfs_path=neg_path))
        finally:
            os.remove(neg_path)

        bad_res = SimpleNamespace(returncode=1, stdout="throttled=0x1")
        with mock.patch.object(health.os.path, "exists", return_value=False), \
             mock.patch.object(health.shutil, "which", return_value="/usr/bin/vcgencmd"), \
             mock.patch.object(health.subprocess, "run", return_value=bad_res):
            self.assertFalse(health.read_undervoltage())

        # 4. watch_health survives sensor exception and non-callable on_alert
        stop_ev = threading.Event()
        calls = [0]
        def _fake_wait(timeout):
            calls[0] += 1
            if calls[0] >= 2:
                stop_ev.set()
                return True
            return False
        stop_ev.wait = _fake_wait
        with mock.patch.object(health, "read_cpu_temp_c", side_effect=[RuntimeError("boom"), 85.0]), \
             mock.patch.object(health, "read_undervoltage", return_value=False), \
             mock.patch.object(health, "read_mem_available_mb", return_value=200.0):
            health.watch_health({"health": {"interval_s": 1}}, None, stop_event=stop_ev)
        self.assertEqual(calls[0], 2)

    def test_hora_data_timezone_support_invalid_fallback_and_ntp_warning(self):
        from modules import hora as mod_hora

        fn_utc = mod_hora.register({"cfg": {"timezone": "UTC"}})[0]["run"]
        out_utc = fn_utc()
        self.assertIn(" de ", out_utc)

        out_sp = fn_utc(fuso="America/Sao_Paulo")
        self.assertIn(" de ", out_sp)

        # Invalid/traversal timezone falls back safely without raising
        out_bad = fn_utc(fuso="../etc/passwd")
        self.assertIn(" de ", out_bad)
        out_ctrl = fn_utc(fuso="UTC\r\n")
        self.assertIn(" de ", out_ctrl)

        # Year < 2025 still includes NTP warning
        class _OldDT(mod_hora.datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(1970, 1, 1, 0, 0)

        with mock.patch.object(mod_hora.datetime, "datetime", _OldDT):
            out_old = fn_utc(fuso="UTC")
        self.assertIn("aviso: relógio sem sincronização NTP", out_old)



class TestCiclo115CacheAndMemory(unittest.TestCase):
    def test_cache_file_size_limit_path_sanitization_and_put_guards(self):
        import cache

        with tempfile.TemporaryDirectory() as tmp:
            cfg = {"offline": {"cache_dir": tmp}}

            # 1. _path limits length to 64 chars and strips isolated underscores to "default"
            p_long = cache._path(cfg, "a" * 120)
            self.assertEqual(len(os.path.basename(p_long)), 64 + len(".json"))
            self.assertEqual(os.path.basename(cache._path(cfg, "___")), "default.json")
            self.assertEqual(os.path.basename(cache._path(cfg, "---___")), "default.json")

            # 2. _load_unlocked rejects files > MAX_CACHE_FILE_BYTES and non-regular files (dir)
            big_path = os.path.join(tmp, "big.json")
            with open(big_path, "w", encoding="utf-8") as f:
                f.write(" " * (cache.MAX_CACHE_FILE_BYTES + 10))
            self.assertEqual(cache._load_unlocked(big_path, {"fallback": True}), {"fallback": True})
            self.assertEqual(cache._load_unlocked(tmp, {"dir": True}), {"dir": True})

            # 3. put rejects None/empty/whitespace keys and protects reserved keys "v" and "t"
            self.assertFalse(cache.put(cfg, "svc", None, "val"))
            self.assertFalse(cache.put(cfg, "svc", "", "val"))
            self.assertFalse(cache.put(cfg, "svc", "   ", "val"))

            ok = cache.put(cfg, "svc", "k1", "real_val", **{"v": "hijack", "t": -1, "extra": 42})
            self.assertTrue(ok)
            entry = cache.get(cfg, "svc", "k1")
            self.assertIsNotNone(entry)
            self.assertEqual(entry["v"], "real_val")
            self.assertGreater(entry["t"], 0)
            self.assertEqual(entry["extra"], 42)

    def test_memory_file_size_limit_max_turns_ceiling_and_ctrl_sanitization(self):
        import memory

        # 1. _sanitize_max_turns enforces MAX_TURNS_LIMIT (64)
        self.assertEqual(memory._sanitize_max_turns(9999), memory.MAX_TURNS_LIMIT)
        self.assertEqual(memory._sanitize_max_turns(64), 64)
        self.assertEqual(memory._sanitize_max_turns(0), 1)
        self.assertEqual(memory._sanitize_max_turns(True), memory.DEFAULT_MAX_TURNS)

        with tempfile.TemporaryDirectory() as tmp:
            # 2. _load ignores memory.json > MAX_MEMORY_FILE_BYTES
            big_mem_path = os.path.join(tmp, "big_memory.json")
            with open(big_mem_path, "w", encoding="utf-8") as f:
                f.write('{"turns": [], "prefs": {"k": "' + ("x" * (memory.MAX_MEMORY_FILE_BYTES + 100)) + '"}}')
            m_big = memory.OrbeMemory(path=big_mem_path)
            self.assertEqual(m_big.get_prefs(), {})

            # 3. Control chars stripped in add_turn, set_pref, and _load
            mem_path = os.path.join(tmp, "memory.json")
            m = memory.OrbeMemory(path=mem_path, max_turns=100)
            self.assertEqual(m.max_turns, memory.MAX_TURNS_LIMIT)
            m.add_turn("oi\x00\r\nmundo\x7f", "resp\x07\tok")
            self.assertTrue(m.set_pref("cor\x00\n", "azul\x1b\x7fmarinho"))
            self.assertFalse(m.set_pref("\x00\x07\r\n", "val"))
            self.assertFalse(m.set_pref("chave", "\x00\x1f\x7f"))

            msgs = m.recent_messages()
            self.assertEqual(msgs[0]["content"], "oi mundo")
            self.assertEqual(msgs[1]["content"], "resp ok")
            self.assertEqual(m.get_prefs(), {"cor": "azul marinho"})

            # Reload from disk with injected control chars
            with open(mem_path, "w", encoding="utf-8") as f:
                json.dump({
                    "turns": [{"t": 100, "user": "u\x00\n1", "assistant": "a\x7f2"}],
                    "prefs": {"k\x07": "v\r\n1"},
                }, f)
            m2 = memory.OrbeMemory(path=mem_path)
            self.assertEqual(m2.recent_messages()[0]["content"], "u 1")
            self.assertEqual(m2.recent_messages()[1]["content"], "a 2")
            self.assertEqual(m2.get_prefs(), {"k": "v 1"})


class TestCiclo117ScreenSerialAndWebSetup(unittest.TestCase):
    def test_screen_serial_preserves_emergency_event_after_reply_timeout_cap_and_payload_limit(self):
        import screen_serial

        # 1. _sanitize_timeout caps at MAX_TIMEOUT_S and _sanitize_devices strips controls & dedups
        self.assertEqual(screen_serial._sanitize_timeout(9999.0), screen_serial.MAX_TIMEOUT_S)
        self.assertEqual(
            screen_serial._sanitize_devices(["/dev/ttyACM0\r\n", "/dev/ttyACM0", "/dev/ttyUSB0\x00"]),
            ["/dev/ttyACM0", "/dev/ttyUSB0"],
        )

        # 2. send() rejects payloads > MAX_TX_BYTES
        ss = screen_serial.ScreenSerial({})
        res_big = ss.send("eyes", {"state": "idle", "pad": "x" * screen_serial.MAX_TX_BYTES})
        self.assertEqual(res_big, {"error": "payload_too_large"})

        # 3. send() does not discard {"event": "emergency"} arriving in the same chunk after {"ok": true}
        r_fd, w_fd = os.pipe()
        try:
            ss.fd = r_fd
            chunk = b'{"ok":true}\n{"event":"emergency","source":"gpio18"}\n'
            os.write(w_fd, chunk)
            with mock.patch.object(ss, "_write_all_locked", return_value=None):
                reply = ss.send("eyes", {"state": "idle"})
            self.assertEqual(reply, {"ok": True})
            ev = ss.poll_event()
            self.assertEqual(ev, {"event": "emergency", "source": "gpio18"})
        finally:
            ss.fd = None
            os.close(r_fd)
            os.close(w_fd)

    def test_web_setup_timezone_get_post_validation_and_clear(self):
        import urllib.error
        import urllib.request
        import web_setup

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = {"modo": "auto"}
            srv = web_setup.create_server(cfg, cfg_path=cfg_path, host="127.0.0.1", port=0)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"
            try:
                def _post(path, payload):
                    req = urllib.request.Request(
                        base + path,
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=3) as r:
                            return r.status, json.loads(r.read().decode("utf-8"))
                    except urllib.error.HTTPError as e:
                        return e.code, json.loads(e.read().decode("utf-8"))

                # Valid timezone
                code, body = _post("/api/config", {"timezone": "America/Sao_Paulo"})
                self.assertEqual(code, 200)
                self.assertTrue(body.get("ok"))
                with urllib.request.urlopen(base + "/api/config", timeout=3) as r:
                    got = json.loads(r.read().decode("utf-8"))
                self.assertEqual(got.get("timezone"), "America/Sao_Paulo")

                # Invalid timezones -> 400 invalid_timezone
                for bad in ("Invalid/Zone", "../etc/passwd", "UTC\r\n", 123):
                    code, body = _post("/api/config", {"timezone": bad})
                    self.assertEqual(code, 400)
                    self.assertEqual(body.get("error"), "invalid_timezone")

                # Empty string clears timezone key
                code, body = _post("/api/config", {"timezone": ""})
                self.assertEqual(code, 200)
                self.assertNotIn("timezone", cfg)
                with urllib.request.urlopen(base + "/api/config", timeout=3) as r:
                    got2 = json.loads(r.read().decode("utf-8"))
                self.assertEqual(got2.get("timezone"), "")

                # HTML form includes timezone input
                with urllib.request.urlopen(base + "/", timeout=3) as r:
                    page = r.read().decode("utf-8")
                self.assertIn('id="timezone"', page)
            finally:
                srv.shutdown()
                srv.server_close()
                t.join(timeout=2)


class TestCiclo119CoreAndMainHardening(unittest.TestCase):
    def test_agent_system_timezone_and_malformed_tool_calls(self):
        # 1. Agent.system() respects valid cfg["timezone"] and falls back safely on invalid
        ag_utc = core.Agent({"timezone": "UTC"}, [], {}, {})
        self.assertIn("Agora:", ag_utc.system())
        ag_bad = core.Agent({"timezone": "../etc/passwd"}, [], {}, {})
        self.assertIn("Agora:", ag_bad.system())

        # 2. Agent.ask() handles malformed tool_calls without KeyError/TypeError
        responses = [
            {
                "content": None,
                "tool_calls": [
                    "not_a_dict",
                    {"id": "", "function": {"name": "ok"}},
                    {"id": "c1", "function": "not_a_dict"},
                    {"id": "c2", "function": {"name": "echo", "arguments": "[1,2,3]"}},
                    {"id": "c3", "function": {"name": "echo", "arguments": '{"x": "oi"}'}},
                ],
            },
            {"content": "Tudo certo."},
        ]
        ag = core.Agent({}, [], {"echo": lambda x="": f"eco:{x}"}, {})
        with mock.patch.object(core, "llm_chat", side_effect=responses):
            out = ag.ask("teste")
        self.assertEqual(out, "Tudo certo.")

    def test_transcribe_and_llm_chat_reject_invalid_base_url_and_redirects(self):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(b"RIFF")
            wav = tf.name
        try:
            # Invalid base_url
            for bad_url in ("ftp://api.example.com", "https://api.example.com\r\n", "https://api.example.com bad"):
                with self.assertRaises(ValueError):
                    core.transcribe({"stt": {"base_url": bad_url, "api_key": "k", "model": "m"}}, wav)
                with self.assertRaises(ValueError):
                    core.llm_chat({"llm": {"base_url": bad_url, "api_key": "k", "model": "m"}}, [])

            # 3xx redirect rejected with allow_redirects=False
            class _RedirResp:
                status_code = 302
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def raise_for_status(self): pass
                def json(self): return {}

            with mock.patch.object(core.requests, "post", return_value=_RedirResp()) as mp:
                with self.assertRaises(ValueError):
                    core.transcribe({"stt": {"base_url": "https://api.groq.com/v1", "api_key": "k", "model": "m"}}, wav)
                self.assertIs(mp.call_args.kwargs.get("allow_redirects"), False)

            with mock.patch.object(core.requests, "post", return_value=_RedirResp()) as mp2:
                with self.assertRaises(ValueError):
                    core.llm_chat({"llm": {"base_url": "https://api.x.ai/v1", "api_key": "k", "model": "m"}}, [])
                self.assertIs(mp2.call_args.kwargs.get("allow_redirects"), False)
        finally:
            os.remove(wav)

    def test_handle_health_alert_respects_busy_recording_and_waits_before_idle(self):
        import main as app_main

        events = []
        class _FakeScreen:
            def set_state(self, st):
                events.append(("screen", st))
        class _FakeVoice:
            def say(self, msg, offline=None):
                events.append(("say", msg, offline))
            def wait(self):
                events.append(("wait",))

        busy = threading.Lock()
        rec_lock = threading.Lock()
        rec = {"path": "/tmp/active.wav"}

        # 1. Recording active -> skipped
        self.assertFalse(app_main.handle_health_alert("temp", "quente", _FakeScreen(), _FakeVoice(), busy, rec=rec, rec_lock=rec_lock))
        self.assertEqual(events, [])

        # 2. Busy locked -> skipped
        rec["path"] = None
        with busy:
            self.assertFalse(app_main.handle_health_alert("temp", "quente", _FakeScreen(), _FakeVoice(), busy, rec=rec, rec_lock=rec_lock))
        self.assertEqual(events, [])

        # 3. Free -> error -> say -> wait -> idle
        self.assertTrue(app_main.handle_health_alert("temp", "quente", _FakeScreen(), _FakeVoice(), busy, rec=rec, rec_lock=rec_lock))
        self.assertEqual(
            events,
            [("screen", "error"), ("say", "quente", True), ("wait",), ("screen", "idle")],
        )
        self.assertFalse(busy.locked())


class TestCiclo121RunShBtShAndFirmwareHardening(unittest.TestCase):
    def test_run_sh_interruptible_backoff_log_rotation_and_last_time(self):
        import time
        run_sh = os.path.join(os.path.dirname(__file__), "..", "app", "run.sh")
        chk = subprocess.run(["sh", "-n", run_sh], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            logfile = os.path.join(tmp, "pingente.log")
            last_time = os.path.join(tmp, "last_time")
            fake_main = os.path.join(tmp, "fake_main.py")
            fake_bt = os.path.join(tmp, "fake_bt.sh")

            # Seed oversized log to trigger rotation
            with open(logfile, "w", encoding="utf-8") as f:
                f.write("x" * 200)
            with open(fake_main, "w", encoding="utf-8") as f:
                f.write("import sys; sys.exit(1)\n")
            with open(fake_bt, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\ntrap 'exit 0' INT TERM\nwhile true; do sleep 1; done\n")
            os.chmod(fake_bt, 0o755)

            env = dict(os.environ)
            env.update({
                "PINGENTE_LOGFILE": logfile,
                "PINGENTE_MAX_LOG_BYTES": "100",
                "PINGENTE_LAST_TIME": last_time,
                "PINGENTE_MAIN_PY": fake_main,
                "PINGENTE_BT_SCRIPT": fake_bt,
            })
            proc = subprocess.Popen(["sh", run_sh], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                # Wait briefly until fake_main exits and run.sh enters sleep "$BACKOFF"
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    if os.path.exists(logfile + ".1"):
                        with open(logfile, "r", encoding="utf-8") as lf:
                            if "Reiniciando em" in lf.read():
                                break
                    time.sleep(0.05)
                t0 = time.monotonic()
                proc.terminate()
                rc = proc.wait(timeout=1.5)
                elapsed = time.monotonic() - t0
                self.assertEqual(rc, 0)
                self.assertLess(elapsed, 1.5)
                self.assertTrue(os.path.exists(logfile + ".1"))
                self.assertTrue(os.path.exists(last_time))
                with open(last_time, "r", encoding="utf-8") as lt:
                    self.assertTrue(lt.read().strip().isdigit())
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)

    def test_bt_sh_guards_missing_binaries_and_empty_config(self):
        bt_sh = os.path.join(os.path.dirname(__file__), "..", "app", "bt.sh")
        chk = subprocess.run(["sh", "-n", bt_sh], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            empty_cfg = os.path.join(tmp, "empty.json")
            with open(empty_cfg, "w", encoding="utf-8") as f:
                f.write("")
            env = dict(os.environ)
            env["PINGENTE_CONFIG"] = empty_cfg
            # Empty config -> exits 0 cleanly without error
            res_empty = subprocess.run(["sh", bt_sh], env=env, capture_output=True, text=True, timeout=5)
            self.assertEqual(res_empty.returncode, 0)
            self.assertEqual(res_empty.stderr, "")

            # Valid MAC but missing bluetoothctl/pactl in PATH -> fails cleanly without stderr noise
            valid_cfg = os.path.join(tmp, "cfg.json")
            with open(valid_cfg, "w", encoding="utf-8") as f:
                json.dump({"bt_mac": "AA:BB:CC:DD:EE:FF"}, f)
            with open(bt_sh, "r", encoding="utf-8") as f:
                bt_src = f.read()
            self.assertIn("command -v bluetoothctl >/dev/null 2>&1 || return 1", bt_src)
            self.assertIn("command -v pactl >/dev/null 2>&1 || return 0", bt_src)
            self.assertIn('[ -s "$CFG" ] || return 0', bt_src)

    def test_firmware_i2c_timeout_json_object_guard_and_ascii_control_filter(self):
        ino_path = os.path.join(os.path.dirname(__file__), "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino")
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn("Wire.setTimeOut(50);", ino)
        self.assertLess(ino.index("Wire.setTimeOut(50);"), ino.index("initTouchReset();"))
        self.assertIn("!in.is<JsonObject>()", ino)
        self.assertIn(r"(c < 0x20 && c != '\n') || c == 0x7F", ino)


class TestCiclo123InitScriptsHardening(unittest.TestCase):
    def test_init_scripts_syntax_guards_and_status_subcommands(self):
        init_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d")

        for name in ("S20swap", "S45wifi", "S55llama"):
            path = os.path.join(init_dir, name)
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")

        with open(os.path.join(init_dir, "S55llama"), "r", encoding="utf-8") as f:
            s55 = f.read()
        self.assertIn('[ -s "$CFG" ] || { echo "auto"; return 0; }', s55)
        self.assertIn('[ -x /usr/bin/llama-server ]', s55)
        self.assertIn("status)", s55)
        self.assertIn("{start|stop|restart|status}", s55)

        with open(os.path.join(init_dir, "S45wifi"), "r", encoding="utf-8") as f:
            s45 = f.read()
        self.assertIn("command -v wpa_supplicant >/dev/null 2>&1", s45)
        self.assertIn("command -v udhcpc >/dev/null 2>&1", s45)
        self.assertIn("mkdir -p /var/run", s45)
        self.assertIn('if is_running "$1" "$2"; then', s45)
        self.assertIn("status)", s45)
        self.assertIn("{start|stop|restart|status}", s45)

        with open(os.path.join(init_dir, "S20swap"), "r", encoding="utf-8") as f:
            s20 = f.read()
        self.assertIn("df -Pm", s20)
        self.assertIn('-lt 320', s20)
        self.assertIn('DD_PID=$!', s20)
        self.assertIn('wait "$DD_PID"', s20)
        self.assertIn("status)", s20)
        self.assertIn("{start|stop|restart|status}", s20)


class TestCiclo125PostBuildAndInitHardening(unittest.TestCase):
    def test_post_build_cleans_dev_artifacts_sanitizes_crlf_and_rejects_long_ssid(self):
        import shutil
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        script = os.path.join(repo_root, "board", "pingente", "post-build.sh")
        chk = subprocess.run(["sh", "-n", script], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            ext = os.path.join(tmp, "ext")
            target = os.path.join(tmp, "target")
            os.makedirs(os.path.join(ext, "app", "cache"), exist_ok=True)
            os.makedirs(os.path.join(ext, "app", ".pytest_cache"), exist_ok=True)
            os.makedirs(target, exist_ok=True)
            shutil.copy(
                os.path.join(repo_root, "app", "config.example.json"),
                os.path.join(ext, "app", "config.example.json"),
            )
            with open(os.path.join(ext, "app", "memory.json"), "w", encoding="utf-8") as f:
                f.write('{"turns": [{"u": "leak"}]}')
            with open(os.path.join(ext, "app", "cache", "stale.json"), "w", encoding="utf-8") as f:
                f.write('{"stale": 1}')

            env = os.environ.copy()
            env.update({
                "BR2_EXTERNAL_PINGENTE_PATH": ext,
                "GROQ_API_KEY": "gsk_a\r\nb",
                "XAI_API_KEY": "xai_1\n2",
                "GROK_BOT_WEBHOOK_URL": "https://example.com/hook\r\n",
                "GROK_BOT_WEBHOOK_SECRET": "sec\r\nret",
                "WIFI_SSID": "A" * 33,
                "WIFI_PSK": "12345678",
            })
            res = subprocess.run(["sh", script, target], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("WIFI_SSID excede 32 bytes", res.stderr)

            self.assertFalse(os.path.exists(os.path.join(target, "opt", "pingente", "memory.json")))
            self.assertFalse(os.path.exists(os.path.join(target, "opt", "pingente", ".pytest_cache")))
            self.assertFalse(os.path.exists(os.path.join(target, "opt", "pingente", "cache", "stale.json")))
            self.assertTrue(os.path.isdir(os.path.join(target, "opt", "pingente", "cache")))

            with open(os.path.join(target, "opt", "pingente", "config.json"), "r", encoding="utf-8") as f:
                cfg = json.load(f)
            self.assertEqual(cfg["stt"]["api_key"], "gsk_ab")
            self.assertEqual(cfg["llm"]["api_key"], "xai_12")
            self.assertEqual(cfg["grok_bot"]["webhook_url"], "https://example.com/hook")
            self.assertEqual(cfg["grok_bot"]["webhook_secret"], "secret")

            with open(os.path.join(target, "etc", "wpa_supplicant.conf"), "r", encoding="utf-8") as f:
                wpa = f.read()
            self.assertNotIn("network={", wpa)

    def test_s50pulseaudio_and_s60pingente_exit_codes_and_guards(self):
        init_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d")
        for name in ("S50pulseaudio", "S60pingente"):
            path = os.path.join(init_dir, name)
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")

        with open(os.path.join(init_dir, "S50pulseaudio"), "r", encoding="utf-8") as f:
            s50 = f.read()
        self.assertIn('|| { rm -f "$PIDFILE"; echo FAIL; exit 1; }', s50)
        self.assertIn("if [ -x /usr/bin/pulseaudio ]; then", s50)

        with open(os.path.join(init_dir, "S60pingente"), "r", encoding="utf-8") as f:
            s60 = f.read()
        self.assertIn('|| { rm -f "$PIDFILE"; echo FAIL; exit 1; }', s60)
        self.assertIn("if command -v pkill >/dev/null 2>&1; then", s60)


class TestCiclo127CiWorkflowAndConfigExample(unittest.TestCase):
    def test_ci_workflow_root_password_sanitization_and_download_timeouts(self):
        wf_path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "build.yml")
        with open(wf_path, "r", encoding="utf-8") as f:
            yml = f.read()
        self.assertIn('replace("\\r", "").replace("\\n", "")', yml)
        self.assertIn("re.subn(", yml)
        self.assertIn("if count != 1:", yml)
        self.assertIn("with urllib.request.urlopen(", yml)
        self.assertIn("timeout=30", yml)
        self.assertIn("--connect-timeout", yml)
        self.assertIn("--max-time", yml)
        self.assertIn("python3 -W error::ResourceWarning -m unittest discover -s tests -v", yml)

    def test_config_example_json_schema_and_timezone(self):
        cfg_path = os.path.join(os.path.dirname(__file__), "..", "app", "config.example.json")
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        for key in ("stt", "llm", "vision", "offline", "grok_bot", "screen", "health", "web_setup", "memory_path", "timezone"):
            self.assertIn(key, cfg)
        self.assertEqual(cfg["timezone"], "America/Sao_Paulo")


class TestCiclo129SystemAudioBootAndNtp(unittest.TestCase):
    def test_pulse_system_pa_cmdline_and_chrony_conf(self):
        board_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente")

        with open(os.path.join(board_dir, "overlay", "etc", "pulse", "system.pa"), "r", encoding="utf-8") as f:
            pa = f.read()
        self.assertIn("load-module module-bluetooth-policy auto_switch=2", pa)
        self.assertIn("load-module module-rescue-streams", pa)
        self.assertIn("load-module module-suspend-on-idle timeout=15", pa)

        with open(os.path.join(board_dir, "cmdline.txt"), "r", encoding="utf-8") as f:
            cmd = f.read().strip()
        self.assertEqual(len(cmd.splitlines()), 1)
        self.assertIn("fsck.repair=yes", cmd)
        self.assertIn("rootwait", cmd)

        with open(os.path.join(board_dir, "overlay", "etc", "chrony.conf"), "r", encoding="utf-8") as f:
            ch = f.read()
        self.assertIn("pool br.pool.ntp.org iburst maxsources 2", ch)
        self.assertIn("pool pool.ntp.org iburst maxsources 4", ch)
        self.assertIn("driftfile /var/lib/chrony/drift", ch)
        self.assertIn("noclientlog", ch)


class TestCiclo131BootWatchdogAndSysctl(unittest.TestCase):
    def test_config_txt_linux_fragment_and_sysctl_conf(self):
        board_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente")

        with open(os.path.join(board_dir, "config.txt"), "r", encoding="utf-8") as f:
            cfg = f.read()
        for line in ("dtparam=audio=off", "disable_splash=1", "boot_delay=0", "dtparam=watchdog=on"):
            self.assertIn(line, cfg)

        with open(os.path.join(board_dir, "linux.fragment"), "r", encoding="utf-8") as f:
            lf = f.read()
        self.assertIn("CONFIG_WATCHDOG=y", lf)
        self.assertIn("CONFIG_BCM2835_WDT=y", lf)

        with open(os.path.join(board_dir, "overlay", "etc", "sysctl.conf"), "r", encoding="utf-8") as f:
            sc = f.read()
        for line in (
            "vm.swappiness=80",
            "vm.page-cluster=0",
            "vm.vfs_cache_pressure=150",
            "kernel.panic=10",
            "kernel.panic_on_oops=1",
        ):
            self.assertIn(line, sc)


class TestCiclo133BootInitSysctlWatchdog(unittest.TestCase):
    def test_s10sysctl_and_s15watchdog_syntax_permissions_guards_and_commands(self):
        init_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d")

        for name in ("S10sysctl", "S15watchdog"):
            path = os.path.join(init_dir, name)
            self.assertTrue(os.access(path, os.X_OK), f"{name} deve ser executável (755)")
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")

        with open(os.path.join(init_dir, "S10sysctl"), "r", encoding="utf-8") as f:
            s10 = f.read()
        self.assertIn('[ ! -r "$CONF" ]', s10)
        self.assertIn("command -v sysctl >/dev/null 2>&1", s10)
        self.assertIn('sysctl -p "$CONF"', s10)
        self.assertIn("start|restart|reload)", s10)
        self.assertIn("status)", s10)
        self.assertIn("{start|stop|restart|reload|status}", s10)

        with open(os.path.join(init_dir, "S15watchdog"), "r", encoding="utf-8") as f:
            s15 = f.read()
        self.assertIn('[ ! -c "$DEV" ]', s15)
        self.assertIn("command -v watchdog", s15)
        self.assertIn('start-stop-daemon -S -b -m -p "$PIDFILE"', s15)
        self.assertIn('-t 5 -T 15 "$DEV"', s15)
        self.assertIn("-s TERM", s15)
        self.assertIn("status)", s15)
        self.assertIn("{start|stop|restart|status}", s15)


class TestCiclo135Esp32TaskWatchdog(unittest.TestCase):
    def test_esp32_firmware_configures_and_feeds_task_watchdog(self):
        ino_path = os.path.join(
            os.path.dirname(__file__), "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()

        self.assertIn("#include <esp_task_wdt.h>", ino)
        self.assertIn("WDT_TIMEOUT_S", ino)
        self.assertIn("#if defined(ESP_IDF_VERSION_MAJOR) && ESP_IDF_VERSION_MAJOR >= 5", ino)
        self.assertIn("esp_task_wdt_config_t", ino)
        self.assertIn("esp_task_wdt_reconfigure", ino)
        self.assertIn("esp_task_wdt_init(WDT_TIMEOUT_S, true)", ino)
        self.assertIn("esp_task_wdt_add(NULL)", ino)

        setup_idx = ino.index("void setup()")
        init_wdt_idx = ino.index("initTaskWatchdog();", setup_idx)
        fail_idx = ino.index('errorReply("display_init_failed");', setup_idx)
        self.assertLess(init_wdt_idx, fail_idx)

        loop_idx = ino.index("void loop()")
        reset_idx = ino.index("esp_task_wdt_reset();", loop_idx)
        poll_idx = ino.index("pollSerial();", loop_idx)
        self.assertLess(reset_idx, poll_idx)


class TestCiclo137BuildrootTimezoneData(unittest.TestCase):
    def test_defconfig_enables_tz_info_and_matches_config_example_timezone(self):
        repo_root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(repo_root, "configs", "pingente_defconfig"), "r", encoding="utf-8") as f:
            defcfg_lines = [ln.strip() for ln in f.read().splitlines() if ln.strip() and not ln.strip().startswith("#")]
        with open(os.path.join(repo_root, "app", "config.example.json"), "r", encoding="utf-8") as f:
            cfg = json.load(f)

        tz = cfg["timezone"]
        self.assertEqual(defcfg_lines.count("BR2_TARGET_TZ_INFO=y"), 1)
        self.assertEqual(defcfg_lines.count('BR2_TARGET_TZ_ZONELIST="default"'), 1)
        self.assertEqual(defcfg_lines.count(f'BR2_TARGET_LOCALTIME="{tz}"'), 1)
        self.assertEqual(sum(1 for ln in defcfg_lines if ln.startswith("BR2_TARGET_LOCALTIME=")), 1)


class TestCiclo139WatchdogOomProtection(unittest.TestCase):
    def test_s15watchdog_protects_daemon_with_oom_score_adj_minus_1000(self):
        s15_path = os.path.join(
            os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d", "S15watchdog"
        )
        chk = subprocess.run(["sh", "-n", s15_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)

        with open(s15_path, "r", encoding="utf-8") as f:
            s15 = f.read()
        self.assertIn('echo -1000 > "/proc/$PID/oom_score_adj"', s15)
        self.assertIn('[ -w "/proc/$PID/oom_score_adj" ]', s15)
        self.assertIn("stop)", s15)
        self.assertIn("status)", s15)


class TestCiclo141OomHierarchyServices(unittest.TestCase):
    def test_s60pingente_and_s50pulseaudio_oom_protection(self):
        init_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d")

        for name, score in (("S60pingente", "-300"), ("S50pulseaudio", "-200")):
            path = os.path.join(init_dir, name)
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            self.assertIn(f'echo {score} > "/proc/$PID/oom_score_adj"', src)
            self.assertIn('[ -w "/proc/$PID/oom_score_adj" ]', src)
            self.assertIn("stop)", src)
            self.assertIn("status)", src)


class TestCiclo143LlamaAndSwapStopHardening(unittest.TestCase):
    def test_s55llama_pid_guard_fail_exit_and_s20swap_graceful_stop(self):
        init_dir = os.path.join(os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d")

        for name in ("S55llama", "S20swap"):
            path = os.path.join(init_dir, name)
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")

        with open(os.path.join(init_dir, "S55llama"), "r", encoding="utf-8") as f:
            s55 = f.read()
        self.assertIn("''|*[!0-9]*) ;;", s55)
        self.assertIn('echo 500 > "/proc/$PID/oom_score_adj"', s55)
        self.assertIn('rm -f "$PIDFILE"\n      echo FAIL\n      exit 1', s55)

        with open(os.path.join(init_dir, "S20swap"), "r", encoding="utf-8") as f:
            s20 = f.read()
        self.assertIn("for _ in 1 2 3 4 5; do", s20)
        self.assertIn('kill -0 "$PID" 2>/dev/null || break', s20)
        self.assertIn('kill -9 "$PID" 2>/dev/null || true', s20)


class TestCiclo145SupervisorAndInitCleanup(unittest.TestCase):
    def test_run_sh_config_override_bounded_cleanup_and_init_pidfile_cleanup(self):
        repo_root = os.path.join(os.path.dirname(__file__), "..")
        run_path = os.path.join(repo_root, "app", "run.sh")
        chk = subprocess.run(["sh", "-n", run_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with open(run_path, "r", encoding="utf-8") as f:
            run = f.read()
        self.assertIn('PINGENTE_CONFIG="${PINGENTE_CONFIG:-/opt/pingente/config.json}"', run)
        self.assertIn('mkdir -p "$(dirname "$LOGFILE")" "$(dirname "$LAST_TIME")"', run)
        self.assertIn("for _ in 1 2 3; do", run)
        self.assertIn('kill -9 "$MAIN_PID" 2>/dev/null || true', run)

        init_dir = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d")
        for name in ("S15watchdog", "S50pulseaudio", "S60pingente"):
            path = os.path.join(init_dir, name)
            chk = subprocess.run(["sh", "-n", path], capture_output=True, text=True, timeout=5)
            self.assertEqual(chk.returncode, 0, f"{name}: {chk.stderr}")
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            self.assertIn('rm -f "$PIDFILE"', src)
            self.assertTrue(
                'rm -f "$PIDFILE"\n      echo FAIL\n      exit 1' in src
                or 'rm -f "$PIDFILE"; echo FAIL; exit 1' in src,
                f"{name} deve limpar PIDFILE antes de echo FAIL; exit 1",
            )


class TestCiclo147FirmwareAndBootHardening(unittest.TestCase):
    def test_esp32_rollover_safe_timers_and_emergency_sleep_guard(self):
        ino_path = os.path.join(
            os.path.dirname(__file__), "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn("(int32_t)(nowMs - nextShiftMs) >= 0", ino)
        self.assertIn("(int32_t)(nowMs - nextBlinkMs) >= 0", ino)
        self.assertIn("(int32_t)(nowMs - nextGazeMs) >= 0", ino)
        self.assertIn("bool emergencyActive = false;", ino)
        self.assertIn("if (eyes.emergencyActive) return;", ino)

    def test_s10sysctl_error_propagation_and_post_build_webhook_url_validation(self):
        import shutil
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        s10_path = os.path.join(repo_root, "board", "pingente", "overlay", "etc", "init.d", "S10sysctl")
        chk = subprocess.run(["sh", "-n", s10_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with open(s10_path, "r", encoding="utf-8") as f:
            s10 = f.read()
        self.assertIn("echo FAIL", s10)
        self.assertIn("return 1", s10)
        self.assertIn("apply_sysctl || exit 1", s10)

        script = os.path.join(repo_root, "board", "pingente", "post-build.sh")
        with tempfile.TemporaryDirectory() as tmp:
            ext = os.path.join(tmp, "ext")
            target = os.path.join(tmp, "target")
            os.makedirs(os.path.join(ext, "app"), exist_ok=True)
            os.makedirs(target, exist_ok=True)
            shutil.copy(
                os.path.join(repo_root, "app", "config.example.json"),
                os.path.join(ext, "app", "config.example.json"),
            )
            env = os.environ.copy()
            env.update({
                "BR2_EXTERNAL_PINGENTE_PATH": ext,
                "GROK_BOT_WEBHOOK_URL": "ftp://invalid.example/hook",
            })
            res = subprocess.run(["sh", script, target], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("GROK_BOT_WEBHOOK_URL inválido", res.stderr)
            with open(os.path.join(target, "opt", "pingente", "config.json"), "r", encoding="utf-8") as f:
                cfg = json.load(f)
            self.assertEqual(cfg["grok_bot"]["webhook_url"], "")


class TestCiclo149EmergencyTouchAndSwapPidGuard(unittest.TestCase):
    def test_esp32_clears_emergency_on_scr_other_and_preserves_on_tap(self):
        ino_path = os.path.join(
            os.path.dirname(__file__), "..", "firmware", "orbe_screen_bridge", "orbe_screen_bridge.ino"
        )
        with open(ino_path, "r", encoding="utf-8") as f:
            ino = f.read()
        self.assertIn("if (!eyes.emergencyActive) {", ino)
        self.assertIn("eyes.emergencyActive = false;\n  currentScreen = SCR_OTHER;", ino)

    def test_s20swap_validates_proc_cmdline_and_syntax(self):
        s20_path = os.path.join(
            os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d", "S20swap"
        )
        chk = subprocess.run(["sh", "-n", s20_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with open(s20_path, "r", encoding="utf-8") as f:
            s20 = f.read()
        self.assertIn('/proc/$PID/cmdline', s20)
        self.assertIn("S20swap|swapfile", s20)


class TestCiclo151WifiPidGuardAndRunShCleanup(unittest.TestCase):
    def test_s45wifi_pid_reuse_guards_and_syntax(self):
        s45_path = os.path.join(
            os.path.dirname(__file__), "..", "board", "pingente", "overlay", "etc", "init.d", "S45wifi"
        )
        chk = subprocess.run(["sh", "-n", s45_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with open(s45_path, "r", encoding="utf-8") as f:
            s45 = f.read()
        self.assertIn('is_running "$INIT_PID" "S45wifi"', s45)
        self.assertIn('stop_pidfile "$INIT_PID" "S45wifi"', s45)
        self.assertIn('if is_running "$1" "$2"; then', s45)
        self.assertIn('"$MY_PID"', s45)

    def test_run_sh_cleanup_bounds_bt_and_time_wait_with_kill9(self):
        run_path = os.path.join(os.path.dirname(__file__), "..", "app", "run.sh")
        chk = subprocess.run(["sh", "-n", run_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with open(run_path, "r", encoding="utf-8") as f:
            run = f.read()
        self.assertIn('kill -TERM "$BT_PID" "$TIME_PID"', run)
        self.assertIn('kill -9 "$BT_PID"', run)
        self.assertIn('kill -9 "$TIME_PID"', run)


class TestCiclo153BtInterruptibleAndWebhookUrlParse(unittest.TestCase):
    def test_bt_sh_watch_interrupts_connect_once_quickly_and_cleans_lock(self):
        import time as _time
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        bt_path = os.path.join(repo_root, "app", "bt.sh")
        chk = subprocess.run(["sh", "-n", bt_path], capture_output=True, text=True, timeout=5)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = os.path.join(tmp, "bin")
            os.makedirs(fake_bin, exist_ok=True)
            fake_bt = os.path.join(fake_bin, "bluetoothctl")
            with open(fake_bt, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\nexec sleep 30\n")
            os.chmod(fake_bt, 0o755)
            cfg = os.path.join(tmp, "config.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({"bt_mac": "AA:BB:CC:DD:EE:FF"}, f)
            lock = os.path.join(tmp, "bt.lock")
            env = os.environ.copy()
            env.update({
                "PATH": fake_bin + ":" + env.get("PATH", ""),
                "PINGENTE_CONFIG": cfg,
                "PINGENTE_BT_LOCK": lock,
            })
            proc = subprocess.Popen(["sh", bt_path, "--watch"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = _time.monotonic() + 3.0
                while not os.path.exists(lock) and _time.monotonic() < deadline:
                    _time.sleep(0.05)
                self.assertTrue(os.path.exists(lock))
                _time.sleep(0.15)
                t0 = _time.monotonic()
                proc.terminate()
                proc.wait(timeout=2.0)
                self.assertLess(_time.monotonic() - t0, 2.0)
                self.assertFalse(os.path.exists(lock))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2.0)

    def test_post_build_rejects_webhook_url_without_host(self):
        import shutil
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        script = os.path.join(repo_root, "board", "pingente", "post-build.sh")
        for bad_url in ("https://", "http:///"):
            with tempfile.TemporaryDirectory() as tmp:
                ext = os.path.join(tmp, "ext")
                target = os.path.join(tmp, "target")
                os.makedirs(os.path.join(ext, "app"), exist_ok=True)
                os.makedirs(target, exist_ok=True)
                shutil.copy(
                    os.path.join(repo_root, "app", "config.example.json"),
                    os.path.join(ext, "app", "config.example.json"),
                )
                env = os.environ.copy()
                env.update({
                    "BR2_EXTERNAL_PINGENTE_PATH": ext,
                    "GROK_BOT_WEBHOOK_URL": bad_url,
                })
                res = subprocess.run(["sh", script, target], env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("GROK_BOT_WEBHOOK_URL inválido", res.stderr)
                with open(os.path.join(target, "opt", "pingente", "config.json"), "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                self.assertEqual(cfg["grok_bot"]["webhook_url"], "")


class TestCiclo155WebSetupUrlAndSecretValidation(unittest.TestCase):
    def test_api_config_rejects_malformed_webhook_url_and_control_char_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            cfg = {"modo": "auto", "grok_bot": {"webhook_url": "https://ok.example/hook", "webhook_secret": "s1"}}
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f)
            srv = web_setup.create_server(cfg, cfg_path=cfg_path, host="127.0.0.1", port=0)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                port = srv.server_address[1]
                base = f"http://127.0.0.1:{port}/api/config"
                for bad_url in ("https://", "http:///", "https://ok.example/a b", "https://ok.example/a\nb"):
                    req = urllib.request.Request(
                        base,
                        data=json.dumps({"webhook_url": bad_url}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req, timeout=3)
                    self.assertEqual(ctx.exception.code, 400)
                    err = json.loads(ctx.exception.read().decode("utf-8"))
                    self.assertEqual(err.get("error"), "invalid_webhook_url")
                    ctx.exception.close()

                for field in ("xai_api_key", "groq_api_key", "webhook_secret"):
                    req = urllib.request.Request(
                        base,
                        data=json.dumps({field: "abc\r\ndef"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req, timeout=3)
                    self.assertEqual(ctx.exception.code, 400)
                    err = json.loads(ctx.exception.read().decode("utf-8"))
                    self.assertEqual(err.get("error"), "invalid_secret")
                    ctx.exception.close()

                with open(cfg_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertEqual(saved["grok_bot"]["webhook_url"], "https://ok.example/hook")
                self.assertEqual(saved["grok_bot"]["webhook_secret"], "s1")
            finally:
                srv.shutdown()
                srv.server_close()


class TestSimulatorMode(unittest.TestCase):
    def test_is_simulator_mode_flags_and_env(self):
        import sim
        self.assertTrue(sim.is_simulator_mode(argv=["--sim"], env={}))
        self.assertTrue(sim.is_simulator_mode(argv=[], env={"ORBE_SIM": "1"}))
        self.assertFalse(sim.is_simulator_mode(argv=["--no-sim"], env={}))
        self.assertFalse(sim.is_simulator_mode(argv=[], env={"ORBE_SIM": "0"}))

    def test_sim_screen_commands_events_and_emergency_guard(self):
        import sim
        sc = sim.SimScreen({})
        res = sc.set_state("thinking")
        self.assertTrue(res.get("ok"))
        self.assertEqual(sc.last_state, "thinking")
        sc.emit_emergency()
        ev = sc.poll_event(timeout=0.1)
        self.assertEqual(ev, {"event": "emergency", "gpio": 18})
        self.assertTrue(sc.fallback.emergency_active)
        sc.emit_touch("tap")
        ev2 = sc.poll_event(timeout=0.1)
        self.assertEqual(ev2, {"event": "touch", "action": "tap"})
        self.assertEqual(sc.last_state, "emergency")
        sc.send("text", {"title": "OK", "text": "Teste"})
        self.assertFalse(sc.fallback.emergency_active)
        self.assertIn("Teste", sc.overlay_text)

    def test_imports_succeed_without_termios_on_windows(self):
        app_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
        code = (
            "import sys; sys.modules['termios'] = None; "
            f"sys.path.insert(0, {app_dir!r}); "
            "import screen_serial, sim, main; "
            "assert screen_serial.termios is None; "
            "assert screen_serial.ScreenSerial({})._open() is False"
        )
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_natural_xai_tts_for_physical_and_simulator(self):
        import core
        import sim

        fake_wav = b"RIFF" + (b"\x00" * 64)
        captured = {}

        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self):
                return fake_wav

        def _fake_urlopen(req, timeout=25):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["ua"] = req.get_header("User-agent")
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeResp()

        cfg = {"xai_api_key": "xai-test-key", "xai_tts_voice": "eve", "xai_tts_language": "pt-BR"}
        with unittest.mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            wav_path = core.synthesize_xai_tts("Olá mundo!", cfg, codec="wav")
            self.assertIsNotNone(wav_path)
            self.assertTrue(wav_path.endswith(".wav"))
            self.assertTrue(os.path.exists(wav_path))
            os.remove(wav_path)

        self.assertEqual(captured["url"], "https://api.x.ai/v1/tts")
        self.assertEqual(captured["auth"], "Bearer xai-test-key")
        self.assertEqual(captured["ua"], "Orbe-OS/1.0")
        self.assertEqual(captured["body"]["voice_id"], "eve")
        self.assertEqual(captured["body"]["language"], "pt-BR")
        self.assertEqual(captured["body"]["output_format"]["codec"], "wav")

        # SimVoice usa synthesize_xai_tts quando online e toca o WAV
        played = []
        sv = sim.SimVoice(cfg=cfg)
        with unittest.mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen), \
             unittest.mock.patch.object(sv, "_play_wav", side_effect=lambda p: (played.append(p), os.remove(p), True)[2]):
            sv.say("Teste de voz natural")
            sv.wait()
        self.assertEqual(len(played), 1)

        # Offline no SimVoice: tenta Piper antes de System.Speech
        played_off = []
        with unittest.mock.patch.object(sv, "_piper_offline", return_value="/tmp/fake_piper.wav") as mock_piper, \
             unittest.mock.patch.object(sv, "_play_wav", side_effect=lambda p: (played_off.append(p), True)[1]):
            sv.say("Teste offline piper", offline=True)
            sv.wait()
        mock_piper.assert_called_once()
        self.assertEqual(played_off, ["/tmp/fake_piper.wav"])

    def test_default_cfg_path_falls_back_to_local_app_config(self):
        import core
        expected_local = os.path.join(os.path.dirname(os.path.abspath(core.__file__)), "config.json")
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PINGENTE_CONFIG", None)
            with unittest.mock.patch("os.path.exists", return_value=False):
                self.assertEqual(core._default_cfg_path(), expected_local)
            with unittest.mock.patch("os.path.exists", side_effect=lambda p: p == "/opt/pingente/config.json"):
                self.assertEqual(core._default_cfg_path(), "/opt/pingente/config.json")
        with unittest.mock.patch.dict(os.environ, {"PINGENTE_CONFIG": "/custom/cfg.json"}):
            self.assertEqual(core._default_cfg_path(), "/custom/cfg.json")

    def test_sim_cpp_native_files_present(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        for rel in ("sim/orbe_eyes_native.cpp", "sim/build_windows.bat", "sim/build_linux.sh"):
            self.assertTrue(os.path.isfile(os.path.join(repo_root, rel)), rel)



class TestMemoriaEpisodica(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "ep.db")
        self.ctx = __import__('types').SimpleNamespace(
            cfg={"memoria_episodica_db": self.db_path},
            state={"perfil_hardware": "dock", "modo_operacional": "foco"},
        )
        from modules import memoria_episodica
        self.tools = {t["name"]: t["run"] for t in memoria_episodica.register(self.ctx)}

    def tearDown(self):
        self.tmp.cleanup()

    def test_registrar_e_buscar_episodio(self):
        res = self.tools["registrar_episodio"](
            titulo="Prova de Física",
            conteudo="Revisar leis de Newton e cinemática",
            categoria="prova",
            tags="escola fisica",
            prioridade="alta",
        )
        self.assertIn("Episódio #1 salvo", res)
        busca = self.tools["buscar_memoria_episodica"](consulta="Newton cinemática")
        self.assertIn("Prova de Física", busca)

    def test_lembrete_proativo_respeita_modo_foco(self):
        self.tools["registrar_episodio"](
            titulo="Lembrete casual",
            conteudo="Ver vídeo depois",
            categoria="geral",
            lembrar_em="2026-01-01T10:00:00+00:00",
            prioridade="baixa",
        )
        self.tools["registrar_episodio"](
            titulo="Prova de Matemática",
            conteudo="Trazer régua e calculadora",
            categoria="prova",
            lembrar_em="2026-01-01T10:00:00+00:00",
            prioridade="alta",
        )
        out = self.tools["verificar_lembretes_proativos"](agora_epoch=1800000000)
        self.assertIn("Prova de Matemática", out)
        self.assertNotIn("Lembrete casual", out)
        # Já notificado não repete
        out2 = self.tools["verificar_lembretes_proativos"](agora_epoch=1800000000)
        self.assertIn("Sem lembretes proativos pendentes", out2)


class TestOrbeVivo(unittest.TestCase):
    def test_detector_imu_gestos_e_modo_seguro(self):
        from modules.orbe_vivo import DetectorIMUGestos
        det = DetectorIMUGestos()
        # Leitura inválida (NaN) -> modo seguro
        inval = det.processar_amostra(float("nan"), 0, 1, 0, 0, 0, ts=1.0)
        self.assertFalse(inval["ok"])
        self.assertEqual(inval["erro"], "imu_leitura_invalida")

        # Double tap na carcaça
        r1 = det.processar_amostra(2.5, 0, 0, 0, 0, 0, ts=2.0)
        self.assertIsNone(r1["gesto"])
        r2 = det.processar_amostra(2.6, 0, 0, 0, 0, 0, ts=2.2)
        self.assertEqual(r2["gesto"], "double_tap")
        self.assertEqual(r2["acao"], "silenciar_audio")

        # Giro de pulso após cooldown
        r3 = det.processar_amostra(0, 0, 1.0, 260.0, 0, 0, ts=3.5)
        self.assertEqual(r3["gesto"], "wrist_flick")
        self.assertEqual(r3["acao"], "gravar_nota_rapida")

        # Repouso na mesa (3 ticks) -> modo foco
        for i in range(3):
            rr = det.processar_amostra(0, 0, 1.0, 0, 0, 0, ts=5.0 + i * 0.2)
        self.assertEqual(rr["gesto"], "dock_rest")
        self.assertEqual(rr["modo"], "foco")

        # Levantar da mesa -> modo conversa
        rp = det.processar_amostra(0.3, 0.2, 1.1, 60.0, 0, 0, ts=6.0)
        self.assertEqual(rp["gesto"], "pick_up")
        self.assertEqual(rp["modo"], "conversa")

    def test_expressao_olhos_audio(self):
        from modules.orbe_vivo import calcular_expressao_audio
        f = calcular_expressao_audio(0.6, direcao_som_graus=45.0, estado="calmo", t_s=1.0)
        self.assertEqual(f["cor"], "#FFFFFF")
        self.assertEqual(f["expressao"], "falando")
        self.assertGreater(f["olhar_x_px"], 0)
        self.assertFalse(f["piscando"])

        pisc = calcular_expressao_audio(0.0, direcao_som_graus=0.0, estado="calmo", t_s=3.7)
        self.assertTrue(pisc["piscando"])
        self.assertAlmostEqual(pisc["abertura"], 0.08)


class TestPluginsHotSwap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = __import__('types').SimpleNamespace(cfg={"plugins_dir": self.tmp.name}, state={})
        from modules import plugins_hotswap
        self.tools = {t["name"]: t["run"] for t in plugins_hotswap.register(self.ctx)}

    def tearDown(self):
        self.tmp.cleanup()

    def test_sandbox_bloqueia_import_proibido(self):
        malicioso = os.path.join(self.tmp.name, "bad_skill.py")
        with open(malicioso, "w", encoding="utf-8") as fh:
            fh.write("import subprocess\ndef run(args): return 'nope'\n")
        res = self.tools["carregar_plugin"](nome="bad_skill")
        self.assertIn("bloqueado pela sandbox", res)

    def test_carregar_executar_e_descarregar_plugin_seguro(self):
        seguro = os.path.join(self.tmp.name, "saudacao.py")
        with open(seguro, "w", encoding="utf-8") as fh:
            fh.write(
                "DESCRIPTION = 'Saudação simples'\n"
                "PERMISSIONS = ['comunicacao']\n"
                "def run(args):\n"
                "    return f\"Oi, {args.get('nome', 'Orbe')}!\"\n"
            )
        r_load = self.tools["carregar_plugin"](nome="saudacao")
        self.assertIn("carregado", r_load)
        # Sem confirmação deve bloquear permissão sensível
        r_block = self.tools["executar_plugin"](nome="saudacao", args={"nome": "Hero"}, confirmado=False)
        self.assertIn("confirmação obrigatória", r_block)
        # Com confirmação executa
        r_ok = self.tools["executar_plugin"](nome="saudacao", args={"nome": "Hero"}, confirmado=True)
        self.assertEqual(r_ok, "Oi, Hero!")
        # Descarregar
        r_unload = self.tools["descarregar_plugin"](nome="saudacao")
        self.assertIn("descarregado", r_unload)




class TestTermicoNTC(unittest.TestCase):
    def test_25c_meio_divisor_e_mediana(self):
        from modules.termico_ntc import MonitorTermicoNTC
        m = MonitorTermicoNTC()
        # Pico espúrio (3.29 V) filtrado pela mediana de 3 amostras
        r = m.avaliar_amostras_tensao([1.65, 3.29, 1.65])
        self.assertEqual(r.estado, "ok")
        self.assertAlmostEqual(r.temperatura_c, 25.0, delta=0.2)

    def test_corte_quente_frio_e_histerese(self):
        from modules.termico_ntc import MonitorTermicoNTC
        m = MonitorTermicoNTC()
        # >= 42 C (V = 1.00 V) -> corta carga
        self.assertTrue(m.avaliar_tensao(1.00).cortar_carga)
        # ~37 C (V = 1.25 V) -> mantem cortado ate baixar de 36 C
        self.assertTrue(m.avaliar_tensao(1.25).cortar_carga)
        # 25 C -> libera
        self.assertFalse(m.avaliar_tensao(1.65).cortar_carga)
        # <= 0 C (V = 2.60 V) -> corta carga no frio
        self.assertTrue(m.avaliar_tensao(2.60).cortar_carga)

    def test_failsafe_sensor_aberto_e_curto(self):
        from modules.termico_ntc import MonitorTermicoNTC
        m = MonitorTermicoNTC()
        self.assertTrue(m.avaliar_tensao(3.20).cortar_carga)
        self.assertEqual(m.ultima_leitura.estado, "falha_sensor")
        self.assertTrue(m.avaliar_tensao(0.10).cortar_carga)
        self.assertEqual(m.ultima_leitura.estado, "falha_sensor")

if __name__ == "__main__":
    unittest.main()


class TestComunicacaoGrokBot(unittest.TestCase):
    def _make_ctx(self, webhook_url="https://bot.example/hook", secret="sec123"):
        from types import SimpleNamespace
        events = []
        cfg = {
            "grok_bot": {"webhook_url": webhook_url, "webhook_secret": secret, "timeout": 10},
            "offline": {"piper_exe": "/nao/existe", "piper_model": "/nao/existe.onnx"},
        }
        return SimpleNamespace(cfg=cfg, screen=lambda s, d=None: events.append((s, d))), events

    def test_telefonar_requires_confirmation_and_valid_e164(self):
        from modules import comunicacao
        ctx, _ = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in comunicacao.register(ctx)}
        self.assertIn("E.164", funcs["telefonar_com_piper"]("11999999999", "Oi"))
        with unittest.mock.patch("requests.post") as mock_post:
            res = funcs["telefonar_com_piper"]("+5511999999999", "Confirmar estoque")
            self.assertIn("Confirmação necessária", res)
            mock_post.assert_not_called()

    def test_telefonar_dispatches_with_piper_when_confirmed(self):
        from modules import comunicacao
        ctx, events = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in comunicacao.register(ctx)}
        fake_resp = unittest.mock.MagicMock(status_code=200)
        fake_resp.__enter__.return_value = fake_resp
        with unittest.mock.patch("requests.post", return_value=fake_resp) as mock_post:
            res = funcs["telefonar_com_piper"]("+5511999999999", "Cotar peças", usar_piper=True, confirmado=True)
            self.assertIn("enviada ao Grok Bot", res)
            mock_post.assert_called_once()
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["json"]["action"], "phone_call")
            self.assertEqual(kwargs["json"]["voice_engine"], "piper")
            self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(events, [("status", {"texto": "Ligando +5511999999999"})])

    def test_entrar_chamada_video_validates_host_and_requires_confirmation(self):
        from modules import comunicacao
        ctx, events = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in comunicacao.register(ctx)}
        self.assertIn("inválida", funcs["entrar_chamada_video"]("http://meet.google.com/abc"))
        self.assertIn("inválida", funcs["entrar_chamada_video"]("https://evil.example/room"))
        with unittest.mock.patch("requests.post") as mock_post:
            res = funcs["entrar_chamada_video"]("https://meet.google.com/abc-defg-hij")
            self.assertIn("Confirmação necessária", res)
            mock_post.assert_not_called()
        fake_resp = unittest.mock.MagicMock(status_code=200)
        fake_resp.__enter__.return_value = fake_resp
        with unittest.mock.patch("requests.post", return_value=fake_resp) as mock_post:
            res = funcs["entrar_chamada_video"]("https://meet.google.com/abc-defg-hij", instrucoes="Anotar pauta", confirmado=True)
            self.assertIn("solicitada via Grok Bot", res)
            _, kwargs = mock_post.call_args
            self.assertEqual(kwargs["json"]["action"], "join_meeting")
            self.assertEqual(kwargs["json"]["url"], "https://meet.google.com/abc-defg-hij")
        self.assertEqual(events, [("status", {"texto": "Em chamada de vídeo"})])

    def test_acao_grok_bot_email_gate_and_dispatch(self):
        from modules import comunicacao
        ctx, _ = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in comunicacao.register(ctx)}
        self.assertIn("Ação inválida", funcs["acao_grok_bot"]("apagar_tudo", "x"))
        with unittest.mock.patch("requests.post") as mock_post:
            res = funcs["acao_grok_bot"]("email", "Enviar orçamento")
            self.assertIn("Confirmação necessária", res)
            mock_post.assert_not_called()
        fake_resp = unittest.mock.MagicMock(status_code=200)
        fake_resp.__enter__.return_value = fake_resp
        with unittest.mock.patch("requests.post", return_value=fake_resp) as mock_post:
            res = funcs["acao_grok_bot"]("rotina", "Checar estoque às 10h")
            self.assertIn("sucesso", res)
            mock_post.assert_called_once()


class TestPerfisVariacoes(unittest.TestCase):
    def _make_ctx(self, cfg=None):
        return SimpleNamespace(
            cfg=cfg if cfg is not None else {"perfil_hardware": "pingente"},
            state={"modo": "normal", "materia": ""},
        )

    def test_perfil_relogio_limites_pele_e_bateria(self):
        from modules import perfis
        ctx = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in perfis.register(ctx)}
        res = funcs["definir_perfil_orbe"]("relógio")
        self.assertIn("Orbe Relógio", res)
        self.assertEqual(ctx.state["perfil_hardware"], "relogio")
        self.assertEqual(ctx.state["modo"], "relogio")
        self.assertEqual(ctx.state["perfil_config"]["plataforma"], "esp32_s3_sku31261")
        self.assertLessEqual(ctx.state["perfil_config"]["temp_max_c"], 38.0)
        self.assertLessEqual(ctx.state["perfil_config"]["carga_max_ma"], 300)
        self.assertTrue(ctx.state["perfil_config"]["wake_por_gesto"])
        self.assertEqual(ctx.state["perfil_config"]["olhos_cor"], "#FFFFFF")

    def test_perfil_dock_ativa_modo_estudo_e_tela_always_on(self):
        from modules import perfis
        ctx = self._make_ctx()
        funcs = {t["name"]: t["run"] for t in perfis.register(ctx)}
        res = funcs["definir_perfil_orbe"]("dock", materia="Física\nModerna")
        self.assertIn("Orbe Dock de Mesa", res)
        self.assertIn("sempre ligada", res)
        self.assertEqual(ctx.state["perfil_hardware"], "dock")
        self.assertEqual(ctx.state["modo"], "estudo")
        self.assertEqual(ctx.state["materia"], "Física Moderna")
        self.assertEqual(ctx.state["perfil_config"]["timeout_tela_s"], 0)

    def test_perfil_invalido_e_obter_padrao(self):
        from modules import perfis
        ctx = self._make_ctx(cfg={"perfil_hardware": "clip"})
        funcs = {t["name"]: t["run"] for t in perfis.register(ctx)}
        self.assertIn("Perfil inválido", funcs["definir_perfil_orbe"]("submarino"))
        atual = funcs["obter_perfil_orbe"]()
        self.assertIn("Orbe Clip", atual)
        self.assertIn("1000 mA", atual)
