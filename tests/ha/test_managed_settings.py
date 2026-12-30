"""Server-authoritative operational settings and dynamic HA entities."""
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call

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
        "allowed_event_entities": ["binary_sensor.door"],
        "templates_enabled": True,
        **changes,
    }


class ManagedSettingsTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.client = AsyncMock()
        self.worker = PromptWorker(
            self.hass, self.client, "conversation.legacy", ["assist_satellite.legacy"],
            "binary_sensor.block", True, "ai_task.legacy", ["binary_sensor.legacy"],
            managed_settings=True,
        )

    async def test_init_legacy_once_and_fail_closed(self):
        self.assertFalse(self.worker.settings_available)
        await self.worker.async_poll_once()
        self.client.async_request.assert_not_awaited()
        self.client.async_request.side_effect = [settings(configured=False, revision=0), settings(), None]
        await self.worker.async_sync_settings()
        self.assertTrue(self.worker.settings_available)
        self.assertEqual(self.client.async_request.await_args_list[1], call("PUT", "settings", {
            "conversation_agent": "conversation.legacy", "ai_task_entity": "ai_task.legacy",
            "block_sensor": "binary_sensor.block", "allowed_targets": ["assist_satellite.legacy"],
            "allowed_event_entities": ["binary_sensor.legacy"],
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
        self.client.async_request.side_effect = [settings(), None, settings(revision=2, ai_task_entity="ai_task.living"), None]
        await self.worker.async_sync_settings()
        select = JarvisDefaultAITask(SimpleNamespace(data=SimpleNamespace(instance_id="jarvis")), self.worker)
        self.assertEqual(select.options, ["none", "ai_task.living"])
        await select.async_select_option("ai_task.living")
        self.assertIn(call("PATCH", "settings", {"ai_task_entity": "ai_task.living", "revision": 1}),
                      self.client.async_request.await_args_list)
        self.assertEqual(select.current_option, "ai_task.living")
        self.assertIn("ai_task.living", self.worker.allowed)

    async def test_dynamic_event_subscription(self):
        forwarder = EventForwarder(self.worker)
        stop = forwarder.async_start()
        self.addCleanup(stop)
        self.assertEqual(forwarder._subscribed, set())
        self.client.async_request.side_effect = [settings(), None, settings(revision=2, allowed_event_entities=[]), None]
        await self.worker.async_sync_settings()
        self.assertEqual(forwarder._subscribed, {"binary_sensor.door"})
        await self.worker.async_sync_settings()
        self.assertEqual(forwarder._subscribed, set())

    async def test_entity_catalog_does_not_include_state(self):
        self.hass.states.async_set("binary_sensor.private", "SECRET", {"friendly_name": "Door", "credential": "secret"})
        await self.worker.async_publish_entities()
        self.client.async_request.assert_awaited_once_with("PUT", "settings/entities", {
            "entities": [{"entity_id": "binary_sensor.private", "name": "Door"}],
        })
