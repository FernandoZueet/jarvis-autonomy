export type Schedule =
  | { kind: "once"; at: string }
  | { kind: "interval"; seconds: number }
  | { kind: "cron"; expression: string; timezone: string }
  | { kind: "state"; entity_id: string; from_state?: string | null; to_state?: string | null; above?: number | null; below?: number | null; cooldown_seconds: number };

export type TaskInput = {
  name: string;
  schedule: Schedule;
  misfire: "skip" | "run_once";
  retention_days?: number;
  prompt?: string;
  prompt_slug?: string;
  variables?: Record<string, unknown>;
  target?: string;
  message?: string;
};

export type Task = {
  id: string;
  definition: TaskInput & { handler: string; payload: {prompt?: string; prompt_slug?: string; variables?: Record<string, unknown>; target?: string; message?: string; use_default_ai_task?: boolean} };
  enabled: boolean;
  next_run: number | null;
};

export function hasRetiredAiTarget(task: Task) {
  const payload = task.definition.payload;
  return payload.use_default_ai_task === true || Boolean(payload.target?.startsWith("ai_task."));
}
export type TargetInventory = { default_agent: string | null; targets: string[]; event_entities?: string[] };

export type Run = {
  id: string;
  scheduled_at: number | null;
  started_at: number;
  finished_at: number | null;
  status: "running" | "succeeded" | "failed" | "skipped" | "interrupted" | "timed_out";
  detail: string | null;
  output?: string | null;
};

export function dateLabel(seconds: number | null): string {
  if (seconds === null) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" }).format(seconds * 1000);
}

export function scheduleLabel(schedule: Schedule, pt = false): string {
  if (schedule.kind === "once") return `${pt ? "Uma vez" : "Once"} · ${dateLabel(Date.parse(schedule.at) / 1000)}`;
  if (schedule.kind === "cron") return `${schedule.expression} · ${schedule.timezone}`;
  if (schedule.kind === "state") {
    const numeric = schedule.above != null || schedule.below != null;
    const filter = numeric ?
      [schedule.above != null ? " > " + schedule.above : "", schedule.below != null ? " < " + schedule.below : ""].filter(Boolean).join(" and ")
      : `${schedule.from_state ?? "any"} → ${schedule.to_state ?? "any"}`;
    return `${schedule.entity_id} · ${filter} · ${schedule.cooldown_seconds}s cooldown`;
  }
  for (const [unit, divisor] of [["day", 86400], ["hour", 3600], ["minute", 60]] as const) {
    if (schedule.seconds % divisor === 0) {
      const amount = schedule.seconds / divisor;
      const translated = {day: ["dia", "dias"], hour: ["hora", "horas"], minute: ["minuto", "minutos"]} as const;
      return pt ? `A cada ${amount} ${translated[unit][amount === 1 ? 0 : 1]}` : `Every ${amount} ${unit}${amount === 1 ? "" : "s"}`;
    }
  }
  return pt ? `A cada ${schedule.seconds} segundos` : `Every ${schedule.seconds} seconds`;
}
