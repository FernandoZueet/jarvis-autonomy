import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { SortHeader, useSorting } from "../components/Sorting";
import { FilterPanel } from "../components/FilterPanel";
import { Modal, ModalFooter } from "../components/Modal";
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
  const pt = useLanguage() === "pt-BR";
  const defaults = useDefaults();
  const [items, setItems] = useState<Memory[]>([]);
  const [filter, setFilter] = useState<Search>(emptySearch);
  const [search, setSearch] = useState<Search>(emptySearch);
  const [page, setPage] = useState(0);
  const sorting = useSorting<"title" | "category" | "mcp_enabled">("title", "asc", () => setPage(0));
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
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
    const params = new URLSearchParams({...search, limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE), sort_by: sorting.field, direction: sorting.direction});
    api<Memory[]>("memory?" + params, {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setItems(data); })
      .catch(err => { if (!controller.signal.aborted) { setItems([]); setError(errorMessage(err)); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, search, page, sorting.field, sorting.direction]);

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
        throw new Error(pt ? "A expiração deve estar no futuro." : "Expiration must be in the future.");
      }
      const body = {
        title: draft.title, content: draft.content, category: draft.category,
        tags: draft.tags.split(",").map(tag => tag.trim()).filter(Boolean),
        expires_at: expires, mcp_enabled: draft.shared,
        ...(editing ? {revision: editing.revision} : {}),
      };
      await api<Memory>("memory" + (editing ? "/" + editing.id : ""),
        {method: editing ? "PUT" : "POST", body: JSON.stringify(body)});
      setNotice(editing ? (pt ? "Memória atualizada." : "Memory updated.") : (pt ? "Memória salva." : "Memory saved."));
      close(); setPage(0); setAttempt(a => a + 1);
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  async function remove() {
    if (!deleting) return;
    setSaving(true); setError(""); setNotice("");
    try {
      await api<void>("memory/" + deleting.id, {method: "DELETE"});
      setDeleting(null); setNotice(pt ? "Memória excluída." : "Memory deleted."); setPage(0); setAttempt(a => a + 1);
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
      setNotice(pt ? "Memórias exportadas." : "Memories exported.");
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  async function importMemories(file: File | undefined) {
    if (!file) return;
    setSaving(true); setError(""); setNotice("");
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error(pt ? "O arquivo ultrapassa 8 MiB." : "File exceeds 8 MiB.");
      const archive: unknown = JSON.parse(await file.text());
      const result = await api<{imported: number; skipped: number}>("memory/import", {method: "POST", body: JSON.stringify(archive)});
      setNotice(pt ? `Importadas: ${result.imported}; ignoradas por duplicidade ou expiração: ${result.skipped}. Memórias importadas são privadas.` : `Imported ${result.imported}; skipped ${result.skipped} duplicates or expired memories. Imported memories are private.`);
      setPage(0); setAttempt(a => a + 1);
    } catch (err) { setError(errorMessage(err)); }
    finally { setSaving(false); }
  }

  return <>
    <div className="page-heading">
      <div><h1>{pt ? "Memórias" : "Memory"}</h1><p className="muted">{pt ? "Guarde informações para uso futuro por você e seus assistentes de IA." : "Store information for future use by you and your AI assistants."}</p></div>

    </div>
    {error && <div className="error-banner" role="alert"><span>{error}</span><button onClick={() => setError("")}>{pt ? "Dispensar" : "Dismiss"}</button></div>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {importOpen && <Modal title={pt ? "Importar memórias" : "Import memories"} onClose={() => setImportOpen(false)}>
      <p>{pt ? "Escolha um arquivo JSON. Memórias existentes são preservadas; duplicadas e expiradas são ignoradas. As memórias importadas são privadas." : "Choose a JSON archive. Existing memories are preserved; duplicates and expired records are skipped. Imported memories are private."}</p>
      <label className="field">{pt ? "Arquivo JSON" : "JSON file"}<input type="file" accept="application/json,.json" disabled={saving} onChange={e => setImportFile(e.target.files?.[0] ?? null)} /></label>
      <ModalFooter><button type="button" disabled={saving} onClick={() => setImportOpen(false)}>{pt ? "Cancelar" : "Cancel"}</button><button className="primary" disabled={saving || !importFile} onClick={() => {const file = importFile; setImportOpen(false); void importMemories(file ?? undefined);}}>{pt ? "Importar" : "Import"}</button></ModalFooter>
    </Modal>}
    {draft && <Modal title={editing ? (pt ? "Editar memória" : "Edit memory") : (pt ? "Nova memória" : "New memory")} onClose={close}>
      {error && <p className="error-banner" role="alert">{error}</p>}
      <form onSubmit={save} id="memory-editor-form">
        <fieldset disabled={saving}>
          <label className="field">{pt ? "Título" : "Title"}<input required maxLength={120} value={draft.title} onChange={event => setDraft({...draft, title: event.target.value})}/></label>
          <div className="field"><div className="template-field-heading"><label htmlFor="memory-content">{pt ? "Conteúdo" : "Content"}</label>{defaults?.ai_task_entity && <button type="button" className="ai-button" onClick={() => setImproveContent(draft.content)}><ActionIcon name="ai" />{pt ? "Melhorar com IA" : "Improve with AI"}</button>}</div><textarea id="memory-content" required rows={7} maxLength={4000} value={draft.content} onChange={event => setDraft({...draft, content: event.target.value})}/><small>{pt ? "Até 4.000 caracteres e 4 KiB. O conteúdo é armazenado como texto simples." : "Up to 4,000 characters and 4 KiB. Content is stored as plain text."}</small></div>
          <div className="form-grid">
            <label className="field">{pt ? "Categoria" : "Category"}<input maxLength={64} value={draft.category} onChange={event => setDraft({...draft, category: event.target.value})} placeholder={pt ? "Ex.: preferências" : "e.g. preferences"}/></label>
            <label className="field">{pt ? "Etiquetas" : "Tags"}<input title={pt ? "Separe até 10 etiquetas com vírgulas" : "Separate up to 10 tags with commas"} maxLength={400} value={draft.tags} onChange={event => setDraft({...draft, tags: event.target.value})} placeholder="home, routine"/></label>
          </div>
          <label className="field">{pt ? "Expiração (opcional)" : "Expiration (optional)"}<input type="datetime-local" value={draft.expiry} onChange={event => setDraft({...draft, expiry: event.target.value})}/><small>{pt ? "Memórias expiradas deixam de ficar disponíveis." : "Expired memories are no longer available."}</small></label>
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={draft.shared} onChange={event => setDraft({...draft, shared: event.target.checked})}/>{pt ? "Compartilhar com ferramentas MCP" : "Share with MCP tools"}</label>
          <ModalFooter><button type="button" disabled={saving} onClick={close}>{pt ? "Cancelar" : "Cancel"}</button><button type="submit" form="memory-editor-form" disabled={saving} className="primary">{saving ? (pt ? "Salvando…" : "Saving…") : (pt ? "Salvar memória" : "Save memory")}</button></ModalFooter>
        </fieldset>
      </form>
    </Modal>}
    {deleting && <Modal title={pt ? `Excluir "${deleting.title}"?` : `Delete "${deleting.title}"?`} onClose={() => setDeleting(null)}><p>{pt ? "Esta ação exclui permanentemente a memória." : "This permanently removes the memory."}</p>
      <ModalFooter><button disabled={saving} onClick={() => setDeleting(null)}>{pt ? "Cancelar" : "Cancel"}</button><button className="danger" disabled={saving} onClick={remove}>{pt ? "Excluir" : "Delete"}</button></ModalFooter>
    </Modal>}
    <section className="panel">
      <div className="section-head"><h2>{pt ? "Memórias salvas" : "Saved memories"}</h2><div className="list-actions"><button disabled={saving} onClick={() => void exportMemories()} aria-label={pt ? "Exportar memórias" : "Export memories"} title={pt ? "Exportar memórias" : "Export memories"}><ActionIcon name="export" /></button><button disabled={saving} onClick={() => {setImportFile(null); setImportOpen(true);}} aria-label={pt ? "Importar memórias" : "Import memories"} title={pt ? "Importar memórias" : "Import memories"}><ActionIcon name="import" /></button><button className="primary" onClick={() => begin()}><ActionIcon name="add" /> {pt ? "Novo" : "New"}</button><button disabled={loading} onClick={() => setAttempt(a => a + 1)} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div></div>
      <FilterPanel><form onSubmit={event => { event.preventDefault(); setError(""); setSearch({...filter}); setPage(0); }}>
        <fieldset>
          <label className="field">{pt ? "Buscar conteúdo" : "Search content"}<input value={filter.query} maxLength={200} onChange={event => setFilter({...filter, query: event.target.value})} placeholder={pt ? "Buscar memórias" : "Search memories"}/></label>
          <div className="form-grid">
            <label className="field">{pt ? "Categoria" : "Category"}<input maxLength={64} value={filter.category} onChange={event => setFilter({...filter, category: event.target.value})}/></label>
            <label className="field">Tag<input maxLength={32} value={filter.tag} onChange={event => setFilter({...filter, tag: event.target.value})}/></label>
          </div>
          <div className="actions"><button type="button" onClick={() => {setFilter(emptySearch); setSearch(emptySearch); setPage(0);}}>{pt ? "Limpar" : "Clear"}</button><button type="submit">{pt ? "Buscar" : "Search"}</button></div>
        </fieldset>
      </form>
      </FilterPanel>
      {loading ? <p className="empty" role="status">{pt ? "Carregando memórias…" : "Loading memories…"}</p> : items.length === 0 ? <p className="empty">{pt ? "Nenhuma memória encontrada." : "No memories found."}</p> : <>
        <div className="table-wrap">
          <table>
            <thead><tr><SortHeader field="title" label={pt ? "Memórias" : "Memory"} sorting={sorting}/><SortHeader field="category" label={pt ? "Categoria e tags" : "Category & tags"} sorting={sorting}/><SortHeader field="mcp_enabled" label={pt ? "Acesso" : "Access"} sorting={sorting}/><th>{pt ? "Ações" : "Actions"}</th></tr></thead>
            <tbody>{items.map(memory => <tr key={memory.id}>
              <td><strong className="task-name">{memory.title}</strong><p className="schedule memory-content">{memory.content}</p>
                {memory.expires_at && <span className="schedule">{pt ? "Expira em" : "Expires"}: {new Date(memory.expires_at * 1000).toLocaleString()}</span>}</td>
              <td>{memory.category || "—"}{memory.tags.length > 0 && <span className="schedule">{memory.tags.join(", ")}</span>}</td>
              <td>{memory.mcp_enabled ? (pt ? "Compartilhada" : "Shared") : (pt ? "Privada" : "Private")}<span className="schedule">{memory.origin === "mcp" ? (pt ? "Criada pelo MCP" : "MCP-created") : (pt ? "Criada por pessoa" : "Human-created")}</span></td>
              <td><div className="row-actions"><button onClick={() => begin(memory)} title={pt ? "Editar" : "Edit"} aria-label={pt ? "Editar" : "Edit"}><ActionIcon name="edit" /></button><button className="text-danger" onClick={() => {close(); setDeleting(memory);}} title={pt ? "Excluir" : "Delete"} aria-label={pt ? "Excluir" : "Delete"}><ActionIcon name="delete" /></button></div></td>
            </tr>)}</tbody>
          </table>
        </div>
      </>}
      {(page > 0 || items.length === PAGE_SIZE) && <div className="pagination">
        <button disabled={page === 0 || loading} onClick={() => setPage(p => p - 1)}>{pt ? "Anterior" : "Previous"}</button><span>{pt ? "Página" : "Page"} {page + 1}</span>
        <button disabled={loading || items.length < PAGE_SIZE || page * PAGE_SIZE >= 980} onClick={() => setPage(p => p + 1)}>{pt ? "Próxima" : "Next"}</button>
      </div>}
    </section>
    {improveContent !== null && <ImproveDialog source={improveContent} task={false} onApply={value => {setDraft(current => current ? {...current, content: value} : null); setImproveContent(null);}} onClose={() => setImproveContent(null)} />}
  </>;
}
