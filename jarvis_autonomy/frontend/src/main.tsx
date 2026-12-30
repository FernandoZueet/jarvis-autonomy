import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Health = { status: "ok"; version: string; phase: string };

function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetch(new URL("./api/v1/health", document.baseURI), { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error("Backend unavailable");
        const data: Health = await response.json();
        if (data.status !== "ok") throw new Error("Unexpected health response");
        setHealth(data);
      })
      .catch(err => { if (!controller.signal.aborted) { setHealth(null); setError(err instanceof Error ? err.message : "Unable to connect"); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt]);

  return <main>
    <header><div className="mark" aria-hidden="true">J</div><div><h1>Jarvis Autonomy</h1><p>Home Assistant extension</p></div></header>
    <section aria-labelledby="health-title">
      <div className="section-head"><h2 id="health-title">System status</h2><button disabled={loading} onClick={() => setAttempt(n => n + 1)}>Refresh</button></div>
      <p role="status" className={error ? "error" : "status"}>{loading ? "Checking backend…" : error ?? "Backend connected"}</p>
      {health && !loading && <dl><div><dt>Version</dt><dd>{health.version}</dd></div><div><dt>Development phase</dt><dd>{health.phase}</dd></div></dl>}
    </section>
    <section><h2>Integration</h2><p>The authenticated integration bridge is available. The internal task scheduler is under development. Task management, memory, news, prompts and Assist tools are not available yet.</p></section>
  </main>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
