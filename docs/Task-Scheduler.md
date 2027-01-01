# Task scheduler — phase 3e

App 0.7.0 runs the scheduling domain and exposes a task management panel.
The optional task bridge delivers `ha.prompt` to the companion integration;
`system.record` has no external side effects. The status bridge remains protocol 1. See [Native Tasks](Native-Tasks.md).

## Components

- `tasks.models`: Pydantic definitions and timezone-aware scheduling.
- `tasks.store`: SQLAlchemy repository, atomic occurrence claims, CRUD,
  enable/disable, upcoming occurrence, execution history and recovery.
- `tasks.service` and `tasks.routes`: shared application service and versioned
  panel API; panel, native and MCP APIs share task validation and storage.
- `tasks.scheduler`: asyncio worker with an explicit handler registry,
  one concurrent execution and timeout handling. No dynamically imported
  handlers, shell commands, executable templates or untrusted Python.
- Migration `0003_task_scheduler` adds the task and execution tables to the
  existing SQLite database. Owner, creator and updater references reserve
  identity associations. Panel mutations populate them with the authenticated
  Home Assistant identity.

## Schedule semantics

| Kind | Format |
| --- | --- |
| Once | ISO 8601 datetime including timezone or offset; future only |
| Interval | 60 seconds to 365 days; fixed cadence from enablement or schedule change |
| Cron | Five numeric fields, standard wildcards, ranges, lists and steps; IANA timezone (UTC by default) |

Timestamps are stored as UTC Unix seconds. Cron uses pinned croniter and timezone
data; its standard day-of-month/day-of-week OR behavior applies. DST behavior
follows the library's timezone-aware calculation. No seconds field, special
aliases, random or hashed expressions. Cron searches are limited to eight years.
One-off tasks become disabled when the scheduled occurrence is claimed or skipped.
Manual execution is allowed only for enabled tasks and does not consume or shift
the scheduled occurrence. A completed one-off needs a new future date to re-enable.

## Safety and recovery

- Tasks created in the panel, through the native API, or through MCP are enabled immediately. Re-enabling calculates a fresh future occurrence.
- One worker serializes all dispatches. An immediate SQLite transaction plus a
  unique occurrence constraint and partial unique index prevents multiple claims
  for the same occurrence and overlapping executions of a task.
- A claim and advancement of the schedule are committed before the handler runs.
  A process interruption is recorded as `interrupted` on recovery; uncertain
  external side effects are never assumed to have succeeded or automatically retried.
- Default misfire policy: skip an occurrence more than 60 seconds late.
  Optional `run_once` coalesces missed occurrences into a single execution, only
  if the oldest pending occurrence is at most 24 hours old. No backlog replay.
- Handler timeout is 30 seconds for test tasks; the internal model supports 1 to 120 seconds.
  A timeout or cancellation cannot guarantee that an external side effect was
  reversed. Handlers must be asynchronous and cancellation-cooperative.
- Disabling prevents new claims but does not abort an already running handler.
  Editing or deleting a running task is rejected. Deletion removes that task's
  execution history. Keep the most recent 100 completed runs per task and at most
  one in-progress run. Task count is capped at 1,000. Payloads are capped at 16 KiB and errors store only safe
  outcome codes rather than raw exceptions.
- SQLAlchemy connections remain short-lived. The worker waits until the next
  occurrence or a wake signal, checking the wall clock at most every 60 seconds
  while idle. Blocking SQLite access is offloaded to a thread from the worker.

## Panel and API

Open Jarvis Autonomy from Home Assistant. Create a task using an interval, a
one-time date or a cron expression. Enable the task, select **Run now** to
run the text prompt (or record-only test), or wait until its scheduled time and refresh the list.
**History** displays real persisted outcomes. A new task is disabled by default.

