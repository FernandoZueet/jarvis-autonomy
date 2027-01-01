import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { SortHeader, useSorting, compareValues } from "../components/Sorting";
import { FilterPanel } from "../components/FilterPanel";
import { Modal, ModalFooter } from "../components/Modal";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { PromptTemplateField } from "../editor/PromptTemplateField";
import { api, errorMessage } from "../api";
import { dateLabel } from "../tasks/types";
import type { Prompt, PromptRevision, PromptSummary } from "./types";

const url = (slug: string) => "prompts/" + encodeURIComponent(slug);
type Draft = Pick<Prompt, "slug" | "name" | "description" | "template" | "mcp_enabled"> & {revision?: number};
const blank = (): Draft => ({slug: "", name: "", description: "", template: "", mcp_enabled: false});

export function PromptsPage() {
  const pt = useLanguage() === "pt-BR";
  const [items, setItems] = useState<PromptSummary[]>([]);
  const [page, setPage] = useState(0);
  const sorting = useSorting<"name" | "revision" | "mcp_enabled">("name", "asc", () => setPage(0));
  const [draft, setDraft] = useState<Draft | null>(null);
  const [query, setQuery] = useState("");
  const [sharing, setSharing] = useState("all");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [history, setHistory] = useState<PromptRevision[] | null>(null);
  const [historyOrder, setHistoryOrder] = useState("desc");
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
    const {slug, name, description, template, mcp_enabled, revision} = next;
    setDraft({slug, name, description, template, mcp_enabled, revision}); setHistory(null); setDeleting(null); setError(""); setNotice("");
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
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    if (!draft.template.trim()) { setError(pt ? "Informe um modelo de prompt." : "Enter a prompt template."); return; }
    if (Array.from(draft.template).length > 15000) { setError(pt ? "O modelo não pode ultrapassar 15.000 caracteres." : "Prompt template must not exceed 15000 characters."); return; }
    const {slug, revision, ...body} = draft;
    void action(async () => {
      const result = await api<Prompt>(revision ? url(slug) : "prompts", {
        method: revision ? "PUT" : "POST",
        body: JSON.stringify({...body, ...(revision ? {revision} : {slug})}),
      });
      open(result); setNotice(pt ? "Prompt salvo." : "Prompt saved."); setRefresh(n => n + 1);
    });
  }

  const visible = items.filter(item => (item.name + " " + item.slug + " " + item.description).toLowerCase().includes(query.toLowerCase()) && (sharing === "all" || item.mcp_enabled === (sharing === "shared")));
  const pageSize = 20;
  const totalPages = Math.max(1, Math.ceil(visible.length / pageSize));
  const currentPage = Math.min(page, totalPages - 1);
  const sorted = [...visible].sort((a,b) => compareValues(a[sorting.field], b[sorting.field], sorting.direction) || a.slug.localeCompare(b.slug));
  return <>
    <div className="page-heading"><div><h1>Prompts</h1><p className="muted">{pt ? "Modelos Jinja reutilizáveis para tarefas e assistentes." : "Reusable Jinja templates for tasks and assistants."}</p></div>
    </div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    {draft && <Modal title={draft.revision ? (pt ? "Editar prompt" : "Edit prompt") : (pt ? "Novo prompt" : "New prompt")} onClose={() => setDraft(null)}>
      {draft.revision && <p className="muted">{pt ? "Revisão" : "Revision"} {draft.revision}</p>}
      {error && <p className="error-banner" role="alert">{error}</p>}
      <form onSubmit={save} id="prompt-editor-form">
        <fieldset disabled={busy}>
          <div className="form-grid">
            <label className="field">{pt ? "Nome" : "Name"}<input required maxLength={120} value={draft.name} onChange={e => field("name", e.target.value)} placeholder={pt ? "Resumo da manhã" : "Morning briefing"}/></label>
            <label className="field">Slug<input required readOnly={!!draft.revision} pattern="[a-z][a-z0-9_]{0,99}" maxLength={100} value={draft.slug} onChange={e => field("slug", e.target.value)} placeholder="morning_briefing"/><small>{pt ? "Identificador fixo. Use letras minúsculas, números e sublinhados." : "Stable identifier. Lowercase letters, numbers and underscores."}</small></label>
          </div>
          <label className="field">{pt ? "Descrição" : "Description"}<input maxLength={500} value={draft.description} onChange={e => field("description", e.target.value)} placeholder={pt ? "Resuma as condições da manhã" : "Summarize the morning conditions"}/></label>
          <PromptTemplateField label={pt ? "Modelo do prompt" : "Prompt template"} disabled={busy} value={draft.template} onChange={value => field("template", value)} placeholder={pt ? "Hoje é {{ now() }}. Temperatura externa: {{ states('sensor.outdoor_temperature') }}." : "Today is {{ now() }}. Outdoor temperature: {{ states('sensor.outdoor_temperature') }}."} />
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={draft.mcp_enabled} onChange={e => field("mcp_enabled", e.target.checked)}/>{pt ? "Compartilhar este prompt com MCP" : "Share this prompt with MCP"}</label>
          <ModalFooter>
            <button type="button" disabled={busy} onClick={() => setDraft(null)}>{pt ? "Fechar" : "Close"}</button>
            {draft.revision && <button type="button" disabled={busy} onClick={() => void action(async () => setHistory(await api<PromptRevision[]>(url(draft.slug) + "/revisions")))}>{pt ? "Histórico de revisões" : "Revision history"}</button>}
            <button className="primary" type="submit" form="prompt-editor-form" disabled={busy}>{pt ? "Salvar prompt" : "Save prompt"}</button>
          </ModalFooter>
        </fieldset>
      </form>
      {history && <div className="revision-section"><h3>{pt ? "Histórico de revisões" : "Revision history"}</h3><p className="muted">{pt ? "Restaure o conteúdo no editor e salve como uma nova revisão." : "Restore content into the editor, then save as a new revision."}</p><label className="sort-select">{pt ? "Ordenar revisões" : "Sort revisions"}<select value={historyOrder} onChange={e => setHistoryOrder(e.target.value)}><option value="desc">{pt ? "Mais recentes" : "Newest"}</option><option value="asc">{pt ? "Mais antigas" : "Oldest"}</option></select></label>
        {[...history].sort((a,b) => historyOrder === "asc" ? a.revision - b.revision : b.revision - a.revision).map(item => <div className="mcp-tool" key={item.revision}><div><strong>{pt ? "Revisão" : "Revision"} {item.revision}</strong><p className="muted">{dateLabel(item.created_at)}</p></div>
          <button disabled={busy || item.revision === draft.revision} onClick={() => {setDraft({...draft, name:item.name, description:item.description, template:item.template}); setNotice(pt ? "Revisão carregada no editor. Salve para restaurar." : "Revision loaded into editor. Save to restore.");}}>{pt ? "Restaurar" : "Restore"}</button></div>)}</div>}
    </Modal>}
    {deleting && <Modal title={pt ? `Excluir ${deleting.name}?` : `Delete ${deleting.name}?`} onClose={() => setDeleting(null)}><p>{pt ? "Exclui este prompt e suas revisões. Prompts usados por tarefas não podem ser excluídos." : "Delete this prompt and its revisions. Prompts used by tasks cannot be deleted."}</p><ModalFooter><button disabled={busy} onClick={() => setDeleting(null)}>{pt ? "Cancelar" : "Cancel"}</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
      await api<void>(url(deleting.slug), {method: "DELETE"}); setDeleting(null); setNotice(pt ? "Prompt excluído." : "Prompt deleted."); setRefresh(n => n + 1);
    })}>{pt ? "Excluir prompt" : "Delete prompt"}</button></ModalFooter></Modal>}
    <section className="panel">
      <div className="section-head"><h2>{pt ? "Prompts salvos" : "Saved prompts"}</h2><div className="list-actions"><button disabled={busy || loading || !items.length} onClick={() => void action(async () => {
        const prompts = await Promise.all(items.map(item => api<Prompt>(url(item.slug))));
        const objectUrl = URL.createObjectURL(new Blob([JSON.stringify({version: 1, prompts}, null, 2)], {type: "application/json"}));
        const link = document.createElement("a"); link.href = objectUrl; link.download = "jarvis-prompts.json"; link.click();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        setNotice(pt ? "Prompts exportados." : "Prompts exported.");
      })} aria-label={pt ? "Exportar todos os prompts" : "Export all prompts"} title={pt ? "Exportar todos os prompts" : "Export all prompts"}><ActionIcon name="export" /></button><button className="primary" disabled={busy || !!draft} onClick={() => open(blank())}><ActionIcon name="add" /> {pt ? "Novo" : "New"}</button><button disabled={busy || loading} onClick={() => setRefresh(n => n + 1)} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div></div>
      <FilterPanel><div className="form-grid"><label className="field">{pt ? "Buscar" : "Search"}<input value={query} onChange={e => {setPage(0); setQuery(e.target.value);}} placeholder={pt ? "Buscar nome ou slug" : "Search name or slug"}/></label><label className="field">{pt ? "Compartilhamento MCP" : "MCP sharing"}<select value={sharing} onChange={e => {setPage(0); setSharing(e.target.value);}}><option value="all">{pt ? "Todos" : "All"}</option><option value="shared">{pt ? "Compartilhado" : "Shared"}</option><option value="private">{pt ? "Privado" : "Private"}</option></select></label></div></FilterPanel>
      {loading ? <p className="empty">{pt ? "Carregando prompts…" : "Loading prompts…"}</p> : !visible.length ? <p className="empty">{items.length ? (pt ? "Nenhum prompt encontrado." : "No matching prompts.") : (pt ? "Nenhum prompt salvo." : "No saved prompts yet.")}</p> :
        <div className="table-wrap"><table><thead><tr><SortHeader field="name" label={pt ? "Nome / slug" : "Name / slug"} sorting={sorting}/><SortHeader field="revision" label={pt ? "Revisão" : "Revision"} sorting={sorting}/><SortHeader field="mcp_enabled" label="MCP" sorting={sorting}/><th>{pt ? "Ações" : "Actions"}</th></tr></thead><tbody>
          {sorted.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(item => <tr key={item.slug}><td><strong>{item.name}</strong><span className="schedule">{item.slug}</span>{item.description && <p className="muted">{item.description}</p>}</td><td>{item.revision}</td><td>{item.mcp_enabled ? (pt ? "Compartilhado" : "Shared") : (pt ? "Privado" : "Private")}</td><td><div className="row-actions">
            <button disabled={busy || !!draft} onClick={() => void action(async () => open(await api<Prompt>(url(item.slug))))} title={pt ? "Editar" : "Edit"} aria-label={pt ? "Editar" : "Edit"}><ActionIcon name="edit" /></button>
            <button disabled={busy || !!draft} className="text-danger" onClick={() => setDeleting(item)} title={pt ? "Excluir" : "Delete"} aria-label={pt ? "Excluir" : "Delete"}><ActionIcon name="delete" /></button>
          </div></td></tr>)}</tbody></table></div>}
      {visible.length > pageSize && <div className="pagination"><button disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>{pt ? "Anterior" : "Previous"}</button><span>{pt ? "Página" : "Page"} {currentPage + 1} / {totalPages}</span><button disabled={currentPage + 1 >= totalPages} onClick={() => setPage(currentPage + 1)}>{pt ? "Próxima" : "Next"}</button></div>}
    </section>
  </>;
}
