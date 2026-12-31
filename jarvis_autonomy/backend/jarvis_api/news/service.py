"""One low-frequency polling worker and database mutation wrappers."""
from asyncio import CancelledError, Event, create_task, shield, timeout, to_thread
import logging
import time

from .fetch import FeedFetchError, fetch_feed
from .parse import parse_feed

_LOGGER = logging.getLogger(__name__)


async def _db(fn, *args, **kwargs):
    """Do not leave a DB write running while app shutdown disposes the engine."""
    work = create_task(to_thread(fn, *args, **kwargs))
    try:
        return await shield(work)
    except CancelledError:
        await work
        raise


class NewsService:
    def __init__(self, store, *, fetcher=fetch_feed):
        self.store = store
        self.fetcher = fetcher
        self._wake = Event()

    async def create(self, data, actor):
        result = await _db(self.store.create_feed, data, actor)
        self._wake.set()
        return result

    async def update(self, feed_id, data, actor):
        result = await _db(self.store.update_feed, feed_id, data, actor)
        self._wake.set()
        return result

    async def delete(self, feed_id, actor):
        await _db(self.store.delete_feed, feed_id, actor)
        self._wake.set()

    async def refresh(self, feed_id, actor):
        result = await _db(self.store.queue_refresh, feed_id, actor)
        self._wake.set()
        return result

    async def poll_once(self):
        feed = await _db(self.store.due)
        if feed is None:
            return False
        try:
            data = await self.fetcher(feed["url"])
            entries = await _db(parse_feed, data, feed["url"])
        except FeedFetchError as exc:
            await _db(self.store.finish_poll, feed, error=str(exc)[:200])
        except Exception:
            _LOGGER.warning("Feed fetch failed")
            await _db(self.store.finish_poll, feed, error="Feed fetch or parse failed")
        else:
            await _db(self.store.finish_poll, feed, entries=entries)
        return True

    async def serve(self):
        next_prune = 0
        next_daily = 0
        while True:
            self._wake.clear()
            try:
                if time.monotonic() >= next_prune:
                    await _db(self.store.prune_all)
                    next_prune = time.monotonic() + 3600
                if time.monotonic() >= next_daily:
                    await _db(self.store.prune_daily)
                    next_daily = time.monotonic() + 60
                if await self.poll_once():
                    # Yield after quick responses to keep other tasks responsive.
                    from asyncio import sleep
                    await sleep(0.1)
                    continue
                async with timeout(30):
                    await self._wake.wait()
            except TimeoutError:
                continue
            except Exception:
                _LOGGER.warning("News polling worker failed; retrying in one minute")
                from asyncio import sleep
                await sleep(60)
