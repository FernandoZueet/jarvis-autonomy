# Task scheduler — phase 3a

This phase implements a reusable internal Python scheduling domain, not an
active Home Assistant automation service. Installing app 0.3.0 migrates the
database and preserves the existing read-only bridge. It does not start a
scheduler worker or execute any Home Assistant action. The companion
integration remains at 0.2.0 (bridge protocol version 1).

## Components

- `tasks.models`: Pydantic definitions and timezone-aware scheduling.
- `tasks.store`: SQLAlchemy repository, atomic occurrence claims, CRUD,
  enable/disable, upcoming occurrence, execution history and recovery.
- `tasks.scheduler`: asyncio worker with an explicit handler registry,
  one concurrent execution and timeout handling. No dynamically imported
  handlers, shell commands, executable templates or untrusted Python.
- Migration `0003_task_scheduler` adds the task and execution tables to the
  existing SQLite database. Owner, creator and updater references reserve
  identity associations; they do not yet implement authorization.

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

- Tasks are disabled by default. Re-enabling calculates a fresh future occurrence.
- One worker serializes all dispatches. An immediate SQLite transaction plus a
  unique occurrence constraint and partial unique index prevents multiple claims
  for the same occurrence and overlapping executions of a task.
- A claim and advancement of the schedule are committed before the handler runs.
  A process interruption is recorded as `interrupted` on recovery; uncertain
  external side effects are never assumed to have succeeded or automatically retried.
- Default misfire policy: skip an occurrence more than 60 seconds late.
  Optional `run_once` coalesces missed occurrences into a single execution, only
  if the oldest pending occurrence is at most 24 hours old. No backlog replay.
- Handler timeout is 30 seconds by default, configurable from 1 to 120 seconds.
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

## Integration contract

Use a single scheduler instance in one process. Before starting it, register only
trusted handler functions. The eventual application service must authorize every
mutation, validate action-specific payloads, enforce execution policy, audit the
actor, and wake the worker after a committed mutation. The repository is internal;
it is not an authorization boundary. No external task API or MCP tool is registered
yet. Native Home Assistant action, event, conditions and AI dispatch are subsequent
steps. Resource usage has not yet been profiled on a real HA host.

## Tests

From the repository root:

```sh
PYTHONPATH=jarvis_autonomy/backend python -m pytest jarvis_autonomy/tests
```

Coverage includes phase-2 database migration, timezone-aware cron, validation,
CRUD, manual execution, one-off completion, coalescing, concurrent claims,
bounded history, dispatch failures, timeouts, cancellation and restart recovery.
