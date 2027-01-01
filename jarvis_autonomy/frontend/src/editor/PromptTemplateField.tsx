import { useState } from "react";
import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { TemplateEditor, type TemplateEditorProps } from "./TemplateEditor";
import { useDefaults } from "../settings/useDefaults";
import { ImproveDialog } from "./ImproveDialog";

export const promptEntityExample = "sensor.jarvis_autonomy_prompt_morning_briefing";
export const promptAttributeExample = "{{ state_attr('" + promptEntityExample + "', 'template') }}";
export const promptNameExample = "{{ state_attr('" + promptEntityExample + "', 'name') }}";

export function PromptTemplateField({label, value, onChange, disabled, placeholder, maxLength = 15000, task = false}: TemplateEditorProps & {task?: boolean}) {
  const pt = useLanguage() === "pt-BR";
  const [improveSource, setImproveSource] = useState<string | null>(null);
  const length = Array.from(value).length;
  const defaults = useDefaults();
  return <div className="field">
    <div className="template-field-heading"><span>{label}</span>{defaults?.ai_task_entity && <button type="button" className="ai-button" disabled={disabled} onClick={() => setImproveSource(value)}><ActionIcon name="ai" />{pt ? "Melhorar com IA" : "Improve with AI"}</button>}</div>
    <TemplateEditor label={label} large value={value} onChange={onChange} disabled={disabled} placeholder={placeholder} />
    <small>{length}/{maxLength} {pt ? "caracteres · Texto simples ou Jinja · Ctrl+Space para sugestões · Renderizado pelo Home Assistant" : "characters · Plain text or Jinja · Ctrl+Space for suggestions · Rendered by Home Assistant"}{task ? (pt ? " · Texto simples e resultado: até 3.000 caracteres" : " · Plain text and rendered output: up to 3000 characters") : ""}</small>
    {length > maxLength && <p className="error-banner" role="alert">{pt ? `O texto ultrapassa o limite de ${maxLength} caracteres. Reduza-o antes de salvar.` : `The text exceeds the ${maxLength} character limit. Shorten it before saving.`}</p>}
    <details className="template-reference">
      <summary>{pt ? "Reutilize um prompt salvo pela entidade do Home Assistant" : "Reuse a saved prompt through its Home Assistant entity"}</summary>
      <p>{pt ? "Cada prompt salvo tem um sensor com o slug como estado. Use " : "Each saved prompt has a sensor with its slug as state. Use "}<code>state_attr()</code>{pt ? " para acessar uma propriedade, como o modelo ou nome." : " to access a specific property, such as its template or name."}</p>
      <code className="template-reference-code">{promptAttributeExample}</code>
      <code className="template-reference-code">{promptNameExample}</code>
      <p>{pt ? "Substitua o ID de exemplo pelo sensor do seu prompt. O atributo template contém o texto original; seu Jinja não é renderizado novamente. Alterações aparecem após a próxima atualização do sensor (até 60 segundos)." : "Replace the example entity ID with your actual prompt sensor (use autocomplete). The template attribute contains raw text; any Jinja inside it is not rendered again. Changes appear after the next sensor refresh (up to 60 seconds)."}</p>
    </details>
    {improveSource !== null && <ImproveDialog source={improveSource} task={task} onApply={onChange} onClose={() => setImproveSource(null)} />}
  </div>;
}
