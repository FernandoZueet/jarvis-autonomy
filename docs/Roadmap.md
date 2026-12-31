# Roadmap

Deliver incrementally. Do not enable autonomous behavior before its permission,
audit and recovery mechanisms have been tested.

1. **Foundation:** repository and English documentation, app package, React shell,
   API health, migrations, initial identity model, access boundary and tests.
   Acceptance: backend and frontend build, migration is repeatable, proxy and
   direct accesses are tested, container is subsequently validated on HA OS.
2. **Home Assistant integration and HACS:** config flow, async client, authenticated
   app bridge, connection sensor, stable identifiers, services registration,
   unload, diagnostics and reauthentication. Add manifest.json, hacs.json,
   translations, hassfest and HACS workflows; test on real HA OS before publishing.
3. **Tasks:** internal time-trigger scheduler and recovery foundation (implemented),
   authenticated task management API and React UI in test mode (implemented),
   single-instance native actions, scheduled text prompts and opt-in satellite
   start-conversation dispatch with blocking sensor (implemented), MCP
   task tools and exposure switches, approved HA state and numeric threshold
   triggers with cooldown and a global rolling daily dispatch
   limit (implemented). Richer compound conditions and per-agent budgets remain planned.
4. **Memory (implemented):** persistent CRUD, provenance, expiration, SQLite FTS5
   search, categories, tags, native actions and per-record MCP sharing.
5. **News (implemented):** RSS/Atom ingestion, per-feed intervals, guarded public HTTP,
   deduplication, retention, favorites, read/unread status, OPML import/export, native actions and
   per-feed MCP sharing. Untrusted feed content cannot instruct tools.
6. **Prompts (accelerated):** named templates, HA Jinja rendering, preview, bounded
   revision history, task prompt_slug integration, native actions and individually
   gated MCP read/render tools, inline Jinja and manual AI-assisted editor suggestions (implemented). Managed composition by slug
   remains planned.
7. **Assist and MCP controls (implemented foundation):** approved destination and
   event entities, AI Task select, diagnostic sensors, existing satellite blocking
   sensor, per-tool and per-module toggles and backend enforcement. Richer approval
   policy and per-destination notification delivery remain future extensions.
8. **Release readiness (pending real-device testing):** measure resources, run security and dependency
   checks, test backup/restore, add English wiki, GHCR multi-architecture builds,
   translations (English and Brazilian Portuguese), version compatibility matrix,
   public release and HACS listing submission.

Each phase should have tested acceptance criteria, small reviewable changes and
updated English documentation. GitHub repository ownership, license choice,
supported HA versions and distribution namespace are still open decisions.
