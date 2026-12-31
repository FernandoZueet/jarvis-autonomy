# Settings and native selects (0.10.0)

Open **Settings** in the Jarvis app's Ingress panel. The companion
integration sends a bounded catalog of entity IDs and display names, without
states or attributes. Refresh the page if the integration was just started.

| Setting | Behavior |
| --- | --- |
| Default conversation agent | Processes instructions when a task does not specify another destination. |
| Default AI Task | Used only for manual Improve with AI requests in the Tasks and Prompts editors. |
| Allow MCP prompt execution | Enables shared-prompt rendering and MCP-owned AI task dispatch, subject to individual tool and sharing switches. Defaults to on for new installations; saved settings are preserved. |
| Daily AI limit | Maximum scheduled-task dispatch attempts in a rolling 24-hour window, including Run now; 0 pauses task dispatch. Manual editor improvements are independent. |

The task editor requires a default conversation agent before saving and offers a shortcut to Settings. Improve with AI buttons appear only when a default AI Task is selected.

## Upgrade

Back up and update the app and companion integration together. Existing
configuration-entry options initialize the database only once. Reload the
integration to obtain discovered credentials and migrate legacy settings.
App settings are now authoritative; legacy options are not edited in the
integration configuration flow. Legacy app option values, if still present,
are used as initial defaults until Settings is saved.

No manual credential entry is required. Private generated credentials are
stored in the app data directory and conveyed through Supervisor discovery;
protect backups. Never grant unauthenticated callers access to native tools.

Jinja rendering is enabled for trusted administrator tasks, whether typed
directly or saved by slug. MCP cannot author or execute arbitrary Jinja
source; enable individual prompt tools and share the named prompt instead.
The in-app Help & guides page includes working examples for all modules.
