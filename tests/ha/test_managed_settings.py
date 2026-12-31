"""Server-authoritative operational settings and dynamic HA entities."""
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call, patch

from homeassistant.core import HomeAssistant

from custom_components.jarvis_autonomy.api import BridgeError
from custom_components.jarvis_autonomy.dispatch import PromptWorker
from custom_components.jarvis_autonomy.events import EventForwarder
from custom_components.jarvis_autonomy.select import JarvisDefaultAITask


def settings(**changes):
    return {
        "configured": True,
        "revision": 1,
        "conversation_agent": "conversation.jarvis",
        "ai_task_entity": None,
        "block_sensor": None,
        "allowed_targets": ["assist_satellite.kitchen"],
        "templates_enabled": True,
        **changes,
    }


class ManagedSettingsTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.hass.states.async_set("binary_sensor.door", "off")
        self.hass.states.async_set("binary_sensor.other", "off")
        self.exposed = {"binary_sensor.door", "binary_sensor.other"}
        mocked = patch("custom_components.jarvis_autonomy.dispatch.async_should_expose",
                       side_effect=lambda _hass, assistant, entity: assistant == "conversation" and entity in self.exposed)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.client = AsyncMock()
        self.worker = PromptWorker(
            self.hass, self.client, "conversation.legacy", ["assist_satellite.legacy", "ai_task.old"],
            "binary_sensor.block", True, "ai_task.legacy", ["binary_sensor.legacy"],
            managed_settings=True,
        )

    async def test_init_legacy_once_and_fail_closed(self):
        self.assertFalse(self.worker.settings_available)
        await self.worker.async_poll_once()
        self.client.async_request.assert_not_awaited()
        self.client.async_request.side_effect = [settings(configured=False, revision=0), settings(), {"entity_ids": []}, None]
        await self.worker.async_sync_settings()
        self.assertTrue(self.worker.settings_available)
        self.assertEqual(self.client.async_request.await_args_list[1], call("PUT", "settings", {
            "conversation_agent": "conversation.legacy", "ai_task_entity": "ai_task.legacy",
            "block_sensor": "binary_sensor.block", "allowed_targets": ["assist_satellite.legacy"],
        }))
        self.assertEqual(self.worker.allowed, {"conversation.jarvis", "assist_satellite.kitchen"})
        self.client.async_request.reset_mock()
        self.client.async_request.side_effect = BridgeError("offline")
        with self.assertRaises(BridgeError):
            await self.worker.async_sync_settings()
        self.assertFalse(self.worker.settings_available)
        self.assertEqual(self.worker.allowed, set())
        self.assertEqual(self.worker.event_entities, set())
        await self.worker.async_poll_once()
        self.client.async_request.assert_awaited_once_with("GET", "settings")

    async def test_update_select_immediately_persists_and_republishes(self):
        self.hass.states.async_set("ai_task.living", "unknown")
        self.client.async_request.side_effect = [settings(allowed_targets=["assist_satellite.kitchen", "ai_task.old"]), {"entity_ids": []}, None, settings(revision=2, ai_task_entity="ai_task.living"), None]
        await self.worker.async_sync_settings()
        self.assertNotIn("ai_task.old", self.worker.allowed)
        select = JarvisDefaultAITask(SimpleNamespace(data=SimpleNamespace(instance_id="jarvis")), self.worker)
        self.assertEqual(select.options, ["none", "ai_task.living"])
        await select.async_select_option("ai_task.living")
        self.assertIn(call("PATCH", "settings", {"ai_task_entity": "ai_task.living", "revision": 1}),
                      self.client.async_request.await_args_list)
        self.assertEqual(select.current_option, "ai_task.living")
        self.assertNotIn("ai_task.living", self.worker.allowed)

    async def test_dynamic_event_subscription(self):
        forwarder = EventForwarder(self.worker)
        stop = forwarder.async_start()
        self.addCleanup(stop)
        self.assertEqual(forwarder._subscribed, set())
        self.client.async_request.side_effect = [settings(), {"entity_ids": ["binary_sensor.door", "binary_sensor.hidden"]}, None, settings(), {"entity_ids": []}, None]
        await self.worker.async_sync_settings()
        self.assertEqual(forwarder._subscribed, {"binary_sensor.door"})
        self.assertEqual(self.worker.event_entities, {"binary_sensor.door", "binary_sensor.other"})
        self.exposed.remove("binary_sensor.door")
        self.worker.async_exposure_changed()
        self.assertEqual(forwarder._subscribed, set())
        self.assertFalse(self.worker.async_event_authorized("binary_sensor.door"))
        await self.worker.async_sync_settings()
        self.assertEqual(forwarder._subscribed, set())

    async def test_entity_catalog_does_not_include_state(self):
        self.hass.states.async_set("binary_sensor.private", "SECRET", {"friendly_name": "Door", "credential": "secret"})
        await self.worker.async_publish_entities()
        payload = self.client.async_request.call_args.args[2]
        self.assertIn({"entity_id": "binary_sensor.private", "name": "Door"}, payload["entities"])
        self.assertTrue(all(set(item) == {"entity_id", "name"} for item in payload["entities"]))
