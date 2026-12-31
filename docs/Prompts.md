# Named prompts

Jarvis Autonomy provides named, reusable Jinja prompt templates. Update both
the app and the integration to the same version. The existing task and MCP configuration remains valid.

## Enable rendering

Jinja is always enabled for trusted administrator-authored templates and
inline task text when the companion integration is connected. Preview
requires the live authenticated bridge. MCP rendering is separately gated
by prompt sharing, the tool switch and Allow MCP prompt execution in Settings.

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
Prepare a short summary of today's conditions.
```

The entity IDs in this example must match the local HA installation. Both the Tasks and Prompts panel use the same CodeMirror editor with Jinja syntax highlighting and entity autocomplete from the authenticated Home Assistant metadata catalog. Type an entity ID inside a template or press Ctrl+Space for suggestions. No entity state values or credentials are sent to the editor.
Save the template directly in the editor. No variable configuration is
required: use plain text, entity states and Home Assistant Jinja functions.
The draft preview API remains available for API clients; it is not part of
the panel editor.

Save the prompt. Slugs cannot be renamed after creation because tasks reference
them. Names, descriptions and templates remain editable. Each save creates a
new revision; the latest 20 are retained. Restore a previous revision into the
editor and save it as a new revision. The current MCP sharing permission is
not restored from historical revisions. Concurrent edits require the current
revision number. Deleting a prompt referenced by any task is rejected, including
disabled tasks.

## Improve with AI

The Tasks and Prompts editors both offer **Improve with AI**. Configure
**Default AI Task** in Jarvis Settings (or via the synchronized native select).
Open the modal, optionally describe the desired changes, and generate a
suggestion. An empty editor requires instructions to draft new text. Review
the suggestion, including any Jinja expressions and entity IDs, before
selecting **Apply suggestion**. Applying replaces the editor text only;
saving is a separate action. Canceling leaves the original unchanged.

The selected Home Assistant AI Task receives the raw editor source and optional
guidance, without evaluating Jinja or sending live entity state values.
This calls `ai_task.generate_data` for text only and does not dispatch a
conversation, execute a template or start a schedule. Do not send secrets
to a provider. The app does not persist suggestions or editor requests;
only explicitly saved edits become persistent. One improvement may be pending
at a time. This manual action is independent of the scheduled AI dispatch
quota and is not exposed to MCP. See [Settings](Settings.md).

## Scheduled tasks

The Tasks panel has one prompt field: enter plain text or Jinja. The raw text is
stored and templates are rendered at execution. When editing a legacy saved
prompt task, the panel loads its current template and saves an independent text
copy. Existing references are unchanged until edited. Native actions and MCP
retain saved-slug references; MCP-authored arbitrary Jinja remains prohibited. To replace an MCP-owned saved-template task with inline Jinja, create a new panel-owned task and disable the old one.

```yaml
action: jarvis_autonomy.create_task
data:
  name: Morning briefing
  prompt_slug: morning_briefing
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

## Home Assistant entities

Every saved prompt is exported as a sensor under the Jarvis Autonomy device
(e.g. `sensor.jarvis_autonomy_prompt_morning_briefing`). Its state is the slug;
attributes contain name, description, raw template, MCP sharing, revision,
owner ID and creation/update Unix timestamps. Changes and deletions synchronize
on the shared 60-second polling interval. Templates are not rendered by the
sensor, and custom attributes are excluded from Recorder history.

```jinja
{{ state_attr('sensor.jarvis_autonomy_prompt_morning_briefing', 'template') }}
{{ state_attr('sensor.jarvis_autonomy_prompt_morning_briefing', 'name') }}
```

Use these expressions directly in either the Tasks or Prompts editor to read
a specific saved prompt property. The `template` attribute is raw text:
if it contains Jinja syntax, that syntax is not evaluated a second time.
To render the saved Jinja template itself, call the native
`jarvis_autonomy.render_prompt` action or use an authorized saved-slug task.
Sensor-based references are not tracked as dependencies; deleting the prompt
or renaming its entity can break the expression.

All saved prompts are visible through HA states, even if not shared with MCP.
Do not put secrets in prompts. Entity IDs may differ if renamed or already used.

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

## Advanced API compatibility

Native and MCP callers can still supply optional runtime data through the
existing `variables` or `variables_json` API fields. These are not required
when creating or rendering templates in the panel. Saved default variables
from older releases are ignored. Runtime data is not interpreted as Jinja
source and is limited to 32 top-level keys and 4 KiB.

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

Variable values are never interpreted as template source. HA's existing custom Jinja macros may be used
subject to HA's template behavior.

## Planned named composition

Application-level inclusion by prompt slug remains planned, rather than
implicitly concatenating Jinja sources. The intended design declares
dependencies explicitly, resolves a single consistent snapshot of the
dependency graph at execution, rejects cycles and missing dependencies, and
bounds the dependency count, depth, total source size and rendered size. Each
dependency will be rendered once with authorized caller data, then supplied as a plain-text `prompts.<slug>` value to dependent
templates. No output will be recursively evaluated as code. All transitive
dependencies of an MCP-originated rendering or task must be shared with MCP,
otherwise processing fails closed. Composition will require an updated,
bounded Home Assistant render-bundle contract and tests.

References:
- https://www.home-assistant.io/docs/templating/introduction/
- https://www.home-assistant.io/docs/templating/states/
- https://www.home-assistant.io/docs/templating/custom-templates/
