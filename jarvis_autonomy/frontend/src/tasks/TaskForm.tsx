import { useLanguage } from "../i18n/Language";
import { Modal, ModalFooter } from "../components/Modal";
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
  const pt = useLanguage() === "pt-BR";
  const t = (en: string, br: string) => pt ? br : en;
  const defaults = useDefaults();
  const initial = task?.definition;
  const schedule = initial?.schedule;
  const [inventory, setInventory] = useState<TargetInventory>({default_agent: null, targets: []});
  const [inventoryError, setInventoryError] = useState(false);
  const [agents, setAgents] = useState<{entity_id: string; name: string}[]>([]);
  const retiredAiTarget = !!task && hasRetiredAiTarget(task);
  const retiredSatellite = !!initial?.payload.target?.startsWith("assist_satellite.");
  const [target, setTarget] = useState(retiredAiTarget || retiredSatellite ? "__retired_ai_task__" : initial?.payload.target ?? "");
  useEffect(() => {
    const controller = new AbortController();
    api<TargetInventory>("tasks/targets", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setInventory(data); })
      .catch(() => { if (!controller.signal.aborted) setInventoryError(true); });
    api<{connected: boolean; entities: {entity_id: string; name: string}[]}>("settings/entities", {signal: controller.signal})
      .then(data => {
        if (!controller.signal.aborted) {
          if (data.connected) setAgents(data.entities.filter(entity => entity.entity_id.startsWith("conversation.")));
          else setInventoryError(true);
        }
      })
      .catch(() => { if (!controller.signal.aborted) setInventoryError(true); });
    return () => controller.abort();
  }, []);
  const agentOptions = [...new Map([
    ...inventory.targets.filter(id => id.startsWith("conversation.")).map(id => [id, {entity_id: id, name: id}] as const),
    ...agents.map(agent => [agent.entity_id, agent] as const),
  ]).values()].sort((a, b) => a.name.localeCompare(b.name));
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
    if (!defaults?.conversation_agent) { setFormError(t("Choose a default conversation agent in Settings before saving.", "Selecione um agente de conversa padrão em Configurações antes de salvar.")); return; }
    if (!name.trim()) { setFormError(t("Enter a task name.", "Informe o nome da tarefa.")); return; }
    let next: Schedule;
    if (kind === "once") {
      const parsed = new Date(at);
      if (!Number.isFinite(parsed.getTime())) { setFormError(t("Enter a valid date and time.", "Informe uma data e hora válidas.")); return; }
      // Preserve an existing unchanged instant (including a DST overlap).
      next = { kind, at: schedule?.kind === "once" && at === localDate(new Date(schedule.at)) ? schedule.at : parsed.toISOString() };
    } else if (kind === "interval") {
      const number = Number(seconds);
      if (!Number.isInteger(number) || number < 60 || number > 31536000) {
        setFormError(t("Enter an interval from 60 to 31,536,000 seconds.", "Informe um intervalo de 60 a 31.536.000 segundos.")); return;
      }
      next = { kind, seconds: number };
    } else {
      next = { kind, expression: expression.trim(), timezone: timezone.trim() };
    }
    const retentionDays = Number(retention);
    if (!Number.isInteger(retentionDays) || retentionDays < 1 || retentionDays > 3650) { setFormError(t("Retention must be between 1 and 3650 days.", "A retenção deve ser de 1 a 3.650 dias.")); return; }
    if (legacyStatus !== "ready") return;
    if (target === "__retired_ai_task__") { setFormError(t("Choose a new conversation agent for this retired destination.", "Selecione um agente de conversa para substituir o destino antigo.")); return; }
    if (Array.from(prompt).length > 8000) { setFormError(t("Prompt template must not exceed 8000 characters.", "O texto do prompt não pode ultrapassar 8.000 caracteres.")); return; }
    if (target && !prompt.trim()) { setFormError(t("A destination requires a prompt.", "O destino exige um prompt.")); return; }
    const jinja = ["{{", "{%", "{#"].some(marker => prompt.includes(marker));
    if (!jinja && prompt.trim().length > 3000) { setFormError(t("Plain text must not exceed 3000 characters.", "O texto simples não pode ultrapassar 3.000 caracteres.")); return; }
    const source: Partial<TaskInput> = prompt.trim() ? {prompt: prompt.trim()} : {};
    onSave({ name: name.trim(), schedule: next, misfire, retention_days: retentionDays, ...source,
      ...(target ? {target} : {}) });
  }

  return <Modal title={task ? t("Edit task", "Editar tarefa") : t("New task", "Nova tarefa")} onClose={onCancel}>
    <p className="muted">{t("Schedule a prompt for an approved AI destination.", "Agende um prompt para um destino de IA autorizado. ").trim()}</p>
    <form onSubmit={submit} id="task-editor-form">
      <fieldset disabled={busy}>
        {!defaults?.conversation_agent && <div className="task-agent-hint"><span>{t("Select a default conversation agent before saving.", "Selecione um agente de conversa padrão antes de salvar.")}</span><button type="button" onClick={() => window.dispatchEvent(new Event("jarvis-open-settings"))}>{t("Choose agent", "Escolher agente")}</button></div>}
        <label className="field">{t("Name", "Nome ").trim()}<input autoFocus required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder={pt ? "Ex.: resumo da manhã" : "e.g. Morning check"} /></label>
        <label className="field">{t("Destination", "Destino ").trim()}<select value={target} onChange={e => setTarget(e.target.value)}>
          <option value="">{t("Default conversation agent", "Agente de conversa padrão")}{inventory.default_agent ? " · " + inventory.default_agent : ""}</option>
          {target === "__retired_ai_task__" && <option value="__retired_ai_task__" disabled>{t("Choose a conversation agent (retired destination)", "Escolha um agente de conversa (destino descontinuado)")}</option>}
          {target && target !== "__retired_ai_task__" && !agentOptions.some(agent => agent.entity_id === target) && <option value={target}>{target} {t("(not currently available)", "(indisponível no momento)")}</option>}
          <optgroup label={t("Process with conversation agent", "Processar com agente de conversa")}>{agentOptions.map(agent => <option key={agent.entity_id} value={agent.entity_id}>{agent.name === agent.entity_id ? agent.entity_id : `${agent.name} · ${agent.entity_id}`}</option>)}</optgroup>
        </select><small>{inventoryError && !agentOptions.length ? t("Unable to load conversation agents. Check the Home Assistant connection.", "Não foi possível carregar os agentes de conversa. Verifique a conexão com o Home Assistant.") : t("Saving authorizes the selected agent for scheduled tasks, including MCP tasks with permission.", "Ao salvar, o agente selecionado é autorizado para tarefas agendadas, inclusive tarefas MCP permitidas.")}</small></label>
        {(retiredAiTarget || retiredSatellite || schedule?.kind === "state") && <p className="muted">{t("This task uses a retired destination or schedule. Choose a supported destination and schedule before enabling it.", "Esta tarefa usa um destino ou agendamento descontinuado. Escolha opções compatíveis antes de ativá-la.")}</p>}
        <PromptTemplateField task maxLength={8000} label={pt ? "Prompt de IA" : "AI prompt"} value={prompt} disabled={busy || legacyStatus !== "ready"} onChange={setPrompt} placeholder={pt ? "Ex.: consulte a previsão e diga se preciso de guarda-chuva." : "e.g. Check the weather and tell me if I need an umbrella."} />
        {legacyStatus === "loading" && <p className="muted" role="status">{t("Loading the previous saved prompt…", "Carregando o prompt salvo anteriormente… ").trim()}</p>}
        {legacyStatus === "error" && <p className="error" role="alert">{t("Unable to load the previous saved prompt. Cancel and try again.", "Não foi possível carregar o prompt anterior. Cancele e tente novamente. ").trim()}</p>}
        {legacySlug && legacyStatus === "ready" && <p className="muted">{t("Saving copies the current template into this task. Future edits to the saved prompt will not affect this copy.", "Ao salvar, o modelo atual é copiado para a tarefa. Alterações posteriores no prompt salvo não afetam esta cópia.")}</p>}
        <label className="field">{t("Schedule", "Agendamento ").trim()}<select value={kind} onChange={e => setKind(e.target.value as Exclude<Schedule["kind"], "state">)}>
          <option value="interval">{t("Recurring interval", "Intervalo recorrente ").trim()}</option><option value="once">{t("One time", "Uma vez ").trim()}</option><option value="cron">{t("Cron expression", "Expressão cron ").trim()}</option>
        </select></label>
        {kind === "interval" && <label className="field">{t("Interval in seconds", "Intervalo em segundos ").trim()}<input type="number" required min={60} max={31536000} step={1} value={seconds} onChange={e => setSeconds(e.target.value)} />
          <small>{t("60 = 1 minute · 3600 = 1 hour · 86400 = 1 day", "60 = 1 minuto · 3600 = 1 hora · 86400 = 1 dia")}</small></label>}
        {kind === "once" && <label className="field">{t("Date and time (your browser’s timezone)", "Data e hora (fuso horário do navegador)")}<input type="datetime-local" step={1} required value={at} onChange={e => setAt(e.target.value)} /></label>}
        {kind === "cron" && <div className="form-grid">
          <label className="field">{t("Cron expression", "Expressão cron ").trim()}<input required maxLength={100} value={expression} onChange={e => setExpression(e.target.value)} placeholder="0 9 * * *" />
            <small>{t("Minute, hour, day, month, weekday. Five numeric fields.", "Minuto, hora, dia, mês e dia da semana. Cinco campos numéricos.")}</small></label>
          <label className="field">{t("Timezone", "Fuso horário ").trim()}<input required maxLength={100} value={timezone} onChange={e => setTimezone(e.target.value)} placeholder="America/Sao_Paulo" />
            <small>{t("IANA timezone, e.g. America/Sao_Paulo.", "Fuso horário IANA, por exemplo America/Sao_Paulo.")}</small></label>
        </div>}
        <label className="field">{t("Retention after completion (days)", "Retenção após conclusão (dias) ").trim()}<input type="number" min={1} max={3650} step={1} required value={retention} onChange={e => setRetention(e.target.value)} /><small>{t("Completed one-time tasks and their history are removed after this period. Recurring tasks are kept.", "Tarefas únicas concluídas e seu histórico são removidos após esse período. Tarefas recorrentes são mantidas. ").trim()}</small></label>
        <label className="field">{t("Missed executions", "Execuções perdidas ").trim()}<select value={misfire} onChange={e => setMisfire(e.target.value as TaskInput["misfire"])}>
          <option value="skip">{t("Skip when late (recommended)", "Ignorar quando atrasada (recomendado) ").trim()}</option><option value="run_once">{t("Run once if less than 24 hours late", "Executar uma vez se o atraso for menor que 24 horas ").trim()}</option>
        </select></label>
        {formError && <p className="error" role="alert">{formError}</p>}
        <ModalFooter><button type="button" disabled={busy} onClick={onCancel}>{t("Cancel", "Cancelar ").trim()}</button><button className="primary" type="submit" form="task-editor-form" disabled={busy || legacyStatus !== "ready" || !defaults?.conversation_agent}>{busy ? t("Saving…", "Salvando…") : t("Save task", "Salvar tarefa")}</button></ModalFooter>
      </fieldset>
    </form>
  </Modal>;
}
