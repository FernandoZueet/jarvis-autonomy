"""Native task actions; configuration-changing actions require HA admin access."""
from __future__ import annotations

from uuid import UUID

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .api import BridgeError
from .const import DOMAIN

GET_STATUS = "get_status"
ENTRY = {}


def _task_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise vol.Invalid("Invalid task ID") from exc


DEFINITION = {
    vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=120)),
    vol.Required("schedule"): dict,
    vol.Optional("misfire", default="skip"): vol.In(("skip", "run_once")),
    vol.Optional("prompt"): vol.All(cv.string, vol.Length(min=1, max=3000)),
    vol.Optional("prompt_slug"): vol.Match(r"^[a-z][a-z0-9_]{0,99}$"),
    vol.Optional("variables"): dict,
    vol.Optional("target"): cv.entity_id,
    vol.Optional("message"): vol.All(cv.string, vol.Length(min=1, max=1000)),
}
ID = {vol.Required("task_id"): _task_id}
SLUG = {vol.Required("slug"): vol.Match(r"^[a-z][a-z0-9_]{0,99}$")}
PROMPT_DEFINITION = {
    vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=120)),
    vol.Optional("description", default=""): vol.All(cv.string, vol.Length(max=500)),
    vol.Required("template"): vol.All(cv.string, vol.Length(min=1, max=8000)),
    vol.Optional("mcp_enabled", default=False): cv.boolean,
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register once even if no app has been configured."""

    def coordinator(call):
        entries = [entry for entry in hass.config_entries.async_entries(DOMAIN) if entry.state == ConfigEntryState.LOADED]
        if len(entries) != 1:
            raise ServiceValidationError("Exactly one loaded Jarvis Autonomy configuration is required.")
        return entries[0].runtime_data

    async def async_get_status(call: ServiceCall) -> ServiceResponse:
        co = coordinator(call)
        status = co.data
        return {"connected": co.last_update_success, "app_version": status.version,
                "bridge_api_version": status.api_version}

    hass.services.async_register(DOMAIN, GET_STATUS, async_get_status,
        schema=vol.Schema(ENTRY), supports_response=SupportsResponse.ONLY)

    def task_handler(method: str, path_template: str, *, definition=False, enabled=False, body_fields=None):
        async def handle(call: ServiceCall) -> ServiceResponse | None:
            co = coordinator(call)
            client = co.task_client
            if client is None:
                raise ServiceValidationError("Configure the separate task token in integration options.")
            body = None
            if body_fields is not None:
                body = {key: call.data[key] for key in body_fields if key in call.data}
            elif definition:
                body = {key: call.data[key] for key in ("name", "schedule", "misfire", "prompt", "target", "message", "prompt_slug", "variables") if key in call.data}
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
                return {("tasks" if path_template.startswith("tasks?") else "prompts" if path_template == "prompts" else "revisions" if path_template.endswith("/revisions") else "runs"): result} if isinstance(result, list) else result or {}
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

    prompt_actions = {
        "create_prompt": ("POST", "prompts", SLUG | PROMPT_DEFINITION,
                          ("slug", "name", "description", "template", "mcp_enabled"), SupportsResponse.OPTIONAL),
        "update_prompt": ("PUT", "prompts/{slug}", SLUG | PROMPT_DEFINITION | {vol.Required("revision"): vol.All(int, vol.Range(min=1))},
                          ("name", "description", "template", "mcp_enabled", "revision"), SupportsResponse.OPTIONAL),
        "delete_prompt": ("DELETE", "prompts/{slug}", SLUG, None, SupportsResponse.NONE),
        "get_prompt": ("GET", "prompts/{slug}", SLUG, None, SupportsResponse.ONLY),
        "list_prompts": ("GET", "prompts", {}, None, SupportsResponse.ONLY),
        "render_prompt": ("POST", "prompts/{slug}/render", SLUG | {vol.Optional("variables", default={}): dict},
                          ("variables",), SupportsResponse.ONLY),
        "get_prompt_revisions": ("GET", "prompts/{slug}/revisions", SLUG, None, SupportsResponse.ONLY),
    }
    for action, (method, path, fields, body_fields, response) in prompt_actions.items():
        async_register_admin_service(hass, DOMAIN, action,
            task_handler(method, path, body_fields=body_fields),
            schema=vol.Schema(fields), supports_response=response)
