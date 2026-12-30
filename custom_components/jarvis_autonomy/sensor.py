"""Low-frequency diagnostic counters and next-execution timestamp."""
from __future__ import annotations

from datetime import UTC, datetime
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import JarvisConfigEntry, JarvisCoordinator

DESCRIPTIONS = tuple(
    SensorEntityDescription(key=key, translation_key=key, entity_category=EntityCategory.DIAGNOSTIC)
    for key in ("active_tasks", "failed_tasks", "memory_count", "unread_news", "active_feeds", "prompt_count")
) + (
    SensorEntityDescription(key="next_execution", translation_key="next_execution",
                            device_class=SensorDeviceClass.TIMESTAMP,
                            entity_category=EntityCategory.DIAGNOSTIC),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: JarvisConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([JarvisStatistic(coordinator, description) for description in DESCRIPTIONS])
    registry = er.async_get(hass)
    prefix = f"{coordinator.data.instance_id}_prompt_"
    known: set[str] = set()

    @callback
    def reconcile_prompts() -> None:
        if not coordinator.last_update_success or not coordinator.prompts_available:
            return
        current = set(coordinator.prompt_entities)
        # Reconcile registry entries as well, including deletions while HA was offline.
        for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
            if (registered.domain == "sensor" and registered.unique_id.startswith(prefix)
                    and registered.unique_id.removeprefix(prefix) not in current):
                registry.async_remove(registered.entity_id)
        if added := current - known:
            async_add_entities([JarvisPromptSensor(coordinator, slug) for slug in sorted(added)])
        known.clear()
        known.update(current)

    entry.async_on_unload(coordinator.async_add_listener(reconcile_prompts))
    reconcile_prompts()



class JarvisStatistic(CoordinatorEntity[JarvisCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: JarvisCoordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.data.instance_id}_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.data.instance_id)})

    @property
    def available(self) -> bool:
        stats = self.coordinator.stats
        return super().available and stats is not None and self.entity_description.key in stats

    @property
    def native_value(self):
        value = (self.coordinator.stats or {}).get(self.entity_description.key)
        if type(value) is not int or value < 0:
            return None
        if self.entity_description.key == "next_execution":
            try:
                return datetime.fromtimestamp(value, UTC)
            except (ValueError, OverflowError, OSError):
                return None
        return value


class JarvisPromptSensor(CoordinatorEntity[JarvisCoordinator], SensorEntity):
    """Expose the raw saved prompt as an HA state without logging its attributes."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:text-box-outline"
    _unrecorded_attributes = frozenset({
        "name", "description", "template", "mcp_enabled", "revision", "owner_id",
        "created_at", "updated_at",
    })

    def __init__(self, coordinator: JarvisCoordinator, slug: str) -> None:
        super().__init__(coordinator)
        self.slug = slug
        self._attr_name = f"Prompt {slug}"
        self._attr_unique_id = f"{coordinator.data.instance_id}_prompt_{slug}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, coordinator.data.instance_id)})

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.prompts_available and self.slug in self.coordinator.prompt_entities

    @property
    def native_value(self) -> str:
        return self.slug

    @property
    def extra_state_attributes(self) -> dict:
        return self.coordinator.prompt_entities.get(self.slug, {})
