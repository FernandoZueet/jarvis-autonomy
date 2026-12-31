import { createContext, useContext } from "react";

export type Language = "en" | "pt-BR";
export const LanguageContext = createContext<Language>("en");
export function useLanguage(): Language { return useContext(LanguageContext); }
