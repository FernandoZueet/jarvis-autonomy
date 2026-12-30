"""Home Assistant select entities for settings stored by the Jarvis app."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .api import BridgeError
from .const import DOMAIN, SIGNAL_SETTINGS_UPDATED
from .coordinator import JarvisConfigEntry, JarvisCoordinator
from .dispatch import PromptWorker, valid_agent, valid_ai_task, valid_block_sensor

NONE = "none"


async def async_setup_entry(
    hass: HomeAssistant, entry: JarvisConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    worker = coordinator.prompt_worker
    if worker is not None:
        async_add_entities([
            JarvisDefaultAITask(coordinator, worker),
            JarvisDefaultConversation(coordinator, worker),
            JarvisBlockSensor(coordinator, worker),
        ])


class JarvisSettingSelect(SelectEntity):
    """A selector for a server-authoritative setting, with no polling."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: JarvisCoordinator, worker: PromptWorker) -> None:
        self.worker = worker
        self._attr_unique_id = f"{coordinator.data.instance_id}_{self._attr_translation_key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.data.instance_id)})
        self._attr_options = self._options()

    @property
    def available(self) -> bool:
        return self.worker.settings_available

    @property
    def current_option(self) -> str:
        return getattr(self.worker, self.worker_attr) or NONE

    def _options(self) -> list[str]:
        # Keep a selected entity visible while it is absent (e.g. an integration
        # is reloading). Selecting an absent entity for the first time is disallowed.
        options = {entity_id for entity_id in self.worker.hass.states.async_entity_ids(self.entity_domain)
                   if self.validator(entity_id)}
        if self.current_option != NONE:
            options.add(self.current_option)
        return [NONE, *sorted(options)]

    @callback
    def _settings_changed(self) -> None:
        self._attr_options = self._options()
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_SETTINGS_UPDATED, self._settings_changed))
        self._settings_changed()

    async def async_select_option(self, option: str) -> None:
        if option not in self._options():
            raise HomeAssistantError("Select an available entity.")
        try:
            await self.worker.async_update_settings({self.setting_key: None if option == NONE else option})
        except BridgeError as exc:
            raise HomeAssistantError("Jarvis settings could not be updated. Please try again.") from exc


class JarvisDefaultAITask(JarvisSettingSelect, RestoreEntity):
    _attr_translation_key = "default_ai_task"
    setting_key = "ai_task_entity"
    worker_attr = "default_ai_task"
    entity_domain = "ai_task"
    validator = staticmethod(valid_ai_task)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous is not None:
            # Only use the previous HA select state for schema initialization.
            # Existing backend settings always take precedence.
            self.worker.async_seed_legacy_ai_task(previous.state)


class JarvisDefaultConversation(JarvisSettingSelect):
    _attr_translation_key = "default_conversation"
    setting_key = "conversation_agent"
    worker_attr = "agent"
    entity_domain = "conversation"
    validator = staticmethod(valid_agent)


class JarvisBlockSensor(JarvisSettingSelect):
    _attr_translation_key = "block_sensor"
    setting_key = "block_sensor"
    worker_attr = "block_sensor"
    entity_domain = "binary_sensor"
    validator = staticmethod(valid_block_sensor)
