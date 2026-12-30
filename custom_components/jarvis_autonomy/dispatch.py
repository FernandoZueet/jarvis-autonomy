"""Pull one approved script job at a time; no inbound HA endpoint or Core token."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from uuid import UUID

from homeassistant.core import HomeAssistant
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from .api import BridgeError, TaskBridgeClient

_LOGGER = logging.getLogger(__name__)
SCRIPT_PATTERN = re.compile(r"script\.[a-z0-9_]{1,100}")


def valid_script(value: str) -> bool:
    return isinstance(value, str) and SCRIPT_PATTERN.fullmatch(value) is not None


class ScriptWorker:
    def __init__(self, hass: HomeAssistant, client: TaskBridgeClient, scripts: frozenset[str]) -> None:
        self.hass, self.client, self.scripts = hass, client, scripts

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
        script = job.get("script")
        deadline = job.get("expires_at")
        ok = False
        # Revalidate on every invocation, including unavailable or renamed scripts.
        if (valid_script(script) and script in self.scripts and type(deadline) is int
                and 0 < deadline - time.time() <= 60):
            state = self.hass.states.get(script)
            service = script.split(".", 1)[1]
            if (state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                    and self.hass.services.has_service("script", service)):
                try:
                    # Direct script invocation waits for completion; no arbitrary variables.
                    async with asyncio.timeout(min(45, max(0, deadline - time.time() - 1))):
                        await self.hass.services.async_call("script", service, {}, blocking=True)
                    ok = True
                except Exception:
                    _LOGGER.debug("Approved script did not complete successfully")
        # A rejected or failed job is acknowledged once and never replayed.
        await self.client.async_request("POST", f"dispatch/{run_id}/result", {"ok": ok})

    async def async_run(self) -> None:
        while True:
            try:
                await self.async_poll_once()
            except BridgeError:
                _LOGGER.debug("Task dispatch bridge is unavailable")
            await asyncio.sleep(5)
