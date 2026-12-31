# Home Assistant events, AI Task and sensor controls

Jarvis can run a task after a Home Assistant entity exposed to Assist transitions
between exact states or crosses a numeric threshold, as an alternative to one-time, interval, and cron schedules.
The application remains the single scheduler; the Home Assistant integration
forwards only selected live state transitions.

## Configuration

Open Settings in the Jarvis Autonomy app.

- **State change entities:** use Home Assistant **Settings > Voice assistants >
  Expose** to manage which entities are exposed to Assist. Jarvis reads this
  permission ([HA exposure settings](https://www.home-assistant.io/voice_control/voice_remote_expose_devices/));
  there is no separate Jarvis event allowlist. The task editor and
  event tools list only those entities. HA default exposure policies apply.
- **Default AI Task entity:** choose an optional approved `ai_task.*` entity
  for manual editor text improvements.
- **Allowed targets:** approve specific conversation agents, Assist satellites
  for individual tasks.
- **Block sensor:** existing Assist safety setting. A proactive satellite
  conversation is allowed only when the configured binary sensor is off.
  Unknown or unavailable sensor states block the conversation.

These permissions are enforced in the integration, independently of MCP.
Enabling a scheduler action does not grant access to arbitrary HA services.

## State-change task

Create a task in the Tasks tab and select **Home Assistant state change**.
Choose an entity exposed to Assist, fill in a previous (`from_state`) or new
(`to_state`) exact state, or both, and configure a cooldown in seconds
(minimum 60, maximum 86400). An empty field matches any state on that side;
at least one side must be specified. Actual state changes are required;
attribute-only updates and entity creation/removal do not trigger tasks.

A numeric transition uses one or both exclusive thresholds (`above` and/or
`below`) instead of exact states. When both are specified, above must be lower
than below. The trigger fires only when the previous numeric value is outside
the range and the new numeric value is inside. A value equal to either boundary
is outside, and nonnumeric or non-finite states (including unknown/unavailable)
never trigger a crossing.

For example, after the front-door contact sensor changes from off to on:

```yaml
action: jarvis_autonomy.create_task
data:
  name: Front door check
  schedule:
    kind: state
    entity_id: binary_sensor.front_door
    from_state: "off"
    to_state: "on"
    cooldown_seconds: 120
  prompt: Check whether the front door should be open.
response_variable: task
```

New tasks remain disabled until enabled separately. The task will remain
enabled after an event and wait for its next transition. The latest start
time, including manual runs, controls the cooldown. A task may hold one
pending occurrence; repeated transitions while pending or running coalesce
and are not replayed. Pending live transitions are discarded on app restart,
and transitions delayed more than 60 seconds in the scheduler are skipped.
The HA sender drops events older than 30 seconds and has a fixed-size queue
of 100 transitions; a full queue drops incoming events. No background polling of individual entity states is performed. The integration
subscribes only to entities referenced by enabled tasks that are currently
exposed to Assist; its task subscription list refreshes on the settings
heartbeat. Removing Assist exposure stops forwarding and dispatch immediately;
the existing task is retained and resumes after exposure is restored.

Events are state-only: entity ID, previous state, new state, and timestamp.
Attributes are not sent. State values are matched but are not automatically
inserted into AI prompts. Use inline Jinja or a saved prompt to read the current HA
state at execution time. This avoids passing untrusted event text to the AI
as instructions. The event entity must also remain exposed to Assist when a prompt is
dispatched. External event buses, arbitrary event types, and historical replay are not implemented.

## AI-assisted editing

AI Task is no longer a scheduled destination. Home Assistant's
[`ai_task.generate_data`](https://www.home-assistant.io/actions/ai_task.generate_data/)
action is used only by **Improve with AI** in the Tasks and Prompts editors.
It receives raw text and optional guidance, and returns a suggestion for
manual review. No Jinja evaluation, autonomous action, or conversation occurs.
See [Prompts](Prompts.md#improve-with-ai).

Older tasks using an AI Task destination are disabled on upgrade, with their
definitions and execution history retained. Edit and explicitly choose a
conversation agent or Assist satellite before re-enabling. No automatic
destination substitution takes place.

The Jarvis integration exposes **Default AI Task**, **Default conversation
agent** and **Voice conversation block sensor** select entities. Changes
are persisted in the app and synchronized with the Settings page. Missing
or unavailable entities fail closed rather than falling back.

## Native sensors

The diagnostic device exposes active tasks, failed tasks (24h), next
execution, memory count, unread news, active feeds and saved prompts. These
read-only aggregates are part of the authenticated status request, refreshed
every 60 seconds. Zero is a valid count. Next execution is unknown when
there is no scheduled occurrence; it is not unavailable while connected.
On connection failure, entities become unavailable until recovery.

## Limits

The existing single dispatch worker prevents concurrent scheduled AI
execution. State schedules have per-task cooldowns, not a provider-specific
budget or rate limiter. Additional schedule conditions can be added later. Always review prompt and
agent/tool permissions before enabling autonomous execution.

Validation includes real SQLite event queue tests, authenticated route
tests, actual Home Assistant service-registry calls in an isolated HA core
test environment, and frontend compilation. Live HA OS behavior and resource
consumption still require user testing.
