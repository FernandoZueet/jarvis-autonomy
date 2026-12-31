"""HA service and event forwarding tests."""
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4
import time
import json

from homeassistant.core import Event, HomeAssistant, State, SupportsResponse

from custom_components.jarvis_autonomy.dispatch import PromptWorker
from custom_components.jarvis_autonomy.events import EventForwarder


class EventAndAITaskTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.hass.states.async_set("ai_task.approved", "unknown")
        self.hass.states.async_set("ai_task.private", "unknown")
        self.calls = []
        self.answer = "It is sunny."
        self.hass.states.async_set("binary_sensor.door", "off")
        mocked = patch("custom_components.jarvis_autonomy.dispatch.async_should_expose",
                       side_effect=lambda _hass, assistant, entity: assistant == "conversation" and entity == "binary_sensor.door")
        mocked.start()
        self.addCleanup(mocked.stop)

        async def generate(call):
            self.calls.append(dict(call.data))
            return {"data": self.answer}
        self.hass.services.async_register("ai_task", "generate_data", generate,
                                          supports_response=SupportsResponse.ONLY)

    async def _dispatch(self, **fields):
        client = AsyncMock()
        client.async_request.side_effect = [
            {"run_id": str(uuid4()), "prompt": "Weather context", "expires_at": int(time.time()) + 45, **fields},
            None,
        ]
        worker = PromptWorker(self.hass, client, None, default_ai_task="ai_task.approved",
                              event_entities=["binary_sensor.door"])
        await worker.async_poll_once()
        return client.async_request.call_args.args[-1]

    async def test_scheduled_ai_task_dispatch_is_retired(self):
        self.assertEqual(await self._dispatch(use_default_ai_task=True), {"ok": False})
        self.assertEqual(await self._dispatch(target="ai_task.private"), {"ok": False})
        self.assertEqual(await self._dispatch(target="ai_task.approved", event_entity="binary_sensor.door"), {"ok": False})
        self.assertEqual(await self._dispatch(use_default_ai_task=True, target="conversation.approved"), {"ok": False})
        self.assertEqual(self.calls, [])

    async def _improve(self, *, default="ai_task.approved", **fields):
        client = AsyncMock()
        job = {"run_id": str(uuid4()), "expires_at": int(time.time()) + 45,
               "text": "Weather {{ states('sensor.weather') }}", "instructions": "Make it shorter",
               "mode": "prompt", "target": "ai_task.approved", **fields}
        client.async_request.side_effect = [job, None]
        worker = PromptWorker(self.hass, client, None, default_ai_task=default)
        worker._render = AsyncMock()
        await worker.async_improve_once()
        worker._render.assert_not_awaited()
        self.assertEqual(client.async_request.call_args.args[:2], ("POST", f"improve/{job['run_id']}/result"))
        return client.async_request.call_args.args[-1]

    async def test_editor_uses_only_default_ai_task_and_raw_text(self):
        self.assertEqual(await self._improve(), {"ok": True, "output": "It is sunny."})
        data = self.calls[-1]
        self.assertEqual(data["entity_id"], "ai_task.approved")
        self.assertEqual(data["task_name"], "Jarvis Autonomy draft improvement")
        self.assertIn("Preserve all Jinja", data["instructions"])
        self.assertEqual(json.loads(data["instructions"].split("\n", 1)[1]),
                         {"draft": "Weather {{ states('sensor.weather') }}", "guidance": "Make it shorter"})
        self.assertEqual(await self._improve(text="", instructions="Draft a weather prompt", mode="task"),
                         {"ok": True, "output": "It is sunny."})
        self.assertEqual(await self._improve(target="ai_task.private"), {"ok": False, "error": "unavailable"})
        self.assertEqual(await self._improve(default=None), {"ok": False, "error": "unavailable"})
        self.assertEqual(await self._improve(expires_at=1), {"ok": False, "error": "timeout"})
        self.assertEqual(await self._improve(text="", instructions=""), {"ok": False, "error": "failed"})
        self.assertEqual(len(self.calls), 2)

    async def test_editor_rejects_blank_oversized_and_unavailable_output(self):
        self.answer = " "
        self.assertEqual(await self._improve(), {"ok": False, "error": "invalid_output"})
        self.answer = "x" * 15000
        self.assertEqual(await self._improve(), {"ok": True, "output": self.answer})
        self.answer = "x" * 15001
        self.assertEqual(await self._improve(), {"ok": False, "error": "invalid_output"})
        self.answer = {"not": "text"}
        self.assertEqual(await self._improve(), {"ok": False, "error": "invalid_output"})
        self.hass.states.async_set("ai_task.approved", "unavailable")
        self.assertEqual(await self._improve(), {"ok": False, "error": "unavailable"})
        self.assertEqual(len(self.calls), 4)

    async def test_event_queue_drops_unapproved_and_attribute_changes(self):
        worker = PromptWorker(self.hass, AsyncMock(), None, event_entities=["binary_sensor.door"])
        worker.watched_event_entities = {"binary_sensor.door"}
        forwarder = EventForwarder(worker)
        def publish(entity, old, new):
            forwarder.async_state_changed(Event("state_changed", data={
                "entity_id": entity, "old_state": State(entity, old), "new_state": State(entity, new)}))
        publish("binary_sensor.unapproved", "off", "on")
        publish("binary_sensor.door", "off", "off")
        self.assertEqual(forwarder.queue.qsize(), 0)
        publish("binary_sensor.door", "off", "on")
        self.assertEqual(forwarder.queue.qsize(), 1)
        item = forwarder.queue.get_nowait()
        self.assertEqual(item["old_state"], "off")
        self.assertEqual(item["new_state"], "on")
        for _ in range(120):
            publish("binary_sensor.door", "off", "on")
        self.assertEqual(forwarder.queue.qsize(), 100)
