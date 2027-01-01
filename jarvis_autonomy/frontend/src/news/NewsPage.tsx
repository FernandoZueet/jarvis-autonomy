import { useLanguage } from "../i18n/Language";
import { ActionIcon } from "../components/ActionIcon";
import { SortHeader, useSorting, compareValues } from "../components/Sorting";
import { FilterPanel } from "../components/FilterPanel";
import { Modal, ModalFooter } from "../components/Modal";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { api, errorMessage } from "../api";
import { dateLabel } from "../tasks/types";

type FeedInput = {
  name: string; url: string; interval_minutes: number; retention_days: number;
  enabled: boolean; mcp_enabled: boolean; daily_cleanup: boolean; daily_cleanup_timezone: string | null;
};
type Feed = FeedInput & {
  id: string; last_polled_at: number | null; next_poll_at: number | null;
  last_error: string | null; created_at: number; updated_at: number;
};
type Article = {
  id: string; feed_id: string; feed_name: string; title: string; link: string | null;
  summary: string; published_at: number | null; discovered_at: number;
  read: boolean; favorite: boolean;
};
type Draft = FeedInput & { id?: string };
const emptyDraft = (): Draft => ({
  name: "", url: "", interval_minutes: 360, retention_days: 1,
  enabled: true, mcp_enabled: true, daily_cleanup: false, daily_cleanup_timezone: null,
});
const feedPath = (id: string) => "news/feeds/" + encodeURIComponent(id);
const articlePath = (id: string) => "news/articles/" + encodeURIComponent(id);
const PAGE_SIZE = 20;
function feedInput(item: FeedInput): FeedInput {
  return {name:item.name,url:item.url,interval_minutes:item.interval_minutes,
    retention_days:item.retention_days,enabled:item.enabled,mcp_enabled:item.mcp_enabled,
    daily_cleanup:item.daily_cleanup,daily_cleanup_timezone:item.daily_cleanup_timezone};
}

