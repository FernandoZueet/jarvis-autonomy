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
  exposure, MCP-owned task isolation and opt-in prompt execution.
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
