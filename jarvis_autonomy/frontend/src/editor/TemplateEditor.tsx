import { lazy, Suspense } from "react";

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
  return <Suspense fallback={<textarea aria-label={props.label} className="template-editor"
    rows={props.large ? 10 : 5} value={props.value} readOnly placeholder="Loading template editor…" />}>
    <CodeEditor {...props} />
  </Suspense>;
}
