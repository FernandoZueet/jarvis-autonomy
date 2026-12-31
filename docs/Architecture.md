# Architecture

## Deployment

The product uses a modular monolith: one app container and one lightweight
Home Assistant custom integration. Serve the compiled React UI through Ingress
and keep the backend in the same container. No Redis, standalone vector database,
Node runtime in production, or additional LLM process is planned for the base system.

The single companion integration will use Home Assistant's configuration entries,
shared HTTP session, asynchronous networking, reload/unload lifecycle, translated
actions, diagnostics and repair flows. The integration will not open the app's
database. All frontend, MCP and native action requests use shared application
services, validation and repositories.

App data lives under /data/jarvis and is included in Home Assistant backups.
Database migrations have a single owner, the app. Use SQLite WAL, foreign keys,
short transactions, indexes, bounded history and a verified backup/restore process.
SQLAlchemy and Alembic are the agreed persistence stack. Blocking I/O must stay
off the async event loop.

## Domain modules

| Module | Responsibility |
| --- | --- |
| Tasks | CRUD, enable/disable, pause until, expiry, run now, history, cron, one-off, interval, state and numeric events, solar triggers and conditions |
| Memory | CRUD, categories, tags, expiry, provenance, search; optional semantic search later |
| News | RSS/Atom subscription CRUD, enable/disable, refresh, polling, deduplication, search, read/favorite, retention, OPML |
| Prompts | Named Jinja templates, validated variables, composition, versioning, preview, restoration and manual AI-assisted editing |
| Assist | Discover conversation agents, AI Task entities and satellites; announce, ask and start conversation |
| Execution | Dispatch approved conversation or Assist satellite requests through Home Assistant without a separate LLM engine |
| Security | Identity, authentication foundation, per-tool allow rules, policy checks, redaction and audit |

A task stores a durable ID, owner and creator, triggers, conditions, actions,
agent/entity overrides, enabled status and execution policy. Execution status is
separate from enabled status. The scheduler must define misfire, deduplication,
timeouts, cancellation and bounded retry behavior before enabling autonomous tasks.
A crashed run with uncertain side effects must not be automatically replayed.

## Home Assistant entities

Planned native entities: online binary sensor; active task count; next execution;
failed task count; memory count; unread news; active feed count; prompt count;
default AI Task select; default conversation agent select; preferred satellite
select; autonomy-level select; global execution switch; proactive conversation
switch; refresh feeds button; daily AI execution limit number.

Discover options dynamically. Do not silently substitute a missing preferred
agent or satellite. Use stable entity IDs. Prefer push updates.

AI Task is a one-shot data generation interface, used only for manual editor suggestions, distinct from a conversation agent that can use tools. The latter executes through conversation.process.
Voice conversations use assist_satellite.start_conversation only when supported
by the satellite's configured pipeline. Do not assume a selected conversation
agent can override a satellite's pipeline. Use existing Home Assistant notification
scripts instead of implementing a new notification engine.

## Prompt rendering

Use Home Assistant's genuine Jinja renderer for HA functions. Version 0.8.0
implements named prompts, revisions, a separate preview handoff, explicit HA
rendering opt-in and task slug references. See [Prompts](Prompts.md). Only
trusted administrator-controlled users should author templates. Named composition must have a documented,
bounded resolution strategy (including cycles and output limits); a custom
prompt() helper is not assumed to be available natively. Keep untrusted news
and memory contents as data, not executable Jinja or system instructions.

## Access and authorization

Ingress authenticates the panel through Home Assistant and is limited to the
Supervisor proxy. Other MCP and native-action APIs will require explicit
authentication, not trust merely because a request is on a local network.
The development bridge implements an automatically provisioned Bearer credential for read-only status. A distinct automatically provisioned task credential permits native management, one-time prompt handoffs and read-only status. Standalone setup needs only the task credential. It is bound to the installation identity. The HA integration calls only the explicitly selected default or permitted conversation agent/satellite. A satellite uses its own pipeline. An optional binary sensor blocks proactive voice conversations. The agent tool permissions determine its effective authority. Do not use the highly privileged Supervisor Core API token by
default without assessing whether a narrower adapter is possible.

The initial database reserves users, roles, permissions, relationships, key
digests and audit records; it creates no login credentials or default privileged
user. The shared Ingress panel maps trusted HA user IDs to local users and records
owner, creator and updater references plus accepted mutation audits. It does not
grant roles or implement per-resource authorization. See the task scheduler
guide for the current shared-workspace policy. Configuring a conversation agent opts into real
effects for this workspace. Fine-grained user/agent permissions remain planned.
All mutation paths must pass the same authorization policy. A disabled MCP module
or tool is removed from discovery and enforced at execution time for cached
clients as well. Internal module availability is separate from tool exposure.

Proactive conversations require explicit enablement, permission checks, a
compatible available satellite, blocking conditions over HA binary sensors and
helpers (AND/OR, per-satellite or global), cooldown and an unavailable-state policy.
Default to blocking when the chosen safety condition cannot be evaluated.

## Performance targets

Target 50–150 MB idle app RSS and less than 1% of one CPU core on a defined
reference host. These are goals, not measured results. Test cold start, steady
state, RSS ingestion, event bursts and concurrent requests. Avoid continuous
polling and unnecessary AI calls. Bound queues, storage, response sizes and
scheduler concurrency. Use SQLite full-text search before evaluating embeddings.

## Official references

- https://contributors.home-assistant.io/apps/
- https://contributors.home-assistant.io/apps/guides/ingress/
- https://contributors.home-assistant.io/apps/guides/security/
- https://contributors.home-assistant.io/core/quality-scale/
- https://contributors.home-assistant.io/core/integrations/actions/
- https://contributors.home-assistant.io/core/internals/conversation-api/
- https://www.home-assistant.io/actions/ai_task.generate_data/
- https://www.home-assistant.io/actions/assist_satellite.start_conversation/
- https://hacs.dev/docs/publish/integration/
- https://hacs.dev/docs/publish/include/

## Integrated domains (0.9.0)

Memory CRUD and FTS5 search, news collection and retention, named prompt
rendering, state-event scheduling and manual AI-assisted editing are independent
modules in the same app. A single news worker performs bounded public feed
requests independently of the one AI dispatch worker. A rolling 24-hour
quota stored in SQLite limits prompt dispatch attempts (including uncertain
attempts). Editor improvements use a separate authenticated, bounded in-memory handoff; only the default AI Task receives raw text and guidance. No additional AI provider or database service is required.
Home Assistant's existing task bridge provides low-frequency diagnostic
counters and the companion AI Task selector.
