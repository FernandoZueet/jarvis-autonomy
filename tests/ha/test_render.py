"""Exercise Home Assistant's actual Jinja renderer, not an app-side substitute."""
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from uuid import uuid4
import time

from homeassistant.core import HomeAssistant, SupportsResponse
from custom_components.jarvis_autonomy.render import async_render_prompt
from custom_components.jarvis_autonomy.dispatch import PromptWorker


class RenderTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.hass = HomeAssistant(self.directory.name)
        self.hass.states.async_set("sensor.temperature", "24")
        self.hass.states.async_set("conversation.approved", "unknown")

    async def test_real_states_and_variables(self):
        self.assertEqual(await async_render_prompt(self.hass,
            "{{ states('sensor.temperature') }} C for {{ variables.name }}", {"name": "Fernando"}),
            "24 C for Fernando")
        self.assertEqual(await async_render_prompt(self.hass, "{{ variables.text }}",
                                                  {"text": "{{ 1 + 1 }}"}), "{{ 1 + 1 }}")

    async def test_saved_prompt_entity_attributes_are_read_as_raw_data(self):
        entity = "sensor.jarvis_autonomy_prompt_morning_briefing"
        template = "Temperature: {{ states('sensor.temperature') }}"
        self.hass.states.async_set(entity, "morning_briefing", {
            "name": "Morning briefing", "template": template, "revision": 1,
        })
        self.assertEqual(await async_render_prompt(self.hass,
            f"{{{{ state_attr('{entity}', 'name') }}}}", {}), "Morning briefing")
        self.assertEqual(await async_render_prompt(self.hass,
            f"{{{{ state_attr('{entity}', 'template') }}}}", {}), template)
        self.assertEqual(await async_render_prompt(self.hass, template, {}), "Temperature: 24")

    async def test_invalid_or_oversized_output(self):
        with self.assertRaises(Exception):
            await async_render_prompt(self.hass, "{{ missing }}", {})
        with self.assertRaises(ValueError):
            await async_render_prompt(self.hass, "{{ 'x' * 3001 }}", {})

    async def test_worker_renders_registered_template_and_preview(self):
        calls = []
        async def process(call):
            calls.append(dict(call.data))
            return {"response": {"response_type": "action_done", "speech": {"plain": {"speech": "OK"}}}}
        self.hass.services.async_register("conversation", "process", process, supports_response=SupportsResponse.ONLY)
        for enabled in (False, True):
            bridge = AsyncMock()
            bridge.async_request.side_effect = [
                {"run_id": str(uuid4()), "template": "{{ states('sensor.temperature') }}",
                 "prompt": None, "variables": {}, "expires_at": int(time.time()) + 45}, None]
            worker = PromptWorker(self.hass, bridge, "conversation.approved", allow_templates=enabled)
            await worker.async_poll_once()
            self.assertEqual(bridge.async_request.call_args.args[-1]["ok"], enabled)
        self.assertEqual(calls, [{"text": "24", "agent_id": "conversation.approved"}])
        bridge = AsyncMock()
        bridge.async_request.side_effect = [
            {"run_id": str(uuid4()), "template": "{{ 3+4 }}", "variables": {},
             "expires_at": int(time.time()) + 15}, None]
        worker = PromptWorker(self.hass, bridge, None, allow_templates=True)
        await worker.async_render_once()
        self.assertEqual(bridge.async_request.call_args.args[-1], {"ok": True, "output": "7"})
        self.assertEqual(len(calls), 1)
