"""News security, parsing, persistence and worker tests without live network."""
import asyncio
import socket
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from jarvis_api.main import create_app
from jarvis_api.settings import Settings
from jarvis_api.news import fetch
from jarvis_api.news.models import FeedInput
from jarvis_api.news.parse import parse_feed

PANEL = {"X-Remote-User-Id": "test-user", "X-Jarvis-Panel": "1"}
URL = "https://example.com/rss.xml"
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Example</title>
<item><guid>item-1</guid><title>First story</title><link>/article</link>
<description><![CDATA[<p>Plain <b>summary</b></p><script>unsafe</script>]]></description>
<pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Example</title>
<entry><id>item-2</id><title>Atom story</title><link rel="alternate" href="https://example.com/other"/>
<summary type="html">&lt;b&gt;News&lt;/b&gt;</summary><updated>2026-12-07T10:00:00Z</updated>
</entry></feed>"""


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "ftp://example.com", "https://user:pw@example.com/rss",
    "http://localhost", "http://supervisor/info", "http://homeassistant.local/rss",
    "http://127.0.0.1", "http://10.0.0.1", "http://172.16.0.1",
    "http://192.168.1.1", "http://169.254.169.254", "http://100.64.0.1",
    "http://224.0.0.1", "http://192.0.0.8", "http://[fec0::1]", "http://example.com:0", "http://[::1]", "http://[::ffff:127.0.0.1]",
    "http://[64:ff9b::7f00:1]", "http://[2002:7f00:1::]", "http://example.com:8123",
    "http://127.1", "http://2130706433", "http://example.com\\@127.0.0.1",
])
def test_block_nonpublic_url(url):
    with pytest.raises(fetch.FeedFetchError):
        fetch.validate_url(url)


def test_url_and_dns_checks(monkeypatch):
    url = fetch.validate_url("https://EXAMPLE.com:443/rss.xml?q=test#ignored")
    assert url.url == "https://example.com/rss.xml?q=test"

    async def test():
        loop = asyncio.get_running_loop()
        async def mixed(*_args, **_kwargs):
            return [(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("93.184.216.34",443)),
                    (socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("127.0.0.1",443))]
        monkeypatch.setattr(loop,"getaddrinfo",mixed)
        with pytest.raises(fetch.FeedFetchError):
            await fetch.resolve_public(url)
    asyncio.run(test())


def test_pinned_tls_hostname_and_http_responses(monkeypatch):
    class Writer:
        def __init__(self):
            self.request = b""
        def write(self, data): self.request += data
        async def drain(self): pass
        def close(self): pass
        async def wait_closed(self): pass

    async def resolve(_url):
        return ((socket.AF_INET, "93.184.216.34"),)
    monkeypatch.setattr(fetch, "resolve_public", resolve)

    async def test(body):
        writer = Writer()
        async def connect(peer, port, **kwargs):
            assert (peer,port) == ("93.184.216.34",443)
            assert kwargs["flags"] == socket.AI_NUMERICHOST
            assert kwargs["server_hostname"] == "example.com"
            assert kwargs["ssl"].check_hostname
            reader = asyncio.StreamReader()
            reader.feed_data(body)
            reader.feed_eof()
            return reader,writer
        monkeypatch.setattr(asyncio,"open_connection",connect)
        result = await fetch.fetch_feed(URL)
        assert b"Host: example.com" in writer.request
        return result
    assert asyncio.run(test(b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nxml")) == b"xml"
    assert asyncio.run(test(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\nxml")) == b"xml"
    assert asyncio.run(test(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nxml\r\n0\r\n\r\n")) == b"xml"
    with pytest.raises(fetch.FeedFetchError):
        asyncio.run(test(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1\r\nContent-Length: 0\r\n\r\n"))
    with pytest.raises(fetch.FeedFetchError):
        asyncio.run(test(b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: 3\r\n\r\nxml"))
    with pytest.raises(fetch.FeedFetchError):
        asyncio.run(test(b"HTTP/1.1 200 OK\r\nContent-Length: 999999999\r\n\r\n"))


def test_parse_rss_atom_and_xml_attack():
    article = parse_feed(RSS,URL)[0]
    assert article["title"] == "First story"
    assert article["link"] == "https://example.com/article"
    assert article["summary"] == "Plain summary"
    assert article["published_at"] > 0
    atom = parse_feed(ATOM,URL)[0]
    assert atom["summary"] == "News"
    assert atom["title"] == "Atom story"
    with pytest.raises(fetch.FeedFetchError):
        parse_feed(b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss><channel>&x;</channel></rss>', URL)


def test_news_api_and_store(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, task_token="t"*43))
    with TestClient(app, client=("172.30.32.2",1234)) as client:
        path = "/api/v1/news/feeds"
        body = {"name":"Example","url":URL,"enabled":False,"retention_days":1,"mcp_enabled":False}
        assert client.post(path,json=body).status_code == 401
        assert client.post(path,headers=PANEL,json={**body,"url":"http://127.0.0.1"}).status_code == 422
        result = client.post(path,headers=PANEL,json=body)
        assert result.status_code == 201, result.text
        feed = result.json()
        assert feed["mcp_enabled"] is False
        feed_id = feed["id"]
        assert client.post(path,headers=PANEL,json=body).status_code == 409
        assert client.post(f"{path}/{feed_id}/refresh",headers=PANEL).status_code == 409
        store = app.state.news.store
        assert store.list_feeds(mcp_only=True) == []
        # Populate a simulated enabled snapshot, without contacting external sites.
        engine = app.state.engine
        with engine.begin() as conn:
            conn.execute(text("UPDATE news_feeds SET enabled=1,next_poll_at=NULL WHERE id=:id"),{"id":feed_id})
            snapshot = dict(conn.execute(text("SELECT * FROM news_feeds WHERE id=:id"),{"id":feed_id}).mappings().one())
        entries = parse_feed(RSS,URL)
        store.finish_poll(snapshot,entries=entries)
        store.finish_poll(snapshot,entries=entries)
        articles = client.get("/api/v1/news/articles",headers=PANEL).json()
        assert len(articles) == 1
        article = articles[0]
        article_path = "/api/v1/news/articles/" + article["id"]
        assert client.patch(article_path,headers=PANEL,json={"favorite":True,"read":True}).json()["favorite"] is True
        assert client.get("/api/v1/news/articles?unread=true",headers=PANEL).json() == []
        assert len(client.get("/api/v1/news/articles?query=First&favorites=true",headers=PANEL).json()) == 1
        assert store.list_articles(mcp_only=True) == []
        shared = client.put(f"{path}/{feed_id}",headers=PANEL,json={**body,"mcp_enabled":True})
        assert shared.status_code == 200, shared.text
        assert "url" not in store.list_feeds(mcp_only=True)[0]
        assert store.get_article(article["id"],mcp_only=True)["id"] == article["id"]
        # Stale snapshots cannot write after a feed is disabled/edited.
        store.finish_poll(snapshot,entries=parse_feed(ATOM,URL))
        assert len(store.list_articles()) == 1
        with engine.begin() as conn:
            conn.execute(text("UPDATE news_articles SET favorite=0, discovered_at=:old WHERE id=:id"),
                         {"old":int(time.time())-86401,"id":article["id"]})
        store.prune_all()
        assert store.list_articles() == []
        assert client.delete(f"{path}/{feed_id}",headers=PANEL).status_code == 204
        assert client.get(path,headers=PANEL).json() == []
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM news_seen")).scalar_one() == 0


def test_poll_worker_records_failure_then_deduplicates(tmp_path):
    from jarvis_api.database import initialize_database, make_engine
    from jarvis_api.tasks.store import TaskStore
    from jarvis_api.news.store import NewsStore
    from jarvis_api.news.service import NewsService

    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    try:
        store = NewsStore(TaskStore(engine))
        feed = store.create_feed(FeedInput(name="Example",url=URL),None)

        async def fail(_url):
            raise fetch.FeedFetchError("Simulated HTTP error")

        assert asyncio.run(NewsService(store,fetcher=fail).poll_once())
        assert store.get_feed(feed["id"])["last_error"] == "Simulated HTTP error"
        assert store.due() is None

        async def good(_url):
            return RSS

        worker = NewsService(store,fetcher=good)
        for _ in range(2):
            with engine.begin() as conn:
                conn.execute(text("UPDATE news_feeds SET next_poll_at=0"))
            assert asyncio.run(worker.poll_once())
        assert len(store.list_articles()) == 1
        assert store.get_feed(feed["id"])["last_error"] is None
    finally:
        engine.dispose()


def test_opml_import_is_disabled_private_and_safe(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path)), client=("172.30.32.2",1234)) as client:
        document = """<opml version="2.0"><body><outline text="Folder">
        <outline text="Example" xmlUrl="https://example.com/rss.xml"/>
        <outline text="Duplicate" xmlUrl="https://example.com/rss.xml"/>
        <outline text="Blocked" xmlUrl="http://127.0.0.1/rss.xml"/>
        </outline></body></opml>"""
        result = client.post("/api/v1/news/import", headers=PANEL, json={"opml": document})
        assert result.status_code == 200, result.text
        assert result.json() == {"imported":1,"skipped":2}
        feed = client.get("/api/v1/news/feeds",headers=PANEL).json()[0]
        assert not feed["enabled"] and not feed["mcp_enabled"] and feed["next_poll_at"] is None
        exported = client.get("/api/v1/news/export",headers=PANEL).json()["opml"]
        assert 'xmlUrl="https://example.com/rss.xml"' in exported
        assert client.post("/api/v1/news/import",headers=PANEL,json={"opml":exported}).json() == {"imported":0,"skipped":1}
        assert client.post("/api/v1/news/import",headers=PANEL,json={"opml":"<!DOCTYPE opml><opml><body/></opml>"}).status_code == 422


def test_daily_cleanup_local_midnight_and_favorites(tmp_path, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from jarvis_api.database import initialize_database, make_engine
    from jarvis_api.tasks.store import TaskStore
    from jarvis_api.news.store import NewsStore, daily_cutoff

    initialize_database(tmp_path)
    engine = make_engine(tmp_path / "jarvis.db")
    zone = ZoneInfo("America/Sao_Paulo")
    date = datetime(2026, 12, 30, 0, 0, tzinfo=zone)
    now = int(date.timestamp())
    monkeypatch.setenv("TZ", "America/Sao_Paulo")
    assert daily_cutoff(now, None) == now
    # UTC already crossed its own midnight, but the local day hasn't.
    assert daily_cutoff(now - 1, "America/Sao_Paulo") < now - 3600
    monkeypatch.setattr(time, "time", lambda: now)
    try:
        store = NewsStore(TaskStore(engine))
        feed = store.create_feed(FeedInput(name="Daily", url=URL, daily_cleanup=True), None)
        snapshot = store.due()
        assert snapshot["id"] == feed["id"]
        entries = parse_feed(RSS, URL)
        entries += parse_feed(ATOM, URL)
        entries += [{**entries[0], "fingerprint": "f" * 64, "title": "Favorite prior day"}]
        store.finish_poll(snapshot, entries=entries)
        with engine.begin() as conn:
            conn.execute(text("UPDATE news_articles SET discovered_at=:old WHERE title='First story' OR title='Favorite prior day'"), {"old": now-1})
            conn.execute(text("UPDATE news_articles SET favorite=1 WHERE title='Favorite prior day'"))
        store.prune_daily()
        articles = store.list_articles()
        assert {item["title"] for item in articles} == {"Atom story", "Favorite prior day"}
        store.finish_poll(snapshot, entries=entries)
        assert len(store.list_articles()) == 2  # deleted yesterday article stays tombstoned
        atom = next(a for a in articles if a["title"] == "Atom story")
        store.delete_article(atom["id"], None)
        store.finish_poll(snapshot, entries=entries)
        assert [a["title"] for a in store.list_articles()] == ["Favorite prior day"]
        # Explicit deletion may remove favorites as well.
        store.delete_article(store.list_articles()[0]["id"], None)
        assert not store.list_articles()
    finally:
        engine.dispose()


def test_mcp_mark_read_scoped_and_independent_permission(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, mcp_token="m"*43))
    rpc = {"Authorization": "Bearer " + "m"*43, "Accept": "application/json, text/event-stream",
           "MCP-Protocol-Version": "2025-11-25"}
    with TestClient(app, base_url="http://local-jarvis-autonomy:8099", client=("172.30.32.2",1234)) as client:
        feed = client.post("/api/v1/news/feeds", headers=PANEL,
                           json={"name":"Example","url":URL,"enabled":False,"mcp_enabled":False}).json()
        engine = app.state.engine
        with engine.begin() as conn:
            conn.execute(text("UPDATE news_feeds SET enabled=1,next_poll_at=NULL WHERE id=:id"), {"id":feed["id"]})
            snapshot = dict(conn.execute(text("SELECT * FROM news_feeds WHERE id=:id"), {"id":feed["id"]}).mappings().one())
        store = app.state.news.store
        store.finish_poll(snapshot, entries=parse_feed(RSS, URL))
        article = store.list_articles()[0]
        body = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"news_mark_read","arguments":{"article_id":article["id"]}}}
        assert client.patch("/api/v1/mcp/policy/module:news",headers=PANEL,json={"enabled":True}).status_code == 200
        assert client.post("/mcp",headers=rpc,json=body).json()["result"]["isError"]
        assert client.patch("/api/v1/mcp/policy/news_mark_read",headers=PANEL,json={"enabled":True}).status_code == 200
        assert client.post("/mcp",headers=rpc,json=body).json()["result"]["isError"]
        assert store.get_article(article["id"])["read"] is False
        with engine.begin() as conn:
            conn.execute(text("UPDATE news_feeds SET mcp_enabled=1 WHERE id=:id"),{"id":feed["id"]})
        result = client.post("/mcp",headers=rpc,json=body).json()
        assert result["result"]["structuredContent"]["read"] is True
        assert store.get_article(article["id"])["read"] is True
        assert client.delete("/api/v1/news/articles/"+article["id"],headers=PANEL).status_code == 204
        assert not store.list_articles()


def test_new_feed_defaults():
    from jarvis_api.news.models import FeedInput
    feed = FeedInput(name="Example", url=URL)
    assert feed.retention_days == 1 and feed.mcp_enabled is True
    assert feed.interval_minutes == 360


def test_article_sorting_applies_before_pagination(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    with TestClient(app, client=("172.30.32.2", 1234)) as client:
        feed = client.post("/api/v1/news/feeds", headers=PANEL,
                           json={"name": "Test", "url": URL, "enabled": False}).json()
        with app.state.engine.begin() as conn:
            conn.execute(text("UPDATE news_feeds SET enabled=1 WHERE id=:id"), {"id": feed["id"]})
            snapshot = dict(conn.execute(text("SELECT * FROM news_feeds WHERE id=:id"), {"id": feed["id"]}).mappings().one())
        entries = [{"fingerprint": str(i) * 64, "title": title, "link": None, "summary": "", "published_at": None}
                   for i, title in enumerate(("Zulu", "Alpha", "Mike"), 1)]
        app.state.news.store.finish_poll(snapshot, entries=entries)
        path = "/api/v1/news/articles"
        params = {"sort_by": "title", "direction": "asc", "limit": 1}
        assert client.get(path, headers=PANEL, params=params).json()[0]["title"] == "Alpha"
        assert client.get(path, headers=PANEL, params={**params, "offset": 1}).json()[0]["title"] == "Mike"
        assert client.get(path, headers=PANEL, params={**params, "direction": "desc"}).json()[0]["title"] == "Zulu"
        assert client.get(path, headers=PANEL, params={"sort_by": "invalid"}).status_code == 422
