import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, errorMessage } from "./api";
import { McpPage } from "./mcp/McpPage";
import { PromptsPage } from "./prompts/PromptsPage";
import { MemoryPage } from "./memory/MemoryPage";
import { NewsPage } from "./news/NewsPage";
import { TasksPage } from "./tasks/TasksPage";
import { SettingsPage } from "./settings/SettingsPage";
import { HelpPage } from "./help/HelpPage";
import "./style.css";

type Health = { status: "ok"; version: string; phase: string };
type Stats = {active_tasks: number; next_execution: number | null; failed_tasks: number; memory_count: number; unread_news: number; active_feeds: number; prompt_count: number};

type UpcomingTask = {id: string; name: string; next_run: number};

function Overview({active}: {active: boolean}) {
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
      .catch(() => {if (!controller.signal.aborted) { setUpcoming(null); setUpcomingError("Unable to load upcoming tasks."); }});
    api<Stats>("stats", {signal: controller.signal}).then(data => {if (!controller.signal.aborted) setStats(data);}).catch(() => {if (!controller.signal.aborted) setStats(null);});
    api<Health>("health", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setHealth(data); })
      .catch(err => { if (!controller.signal.aborted) { setHealth(null); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, active]);

  return <>
    <div className="page-heading"><div><h1>Overview</h1><p className="muted">System health and integration status.</p></div></div>
    <section className="panel" aria-labelledby="health-title">
      <div className="section-head"><h2 id="health-title">System status</h2><button disabled={loading} onClick={() => setAttempt(n => n + 1)}>Refresh</button></div>
      <p role="status" className={error ? "error" : "status"}>{loading ? "Checking backend…" : error || "Backend connected"}</p>
      {health && !loading && <dl><div><dt>Version</dt><dd>{health.version}</dd></div><div><dt>Development phase</dt><dd>{health.phase}</dd></div></dl>}
    </section>
    {stats && <section className="panel"><h2>Autonomy</h2><dl className="stats-grid">
      {([["Active tasks",stats.active_tasks],["Failed tasks (24h)",stats.failed_tasks],["Memories",stats.memory_count],["Unread news",stats.unread_news],["Active feeds",stats.active_feeds],["Prompts",stats.prompt_count]] as const).map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl><p className="muted">Next execution: {stats.next_execution ? new Date(stats.next_execution * 1000).toLocaleString() : "—"}</p></section>}
    <section className="panel"><h2>Upcoming tasks</h2>{upcomingError ? <p className="error" role="alert">{upcomingError}</p> : upcoming === null ? <p className="muted">Loading upcoming tasks…</p> : upcoming.length === 0 ? <p className="muted">No upcoming tasks are scheduled.</p> : <ul>{upcoming.map(task => <li key={task.id}><strong>{task.name}</strong> · {new Date(task.next_run * 1000).toLocaleString()}</li>)}</ul>}<small>Next 10 enabled tasks, in your browser timezone.</small></section>
    <section className="panel"><h2>Integration</h2><p className="muted">The read-only Home Assistant bridge is available. Scheduled text prompts use the selected Home Assistant conversation agent.</p></section>
  </>;
}

function App() {
  const [tab, setTab] = useState<"overview" | "tasks" | "mcp" | "prompts" | "memory" | "news" | "settings" | "help">("tasks");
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
  return <div className="app-shell">
    <aside className="sidebar">
      <header className="brand"><div className="mark" aria-hidden="true">J</div><div><strong>Jarvis Autonomy</strong><span>Home Assistant</span></div></header>
      <nav aria-label="Main navigation">
        <button aria-current={tab === "overview" ? "page" : undefined} onClick={() => setTab("overview")}>Overview</button>
        <button aria-current={tab === "tasks" ? "page" : undefined} onClick={() => setTab("tasks")}>Tasks</button>
        <button aria-current={tab === "prompts" ? "page" : undefined} onClick={() => setTab("prompts")}>Prompts</button>
        <button aria-current={tab === "memory" ? "page" : undefined} onClick={() => setTab("memory")}>Memory</button>
        <button aria-current={tab === "news" ? "page" : undefined} onClick={() => setTab("news")}>News</button>
        <button aria-current={tab === "mcp" ? "page" : undefined} onClick={() => setTab("mcp")}>MCP tools</button>
        <button aria-current={tab === "settings" ? "page" : undefined} onClick={() => setTab("settings")}>Settings</button>
        <button aria-current={tab === "help" ? "page" : undefined} onClick={() => setTab("help")}>Help &amp; guides</button>
      </nav>
    </aside>
    <main>{/* Keep the task page mounted to preserve unsaved edits during navigation. */}
      <div hidden={tab !== "overview"}><Overview active={tab === "overview"} /></div>
      <div hidden={tab !== "tasks"}><TasksPage /></div>
      <div hidden={tab !== "prompts"}><PromptsPage /></div>
      {tab === "memory" && <MemoryPage />}
      {tab === "news" && <NewsPage />}
      {tab === "mcp" && <McpPage />}
      {tab === "settings" && <SettingsPage />}
      {tab === "help" && <HelpPage />}
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
