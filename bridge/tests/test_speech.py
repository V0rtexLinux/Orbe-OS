import asyncio
import io
import json
import logging
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orbe_bridge as ob

DEVICE, MCP, HOOK = "d" * 40, "m" * 40, "h" * 40


def pcm16_wav(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


class SpeechUnitTests(unittest.TestCase):
    def config(self, **kw):
        base = dict(devices={"orbe": DEVICE}, webhook_url="https://example.invalid/hook",
                    webhook_secret=HOOK, mcp_secret=MCP, speech="groq_piper",
                    groq_key="fake-groq-key")
        base.update(kw)
        return ob.Config(**base)

    def test_groq_piper_requires_key(self):
        self.config().validate()
        with self.assertRaises(ob.BridgeError):
            self.config(groq_key="").validate()
        self.config(speech="xai", xai_key="fake", groq_key="").validate()
        self.config(speech="mock", groq_key="", xai_key="").validate()

    def test_normalize_piper_voice(self):
        self.assertEqual(ob.normalize_piper_voice("faber-medium"), "pt_BR-faber-medium")
        self.assertEqual(ob.normalize_piper_voice("pt_BR-faber-medium"), "pt_BR-faber-medium")
        with self.assertRaises(ob.BridgeError):
            ob.normalize_piper_voice("../evil")

    def test_resample_pcm16_to_16k(self):
        src = b"\x00\x10" * 22050
        out = ob.resample_pcm16(src, 22050, 16000)
        self.assertEqual(len(out) % 2, 0)
        self.assertEqual(len(out) // 2, 16000)
        same = ob.resample_pcm16(b"\x01\x00" * 8, 16000, 16000)
        self.assertEqual(same, b"\x01\x00" * 8)

    def test_pcm_from_wav_resamples(self):
        wav = pcm16_wav(b"\x00\x20" * 2205, 22050)
        pcm, rate = ob.pcm_from_wav(wav)
        self.assertEqual(rate, 22050)
        self.assertEqual(len(pcm) // 2, 1600)

    def test_missing_piper_package_message(self):
        with patch.dict(sys.modules, {"piper_tts": None, "piper": None}):
            with self.assertRaises(ob.BridgeError) as ctx:
                ob.import_piper_voice()
        self.assertIn("piper-tts", str(ctx.exception))


class GroqPiperSpeechTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.api_calls = []
        self.stt_status = 200
        self.retry_after = "7"
        fake = web.Application()
        fake.router.add_post("/openai/v1/audio/transcriptions", self.stt)
        fake.router.add_post("/webhook", self.webhook)
        self.fake = TestServer(fake)
        await self.fake.start_server()
        self.base = str(self.fake.make_url("/")).rstrip("/")
        self.session = ClientSession()
        self.webhooks = asyncio.Queue()

    async def asyncTearDown(self):
        await self.session.close()
        await self.fake.close()

    async def webhook(self, request):
        await self.webhooks.put(await request.json())
        return web.json_response({"started": True})

    async def stt(self, request):
        reader = await request.multipart()
        fields = []
        while part := await reader.next():
            fields.append((part.name, await part.read()))
        self.api_calls.append((request.headers.get("Authorization"), fields, dict(request.headers)))
        if self.stt_status == 429:
            return web.Response(status=429, headers={"retry-after": self.retry_after},
                                text="rate limited")
        return web.json_response({"text": "Oi, Orbe"})

    def speech(self):
        cfg = ob.Config(devices={"orbe": DEVICE}, webhook_url=self.base + "/webhook",
                        webhook_secret=HOOK, mcp_secret=MCP, speech="groq_piper",
                        groq_key="fake-groq-key", groq_base=self.base + "/openai/v1")
        cfg.validate(allow_local_http=True)
        return ob.Speech(cfg, self.session)

    async def test_groq_stt_uploads_wav_pt(self):
        speech = self.speech()
        text = await speech.stt(b"\x10\x00" * 1600)
        self.assertEqual(text, "Oi, Orbe")
        auth, fields, _ = self.api_calls[0]
        self.assertEqual(auth, "Bearer fake-groq-key")
        data = {name: value for name, value in fields}
        self.assertEqual(data["model"], b"whisper-large-v3-turbo")
        self.assertEqual(data["language"], b"pt")
        with wave.open(io.BytesIO(data["file"]), "rb") as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getsampwidth()), (16000, 1, 2))
            self.assertEqual(w.readframes(w.getnframes()), b"\x10\x00" * 1600)

    async def test_groq_429_logs_retry_after(self):
        self.stt_status = 429
        speech = self.speech()
        with self.assertLogs("orbe-bridge", level="WARNING") as logs:
            with self.assertRaises(ob.BridgeError) as ctx:
                await speech.stt(b"\x10\x00" * 1600)
        self.assertIn("Limite da Groq", str(ctx.exception))
        self.assertTrue(any("retry-after=7" in line for line in logs.output))

    async def test_piper_tts_mocked_and_resampled(self):
        speech = self.speech()
        wav = pcm16_wav(b"\x02\x00" * 2205, 22050)

        class FakeVoice:
            def synthesize_wav(self, text, wav_file):
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(22050)
                wav_file.writeframes(b"\x02\x00" * 2205)

        async def fake_ensure():
            return FakeVoice()

        with patch.object(speech, "ensure_piper", fake_ensure):
            pcm = await speech.tts("Oi, eu sou o Orbe")
        self.assertEqual(len(pcm) % 2, 0)
        self.assertGreater(len(pcm), 1000)
        self.assertEqual(len(pcm) // 2, 1600)

    async def test_prepare_missing_piper_raises_clear_error(self):
        speech = self.speech()
        with patch.object(ob, "import_piper_voice",
                          side_effect=ob.BridgeError("Pacote piper-tts ausente")):
            with self.assertRaises(ob.BridgeError):
                await speech.prepare()

    async def test_download_rejects_bad_checksum(self):
        speech = self.speech()
        payload = b"not-a-model"

        async def handler(request):
            return web.Response(body=payload)

        app = web.Application()
        app.router.add_get("/voice.onnx", handler)
        server = TestServer(app)
        await server.start_server()
        try:
            dest = Path(tempfile.mkdtemp()) / "voice.onnx"
            with self.assertRaises(ob.BridgeError) as ctx:
                await speech.download_voice_file(str(server.make_url("/voice.onnx")), dest, "0" * 64)
            self.assertIn("Checksum", str(ctx.exception))
            self.assertFalse(dest.exists())
        finally:
            await server.close()


class GroqPiperBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.webhooks = asyncio.Queue()
        self.stt_status = 200
        fake = web.Application()
        fake.router.add_post("/webhook", self.webhook)
        fake.router.add_post("/openai/v1/audio/transcriptions", self.stt)
        self.fake = TestServer(fake)
        await self.fake.start_server()
        base = str(self.fake.make_url("/")).rstrip("/")
        self.cfg = ob.Config(devices={"orbe": DEVICE}, webhook_url=base + "/webhook",
                             webhook_secret=HOOK, mcp_secret=MCP, speech="groq_piper",
                             groq_key="fake-groq-key", groq_base=base + "/openai/v1")
        self.cfg.validate(allow_local_http=True)
        self.bridge = ob.Bridge(self.cfg)
        self.ensure = patch.object(ob.Speech, "ensure_piper", self.fake_ensure)
        self.synth = patch.object(ob, "synthesize_piper_wav", self.fake_synth)
        self.import_piper = patch.object(ob, "import_piper_voice", lambda: object)
        self.ensure.start()
        self.synth.start()
        self.import_piper.start()
        self.server = TestServer(self.bridge.app())
        await self.server.start_server()
        self.client = ClientSession()
        self.sockets = []

    async def fake_ensure(self):
        return object()

    def fake_synth(self, voice, text):
        return pcm16_wav(b"\x03\x00" * 1600, 16000)

    async def asyncTearDown(self):
        for ws in self.sockets:
            await ws.close()
        await self.client.close()
        await self.server.close()
        await self.fake.close()
        self.ensure.stop()
        self.synth.stop()
        self.import_piper.stop()

    async def webhook(self, request):
        await self.webhooks.put(await request.json())
        return web.json_response({"started": True})

    async def stt(self, request):
        await request.read()
        if self.stt_status == 429:
            return web.Response(status=429, headers={"retry-after": "9"}, text="no")
        return web.json_response({"text": "Olá, Orbe"})

    async def device(self):
        ws = await self.client.ws_connect(
            self.server.make_url("/device"),
            headers={"Authorization": "Bearer " + DEVICE, "X-Orbe-Device": "orbe"})
        self.sockets.append(ws)
        await ws.send_json({"type": "hello", "device_id": "orbe", "servos": False})
        msg = await ws.receive(timeout=3)
        self.assertEqual(json.loads(msg.data)["type"], "welcome")
        return ws

    async def test_groq_piper_end_to_end_keeps_device_protocol(self):
        ws = await self.device()
        await ws.send_json({"type": "listen.start"})
        await ws.send_bytes(b"\x10\x00" * 8000)
        await ws.send_json({"type": "listen.end"})
        hook = await asyncio.wait_for(self.webhooks.get(), 3)
        self.assertEqual(hook["text"], "Olá, Orbe")
        async with self.client.post(
            self.server.make_url("/mcp"),
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "orbe_say",
                             "arguments": {"text": "Oi, eu sou o Orbe", "face": "happy",
                                           "request_id": hook["request_id"]}}},
            headers={"Authorization": "Bearer " + MCP},
        ) as r:
            body = await r.json()
        self.assertFalse(body["result"]["isError"])
        audio = bytearray()
        start = None
        for _ in range(50):
            msg = await ws.receive(timeout=3)
            if msg.type.name == "BINARY":
                audio.extend(msg.data)
            else:
                data = json.loads(msg.data)
                if data.get("type") == "play.start":
                    start = data
                if data.get("type") == "play.end":
                    break
        self.assertIsNotNone(start)
        self.assertEqual(bytes(audio), b"\x03\x00" * 1600)
        await ws.send_json({"type": "played", "id": start["id"]})

    async def test_groq_429_sets_error_face_and_speaks(self):
        self.stt_status = 429
        ws = await self.device()
        await ws.send_json({"type": "listen.start"})
        await ws.send_bytes(b"\x10\x00" * 8000)
        await ws.send_json({"type": "listen.end"})
        saw_error = False
        saw_status = False
        saw_play = False
        for _ in range(40):
            msg = await ws.receive(timeout=3)
            if msg.type.name != "TEXT":
                continue
            data = json.loads(msg.data)
            if data.get("type") == "face" and data.get("state") == "error":
                saw_error = True
            if data.get("type") == "status" and "Limite Groq" in data.get("text", ""):
                saw_status = True
            if data.get("type") == "play.start":
                saw_play = True
                break
        self.assertTrue(saw_error)
        self.assertTrue(saw_status)
        self.assertTrue(saw_play)
        self.assertTrue(self.webhooks.empty())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    unittest.main()
