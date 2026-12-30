"""Bounded forwarding of explicitly approved HA state transitions."""
from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.core import Event, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import SIGNAL_SETTINGS_UPDATED

from .api import BridgeError
from .dispatch import PromptWorker

_LOGGER = logging.getLogger(__name__)


class EventForwarder:
    """One sender task, a bounded queue and no retries of uncertain deliveries."""

    def __init__(self, worker: PromptWorker) -> None:
        self.worker = worker
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=100)
        self._unsubscribe = None
        self._subscribed: set[str] = set()
        self._disconnect = None

    @callback
    def async_start(self):
        """Follow changes to the authoritative allowlist, including empty lists."""
        self._disconnect = async_dispatcher_connect(
            self.worker.hass, SIGNAL_SETTINGS_UPDATED, self._settings_changed
        )
        self._settings_changed()
        return self.async_stop

    @callback
    def async_stop(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        if self._disconnect is not None:
            self._disconnect()
            self._disconnect = None

    @callback
    def _settings_changed(self) -> None:
        entities = set(self.worker.event_entities) if self.worker.settings_available else set()
        if entities == self._subscribed:
            return
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        # Drop pending events on an allowlist change rather than risk delivering
        # a transition queued under an earlier authorization.
        while not self.queue.empty():
            self.queue.get_nowait()
            self.queue.task_done()
        self._subscribed = entities
        if entities:
            self._unsubscribe = async_track_state_change_event(
                self.worker.hass, sorted(entities), self.async_state_changed
            )

    @callback
    def async_state_changed(self, event: Event) -> None:
        entity = event.data.get("entity_id")
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        # Ignore creation/removal, attributes-only updates and unapproved entities.
        if (not self.worker.settings_available or entity not in self.worker.event_entities or old is None or new is None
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
                if (self.worker.settings_available and item["entity_id"] in self.worker.event_entities
                        and time.time() - item["occurred_at"] <= 30):
                    await self.worker.client.async_request("POST", "tasks/events", item)
            except BridgeError:
                _LOGGER.debug("Jarvis state transition could not be delivered")
            finally:
                self.queue.task_done()
