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
   task tools and exposure switches (implemented), then HA event triggers,
   conditions, per-agent limits and AI Task support.
4. **Memory:** persistent CRUD, provenance, expiration, indexed text search.
5. **News:** RSS/Atom ingestion, per-feed interval, safe HTTP, deduplication and
   retention; then favorites and OPML. Untrusted feed content cannot instruct tools.
6. **Prompts (accelerated):** named templates, HA Jinja rendering, preview, bounded
   revision history, task prompt_slug integration, native actions and individually
   gated MCP read/render tools (implemented). Managed composition by slug and
   default variables remain planned.
7. **Assist and MCP controls:** dynamic default entity selectors, richer satellite support,
   per-tool and per-module exposure toggle, backend enforcement, proactive
   conversation blocking conditions and rate limits. MCP authentication and
   authorization must precede exposure of any domain tool.
8. **Release readiness:** measure resources, run security and dependency
   checks, test backup/restore, add English wiki, GHCR multi-architecture builds,
   translations (English and Brazilian Portuguese), version compatibility matrix,
   public release and HACS listing submission.

Each phase should have tested acceptance criteria, small reviewable changes and
updated English documentation. GitHub repository ownership, license choice,
supported HA versions and distribution namespace are still open decisions.
