"""A diagnostic connectivity sensor for the Jarvis app."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo, DeviceEntryType
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import JarvisConfigEntry, JarvisCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: JarvisConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([JarvisOnlineSensor(entry.runtime_data)])


class JarvisOnlineSensor(CoordinatorEntity[JarvisCoordinator], BinarySensorEntity):
    """The bridge is online when its last status request succeeded."""

    _attr_has_entity_name = True
    _attr_translation_key = "online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: JarvisCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.data.instance_id}_online"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.data.instance_id)},
            name="Jarvis Autonomy",
            manufacturer="Jarvis Autonomy",
            model="Home Assistant app",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=coordinator.data.version,
        )

    @property
    def available(self) -> bool:
        """A connectivity sensor represents failures as off, not unavailable."""
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success
