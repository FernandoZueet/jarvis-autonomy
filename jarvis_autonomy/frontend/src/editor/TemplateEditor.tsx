import { lazy, Suspense } from "react";
import { useLanguage } from "../i18n/Language";

export type TemplateEditorProps = {
  value: string;
  onChange: (value: string) => void;
  label: string;
  placeholder?: string;
  disabled?: boolean;
  large?: boolean;
  maxLength?: number;
};

const CodeEditor = lazy(() => import("./CodeEditor"));

export function TemplateEditor(props: TemplateEditorProps) {
  const pt = useLanguage() === "pt-BR";
  return <Suspense fallback={<textarea aria-label={props.label} className="template-editor"
    rows={props.large ? 10 : 5} value={props.value} readOnly placeholder={pt ? "Carregando editor de modelos…" : "Loading template editor…"} />}>
    <CodeEditor {...props} />
  </Suspense>;
}
