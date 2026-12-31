import { useState, type ReactNode } from "react";
import { useLanguage } from "../i18n/Language";

export type Direction = "asc" | "desc";
export function useSorting<T extends string>(initial: T, initialDirection: Direction = "asc", onChange?: () => void) {
  const [field, setField] = useState<T>(initial);
  const [direction, setDirection] = useState<Direction>(initialDirection);
  function change(next: T) {
    setDirection(next === field && direction === "asc" ? "desc" : "asc");
    setField(next); onChange?.();
  }
  function set(next: T, nextDirection: Direction) {setField(next); setDirection(nextDirection); onChange?.();}
  return {field, direction, change, set};
}
export function SortHeader<T extends string>({label, field, sorting}: {label: ReactNode; field: T; sorting: ReturnType<typeof useSorting<T>>}) {
  const pt = useLanguage() === "pt-BR";
  const active = sorting.field === field;
  return <th scope="col" aria-sort={active ? (sorting.direction === "asc" ? "ascending" : "descending") : undefined}><button type="button" className="sort-header" onClick={() => sorting.change(field)} title={pt ? "Alterar ordenação" : "Change sorting"}>{label}<span aria-hidden="true">{active ? (sorting.direction === "asc" ? "↑" : "↓") : "↕"}</span></button></th>;
}
export function compareValues(a: string | number | boolean | null, b: string | number | boolean | null, direction: Direction) {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1;
  const n = typeof a === "string" && typeof b === "string" ? a.localeCompare(b, undefined, {sensitivity:"base", numeric:true}) : Number(a) - Number(b);
  return direction === "asc" ? n : -n;
}
