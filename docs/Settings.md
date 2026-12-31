# Settings and native selects (0.10.0)

Open **Settings** in the Jarvis app's Ingress panel. The companion
integration sends a bounded catalog of entity IDs and display names, without
states or attributes. Refresh the page if the integration was just started.

| Setting | Behavior |
| --- | --- |
| Default conversation agent | Processes instructions when a task does not specify another destination. |
| Default AI Task | Used only for manual Improve with AI requests in the Tasks and Prompts editors. |
| Voice conversation block sensor | Prevents proactive Assist satellite starts unless the selected binary sensor is off. |
| Additional allowed destinations | Optional agents and satellites available to individual tasks. The default conversation agent is automatically permitted. |
| Allow MCP prompt execution | Enables shared-prompt rendering and MCP-owned AI task dispatch, subject to individual tool and sharing switches. |
| Daily AI limit | Maximum scheduled-task dispatch attempts in a rolling 24-hour window, including Run now; 0 pauses task dispatch. Manual editor improvements are independent. |

The first three settings are also native HA select entities. They read and
write the same persisted app configuration. Select values are synchronized
on the next settings heartbeat (five seconds); the entity catalog refreshes
every minute. The integration fails closed when settings are unavailable.
A settings revision prevents lost edits from competing clients.
Event entity authorization is managed in Home Assistant's Assist exposure
settings, not in Jarvis. Only entities exposed to Assist and currently used
by an enabled state-change task are monitored; revoking exposure suspends
trigger delivery without deleting the task. Existing Jarvis event allowlists
are ignored during migration.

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
