"""Configuration, reconfiguration and reauthentication."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, SOURCE_REAUTH, SOURCE_RECONFIGURE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeVersionError, normalize_host, validate_token
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, DEFAULT_APP_HOST, DOMAIN


class JarvisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Validate the connection before storing its configuration."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_connection_step("user", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_connection_step("reconfigure", user_input)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._async_connection_step("reauth_confirm", user_input)

    async def _async_connection_step(self, step_id: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        existing = self._get_reauth_entry() if self.source == SOURCE_REAUTH else (
            self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None
        )
        host = existing.data[CONF_APP_HOST] if existing else DEFAULT_APP_HOST
        if user_input is not None:
            host = user_input[CONF_APP_HOST]
            try:
                normalized_host = normalize_host(host)
                token = validate_token(user_input[CONF_BRIDGE_TOKEN])
            except ValueError:
                errors["base"] = "invalid_input"
            else:
                client = BridgeClient(async_get_clientsession(self.hass), normalized_host, token)
                try:
                    status = await client.async_get_status()
                except BridgeAuthError:
                    errors["base"] = "invalid_auth"
                except BridgeVersionError:
                    errors["base"] = "unsupported_version"
                except BridgeError:
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(status.instance_id)
                    data = {CONF_APP_HOST: normalized_host, CONF_BRIDGE_TOKEN: token}
                    if existing is not None:
                        self._abort_if_unique_id_mismatch()
                        return self.async_update_reload_and_abort(existing, data_updates=data)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title="Jarvis Autonomy", data=data)

        schema = vol.Schema({
            vol.Required(CONF_APP_HOST, default=host): TextSelector(),
            vol.Required(CONF_BRIDGE_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
        })
        return self.async_show_form(step_id=step_id, data_schema=schema, errors=errors)
