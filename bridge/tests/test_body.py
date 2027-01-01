import asyncio
import unittest

from tests.test_bridge import BridgeTests, MCP


class BodyEventTests(BridgeTests):
    async def next_hook(self, kind=None, timeout=3):
        end = asyncio.get_running_loop().time() + timeout
        while True:
            left = end - asyncio.get_running_loop().time()
            if left <= 0:
                self.fail("webhook não recebido")
            auth, payload = await asyncio.wait_for(self.webhooks.get(), left)
            if kind is None or payload.get("kind") == kind:
                return auth, payload

    async def test_body_event_forwarded_in_assembly_mode(self):
        ws = await self.device()
        await ws.send_json({"type": "assembly_mode", "enabled": True})
        await asyncio.sleep(0.05)
        await ws.send_json({
            "type": "body_event", "name": "connection_made", "assembly": True,
            "text": "Senti SDA",
            "data": {"step": 4, "part": "PCA9685 (servos, opcional)", "pin": "SDA",
                     "gpio": 15, "ok": True, "next": "Agora o SCL do driver de servo no GPIO14."},
        })
        auth, payload = await self.next_hook("body_event")
        self.assertEqual(auth, "Bearer " + "h" * 40)
        self.assertEqual(payload["kind"], "body_event")
        self.assertIn("SDA", payload["text"])
        self.assertIn("GPIO15", payload["text"])
        self.assertIn("SCL", payload["text"])
        self.assertEqual(payload["events"][0]["name"], "connection_made")
        result = await self.tool("orbe_say", text="Senti o SDA do driver de servo no GPIO15!",
                                 request_id=payload["request_id"], face="happy")
        self.assertFalse(result.get("isError"))
        await self.until(ws, "play.start")

    async def test_body_event_ignored_outside_assembly_unless_critical(self):
        ws = await self.device()
        await ws.send_json({"type": "body_event", "name": "heat_near", "assembly": False,
                            "text": "calor"})
        await asyncio.sleep(0.3)
        self.assertTrue(self.webhooks.empty())
        await ws.send_json({"type": "body_event", "name": "too_hot", "assembly": False,
                            "critical": True, "text": "quente"})
        _, payload = await self.next_hook("body_event")
        self.assertIn("quente demais", payload["text"])

    async def test_body_events_throttled_and_merged(self):
        self.bridge.cfg.body_gap = 0.4
        ws = await self.device()
        await ws.send_json({"type": "assembly_mode", "enabled": True})
        await asyncio.sleep(0.05)
        await ws.send_json({"type": "body_event", "name": "imu_tap", "assembly": True})
        _, first = await self.next_hook("body_event")
        await ws.send_json({"type": "body_event", "name": "touch_poke", "assembly": True})
        await ws.send_json({"type": "body_event", "name": "imu_shake", "assembly": True})
        _, second = await self.next_hook("body_event", timeout=2)
        names = [e["name"] for e in second["events"]]
        self.assertEqual(names, ["touch_poke", "imu_shake"])
        self.assertTrue(first["request_id"])

    async def test_assembly_mode_tool(self):
        ws = await self.device()
        result = await self.tool("orbe_assembly_mode", enabled=True, wiring=True)
        self.assertFalse(result.get("isError"))
        msg = await self.until(ws, "assembly_mode")
        self.assertTrue(msg["enabled"])
        self.assertTrue(msg["wiring"])
        _, listed = await self.rpc("tools/list")
        names = [t["name"] for t in listed["result"]["tools"]]
        self.assertIn("orbe_assembly_mode", names)


def load_tests(loader, tests, pattern):
    suite = __import__("unittest").TestSuite()
    for name in loader.getTestCaseNames(BodyEventTests):
        if name.startswith("test_body") or name.startswith("test_assembly"):
            suite.addTest(BodyEventTests(name))
    return suite
