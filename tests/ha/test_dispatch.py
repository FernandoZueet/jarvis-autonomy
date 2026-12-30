"""Exercise approved script dispatch with real HA service registry."""
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4
import time

from homeassistant.core import HomeAssistant
from custom_components.jarvis_autonomy.dispatch import ScriptWorker


class DispatchTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.hass = HomeAssistant(self.directory.name)
        self.calls = []
        async def run_script(call):
            self.calls.append(dict(call.data))
        self.hass.services.async_register("script", "approved", run_script)
        self.hass.states.async_set("script.approved", "off")

    async def _job(self, script, expires=None):
        run_id = str(uuid4())
        bridge = AsyncMock()
        bridge.async_request.side_effect = [
            {"run_id": run_id, "script": script, "expires_at": expires or int(time.time()) + 45}, None]
        worker = ScriptWorker(self.hass, bridge, frozenset({"script.approved"}))
        await worker.async_poll_once()
        return bridge.async_request.call_args.args

    async def test_only_approved_script_executes(self):
        ack = await self._job("script.approved")
        self.assertEqual(self.calls, [{}])
        self.assertEqual(ack[-1], {"ok": True})
        for script in ("script.other", "lock.unlock", "script.approved/../other"):
            ack = await self._job(script)
            self.assertEqual(ack[-1], {"ok": False})
        self.assertEqual(len(self.calls), 1)

    async def test_expired_or_unavailable_job_rejected(self):
        ack = await self._job("script.approved", int(time.time()) - 5)
        self.assertEqual(ack[-1], {"ok": False})
        self.hass.states.async_set("script.approved", "unavailable")
        ack = await self._job("script.approved")
        self.assertEqual(ack[-1], {"ok": False})
        self.assertEqual(self.calls, [])
