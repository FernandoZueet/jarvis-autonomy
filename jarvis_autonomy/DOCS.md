# Jarvis Autonomy

Manage schedules, named prompts, memory, news and MCP tools through Home
Assistant Ingress. Update both the app and the custom integration to 0.13.0.

1. Start the app. It creates distinct private connection credentials and
   publishes them through authenticated Supervisor discovery.
2. Confirm Jarvis Autonomy in Home Assistant Settings > Devices & services;
   existing installations should reload the companion integration after updating.
3. Open Jarvis **Settings** to choose a default conversation agent, AI Task,
   optional voice conversation block sensor and additional destinations.
   Event entities are managed through Home Assistant Assist exposure. Native
   selects mirror the three default choices.
4. Create a task using plain text, inline Jinja, or a saved prompt slug. New
   tasks start disabled. Only trusted administrators should author templates.
5. Use **MCP tools** to enable the individual tools and **Settings** to
   grant MCP prompt execution when desired. Confirm the discovered MCP client
   and expose its tools to your conversation agent.

No manual credentials are required when using Supervisor. Home Assistant Container installations use manual configuration with the app URL and one app-specific integration token (`JARVIS_TASK_TOKEN`). Internal credentials remain private and
must not be logged or exposed outside the Home Assistant network. Ingress is
a shared authenticated administrative workspace, not independent role-based access.

The daily limit defaults to 100 scheduled-task AI dispatch attempts per rolling 24 hours;
0 pauses scheduled-task AI dispatch. It is configurable in Settings. Record-only tasks,
memory, feeds, prompt preview and manual Improve with AI requests do not consume quota. Older tasks using AI Task as a destination are disabled until edited. AI Task is now used only for manual editor suggestions. Imported news text is
untrusted data; only public direct HTTP(S) RSS/Atom endpoints are supported.

The in-app **Help & guides** page has examples. Read the documentation and
release checklist in the repository. Back up before upgrading. Existing
tasks and saved prompts are preserved, but saved default variables are no
longer used. Write plain text or Home Assistant Jinja directly in the editor.
Automatic discovery and the physical Assist flow still require testing on
a real Home Assistant OS installation before a production release.
