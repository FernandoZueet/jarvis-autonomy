# Jarvis Autonomy

Manage and test schedules through Ingress. App and integration 0.5.0 add
optional native task actions and approved Home Assistant script execution.
The existing bridge_token is read-only. To opt in to native task management,
set a separate task_token in app configuration and integration options, then
choose the scripts that may execute. See docs/Native-Tasks.md in the repository.
Panel-created tasks remain test-only. App 0.6.0 adds opt-in MCP task tools with per-tool toggles. See docs/MCP-Tools.md. No AI calls are performed by the app.
