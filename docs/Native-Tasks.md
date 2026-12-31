# Native tasks and conversation prompts

App and companion integration 0.7.0 schedule text prompts for the selected Home
Assistant conversation agent. Jarvis does not host an LLM or execute scripts.
One Jarvis integration configuration is supported per Home Assistant instance.

## Setup

1. Back up and update both components to 0.10.0.
2. Start the app and confirm automatic integration discovery; reload an existing entry.
3. Open Jarvis Settings. Select the default conversation agent.
4. Use a trusted agent; its own permissions determine the effects of a prompt.

No manual credentials are required. Pause scheduled-task AI dispatch with the daily
limit set to zero; disable individual tasks to stop their schedules.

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
prompt tasks. The prompt field accepts plain text or Jinja (evaluated by HA at execution), with a 3,000-character limit; omitting it creates a
side-effect-free record-only test. Use the optional `target` field for an allowed conversation entity.
New and edited tasks use direct prompt text. Existing saved-prompt references remain until edited; see [Prompts](Prompts.md).

## Execution and safety

The app hands one claimed occurrence to the integration's background worker.
For an agent, the integration calls `conversation.process` with the prompt
as text and the selected entity ID (or the configured default). The response's
plain speech text (up to 4,000 characters) is retained in execution history.
The worker checks the configured destination at execution time. No arbitrary service names are accepted. AI Task entities are reserved for manual editor improvements. Legacy AI Task, state-change and satellite tasks are disabled and must be edited before re-enabling.

The worker polls every five seconds, waits up to 45 seconds for the agent,
and the scheduler caps the total handoff at 60 seconds. Missing/unavailable
agents are not silently replaced. A timeout does not undo external effects.
A lost response is not replayed. Tasks created in the panel or through the native API are disabled by default; MCP-created tasks are enabled immediately. The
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
