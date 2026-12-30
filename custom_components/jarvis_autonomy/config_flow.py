"""Discover the installed app through Home Assistant Supervisor."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, SOURCE_REAUTH, SOURCE_RECONFIGURE
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import BridgeAuthError, BridgeClient, BridgeError, BridgeVersionError
from .const import CONF_APP_HOST, CONF_BRIDGE_TOKEN, DOMAIN
from .discovery import DiscoveryLookupError, async_find_app, discovery_data


class JarvisConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return await self._async_connection_step("user", user_input)

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        try:
            identity, data = discovery_data(discovery_info.slug, discovery_info.config)
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.async_abort(reason="invalid_discovery")
        await self.async_set_unique_id(identity)
        # Existing entries migrate on reload. A discovered duplicate cannot create an entry.
        self._abort_if_unique_id_configured()
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        self._discovered = (identity, data)
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        return await self._async_connection_step("confirm", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._async_connection_step("reconfigure", user_input)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._async_connection_step("reauth_confirm", user_input)

    async def _async_connection_step(self, step_id, user_input):
        existing = self._get_reauth_entry() if self.source == SOURCE_REAUTH else (
            self._get_reconfigure_entry() if self.source == SOURCE_RECONFIGURE else None)
        errors = {}
        if user_input is not None:
            try:
                found = getattr(self, "_discovered", None) or await async_find_app(
                    self.hass, identity=existing.unique_id if existing else None, report_errors=True)
            except DiscoveryLookupError as exc:
                return self.async_show_form(step_id=step_id, data_schema=vol.Schema({}),
                                            errors={"base": str(exc)})
            if found is None:
                errors["base"] = "app_not_found"
            else:
                identity, data = found
                try:
                    client = BridgeClient(async_get_clientsession(self.hass), data[CONF_APP_HOST], data[CONF_BRIDGE_TOKEN])
                    status = await client.async_get_status()
                    if status.instance_id != identity:
                        return self.async_abort(reason="unique_id_mismatch")
                except BridgeAuthError:
                    errors["base"] = "invalid_auth"
                except BridgeVersionError:
                    errors["base"] = "unsupported_version"
                except BridgeError:
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(identity)
                    if existing:
                        self._abort_if_unique_id_mismatch()
                        return self.async_update_reload_and_abort(existing, data_updates=data)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title="Jarvis Autonomy", data=data)
        return self.async_show_form(step_id=step_id, data_schema=vol.Schema({}), errors=errors)
