import { TemplateEditor, type TemplateEditorProps } from "./TemplateEditor";

export const promptEntityExample = "sensor.jarvis_autonomy_prompt_morning_briefing";
export const promptAttributeExample = "{{ state_attr('" + promptEntityExample + "', 'template') }}";
export const promptNameExample = "{{ state_attr('" + promptEntityExample + "', 'name') }}";

export function PromptTemplateField({label, value, onChange, disabled, placeholder, task = false}: TemplateEditorProps & {task?: boolean}) {
  return <div className="field">
    <span>{label}</span>
    <TemplateEditor label={label} large value={value} onChange={onChange} disabled={disabled} placeholder={placeholder} />
    <small>{value.length}/8000 characters · Plain text or Jinja · Ctrl+Space for suggestions · Rendered by Home Assistant{task ? " · Plain text and rendered output: up to 3000 characters" : ""}</small>
    <details className="template-reference">
      <summary>Reuse a saved prompt through its Home Assistant entity</summary>
      <p>Each saved prompt has a sensor with its slug as state. Use <code>state_attr()</code> to access a specific property, such as its template or name.</p>
      <code className="template-reference-code">{promptAttributeExample}</code>
      <code className="template-reference-code">{promptNameExample}</code>
      <p>Replace the example entity ID with your actual prompt sensor (use autocomplete). The template attribute contains raw text; any Jinja inside it is not rendered again. Changes appear after the next sensor refresh (up to 60 seconds).</p>
    </details>
  </div>;
}
