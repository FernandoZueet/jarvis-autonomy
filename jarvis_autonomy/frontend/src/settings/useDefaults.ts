import { useEffect, useState } from "react";
import { api } from "../api";

type Defaults = {configured: boolean; conversation_agent: string | null; ai_task_entity: string | null};

export function useDefaults() {
  const [defaults, setDefaults] = useState<Defaults | null>(null);
  useEffect(() => {
    let active = true;
    const load = () => api<Defaults>("settings").then(data => { if (active) setDefaults(data); })
      .catch(() => { if (active) setDefaults(null); });
    void load();
    window.addEventListener("jarvis-settings-saved", load);
    return () => { active = false; window.removeEventListener("jarvis-settings-saved", load); };
  }, []);
  return defaults;
}
