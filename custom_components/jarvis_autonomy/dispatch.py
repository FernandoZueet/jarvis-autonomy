"""Deliver prompts to administrator-approved conversation agents or satellites."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from uuid import UUID

from homeassistant.core import HomeAssistant
from homeassistant.const import STATE_UNAVAILABLE, ATTR_SUPPORTED_FEATURES

from .api import BridgeError, TaskBridgeClient
from .render import async_render_prompt, PromptRenderError

_LOGGER = logging.getLogger(__name__)
START_CONVERSATION_FEATURE = 2  # HA Assist satellite feature bit; avoid importing optional components.


def valid_target(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"(conversation|assist_satellite|ai_task)\.[a-z0-9_]{1,100}", value) is not None


def valid_agent(value) -> bool:
    return valid_target(value) and value.startswith("conversation.")


def valid_ai_task(value) -> bool:
    return valid_target(value) and value.startswith("ai_task.")


def valid_event_entity(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,50}\.[a-z0-9_]{1,100}", value) is not None


class PromptWorker:
    def __init__(self, hass: HomeAssistant, client: TaskBridgeClient, agent: str | None,
                 allowed_targets=(), block_sensor: str | None = None, allow_templates: bool = False,
                 default_ai_task: str | None = None, event_entities=()) -> None:
        self.hass, self.client = hass, client
        self.block_sensor = block_sensor
        self.allow_templates = allow_templates
        self._render_lock = asyncio.Lock()
        self.agent = agent if valid_agent(agent) else None
        self.allowed = {target for target in allowed_targets if valid_target(target)}
        if self.agent:
            self.allowed.add(self.agent)
        self.default_ai_task = default_ai_task if valid_ai_task(default_ai_task) else None
        if self.default_ai_task:
            self.allowed.add(self.default_ai_task)
        self.event_entities = {entity for entity in event_entities if valid_event_entity(entity)}

    async def _render(self, template, variables):
        async with self._render_lock:
            return await async_render_prompt(self.hass, template, variables)

    async def async_publish_targets(self) -> None:
        await self.client.async_request("PUT", "dispatch/targets", {
            "default_agent": self.agent, "targets": sorted(self.allowed), "templates_enabled": self.allow_templates,
            "default_ai_task": self.default_ai_task, "event_entities": sorted(self.event_entities)})

    async def async_poll_once(self) -> None:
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
        approved_event = not job.get("event_entity") or job["event_entity"] in self.event_entities
        result = {"ok": False}
        state = self.hass.states.get(target) if valid_target(target) else None
        if (approved_event and job.get("template") is not None and state is not None and target in self.allowed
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
        if (approved_event and state is not None and target in self.allowed and state.state != STATE_UNAVAILABLE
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
        last_publish = float("-inf")
        while True:
            try:
                if time.monotonic() - last_publish >= 60:
                    await self.async_publish_targets()
                    last_publish = time.monotonic()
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
        if self.allow_templates and type(deadline) is int and 1 < deadline - time.time() <= 20:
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
                await self.async_render_once()
            except BridgeError:
                _LOGGER.debug("Prompt render bridge unavailable")
            await asyncio.sleep(5)
