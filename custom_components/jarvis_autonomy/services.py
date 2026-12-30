"""Native task actions; configuration-changing actions require HA admin access."""
from __future__ import annotations

from uuid import UUID

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .api import BridgeError
from .const import DOMAIN

GET_STATUS = "get_status"
ENTRY = {vol.Required(ATTR_CONFIG_ENTRY_ID): cv.string}


def _task_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise vol.Invalid("Invalid task ID") from exc


DEFINITION = {
    vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=120)),
    vol.Required("schedule"): dict,
    vol.Optional("misfire", default="skip"): vol.In(("skip", "run_once")),
    vol.Optional("script"): cv.entity_id,
}
ID = {vol.Required("task_id"): _task_id}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register once even if no app has been configured."""

    def coordinator(call):
        entry = hass.config_entries.async_get_entry(call.data[ATTR_CONFIG_ENTRY_ID])
        if entry is None or entry.domain != DOMAIN or entry.state != ConfigEntryState.LOADED:
            raise ServiceValidationError("Select a loaded Jarvis Autonomy configuration.")
        return entry.runtime_data

    async def async_get_status(call: ServiceCall) -> ServiceResponse:
        co = coordinator(call)
        status = co.data
        return {"connected": co.last_update_success, "app_version": status.version,
                "bridge_api_version": status.api_version}

    hass.services.async_register(DOMAIN, GET_STATUS, async_get_status,
        schema=vol.Schema(ENTRY), supports_response=SupportsResponse.ONLY)

    def task_handler(method: str, path_template: str, *, definition=False, enabled=False):
        async def handle(call: ServiceCall) -> ServiceResponse | None:
            co = coordinator(call)
            client = co.task_client
            if client is None:
                raise ServiceValidationError("Configure the separate task token in integration options.")
            body = None
            if definition:
                body = {key: call.data[key] for key in ("name", "schedule", "misfire", "script") if key in call.data}
                script = body.get("script")
                if script is not None and script not in co.allowed_scripts:
                    raise ServiceValidationError("Select a script approved in integration options.")
            elif enabled:
                body = {"enabled": call.data["enabled"]}
            path = path_template.format(**call.data)
            try:
                result = await client.async_request(method, path, body)
            except BridgeError as exc:
                raise HomeAssistantError(str(exc)) from exc
            if method == "POST" and path.endswith("/runs") and isinstance(result, dict) and result.get("status") != "succeeded":
                raise HomeAssistantError("Task execution did not succeed. Check execution history.")
            if call.return_response:
                return {"tasks" if path_template.startswith("tasks?") else "runs": result} if isinstance(result, list) else result or {}
            return None
        return handle

    actions = {
        "create_task": ("POST", "tasks", DEFINITION, True, False, SupportsResponse.OPTIONAL),
        "update_task": ("PUT", "tasks/{task_id}", ID | DEFINITION, True, False, SupportsResponse.OPTIONAL),
        "set_task_enabled": ("PATCH", "tasks/{task_id}/enabled", ID | {vol.Required("enabled"): cv.boolean}, False, True, SupportsResponse.OPTIONAL),
        "delete_task": ("DELETE", "tasks/{task_id}", ID, False, False, SupportsResponse.NONE),
        "run_task": ("POST", "tasks/{task_id}/runs", ID, False, False, SupportsResponse.OPTIONAL),
        "get_task": ("GET", "tasks/{task_id}", ID, False, False, SupportsResponse.ONLY),
        "list_tasks": ("GET", "tasks?limit={limit}&offset={offset}", {
            vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=100)),
            vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0, max=1000))}, False, False, SupportsResponse.ONLY),
        "get_task_runs": ("GET", "tasks/{task_id}/runs?limit={limit}&offset={offset}", ID | {
            vol.Optional("limit", default=50): vol.All(int, vol.Range(min=1, max=100)),
            vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0, max=100))}, False, False, SupportsResponse.ONLY),
    }
    for action, (method, path, fields, definition, enabled, response) in actions.items():
        async_register_admin_service(hass, DOMAIN, action,
            task_handler(method, path, definition=definition, enabled=enabled),
            schema=vol.Schema(ENTRY | fields), supports_response=response)
