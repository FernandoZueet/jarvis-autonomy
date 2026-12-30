# Named prompts

Jarvis Autonomy provides named, reusable Jinja prompt templates. Update both
the app and the integration to the same version. The existing task and MCP configuration remains valid.

## Enable rendering

In Home Assistant, open Settings > Devices & services > Jarvis Autonomy >
Configure. Keep the configured task token and enable **Allow registered Jinja
templates (trusted users only)**. Save to reload the integration. Rendering is
off by default. The app learns the capability through the authenticated bridge
and rejects previews if the renderer is unavailable.

The templates are evaluated by Home Assistant's own Jinja renderer, with live
entity state, date/time functions and installed HA template functions. No
Jinja interpreter, new AI provider or additional container is installed in
the app. The preview renders text only; it does not invoke the AI or start a
voice conversation.

## Create a saved prompt

Open the **Prompts** tab in the app, select **New prompt**, and enter a
human-readable name, stable lowercase slug, description and Jinja source.
For example:

- Name: Morning briefing
- Slug: `morning_briefing`
- Template:

```jinja
Today is {{ now().strftime('%A') }}.
The temperature outside is {{ states('sensor.outdoor_temperature') }} °C.
{% if is_state('binary_sensor.work_day', 'on') %}
Today is a working day.
{% endif %}
Prepare a short summary for {{ variables.name | default('the user') }}.
```

The entity IDs in this example must match the local HA installation.
Choose **Render preview** to evaluate an unsaved draft. The optional JSON
variables object supplies values under the `variables` namespace, for example
`{"name": "Fernando"}`. Variables are data, never recursively evaluated as Jinja.

Use **Default variables (JSON)** to store reusable data alongside the template.
For example, save `{"name":"Fernando","city":"Andradas"}` and the template can
read `variables.name` and `variables.city`. Render requests and scheduled tasks
may override top-level keys; the latest saved defaults are merged at execution
time. The optional preview overrides are not saved. Defaults and overrides
are JSON objects, never template source. The merged result must satisfy the
same 32-key and 4 KiB limits.

Save the prompt. Slugs cannot be renamed after creation because tasks reference
them. Names, descriptions and templates remain editable. Each save creates a
new revision, including the default variables; the latest 20 are retained. Restore a previous revision into the
editor and save it as a new revision. The current MCP sharing permission is
not restored from historical revisions. Concurrent edits require the current
revision number. Deleting a prompt referenced by any task is rejected, including
disabled tasks.

## Scheduled tasks

In Tasks, select **Saved prompt (Jinja)** under Prompt source, choose the slug,
and optionally provide variables. Free-text tasks continue to work and are not
interpreted as templates.

```yaml
action: jarvis_autonomy.create_task
data:
  name: Morning briefing
  prompt_slug: morning_briefing
  variables:
    name: Fernando
  schedule:
    kind: cron
    expression: "0 8 * * *"
    timezone: America/Sao_Paulo
```

The task uses the latest saved revision at the time of execution. The worker
renders it and passes the resulting text to the configured conversation agent
or satellite context, using the same destination and safety policies as free
text. The satellite opening message remains literal text. A task cannot have
both `prompt` and `prompt_slug`. Invalid templates, missing variables and
unavailable renderers fail the occurrence without invoking the agent.

## Native actions

All of these actions require the existing authenticated native task bridge and
administrator action access. No configuration entry ID is required.

| Action | Purpose |
| --- | --- |
| jarvis_autonomy.create_prompt | Create a named template |
| jarvis_autonomy.update_prompt | Update by slug and current revision |
| jarvis_autonomy.get_prompt | Read a saved template |
| jarvis_autonomy.list_prompts | List metadata |
| jarvis_autonomy.render_prompt | Render by slug and optional variables; returns output |
| jarvis_autonomy.get_prompt_revisions | List retained revisions |
| jarvis_autonomy.delete_prompt | Delete unreferenced template |

Example:

```yaml
action: jarvis_autonomy.render_prompt
data:
  slug: morning_briefing
  variables:
    name: Fernando
response_variable: briefing
```

The rendered text is available as `{{ briefing.output }}`.

## MCP

Prompts are private to the application by default. To expose a saved prompt,
turn on **Share this prompt with MCP** in its editor. In MCP tools enable the
Prompts module and individually select the desired tools:

- `prompts_list`: list metadata for shared prompts only (no Jinja source).
- `prompts_render`: render a shared prompt by slug and optional
  `variables_json` (JSON object encoded as a string). Requires the app's
  separate `mcp_allow_prompts` execution capability, the HA rendering option,
  and the enabled MCP tool. Does not send the text to the AI itself.

The Tasks MCP tools accept `prompt_slug` and optional `variables_json` as
alternatives to text prompts. Creating, enabling or running a slug-based task
requires `mcp_allow_prompts` and a shared prompt. Removing the individual
prompt's sharing permission blocks future MCP-owned executions, independently
of task enabled state. Tool/module switches control new calls rather than
canceling existing tasks. MCP cannot create, edit or delete executable Jinja.

## Security and resource limits

Only trusted, administrator-controlled users should author templates. Ingress
currently uses a shared authenticated workspace, not fine-grained role
permissions. Enabling HA template rendering is an explicit trust decision:
HA templates may read household state. Never put passwords, tokens or other
secrets in a shared prompt. Review agent/tool permissions and the rendered
text before enabling autonomous tasks.

A maximum of 100 prompts, 20 revisions per prompt, 8,000 source characters,
3,000 rendered characters and 4 KiB JSON variables (32 top-level entries)
are allowed. One preview/render request may be pending at any time. HA
preflights templates with its expensive-template check; this is a safety
check, not a hard sandbox or guarantee of CPU limits. The companion serializes
actual template rendering. Preview is independent of the task dispatch so that
an agent can use an enabled render tool while processing a scheduled request.
No automatic background rendering or extra AI call occurs. Templates are
rendered only on explicit preview, native/MCP render, or task execution.

Managed default variables are supported; saved variable values are never
interpreted as template source. HA's existing custom Jinja macros may be used
subject to HA's template behavior.

## Planned named composition

Application-level inclusion by prompt slug remains planned, rather than
implicitly concatenating Jinja sources. The intended design declares
dependencies explicitly, resolves a single consistent snapshot of the
dependency graph at execution, rejects cycles and missing dependencies, and
bounds the dependency count, depth, total source size and rendered size. Each
dependency will be rendered once with its own managed defaults and authorized
caller data, then supplied as a plain-text `prompts.<slug>` value to dependent
templates. No output will be recursively evaluated as code. All transitive
dependencies of an MCP-originated rendering or task must be shared with MCP,
otherwise processing fails closed. Composition will require an updated,
bounded Home Assistant render-bundle contract and tests.

References:
- https://www.home-assistant.io/docs/templating/introduction/
- https://www.home-assistant.io/docs/templating/states/
- https://www.home-assistant.io/docs/templating/custom-templates/
