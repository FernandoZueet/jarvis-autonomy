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
  name: "", url: "", interval_minutes: 30, retention_days: 30,
  enabled: true, mcp_enabled: false, daily_cleanup: false, daily_cleanup_timezone: null,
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
  const [filterFeed, setFilterFeed] = useState("");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [unread, setUnread] = useState(false);
  const [favorites, setFavorites] = useState(false);
  const [page, setPage] = useState(0);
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
      setDraft(null); setNotice("Feed saved. Enabled feeds are fetched automatically.");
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
    <div className="page-heading"><div><h1>News</h1><p className="muted">Collect articles from public RSS and Atom feeds.</p></div>
      <button className="primary" disabled={busy || !!draft} onClick={() => {setDraft(emptyDraft()); setDeleting(null);}}>+ New feed</button>
    </div>
    {error && <p className="error-banner" role="alert">{error}</p>}
    {notice && <p className="notice" role="status">{notice}</p>}
    <section className="panel">
      <div className="section-head"><h2>Feed import / export</h2></div>
      <div className="actions">
        <button disabled={busy} onClick={() => {setImporting(value => !value);setOpml("");}}>Import OPML</button>
        <button disabled={busy || !feeds.length} onClick={() => void action(async () => {
          const data = await api<{opml:string}>("news/export");
          const link = document.createElement("a");
          const objectUrl = URL.createObjectURL(new Blob([data.opml], {type:"text/x-opml"}));
          link.href = objectUrl; link.download = "jarvis-feeds.opml"; link.click();
          setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
        })}>Export OPML</button>
      </div>
      {importing && <form onSubmit={event => {event.preventDefault();void action(async () => {
        const result = await api<{imported:number;skipped:number}>("news/import",{method:"POST",body:JSON.stringify({opml})});
        setImporting(false);setOpml("");setNotice(`Imported ${result.imported}; skipped ${result.skipped}. Imported feeds are disabled and private.`);reload();
      });}}>
        <label className="field">OPML file<input type="file" accept=".opml,.xml,text/xml,application/xml" disabled={busy} onChange={e => {
          const file = e.target.files?.[0];
          if (file) {
            if (file.size > 24576) {setError("OPML exceeds the 24 KiB limit.");return;}
            void file.text().then(setOpml).catch(err => setError(errorMessage(err)));
          }
        }}/></label>
        <label className="field">Or paste OPML<textarea rows={5} maxLength={24576} value={opml} onChange={e => setOpml(e.target.value)} required disabled={busy}/><small>Imports only public feed URLs. New feeds are always disabled and private.</small></label>
        <div className="actions"><button type="submit" className="primary" disabled={busy || !opml.trim()}>Import feeds</button></div>
      </form>}
    </section>
    {draft && <section className="panel form-panel">
      <div className="section-head"><h2>{draft.id ? "Edit feed" : "New feed"}</h2></div>
      <form onSubmit={save}>
        <fieldset disabled={busy}>
          <label className="field">Name<input required maxLength={120} value={draft.name} onChange={e => field("name",e.target.value)} placeholder="Technology news"/></label>
          <label className="field">Public RSS or Atom URL<input type="url" required maxLength={2048} value={draft.url} onChange={e => field("url", e.target.value)} placeholder="https://example.com/rss.xml"/><small>Use a direct public HTTP(S) feed, without credentials or redirects. Changing the URL of an existing feed removes its saved articles.</small></label>
          <div className="form-grid">
            <label className="field">Refresh interval (minutes)<input type="number" min={5} max={1440} required value={draft.interval_minutes} onChange={e => field("interval_minutes", Number(e.target.value))}/></label>
            <label className="field">Retention (days)<input type="number" min={1} max={90} required value={draft.retention_days} onChange={e => field("retention_days", Number(e.target.value))}/></label>
          </div>
          <label className="prompt-check"><input type="checkbox" checked={draft.daily_cleanup} onChange={e => {const enabled = e.target.checked; setDraft(current => current ? {...current, daily_cleanup: enabled, daily_cleanup_timezone: enabled && current.daily_cleanup_timezone === null ? Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" : current.daily_cleanup_timezone} : null);}}/> Delete prior-day articles at midnight (keep favorites)</label>
          {draft.daily_cleanup && <label className="field">Cleanup timezone (IANA)<input maxLength={100} placeholder="Use app timezone" value={draft.daily_cleanup_timezone ?? ""} onChange={e => field("daily_cleanup_timezone",e.target.value.trim() || null)}/><small>Leave blank to use the app timezone (UTC if unavailable), or specify your Home Assistant timezone, e.g. {Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Sao_Paulo"}. Daily cleanup removes older collection dates, including on disabled feeds.</small></label>}
          <label className="prompt-check"><input type="checkbox" checked={draft.enabled} onChange={e => field("enabled",e.target.checked)}/> Enable scheduled polling</label>
          <label className="prompt-check"><input type="checkbox" checked={draft.mcp_enabled} onChange={e => field("mcp_enabled",e.target.checked)}/> Share articles from this feed with MCP</label>
          <div className="actions"><button type="button" onClick={() => setDraft(null)}>Cancel</button><button type="submit" className="primary">Save feed</button></div>
        </fieldset>
      </form>
    </section>}
    {deleting && <section className="panel confirm" role="alert">
      <h2>Delete {deleting.name}?</h2><p>The feed and all its collected articles and favorites will be deleted.</p>
      <div className="actions"><button disabled={busy} onClick={() => setDeleting(null)}>Cancel</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
        await api<void>(feedPath(deleting.id),{method:"DELETE"});
        if (filterFeed === deleting.id) setFilterFeed("");
        setDeleting(null); setPage(0); setNotice("Feed deleted."); reload();
      })}>Delete feed</button></div>
    </section>}
    <section className="panel">
      <div className="section-head"><h2>Feeds</h2><button disabled={busy || feedLoading} onClick={reload}>Reload</button></div>
      {feedLoading ? <p className="empty">Loading feeds…</p> : !feeds.length ? <p className="empty">No feeds registered.</p> :
      <div className="table-wrap"><table><thead><tr><th>Feed</th><th>Status</th><th>Next poll</th><th>Actions</th></tr></thead><tbody>
        {feeds.map(feed => <tr key={feed.id}>
          <td><strong>{feed.name}</strong><span className="schedule" style={{overflowWrap:"anywhere"}}>{feed.url}</span><p className="muted">{feed.interval_minutes} min · {feed.retention_days} day retention{feed.daily_cleanup ? " · Daily cleanup" : ""} · MCP {feed.mcp_enabled ? "shared" : "private"}</p></td>
          <td>{feed.enabled ? "Enabled" : "Disabled"}<span className="schedule">Last poll: {dateLabel(feed.last_polled_at)}</span>{feed.last_error && <p className="muted" role="status">{feed.last_error}</p>}</td>
          <td>{dateLabel(feed.next_poll_at)}</td>
          <td><div className="row-actions">
            <button disabled={busy || !!draft} onClick={() => void action(async () => {
              await api<Feed>(feedPath(feed.id),{method:"PUT",body:JSON.stringify({...feedInput(feed),enabled:!feed.enabled})}); reload();
            })}>{feed.enabled ? "Disable" : "Enable"}</button>
            <button disabled={busy || !feed.enabled} onClick={() => void action(async () => {
              await api<Feed>(feedPath(feed.id)+"/refresh",{method:"POST"}); setNotice("Refresh queued. Reload in a moment to see collected articles."); reload();
            })}>Poll now</button>
            <button disabled={busy || !!draft} onClick={() => {setDraft({...feedInput(feed),id:feed.id});setDeleting(null);}}>Edit</button>
            <button disabled={busy || !!draft} className="text-danger" onClick={() => setDeleting(feed)}>Delete</button>
          </div></td>
        </tr>)}
      </tbody></table></div>}
    </section>
    <section className="panel">
      <div className="section-head"><h2>Collected articles</h2></div>
      <form onSubmit={event => {event.preventDefault();setPage(0);setSearch(query);}}>
        <div className="form-grid">
          <label className="field">Search articles<input value={query} maxLength={200} placeholder="Title or summary" onChange={e => setQuery(e.target.value)}/></label>
          <label className="field">Feed<select value={filterFeed} onChange={e => {setFilterFeed(e.target.value);setPage(0);}}>
            <option value="">All feeds</option>{feeds.map(feed => <option key={feed.id} value={feed.id}>{feed.name}</option>)}
          </select></label>
        </div>
        <label className="prompt-check"><input type="checkbox" checked={unread} onChange={e => {setUnread(e.target.checked);setPage(0);}}/> Unread only</label>
        <label className="prompt-check"><input type="checkbox" checked={favorites} onChange={e => {setFavorites(e.target.checked);setPage(0);}}/> Favorites only</label>
        <div className="actions"><button type="submit" disabled={articleLoading}>Search</button></div>
      </form>
      {deletingArticle && <section className="panel confirm" role="alert">
        <h3>Delete {deletingArticle.title}?</h3><p>This removes the saved article, even if it is a favorite.</p>
        <div className="actions"><button disabled={busy} onClick={() => setDeletingArticle(null)}>Cancel</button><button className="danger" disabled={busy} onClick={() => void action(async () => {
          await api<void>(articlePath(deletingArticle.id), {method:"DELETE"});
          setDeletingArticle(null); setNotice("Article deleted.");
          if (articles.length === 1 && page > 0) setPage(n => n - 1);
          reload();
        })}>Delete article</button></div>
      </section>}
      {articleLoading ? <p className="empty">Loading articles…</p> : !articles.length ? <p className="empty">No matching articles.</p> :
        articles.map(item => <section className="mcp-tool" key={item.id}>
          <div><h3>{item.title}</h3><p className="muted">{item.feed_name} · {dateLabel(item.published_at ?? item.discovered_at)} · {item.read ? "Read" : "Unread"}</p>
            <p>{item.summary}</p>{item.link && <a href={item.link} target="_blank" rel="noopener noreferrer">Open source article</a>}
          </div>
          <div className="row-actions"><button disabled={busy} onClick={() => setFlag(item,"read")}>{item.read ? "Mark unread" : "Mark read"}</button>
            <button disabled={busy} onClick={() => setFlag(item,"favorite")}>{item.favorite ? "Unfavorite" : "Favorite"}</button>
            <button disabled={busy} className="text-danger" onClick={() => setDeletingArticle(item)}>Delete</button></div>
        </section>)}
      <div className="actions">
        <button disabled={articleLoading || page === 0} onClick={() => setPage(n => n-1)}>Previous</button>
        <button disabled={articleLoading || articles.length < PAGE_SIZE} onClick={() => setPage(n => n+1)}>Next</button>
      </div>
    </section>
  </>;
}
