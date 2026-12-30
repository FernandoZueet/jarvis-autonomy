"""Read-only native actions for the integration."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN

GET_STATUS = "get_status"


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register once even if no app has been configured."""

    async def async_get_status(call: ServiceCall) -> ServiceResponse:
        entry = hass.config_entries.async_get_entry(call.data[ATTR_CONFIG_ENTRY_ID])
        if entry is None or entry.domain != DOMAIN or entry.state != ConfigEntryState.LOADED:
            raise ServiceValidationError("Select a loaded Jarvis Autonomy configuration.")
        coordinator = entry.runtime_data
        status = coordinator.data
        return {
            "connected": coordinator.last_update_success,
            "app_version": status.version,
            "bridge_api_version": status.api_version,
        }

    hass.services.async_register(
        DOMAIN,
        GET_STATUS,
        async_get_status,
        schema=vol.Schema({vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
