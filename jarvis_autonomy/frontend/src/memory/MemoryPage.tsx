import { useDefaults } from "../settings/useDefaults";
import { ImproveDialog } from "../editor/ImproveDialog";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { api, errorMessage } from "../api";
import "./memory.css";

type Memory = {
  id: string;
  title: string;
  content: string;
  category: string;
  tags: string[];
  expires_at: number | null;
  mcp_enabled: boolean;
  revision: number;
  origin: "human" | "mcp";
  updated_at: number;
};

type Draft = { title: string; content: string; category: string; tags: string; expiry: string; shared: boolean };
type Search = { query: string; category: string; tag: string };

const emptyDraft: Draft = {title: "", content: "", category: "", tags: "", expiry: "", shared: false};
const emptySearch: Search = {query: "", category: "", tag: ""};
const PAGE_SIZE = 20;

function dateInput(epoch: number | null): string {
  if (!epoch) return "";
  const date = new Date(epoch * 1000);
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function asDraft(memory: Memory): Draft {
  return {
    title: memory.title, content: memory.content, category: memory.category,
    tags: memory.tags.join(", "), expiry: dateInput(memory.expires_at), shared: memory.mcp_enabled,
  };
}

export function MemoryPage() {
  const defaults = useDefaults();
  const [items, setItems] = useState<Memory[]>([]);
  const [filter, setFilter] = useState<Search>(emptySearch);
  const [search, setSearch] = useState<Search>(emptySearch);
  const [page, setPage] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [improveContent, setImproveContent] = useState<string | null>(null);
  const [editing, setEditing] = useState<Memory | null>(null);
  const [deleting, setDeleting] = useState<Memory | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    const params = new URLSearchParams({...search, limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE)});
    api<Memory[]>("memory?" + params, {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setItems(data); })
      .catch(err => { if (!controller.signal.aborted) { setItems([]); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, search, page]);

  function begin(memory?: Memory) {
    setDraft(memory ? asDraft(memory) : emptyDraft);
    setEditing(memory ?? null);
    setDeleting(null);
    setError("");
    setNotice("");
  }

  function close() {
    setDraft(null); setEditing(null);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setSaving(true); setError(""); setNotice("");
    try {
      const expires = draft.expiry ? Math.floor(new Date(draft.expiry).getTime() / 1000) : null;
      if (expires !== null && (!Number.isFinite(expires) || expires <= Date.now() / 1000)) {
        throw new Error("Expiration must be in the future.");
      }
      const body = {
        title: draft.title, content: draft.content, category: draft.category,
        tags: draft.tags.split(",").map(tag => tag.trim()).filter(Boolean),
        expires_at: expires, mcp_enabled: draft.shared,
        ...(editing ? {revision: editing.revision} : {}),
      };
      await api<Memory>("memory" + (editing ? "/" + editing.id : ""),
        {method: editing ? "PUT" : "POST", body: JSON.stringify(body)});
      setNotice(editing ? "Memory updated." : "Memory saved.");
      close(); setPage(0); setAttempt(a => a + 1);
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  async function remove() {
    if (!deleting) return;
    setSaving(true); setError(""); setNotice("");
    try {
      await api<void>("memory/" + deleting.id, {method: "DELETE"});
      setDeleting(null); setNotice("Memory deleted."); setPage(0); setAttempt(a => a + 1);
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  async function exportMemories() {
    setSaving(true); setError(""); setNotice("");
    try {
      const archive = await api<unknown>("memory/export");
      const url = URL.createObjectURL(new Blob([JSON.stringify(archive, null, 2)], {type: "application/json"}));
      const link = document.createElement("a");
      link.href = url; link.download = "jarvis-memories.json"; link.click();
      URL.revokeObjectURL(url);
      setNotice("Memories exported.");
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  async function importMemories(file: File | undefined) {
    if (!file) return;
    setSaving(true); setError(""); setNotice("");
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error("File exceeds 8 MiB.");
      const archive: unknown = JSON.parse(await file.text());
      const result = await api<{imported: number; skipped: number}>("memory/import", {method: "POST", body: JSON.stringify(archive)});
      setNotice(`Imported ${result.imported}; skipped ${result.skipped} duplicates or expired memories. Imported memories are private.`);
      setPage(0); setAttempt(a => a + 1);
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  return <>
    <div className="page-heading">
      <div><h1>Memory</h1><p className="muted">Store information for future use by you and your AI assistants.</p></div>
      <div className="actions"><button disabled={saving} onClick={() => void exportMemories()}>Export memories</button><label className="button">Import memories<input type="file" accept="application/json,.json" disabled={saving} onChange={event => { const file = event.target.files?.[0]; event.target.value = ""; void importMemories(file); }} /></label><button className="primary" onClick={() => begin()}>New memory</button></div>
    </div>
    {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError("")}>Dismiss</button></div>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {draft && <section className="panel">
      <div className="section-head"><h2>{editing ? "Edit memory" : "New memory"}</h2><button disabled={saving} onClick={close}>Close</button></div>
      <form onSubmit={save}>
        <fieldset disabled={saving}>
          <label className="field">Title<input required maxLength={120} value={draft.title} onChange={event => setDraft({...draft, title: event.target.value})}/></label>
          {defaults?.ai_task_entity && <button type="button" onClick={() => setImproveContent(draft.content)}>Improve content with AI</button>}
          <label className="field">Content<textarea required rows={7} maxLength={4000} value={draft.content} onChange={event => setDraft({...draft, content: event.target.value})}/><small>Up to 4,000 characters and 4 KiB. Content is stored as plain text.</small></label>
          <div className="form-grid">
            <label className="field">Category<input maxLength={64} value={draft.category} onChange={event => setDraft({...draft, category: event.target.value})} placeholder="e.g. preferences"/></label>
            <label className="field">Tags<input maxLength={400} value={draft.tags} onChange={event => setDraft({...draft, tags: event.target.value})} placeholder="home, routine"/><small>Separate up to 10 tags with commas.</small></label>
          </div>
          <label className="field">Expiration (optional)<input type="datetime-local" value={draft.expiry} onChange={event => setDraft({...draft, expiry: event.target.value})}/><small>Expired memories are no longer available.</small></label>
          <label className="prompt-check"><input type="checkbox" checked={draft.shared} onChange={event => setDraft({...draft, shared: event.target.checked})}/>Share with MCP tools</label>
          <div className="actions"><button type="button" onClick={close}>Cancel</button><button type="submit" className="primary">{saving ? "Saving…" : "Save memory"}</button></div>
        </fieldset>
      </form>
    </section>}
    {deleting && <section className="panel confirm">
      <h2>Delete "{deleting.title}"?</h2><p>This permanently removes the memory.</p>
      <div className="actions"><button disabled={saving} onClick={() => setDeleting(null)}>Cancel</button><button className="danger" disabled={saving} onClick={remove}>Delete</button></div>
    </section>}
    <section className="panel">
      <div className="section-head"><h2>Saved memories</h2><button disabled={loading} onClick={() => setAttempt(a => a + 1)}>Refresh</button></div>
      <form onSubmit={event => { event.preventDefault(); setError(""); setSearch({...filter}); setPage(0); }}>
        <fieldset>
          <label className="field">Search content<input value={filter.query} maxLength={200} onChange={event => setFilter({...filter, query: event.target.value})} placeholder="Search memories"/></label>
          <div className="form-grid">
            <label className="field">Category<input maxLength={64} value={filter.category} onChange={event => setFilter({...filter, category: event.target.value})}/></label>
            <label className="field">Tag<input maxLength={32} value={filter.tag} onChange={event => setFilter({...filter, tag: event.target.value})}/></label>
          </div>
          <div className="actions"><button type="button" onClick={() => {setFilter(emptySearch); setSearch(emptySearch); setPage(0);}}>Clear</button><button type="submit">Search</button></div>
        </fieldset>
      </form>
      {loading ? <p className="empty" role="status">Loading memories…</p> : items.length === 0 ? <p className="empty">No memories found.</p> : <>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Memory</th><th>Category & tags</th><th>Access</th><th>Actions</th></tr></thead>
            <tbody>{items.map(memory => <tr key={memory.id}>
              <td><strong className="task-name">{memory.title}</strong><p className="schedule memory-content">{memory.content}</p>
                {memory.expires_at && <span className="schedule">Expires: {new Date(memory.expires_at * 1000).toLocaleString()}</span>}</td>
              <td>{memory.category || "—"}{memory.tags.length > 0 && <span className="schedule">{memory.tags.join(", ")}</span>}</td>
              <td>{memory.mcp_enabled ? "Shared" : "Private"}<span className="schedule">{memory.origin === "mcp" ? "MCP-created" : "Human-created"}</span></td>
              <td><div className="row-actions"><button onClick={() => begin(memory)}>Edit</button><button className="text-danger" onClick={() => {close(); setDeleting(memory);}}>Delete</button></div></td>
            </tr>)}</tbody>
          </table>
        </div>
      </>}
      {(page > 0 || items.length === PAGE_SIZE) && <div className="pagination">
        <button disabled={page === 0 || loading} onClick={() => setPage(p => p - 1)}>Previous</button><span>Page {page + 1}</span>
        <button disabled={loading || items.length < PAGE_SIZE || page * PAGE_SIZE >= 980} onClick={() => setPage(p => p + 1)}>Next</button>
      </div>}
    </section>
    {improveContent !== null && <ImproveDialog source={improveContent} task={false} onApply={value => {setDraft(current => current ? {...current, content: value} : null); setImproveContent(null);}} onClose={() => setImproveContent(null)} />}
  </>;
}
