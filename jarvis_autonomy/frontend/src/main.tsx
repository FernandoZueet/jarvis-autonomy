import { LanguageContext, useLanguage } from "./i18n/Language";
import { ActionIcon } from "./components/ActionIcon";
import { Modal } from "./components/Modal";
import { Icon } from "./components/Icon";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, errorMessage } from "./api";
import { McpPage } from "./mcp/McpPage";
import { PromptsPage } from "./prompts/PromptsPage";
import { MemoryPage } from "./memory/MemoryPage";
import { NewsPage } from "./news/NewsPage";
import { TasksPage } from "./tasks/TasksPage";
import { timeUntil, useCountdownClock } from "./tasks/relativeTime";
import { SettingsPage } from "./settings/SettingsPage";
import { HelpPage } from "./help/HelpPage";
import "./style.css";

type Health = { status: "ok"; version: string; phase: string };
type Stats = {active_tasks: number; next_execution: number | null; failed_tasks: number; memory_count: number; unread_news: number; active_feeds: number; prompt_count: number};

type UpcomingTask = {id: string; name: string; next_run: number};

function Overview({active}: {active: boolean}) {
  const language = useLanguage();
  const pt = language === "pt-BR";
  const now = useCountdownClock(active);
  const [health, setHealth] = useState<Health | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [upcoming, setUpcoming] = useState<UpcomingTask[] | null>(null);
  const [upcomingError, setUpcomingError] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    if (!active) return;
    setLoading(true);
    setError("");
    setUpcomingError("");
    api<UpcomingTask[]>("tasks/upcoming", {signal: controller.signal})
      .then(data => {if (!controller.signal.aborted) setUpcoming(data);})
      .catch(() => {if (!controller.signal.aborted) { setUpcoming(null); setUpcomingError(pt ? "Não foi possível carregar as próximas tarefas." : "Unable to load upcoming tasks."); }});
    api<Stats>("stats", {signal: controller.signal}).then(data => {if (!controller.signal.aborted) setStats(data);}).catch(() => {if (!controller.signal.aborted) setStats(null);});
    api<Health>("health", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setHealth(data); })
      .catch(err => { if (!controller.signal.aborted) { setHealth(null); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, active, pt]);

  return <>
    <div className="page-heading"><div><h1>{pt ? "Visão geral" : "Overview"}</h1><p className="muted">{pt ? "Acompanhe o Jarvis e a atividade da casa." : "Monitor Jarvis and your home activity."}</p></div></div>
    <section className="overview-hero" aria-labelledby="health-title">
      <div><span className="overview-eyebrow">JARVIS AUTONOMY</span><h2 id="health-title">{pt ? "Tudo em um só lugar" : "Everything in one place"}</h2><p>{pt ? "Estado do sistema e próximas atividades." : "System status and upcoming activity."}</p>
        <span className={error ? "overview-status offline" : loading ? "overview-status checking" : "overview-status"}><span aria-hidden="true" />{loading ? (pt ? "Verificando conexão…" : "Checking connection…") : error || (pt ? "Conectado" : "Backend connected")}</span>
      </div>
      <div className="overview-hero-side"><button disabled={loading} onClick={() => setAttempt(n => n + 1)} aria-label={pt ? "Atualizar visão geral" : "Refresh overview"} title={pt ? "Atualizar visão geral" : "Refresh overview"}><ActionIcon name="refresh" /></button>{health && !loading && <small>{pt ? "Versão" : "Version"} {health.version}</small>}</div>
    </section>
    {stats && <section aria-label={pt ? "Estatísticas de autonomia" : "Autonomy statistics"} className="overview-cards">
      {([ ["tasks", pt ? "Tarefas ativas" : "Active tasks", stats.active_tasks], ["overview", pt ? "Falhas (24h)" : "Failed tasks (24h)", stats.failed_tasks], ["memory", pt ? "Memórias" : "Memories", stats.memory_count], ["news", pt ? "Notícias não lidas" : "Unread news", stats.unread_news], ["news", pt ? "Feeds ativos" : "Active feeds", stats.active_feeds], ["prompts", "Prompts", stats.prompt_count] ] as const).map(([icon, label, value]) => <div className="overview-card" key={label}><span className="overview-card-icon"><Icon name={icon} /></span><span className="overview-card-label">{label}</span><strong>{value}</strong></div>)}
    </section>}
    <section className="panel overview-upcoming"><div className="section-head"><div><h2>{pt ? "Próximas tarefas" : "Upcoming tasks"}</h2><p className="muted">{pt ? "Até 10 tarefas ativas · horário do navegador" : "Next 10 enabled tasks · your browser timezone"}</p></div><span className="overview-count">{upcoming?.length ?? "—"}</span></div>
      {upcomingError ? <p className="error" role="alert">{upcomingError}</p> : upcoming === null ? <p className="muted">{pt ? "Carregando próximas tarefas…" : "Loading upcoming tasks…"}</p> : upcoming.length === 0 ? <p className="empty">{pt ? "Nenhuma tarefa agendada." : "No upcoming tasks are scheduled."}</p> : <ol className="overview-timeline">{upcoming.map(task => <li key={task.id}><span className="timeline-dot" aria-hidden="true" /><div><strong>{task.name}</strong><span className="upcoming-time">{timeUntil(task.next_run, now, language) && <span className="countdown">{timeUntil(task.next_run, now, language)}</span>}<time dateTime={new Date(task.next_run * 1000).toISOString()}>{new Date(task.next_run * 1000).toLocaleString(language)}</time></span></div></li>)}</ol>}
    </section>

  </>;
}

