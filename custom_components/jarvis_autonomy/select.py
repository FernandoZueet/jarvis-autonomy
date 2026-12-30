"""Select Jarvis's preferred AI Task from the administrator-approved entities."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import BridgeError
from .const import DOMAIN
from .coordinator import JarvisConfigEntry, JarvisCoordinator
from .dispatch import PromptWorker, valid_ai_task

NONE = "none"


async def async_setup_entry(
    hass: HomeAssistant, entry: JarvisConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    worker = entry.runtime_data.prompt_worker
    if worker is not None:
        async_add_entities([JarvisDefaultAITask(entry.runtime_data, worker)])


class JarvisDefaultAITask(SelectEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "default_ai_task"

    def __init__(self, coordinator: JarvisCoordinator, worker: PromptWorker) -> None:
        self.worker = worker
        self._attr_unique_id = f"{coordinator.data.instance_id}_default_ai_task"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.data.instance_id)})
        self._attr_options = [NONE, *sorted(entity for entity in worker.allowed if valid_ai_task(entity))]

    @property
    def current_option(self) -> str:
        return self.worker.default_ai_task or NONE

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        # An option revoked in configuration cannot be restored.
        if previous is not None and previous.state in self.options:
            self.worker.default_ai_task = None if previous.state == NONE else previous.state

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise HomeAssistantError("AI Task entity is not approved")
        self.worker.default_ai_task = None if option == NONE else option
        self.async_write_ha_state()
        try:
            await self.worker.async_publish_targets()
        except BridgeError:
            # The next heartbeat will publish the selection.
            pass
