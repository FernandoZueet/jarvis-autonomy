# Jarvis Autonomy

A lightweight, modular autonomy layer for Home Assistant. It extends existing
Home Assistant conversation agents rather than implementing a separate LLM
runtime.

**Status: Integrated autonomy development — 0.14.0.** This is not a production release or a validated HACS listing.

## Scope

The eventual product consists of a Home Assistant app (Docker) and a companion
custom integration distributed through HACS. The app owns the domain logic,
SQLite persistence, background processing, MCP tools and a React panel. The
integration will be a thin asynchronous adapter for native actions and entities.

See [Architecture](docs/Architecture.md),
[Roadmap](docs/Roadmap.md), [Security](SECURITY.md), and
[Development](docs/Development.md) and [Home Assistant Integration](docs/Home-Assistant-Integration.md). Documentation, wiki pages, comments,
commit messages and release notes are maintained in English.

## Current implementation

- FastAPI health endpoint and asynchronous startup.
- React + TypeScript panel, built with relative assets for Ingress.
- SQLite WAL database with a versioned Alembic migration and future identity,
  roles, permissions, API key digests and audit data structures.
- Ingress-only access boundary by default; loopback-only development mode.
- Container build definition and app metadata.
- Automated foundation and bridge tests.
- Automatically provisioned, token-protected status bridge, persistent app identity and companion integration source.
- HACS metadata, config flow, connectivity entity, diagnostics and a read-only native action.

- Internal task scheduling domain, durable time triggers, execution history, and
  single-worker dispatch with crash recovery. See [Task Scheduler](docs/Task-Scheduler.md).

- Task management panel and authenticated Ingress API with creation, editing,
  enable/disable, deletion, manual runs and history. Supports record-only tests
  and scheduled conversation prompts.
- Home Assistant user identity mapping and bounded audit history for panel mutations.

- Optional native task actions and text prompts sent to an explicitly selected
  Home Assistant conversation agent through the single companion integration.

- Optional authenticated MCP task server with persistent module and per-tool
  exposure, MCP-owned task isolation and configurable prompt execution (enabled by default for new installations).
  See [MCP Tools](docs/MCP-Tools.md).

Named Jinja prompts support CRUD, revision history, rendering via Home Assistant,
optional MCP exposure and a task source by slug. See [Prompts](docs/Prompts.md).
Version 0.9.0 adds persistent [Memory](docs/Memory.md), [News feeds](docs/News.md),
[AI Task and retired features](docs/Events-Assist.md), native sensors and
AI Task selector, and a rolling daily AI dispatch limit. Modules share a single
SQLite database, a React panel and independently gated MCP tools. Update both
components together. No arbitrary service dispatch or separate login is exposed. See [Native Tasks](docs/Native-Tasks.md).

Version 0.10.0 adds automatic Supervisor discovery, a dedicated [Settings](docs/Settings.md) page, synchronized native selects, read-only aggregate sensors, inline Jinja tasks and an in-app help guide. Saved prompt default variables are no longer used.

Version 0.12.0 uses Assist exposure for event authorization, monitors only entities used by enabled tasks, adds daily news cleanup and article deletion/read actions, and provides a shared Jinja CodeMirror editor with entity autocomplete. MCP-created memories are shared automatically.

Version 0.12.1 simplifies the in-app prompt examples and documentation to use plain text and native Home Assistant Jinja without runtime variables.

Version 0.12.2 unifies the task and prompt editor layout and explains how to access saved prompt attributes through Home Assistant entities.

Version 0.13.0 reserves the default AI Task for manual **Improve with AI** in the shared editors. Scheduled destinations are conversation agents; legacy AI Task, state-change and satellite tasks are disabled and retained for editing.

## Documentation

See [Release checklist](docs/Release-Checklist.md) for the remaining HA OS,
security, backup and HACS validation gates.

## Local development

See [Development](docs/Development.md) and [Home Assistant Integration](docs/Home-Assistant-Integration.md). The panel reports real backend health and execution history. Features listed as
planned are not available yet.

Version 0.14.0 adds completed one-time task retention, prompt export and refreshed defaults and interface.

## Home Assistant actions

The companion integration exposes the following native actions in the
`jarvis_autonomy` domain. Details and input fields are available in Home
Assistant Developer Tools → Actions and in the linked guides.

| Area | Actions | Guide |
| --- | --- | --- |
| Health | `get_status` | [Integration](docs/Home-Assistant-Integration.md) |
| Tasks | `create_task`, `update_task`, `set_task_enabled`, `delete_task`, `run_task`, `get_task`, `list_tasks`, `get_task_runs` | [Tasks](docs/Native-Tasks.md) |
| Prompts | `create_prompt`, `update_prompt`, `delete_prompt`, `get_prompt`, `list_prompts`, `render_prompt`, `get_prompt_revisions` | [Prompts](docs/Prompts.md) |
| Memory | `create_memory`, `update_memory`, `delete_memory`, `get_memory`, `list_memory` | [Memory](docs/Memory.md) |
| Feeds and articles | `create_feed`, `update_feed`, `delete_feed`, `get_feed`, `list_feeds`, `refresh_feed`, `list_news`, `get_news_article`, `update_news_article`, `export_feeds`, `import_feeds` | [News](docs/News.md) |

## MCP tools

Availability depends on the MCP connection, module and individual tool
settings. MCP-owned task and memory operations retain their ownership and
sharing restrictions. See [MCP tools](docs/MCP-Tools.md) for arguments and
permissions.

| Area | Tools |
| --- | --- |
| Tasks | `tasks_list`, `tasks_get`, `tasks_create`, `tasks_update`, `tasks_set_enabled`, `tasks_delete`, `tasks_run`, `tasks_targets`, `tasks_history` |
| Prompts | `prompts_create`, `prompts_list`, `prompts_render` |
| Memory | `memory_search`, `memory_get`, `memory_create`, `memory_update`, `memory_delete` |
| News | `news_create_feed`, `news_list_feeds`, `news_search`, `news_mark_read`, `news_get_article` |

News feed and article list tools return up to five results per call; use the
`offset` argument to continue. New feeds poll every six hours by default.

## Panel screenshots

The following screenshots use an isolated local preview and demonstration data.

![Jarvis Autonomy overview](docs/images/overview.jpg)

![Jarvis Autonomy news page](docs/images/news-panel.jpg)

See the [limited security review](docs/Security-Review.md) and
[release checklist](docs/Release-Checklist.md) before production use.
