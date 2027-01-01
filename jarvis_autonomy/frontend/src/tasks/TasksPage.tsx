import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { SortHeader, useSorting } from "../components/Sorting";
import { FilterPanel } from "../components/FilterPanel";
import { Modal, ModalFooter } from "../components/Modal";
import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import { TaskForm } from "./TaskForm";
import { timeUntil, useCountdownClock } from "./relativeTime";
import { dateLabel, scheduleLabel, hasRetiredAiTarget } from "./types";
import type { Run, Task, TaskInput } from "./types";

const PAGE_SIZE = 50;
const taskUrl = (id: string) => "tasks/" + encodeURIComponent(id);

export function TasksPage() {
  const language = useLanguage();
  const pt = language === "pt-BR";
  const now = useCountdownClock();
  const [tasks, setTasks] = useState<Task[]>([]);
  const [page, setPage] = useState(0);
  const sorting = useSorting<"name" | "enabled" | "next_run">("next_run", "asc", () => setPage(0));
  const historySorting = useSorting<"started_at" | "scheduled_at" | "status" | "finished_at">("started_at", "desc");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [from, setFrom] = useState("");
  const [until, setUntil] = useState("");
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
    const params = new URLSearchParams({limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE), sort_by: sorting.field, direction: sorting.direction, search: query});
    if (status !== "all") params.set("enabled", status === "enabled" ? "true" : "false");
    if (from) params.set("after", String(Math.floor(new Date(from + "T00:00:00").getTime() / 1000)));
    if (until) { const end = new Date(until + "T00:00:00"); end.setDate(end.getDate() + 1); params.set("before", String(Math.floor(end.getTime() / 1000))); }
    api<Task[]>(`tasks?${params}`, { signal: controller.signal })
      .then(result => {
        if (controller.signal.aborted) return;
        if (!result.length && page > 0) { setPage(p => p - 1); return; }
        setTasks(result);
      })
      .catch(err => { if (!controller.signal.aborted) { setTasks([]); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [page, revision, query, status, from, until, sorting.field, sorting.direction]);

  useEffect(() => {
    if (!selected) { setRuns([]); return; }
    const controller = new AbortController();
    setHistoryLoading(true);
    setHistoryError("");
    api<Run[]>(taskUrl(selected.id) + `/runs?limit=100&sort_by=${historySorting.field}&direction=${historySorting.direction}`, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setRuns(result); })
      .catch(err => { if (!controller.signal.aborted) { setRuns([]); setHistoryError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setHistoryLoading(false); });
    return () => controller.abort();
  }, [selected, revision, historySorting.field, historySorting.direction]);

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
      if (input.target) {
        const settings = await api<{revision: number; conversation_agent: string | null; allowed_targets: string[]}>("settings");
        if (input.target !== settings.conversation_agent && !settings.allowed_targets.includes(input.target)) {
          const catalog = await api<{connected: boolean; entities: {entity_id: string}[]}>("settings/entities");
          if (!catalog.connected || !catalog.entities.some(entity => entity.entity_id === input.target)) {
            throw new Error(pt ? "Agente indisponível no Home Assistant. Atualize e tente novamente." : "Agent unavailable in Home Assistant. Refresh and try again.");
          }
          await api("settings", {method: "PATCH", body: JSON.stringify({revision: settings.revision, allowed_targets: [...settings.allowed_targets, input.target]})});
          window.dispatchEvent(new Event("jarvis-settings-saved"));
        }
        if (input.target !== settings.conversation_agent) {
          // Wait until the companion has received the authorization before enabling the task.
          let synchronized = false;
          for (let attempt = 0; attempt < 15; attempt++) {
            const inventory = await api<{targets: string[]}>("tasks/targets");
            if (inventory.targets.includes(input.target)) { synchronized = true; break; }
            await new Promise(resolve => window.setTimeout(resolve, 1000));
          }
          if (!synchronized) throw new Error(pt
            ? "O agente foi autorizado, mas ainda não foi sincronizado com o Home Assistant. A tarefa não foi salva; tente novamente."
            : "The agent was authorized but has not synchronized with Home Assistant. The task was not saved; try again.");
        }
      }
      await api<Task>(target && target !== "new" ? taskUrl(target.id) : "tasks", {
        method: target === "new" ? "POST" : "PUT", body: JSON.stringify(input),
      });
      setEdit(null);
    }, target === "new" ? (pt ? "Tarefa criada e ativada." : "Task created and enabled.") : (pt ? "Tarefa atualizada." : "Task updated."));
  }

  function toggle(task: Task) {
    void mutate(async () => {
      await api<Task>(taskUrl(task.id) + "/enabled", {
        method: "PATCH", body: JSON.stringify({ enabled: !task.enabled }),
      });
    }, task.enabled ? (pt ? "Tarefa desativada." : "Task disabled.") : (pt ? "Tarefa ativada." : "Task enabled."));
  }

  function run(task: Task) {
    void mutate(async () => {
      const result = await api<Run>(taskUrl(task.id) + "/runs", { method: "POST" });
      setSelected(task);
      if (result.status !== "succeeded") throw new Error(pt ? `Execução terminou com estado: ${result.status}` : `Run finished with status: ${result.status}`);
    }, pt ? "Execução registrada." : "Execution recorded.");
  }

  function remove(task: Task) {
    void mutate(async () => {
      await api<void>(taskUrl(task.id), { method: "DELETE" });
      setPendingDelete(null);
      if (selected?.id === task.id) setSelected(null);
      if (edit && edit !== "new" && edit.id === task.id) setEdit(null);
    }, pt ? "Tarefa excluída." : "Task deleted.");
  }

  return <>
    <div className="page-heading">
      <div><h1>{pt ? "Tarefas" : "Tasks"}</h1><p className="muted">{pt ? "Gerencie agendamentos e histórico de execuções." : "Manage schedules and execution history."}</p></div>
    </div>
    <div aria-live="polite">{notice && <p className="notice">{notice}</p>}</div>
    {error && <div className="error-banner" role="alert">{error}<button onClick={() => setError("")}>{pt ? "Dispensar" : "Dismiss"}</button></div>}
    {edit && <TaskForm key={edit === "new" ? "new" : edit.id} task={edit === "new" ? undefined : edit} busy={busy} onSave={save} onCancel={() => setEdit(null)} />}
    {pendingDelete && <Modal title={pt ? `Excluir ${pendingDelete.definition.name}?` : `Delete ${pendingDelete.definition.name}?`} onClose={() => setPendingDelete(null)}>
      <p>{pt ? "Esta ação exclui permanentemente a tarefa e seu histórico de execuções." : "This permanently removes the task and its execution history."}</p>
      <ModalFooter><button disabled={busy} onClick={() => setPendingDelete(null)}>{pt ? "Cancelar" : "Cancel"}</button><button disabled={busy} className="danger" onClick={() => remove(pendingDelete)}>{pt ? "Excluir tarefa" : "Delete task"}</button></ModalFooter>
    </Modal>}
    <section className="panel task-list" aria-labelledby="list-title">
      <div className="section-head"><h2 id="list-title">{pt ? "Tarefas agendadas" : "Scheduled tasks"}</h2><div className="list-actions"><button className="primary" disabled={busy || loading || !!edit} onClick={() => { setEdit("new"); setPendingDelete(null); }}><ActionIcon name="add" /> {pt ? "Novo" : "New"}</button><button onClick={refresh} disabled={loading || busy} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div></div>
      <FilterPanel><div className="form-grid task-filters">
        <label className="field">{pt ? "Buscar" : "Search"}<input value={query} maxLength={120} placeholder={pt ? "Nome da tarefa ou prompt" : "Task name or prompt"} onChange={e => {setPage(0);setQuery(e.target.value);}} /></label>
        <label className="field">{pt ? "Estado" : "Status"}<select value={status} onChange={e => {setPage(0);setStatus(e.target.value);}}><option value="all">{pt ? "Todos" : "All"}</option><option value="enabled">{pt ? "Ativado" : "Enabled"}</option><option value="disabled">{pt ? "Desativado" : "Disabled"}</option></select></label>
        <label className="field">{pt ? "Próxima execução a partir de" : "Next execution from"}<input type="date" value={from} onChange={e => {setPage(0);setFrom(e.target.value);}} /></label>
        <label className="field">{pt ? "Próxima execução até" : "Next execution until"}<input type="date" value={until} onChange={e => {setPage(0);setUntil(e.target.value);}} /></label>
      </div>
      </FilterPanel>
      <label className="sort-select task-mobile-sort">{pt ? "Ordenar por" : "Sort by"}<select value={`${sorting.field}:${sorting.direction}`} onChange={e => {const [field, direction] = e.target.value.split(":"); sorting.set(field as typeof sorting.field, direction as "asc" | "desc");}}><option value="next_run:asc">{pt ? "Próxima execução: crescente" : "Next execution: ascending"}</option><option value="next_run:desc">{pt ? "Próxima execução: decrescente" : "Next execution: descending"}</option><option value="name:asc">{pt ? "Nome: A–Z" : "Name: A–Z"}</option><option value="name:desc">{pt ? "Nome: Z–A" : "Name: Z–A"}</option><option value="enabled:asc">{pt ? "Desativadas primeiro" : "Disabled first"}</option><option value="enabled:desc">{pt ? "Ativadas primeiro" : "Enabled first"}</option></select></label>
      {loading ? <p className="empty" role="status">{pt ? "Carregando tarefas…" : "Loading tasks…"}</p> : !tasks.length && !error ?
        <div className="empty"><h3>{pt ? "Nenhuma tarefa ainda" : "No tasks yet"}</h3><p>{pt ? "Crie um agendamento para testar o agendador." : "Create a schedule to test the scheduler."}</p></div> :
        <div className="table-wrap"><table>
          <thead><tr><SortHeader field="name" label={pt ? "Nome / agendamento" : "Name / schedule"} sorting={sorting}/><SortHeader field="enabled" label={pt ? "Ativado" : "Enabled"} sorting={sorting}/><SortHeader field="next_run" label={pt ? "Próxima execução" : "Next execution"} sorting={sorting}/><th scope="col">{pt ? "Ações" : "Actions"}</th></tr></thead>
          <tbody>{tasks.map(task => {
            const retiredAiTarget = hasRetiredAiTarget(task);
            const retiredFeature = task.definition.schedule.kind === "state" || Boolean(task.definition.payload.target?.startsWith("assist_satellite."));
            const supported = task.definition.handler !== "ha.script" && !retiredAiTarget && !retiredFeature;
            return <tr key={task.id}>
              <td><strong className="task-name">{task.definition.name}</strong><span className="schedule">{scheduleLabel(task.definition.schedule, pt)}</span>{task.definition.handler === "ha.prompt" && !retiredAiTarget && <span className="schedule">{task.definition.payload.target ?? (pt ? "Agente de conversa padrão" : "Default conversation agent")}{task.definition.payload.prompt_slug && " · " + task.definition.payload.prompt_slug}</span>}{!supported && <span className="schedule">{retiredAiTarget || retiredFeature ? (pt ? "Agendamento ou destino descontinuado — edite antes de ativar" : "Retired schedule or destination — edit before enabling") : (pt ? "Ação descontinuada — edite para adicionar um prompt" : "Retired action — edit to add a prompt")}</span>}</td>
              <td><button type="button" role="switch" aria-label={`${pt ? "Ativar tarefa" : "Enable task"}: ${task.definition.name}`} aria-checked={task.enabled} className={`switch ${task.enabled ? "on" : ""}`} disabled={busy || !supported} onClick={() => toggle(task)}><span className="switch-track" aria-hidden="true"/></button></td>
              <td className="next-time">{timeUntil(task.next_run, now, language) && <span className="countdown">{timeUntil(task.next_run, now, language)}</span>}<span className="schedule">{dateLabel(task.next_run)}</span></td>
              <td><div className="row-actions">
                <button disabled={busy || !task.enabled || !supported} onClick={() => run(task)} title={pt ? "Executar agora" : "Run now"} aria-label={pt ? "Executar agora" : "Run now"}><ActionIcon name="play" /></button>
                <button onClick={() => setSelected(task)} title={pt ? "Histórico" : "History"} aria-label={pt ? "Histórico" : "History"}><ActionIcon name="history" /></button>
                <button disabled={busy || !!edit} onClick={() => { setEdit(task); setPendingDelete(null); }} title={pt ? "Editar" : "Edit"} aria-label={pt ? "Editar" : "Edit"}><ActionIcon name="edit" /></button>
                <button className="text-danger" disabled={busy} onClick={() => { setPendingDelete(task); setEdit(null); }} title={pt ? "Excluir" : "Delete"} aria-label={pt ? "Excluir" : "Delete"}><ActionIcon name="delete" /></button>
              </div></td>
            </tr>;
          })}</tbody>
        </table></div>}
      <div className="pagination"><span className="muted">{pt ? "Página" : "Page"} {page + 1}</span><button disabled={loading || busy || page === 0} onClick={() => setPage(p => p - 1)}>{pt ? "Anterior" : "Previous"}</button><button disabled={loading || busy || tasks.length < PAGE_SIZE} onClick={() => setPage(p => p + 1)}>{pt ? "Próxima" : "Next"}</button></div>
    </section>
    {selected && <section className="panel" aria-labelledby="history-title">
      <div className="section-head"><div><h2 id="history-title">{pt ? "Histórico de execuções" : "Execution history"}</h2><p className="muted">{selected.definition.name}</p></div><button className="icon-button" onClick={() => setSelected(null)} aria-label={pt ? "Fechar histórico" : "Close history"} title={pt ? "Fechar histórico" : "Close history"}><ActionIcon name="close" /></button></div>
      {historyLoading ? <p className="empty">{pt ? "Carregando histórico…" : "Loading history…"}</p> : historyError ? <p className="error" role="alert">{historyError}</p> : !runs.length ?
        <p className="empty">{pt ? "Nenhuma execução registrada." : "No executions recorded yet."}</p> : <div className="table-wrap"><table>
          <thead><tr><SortHeader field="started_at" label={pt ? "Início" : "Started"} sorting={historySorting}/><SortHeader field="scheduled_at" label={pt ? "Disparo" : "Trigger"} sorting={historySorting}/><SortHeader field="status" label={pt ? "Resultado" : "Result"} sorting={historySorting}/><SortHeader field="finished_at" label={pt ? "Fim" : "Finished"} sorting={historySorting}/></tr></thead>
          <tbody>{runs.map(run => <tr key={run.id}><td>{dateLabel(run.started_at)}</td><td>{run.scheduled_at === null ? "Manual" : dateLabel(run.scheduled_at)}</td>
            <td><span className={`run-status ${run.status}`}>{pt ? ({running: "em execução", succeeded: "concluída", failed: "falhou", skipped: "ignorada", interrupted: "interrompida", timed_out: "tempo esgotado"} as Record<string, string>)[run.status] ?? run.status.replaceAll("_", " ") : run.status.replaceAll("_", " ")}</span>{run.detail && <span className="schedule">{run.detail.replaceAll("_", " ")}</span>}{run.output && <p className="schedule">{run.output}</p>}</td><td>{dateLabel(run.finished_at)}</td></tr>)}</tbody>
        </table></div>}
    </section>}
  </>;
}
