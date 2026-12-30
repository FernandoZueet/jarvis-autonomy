# Jarvis Autonomy

Manage schedules, execution history and MCP tools through Ingress. App and
companion integration 0.7.0 send scheduled text prompts to the configured Home
Assistant conversation agent or an allowed Assist satellite. The read-only bridge token is separate; set
the optional task token in app Configuration and integration options, then
select the default agent and optional allowed destinations and blocking sensor. MCP prompt execution requires additional opt-in.
See docs/Native-Tasks.md and docs/MCP-Tools.md in the repository. Existing script
tasks are disabled on upgrade, preserving their history.

Version 0.8.0 adds the Prompts tab, named Jinja templates, live preview,
revision history and prompt_slug scheduling. Enable template rendering in
the companion integration options; only trusted users should edit templates.
Each prompt is private to the app by default. See docs/Prompts.md.

Version 0.9.0 adds memory, news, Home Assistant state triggers and AI Task
generation. Configure the separate task token and approved destinations/event
entities in the companion integration. The `daily_ai_limit` app option
defaults to 100 scheduled or manual AI dispatch attempts per rolling 24 hours;
0 blocks AI dispatch. Record-only tasks, memory and feeds do not consume the
quota. MCP module/tool switches are off by default for new modules.

Only public direct HTTP(S) RSS/Atom endpoints are supported (no redirects,
private addresses or credentials). Keep untrusted feed and memory text as data.
Read docs/Memory.md, docs/News.md, docs/Events-Assist.md and
docs/Release-Checklist.md before enabling autonomous behavior.
