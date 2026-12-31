"""Coordinate low-frequency application health checks."""
from __future__ import annotations

from datetime import timedelta
import re
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeStatus, TaskBridgeClient
from .const import DOMAIN
from .dispatch import PromptWorker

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
            always_update=True,
        )
        self.client = client
        self.task_client: TaskBridgeClient | None = None
        self.conversation_agent: str | None = None
        self.prompt_worker: PromptWorker | None = None
        self.prompt_entities: dict[str, dict] = {}
        self.prompt_revision: str | None = None
        self.prompts_available = False

    async def _async_update_data(self) -> BridgeStatus:
        try:
            status = await self.client.async_get_status()
        except BridgeAuthError as exc:
            raise ConfigEntryAuthFailed("Jarvis bridge authentication failed.") from exc
        except BridgeError as exc:
            raise UpdateFailed("Jarvis app status is unavailable.") from exc
        if status.instance_id != self.config_entry.unique_id:
            raise UpdateFailed("The configured application identity has changed.")
        await self._async_update_prompts()
        return status

    async def _async_update_prompts(self) -> None:
        """Keep the last complete snapshot on temporary errors; never infer deletion."""
        if self.task_client is None:
            self.prompts_available = False
            return
        try:
            path = "prompt-entities"
            if self.prompt_revision:
                path += "?revision=" + self.prompt_revision
            result = await self.task_client.async_request("GET", path)
            if not isinstance(result, dict):
                raise BridgeError("Invalid prompt snapshot")
            revision = result.get("revision")
            if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{64}", revision):
                raise BridgeError("Invalid prompt snapshot revision")
            rows = result.get("prompts")
            if rows is None and revision == self.prompt_revision:
                self.prompts_available = True
                return
            if not isinstance(rows, list) or len(rows) > 100:
                raise BridgeError("Invalid prompt collection")
            fresh = {}
            fields = {"slug", "name", "description", "template", "mcp_enabled",
                      "revision", "owner_id", "created_at", "updated_at"}
            for row in rows:
                if not isinstance(row, dict) or set(row) != fields:
                    raise BridgeError("Invalid prompt entity")
                slug = row["slug"]
                if (not isinstance(slug, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,99}", slug)
                        or slug in fresh or type(row["mcp_enabled"]) is not bool
                        or any(not isinstance(row[key], str) or len(row[key]) > limit
                               for key, limit in (("name", 120), ("description", 500), ("template", 15000)))
                        or any(type(row[key]) is not int or row[key] < 0
                               for key in ("revision", "created_at", "updated_at"))
                        or (row["owner_id"] is not None and
                            (not isinstance(row["owner_id"], str) or len(row["owner_id"]) > 100))):
                    raise BridgeError("Invalid prompt entity attributes")
                fresh[slug] = {key: value for key, value in row.items() if key != "slug"}
            self.prompt_entities = fresh
            self.prompt_revision = revision
            self.prompts_available = True
        except BridgeError:
            self.prompts_available = False

    @property
    def stats(self) -> dict[str, int | None] | None:
        """The status token supplies diagnostics, even with native actions disabled."""
        status = self.data_or_none
        return status.stats if status is not None else None


type JarvisConfigEntry = ConfigEntry[JarvisCoordinator]
