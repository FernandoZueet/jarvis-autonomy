import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import type { Schedule, Task, TaskInput, TargetInventory } from "./types";
import { api } from "../api";
import { parseVariables } from "../prompts/types";
import type { PromptSummary } from "../prompts/types";

function localDate(value: Date): string {
  const date = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return date.toISOString().slice(0, 19);
}

export function TaskForm({ task, busy, onSave, onCancel }: {
  task?: Task; busy: boolean; onSave: (input: TaskInput) => void; onCancel: () => void;
}) {
  const initial = task?.definition;
  const schedule = initial?.schedule;
  const [inventory, setInventory] = useState<TargetInventory>({default_agent: null, targets: []});
  const [inventoryError, setInventoryError] = useState(false);
  const [target, setTarget] = useState(initial?.payload.target ?? "");
  const [message, setMessage] = useState(initial?.payload.message ?? "");
  const isSatellite = target.startsWith("assist_satellite.");
  useEffect(() => {
    const controller = new AbortController();
    api<TargetInventory>("tasks/targets", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setInventory(data); })
      .catch(() => { if (!controller.signal.aborted) setInventoryError(true); });
    return () => controller.abort();
  }, []);
  const [savedPrompts, setSavedPrompts] = useState<PromptSummary[]>([]);
  const [promptSource, setPromptSource] = useState(initial?.payload.prompt_slug ? "saved" : "text");
  const [promptSlug, setPromptSlug] = useState(initial?.payload.prompt_slug ?? "");
  const [variables, setVariables] = useState(JSON.stringify(initial?.payload.variables ?? {}, null, 2));
  useEffect(() => {
    const controller = new AbortController();
    api<PromptSummary[]>("prompts", {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setSavedPrompts(data); })
      .catch(() => { if (!controller.signal.aborted) setSavedPrompts([]); });
    return () => controller.abort();
  }, []);
  const [prompt, setPrompt] = useState(initial?.payload.prompt ?? "");
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<Schedule["kind"]>(schedule?.kind ?? "interval");
  const [seconds, setSeconds] = useState(String(schedule?.kind === "interval" ? schedule.seconds : 60));
  const [at, setAt] = useState(schedule?.kind === "once" ? localDate(new Date(schedule.at)) : localDate(new Date(Date.now() + 300_000)));
  const [expression, setExpression] = useState(schedule?.kind === "cron" ? schedule.expression : "0 9 * * *");
  const [timezone, setTimezone] = useState(schedule?.kind === "cron" ? schedule.timezone : Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  const [misfire, setMisfire] = useState<TaskInput["misfire"]>(initial?.misfire ?? "skip");
  const [formError, setFormError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError("");
    if (!name.trim()) { setFormError("Enter a task name."); return; }
    let next: Schedule;
    if (kind === "once") {
      const parsed = new Date(at);
      if (!Number.isFinite(parsed.getTime())) { setFormError("Enter a valid date and time."); return; }
      // Preserve an existing unchanged instant (including a DST overlap).
      next = { kind, at: schedule?.kind === "once" && at === localDate(new Date(schedule.at)) ? schedule.at : parsed.toISOString() };
    } else if (kind === "interval") {
      const number = Number(seconds);
      if (!Number.isInteger(number) || number < 60 || number > 31536000) {
        setFormError("Enter an interval from 60 to 31,536,000 seconds."); return;
      }
      next = { kind, seconds: number };
    } else {
      next = { kind, expression: expression.trim(), timezone: timezone.trim() };
    }
    if (promptSource === "saved" && !promptSlug) { setFormError("Select a saved prompt."); return; }
    if (target && promptSource === "text" && !prompt.trim()) { setFormError("A destination requires a prompt."); return; }
    if (isSatellite && !message.trim()) { setFormError("Enter an opening message."); return; }
    let source: Partial<TaskInput> = {};
    try {
      source = promptSource === "saved" ? {prompt_slug: promptSlug, variables: parseVariables(variables)}
        : prompt.trim() ? {prompt: prompt.trim()} : {};
    } catch { setFormError("Variables must be a valid JSON object."); return; }
    onSave({ name: name.trim(), schedule: next, misfire, ...source,
      ...(target ? {target} : {}), ...(isSatellite ? {message: message.trim()} : {}) });
  }

  return <section className="panel form-panel" aria-labelledby="form-title">
    <div className="section-head"><div><h2 id="form-title">{task ? "Edit task" : "New task"}</h2><p className="muted">Send a prompt to the configured Home Assistant conversation agent.</p></div></div>
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <label className="field">Name<input autoFocus required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Morning check" /></label>
        <label className="field">Destination<select value={target} onChange={e => setTarget(e.target.value)}>
          <option value="">Default conversation agent{inventory.default_agent ? " · " + inventory.default_agent : ""}</option>
          {target && !inventory.targets.includes(target) && <option value={target}>{target} (not currently available)</option>}
          <optgroup label="Process with conversation agent">{inventory.targets.filter(id => id.startsWith("conversation.")).map(id => <option key={id} value={id}>{id}</option>)}</optgroup>
          <optgroup label="Start voice conversation">{inventory.targets.filter(id => id.startsWith("assist_satellite.")).map(id => <option key={id} value={id}>{id}</option>)}</optgroup>
        </select><small>{inventoryError || !inventory.targets.length ? "Configure allowed destinations in the Home Assistant integration." : "Satellites use their own Assist pipeline."}</small></label>
        {isSatellite && <label className="field">Opening message<textarea required rows={2} maxLength={1000} value={message} onChange={e => setMessage(e.target.value)} placeholder="Would you like to hear the news?" /><small>This is spoken before listening for your answer.</small></label>}
        <label className="field">Prompt source<select value={promptSource} onChange={e => setPromptSource(e.target.value)}><option value="text">Free text</option><option value="saved">Saved prompt (Jinja)</option></select></label>
        {promptSource === "saved" ? <>
          <label className="field">Saved prompt<select required value={promptSlug} onChange={e => setPromptSlug(e.target.value)}>
            <option value="">Select a prompt</option>{promptSlug && !savedPrompts.some(item => item.slug === promptSlug) && <option value={promptSlug}>{promptSlug}</option>}
            {savedPrompts.map(item => <option key={item.slug} value={item.slug}>{item.name} · {item.slug}</option>)}
          </select><small>The latest revision is rendered when this task runs.</small></label>
          <label className="field">Variables (JSON)<textarea className="template-editor" rows={3} value={variables} onChange={e => setVariables(e.target.value)}/></label>
        </> : <label className="field">{isSatellite ? "AI context / prompt" : "AI prompt"}<textarea rows={5} maxLength={3000} value={prompt} onChange={e => setPrompt(e.target.value)} placeholder="e.g. Check the weather and tell me if I need an umbrella." /><small>{isSatellite ? "Context passed to the satellite conversation agent." : "Leave empty only for a history-only test."}</small></label>}
        <label className="field">Schedule<select value={kind} onChange={e => setKind(e.target.value as Schedule["kind"])}>
          <option value="interval">Recurring interval</option><option value="once">One time</option><option value="cron">Cron expression</option>
        </select></label>
        {kind === "interval" && <label className="field">Interval in seconds<input type="number" required min={60} max={31536000} step={1} value={seconds} onChange={e => setSeconds(e.target.value)} />
          <small>60 = 1 minute · 3600 = 1 hour · 86400 = 1 day</small></label>}
        {kind === "once" && <label className="field">Date and time (your browser's timezone)<input type="datetime-local" step={1} required value={at} onChange={e => setAt(e.target.value)} /></label>}
        {kind === "cron" && <div className="form-grid">
          <label className="field">Cron expression<input required maxLength={100} value={expression} onChange={e => setExpression(e.target.value)} placeholder="0 9 * * *" />
            <small>Minute, hour, day, month, weekday. Five numeric fields.</small></label>
          <label className="field">Timezone<input required maxLength={100} value={timezone} onChange={e => setTimezone(e.target.value)} placeholder="America/Sao_Paulo" />
            <small>IANA timezone, e.g. America/Sao_Paulo.</small></label>
        </div>}
        <label className="field">Missed executions<select value={misfire} onChange={e => setMisfire(e.target.value as TaskInput["misfire"])}>
          <option value="skip">Skip when late (recommended)</option><option value="run_once">Run once if less than 24 hours late</option>
        </select></label>
        {formError && <p className="error" role="alert">{formError}</p>}
        {!task && <p className="muted">New tasks are disabled until you enable them.</p>}
        <div className="actions"><button type="button" onClick={onCancel}>Cancel</button><button className="primary" type="submit">{busy ? "Saving…" : "Save task"}</button></div>
      </fieldset>
    </form>
  </section>;
}