The task prompt uses the same Jinja editor and entity autocomplete as saved
prompts. To retrieve a specific saved prompt property, use its Home Assistant
sensor in an expression such as
`{{ state_attr('sensor.jarvis_autonomy_prompt_morning_briefing', 'template') }}`.
Use the actual entity ID. This returns raw text, not recursively rendered
Jinja; see [Home Assistant entities](Prompts.md#home-assistant-entities).

All routes below use the relative Ingress URL and require the authenticated
Home Assistant user context (or the explicit loopback-only development mode).
Mutation requests require the custom `X-Jarvis-Panel: 1` header, reject
cross-site fetches, and use JSON for requests with a body. Bodies are limited
to 32 KiB. No CORS is enabled. The read-only bridge token is not accepted
as panel authentication.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /api/v1/tasks | List (limit, offset) |
| POST | /api/v1/tasks | Create disabled task |
| GET | /api/v1/tasks/{id} | Retrieve |
| PUT | /api/v1/tasks/{id} | Update definition |
| PATCH | /api/v1/tasks/{id}/enabled | Enable or disable |
| DELETE | /api/v1/tasks/{id} | Delete task and history |
| GET | /api/v1/tasks/{id}/runs | Read history (limit, offset) |
| POST | /api/v1/tasks/{id}/runs | Run enabled task now |

A create or update accepts name, schedule, misfire policy and optional prompt.
New and edited tasks use direct prompt text; legacy saved-prompt references remain readable. See [Prompts](Prompts.md). Handler
name and payload are set by the application service; arbitrary actions cannot
be injected. Requests to execute while the worker is busy return 409 instead
of creating an unbounded queue. Application mutations use the same repository
and audit records in the same transaction. The most recent 10,000 accepted
panel audit entries are retained. Invalid input and failed authorization are
not automatically added to audit storage.

The current policy is a shared workspace for authenticated Ingress users,
not role-based authorization. User IDs are read only from trusted Supervisor
requests, mapped into the existing users table and used for ownership and audit.
Unknown Ingress identities and disabled local users are denied; in development,
a synthetic local identity is used. Do not interpret panel_admin as a general
administrative authorization API. The native integration optionally manages and dispatches prompt tasks using a
distinct capability token and HA admin actions. Configuring the agent grants
shared panel users access to its tools through scheduled prompts. Arbitrary
service dispatch and detailed role permissions remain future work. AI Task is available only to the manual editor improvement workflow; it is not an autonomous destination. No privileged
Supervisor Core API access is requested.

Use a single scheduler instance in one process. The eventual production action
service must enforce action-specific authorization, validation and execution
policy before dispatching real effects. The repository is internal; it is not
an authorization boundary. Resource usage has not yet been profiled on a
real HA host.

## Tests

From the repository root:

```sh
PYTHONPATH=jarvis_autonomy/backend python -m pytest jarvis_autonomy/tests
```

Coverage includes phase-2 database migration, timezone-aware cron, validation,
CRUD, manual execution, one-off completion, coalescing, concurrent claims,
bounded history, dispatch failures, timeouts, cancellation and restart recovery, plus panel identity, CSRF
protection, API validation, audit, manual runs and automatic test executions.

## Retired schedules and destinations

State-change schedules and Assist satellite destinations are disabled at startup and retained for editing; their history is preserved. Select a supported time schedule and conversation agent before enabling them again.

AI dispatch is also constrained by the `daily_ai_limit` app option (20 by
default, 0 disables dispatch). A persistent rolling 24-hour reservation counts
each authorized dispatch attempt, even if a later result is lost. Record-only
tasks and render previews are unaffected. This is an aggregate budget, not
a provider-specific billing limit.

Completed one-time tasks created with a retention period are automatically deleted with their history after the configured number of days (default: 1). Recurring tasks, failed tasks and legacy tasks without a saved retention period are preserved.

The Tasks page sorts by the nearest next execution and supports text, enabled status and local-date filters. Tasks without a next execution appear last when no date filter is applied. Leaving and returning to a page refreshes its list and closes open editors.


### Choosing a conversation agent in the panel

The task destination selector uses the Home Assistant entity catalog as well as previously approved destinations. Saving a task with a different listed conversation agent adds that agent to the shared approved destinations, so scheduled execution can use it. This approval also makes the agent available to MCP tasks subject to their existing permissions. The catalog requires a current connection to the companion integration; existing unavailable destinations remain visible while editing.
