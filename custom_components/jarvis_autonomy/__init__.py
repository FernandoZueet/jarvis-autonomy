"""Set up the native Jarvis Autonomy integration."""
from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv

from .api import BridgeClient, TaskBridgeClient
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, CONF_ALLOWED_SCRIPTS, DOMAIN
from .dispatch import ScriptWorker, valid_script
from .coordinator import JarvisConfigEntry, JarvisCoordinator
from .services import async_setup_services

PLATFORMS = [Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register actions independently of configured entries."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: JarvisConfigEntry) -> bool:
    """Connect the integration and forward its platforms."""
    client = BridgeClient(
        async_get_clientsession(hass),
        entry.data[CONF_APP_HOST],
        entry.data[CONF_BRIDGE_TOKEN],
    )
    coordinator = JarvisCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    token = entry.options.get(CONF_TASK_TOKEN)
    if token:
        coordinator.task_client = TaskBridgeClient(async_get_clientsession(hass),
            entry.data[CONF_APP_HOST], token, entry.unique_id)
        coordinator.allowed_scripts = frozenset(script for script in entry.options.get(
            CONF_ALLOWED_SCRIPTS, []) if valid_script(script))
        if coordinator.allowed_scripts:
            worker = ScriptWorker(hass, coordinator.task_client, coordinator.allowed_scripts)
            entry.async_create_background_task(hass, worker.async_run(), "Jarvis script dispatch")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JarvisConfigEntry) -> bool:
    """Unload entity platforms and their coordinator listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
