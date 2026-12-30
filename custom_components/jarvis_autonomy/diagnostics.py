"""Redacted diagnostics: never include token, hostname or installation ID."""
from homeassistant.core import HomeAssistant

from .coordinator import JarvisConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: JarvisConfigEntry) -> dict:
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        return {"loaded": False}
    status = coordinator.data
    return {
        "loaded": True,
        "connected": coordinator.last_update_success,
        "app_version": status.version if status else None,
        "bridge_api_version": status.api_version if status else None,
    }
