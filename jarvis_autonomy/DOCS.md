# Jarvis Autonomy

Manage schedules, execution history and MCP tools through Ingress. App and
companion integration 0.7.0 send scheduled text prompts to the configured Home
Assistant conversation agent or an allowed Assist satellite. The read-only bridge token is separate; set
the optional task token in app Configuration and integration options, then
select the default agent and optional allowed destinations and blocking sensor. MCP prompt execution requires additional opt-in.
See docs/Native-Tasks.md and docs/MCP-Tools.md in the repository. Existing script
tasks are disabled on upgrade, preserving their history.
