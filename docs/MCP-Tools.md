# MCP task tools

App 0.6.0 introduced a stateless Streamable HTTP MCP server using the official
Python SDK. App and companion integration 0.7.0 support scheduled text prompts. No new
container, host port, OAuth server or broad Supervisor API access is required.

## Setup

1. Update both components to 0.10.0 and start the app.
2. Open Jarvis **MCP tools** and enable the desired modules and individual
   tools. All current modules and tools start enabled when no policy has been saved; saved choices remain unchanged.
3. Confirm the discovered **Model Context Protocol Client** integration
   (Home Assistant 2026.12 or newer) in Settings > Devices & services.
   Expose the required tools to your conversation agent.
4. Enable Allow MCP prompt execution in Jarvis Settings only if needed.

The app automatically provisions its dedicated internal credential and
publishes it to Supervisor discovery for domain `mcp`. No manual token
configuration or public port is required. Discovery still needs real-device
validation. Do not expose the internal endpoint to the internet.

## Tools and permissions

| Tool | Operation |
| --- | --- |
| tasks_list | List MCP-owned tasks |
| tasks_get | Read an MCP-owned task |
| tasks_create | Create an enabled schedule |
| tasks_update | Replace a task definition |
| tasks_set_enabled | Enable or disable a task |
| tasks_delete | Delete a task and execution history |
| tasks_run | Execute an enabled task immediately |
| tasks_history | Read execution history |

Tool and module switches persist in SQLite. Switching a module on enables all its tools; switching it off disables all of them atomically. Individual tool switches can then refine exposure. Disabled tools are omitted from
discovery and refused on every invocation, even if the client cached them.
Home Assistant 2026.12 refreshes its tool discovery periodically (30 minutes);
reload the MCP Client integration to refresh sooner. Revocation at the server
is immediate for new calls. Already accepted calls may complete, and scheduled
tasks retain their own enabled state. This is distinct from suspending a task.

MCP has its own service principal and can manage only tasks it owns, not
existing manually created or native-owned tasks. The authenticated Ingress
panel is a shared workspace; access to its policy settings follows the current
Ingress identity policy, not a full role-based authorization system. The app
administrator controls the prompt capability in Jarvis Settings.

## Real execution

By default, MCP can create only record-only test tasks. Enable Allow MCP prompt execution in Jarvis Settings and select a conversation agent (see [Native Tasks](Native-Tasks.md)) to allow
MCP-created prompt tasks. The agent's own tool permissions determine which
effects may occur. Tasks created through MCP are enabled immediately; tasks created in the panel remain disabled until enabled.

Prompt permission is checked at creation and each dispatch. Switching off Allow MCP prompt execution blocks subsequent MCP-owned
prompt dispatches. Already started effects cannot necessarily be canceled.
Turning off discovery toggles alone does not stop existing tasks; disable
the task or revoke prompt permission.

Task fields for MCP are flat for compatibility with HA's schema converter:
`name`, `schedule_kind` (once, interval, cron), the corresponding
`at` (timezone-aware ISO datetime), `interval_seconds` or
`cron_expression`, optional `timezone` (UTC default), `misfire`,
and optional `prompt` and `target` (an allowed conversation entity).
Only one schedule parameter may be supplied. The separately gated `prompts_create`, `prompts_list` and `prompts_render` tools manage saved prompts. Task creation accepts direct text only. See
[Prompts](Prompts.md) for individual prompt sharing and rendering permissions. MCP direct task text cannot contain executable Jinja; use an explicitly shared saved template.

## Security and resources

The dedicated token is checked on each request. The endpoint rejects browser
Origin headers and unexpected Host headers, limits request bodies to 32 KiB
and concurrent requests to eight. It uses stateless JSON responses and
does not maintain persistent MCP sessions. The official SDK and its
dependencies are pinned. Discovery sends the token only to the internal
Supervisor endpoint, using its narrowly scoped discovery permission. No
credentials are returned to the panel. Audit records include accepted policy
changes and task mutations. Resource usage and actual HA discovery still
need on-device validation.

References:
- https://www.home-assistant.io/integrations/mcp/
- https://contributors.home-assistant.io/apps/guides/services-discovery/
- https://py.sdk.modelcontextprotocol.io/

## Integrated modules in 0.9.0

All current modules and tools are enabled when the policy is first initialized. You can disable modules or individual tools; existing saved policy choices are preserved. See [Memory](Memory.md) and [News](News.md). The `tasks_targets` tool lists available conversation agents. The daily AI dispatch cap applies to every real task dispatch, including Run now. Improve with AI is a separate manual editor operation.

The News module also exposes `news_mark_read` to mark an article from a shared feed as read by ID. It is independently switchable and does not delete articles. MCP-created memories are shared automatically.
