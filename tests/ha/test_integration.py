"""Home Assistant 2026.12 integration unit tests with a mock bridge transport."""
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from homeassistant.config_entries import ConfigEntries, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from custom_components.jarvis_autonomy.services import async_setup_services

from custom_components.jarvis_autonomy.api import (
    BridgeAuthError,
    BridgeError,
    BridgeStatus,
    BridgeVersionError,
    normalize_host,
)
from custom_components.jarvis_autonomy.config_flow import JarvisConfigFlow

TOKEN = "x" * 43
INPUT = {"app_host": "local-jarvis-autonomy", "bridge_token": TOKEN, "task_token": "t"*43}


class ConfigFlowTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.hass = HomeAssistant(self.directory.name)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        self.flow = JarvisConfigFlow()
        self.flow.hass = self.hass
        self.flow.handler = "jarvis_autonomy"
        self.flow.context = {"source": SOURCE_USER}
        self.flow.flow_id = "test-flow"
        self.status = BridgeStatus(str(uuid4()), "0.2.0", 1)
        supervisor = patch("custom_components.jarvis_autonomy.config_flow.is_hassio", return_value=True)
        self.supervisor = supervisor.start()
        self.addCleanup(supervisor.stop)

    async def test_form_and_success(self) -> None:
        form = await self.flow.async_step_user()
        self.assertEqual(form["type"], FlowResultType.FORM)
        with patch("custom_components.jarvis_autonomy.config_flow.async_find_app", return_value=(self.status.instance_id, INPUT)), patch("custom_components.jarvis_autonomy.config_flow.async_get_clientsession"), patch(
            "custom_components.jarvis_autonomy.api.BridgeClient.async_get_status", return_value=self.status
        ):
            result = await self.flow.async_step_user({})
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
        self.assertEqual(result["data"], INPUT)
        self.assertEqual(self.flow.context["unique_id"], self.status.instance_id)

    async def test_standalone_manual_flow(self):
        self.supervisor.return_value = False
        form = await self.flow.async_step_user()
        self.assertEqual(form["step_id"], "manual")
        self.assertEqual({str(key) for key in form["data_schema"].schema}, {"app_host", "task_token"})
        data = {"task_token": INPUT["task_token"], "app_host": "http://jarvis-autonomy:8099"}
        with patch("custom_components.jarvis_autonomy.config_flow.async_find_app") as discovery, patch(
            "custom_components.jarvis_autonomy.config_flow.async_get_clientsession"), patch(
            "custom_components.jarvis_autonomy.api.BridgeClient.async_get_status", return_value=self.status
        ), patch("custom_components.jarvis_autonomy.api.TaskBridgeClient.async_request", return_value={}) as native:
            result = await self.flow.async_step_manual(data)
            self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)
            self.assertEqual(result["data"], {**data, "manual_connection": True})
            native.assert_awaited_once_with("GET", "stats")
            discovery.assert_not_awaited()

    async def test_standalone_rejects_invalid_connection(self):
        self.supervisor.return_value = False
        for data in ({**INPUT, "app_host": "http://user:pass@jarvis:8099"},
                     {"app_host": "http://jarvis:8099", "task_token": "too-short"}):
            result = await self.flow.async_step_manual(data)
            self.assertEqual(result["errors"]["base"], "invalid_manual_connection")
        with patch("custom_components.jarvis_autonomy.config_flow.async_get_clientsession"), patch(
            "custom_components.jarvis_autonomy.api.BridgeClient.async_get_status", return_value=self.status
        ), patch("custom_components.jarvis_autonomy.api.TaskBridgeClient.async_request", side_effect=BridgeAuthError()):
            result = await self.flow.async_step_manual({**INPUT, "app_host": "http://jarvis:8099"})
            self.assertEqual(result["errors"]["base"], "invalid_auth")

    async def test_standalone_url_validation(self):
        from custom_components.jarvis_autonomy.api import normalize_manual_url, bridge_origin
        self.assertEqual(normalize_manual_url("jarvis-autonomy"), "http://jarvis-autonomy:8099")
        self.assertEqual(normalize_manual_url("http://192.168.1.10:8099/"), "http://192.168.1.10:8099")
        self.assertEqual(normalize_manual_url("https://jarvis.example.com"), "https://jarvis.example.com")
        self.assertEqual(bridge_origin(INPUT["app_host"]), "http://local-jarvis-autonomy:8099")
        for url in ("ftp://host", "http://a/path", "http://a?secret=x", "http://a:0", "http://8.8.8.8", "http://a#"):
            with self.assertRaises(ValueError):
                normalize_manual_url(url)

    async def test_single_instance(self) -> None:
        with patch.object(JarvisConfigFlow, "_async_current_entries", return_value=[object()]):
            result = await self.flow.async_step_user()
        self.assertEqual(result["type"], FlowResultType.ABORT)
        self.assertEqual(result["reason"], "single_instance_allowed")

    async def test_connection_errors_and_recovery(self) -> None:
        for exc, expected in (
            (BridgeAuthError(), "invalid_auth"),
            (BridgeVersionError(), "unsupported_version"),
            (BridgeError(), "cannot_connect"),
        ):
            with patch("custom_components.jarvis_autonomy.config_flow.async_find_app", return_value=(self.status.instance_id, INPUT)), patch("custom_components.jarvis_autonomy.config_flow.async_get_clientsession"), patch(
                "custom_components.jarvis_autonomy.api.BridgeClient.async_get_status", side_effect=exc
            ):
                result = await self.flow.async_step_user({})
            self.assertEqual(result["type"], FlowResultType.FORM)
            self.assertEqual(result["errors"]["base"], expected)
        await self.test_form_and_success()

    async def test_discovery_validation(self) -> None:
        from homeassistant.helpers.service_info.hassio import HassioServiceInfo
        from custom_components.jarvis_autonomy.discovery import discovery_data
        config = {"host": INPUT["app_host"], "bridge_token": TOKEN, "task_token": "t"*43,
                  "instance_id": self.status.instance_id}
        self.assertEqual(discovery_data("local_jarvis_autonomy", config), (self.status.instance_id, INPUT))
        for invalid in (dict(config, host="evil.example"), dict(config, task_token=TOKEN)):
            with self.assertRaises(ValueError):
                discovery_data("local_jarvis_autonomy", invalid)
        with patch("custom_components.jarvis_autonomy.config_flow.async_find_app", return_value=None):
            result = await self.flow.async_step_user({})
            self.assertEqual(result["errors"]["base"], "app_not_found")
        self.flow.context = {"source": "hassio"}
        result = await self.flow.async_step_hassio(HassioServiceInfo(config, "Jarvis", "local_jarvis_autonomy", "test"))
        self.assertEqual(result["step_id"], "confirm")
        with patch("custom_components.jarvis_autonomy.config_flow.async_get_clientsession"), patch(
            "custom_components.jarvis_autonomy.api.BridgeClient.async_get_status", return_value=self.status
        ):
            result = await self.flow.async_step_confirm({})
        self.assertEqual(result["type"], FlowResultType.CREATE_ENTRY)

    async def test_internal_host_validation(self) -> None:
        self.assertEqual(normalize_host(" AABBCCDD-jarvis-autonomy "), "aabbccdd-jarvis-autonomy")
        for invalid in ("localhost", "127.0.0.1", "http://local-jarvis-autonomy", "local-jarvis-autonomy:8099", "local-jarvis-autonomy.example.org"):
            with self.assertRaises(ValueError):
                normalize_host(invalid)

    async def test_status_service_requires_loaded_entry(self) -> None:
        async_setup_services(self.hass)
        self.assertTrue(self.hass.services.has_service("jarvis_autonomy", "get_status"))
        with self.assertRaises(ServiceValidationError):
            await self.hass.services.async_call(
                "jarvis_autonomy", "get_status", {},
                blocking=True, return_response=True,
            )

    async def test_native_task_services_without_entry_id(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from homeassistant.config_entries import ConfigEntryState

        async_setup_services(self.hass)
        client = AsyncMock()
        client.async_request.return_value = {"id": "created", "enabled": False}
        entry = SimpleNamespace(domain="jarvis_autonomy", state=ConfigEntryState.LOADED,
                                runtime_data=SimpleNamespace(task_client=client,
                                    conversation_agent="conversation.approved"))
        data = {"name": "Test", "schedule": {"kind": "interval", "seconds": 60}}
        with patch.object(ConfigEntries, "async_entries", return_value=[entry]):
            from probatio.error import MultipleInvalid
            for retired in ({"use_default_ai_task": True}, {"target": "ai_task.editor"}):
                with self.assertRaises(MultipleInvalid):
                    await self.hass.services.async_call("jarvis_autonomy", "create_task",
                        {**data, "prompt": "Check the weather", **retired}, blocking=True, return_response=True)
            client.async_request.assert_not_awaited()
            result = await self.hass.services.async_call("jarvis_autonomy", "create_task",
                {**data, "prompt": "Check the weather"}, blocking=True, return_response=True)
            self.assertEqual(result["id"], "created")
            self.assertEqual(client.async_request.call_args.args[2]["prompt"], "Check the weather")
            client.async_request.return_value = [{"id": "created"}]
            result = await self.hass.services.async_call("jarvis_autonomy", "list_tasks",
                {}, blocking=True, return_response=True)
            self.assertEqual(result, {"tasks": [{"id": "created"}]})

    async def test_native_prompt_services(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from homeassistant.config_entries import ConfigEntryState

        async_setup_services(self.hass)
        client = AsyncMock()
        entry = SimpleNamespace(domain="jarvis_autonomy", state=ConfigEntryState.LOADED,
                                runtime_data=SimpleNamespace(task_client=client))
        with patch.object(ConfigEntries, "async_entries", return_value=[entry]):
            client.async_request.return_value = {"slug": "morning", "revision": 1}
            result = await self.hass.services.async_call("jarvis_autonomy", "create_prompt",
                {"slug": "morning", "name": "Morning", "template": "{{ 1 + 1 }}"}, blocking=True, return_response=True)
            self.assertEqual(result["slug"], "morning")
            self.assertEqual(client.async_request.call_args.args[2]["template"], "{{ 1 + 1 }}")
            client.async_request.return_value = {"output": "2"}
            result = await self.hass.services.async_call("jarvis_autonomy", "render_prompt",
                {"slug": "morning", "variables": {"name": "Fernando"}}, blocking=True, return_response=True)
            self.assertEqual(result, {"output": "2"})
            self.assertEqual(client.async_request.call_args.args, ("POST", "prompts/morning/render", {"variables": {"name": "Fernando"}}))

    async def test_native_memory_news_and_feed_actions(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from homeassistant.config_entries import ConfigEntryState
        from urllib.parse import parse_qs, urlsplit

        async_setup_services(self.hass)
        client = AsyncMock()
        entry = SimpleNamespace(domain="jarvis_autonomy", state=ConfigEntryState.LOADED,
                                runtime_data=SimpleNamespace(task_client=client))
        with patch.object(ConfigEntries, "async_entries", return_value=[entry]):
            client.async_request.return_value = {"id": str(uuid4())}
            result = await self.hass.services.async_call("jarvis_autonomy", "create_memory",
                {"title": "Preference", "content": "Coffee", "tags": ["coffee"]}, blocking=True, return_response=True)
            self.assertIn("id", result)
            self.assertEqual(client.async_request.call_args.args[2]["tags"], ["coffee"])
            client.async_request.return_value = [{"title": "Preference"}]
            result = await self.hass.services.async_call("jarvis_autonomy", "list_memory",
                {"query": "coffee&tea=1", "limit": 5}, blocking=True, return_response=True)
            self.assertEqual(result, {"memories": [{"title": "Preference"}]})
            path = client.async_request.call_args.args[1]
            self.assertEqual(parse_qs(urlsplit(path).query)["query"], ["coffee&tea=1"])
            client.async_request.return_value = {"name": "News"}
            result = await self.hass.services.async_call("jarvis_autonomy", "create_feed",
                {"name": "News", "url": "https://example.org/feed", "enabled": False},
                blocking=True, return_response=True)
            self.assertEqual(result["name"], "News")
            self.assertFalse(client.async_request.call_args.args[2]["enabled"])
            client.async_request.return_value = []
            result = await self.hass.services.async_call("jarvis_autonomy", "list_news",
                {"unread": True}, blocking=True, return_response=True)
            self.assertEqual(result, {"articles": []})
            self.assertEqual(parse_qs(urlsplit(client.async_request.call_args.args[1]).query)["unread"], ["true"])


class DiscoveryLookupTests(IsolatedAsyncioTestCase):
    async def test_select_app_legacy_and_modern_names(self):
        from types import SimpleNamespace
        from custom_components.jarvis_autonomy.discovery import _select_app, DiscoveryLookupError
        identity = str(uuid4())
        config = {"host": INPUT["app_host"], "bridge_token": TOKEN, "task_token": "t"*43,
                  "instance_id": identity}
        old = SimpleNamespace(service="jarvis_autonomy", addon="local_jarvis_autonomy", config=config)
        new = SimpleNamespace(service="jarvis_autonomy", app="local_jarvis_autonomy", config=config)
        self.assertEqual(_select_app([old,new], None, None), (identity, INPUT))
        self.assertIsNone(_select_app([old], str(uuid4()), None))
        malformed = SimpleNamespace(service="jarvis_autonomy", app="bad", config=config)
        with self.assertRaisesRegex(DiscoveryLookupError, "invalid_discovery_data"):
            _select_app([malformed], None, None)
        another = SimpleNamespace(service="jarvis_autonomy", app="12345678_jarvis_autonomy",
            config={**config, "host":"12345678-jarvis-autonomy", "instance_id": str(uuid4())})
        with self.assertRaisesRegex(DiscoveryLookupError, "ambiguous_discovery"):
            _select_app([old, another], None, None)

    async def test_passthrough_discovery_without_typed_model(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, MagicMock
        from custom_components.jarvis_autonomy.discovery import async_find_app
        identity = str(uuid4())
        config = {"host": INPUT["app_host"], "bridge_token": TOKEN, "task_token": "t"*43,
                  "instance_id": identity}
        raw = {"result": "ok", "data": {"discovery": [
            {"service": "unrelated", "config": None},
            {"service": "jarvis_autonomy", "app": "local_jarvis_autonomy", "config": config}]}}
        client = SimpleNamespace(send_command=AsyncMock(return_value=raw))
        handler = SimpleNamespace(get_supervisor_passthrough_client=MagicMock(return_value=client))
        with patch("custom_components.jarvis_autonomy.discovery.import_module", return_value=handler):
            self.assertEqual(await async_find_app(object(), report_errors=True), (identity, INPUT))
            client.send_command.assert_awaited_once_with("/discovery", method="get", timeout=5)
