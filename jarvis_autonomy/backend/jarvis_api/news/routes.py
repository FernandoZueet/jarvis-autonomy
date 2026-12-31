"""Authenticated news API for the panel and Home Assistant integration."""
from asyncio import to_thread
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from ..tasks.routes import Actor, read_json
from .models import ArticleFlags, FeedInput, OPMLInput
from .opml import parse_opml, export_opml

router = APIRouter(tags=["news"])


@router.get("/feeds")
async def feeds(request: Request, _actor: Actor):
    return await to_thread(request.app.state.news.store.list_feeds)


@router.post("/feeds", status_code=201)
async def create_feed(request: Request, actor: Actor):
    return await request.app.state.news.create(await read_json(request, FeedInput), actor.id)


@router.get("/feeds/{feed_id}")
async def get_feed(feed_id: UUID, request: Request, _actor: Actor):
    return await to_thread(request.app.state.news.store.get_feed, str(feed_id))


@router.put("/feeds/{feed_id}")
async def update_feed(feed_id: UUID, request: Request, actor: Actor):
    return await request.app.state.news.update(str(feed_id), await read_json(request, FeedInput), actor.id)


@router.delete("/feeds/{feed_id}", status_code=204)
async def delete_feed(feed_id: UUID, request: Request, actor: Actor):
    await request.app.state.news.delete(str(feed_id), actor.id)
    return Response(status_code=204)


@router.post("/feeds/{feed_id}/refresh")
async def refresh_feed(feed_id: UUID, request: Request, actor: Actor):
    return await request.app.state.news.refresh(str(feed_id), actor.id)


@router.get("/articles")
async def articles(request: Request, _actor: Actor,
                   query: Annotated[str, Query(max_length=200)] = "",
                   feed_id: UUID | None = None,
                   unread: bool = False, favorites: bool = False,
                   limit: Annotated[int, Query(ge=1, le=100)] = 20,
                   offset: Annotated[int, Query(ge=0, le=25000)] = 0,
                   sort_by: Literal["discovered_at", "published_at", "title", "feed_name", "read", "favorite"] = "discovered_at",
                   direction: Literal["asc", "desc"] = "desc"):
    return await to_thread(request.app.state.news.store.list_articles, query=query,
                           feed_id=str(feed_id) if feed_id else None, unread=unread, favorites=favorites,
                           limit=limit, offset=offset, sort_by=sort_by, direction=direction)


@router.get("/articles/{article_id}")
async def get_article(article_id: UUID, request: Request, _actor: Actor):
    return await to_thread(request.app.state.news.store.get_article, str(article_id))


@router.patch("/articles/{article_id}")
async def update_article(article_id: UUID, request: Request, actor: Actor):
    return await to_thread(request.app.state.news.store.update_article, str(article_id),
                           await read_json(request, ArticleFlags), actor.id)


@router.delete("/articles/{article_id}", status_code=204)
async def delete_article(article_id: UUID, request: Request, actor: Actor):
    await to_thread(request.app.state.news.store.delete_article, str(article_id), actor.id)
    return Response(status_code=204)


@router.get("/export")
async def export_feeds(request: Request, _actor: Actor):
    feeds = await to_thread(request.app.state.news.store.list_feeds)
    return {"opml": export_opml(feeds)}


@router.post("/import")
async def import_feeds(request: Request, actor: Actor):
    data = await read_json(request, OPMLInput)
    feeds, skipped = await to_thread(parse_opml, data.opml)
    return await to_thread(request.app.state.news.store.import_feeds, feeds, actor.id, skipped)
