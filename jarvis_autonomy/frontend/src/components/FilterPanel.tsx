import { useLanguage } from "../i18n/Language";
import type { ReactNode } from "react";

export function FilterPanel({children}: {children: ReactNode}) {
  const label = useLanguage() === "pt-BR" ? "Filtros" : "Filters";
  return <details className="filter-panel"><summary aria-label={label} title={label}><svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 5h16l-6.5 7.5v5l-3 1.5v-6.5L4 5z" /></svg></summary><div className="filter-content">{children}</div></details>;
}
