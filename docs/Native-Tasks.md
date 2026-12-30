# Native tasks and conversation prompts

App and companion integration 0.7.0 schedule text prompts for the selected Home
Assistant conversation agent or an explicitly allowed Assist satellite. Jarvis does not host an LLM or execute scripts.
One Jarvis integration configuration is supported per Home Assistant instance.

## Setup

1. Back up the app and update both the app and integration to 0.7.0.
2. Keep the existing read-only bridge configuration. If not configured, generate a
   separate high-entropy task token:
   `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`.
3. Enter this value as `task_token` in app Configuration and restart the app.
4. In Settings > Devices & services > Jarvis Autonomy > Configure, enter the
   same task token and select the default conversation agent. Optionally select
   additional permitted conversation agents and Assist satellites under Allowed
   destinations. Choose a binary sensor to block satellite conversations (on,
   unknown, unavailable or missing blocks; off permits). Save to reload.
   Without a default agent, only explicitly allowed destinations can execute.

The selected agent determines the connected AI provider and can use its own
configured Home Assistant and MCP tools. Select it only if you trust these
capabilities for autonomous execution. No conversation history or satellite
pipeline is implicitly reused. To disable prompt dispatch, clear the default agent and allowed destinations; to revoke all task-bridge access, clear the task token.

## Actions

All native task actions are registered as HA administrator actions. There is
no configuration-entry selector; services use the single loaded integration.
The read-only status service also requires no arguments.

| Action | Purpose |
| --- | --- |
| jarvis_autonomy.create_task | Create a disabled schedule with optional prompt |
| jarvis_autonomy.update_task | Replace name, schedule, misfire policy and prompt |
| jarvis_autonomy.set_task_enabled | Enable or disable a task |
| jarvis_autonomy.delete_task | Delete a task and history |
| jarvis_autonomy.get_task | Read a task |
| jarvis_autonomy.list_tasks | List tasks |
| jarvis_autonomy.run_task | Run an enabled task now |
| jarvis_autonomy.get_task_runs | Read execution history |

Example from Developer Tools > Actions:

```yaml
action: jarvis_autonomy.create_task
data:
  name: Check weather
  prompt: Check the weather forecast and tell me if rain is expected.
  schedule:
    kind: interval
    seconds: 3600
```

Enable the returned task ID using `jarvis_autonomy.set_task_enabled`, or
use the React panel. The panel also supports creating, editing and running
prompt tasks. Prompt text has a 3,000-character limit; omitting it creates a
side-effect-free record-only test. Use the optional `target` field to select an allowed conversation entity or
Assist satellite. For a satellite, provide an opening `message` as well as
the prompt, which supplies the agent context. Named Jinja prompt references
(`prompt_slug`) are now supported in 0.8.0; see [Prompts](Prompts.md).

## Execution and safety

The app hands one claimed occurrence to the integration's background worker.
For an agent, the integration calls `conversation.process` with the prompt
as text and the selected entity ID (or the configured default). The response's
plain speech text (up to 4,000 characters) is retained in execution history.
For a satellite, it calls `assist_satellite.start_conversation` with
`start_message` and `extra_system_prompt`. The satellite speaks the opening
message, then listens, using its own pipeline and conversation agent.
A successful dispatch means the start action completed, not that a user
responded. An idle satellite supporting START_CONVERSATION is required.
The optional global binary sensor blocks proactive satellite starts unless
its state is off. The worker checks the allowed destination list and sensor
at execution time, independently of the panel. No arbitrary service names
are accepted. AI Task generation remains a separate planned capability.

Example:

```yaml
action: jarvis_autonomy.create_task
data:
  name: Morning voice check-in
  prompt: Ask whether the user would like a summary of today's weather.
  target: assist_satellite.office
  message: Good morning! Would you like a weather update?
  schedule:
    kind: cron
    expression: "0 8 * * *"
    timezone: America/Sao_Paulo
```

The worker polls every five seconds, waits up to 45 seconds for the agent,
and the scheduler caps the total handoff at 60 seconds. Missing/unavailable
agents are not silently replaced. A timeout does not undo external effects.
A lost response is not replayed. New tasks are disabled by default. The
shared Ingress panel is not a role-based authorization system: configuring an
agent permits authorized panel users to schedule prompts through that agent.
MCP-created prompts require additional opt-in (see [MCP Tools](MCP-Tools.md)).

For an upgrade from 0.5/0.6, previous script tasks are disabled and retained
with history so they can be edited into prompts or deleted. They cannot
execute again. Remove obsolete script configuration and update automations
that supplied `config_entry_id` or `script`. Choose the conversation agent
in integration options; no automatic conversion of script content is performed.

## Validation

Backend handoff, persistence, migration, service registration and agent calls
are covered by local tests. Live provider behavior and HA OS resource use
still require runtime verification.

References:
- https://www.home-assistant.io/actions/conversation.process/
- https://www.home-assistant.io/actions/assist_satellite.start_conversation/
