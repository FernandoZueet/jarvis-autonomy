"""Low-frequency diagnostic counters and next-execution timestamp."""
from __future__ import annotations

from datetime import UTC, datetime
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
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
    async_add_entities([JarvisStatistic(entry.runtime_data, description) for description in DESCRIPTIONS])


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
