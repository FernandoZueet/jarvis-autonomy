"""Configuration, reconfiguration and reauthentication."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload, SOURCE_REAUTH, SOURCE_RECONFIGURE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType, EntitySelector, EntitySelectorConfig

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeVersionError, TaskBridgeClient, normalize_host, validate_token
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, CONF_ALLOWED_SCRIPTS, DEFAULT_APP_HOST, DOMAIN
from .dispatch import valid_script


class JarvisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Validate the connection before storing its configuration."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return JarvisOptionsFlow()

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


class JarvisOptionsFlow(OptionsFlowWithReload):
    """Explicitly opt in to task access and choose exact approved scripts."""

    async def async_step_init(self, user_input=None):
        errors = {}
        entry = self.config_entry
        if user_input is not None:
            token = user_input.get(CONF_TASK_TOKEN, "").strip()
            scripts = user_input.get(CONF_ALLOWED_SCRIPTS, [])
            try:
                if token:
                    validate_token(token)
                    if token == entry.data[CONF_BRIDGE_TOKEN]:
                        raise ValueError("Tokens must differ")
                if len(scripts) > 100 or any(not valid_script(script) for script in scripts) or (scripts and not token):
                    raise ValueError("Invalid script permission")
            except ValueError:
                errors["base"] = "invalid_task_options"
            else:
                if token:
                    client = TaskBridgeClient(async_get_clientsession(self.hass), entry.data[CONF_APP_HOST],
                                              token, entry.unique_id)
                    try:
                        await client.async_request("GET", "tasks?limit=1")
                    except BridgeError:
                        errors["base"] = "invalid_task_connection"
                if not errors:
                    return self.async_create_entry(title="", data={
                        CONF_TASK_TOKEN: token, CONF_ALLOWED_SCRIPTS: sorted(set(scripts))})
        defaults = user_input if user_input is not None else entry.options
        return self.async_show_form(step_id="init", errors=errors, data_schema=vol.Schema({
            vol.Optional(CONF_TASK_TOKEN, description={"suggested_value": defaults.get(CONF_TASK_TOKEN, "")}):
                TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Optional(CONF_ALLOWED_SCRIPTS, default=defaults.get(CONF_ALLOWED_SCRIPTS, [])):
                EntitySelector(EntitySelectorConfig(domain="script", multiple=True)),
        }))
