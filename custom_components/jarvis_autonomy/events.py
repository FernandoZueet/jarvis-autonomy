"""Bounded forwarding of explicitly approved HA state transitions."""
from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.core import Event, callback
from homeassistant.helpers.event import async_track_state_change_event

from .api import BridgeError
from .dispatch import PromptWorker

_LOGGER = logging.getLogger(__name__)


class EventForwarder:
    """One sender task, a bounded queue and no retries of uncertain deliveries."""

    def __init__(self, worker: PromptWorker) -> None:
        self.worker = worker
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=100)

    @callback
    def async_start(self):
        """Subscribe only to the administrator-selected state entity IDs."""
        return async_track_state_change_event(
            self.worker.hass, sorted(self.worker.event_entities), self.async_state_changed
        )

    @callback
    def async_state_changed(self, event: Event) -> None:
        entity = event.data.get("entity_id")
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        # Ignore creation/removal, attributes-only updates and unapproved entities.
        if (entity not in self.worker.event_entities or old is None or new is None
                or old.state == new.state or len(old.state) > 255 or len(new.state) > 255):
            return
        payload = {"entity_id": entity, "old_state": old.state, "new_state": new.state,
                   "occurred_at": int(event.time_fired.timestamp())}
        try:
            self.queue.put_nowait(payload)
        except asyncio.QueueFull:
            # Overload results in dropping the new transition, not blocking HA.
            _LOGGER.debug("Jarvis state transition queue full")

    async def async_run(self) -> None:
        while True:
            item = await self.queue.get()
            try:
                if time.time() - item["occurred_at"] <= 30:
                    await self.worker.client.async_request("POST", "tasks/events", item)
            except BridgeError:
                _LOGGER.debug("Jarvis state transition could not be delivered")
            finally:
                self.queue.task_done()
