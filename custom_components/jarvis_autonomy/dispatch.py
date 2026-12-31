"""Deliver prompts to administrator-approved conversation agents or satellites."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from uuid import UUID

from homeassistant.core import HomeAssistant, callback
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.const import STATE_UNAVAILABLE, ATTR_SUPPORTED_FEATURES

from .api import BridgeError, TaskBridgeClient
from .const import SIGNAL_SETTINGS_UPDATED
from .render import async_render_prompt, PromptRenderError

_LOGGER = logging.getLogger(__name__)
START_CONVERSATION_FEATURE = 2  # HA Assist satellite feature bit; avoid importing optional components.


def valid_target(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"(conversation|assist_satellite|ai_task)\.[a-z0-9_]{1,100}", value) is not None


def valid_agent(value) -> bool:
    return valid_target(value) and value.startswith("conversation.")


def valid_ai_task(value) -> bool:
    return valid_target(value) and value.startswith("ai_task.")


def valid_block_sensor(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"binary_sensor\.[a-z0-9_]{1,100}", value) is not None


def valid_event_entity(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,50}\.[a-z0-9_]{1,100}", value) is not None


class PromptWorker:
    def __init__(self, hass: HomeAssistant, client: TaskBridgeClient, agent: str | None,
                 allowed_targets=(), block_sensor: str | None = None, allow_templates: bool = False,
                 default_ai_task: str | None = None, event_entities=(), *,
                 managed_settings: bool = False) -> None:
        self.hass, self.client = hass, client
        self._render_lock = asyncio.Lock()
        self._settings_lock = asyncio.Lock()
        self._managed_settings = managed_settings
        self._settings_synced_at = float("-inf")
        self._revision = None
        self._legacy_settings = {
            "conversation_agent": agent if valid_agent(agent) else None,
            "ai_task_entity": default_ai_task if valid_ai_task(default_ai_task) else None,
            "block_sensor": block_sensor if valid_block_sensor(block_sensor) else None,
            "allowed_targets": sorted({target for target in allowed_targets if valid_target(target)})[:100],
        }
        # Do not authorize anything from stale entry options before server initialization.
        self.agent = None if managed_settings else self._legacy_settings["conversation_agent"]
        self.default_ai_task = None if managed_settings else self._legacy_settings["ai_task_entity"]
        self.block_sensor = None if managed_settings else self._legacy_settings["block_sensor"]
        self.allow_templates = allow_templates
        self.allowed = set() if managed_settings else set(self._legacy_settings["allowed_targets"])
        self.allowed.update(target for target in (self.agent, self.default_ai_task) if target)
        # Legacy configuration lists never grant access to event state.
        self.event_entities: set[str] = set()
        self.watched_event_entities: set[str] = set()
        self._exposure_dirty = True
        self._exposure_refreshed_at = float("-inf")
        self._targets_dirty = True
        self._last_target_publish = float("-inf")

    @callback
    def async_seed_legacy_ai_task(self, option: str) -> None:
        """Preserve a prior HA select state only before backend initialization."""
        if self._revision is not None or self._settings_lock.locked():
            return
        allowed = set(self._legacy_settings["allowed_targets"])
        if self._legacy_settings["ai_task_entity"]:
            allowed.add(self._legacy_settings["ai_task_entity"])
        if option == "none":
            self._legacy_settings["ai_task_entity"] = None
        elif valid_ai_task(option) and option in allowed:
            self._legacy_settings["ai_task_entity"] = option

    @property
    def settings_available(self) -> bool:
        # A stalled or failed settings heartbeat cannot authorize actions indefinitely.
        return not self._managed_settings or time.monotonic() - self._settings_synced_at < 20

    @callback
    def _invalidate_settings(self) -> None:
        self._settings_synced_at = float("-inf")
        if self._managed_settings:
            self._revision = None
            self.agent = self.default_ai_task = self.block_sensor = None
            self.allowed = set()
            self.event_entities = set()
            self.watched_event_entities = set()
            self._exposure_dirty = True
            self._targets_dirty = True
            async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)

    @callback
    def _apply_settings(self, value) -> None:
        if (not isinstance(value, dict) or value.get("configured") is not True
                or type(value.get("revision")) is not int or value["revision"] < 0
                or value.get("templates_enabled") is not True):
            raise BridgeError("Invalid bridge settings.")
        for key, validator in (("conversation_agent", valid_agent), ("ai_task_entity", valid_ai_task),
                               ("block_sensor", valid_block_sensor)):
            if key not in value or (value[key] is not None and not validator(value[key])):
                raise BridgeError("Invalid bridge settings.")
        items = value.get("allowed_targets")
        if not isinstance(items, list) or len(items) > 100 or any(not valid_target(item) for item in items):
            raise BridgeError("Invalid bridge settings.")
        allowed = set(value["allowed_targets"])
        agent, ai_task, block = value["conversation_agent"], value["ai_task_entity"], value["block_sensor"]
        allowed.update(target for target in (agent, ai_task) if target)
        changed = (not self.settings_available or self._revision != value["revision"]
                   or (self.agent, self.default_ai_task, self.block_sensor, self.allowed)
                   != (agent, ai_task, block, allowed))
        self._settings_synced_at = time.monotonic()
        self._revision = value["revision"]
        self.agent, self.default_ai_task, self.block_sensor = agent, ai_task, block
        self.allowed = allowed
        self.allow_templates = True
        if changed:
            self._targets_dirty = True
            async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)

    async def async_sync_settings(self) -> None:
        """Load the authoritative configuration; seed an unconfigured app once."""
        async with self._settings_lock:
            try:
                value = await self.client.async_request("GET", "settings")
                if isinstance(value, dict) and value.get("configured") is False:
                    value = await self.client.async_request("PUT", "settings", self._legacy_settings)
                self._apply_settings(value)
                await self._async_sync_event_entities()
                if self._targets_dirty:
                    await self._async_publish_targets()
            except BridgeError:
                self._invalidate_settings()
                raise

    @callback
    def async_event_authorized(self, entity_id: str) -> bool:
        """Check the current Assist exposure for every event use; fail closed."""
        if not valid_event_entity(entity_id) or self.hass.states.get(entity_id) is None:
            return False
        try:
            return async_should_expose(self.hass, "conversation", entity_id) is True
        except (KeyError, AttributeError):
            # Home Assistant exposure storage may not yet exist during startup.
            return False

    @callback
    def async_exposure_changed(self) -> None:
        """Revoke local permissions immediately; refresh inventory on heartbeat."""
        self._exposure_dirty = True
        self.event_entities = {entity for entity in self.event_entities if self.async_event_authorized(entity)}
        self.watched_event_entities &= self.event_entities
        self._targets_dirty = True
        async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)

    async def _async_sync_event_entities(self) -> None:
        """Publish exposed IDs and subscribe only to enabled task dependencies."""
        if self._exposure_dirty or time.monotonic() - self._exposure_refreshed_at >= 60:
            exposed = sorted(state.entity_id for state in self.hass.states.async_all()
                             if self.async_event_authorized(state.entity_id))[:3000]
            if set(exposed) != self.event_entities:
                self.event_entities = set(exposed)
                self._targets_dirty = True
            self._exposure_dirty = False
            self._exposure_refreshed_at = time.monotonic()
        value = await self.client.async_request("GET", "tasks/event-entities")
        if not isinstance(value, dict) or not isinstance(value.get("entity_ids"), list):
            raise BridgeError("Invalid event subscription inventory.")
        ids = value["entity_ids"]
        if len(ids) > 3000 or any(not valid_event_entity(item) for item in ids):
            raise BridgeError("Invalid event subscription inventory.")
        watched = {entity for entity in ids if entity in self.event_entities
                   and self.async_event_authorized(entity)}
        if watched != self.watched_event_entities:
            self.watched_event_entities = watched
            async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)

    async def async_update_settings(self, changes: dict) -> None:
        """Persist a HA select change and consume the server's resulting revision."""
        async with self._settings_lock:
            if not self.settings_available:
                raise BridgeError("Settings unavailable.")
            try:
                value = await self.client.async_request("PATCH", "settings", {**changes, "revision": self._revision})
                self._apply_settings(value)
                if self._targets_dirty:
                    await self._async_publish_targets()
            except BridgeError:
                self._invalidate_settings()
                raise

    async def async_publish_entities(self) -> None:
        """Share entity identifiers and display names, never states or attributes."""
        states = [state for state in self.hass.states.async_all() if valid_event_entity(state.entity_id)]
        states.sort(key=lambda state: (not (valid_target(state.entity_id) or valid_block_sensor(state.entity_id)), state.entity_id))
        entities = [{"entity_id": state.entity_id, "name": str(state.name or state.entity_id)[:150]} for state in states[:3000]]
        # Refresh native select options on the same cadence as the app catalog.
        async_dispatcher_send(self.hass, SIGNAL_SETTINGS_UPDATED)
        await self.client.async_request("PUT", "settings/entities", {"entities": entities})

    async def _render(self, template, variables):
        async with self._render_lock:
            return await async_render_prompt(self.hass, template, variables)

    async def async_publish_targets(self) -> None:
        async with self._settings_lock:
            if self.settings_available:
                await self._async_publish_targets()

    async def _async_publish_targets(self) -> None:
        await self.client.async_request("PUT", "dispatch/targets", {
            "default_agent": self.agent, "targets": sorted(self.allowed), "templates_enabled": self.allow_templates,
            "default_ai_task": self.default_ai_task, "event_entities": sorted(self.event_entities)})
        self._targets_dirty = False
        self._last_target_publish = time.monotonic()

    async def async_poll_once(self) -> None:
        if not self.settings_available:
            return
        job = await self.client.async_request("POST", "dispatch/next")
        if job is None:
            return
        if not isinstance(job, dict):
            raise BridgeError("Invalid dispatch response.")
        try:
            run_id = str(UUID(job["run_id"]))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise BridgeError("Invalid dispatch identifier.") from exc
        prompt, deadline = job.get("prompt"), job.get("expires_at")
        target = (self.default_ai_task if job.get("use_default_ai_task") is True else job.get("target") or self.agent)
        approved_event = not job.get("event_entity") or self.async_event_authorized(job["event_entity"])
        result = {"ok": False}
        state = self.hass.states.get(target) if valid_target(target) else None
        if (self.settings_available and approved_event and job.get("template") is not None and state is not None and target in self.allowed
                and state.state != STATE_UNAVAILABLE):
            try:
                if self.allow_templates and prompt is None and type(deadline) is int and 1 < deadline - time.time() <= 60:
                    prompt = await self._render(job["template"], job.get("variables", {}))
                else:
                    prompt = None
                    result["error"] = "template_disabled"
            except PromptRenderError as exc:
                prompt = None
                result["error"] = exc.code
            except Exception:
                prompt = None
                result["error"] = "template_invalid"
        # Rendering can yield to a settings sync. Re-evaluate the current
        # destination, allowlist and state before calling any HA action.
        current_target = (self.default_ai_task if job.get("use_default_ai_task") is True else job.get("target") or self.agent)
        state = self.hass.states.get(target) if valid_target(target) else None
        if (self.settings_available and target == current_target and approved_event
                and (not job.get("event_entity") or self.async_event_authorized(job["event_entity"]))
                and state is not None and target in self.allowed and state.state != STATE_UNAVAILABLE
                and isinstance(prompt, str) and 0 < len(prompt.strip()) <= 3000
                and type(deadline) is int and 1 < deadline - time.time() <= 60):
            try:
                async with asyncio.timeout(min(45, deadline - time.time() - 1)):
                    if valid_agent(target) and self.hass.services.has_service("conversation", "process"):
                        answer = await self.hass.services.async_call("conversation", "process",
                            {"text": prompt, "agent_id": target}, blocking=True, return_response=True)
                        response = answer.get("response", {}) if isinstance(answer, dict) else {}
                        if response.get("response_type") not in (None, "error"):
                            speech = (response.get("speech") or {}).get("plain", {}).get("speech")
                            result["ok"] = True
                            if isinstance(speech, str):
                                result["output"] = speech[:4000]
                    elif valid_ai_task(target) and self.hass.services.has_service("ai_task", "generate_data"):
                        # Data generation only; never send attachments or a custom LLM API.
                        answer = await self.hass.services.async_call("ai_task", "generate_data",
                            {"entity_id": target, "task_name": "Jarvis Autonomy scheduled prompt", "instructions": prompt},
                            blocking=True, return_response=True)
                        if isinstance(answer, dict) and isinstance(answer.get("data"), str):
                            result = {"ok": True, "output": answer["data"][:4000]}
                    elif target.startswith("assist_satellite."):
                        message = job.get("message")
                        blocked = self.block_sensor and not self.hass.states.is_state(self.block_sensor, "off")
                        # START_CONVERSATION flag (2); never interrupt a busy satellite.
                        if (not blocked and state.state == "idle" and state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & START_CONVERSATION_FEATURE
                                and isinstance(message, str) and 0 < len(message.strip()) <= 1000
                                and self.hass.services.has_service("assist_satellite", "start_conversation")):
                            await self.hass.services.async_call("assist_satellite", "start_conversation",
                                {"entity_id": target, "start_message": message, "extra_system_prompt": prompt}, blocking=True)
                            result = {"ok": True}
            except Exception:
                _LOGGER.debug("Conversation prompt did not complete successfully")
        await self.client.async_request("POST", f"dispatch/{run_id}/result", result)

    async def async_run(self) -> None:
        last_entities = float("-inf")
        while True:
            try:
                if self._managed_settings:
                    await self.async_sync_settings()
                    if time.monotonic() - last_entities >= 60:
                        try:
                            await self.async_publish_entities()
                            last_entities = time.monotonic()
                        except BridgeError:
                            _LOGGER.debug("Jarvis entity inventory unavailable")
                if self._targets_dirty or time.monotonic() - self._last_target_publish >= 60:
                    await self.async_publish_targets()
                await self.async_poll_once()
            except BridgeError:
                _LOGGER.debug("Task dispatch bridge is unavailable")
            await asyncio.sleep(5)

    async def async_render_once(self) -> None:
        job = await self.client.async_request("POST", "render/next")
        if job is None:
            return
        if not isinstance(job, dict):
            raise BridgeError("Invalid render job")
        try:
            run_id = str(UUID(job["run_id"]))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise BridgeError("Invalid render identifier") from exc
        result = {"ok": False}
        deadline = job.get("expires_at")
        if self.settings_available and self.allow_templates and type(deadline) is int and 1 < deadline - time.time() <= 20:
            try:
                result = {"ok": True, "output": await self._render(job.get("template"), job.get("variables", {}))}
            except PromptRenderError as exc:
                result["error"] = exc.code
            except Exception:
                result["error"] = "template_invalid"
                _LOGGER.debug("Prompt template could not be rendered")
        await self.client.async_request("POST", f"render/{run_id}/result", result)

    async def async_render_loop(self) -> None:
        while True:
            try:
                # This separate loop keeps settings fresh even during a long conversation.
                if self._managed_settings and time.monotonic() - self._settings_synced_at >= 5:
                    await self.async_sync_settings()
                if self.settings_available:
                    await self.async_render_once()
            except BridgeError:
                _LOGGER.debug("Prompt render bridge unavailable")
            await asyncio.sleep(5)
