import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, errorMessage } from "./api";
import { McpPage } from "./mcp/McpPage";
import { PromptsPage } from "./prompts/PromptsPage";
import { TasksPage } from "./tasks/TasksPage";
import "./style.css";

type Health = { status: "ok"; version: string; phase: string };

function Overview() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<Health>("health", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setHealth(data); })
      .catch(err => { if (!controller.signal.aborted) { setHealth(null); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt]);

  return <>
    <div className="page-heading"><div><h1>Overview</h1><p className="muted">System health and integration status.</p></div></div>
    <section className="panel" aria-labelledby="health-title">
      <div className="section-head"><h2 id="health-title">System status</h2><button disabled={loading} onClick={() => setAttempt(n => n + 1)}>Refresh</button></div>
      <p role="status" className={error ? "error" : "status"}>{loading ? "Checking backend…" : error || "Backend connected"}</p>
      {health && !loading && <dl><div><dt>Version</dt><dd>{health.version}</dd></div><div><dt>Development phase</dt><dd>{health.phase}</dd></div></dl>}
    </section>
    <section className="panel"><h2>Integration</h2><p className="muted">The read-only Home Assistant bridge is available. Scheduled text prompts use the selected Home Assistant conversation agent.</p></section>
  </>;
}

function App() {
  const [tab, setTab] = useState<"overview" | "tasks" | "mcp" | "prompts">("tasks");
  return <div className="app-shell">
    <aside className="sidebar">
      <header className="brand"><div className="mark" aria-hidden="true">J</div><div><strong>Jarvis Autonomy</strong><span>Home Assistant</span></div></header>
      <nav aria-label="Main navigation">
        <button aria-current={tab === "overview" ? "page" : undefined} onClick={() => setTab("overview")}>Overview</button>
        <button aria-current={tab === "tasks" ? "page" : undefined} onClick={() => setTab("tasks")}>Tasks</button>
        <button aria-current={tab === "prompts" ? "page" : undefined} onClick={() => setTab("prompts")}>Prompts</button>
        <button aria-current={tab === "mcp" ? "page" : undefined} onClick={() => setTab("mcp")}>MCP tools</button>
      </nav>
    </aside>
    <main>{/* Keep the task page mounted to preserve unsaved edits during navigation. */}
      <div hidden={tab !== "overview"}><Overview /></div>
      <div hidden={tab !== "tasks"}><TasksPage /></div>
      <div hidden={tab !== "prompts"}><PromptsPage /></div>
      {tab === "mcp" && <McpPage />}
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
