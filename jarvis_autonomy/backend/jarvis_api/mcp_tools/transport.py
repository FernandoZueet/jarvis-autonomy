"""Official MCP SDK transport; stateless and bounded."""
import re
from starlette.responses import Response

from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings

INTERNAL_HOST = re.compile(r"(?:local|[a-z0-9]{8})-jarvis-autonomy(?::8099)?")
LOCAL_HOST = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?")


def valid_host(host: str, mode: str) -> bool:
    return bool((LOCAL_HOST if mode == "development" else INTERNAL_HOST).fullmatch(host))


def make_manager(registry, version):
    server = Server("Jarvis Autonomy", version=version, title="Jarvis Autonomy",
                    on_list_tools=registry.list_tools, on_call_tool=registry.call,
                    get_tool_input_schema=registry.schema)
    # Host is checked against a strict deployment-specific pattern by the outer
    # app middleware; SDK still performs Origin and content type checks.
    return StreamableHTTPSessionManager(server, stateless=True, json_response=True,
        max_request_body_size=32_768,
        security_settings=TransportSecuritySettings(validate_host=False, allowed_origins=[]))


class MCPTransport:
    def __init__(self):
        self.in_flight = 0

    async def __call__(self, scope, receive, send):
        if self.in_flight >= 8:
            await Response("MCP server busy", status_code=503)(scope, receive, send)
            return
        self.in_flight += 1
        try:
            await scope["app"].state.mcp_manager.handle_request(scope, receive, send)
        finally:
            self.in_flight -= 1
