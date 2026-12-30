import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, errorMessage } from "../api";
import { dateLabel } from "../tasks/types";
import { parseVariables } from "./types";
import type { Prompt, PromptRevision, PromptSummary } from "./types";

const url = (slug: string) => "prompts/" + encodeURIComponent(slug);
type Draft = Pick<Prompt, "slug" | "name" | "description" | "template" | "mcp_enabled"> & {revision?: number; default_variables: string};
const blank = (): Draft => ({slug: "", name: "", description: "", template: "", mcp_enabled: false, default_variables: "{}"});

export function PromptsPage() {
  const [items, setItems] = useState<PromptSummary[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [variables, setVariables] = useState("{}");
  const [preview, setPreview] = useState<string | null>(null);
  const [history, setHistory] = useState<PromptRevision[] | null>(null);
  const [deleting, setDeleting] = useState<PromptSummary | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    api<PromptSummary[]>("prompts", {signal: controller.signal})
      .then(result => {if (!controller.signal.aborted) setItems(result);})
      .catch(err => {if (!controller.signal.aborted) setError(errorMessage(err));})
      .finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [refresh]);

  function open(next: Draft | Prompt) {
    const {slug, name, description, template, mcp_enabled, revision, default_variables} = next;
    setDraft({slug, name, description, template, mcp_enabled, revision,
      default_variables: typeof default_variables === "string" ? default_variables : JSON.stringify(default_variables ?? {}, null, 2)}); setHistory(null); setPreview(null); setVariables("{}"); setDeleting(null); setError(""); setNotice("");
  }

  async function action(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await work(); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  function field<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft(current => current ? {...current, [key]: value} : null);
    setPreview(null);
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    const {slug, revision, default_variables, ...body} = draft;
    void action(async () => {
      const result = await api<Prompt>(revision ? url(slug) : "prompts", {
        method: revision ? "PUT" : "POST",
        body: JSON.stringify({...body, default_variables: parseVariables(default_variables), ...(revision ? {revision} : {slug})}),
      });
      open(result); setNotice("Prompt saved."); setRefresh(n => n + 1);
    });
  }

  const visible = items.filter(item => (item.name + " " + item.slug + " " + item.description).toLowerCase().includes(query.toLowerCase()));
  return <>
    <div className="page-heading"><div><h1>Prompts</h1><p className="muted">Reusable Jinja templates for tasks and assistants.</p></div>
      <button className="primary" disabled={busy || !!draft} onClick={() => open(blank())}>+ New prompt</button></div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {draft && <section className="panel form-panel">
      <div className="section-head"><div><h2>{draft.revision ? "Edit prompt" : "New prompt"}</h2>{draft.revision && <p className="muted">Revision {draft.revision}</p>}</div></div>
      <form onSubmit={save}>
        <fieldset disabled={busy}>
          <div className="form-grid">
            <label className="field">Name<input required maxLength={120} value={draft.name} onChange={e => field("name", e.target.value)} placeholder="Morning briefing"/></label>
            <label className="field">Slug<input required readOnly={!!draft.revision} pattern="[a-z][a-z0-9_]{0,99}" maxLength={100} value={draft.slug} onChange={e => field("slug", e.target.value)} placeholder="morning_briefing"/><small>Stable identifier. Lowercase letters, numbers and underscores.</small></label>
          </div>
          <label className="field">Description<input maxLength={500} value={draft.description} onChange={e => field("description", e.target.value)} placeholder="Summarize the morning conditions"/></label>
          <label className="field">Jinja template<textarea className="template-editor" rows={10} required maxLength={8000} value={draft.template} onChange={e => field("template", e.target.value)} placeholder={'Today is {{ now().strftime("%A") }}. The outdoor temperature is {{ states("sensor.outdoor_temperature") }}. Prepare a brief summary.'}/><small>{draft.template.length}/8000 characters · Rendered by Home Assistant</small></label>
          <label className="field">Default variables (JSON)<textarea className="template-editor" rows={4} value={draft.default_variables} onChange={e => field("default_variables", e.target.value)}/><small>Persisted with this prompt. Per-task and render variables override matching top-level keys.</small></label>
          <label className="prompt-check"><input type="checkbox" checked={draft.mcp_enabled} onChange={e => field("mcp_enabled", e.target.checked)}/> Share this prompt with MCP</label>
          <p className="muted">Only trusted users should edit templates. Sharing allows enabled MCP tools to read the metadata and render this prompt; the raw template is not exposed.</p>
          <div className="actions">
            <button type="button" onClick={() => setDraft(null)}>Close</button>
            {draft.revision && <button type="button" onClick={() => void action(async () => setHistory(await api<PromptRevision[]>(url(draft.slug) + "/revisions")))}>Revision history</button>}
            <button className="primary" type="submit">Save prompt</button>
          </div>
        </fieldset>
      </form>
      <div className="preview-section">
        <h3>Render preview</h3>
        <label className="field">Preview overrides (JSON)<textarea className="template-editor" rows={3} disabled={busy} value={variables} onChange={e => {setVariables(e.target.value); setPreview(null);}}/><small>Access default and override values using variables.name in Jinja.</small></label>
        <button disabled={busy || !draft.template.trim()} onClick={() => void action(async () => {
          setPreview(null);
          const result = await api<{output: string}>("prompts/preview", {method: "POST", body: JSON.stringify({template: draft.template, variables: {...parseVariables(draft.default_variables), ...parseVariables(variables)}})});
          setPreview(result.output);
        })}>{busy ? "Working…" : "Render preview"}</button>
        {preview !== null && <pre className="prompt-output">{preview}</pre>}
      </div>
      {history && <div className="preview-section"><h3>Revision history</h3><p className="muted">Restore content into the editor, then save as a new revision.</p>
        {history.map(item => <div className="mcp-tool" key={item.revision}><div><strong>Revision {item.revision}</strong><p className="muted">{dateLabel(item.created_at)}</p></div>
          <button disabled={busy || item.revision === draft.revision} onClick={() => {setDraft({...draft, name:item.name, description:item.description, template:item.template, default_variables:JSON.stringify(item.default_variables ?? {}, null, 2)}); setPreview(null); setNotice("Revision loaded into editor. Save to restore.");}}>Restore</button></div>)}</div>}
    </section>}
    {deleting && <section className="panel confirm" role="alert"><h2>Delete {deleting.name}?</h2><p>Delete this prompt and its revisions. Prompts used by tasks cannot be deleted.</p><div className="actions"><button disabled={busy} onClick={() => setDeleting(null)}>Cancel</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
      await api<void>(url(deleting.slug), {method: "DELETE"}); setDeleting(null); setNotice("Prompt deleted."); setRefresh(n => n + 1);
    })}>Delete prompt</button></div></section>}
    <section className="panel">
      <div className="section-head"><h2>Saved prompts</h2><button disabled={busy || loading} onClick={() => setRefresh(n => n + 1)}>Refresh</button></div>
      <label className="field">Search<input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search name or slug"/></label>
      {loading ? <p className="empty">Loading prompts…</p> : !visible.length ? <p className="empty">{items.length ? "No matching prompts." : "No saved prompts yet."}</p> :
        <div className="table-wrap"><table><thead><tr><th>Name / slug</th><th>Revision</th><th>MCP</th><th>Actions</th></tr></thead><tbody>
          {visible.map(item => <tr key={item.slug}><td><strong>{item.name}</strong><span className="schedule">{item.slug}</span>{item.description && <p className="muted">{item.description}</p>}</td><td>{item.revision}</td><td>{item.mcp_enabled ? "Shared" : "Private"}</td><td><div className="row-actions">
            <button disabled={busy || !!draft} onClick={() => void action(async () => open(await api<Prompt>(url(item.slug))))}>Edit</button>
            <button disabled={busy || !!draft} className="text-danger" onClick={() => setDeleting(item)}>Delete</button>
          </div></td></tr>)}</tbody></table></div>}
    </section>
  </>;
}
