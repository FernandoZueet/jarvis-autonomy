import { useState } from "react";
import type { FormEvent } from "react";
import type { Schedule, Task, TaskInput } from "./types";

function localDate(value: Date): string {
  const date = new Date(value.getTime() - value.getTimezoneOffset() * 60_000);
  return date.toISOString().slice(0, 19);
}

export function TaskForm({ task, busy, onSave, onCancel }: {
  task?: Task; busy: boolean; onSave: (input: TaskInput) => void; onCancel: () => void;
}) {
  const initial = task?.definition;
  const schedule = initial?.schedule;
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
    onSave({ name: name.trim(), schedule: next, misfire });
  }

  return <section className="panel form-panel" aria-labelledby="form-title">
    <div className="section-head"><div><h2 id="form-title">{task ? "Edit task" : "New task"}</h2><p className="muted">Action: record a test execution</p></div></div>
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <label className="field">Name<input autoFocus required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Morning check" /></label>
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
