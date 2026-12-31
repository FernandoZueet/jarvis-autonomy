import { useEffect, useRef } from "react";
import { EditorState, Compartment, Transaction } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, placeholder as hint } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { syntaxHighlighting, HighlightStyle, bracketMatching } from "@codemirror/language";
import { autocompletion, completionKeymap, type Completion, type CompletionContext } from "@codemirror/autocomplete";
import { jinja, jinjaCompletionSource } from "@codemirror/lang-jinja";
import { tags } from "@lezer/highlight";
import { api } from "../api";
import type { TemplateEditorProps } from "./TemplateEditor";

type Catalog = {connected: boolean; entities: {entity_id: string; name: string}[]};
const helpers: Completion[] = [
  "states", "is_state", "state_attr", "is_state_attr", "has_value", "now", "utcnow",
  "as_datetime", "as_timestamp", "today_at", "area_entities", "device_entities", "expand",
].map(label => ({label, type: "function", detail: "Home Assistant"}));

const highlighting = HighlightStyle.define([
  {tag: [tags.keyword, tags.operatorKeyword, tags.bool, tags.null], color: "#e4aafc"},
  {tag: [tags.string, tags.special(tags.string)], color: "#9ee3a8"},
  {tag: [tags.number, tags.integer, tags.float], color: "#ffc584"},
  {tag: [tags.variableName, tags.propertyName], color: "#8bd9ff"},
  {tag: tags.comment, color: "#a9bbc4", fontStyle: "italic"},
  {tag: [tags.brace, tags.bracket, tags.punctuation, tags.operator], color: "#a9bbc4"},
]);

const baseTheme = EditorView.theme({
  "&": {backgroundColor: "var(--bg)", color: "inherit"},
  ".cm-content": {fontFamily: "ui-monospace, SFMono-Regular, Consolas, monospace", padding: "8px 0", fontSize: "13px"},
  ".cm-gutters": {backgroundColor: "var(--bg)", color: "var(--muted)", border: "none"},
  ".cm-activeLine": {backgroundColor: "#1b2c36"},
  ".cm-tooltip": {backgroundColor: "var(--panel)", color: "inherit", border: "1px solid var(--line)"},
  ".cm-tooltip-autocomplete > ul > li[aria-selected]": {backgroundColor: "#25534e", color: "#fff"},
  ".cm-completionDetail": {color: "var(--muted)"},
  ".cm-cursor": {borderLeftColor: "var(--accent)"},
}, {dark: true});

function entityCompletions(context: CompletionContext, entities: Completion[]) {
  const word = context.matchBefore(/[a-zA-Z0-9_.]*/);
  if (!word || !entities.length) return null;
  const text = context.state.sliceDoc(0, context.pos);
  const insideJinja = Math.max(text.lastIndexOf("{{"), text.lastIndexOf("{%")) >
    Math.max(text.lastIndexOf("}}"), text.lastIndexOf("%}"));
  const inEntityArgument = /(?:states|is_state|state_attr|is_state_attr|has_value|expand)\s*\(\s*['"][^'"]*$/i.test(text);
  // Avoid showing a list on every word of normal prose. Ctrl+Space is always available.
  if (!context.explicit && !(word.text.includes(".") || (insideJinja && inEntityArgument))) return null;
  if (!word.text && !context.explicit && !inEntityArgument) return null;
  return {from: word.from, options: entities, validFor: /^[a-zA-Z0-9_.]*$/};
}

export default function CodeEditor({value, onChange, label, placeholder, disabled = false,
  large = false, maxLength = 8000}: TemplateEditorProps) {
  const container = useRef<HTMLDivElement>(null);
  const editor = useRef<EditorView | null>(null);
  const entities = useRef<Completion[]>([]);
  const current = useRef({value, onChange, disabled, label, placeholder, maxLength});
  current.current = {value, onChange, disabled, label, placeholder, maxLength};
  const editable = useRef(new Compartment());
  const aria = useRef(new Compartment());
  const syncing = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    api<Catalog>("settings/entities", {signal: controller.signal})
      .then(data => {
        if (!controller.signal.aborted && data.connected) {
          entities.current = data.entities.map(item => ({label: item.entity_id, detail: item.name, type: "variable"}));
        }
      }).catch(() => { /* The editor is usable without the optional entity catalog. */ });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!container.current) return;
    const {value: initial, disabled: off, label: title, placeholder: example} = current.current;
    const nonce = document.querySelector<HTMLMetaElement>('meta[name="jarvis-editor-nonce"]')?.content || "";
    const view = new EditorView({
      parent: container.current,
      state: EditorState.create({
        doc: initial,
        extensions: [
          EditorView.cspNonce.of(nonce), baseTheme, lineNumbers(), EditorView.lineWrapping,
          history(), bracketMatching(), jinja(), syntaxHighlighting(highlighting),
          autocompletion({override: [
            context => entityCompletions(context, entities.current),
            jinjaCompletionSource({variables: helpers}),
          ], maxRenderedOptions: 30}),
          keymap.of([...completionKeymap, ...defaultKeymap, ...historyKeymap]),
          hint(example || ""),
          editable.current.of([EditorView.editable.of(!off), EditorState.readOnly.of(off)]),
          aria.current.of(EditorView.contentAttributes.of({"aria-label": title, "aria-multiline": "true"})),
          EditorState.transactionFilter.of(tr => !tr.docChanged || syncing.current ||
            tr.newDoc.length <= current.current.maxLength ? tr : []),
          EditorView.updateListener.of(update => {
            if (update.docChanged && !syncing.current) current.current.onChange(update.state.doc.toString());
          }),
        ],
      }),
    });
    editor.current = view;
    return () => { editor.current = null; view.destroy(); };
  }, []);

  useEffect(() => {
    const view = editor.current;
    if (!view || view.state.doc.toString() === value) return;
    syncing.current = true;
    try {
      view.dispatch({changes: {from: 0, to: view.state.doc.length, insert: value},
        annotations: Transaction.addToHistory.of(false)});
    } finally { syncing.current = false; }
  }, [value]);

  useEffect(() => {
    editor.current?.dispatch({effects: [
      editable.current.reconfigure([EditorView.editable.of(!disabled), EditorState.readOnly.of(disabled)]),
      aria.current.reconfigure(EditorView.contentAttributes.of({"aria-label": label, "aria-multiline": "true"})),
    ]});
  }, [disabled, label]);

  return <div className={"template-code" + (large ? " template-code-large" : "")} ref={container} />;
}
