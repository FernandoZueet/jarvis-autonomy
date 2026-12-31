import { ActionIcon } from "../components/ActionIcon";
import { useLanguage } from "../i18n/Language";
import { useEffect, useState } from "react";
import { api, errorMessage } from "../api";
import { moduleNamesPt, toolTextPt } from "./translations";

type Tool = { id: string; title: string; description: string; enabled: boolean; exposed: boolean };
type Module = { id: string; title: string; enabled: boolean; tools: Tool[] };
type Policy = { configured: boolean; modules: Module[] };

export function McpPage() {
  const pt = useLanguage() === "pt-BR";
  const [query, setQuery] = useState("");
  const [visibility, setVisibility] = useState("all");
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const displayedError = pt ? error.replace(/^Request failed \((\d+)\)$/, "Falha na solicitação ($1)")
    .replace("Failed to fetch", "Não foi possível conectar ao servidor")
    .replace("Unknown exposure key", "Ferramenta ou módulo desconhecido") : error;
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
      <span className="switch-track" aria-hidden="true"/></button>;
  }
  return <div className="mcp-page">
    <div className="page-heading"><div><h1>{pt ? "Ferramentas MCP" : "MCP tools"}</h1><p className="muted">{pt ? "Escolha o que os assistentes podem descobrir e executar." : "Choose what assistants can discover and invoke."}</p></div>
      <button disabled={busy} onClick={() => setRevision(n => n + 1)} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div>
    {error && <p className="error-banner" role="alert">{displayedError}</p>}
    {!policy && !error && <p className="muted" role="status">{pt ? "Carregando permissões…" : "Loading exposure policy…"}</p>}
    {policy && <>
      {policy.configured && <div className="banner"><strong>{pt ? "MCP configurado" : "MCP configured"}</strong><span>{pt ? "As alterações entram em vigor imediatamente." : "Tool changes take effect immediately on the server."}</span></div>}
      <p className="muted">{pt ? "Os controles dos módulos ativam ou desativam todas as ferramentas do módulo. Os controles individuais ajustam o acesso. Desativar uma ferramenta impede novas chamadas MCP; tarefas existentes mantêm seu estado." : "Module switches turn all tools in that module on or off. Individual switches fine-tune access. Disabling a tool prevents new MCP calls. Existing scheduled tasks keep their own enabled state."}</p>
      <div className="form-grid mcp-filters"><label className="field">{pt ? "Buscar ferramentas" : "Search tools"}<input value={query} onChange={e => setQuery(e.target.value)} placeholder={pt ? "Nome ou descrição" : "Name or description"} /></label><label className="field">{pt ? "Visibilidade" : "Visibility"}<select value={visibility} onChange={e => setVisibility(e.target.value)}><option value="all">{pt ? "Todos" : "All"}</option><option value="exposed">{pt ? "Expostas" : "Exposed"}</option><option value="hidden">{pt ? "Ocultas" : "Hidden"}</option></select></label></div>
      {policy.modules.map(module => <section className="panel mcp-module" key={module.id}>
        <div className="section-head"><div><h2>{pt ? moduleNamesPt[module.id] ?? module.title : module.title}</h2><p>{module.tools.filter(t => t.enabled).length} {pt ? "de" : "of"} {module.tools.length} {pt ? "ativadas" : "enabled"} · <span title={pt ? "A exposição depende da configuração do MCP e da ativação do módulo e da ferramenta." : "Exposure depends on MCP configuration and the module and tool being enabled."}>{module.tools.filter(t => t.exposed).length} {pt ? "expostas" : "exposed"}</span></p></div>
          {control("module:" + module.id, (pt ? "Módulo " + (moduleNamesPt[module.id] ?? module.title) : module.title + " module"), module.enabled)}</div>
        {module.tools.filter(tool => {
          const translated = pt ? toolTextPt[tool.id] : undefined;
          return [tool.id, tool.title, tool.description, translated?.title, translated?.description]
            .some(value => value?.toLocaleLowerCase().includes(query.toLocaleLowerCase())) &&
            (visibility === "all" || tool.exposed === (visibility === "exposed"));
        }).map(tool => {
          const translated = pt ? toolTextPt[tool.id] : undefined;
          const title = translated?.title ?? tool.title;
          return <div className="mcp-tool" key={tool.id}>
            <div><strong>{title}</strong><div className="schedule">{tool.id}</div><p className="muted">{translated?.description ?? tool.description}</p></div>
            <div className="mcp-control">{control(tool.id, title, tool.enabled)}</div>
          </div>;
        })}
      </section>)}
    </>}
  </div>;
}
