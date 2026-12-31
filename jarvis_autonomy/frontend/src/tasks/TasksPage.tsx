import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import { TaskForm } from "./TaskForm";
import { dateLabel, scheduleLabel, hasRetiredAiTarget } from "./types";
import type { Run, Task, TaskInput } from "./types";

const PAGE_SIZE = 50;
const taskUrl = (id: string) => "tasks/" + encodeURIComponent(id);

export function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [page, setPage] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const [edit, setEdit] = useState<Task | "new" | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Task | null>(null);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Task | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");

  const refresh = useCallback(() => setRevision(value => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<Task[]>(`tasks?limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`, { signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return;
        if (!result.length && page > 0) { setPage(p => p - 1); return; }
        setTasks(result);
      })
      .catch(err => { if (!controller.signal.aborted) { setTasks([]); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [page, revision]);

  useEffect(() => {
    if (!selected) { setRuns([]); return; }
    const controller = new AbortController();
    setHistoryLoading(true);
    setHistoryError("");
    api<Run[]>(taskUrl(selected.id) + "/runs?limit=100", { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setRuns(result); })
      .catch(err => { if (!controller.signal.aborted) { setRuns([]); setHistoryError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setHistoryLoading(false); });
    return () => controller.abort();
  }, [selected, revision]);

  async function mutate(operation: () => Promise<void>, message: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await operation();
      setNotice(message);
      refresh();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  function save(input: TaskInput) {
    const target = edit;
    void mutate(async () => {
      await api<Task>(target && target !== "new" ? taskUrl(target.id) : "tasks", {
        method: target === "new" ? "POST" : "PUT", body: JSON.stringify(input),
      });
      setEdit(null);
    }, target === "new" ? "Task created. Enable it to start scheduling." : "Task updated.");
  }

  function toggle(task: Task) {
    void mutate(async () => {
      await api<Task>(taskUrl(task.id) + "/enabled", {
        method: "PATCH", body: JSON.stringify({ enabled: !task.enabled }),
      });
    }, task.enabled ? "Task disabled." : "Task enabled.");
  }

  function run(task: Task) {
    void mutate(async () => {
      const result = await api<Run>(taskUrl(task.id) + "/runs", { method: "POST" });
      setSelected(task);
      if (result.status !== "succeeded") throw new Error(`Run finished with status: ${result.status}`);
    }, "Execution recorded.");
  }

  function remove(task: Task) {
    void mutate(async () => {
      await api<void>(taskUrl(task.id), { method: "DELETE" });
      setPendingDelete(null);
      if (selected?.id === task.id) setSelected(null);
      if (edit && edit !== "new" && edit.id === task.id) setEdit(null);
    }, "Task deleted.");
  }

  return <>
    <div className="page-heading">
      <div><h1>Tasks</h1><p className="muted">Manage schedules and execution history.</p></div>
      <button className="primary" disabled={busy || loading || !!edit} onClick={() => { setEdit("new"); setPendingDelete(null); }}>+ New task</button>
    </div>
    <div className="banner"><strong>Task actions</strong><span>Process a prompt with a conversation agent.</span></div>
    <div aria-live="polite">{notice && <p className="notice">{notice}</p>}</div>
    {error && <div className="error-banner" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}
    {edit && <TaskForm key={edit === "new" ? "new" : edit.id} task={edit === "new" ? undefined : edit} busy={busy} onSave={save} onCancel={() => setEdit(null)} />}
    {pendingDelete && <section className="panel confirm" role="alert" aria-labelledby="delete-title">
      <h2 id="delete-title">Delete {pendingDelete.definition.name}?</h2>
      <p>This permanently removes the task and its execution history.</p>
      <div className="actions"><button disabled={busy} onClick={() => setPendingDelete(null)}>Cancel</button><button disabled={busy} className="danger" onClick={() => remove(pendingDelete)}>Delete task</button></div>
    </section>}
    <section className="panel task-list" aria-labelledby="list-title">
      <div className="section-head"><h2 id="list-title">Scheduled tasks</h2><button onClick={refresh} disabled={loading || busy}>Refresh</button></div>
      {loading ? <p className="empty" role="status">Loading tasks…</p> : !tasks.length && !error ?
        <div className="empty"><h3>No tasks yet</h3><p>Create a schedule to test the scheduler.</p></div> :
        <div className="table-wrap"><table>
          <thead><tr><th scope="col">Name / schedule</th><th scope="col">Enabled</th><th scope="col">Next execution</th><th scope="col">Actions</th></tr></thead>
          <tbody>{tasks.map(task => {
            const retiredAiTarget = hasRetiredAiTarget(task);
            const retiredFeature = task.definition.schedule.kind === "state" || Boolean(task.definition.payload.target?.startsWith("assist_satellite."));
            const supported = task.definition.handler !== "ha.script" && !retiredAiTarget && !retiredFeature;
            return <tr key={task.id}>
              <td><strong className="task-name">{task.definition.name}</strong><span className="schedule">{scheduleLabel(task.definition.schedule)}</span>{task.definition.handler === "ha.prompt" && !retiredAiTarget && <span className="schedule">{task.definition.payload.target ?? "Default conversation agent"}{task.definition.payload.prompt_slug && " · " + task.definition.payload.prompt_slug}</span>}{!supported && <span className="schedule">{retiredAiTarget || retiredFeature ? "Retired schedule or destination — edit before enabling" : "Retired action — edit to add a prompt"}</span>}</td>
              <td><button type="button" role="switch" aria-label={`Enable ${task.definition.name}`} aria-checked={task.enabled} className={`switch ${task.enabled ? "on" : ""}`} disabled={busy || !supported} onClick={() => toggle(task)}><span className="switch-track" aria-hidden="true"/><span>{task.enabled ? "On" : "Off"}</span></button></td>
              <td className="next-time">{dateLabel(task.next_run)}</td>
              <td><div className="row-actions">
                <button disabled={busy || !task.enabled || !supported} onClick={() => run(task)}>Run now</button>
                <button onClick={() => setSelected(task)}>History</button>
                <button disabled={busy || !!edit} onClick={() => { setEdit(task); setPendingDelete(null); }}>Edit</button>
                <button className="text-danger" disabled={busy} onClick={() => { setPendingDelete(task); setEdit(null); }}>Delete</button>
              </div></td>
            </tr>;
          })}</tbody>
        </table></div>}
      <div className="pagination"><span className="muted">Page {page + 1}</span><button disabled={loading || busy || page === 0} onClick={() => setPage(p => p - 1)}>Previous</button><button disabled={loading || busy || tasks.length < PAGE_SIZE} onClick={() => setPage(p => p + 1)}>Next</button></div>
    </section>
    {selected && <section className="panel" aria-labelledby="history-title">
      <div className="section-head"><div><h2 id="history-title">Execution history</h2><p className="muted">{selected.definition.name}</p></div><button onClick={() => setSelected(null)}>Close</button></div>
      {historyLoading ? <p className="empty">Loading history…</p> : historyError ? <p className="error" role="alert">{historyError}</p> : !runs.length ?
        <p className="empty">No executions recorded yet.</p> : <div className="table-wrap"><table>
          <thead><tr><th>Started</th><th>Trigger</th><th>Result</th><th>Finished</th></tr></thead>
          <tbody>{runs.map(run => <tr key={run.id}><td>{dateLabel(run.started_at)}</td><td>{run.scheduled_at === null ? "Manual" : dateLabel(run.scheduled_at)}</td>
            <td><span className={`run-status ${run.status}`}>{run.status.replaceAll("_", " ")}</span>{run.detail && <span className="schedule">{run.detail.replaceAll("_", " ")}</span>}{run.output && <p className="schedule">{run.output}</p>}</td><td>{dateLabel(run.finished_at)}</td></tr>)}</tbody>
        </table></div>}
    </section>}
  </>;
}
