"""Set up the native Jarvis Autonomy integration."""
from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv

from .api import BridgeClient, TaskBridgeClient
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, CONF_MANUAL_CONNECTION, CONF_CONVERSATION_AGENT, CONF_ALLOWED_TARGETS, CONF_BLOCK_SENSOR, CONF_AI_TASK_ENTITY, CONF_ALLOWED_EVENT_ENTITIES, DOMAIN
from .dispatch import PromptWorker
from .discovery import async_find_app
from .events import EventForwarder
from .coordinator import JarvisConfigEntry, JarvisCoordinator
from .services import async_setup_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SELECT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register actions independently of configured entries."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: JarvisConfigEntry) -> bool:
    """Connect the integration and forward its platforms."""
    entries = [item for item in hass.config_entries.async_entries(DOMAIN) if item.disabled_by is None]
    if entries and entries[0].entry_id != entry.entry_id:
        return False
    # Existing 0.9 entries receive current credentials automatically on reload;
    # keep the original options until their non-secret settings have been migrated.
    found = None if entry.data.get(CONF_MANUAL_CONNECTION) else await async_find_app(hass, identity=entry.unique_id)
    if found and found[1] != dict(entry.data):
        hass.config_entries.async_update_entry(entry, data=found[1])
    client = BridgeClient(
        async_get_clientsession(hass),
        entry.data[CONF_APP_HOST],
        entry.data.get(CONF_BRIDGE_TOKEN) or entry.data[CONF_TASK_TOKEN],
    )
    coordinator = JarvisCoordinator(hass, entry, client)
    token = entry.data.get(CONF_TASK_TOKEN) or entry.options.get(CONF_TASK_TOKEN)
    if token:
        coordinator.task_client = TaskBridgeClient(async_get_clientsession(hass),
            entry.data[CONF_APP_HOST], token, entry.unique_id)
        agent = entry.options.get(CONF_CONVERSATION_AGENT)
        worker = PromptWorker(hass, coordinator.task_client, agent, entry.options.get(CONF_ALLOWED_TARGETS, []),
                              entry.options.get(CONF_BLOCK_SENSOR),
                              True,
                              entry.options.get(CONF_AI_TASK_ENTITY),
                              entry.options.get(CONF_ALLOWED_EVENT_ENTITIES, []), managed_settings=True)
        coordinator.prompt_worker = worker
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.prompt_worker is not None:
        worker = coordinator.prompt_worker
        entry.async_create_background_task(hass, worker.async_run(), "Jarvis prompt dispatch")
        entry.async_create_background_task(hass, worker.async_render_loop(), "Jarvis template renderer")
        entry.async_create_background_task(hass, worker.async_improve_loop(), "Jarvis draft improver")
        forwarder = EventForwarder(worker)
        entry.async_on_unload(forwarder.async_start())
        entry.async_create_background_task(hass, forwarder.async_run(), "Jarvis event forwarding")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JarvisConfigEntry) -> bool:
    """Unload entity platforms and their coordinator listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
