import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage } from "../api";
import { useLanguage } from "../i18n/Language";

type Props = {
  source: string;
  task: boolean;
  onApply: (value: string) => void;
  onClose: () => void;
};

export function ImproveDialog({source, task, onApply, onClose}: Props) {
  const pt = useLanguage() === "pt-BR";
  const dialog = useRef<HTMLDialogElement>(null);
  const request = useRef<AbortController | null>(null);
  const titleId = useId();
  const descriptionId = useId();
  const [instructions, setInstructions] = useState("");
  const [output, setOutput] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    const frame = requestAnimationFrame(() => element?.querySelector<HTMLTextAreaElement>("textarea:not([disabled])")?.focus());
    return () => {
      cancelAnimationFrame(frame);
      request.current?.abort();
      request.current = null;
      element?.close();
    };
  }, []);

  async function generate() {
    if (request.current || (!source.trim() && !instructions.trim())) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setError("");
    setOutput("");
    try {
      const result = await api<{output: string}>("prompts/improve", {
        method: "POST",
        body: JSON.stringify({text: source, instructions: instructions.trim(), mode: task ? "task" : "prompt"}),
        signal: controller.signal,
      });
      if (!controller.signal.aborted) setOutput(result.output);
    } catch (err) {
      if (!controller.signal.aborted) setError(errorMessage(err));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
      if (request.current === controller) request.current = null;
    }
  }

  return createPortal(<dialog ref={dialog} className="improve-dialog" aria-labelledby={titleId} aria-describedby={descriptionId}
      onCancel={event => {event.preventDefault(); onClose();}} onClick={event => {
        if (event.target !== event.currentTarget) return;
        const bounds = event.currentTarget.getBoundingClientRect();
        if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) onClose();
      }}>
    <header className="section-head"><div><h2 id={titleId}>{pt ? "Melhorar com IA" : "Improve with AI"}</h2><p id={descriptionId} className="muted">{pt ? "Use a Tarefa de IA padrão do Home Assistant para criar ou reescrever este texto. Revise a sugestão antes de aplicá-la." : "Use your default Home Assistant AI Task to rewrite or draft this prompt. Review the suggestion before applying it."}</p></div><button type="button" onClick={onClose} aria-label={pt ? "Fechar" : "Close"}>×</button></header>
    <div className="modal-body">
    {source.trim() && <details className="template-reference"><summary>{pt ? (task ? "Prompt original da tarefa" : "Prompt original") : (task ? "Original task prompt" : "Original prompt")}</summary><pre className="improve-text">{source}</pre></details>}
    <label className="field improve-guidance">{pt ? "O que a IA deve alterar?" : "What should AI change?"} {source.trim() && <small>{pt ? "(opcional)" : "(optional)"}</small>}
      <textarea autoFocus disabled={busy} rows={4} maxLength={2000} value={instructions} onChange={event => {setInstructions(event.target.value); setOutput(""); setError("");}} placeholder={source.trim() ? (pt ? "Deixe mais claro, conciso ou preserve um tom específico…" : "Make it clearer, more concise, or preserve a specific tone…") : (pt ? "Descreva o que o novo prompt deve fazer…" : "Describe what you want the new prompt to do…")} />
    </label>
    <p className="muted improve-note">{pt ? "O texto original e suas orientações são enviados ao provedor de IA configurado em Configurações → Tarefa de IA padrão. O Jinja não é renderizado e nenhuma ação é executada." : "Your raw text and guidance are sent to the AI provider configured in Settings → Default AI Task. Jinja is not rendered, and no action is executed."}</p>
    {error && <p className="error-banner" role="alert">{error}</p>}
    <div aria-live="polite" aria-busy={busy}>
      {busy && <p className="improve-progress" role="status">{pt ? "Gerando sugestão…" : "Generating a suggestion…"}</p>}
      {output && <div className="field improve-result"><span>{pt ? "Prompt sugerido" : "Suggested prompt"}</span><pre className="improve-text" tabIndex={0}>{output}</pre><small>{pt ? "Revise o texto e as expressões Jinja antes de aplicar. Nada será salvo até você salvar o editor." : "Review the text and any Jinja expressions before applying. Nothing is saved until you save the editor."}</small></div>}
    </div>
    {busy && <small>{pt ? "Fechar descarta a sugestão; uma solicitação já enviada à IA ainda pode terminar." : "Closing discards this suggestion; an AI request already sent may still finish."}</small>}
    </div>
    <footer className="actions improve-actions">
      <button type="button" onClick={onClose}>{busy ? (pt ? "Fechar" : "Close") : (pt ? "Cancelar" : "Cancel")}</button>
      <button type="button" disabled={busy || (!source.trim() && !instructions.trim())} onClick={() => void generate()} className={output ? undefined : "primary"}>{busy ? (pt ? "Gerando…" : "Generating…") : output ? (pt ? "Gerar novamente" : "Generate again") : (pt ? "Gerar sugestão" : "Generate suggestion")}</button>
      {output && <button type="button" className="primary" onClick={() => {onApply(output); onClose();}}>{pt ? "Aplicar sugestão" : "Apply suggestion"}</button>}
    </footer>
  </dialog>, document.body);
}
