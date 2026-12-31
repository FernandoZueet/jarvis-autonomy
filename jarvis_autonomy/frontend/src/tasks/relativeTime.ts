import { useEffect, useState } from "react";
import type { Language } from "../i18n/Language";

/** A shared page clock keeps the countdown current without one timer per task. */
export function useCountdownClock(active = true): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, [active]);
  return now;
}

export function timeUntil(seconds: number | null, now: number, language: Language): string | null {
  if (seconds === null || !Number.isFinite(seconds)) return null;
  const difference = seconds * 1000 - now;
  if (difference <= 0) return null;
  if (difference < 60_000) return language === "pt-BR" ? "Em menos de 1 minuto" : "In less than 1 minute";
  const units = [["day", 86_400_000], ["hour", 3_600_000], ["minute", 60_000]] as const;
  const [unit, divisor] = units.find(([, duration]) => difference >= duration) ?? units[2];
  return new Intl.RelativeTimeFormat(language, {numeric: "always"}).format(Math.ceil(difference / divisor), unit);
}
