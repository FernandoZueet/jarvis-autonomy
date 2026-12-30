"""Exercise scheduled prompts against the real HA service registry."""
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4
import time
from homeassistant.core import HomeAssistant, SupportsResponse
from custom_components.jarvis_autonomy.dispatch import PromptWorker


class DispatchTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.hass = HomeAssistant(self.directory.name)
        self.calls = []
        async def process(call):
            self.calls.append(dict(call.data))
            return {"response": {"response_type": "action_done", "speech": {"plain": {"speech": "Sunny."}}}}
        self.hass.services.async_register("conversation", "process", process, supports_response=SupportsResponse.ONLY)
        self.hass.states.async_set("conversation.approved", "unknown")

    async def _job(self, prompt, expires=None):
        bridge = AsyncMock()
        bridge.async_request.side_effect = [
            {"run_id": str(uuid4()), "prompt": prompt, "expires_at": expires or int(time.time()) + 45}, None]
        await PromptWorker(self.hass, bridge, "conversation.approved").async_poll_once()
        return bridge.async_request.call_args.args[-1]

    async def test_prompt_and_response(self):
        result = await self._job("Check the weather")
        self.assertEqual(self.calls, [{"text": "Check the weather", "agent_id": "conversation.approved"}])
        self.assertEqual(result, {"ok": True, "output": "Sunny."})

    async def test_expired_or_unavailable_prompt_rejected(self):
        self.assertEqual(await self._job("Test", int(time.time()) - 5), {"ok": False})
        self.hass.states.async_set("conversation.approved", "unavailable")
        self.assertEqual(await self._job("Test"), {"ok": False})
        self.assertEqual(self.calls, [])

    async def test_specific_agent_and_satellite(self):
        self.hass.states.async_set("conversation.other", "unknown")
        self.hass.states.async_set("assist_satellite.office", "idle", {"supported_features": 2})
        self.hass.states.async_set("binary_sensor.block", "off")
        async def start(call):
            self.calls.append(dict(call.data))
        self.hass.services.async_register("assist_satellite", "start_conversation", start)

        async def run(target, message=None):
            bridge = AsyncMock()
            bridge.async_request.side_effect = [
                {"run_id": str(uuid4()), "prompt": "Weather context", "target": target,
                 "message": message, "expires_at": int(time.time()) + 45}, None]
            worker = PromptWorker(self.hass, bridge, "conversation.approved",
                                  ["conversation.other", "assist_satellite.office"], "binary_sensor.block")
            await worker.async_poll_once()
            return bridge.async_request.call_args.args[-1]

        self.assertEqual(await run("conversation.other"), {"ok": True, "output": "Sunny."})
        self.assertEqual(self.calls[-1]["agent_id"], "conversation.other")
        self.assertEqual(await run("assist_satellite.office", "Good morning"), {"ok": True})
        self.assertEqual(self.calls[-1], {"entity_id": "assist_satellite.office",
                                        "start_message": "Good morning", "extra_system_prompt": "Weather context"})
        self.hass.states.async_set("binary_sensor.block", "on")
        self.assertEqual(await run("assist_satellite.office", "Good morning"), {"ok": False})
        self.assertEqual(await run("conversation.unapproved"), {"ok": False})
        self.assertEqual(len(self.calls), 2)
