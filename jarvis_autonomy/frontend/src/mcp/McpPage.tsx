import { useEffect, useState } from "react";
import { api, errorMessage } from "../api";

type Tool = { id: string; title: string; description: string; enabled: boolean; exposed: boolean };
type Module = { id: string; title: string; enabled: boolean; tools: Tool[] };
type Policy = { configured: boolean; modules: Module[] };

export function McpPage() {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<Policy>("mcp/policy", { signal: controller.signal })
      .then(setPolicy)
      .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); });
    return () => controller.abort();
  }, [revision]);
  async function toggle(key: string, enabled: boolean) {
    setBusy(true);
    setError("");
    try {
      setPolicy(await api<Policy>("mcp/policy/" + encodeURIComponent(key), {
        method: "PATCH", body: JSON.stringify({ enabled }),
      }));
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }
  function control(key: string, title: string, enabled: boolean) {
    return <button role="switch" aria-label={title} aria-checked={enabled}
      className={`switch ${enabled ? "on" : ""}`} disabled={busy} onClick={() => void toggle(key, !enabled)}>
      <span className="switch-track" aria-hidden="true"/><span>{enabled ? "On" : "Off"}</span></button>;
  }
  return <>
    <div className="page-heading"><div><h1>MCP tools</h1><p className="muted">Choose what assistants can discover and invoke.</p></div>
      <button disabled={busy} onClick={() => setRevision(n => n + 1)}>Refresh</button></div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {!policy && !error && <p className="muted" role="status">Loading exposure policy…</p>}
    {policy && <>
      <div className="banner"><strong>{policy.configured ? "MCP configured" : "MCP disabled"}</strong><span>{policy.configured ? "Tool changes take effect immediately on the server." : "Restart the Jarvis app and check discovery."}</span></div>
      <p className="muted">Module switches turn all tools in that module on or off. Individual switches fine-tune access. Disabling a tool prevents new MCP calls. Existing scheduled tasks keep their own enabled state.</p>
      {policy.modules.map(module => <section className="panel mcp-module" key={module.id}>
        <div className="section-head"><div><h2>{module.title}</h2><p>{module.tools.filter(t => t.exposed).length} of {module.tools.length} exposed</p></div>
          {control("module:" + module.id, module.title + " module", module.enabled)}</div>
        {module.tools.map(tool => <div className="mcp-tool" key={tool.id}>
          <div><strong>{tool.title}</strong><div className="schedule">{tool.id}</div><p className="muted">{tool.description}</p></div>
          <div className="mcp-control"><span className="schedule">{tool.exposed ? "Exposed" : "Hidden"}</span>{control(tool.id, tool.title, tool.enabled)}</div>
        </div>)}
      </section>)}
    </>}
  </>;
}
