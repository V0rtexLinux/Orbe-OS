
import asyncio
import base64
import io
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, WSMsgType, web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orbe_bridge as ob

# Valores fictícios, usados somente nos servidores locais de teste.
DEVICE, OTHER, MCP, HOOK = "d" * 40, "o" * 40, "m" * 40, "h" * 40


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.webhooks = asyncio.Queue()
        self.api_calls = []
        self.webhook_status = 200
        fake = web.Application()
        fake.router.add_post("/webhook", self.webhook)
        fake.router.add_post("/v1/stt", self.stt)
        fake.router.add_post("/v1/tts", self.tts)
        self.fake = TestServer(fake)
        await self.fake.start_server()
        base = str(self.fake.make_url("/")).rstrip("/")
        self.cfg = ob.Config(devices={"orbe": DEVICE, "outro": OTHER},
                             webhook_url=base + "/webhook", webhook_secret=HOOK,
                             mcp_secret=MCP, xai_key="fake-xai-key",
                             xai_base=base + "/v1", servos=True)
        self.cfg.validate(allow_local_http=True)
        self.bridge = ob.Bridge(self.cfg)
        self.server = TestServer(self.bridge.app())
        await self.server.start_server()
        self.client = ClientSession()
        self.sockets = []

    async def asyncTearDown(self):
        for ws in self.sockets:
            await ws.close()
        await self.client.close()
        await self.server.close()
        await self.fake.close()

    async def webhook(self, request):
        await self.webhooks.put((request.headers.get("Authorization"), await request.json()))
        return web.json_response({"started": True}, status=self.webhook_status)

    async def stt(self, request):
        reader = await request.multipart()
        fields = []
        while part := await reader.next():
            data = await part.read()
            fields.append((part.name, bytes(data)))
        self.api_calls.append(("stt", request.headers.get("Authorization"), fields))
        return web.json_response({"text": "Olá, Orbe. Que horas são?", "language": "pt-BR"})

    async def tts(self, request):
        self.api_calls.append(("tts", request.headers.get("Authorization"), await request.json()))
        return web.Response(body=b"\x01\x02" * 1600, content_type="audio/pcm")

    async def device(self, name="orbe", token=DEVICE, servos=True):
        ws = await self.client.ws_connect(
            self.server.make_url("/device"),
            headers={"Authorization": "Bearer " + token, "X-Orbe-Device": name})
        self.sockets.append(ws)
        await ws.send_json({"type": "hello", "device_id": name, "servos": servos})
        self.assertEqual((await self.receive(ws))["type"], "welcome")
        return ws

    async def receive(self, ws):
        msg = await ws.receive(timeout=3)
        if msg.type == WSMsgType.BINARY:
            return msg.data
        if msg.type == WSMsgType.TEXT:
            return json.loads(msg.data)
        self.fail(f"WebSocket encerrado: {msg.type}")

    async def until(self, ws, kind, **match):
        for _ in range(100):
            m = await self.receive(ws)
            if isinstance(m, dict) and m.get("type") == kind and all(m.get(k) == v for k, v in match.items()):
                return m
        self.fail("Mensagem não recebida: " + kind)

    async def rpc(self, method, params=None, token=MCP):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        async with self.client.post(self.server.make_url("/mcp"), json=body,
                                    headers={"Authorization": "Bearer " + token}) as r:
            return r.status, await r.json()

    async def tool(self, name, **args):
        status, data = await self.rpc("tools/call", {"name": name, "arguments": args})
        self.assertEqual(status, 200)
        return data["result"]

    async def speak(self, ws):
        await ws.send_json({"type": "listen.start"})
        await ws.send_bytes(b"\x10\x00" * 4000)
        await ws.send_bytes(b"\x10\x00" * 4000)
        await ws.send_json({"type": "listen.end"})

    async def test_end_to_end_speech_webhook_tools_tts(self):
        ws = await self.device()
        status, init = await self.rpc("initialize", {"protocolVersion": "2025-06-18",
                                      "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
        self.assertEqual(status, 200)
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        async with self.client.post(
            self.server.make_url("/mcp"),
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers={"Authorization": "Bearer " + MCP}) as r:
            self.assertEqual(r.status, 202)

        await self.speak(ws)
        await self.until(ws, "face", state="thinking")
        auth, hook = await asyncio.wait_for(self.webhooks.get(), 3)
        self.assertEqual(auth, "Bearer " + HOOK)
        self.assertEqual(hook["text"], "Olá, Orbe. Que horas são?")
        self.assertEqual((hook["device_id"], hook["language"]), ("orbe", "pt-BR"))

        # Falso Grok Bot: lista as ferramentas e responde ao pedido recebido.
        _, listed = await self.rpc("tools/list")
        self.assertEqual([t["name"] for t in listed["result"]["tools"]],
                         ["orbe_say", "orbe_face", "orbe_status", "orbe_assembly_mode", "orbe_servo"])
        rid = hook["request_id"]
        r = await self.tool("orbe_status", text="Consultando horário", request_id=rid)
        self.assertFalse(r["isError"])
        await self.until(ws, "status", text="Consultando horario")
        self.assertFalse((await self.tool("orbe_face", state="happy", request_id=rid))["isError"])
        await self.until(ws, "face", state="happy")
        r = await self.tool("orbe_say", text="Agora são três horas.", face="waiting", request_id=rid)
        self.assertFalse(r["isError"])

        start = await self.until(ws, "play.start")
        audio = bytearray()
        while True:
            m = await self.receive(ws)
            if isinstance(m, bytes):
                audio.extend(m)
            elif m.get("type") == "play.end":
                self.assertEqual(m["id"], start["id"])
                break
        self.assertEqual(bytes(audio), b"\x01\x02" * 1600)
        await ws.send_json({"type": "played", "id": start["id"]})
        await self.until(ws, "face", state="waiting")

        _, key, fields = self.api_calls[0]
        self.assertEqual(key, "Bearer fake-xai-key")
        self.assertEqual(fields[-1][0], "file")
        with wave.open(io.BytesIO(fields[-1][1]), "rb") as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (16000, 1, 2))
            self.assertEqual(w.readframes(w.getnframes()), b"\x10\x00" * 8000)
        tts = self.api_calls[1][2]
        self.assertEqual(tts["language"], "pt-BR")
        self.assertEqual(tts["output_format"], {"codec": "pcm", "sample_rate": 16000})

    async def test_authentication(self):
        status, _ = await self.rpc("tools/list", token=DEVICE)
        self.assertEqual(status, 401)
        async with self.client.post(self.server.make_url("/mcp"), json={}) as r:
            self.assertEqual(r.status, 401)
        for did, token in (("orbe", MCP), ("desconhecido", DEVICE), ("outro", DEVICE)):
            async with self.client.get(self.server.make_url("/device"),
                                       headers={"Authorization": "Bearer " + token,
                                                "X-Orbe-Device": did}) as r:
                self.assertEqual(r.status, 401)
        async with self.client.get(self.server.make_url("/healthz")) as r:
            self.assertEqual(r.status, 200)

    async def test_routing_cancel_and_emergency(self):
        a = await self.device()
        b = await self.device("outro", OTHER)
        self.assertTrue((await self.tool("orbe_face", state="happy"))["isError"])
        await self.speak(b)
        _, hook = await asyncio.wait_for(self.webhooks.get(), 3)
        self.assertEqual(hook["device_id"], "outro")
        rid = hook["request_id"]
        r = await self.tool("orbe_face", state="happy", request_id=rid, device_id="orbe")
        self.assertTrue(r["isError"])

        await b.send_json({"type": "stop"})
        await self.until(b, "face", state="idle")
        self.assertTrue((await self.tool("orbe_say", text="tarde", request_id=rid))["isError"])

        await a.send_json({"type": "emergency", "active": True})
        await self.until(a, "stop")
        self.assertTrue((await self.tool("orbe_face", state="happy", device_id="orbe"))["isError"])
        await a.send_json({"type": "emergency", "active": False})
        await a.send_json({"type": "ping"})
        await self.until(a, "pong")
        self.assertFalse((await self.tool("orbe_face", state="happy", device_id="orbe"))["isError"])

    async def test_servos(self):
        ws = await self.device()
        task = asyncio.create_task(self.tool("orbe_servo", channel=1, action="angle", angle_deg=90))
        m = await self.until(ws, "servo")
        self.assertEqual(m["angle_deg"], 30)
        await ws.send_json({"type": "servo.result", "id": m["id"], "ok": True})
        self.assertFalse((await task)["isError"])

        self.bridge.devices["orbe"].servos = False
        self.assertTrue((await self.tool("orbe_servo", channel=0))["isError"])
        self.cfg.servos = False
        _, listed = await self.rpc("tools/list")
        self.assertNotIn("orbe_servo", [t["name"] for t in listed["result"]["tools"]])
        self.assertTrue((await self.tool("orbe_servo", channel=0))["isError"])

    async def test_cancelled_and_short_recordings(self):
        ws = await self.device()
        await ws.send_json({"type": "listen.start"})
        await ws.send_bytes(b"\x00\x01" * 4000)
        await ws.send_json({"type": "listen.cancel"})
        await self.until(ws, "face", state="idle")
        await ws.send_json({"type": "listen.start"})
        await ws.send_bytes(b"\x00\x01" * 10)
        await ws.send_json({"type": "listen.end"})
        await self.until(ws, "face", state="idle")
        self.assertTrue(self.webhooks.empty())
        self.assertEqual(self.api_calls, [])

    async def test_webhook_failure(self):
        self.webhook_status = 500
        ws = await self.device()
        await self.speak(ws)
        await self.until(ws, "face", state="error")

    async def test_replacement_connection(self):
        first = await self.device()
        second = await self.device()
        await asyncio.wait_for(first.receive(), 3)
        self.assertFalse((await self.tool("orbe_face", state="curious"))["isError"])
        await self.until(second, "face", state="curious")

    async def test_invalid_tools(self):
        await self.device()
        for name, args in [
            ("orbe_say", {"text": ""}),
            ("orbe_face", {"state": "emergency"}),
            ("orbe_status", {"text": 3}),
            ("orbe_face", {"state": "happy", "extra": 1}),
            ("orbe_servo", {"channel": True}),
            ("orbe_servo", {"channel": 0, "angle_deg": float("nan")}),
        ]:
            self.assertTrue((await self.tool(name, **args))["isError"], (name, args))


class UnitTests(unittest.TestCase):
    def config(self, **kw):
        base = dict(devices={"orbe": DEVICE}, webhook_url="https://example.invalid/hook",
                    webhook_secret=HOOK, mcp_secret=MCP, xai_key="fake")
        base.update(kw)
        return ob.Config(**base)

    def test_config_validation(self):
        self.config().validate()
        for kw in [
            {"webhook_url": "http://example.invalid/hook"},
            {"xai_key": ""},
            {"mcp_secret": ""},
            {"mcp_secret": DEVICE},
            {"devices": {"orbe": "short"}},
            {"speech": "unknown"},
        ]:
            with self.assertRaises(ob.BridgeError):
                self.config(**kw).validate()

    def test_init_and_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / ".env"
            ob.init_env(p)
            v = ob.read_env(p)
            self.assertGreaterEqual(len(v["ORBE_DEVICE_TOKEN"]), 32)
            self.assertNotEqual(v["ORBE_DEVICE_TOKEN"], v["ORBE_MCP_SECRET"])
            self.assertEqual(v["XAI_API_KEY"], "")
            self.assertEqual(v["ORBE_SPEECH"], "groq_piper")
            self.assertEqual(v["GROQ_API_KEY"], "")
            self.assertEqual(v["ORBE_PIPER_VOICE"], "faber-medium")
            with self.assertRaises(ob.BridgeError):
                ob.init_env(p)

    def test_split_text(self):
        text = ("Esta é uma frase de teste. " * 100).strip()
        parts = ob.split_text(text)
        self.assertTrue(all(0 < len(p) <= 700 for p in parts))
        self.assertEqual(" ".join(parts), text)

    def test_tts_base64_response(self):
        async def run():
            s = ob.Speech(self.config(), None)
            async def post(*args, **kwargs):
                data = json.dumps({"audio": base64.b64encode(b"\x01\x00" * 10).decode()})
                return data.encode(), "application/json"
            with patch.object(s, "post", post):
                self.assertEqual(await s.tts("Olá"), b"\x01\x00" * 10)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
