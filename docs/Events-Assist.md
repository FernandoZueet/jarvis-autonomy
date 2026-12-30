# Home Assistant events, AI Task and sensor controls

Jarvis can run a task after an approved Home Assistant entity transitions
between exact states or crosses a numeric threshold, as an alternative to one-time, interval, and cron schedules.
The application remains the single scheduler; the Home Assistant integration
forwards only selected live state transitions.

## Configuration

Open Settings → Devices & services → Jarvis Autonomy → Configure.

- **Allowed event entities:** choose only the HA entities whose state changes
  may be forwarded to the app. No entity is approved by default.
- **Default AI Task entity:** choose an optional approved `ai_task.*` entity
  for text generation.
- **Allowed targets:** approve specific conversation agents, Assist satellites
  or AI Task entities for individual tasks.
- **Block sensor:** existing Assist safety setting. A proactive satellite
  conversation is allowed only when the configured binary sensor is off.
  Unknown or unavailable sensor states block the conversation.

These permissions are enforced in the integration, independently of MCP.
Enabling a scheduler action does not grant access to arbitrary HA services.

## State-change task

Create a task in the Tasks tab and select **Home Assistant state change**.
Choose an approved entity, fill in a previous (`from_state`) or new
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
of 100 transitions; a full queue drops incoming events. No background
polling of individual entities is performed.

Events are state-only: entity ID, previous state, new state, and timestamp.
Attributes are not sent. State values are matched but are not automatically
inserted into AI prompts. Use a saved Jinja prompt to read the current HA
state at execution time. This avoids passing untrusted event text to the AI
as instructions. The event entity must also remain approved when a prompt is
dispatched. External event buses, arbitrary event types, and historical replay are not implemented.

## AI Task generation

An AI Task destination uses Home Assistant's
[`ai_task.generate_data`](https://www.home-assistant.io/actions/ai_task.generate_data/)
action with the rendered prompt as instructions. The plain-text response is
stored in the task run history. It does not invoke a conversation agent,
start a voice conversation, send attachments, or run arbitrary HA actions.

Choose **Default AI Task** in the task editor to use the current approved
default; or select an individual approved AI Task entity. Native calls use
`use_default_ai_task: true` (cannot be combined with `target`) or the
specific `target: ai_task.example`.

The Jarvis integration also exposes a **Default AI Task** select entity.
Changing the select chooses an entity from the explicitly approved
`ai_task.*` IDs, or `none`. HA restores the previous selection only when it
is still approved after restart; otherwise the configured default is used.
Missing or unavailable entities cause a run to fail closed instead of falling
back to another AI provider.

## Native sensors

The integration's diagnostic device exposes the active-task count, next
execution timestamp, failed-task count, memory count, unread-news count,
active-feed count, and saved-prompt count. These values are fetched once
every 60 seconds via the authenticated task bridge. They are unavailable if
the bridge token is not configured, the application statistics endpoint is
unavailable, or the latest status request failed. The next execution
timestamp is unknown while no scheduled occurrence is queued; event-based
tasks waiting for a transition have no next execution timestamp.

The existing connectivity binary sensor remains separate and reports the
read-only application bridge health. Each AI Task select option is checked
against the administrator-approved destinations.

## Limits

The existing single dispatch worker prevents concurrent scheduled AI
execution. State schedules have per-task cooldowns, not a provider-specific
budget or rate limiter. Additional conditions and structured AI Task responses can be added later. Always review prompt and
agent/tool permissions before enabling autonomous execution.

Validation includes real SQLite event queue tests, authenticated route
tests, actual Home Assistant service-registry calls in an isolated HA core
test environment, and frontend compilation. Live HA OS behavior and resource
consumption still require user testing.
