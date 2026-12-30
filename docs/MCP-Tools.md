# MCP task tools

App 0.6.0 introduced a stateless Streamable HTTP MCP server using the official
Python SDK. App and companion integration 0.7.0 support scheduled text prompts. No new
container, host port, OAuth server or broad Supervisor API access is required.

## Setup

1. Update both components to 0.9.0. Generate a new dedicated token on your computer:
   `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`.
2. Set `mcp_token` in app Configuration; it must differ from `bridge_token`
   and `task_token`. Restart the app.
3. Open the Jarvis panel, select **MCP tools**, enable the Tasks module and choose
   individual tools. All are initially disabled.
4. In Home Assistant 2026.12 or newer, confirm the discovered **Model Context
   Protocol Client** integration in Settings > Devices & services. Select
   the new MCP server in the conversation agent's tool settings.

The app sends the internal URL and static token via Supervisor discovery
permission for domain `mcp`. Discovery has not been tested on live HA OS.
Manual clients supporting authenticated Streamable HTTP can use
`http://YOUR-INTERNAL-APP-HOST:8099/mcp` with an Authorization Bearer header.
Do not expose the internal address on the internet or put tokens in URLs.
For HA's manually added MCP client, OAuth may be required; use discovery for
the supported static-token path.

## Tools and permissions

| Tool | Operation |
| --- | --- |
| tasks_list | List MCP-owned tasks |
| tasks_get | Read an MCP-owned task |
| tasks_create | Create a disabled schedule |
| tasks_update | Replace a task definition |
| tasks_set_enabled | Enable or disable a task |
| tasks_delete | Delete a task and execution history |
| tasks_run | Execute an enabled task immediately |
| tasks_history | Read execution history |

Tool and module switches persist in SQLite. Disabled tools are omitted from
discovery and refused on every invocation, even if the client cached them.
Home Assistant 2026.12 refreshes its tool discovery periodically (30 minutes);
reload the MCP Client integration to refresh sooner. Revocation at the server
is immediate for new calls. Already accepted calls may complete, and scheduled
tasks retain their own enabled state. This is distinct from suspending a task.

MCP has its own service principal and can manage only tasks it owns, not
existing manually created or native-owned tasks. The authenticated Ingress
panel is a shared workspace; access to its policy settings follows the current
Ingress identity policy, not a full role-based authorization system. The app
administrator controls the prompt capability through app configuration.

## Real execution

By default, MCP can create only record-only test tasks. Set
`mcp_allow_prompts: true` in app Configuration and configure the task token
and conversation agent (see [Native Tasks](Native-Tasks.md)) to allow
MCP-created prompt tasks. The agent's own tool permissions determine which
effects may occur. New tasks are disabled until explicitly enabled.

Prompt permission is checked at creation and each dispatch. Removing the
MCP token or switching off `mcp_allow_prompts` blocks subsequent MCP-owned
prompt dispatches. Already started effects cannot necessarily be canceled.
Turning off discovery toggles alone does not stop existing tasks; disable
the task or revoke prompt permission.

Task fields for MCP are flat for compatibility with HA's schema converter:
`name`, `schedule_kind` (once, interval, cron), the corresponding
`at` (timezone-aware ISO datetime), `interval_seconds` or
`cron_expression`, optional `timezone` (UTC default), `misfire`,
and optional `prompt`, `target` (allowed conversation or Assist satellite
entity) and `message` (opening speech, required only for satellite targets).
Only one schedule parameter may be supplied. Version 0.8.0 also supports
`prompt_slug` and optional `variables_json` in place of free text, plus
separately gated `prompts_list` and `prompts_render` tools. See
[Prompts](Prompts.md) for individual prompt sharing and rendering permissions.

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

Enable Memory, News or Events separately from Tasks and Prompts. Module
and tool permissions remain deny-by-default. See [Memory](Memory.md),
[News](News.md) and [Events and Assist](Events-Assist.md).
The read-only `tasks_targets` and `events_list_entities` tools expose only
the current approved destination/entity IDs, not HA state history. MCP may
create approved state-transition tasks with exact states or `above`/`below`
numeric crossing thresholds; it cannot emit HA state events. The configured
daily AI dispatch cap applies to every real scheduled or manual dispatch.
