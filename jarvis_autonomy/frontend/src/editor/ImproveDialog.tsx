import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, errorMessage } from "../api";

type Props = {
  source: string;
  task: boolean;
  onApply: (value: string) => void;
  onClose: () => void;
};

export function ImproveDialog({source, task, onApply, onClose}: Props) {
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
    return () => {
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
      onCancel={event => {event.preventDefault(); onClose();}}>
    <header className="section-head"><div><h2 id={titleId}>Improve with AI</h2><p id={descriptionId} className="muted">Use your default Home Assistant AI Task to rewrite or draft this prompt. Review the suggestion before applying it.</p></div><button type="button" onClick={onClose} aria-label="Close">×</button></header>
    <div className="modal-body">
    {source.trim() && <details className="template-reference"><summary>Original {task ? "task prompt" : "prompt"}</summary><pre className="improve-text">{source}</pre></details>}
    <label className="field improve-guidance">What should AI change? {source.trim() && <small>(optional)</small>}
      <textarea autoFocus disabled={busy} rows={4} maxLength={2000} value={instructions} onChange={event => {setInstructions(event.target.value); setOutput(""); setError("");}} placeholder={source.trim() ? "Make it clearer, more concise, or preserve a specific tone…" : "Describe what you want the new prompt to do…"} />
    </label>
    <p className="muted improve-note">Your raw text and guidance are sent to the AI provider configured in Settings → Default AI Task. Jinja is not rendered, and no action is executed.</p>
    {error && <p className="error-banner" role="alert">{error}</p>}
    <div aria-live="polite" aria-busy={busy}>
      {busy && <p className="improve-progress" role="status">Generating a suggestion…</p>}
      {output && <div className="field improve-result"><span>Suggested prompt</span><pre className="improve-text" tabIndex={0}>{output}</pre><small>Review the text and any Jinja expressions before applying. Nothing is saved until you save the editor.</small></div>}
    </div>
    {busy && <small>Closing discards this suggestion; an AI request already sent may still finish.</small>}
    </div>
    <footer className="actions improve-actions">
      <button type="button" onClick={onClose}>{busy ? "Close" : "Cancel"}</button>
      <button type="button" disabled={busy || (!source.trim() && !instructions.trim())} onClick={() => void generate()} className={output ? undefined : "primary"}>{busy ? "Generating…" : output ? "Generate again" : "Generate suggestion"}</button>
      {output && <button type="button" className="primary" onClick={() => {onApply(output); onClose();}}>Apply suggestion</button>}
    </footer>
  </dialog>, document.body);
}
