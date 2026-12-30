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

_LOGGER = logging.getLogger(__name__)
START_CONVERSATION_FEATURE = 2  # HA Assist satellite feature bit; avoid importing optional components.


def valid_target(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"(conversation|assist_satellite)\.[a-z0-9_]{1,100}", value) is not None


def valid_agent(value) -> bool:
    return valid_target(value) and value.startswith("conversation.")


class PromptWorker:
    def __init__(self, hass: HomeAssistant, client: TaskBridgeClient, agent: str | None,
                 allowed_targets=(), block_sensor: str | None = None) -> None:
        self.hass, self.client = hass, client
        self.block_sensor = block_sensor
        self.agent = agent if valid_agent(agent) else None
        self.allowed = {target for target in allowed_targets if valid_target(target)}
        if self.agent:
            self.allowed.add(self.agent)

    async def async_publish_targets(self) -> None:
        await self.client.async_request("PUT", "dispatch/targets", {
            "default_agent": self.agent, "targets": sorted(self.allowed)})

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
        target = job.get("target") or self.agent
        result = {"ok": False}
        state = self.hass.states.get(target) if valid_target(target) else None
        if (state is not None and target in self.allowed and state.state != STATE_UNAVAILABLE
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