function App() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("jarvis-sidebar-collapsed") === "true");
  const [theme, setTheme] = useState<"system" | "light" | "dark">(() => {
    const saved = localStorage.getItem("jarvis-theme");
    return saved === "light" || saved === "dark" ? saved : "system";
  });
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault(); setCommandOpen(open => !open); setCommandQuery("");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!commandOpen) return;
    const frame = requestAnimationFrame(() => document.querySelector<HTMLInputElement>(".command-label input")?.focus());
    return () => cancelAnimationFrame(frame);
  }, [commandOpen]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("jarvis-theme", theme);
  }, [theme]);
  const [language, setLanguage] = useState<"pt-BR" | "en">("en");
  const [languageChoice, setLanguageChoice] = useState<"auto" | "pt-BR" | "en">(() => {
    const saved = localStorage.getItem("jarvis-language");
    return saved === "pt-BR" || saved === "en" ? saved : "auto";
  });
  const [tab, setTab] = useState<"overview" | "tasks" | "mcp" | "prompts" | "memory" | "news" | "settings" | "help">("tasks");
  useEffect(() => {
    const controller = new AbortController();
    api<{language: string | null}>("settings/entities", {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setLanguage(languageChoice === "auto" ? (["pt", "pt-br"].includes(data.language?.toLowerCase().replace("_", "-") ?? "") ? "pt-BR" : "en") : languageChoice); })
      .catch(() => {});
    return () => controller.abort();
  }, [languageChoice]);
  useEffect(() => {
    const controller = new AbortController();
    api<{configured: boolean; conversation_agent: string | null}>("settings", {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted && !data.conversation_agent) setTab("settings"); })
      .catch(() => {});
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const openSettings = () => setTab("settings");
    window.addEventListener("jarvis-open-settings", openSettings);
    return () => window.removeEventListener("jarvis-open-settings", openSettings);
  }, []);
  const nav = language === "pt-BR" ? {overview: "Visão geral", tasks: "Tarefas", prompts: "Prompts", memory: "Memórias", news: "Notícias", mcp: "Ferramentas MCP", settings: "Configurações", help: "Ajuda e guias"} : {overview: "Overview", tasks: "Tasks", prompts: "Prompts", memory: "Memory", news: "News", mcp: "MCP tools", settings: "Settings", help: "Help & guides"};
  const items = (["overview", "tasks", "prompts", "memory", "news", "mcp", "settings", "help"] as const);
  const filtered = items.filter(item => nav[item].toLocaleLowerCase(language).includes(commandQuery.toLocaleLowerCase(language)));
  const chooseTab = (item: typeof tab) => { setTab(item); setCommandOpen(false); setCommandQuery(""); };
  return <LanguageContext.Provider value={language}><div className={`app-shell${collapsed ? " sidebar-collapsed" : ""}`} lang={language}>
    <aside className="sidebar">
      <header className="brand"><div className="mark" aria-hidden="true">J</div><div className="brand-copy"><strong>Jarvis Autonomy</strong><span>Home Assistant</span></div><button className="sidebar-collapse" onClick={() => {setCollapsed(!collapsed); localStorage.setItem("jarvis-sidebar-collapsed", String(!collapsed));}} aria-label={collapsed ? (language === "pt-BR" ? "Expandir menu" : "Expand sidebar") : (language === "pt-BR" ? "Recolher menu" : "Collapse sidebar")} title={collapsed ? (language === "pt-BR" ? "Expandir menu" : "Expand sidebar") : (language === "pt-BR" ? "Recolher menu" : "Collapse sidebar")}>{collapsed ? "›" : "‹"}</button></header>
      <button className="sidebar-search" onClick={() => {setCommandQuery(""); setCommandOpen(true);}} aria-label={language === "pt-BR" ? "Busca rápida" : "Quick search"}><span aria-hidden="true">⌕</span><span className="sidebar-label">{language === "pt-BR" ? "Busca rápida" : "Quick search"}</span><kbd className="sidebar-label">⌘ K</kbd></button>
      <nav aria-label={language === "pt-BR" ? "Navegação principal" : "Main navigation"}>
        <span className="nav-group sidebar-label">{language === "pt-BR" ? "GERENCIAR" : "MANAGE"}</span>
        {items.slice(0, 5).map(item => <button key={item} title={nav[item]} aria-label={nav[item]} aria-current={tab === item ? "page" : undefined} onClick={() => chooseTab(item)}><Icon name={item} /><span className="sidebar-label">{nav[item]}</span></button>)}
        <span className="nav-group sidebar-label">{language === "pt-BR" ? "SISTEMA" : "SYSTEM"}</span>
        {items.slice(5).map(item => <button key={item} title={nav[item]} aria-label={nav[item]} aria-current={tab === item ? "page" : undefined} onClick={() => chooseTab(item)}><Icon name={item} /><span className="sidebar-label">{nav[item]}</span></button>)}
      </nav>
      <div className="sidebar-preferences"><label className="language-choice sidebar-label">{language === "pt-BR" ? "Idioma" : "Language"}<select value={languageChoice} onChange={e => {const value = e.target.value as "auto" | "pt-BR" | "en"; setLanguageChoice(value); if (value === "auto") localStorage.removeItem("jarvis-language"); else {localStorage.setItem("jarvis-language", value); setLanguage(value);}}}><option value="auto">{language === "pt-BR" ? "Automático (Home Assistant)" : "Automatic (Home Assistant)"}</option><option value="pt-BR">Português (Brasil)</option><option value="en">English</option></select></label>
      <label className="language-choice sidebar-label">{language === "pt-BR" ? "Aparência" : "Appearance"}<select value={theme} onChange={e => setTheme(e.target.value as typeof theme)}><option value="system">{language === "pt-BR" ? "Sistema" : "System"}</option><option value="light">{language === "pt-BR" ? "Claro" : "Light"}</option><option value="dark">{language === "pt-BR" ? "Escuro" : "Dark"}</option></select></label></div>
    </aside>
    <div className="workspace"><header className="topbar"><div className="breadcrumbs"><span>Jarvis Autonomy</span><span aria-hidden="true">/</span><strong>{nav[tab]}</strong></div><button className="topbar-search" onClick={() => {setCommandQuery(""); setCommandOpen(true);}} aria-label={language === "pt-BR" ? "Busca rápida" : "Quick search"}>⌕ <kbd>⌘ K</kbd></button></header>
    {commandOpen && <Modal title={language === "pt-BR" ? "Busca rápida" : "Quick search"} onClose={() => setCommandOpen(false)}><label className="command-label"><span className="visually-hidden">{language === "pt-BR" ? "Buscar página" : "Search pages"}</span><input autoFocus value={commandQuery} onChange={event => setCommandQuery(event.target.value)} placeholder={language === "pt-BR" ? "Buscar página…" : "Search pages…"} /></label><div className="command-results">{filtered.length ? filtered.map(item => <button key={item} onClick={() => chooseTab(item)}><Icon name={item} />{nav[item]}{tab === item && <span>✓</span>}</button>) : <p className="empty">{language === "pt-BR" ? "Nenhuma página encontrada." : "No pages found."}</p>}</div></Modal>}
    <main>
      <div hidden={tab !== "overview"}><Overview active={tab === "overview"} /></div>
      {tab === "tasks" && <TasksPage />}
      {tab === "prompts" && <PromptsPage />}
      {tab === "memory" && <MemoryPage />}
      {tab === "news" && <NewsPage />}
      {tab === "mcp" && <McpPage />}
      {tab === "settings" && <SettingsPage />}
      {tab === "help" && <HelpPage />}
    </main>
    </div>
  </div></LanguageContext.Provider>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
