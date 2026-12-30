"""Coordinate low-frequency application health checks."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeStatus, TaskBridgeClient
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


class JarvisCoordinator(DataUpdateCoordinator[BridgeStatus]):
    """Share a status update among the integration's entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: BridgeClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=60),
            always_update=False,
        )
        self.client = client
        self.task_client: TaskBridgeClient | None = None
        self.allowed_scripts: frozenset[str] = frozenset()

    async def _async_update_data(self) -> BridgeStatus:
        try:
            status = await self.client.async_get_status()
        except BridgeAuthError as exc:
            raise ConfigEntryAuthFailed("Jarvis bridge authentication failed.") from exc
        except BridgeError as exc:
            raise UpdateFailed("Jarvis app status is unavailable.") from exc
        if status.instance_id != self.config_entry.unique_id:
            raise UpdateFailed("The configured application identity has changed.")
        return status


type JarvisConfigEntry = ConfigEntry[JarvisCoordinator]
