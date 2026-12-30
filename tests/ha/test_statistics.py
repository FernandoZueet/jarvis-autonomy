"""Read-only diagnostics do not require native action credentials."""
from datetime import UTC, datetime
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import MagicMock
from uuid import uuid4

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from custom_components.jarvis_autonomy.api import BridgeClient
from custom_components.jarvis_autonomy.coordinator import JarvisCoordinator
from custom_components.jarvis_autonomy.sensor import DESCRIPTIONS, JarvisStatistic
from custom_components.jarvis_autonomy.binary_sensor import JarvisOnlineSensor


class StatisticsTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.hass = HomeAssistant(directory.name)
        self.instance_id = str(uuid4())
        self.payload = {
            "status": "ok",
            "instance_id": self.instance_id,
            "version": "0.2.0",
            "api_version": 1,
        }
        self.session = MagicMock()
        self.response = self.session.get.return_value.__aenter__.return_value
        self.response.status = 200

        async def chunks(_size):
            yield json.dumps(self.payload).encode()

        self.response.content.iter_chunked = chunks
        self.client = BridgeClient(self.session, "local-jarvis-autonomy", "x" * 43)
        self.entry = SimpleNamespace(unique_id=self.instance_id, async_on_unload=MagicMock(),
                                     state=ConfigEntryState.SETUP_IN_PROGRESS,
                                     pref_disable_polling=False)
        self.coordinator = JarvisCoordinator(self.hass, self.entry, self.client)
        self.addAsyncCleanup(self.coordinator.async_shutdown)

    def sensors(self):
        return {desc.key: JarvisStatistic(self.coordinator, desc) for desc in DESCRIPTIONS}

    async def test_first_refresh_without_task_token_and_timestamp(self):
        self.payload["stats"] = {
            "active_tasks": 0, "failed_tasks": 0, "memory_count": 5, "unread_news": 2,
            "active_feeds": 1, "prompt_count": 8, "next_execution": None,
        }
        await self.coordinator.async_config_entry_first_refresh()
        sensors = self.sensors()
        self.assertIsNone(self.coordinator.task_client)
        self.assertEqual(self.session.get.call_count, 1)
        self.assertEqual(self.session.get.call_args.kwargs["headers"], {"Authorization": "Bearer " + "x" * 43})
        self.assertTrue(all(sensor.available for sensor in sensors.values()))
        self.assertEqual({name: sensor.native_value for name, sensor in sensors.items()}, self.payload["stats"])
        self.assertTrue(JarvisOnlineSensor(self.coordinator).is_on)

        self.payload["stats"]["next_execution"] = 1798650000
        await self.coordinator.async_refresh()
        self.assertEqual(sensors["next_execution"].native_value, datetime.fromtimestamp(1798650000, UTC))

        self.response.status = 503
        await self.coordinator.async_refresh()
        self.assertTrue(all(not sensor.available for sensor in sensors.values()))
        self.assertFalse(JarvisOnlineSensor(self.coordinator).is_on)

        self.response.status = 200
        await self.coordinator.async_refresh()
        self.assertTrue(all(sensor.available for sensor in sensors.values()))
        self.assertTrue(JarvisOnlineSensor(self.coordinator).is_on)

    async def test_legacy_and_malformed_stats_do_not_break_connection(self):
        await self.coordinator.async_config_entry_first_refresh()
        sensors = self.sensors()
        self.assertTrue(all(not sensor.available for sensor in sensors.values()))
        self.assertTrue(JarvisOnlineSensor(self.coordinator).is_on)

        self.payload["stats"] = {
            "active_tasks": 3, "failed_tasks": -1, "memory_count": True, "unread_news": "3",
            "active_feeds": 0, "next_execution": 253402300800, "private_state": "do not retain",
        }
        await self.coordinator.async_refresh()
        self.assertEqual(self.coordinator.stats, {"active_tasks": 3, "active_feeds": 0})
        self.assertTrue(sensors["active_tasks"].available)
        self.assertEqual(sensors["active_tasks"].native_value, 3)
        self.assertTrue(sensors["active_feeds"].available)
        self.assertFalse(sensors["failed_tasks"].available)
        self.assertFalse(sensors["next_execution"].available)
        self.assertTrue(JarvisOnlineSensor(self.coordinator).is_on)
