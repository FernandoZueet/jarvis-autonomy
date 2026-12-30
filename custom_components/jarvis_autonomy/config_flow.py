"""Configuration, reconfiguration and reauthentication."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload, SOURCE_REAUTH, SOURCE_RECONFIGURE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType, EntitySelector, EntitySelectorConfig

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeVersionError, TaskBridgeClient, normalize_host, validate_token
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, CONF_TASK_TOKEN, CONF_CONVERSATION_AGENT, CONF_ALLOWED_TARGETS, CONF_BLOCK_SENSOR, CONF_ALLOW_TEMPLATES, CONF_AI_TASK_ENTITY, CONF_ALLOWED_EVENT_ENTITIES, DEFAULT_APP_HOST, DOMAIN
from .dispatch import valid_agent, valid_target, valid_ai_task, valid_event_entity


class JarvisConfigFlow(ConfigFlow, domain=DOMAIN):
    """Validate the connection before storing its configuration."""

    VERSION = 1

    @staticmethod
    def async_get_options_flow(config_entry):
        return JarvisOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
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
    """Explicitly opt in to task access and choose the default conversation agent."""

    async def async_step_init(self, user_input=None):
        errors = {}
        entry = self.config_entry
        if user_input is not None:
            token = user_input.get(CONF_TASK_TOKEN, "").strip()
            agent = user_input.get(CONF_CONVERSATION_AGENT, "")
            targets = user_input.get(CONF_ALLOWED_TARGETS, [])
            block_sensor = user_input.get(CONF_BLOCK_SENSOR, "")
            allow_templates = user_input.get(CONF_ALLOW_TEMPLATES, False)
            default_ai_task = user_input.get(CONF_AI_TASK_ENTITY, "")
            event_entities = user_input.get(CONF_ALLOWED_EVENT_ENTITIES, [])
            try:
                if default_ai_task and (not valid_ai_task(default_ai_task) or not token):
                    raise ValueError("Invalid default AI Task entity")
                if not isinstance(event_entities, list) or len(event_entities) > 100 or any(not valid_event_entity(item) for item in event_entities) or (event_entities and not token):
                    raise ValueError("Invalid event entity allowlist")
                if allow_templates and not token:
                    raise ValueError("Template rendering requires task token")
                if block_sensor and (not isinstance(block_sensor, str) or not block_sensor.startswith("binary_sensor.")):
                    raise ValueError("Invalid block sensor")
                if not isinstance(targets, list) or len(targets) > 100 or any(not valid_target(item) for item in targets) or (targets and not token):
                    raise ValueError("Invalid allowed targets")
                if token:
                    validate_token(token)
                    if token == entry.data[CONF_BRIDGE_TOKEN]:
                        raise ValueError("Tokens must differ")
                if agent and (not valid_agent(agent) or not token):
                    raise ValueError("Invalid conversation agent")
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
                        CONF_TASK_TOKEN: token, CONF_CONVERSATION_AGENT: agent, CONF_ALLOWED_TARGETS: targets, CONF_BLOCK_SENSOR: block_sensor, CONF_ALLOW_TEMPLATES: allow_templates,
                        CONF_AI_TASK_ENTITY: default_ai_task, CONF_ALLOWED_EVENT_ENTITIES: event_entities})
        defaults = user_input if user_input is not None else entry.options
        return self.async_show_form(step_id="init", errors=errors, data_schema=vol.Schema({
            vol.Optional(CONF_TASK_TOKEN, description={"suggested_value": defaults.get(CONF_TASK_TOKEN, "")}):
                TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Optional(CONF_CONVERSATION_AGENT, description={"suggested_value": defaults.get(CONF_CONVERSATION_AGENT, "")}):
                EntitySelector(EntitySelectorConfig(domain="conversation")),
            vol.Optional(CONF_ALLOWED_TARGETS, description={"suggested_value": defaults.get(CONF_ALLOWED_TARGETS, [])}):
                EntitySelector(EntitySelectorConfig(domain=["conversation", "assist_satellite", "ai_task"], multiple=True)),
            vol.Optional(CONF_AI_TASK_ENTITY, description={"suggested_value": defaults.get(CONF_AI_TASK_ENTITY, "")}):
                EntitySelector(EntitySelectorConfig(domain="ai_task")),
            vol.Optional(CONF_ALLOWED_EVENT_ENTITIES, description={"suggested_value": defaults.get(CONF_ALLOWED_EVENT_ENTITIES, [])}):
                EntitySelector(EntitySelectorConfig(multiple=True)),
            vol.Optional(CONF_BLOCK_SENSOR, description={"suggested_value": defaults.get(CONF_BLOCK_SENSOR, "")}):
                EntitySelector(EntitySelectorConfig(domain="binary_sensor")),
            vol.Optional(CONF_ALLOW_TEMPLATES, default=defaults.get(CONF_ALLOW_TEMPLATES, False)): bool,
        }))
