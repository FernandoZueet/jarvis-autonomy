import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { PromptTemplateField } from "../editor/PromptTemplateField";
import { hasRetiredAiTarget, type Schedule, type Task, type TaskInput, type TargetInventory } from "./types";
import { api } from "../api";
import { useDefaults } from "../settings/useDefaults";
import type { Prompt } from "../prompts/types";

function localDate(value: Date): string {
  const date = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return date.toISOString().slice(0, 19);
}

export function TaskForm({ task, busy, onSave, onCancel }: {
  task?: Task; busy: boolean; onSave: (input: TaskInput) => void; onCancel: () => void;
}) {
  const defaults = useDefaults();
  const initial = task?.definition;
  const schedule = initial?.schedule;
  const [inventory, setInventory] = useState<TargetInventory>({default_agent: null, targets: []});
  const [inventoryError, setInventoryError] = useState(false);
  const retiredAiTarget = !!task && hasRetiredAiTarget(task);
  const retiredSatellite = !!initial?.payload.target?.startsWith("assist_satellite.");
  const [target, setTarget] = useState(retiredAiTarget || retiredSatellite ? "__retired_ai_task__" : initial?.payload.target ?? "");
  useEffect(() => {
    const controller = new AbortController();
    api<TargetInventory>("tasks/targets", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setInventory(data); })
      .catch(() => { if (!controller.signal.aborted) setInventoryError(true); });
    return () => controller.abort();
  }, []);
  const [prompt, setPrompt] = useState(initial?.payload.prompt ?? "");
  const legacySlug = initial?.payload.prompt_slug;
  const [legacyStatus, setLegacyStatus] = useState(legacySlug ? "loading" : "ready");
  useEffect(() => {
    if (!legacySlug) return;
    const controller = new AbortController();
    api<Prompt>("prompts/" + encodeURIComponent(legacySlug), {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) { setPrompt(data.template); setLegacyStatus("ready"); } })
      .catch(() => { if (!controller.signal.aborted) setLegacyStatus("error"); });
    return () => controller.abort();
  }, [legacySlug]);
  const [name, setName] = useState(initial?.name ?? "");
  const [kind, setKind] = useState<Exclude<Schedule["kind"], "state">>(schedule?.kind === "state" ? "interval" : schedule?.kind ?? "interval");
  const [seconds, setSeconds] = useState(String(schedule?.kind === "interval" ? schedule.seconds : 60));
  const [at, setAt] = useState(schedule?.kind === "once" ? localDate(new Date(schedule.at)) : localDate(new Date(Date.now() + 300_000)));
  const [expression, setExpression] = useState(schedule?.kind === "cron" ? schedule.expression : "0 9 * * *");
  const [timezone, setTimezone] = useState(schedule?.kind === "cron" ? schedule.timezone : Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  const [retention, setRetention] = useState(String(initial?.retention_days ?? 1));
  const [misfire, setMisfire] = useState<TaskInput["misfire"]>(initial?.misfire ?? "skip");
  const [formError, setFormError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError("");
    if (!defaults?.conversation_agent) { setFormError("Choose a default conversation agent in Settings before saving."); return; }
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
    const retentionDays = Number(retention);
    if (!Number.isInteger(retentionDays) || retentionDays < 1 || retentionDays > 3650) { setFormError("Retention must be between 1 and 3650 days."); return; }
    if (legacyStatus !== "ready") return;
    if (target === "__retired_ai_task__") { setFormError("Choose a new conversation agent for this retired destination."); return; }
    if (Array.from(prompt).length > 8000) { setFormError("Prompt template must not exceed 8000 characters."); return; }
    if (target && !prompt.trim()) { setFormError("A destination requires a prompt."); return; }
    const jinja = ["{{", "{%", "{#"].some(marker => prompt.includes(marker));
    if (!jinja && prompt.trim().length > 3000) { setFormError("Plain text must not exceed 3000 characters."); return; }
    const source: Partial<TaskInput> = prompt.trim() ? {prompt: prompt.trim()} : {};
    onSave({ name: name.trim(), schedule: next, misfire, retention_days: retentionDays, ...source,
      ...(target ? {target} : {}) });
  }

  return <section className="panel form-panel" aria-labelledby="form-title">
    <div className="section-head"><div><h2 id="form-title">{task ? "Edit task" : "New task"}</h2><p className="muted">Schedule a prompt for an approved AI destination.</p></div></div>
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        {!defaults?.conversation_agent && <div className="error-banner" role="status">Select a default conversation agent before saving. <button type="button" onClick={() => window.dispatchEvent(new Event("jarvis-open-settings"))}>Choose agent</button></div>}
        <label className="field">Name<input autoFocus required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Morning check" /></label>
        <label className="field">Destination<select value={target} onChange={e => setTarget(e.target.value)}>
          <option value="">Default conversation agent{inventory.default_agent ? " · " + inventory.default_agent : ""}</option>
          {target === "__retired_ai_task__" && <option value="__retired_ai_task__" disabled>Choose a conversation agent (retired destination)</option>}
          {target && target !== "__retired_ai_task__" && !inventory.targets.includes(target) && <option value={target}>{target} (not currently available)</option>}
          <optgroup label="Process with conversation agent">{inventory.targets.filter(id => id.startsWith("conversation.")).map(id => <option key={id} value={id}>{id}</option>)}</optgroup>
        </select><small>{inventoryError || !inventory.targets.length ? "Choose destinations in Jarvis Settings." : "Choose a conversation agent."}</small></label>
        {(retiredAiTarget || retiredSatellite || schedule?.kind === "state") && <p className="muted">This task uses a retired destination or schedule. Choose a supported destination and schedule before enabling it.</p>}
        <PromptTemplateField task maxLength={8000} label="AI prompt" value={prompt} disabled={busy || legacyStatus !== "ready"} onChange={setPrompt} placeholder="e.g. Check the weather and tell me if I need an umbrella." />
        {legacyStatus === "loading" && <p className="muted" role="status">Loading the previous saved prompt…</p>}
        {legacyStatus === "error" && <p className="error" role="alert">Unable to load the previous saved prompt. Cancel and try again.</p>}
        {legacySlug && legacyStatus === "ready" && <p className="muted">Saving copies the current template into this task. Future edits to the saved prompt will not affect this copy.</p>}
        <label className="field">Schedule<select value={kind} onChange={e => setKind(e.target.value as Exclude<Schedule["kind"], "state">)}>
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
        <label className="field">Retention after completion (days)<input type="number" min={1} max={3650} step={1} required value={retention} onChange={e => setRetention(e.target.value)} /><small>Completed one-time tasks and their history are removed after this period. Recurring tasks are kept.</small></label>
        <label className="field">Missed executions<select value={misfire} onChange={e => setMisfire(e.target.value as TaskInput["misfire"])}>
          <option value="skip">Skip when late (recommended)</option><option value="run_once">Run once if less than 24 hours late</option>
        </select></label>
        {formError && <p className="error" role="alert">{formError}</p>}
        {!task && <p className="muted">New tasks are disabled until you enable them.</p>}
        <div className="actions"><button type="button" onClick={onCancel}>Cancel</button><button className="primary" type="submit" disabled={legacyStatus !== "ready" || !defaults?.conversation_agent}>{busy ? "Saving…" : "Save task"}</button></div>
      </fieldset>
    </form>
  </section>;
}
