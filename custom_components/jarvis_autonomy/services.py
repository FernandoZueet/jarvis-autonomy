"""Native task actions; configuration-changing actions require HA admin access."""
from __future__ import annotations

from uuid import UUID
from urllib.parse import urlencode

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
    vol.Optional("prompt"): vol.All(cv.string, vol.Length(min=1, max=8000)),
    vol.Optional("prompt_slug"): vol.Match(r"^[a-z][a-z0-9_]{0,99}$"),
    vol.Optional("variables"): dict,
    vol.Optional("target"): cv.entity_id,
    vol.Optional("message"): vol.All(cv.string, vol.Length(min=1, max=1000)),
    vol.Optional("use_default_ai_task"): cv.boolean,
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

    def task_handler(method: str, path_template: str, *, definition=False, enabled=False, body_fields=None, query_fields=(), list_key=None):
        async def handle(call: ServiceCall) -> ServiceResponse | None:
            co = coordinator(call)
            client = co.task_client
            if client is None:
                raise ServiceValidationError("Reload the Jarvis Autonomy integration and check app discovery.")
            body = None
            if body_fields is not None:
                body = {key: call.data[key] for key in body_fields if key in call.data}
            elif definition:
                body = {key: call.data[key] for key in ("name", "schedule", "misfire", "prompt", "target", "message", "prompt_slug", "variables", "use_default_ai_task") if key in call.data}
            elif enabled:
                body = {"enabled": call.data["enabled"]}
            path = path_template.format(**call.data)
            if query_fields:
                query = {key: str(call.data[key]).lower() if isinstance(call.data[key], bool) else call.data[key]
                         for key in query_fields if key in call.data}
                if query:
                    path += "?" + urlencode(query)
            try:
                result = await client.async_request(method, path, body)
            except BridgeError as exc:
                raise HomeAssistantError(str(exc)) from exc
            if method == "POST" and path.endswith("/runs") and isinstance(result, dict) and result.get("status") != "succeeded":
                raise HomeAssistantError("Task execution did not succeed. Check execution history.")
            if call.return_response:
                return {(list_key or ("tasks" if path_template.startswith("tasks?") else "prompts" if path_template == "prompts" else "revisions" if path_template.endswith("/revisions") else "runs")): result} if isinstance(result, list) else result or {}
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

    # Module actions use the same capability token and administrator check.
    page = {
        vol.Optional("limit", default=20): vol.All(int, vol.Range(min=1, max=50)),
        vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0, max=1000)),
    }
    memory_id = {vol.Required("memory_id"): _task_id}
    memory_fields = {
        vol.Required("title"): vol.All(cv.string, vol.Length(min=1, max=120)),
        vol.Required("content"): vol.All(cv.string, vol.Length(min=1, max=4000)),
        vol.Optional("category"): vol.All(cv.string, vol.Length(max=64)),
        vol.Optional("tags"): vol.All([vol.All(cv.string, vol.Length(min=1, max=32))], vol.Length(max=10)),
        vol.Optional("expires_at"): vol.Any(None, int),
        vol.Optional("mcp_enabled"): cv.boolean,
    }
    memory_keys = ("title", "content", "category", "tags", "expires_at", "mcp_enabled")
    feed_id = {vol.Required("feed_id"): _task_id}
    article_id = {vol.Required("article_id"): _task_id}
    feed_fields = {
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=120)),
        vol.Required("url"): vol.All(cv.string, vol.Length(min=1, max=2048)),
        vol.Optional("interval_minutes"): vol.All(int, vol.Range(min=5, max=1440)),
        vol.Optional("retention_days"): vol.All(int, vol.Range(min=1, max=90)),
        vol.Optional("daily_cleanup"): cv.boolean,
        vol.Optional("daily_cleanup_timezone"): vol.Any(None, vol.All(cv.string, vol.Length(min=1, max=100))),
        vol.Optional("enabled"): cv.boolean,
        vol.Optional("mcp_enabled"): cv.boolean,
    }
    feed_keys = ("name", "url", "interval_minutes", "retention_days", "daily_cleanup", "daily_cleanup_timezone", "enabled", "mcp_enabled")
    optional = SupportsResponse.OPTIONAL
    only = SupportsResponse.ONLY
    none = SupportsResponse.NONE
    module_actions = {
        "create_memory": ("POST", "memory", memory_fields, memory_keys, (), None, optional),
        "update_memory": ("PUT", "memory/{memory_id}", memory_id | memory_fields | {vol.Required("revision"): vol.All(int, vol.Range(min=1))}, memory_keys + ("revision",), (), None, optional),
        "delete_memory": ("DELETE", "memory/{memory_id}", memory_id, None, (), None, none),
        "get_memory": ("GET", "memory/{memory_id}", memory_id, None, (), None, only),
        "list_memory": ("GET", "memory", {vol.Optional("offset", default=0): vol.All(int, vol.Range(min=0, max=1000)), vol.Optional("limit", default=20): vol.All(int, vol.Range(min=1, max=30)), vol.Optional("query"): vol.All(cv.string, vol.Length(max=200)), vol.Optional("category"): vol.All(cv.string, vol.Length(max=64)), vol.Optional("tag"): vol.All(cv.string, vol.Length(max=32))},
                        None, ("query", "category", "tag", "limit", "offset"), "memories", only),
        "create_feed": ("POST", "news/feeds", feed_fields, feed_keys, (), None, optional),
        "update_feed": ("PUT", "news/feeds/{feed_id}", feed_id | feed_fields, feed_keys, (), None, optional),
        "delete_feed": ("DELETE", "news/feeds/{feed_id}", feed_id, None, (), None, none),
        "get_feed": ("GET", "news/feeds/{feed_id}", feed_id, None, (), None, only),
        "export_feeds": ("GET", "news/export", {}, None, (), None, only),
        "import_feeds": ("POST", "news/import", {vol.Required("opml"): vol.All(cv.string, vol.Length(min=1, max=24576))}, ("opml",), (), None, optional),
        "list_feeds": ("GET", "news/feeds", {}, None, (), "feeds", only),
        "refresh_feed": ("POST", "news/feeds/{feed_id}/refresh", feed_id, None, (), None, optional),
        "list_news": ("GET", "news/articles", page | {
            vol.Optional("query"): cv.string, vol.Optional("feed_id"): _task_id,
            vol.Optional("unread"): cv.boolean, vol.Optional("favorites"): cv.boolean},
            None, ("query", "feed_id", "unread", "favorites", "limit", "offset"), "articles", only),
        "get_news_article": ("GET", "news/articles/{article_id}", article_id, None, (), None, only),
        "update_news_article": ("PATCH", "news/articles/{article_id}", article_id | {
            vol.Optional("read"): cv.boolean, vol.Optional("favorite"): cv.boolean},
            ("read", "favorite"), (), None, optional),
    }
    for action, (method, path, fields, body_fields, query_fields, list_key, response) in module_actions.items():
        async_register_admin_service(hass, DOMAIN, action,
            task_handler(method, path, body_fields=body_fields, query_fields=query_fields, list_key=list_key),
            schema=vol.Schema(fields), supports_response=response)