export function NewsPage() {
  const pt = useLanguage() === "pt-BR";
  const [feeds, setFeeds] = useState<Feed[]>([]);
  const [articles, setArticles] = useState<Article[]>([]);
  const [importing, setImporting] = useState(false);
  const [opml, setOpml] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<Feed | null>(null);
  const [deletingArticle, setDeletingArticle] = useState<Article | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedLoading, setFeedLoading] = useState(true);
  const [articleLoading, setArticleLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [feedQuery, setFeedQuery] = useState("");
  const [feedStatus, setFeedStatus] = useState("all");
  const [filterFeed, setFilterFeed] = useState("");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [unread, setUnread] = useState(false);
  const [favorites, setFavorites] = useState(false);
  const [page, setPage] = useState(0);
  const feedSorting = useSorting<"name" | "enabled" | "next_poll_at">("name");
  const [refresh, setRefresh] = useState(0);
  const reload = () => setRefresh(n => n + 1);

  useEffect(() => {
    const controller = new AbortController();
    setFeedLoading(true);
    api<Feed[]>("news/feeds", {signal: controller.signal})
      .then(data => {if (!controller.signal.aborted) setFeeds(data);})
      .catch(err => {if (!controller.signal.aborted) setError(errorMessage(err));})
      .finally(() => {if (!controller.signal.aborted) setFeedLoading(false);});
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    setArticleLoading(true);
    const params = new URLSearchParams({query:search, unread:String(unread),favorites:String(favorites),
      limit:String(PAGE_SIZE),offset:String(page * PAGE_SIZE)});
    if (filterFeed) params.set("feed_id", filterFeed);
    api<Article[]>("news/articles?" + params, {signal:controller.signal})
      .then(data => {if (!controller.signal.aborted) setArticles(data);})
      .catch(err => {if (!controller.signal.aborted) setError(errorMessage(err));})
      .finally(() => {if (!controller.signal.aborted) setArticleLoading(false);});
    return () => controller.abort();
  }, [refresh, filterFeed, search, unread, favorites, page]);

  function field<K extends keyof FeedInput>(key: K, value: FeedInput[K]) {
    setDraft(current => current ? {...current, [key]: value} : null);
  }

  async function action(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try { await work(); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft) return;
    void action(async () => {
      await api<Feed>(draft.id ? feedPath(draft.id) : "news/feeds", {
        method:draft.id ? "PUT" : "POST", body:JSON.stringify(feedInput(draft)),
      });
      setDraft(null); setNotice(pt ? "Feed salvo. Feeds ativos são coletados automaticamente." : "Feed saved. Enabled feeds are fetched automatically.");
      reload();
    });
  }

  function setFlag(item: Article, flag: "read" | "favorite") {
    void action(async () => {
      const updated = await api<Article>(articlePath(item.id), {method:"PATCH", body:JSON.stringify({[flag]:!item[flag]})});
      setArticles(current => current.map(article => article.id === updated.id ? updated : article));
      reload();
    });
  }

  return <>
    <div className="page-heading"><div><h1>{pt ? "Notícias" : "News"}</h1><p className="muted">{pt ? "Colete artigos de feeds públicos RSS e Atom." : "Collect articles from public RSS and Atom feeds."}</p></div>
    </div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}

    {draft && <Modal title={draft.id ? (pt ? "Editar feed" : "Edit feed") : (pt ? "Novo feed" : "New feed")} onClose={() => setDraft(null)}>
      {error && <p className="error-banner" role="alert">{error}</p>}
      <form onSubmit={save} id="feed-editor-form">
        <fieldset disabled={busy}>
          <label className="field">{pt ? "Nome" : "Name"}<input required maxLength={120} value={draft.name} onChange={e => field("name",e.target.value)} placeholder={pt ? "Notícias de tecnologia" : "Technology news"}/></label>
          <label className="field">{pt ? "URL pública RSS ou Atom" : "Public RSS or Atom URL"}<input type="url" required maxLength={2048} value={draft.url} onChange={e => field("url", e.target.value)} placeholder="https://example.com/rss.xml"/><small>{pt ? "Use um feed público HTTP(S) direto, sem credenciais ou redirecionamentos. Alterar a URL de um feed existente remove os artigos salvos." : "Use a direct public HTTP(S) feed, without credentials or redirects. Changing the URL of an existing feed removes its saved articles."}</small></label>
          <div className="form-grid">
            <label className="field">{pt ? "Intervalo de atualização (minutos)" : "Refresh interval (minutes)"}<input type="number" min={5} max={1440} required value={draft.interval_minutes} onChange={e => field("interval_minutes", Number(e.target.value))}/></label>
            <label className="field">{pt ? "Retenção (dias)" : "Retention (days)"}<input type="number" min={1} max={90} required value={draft.retention_days} onChange={e => field("retention_days", Number(e.target.value))}/></label>
          </div>
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={draft.enabled} onChange={e => field("enabled",e.target.checked)}/>{pt ? "Ativar coleta agendada" : "Enable scheduled polling"}</label>
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={draft.mcp_enabled} onChange={e => field("mcp_enabled",e.target.checked)}/>{pt ? "Compartilhar artigos deste feed com MCP" : "Share articles from this feed with MCP"}</label>
          <ModalFooter><button type="button" disabled={busy} onClick={() => setDraft(null)}>{pt ? "Cancelar" : "Cancel"}</button><button type="submit" form="feed-editor-form" disabled={busy} className="primary">{pt ? "Salvar feed" : "Save feed"}</button></ModalFooter>
        </fieldset>
      </form>
    </Modal>}
    {deleting && <Modal title={pt ? `Excluir ${deleting.name}?` : `Delete ${deleting.name}?`} onClose={() => setDeleting(null)}><p>{pt ? "O feed e todos os artigos e favoritos coletados serão excluídos." : "The feed and all its collected articles and favorites will be deleted."}</p>
      <ModalFooter><button disabled={busy} onClick={() => setDeleting(null)}>{pt ? "Cancelar" : "Cancel"}</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
        await api<void>(feedPath(deleting.id),{method:"DELETE"});
        if (filterFeed === deleting.id) setFilterFeed("");
        setDeleting(null); setPage(0); setNotice(pt ? "Feed excluído." : "Feed deleted."); reload();
      })}>{pt ? "Excluir feed" : "Delete feed"}</button></ModalFooter>
    </Modal>}
    <section className="panel">
      <div className="section-head"><h2>{pt ? "Feeds" : "Feeds"}</h2><div className="list-actions"><button className="primary" disabled={busy || !!draft} onClick={() => {setDraft(emptyDraft()); setDeleting(null);}}><ActionIcon name="add" /> {pt ? "Novo" : "New"}</button><button disabled={busy} onClick={() => {setImporting(value => !value);setOpml("");}} aria-label={pt ? "Importar OPML" : "Import OPML"} title={pt ? "Importar OPML" : "Import OPML"}><ActionIcon name="import" /></button>
        <button disabled={busy || !feeds.length} onClick={() => void action(async () => {
          const data = await api<{opml:string}>("news/export");
          const link = document.createElement("a");
          const objectUrl = URL.createObjectURL(new Blob([data.opml], {type:"text/x-opml"}));
          link.href = objectUrl; link.download = "jarvis-feeds.opml"; link.click();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        })} aria-label={pt ? "Exportar OPML" : "Export OPML"} title={pt ? "Exportar OPML" : "Export OPML"}><ActionIcon name="export" /></button><button disabled={busy || feedLoading} onClick={reload} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div></div>
      {importing && <form onSubmit={event => {event.preventDefault();void action(async () => {
        const result = await api<{imported:number;skipped:number}>("news/import",{method:"POST",body:JSON.stringify({opml})});
        setImporting(false);setOpml("");setNotice(pt ? `Importados: ${result.imported}; ignorados: ${result.skipped}. Feeds importados são desativados e privados.` : `Imported ${result.imported}; skipped ${result.skipped}. Imported feeds are disabled and private.`);reload();
      });}}>
        <label className="field">{pt ? "Arquivo OPML" : "OPML file"}<input type="file" accept=".opml,.xml,text/xml,application/xml" disabled={busy} onChange={e => {
          const file = e.target.files?.[0];
          if (file) {
            if (file.size > 24576) {setError(pt ? "O OPML ultrapassa o limite de 24 KiB." : "OPML exceeds the 24 KiB limit.");return;}
            void file.text().then(setOpml).catch(err => setError(errorMessage(err)));
          }
        }}/></label>
        <label className="field">{pt ? "Ou cole o OPML" : "Or paste OPML"}<textarea rows={5} maxLength={24576} value={opml} onChange={e => setOpml(e.target.value)} required disabled={busy}/><small>{pt ? "Importa apenas URLs públicas. Novos feeds importados ficam desativados e privados." : "Imports only public feed URLs. New feeds are always disabled and private."}</small></label>
        <div className="actions"><button type="submit" className="primary" disabled={busy || !opml.trim()}>{pt ? "Importar feeds" : "Import feeds"}</button></div>
      </form>}
      <FilterPanel><div className="form-grid"><label className="field">{pt ? "Buscar feeds" : "Search feeds"}<input value={feedQuery} onChange={e => setFeedQuery(e.target.value)} placeholder={pt ? "Nome ou URL" : "Name or URL"} /></label><label className="field">{pt ? "Estado" : "Status"}<select value={feedStatus} onChange={e => setFeedStatus(e.target.value)}><option value="all">{pt ? "Todos" : "All"}</option><option value="enabled">{pt ? "Ativado" : "Enabled"}</option><option value="disabled">{pt ? "Desativado" : "Disabled"}</option></select></label></div></FilterPanel>
      {feedLoading ? <p className="empty">{pt ? "Carregando feeds…" : "Loading feeds…"}</p> : !feeds.length ? <p className="empty">{pt ? "Nenhum feed cadastrado." : "No feeds registered."}</p> :
      <div className="table-wrap"><table><thead><tr><SortHeader field="name" label="Feed" sorting={feedSorting}/><SortHeader field="enabled" label={pt ? "Estado" : "Status"} sorting={feedSorting}/><SortHeader field="next_poll_at" label={pt ? "Próxima coleta" : "Next poll"} sorting={feedSorting}/><th>{pt ? "Ações" : "Actions"}</th></tr></thead><tbody>
        {feeds.filter(feed => (feed.name + " " + feed.url).toLowerCase().includes(feedQuery.toLowerCase()) && (feedStatus === "all" || feed.enabled === (feedStatus === "enabled"))).sort((a,b) => compareValues(a[feedSorting.field],b[feedSorting.field],feedSorting.direction) || a.id.localeCompare(b.id)).map(feed => <tr key={feed.id}>
          <td><strong>{feed.name}</strong><span className="schedule" style={{overflowWrap:"anywhere"}}>{feed.url}</span><p className="muted">{feed.interval_minutes} min · {feed.retention_days} {pt ? "dias de retenção" : "day retention"}{feed.daily_cleanup ? (pt ? " · Limpeza diária" : " · Daily cleanup") : ""} · MCP {feed.mcp_enabled ? (pt ? "compartilhado" : "shared") : (pt ? "privado" : "private")}</p></td>
          <td><button type="button" role="switch" className={`switch ${feed.enabled ? "on" : ""}`} aria-checked={feed.enabled} aria-label={`${pt ? "Ativar feed" : "Enable feed"}: ${feed.name}`} disabled={busy || !!draft} onClick={() => void action(async () => { await api<Feed>(feedPath(feed.id), {method:"PUT", body:JSON.stringify({...feedInput(feed), enabled:!feed.enabled})}); reload(); })}><span className="switch-track" aria-hidden="true" /></button><span className="schedule">{pt ? "Última coleta" : "Last poll"}: {dateLabel(feed.last_polled_at)}</span>{feed.last_error && <p className="muted" role="status">{feed.last_error}</p>}</td>
          <td>{dateLabel(feed.next_poll_at)}</td>
          <td><div className="row-actions">
            <button disabled={busy || !feed.enabled} onClick={() => void action(async () => {
              await api<Feed>(feedPath(feed.id)+"/refresh",{method:"POST"}); setNotice(pt ? "Coleta agendada. Atualize em instantes para ver os artigos." : "Refresh queued. Reload in a moment to see collected articles."); reload();
            })} title={pt ? "Coletar agora" : "Poll now"} aria-label={pt ? "Coletar agora" : "Poll now"}><ActionIcon name="refresh" /></button>
            <button disabled={busy || !!draft} onClick={() => {setDraft({...feedInput(feed),id:feed.id});setDeleting(null);}} title={pt ? "Editar" : "Edit"} aria-label={pt ? "Editar" : "Edit"}><ActionIcon name="edit" /></button>
            <button disabled={busy || !!draft} className="text-danger" onClick={() => setDeleting(feed)} title={pt ? "Excluir" : "Delete"} aria-label={pt ? "Excluir" : "Delete"}><ActionIcon name="delete" /></button>
          </div></td>
        </tr>)}
      </tbody></table></div>}
    </section>
    <section className="panel">
      <div className="section-head"><h2>{pt ? "Artigos coletados" : "Collected articles"}</h2><button disabled={busy || articleLoading} onClick={reload} aria-label={pt ? "Atualizar" : "Refresh"} title={pt ? "Atualizar" : "Refresh"}><ActionIcon name="refresh" /></button></div>
      <FilterPanel><form onSubmit={event => {event.preventDefault();setPage(0);setSearch(query);}}>
        <div className="form-grid">
          <label className="field">{pt ? "Buscar artigos" : "Search articles"}<input value={query} maxLength={200} placeholder={pt ? "Título ou resumo" : "Title or summary"} onChange={e => setQuery(e.target.value)}/></label>
          <label className="field">{pt ? "Feed" : "Feed"}<select value={filterFeed} onChange={e => {setFilterFeed(e.target.value);setPage(0);}}>
            <option value="">{pt ? "Todos os feeds" : "All feeds"}</option>{feeds.map(feed => <option key={feed.id} value={feed.id}>{feed.name}</option>)}
          </select></label>
        </div>
        <div className="article-filter-toggles">
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={unread} onChange={e => {setUnread(e.target.checked);setPage(0);}}/><span>{pt ? "Somente não lidos" : "Unread only"}</span></label>
          <label className="prompt-check"><input type="checkbox" role="switch" className="toggle-input" checked={favorites} onChange={e => {setFavorites(e.target.checked);setPage(0);}}/><span>{pt ? "Somente favoritos" : "Favorites only"}</span></label>
        </div>
        <div className="actions"><button type="submit" disabled={articleLoading}>{pt ? "Buscar" : "Search"}</button></div>
      </form>
      </FilterPanel>
      {deletingArticle && <Modal title={pt ? `Excluir ${deletingArticle.title}?` : `Delete ${deletingArticle.title}?`} onClose={() => setDeletingArticle(null)}><p>{pt ? "O artigo salvo será removido, mesmo se for favorito." : "This removes the saved article, even if it is a favorite."}</p>
        <ModalFooter><button disabled={busy} onClick={() => setDeletingArticle(null)}>{pt ? "Cancelar" : "Cancel"}</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
          await api<void>(articlePath(deletingArticle.id), {method:"DELETE"});
          setDeletingArticle(null); setNotice(pt ? "Artigo excluído." : "Article deleted.");
          if (articles.length === 1 && page > 0) setPage(n => n - 1);
          reload();
        })}>{pt ? "Excluir artigo" : "Delete article"}</button></ModalFooter>
      </Modal>}
      {articleLoading ? <p className="empty">{pt ? "Carregando artigos…" : "Loading articles…"}</p> : !articles.length ? <p className="empty">{pt ? "Nenhum artigo encontrado." : "No matching articles."}</p> :
        articles.map(item => <section className="mcp-tool" key={item.id}>
          <div><h3>{item.title}</h3><p className="muted">{item.feed_name} · {dateLabel(item.published_at ?? item.discovered_at)} · {item.read ? (pt ? "Lido" : "Read") : (pt ? "Não lido" : "Unread")}</p>
            <p>{item.summary}</p>{item.link && <a href={item.link} target="_blank" rel="noopener noreferrer">{pt ? "Abrir artigo original" : "Open source article"}</a>}
          </div>
          <div className="row-actions"><button disabled={busy} onClick={() => setFlag(item,"read")} title={item.read ? (pt ? "Marcar como não lido" : "Mark unread") : (pt ? "Marcar como lido" : "Mark read")} aria-label={item.read ? (pt ? "Marcar como não lido" : "Mark unread") : (pt ? "Marcar como lido" : "Mark read")} aria-pressed={item.read}><ActionIcon name="check" /></button>
            <button disabled={busy} onClick={() => setFlag(item,"favorite")} title={item.favorite ? (pt ? "Remover favorito" : "Unfavorite") : (pt ? "Favoritar" : "Favorite")} aria-label={item.favorite ? (pt ? "Remover favorito" : "Unfavorite") : (pt ? "Favoritar" : "Favorite")} aria-pressed={item.favorite}><ActionIcon name="star" /></button>
            <button disabled={busy} className="text-danger" onClick={() => setDeletingArticle(item)} title={pt ? "Excluir" : "Delete"} aria-label={pt ? "Excluir" : "Delete"}><ActionIcon name="delete" /></button></div>
        </section>)}
      <div className="actions">
        <button disabled={articleLoading || page === 0} onClick={() => setPage(n => n-1)}>{pt ? "Anterior" : "Previous"}</button>
        <button disabled={articleLoading || articles.length < PAGE_SIZE} onClick={() => setPage(n => n+1)}>{pt ? "Próxima" : "Next"}</button>
      </div>
    </section>
  </>;
}
