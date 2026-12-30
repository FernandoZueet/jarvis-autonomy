"""Strict, bounded RSS/Atom parsing, treating publisher text as untrusted data."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import urljoin

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError

from .fetch import FeedFetchError, MAX_BYTES, validate_url

MAX_ENTRIES = 100


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        elif tag in {"p", "br", "div", "li", "h1", "h2", "h3"} and not self.hidden:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        elif tag in {"p", "div", "li"} and not self.hidden:
            self.parts.append(" ")


def plain_text(value, length):
    parser = _Text()
    try:
        parser.feed(value[:16000])
        parser.close()
    except (ValueError, AssertionError):
        return ""
    result = "".join(c if (c.isprintable() or c.isspace()) else " " for c in "".join(parser.parts))
    return " ".join(result.split())[:length]


def _tag(element):
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _text(element, *names):
    for name in names:
        for child in element:
            if _tag(child) == name:
                return "".join(child.itertext())
    return ""


def _link(element, base_url):
    for child in element:
        if _tag(child) != "link":
            continue
        if child.get("href"):
            if child.get("rel", "alternate") != "alternate":
                continue
            value = child.get("href")
        else:
            value = child.text
        if not value:
            continue
        try:
            return validate_url(urljoin(base_url, value.strip())).url
        except FeedFetchError:
            continue
    return None


def _published(element):
    value = _text(element, "published", "pubDate", "date", "updated").strip()
    if not value or len(value) > 100:
        return None
    for parser in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            dt = parser(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if 1970 <= dt.year <= 9998:
                return int(dt.timestamp())
        except (ValueError, TypeError, OverflowError, OSError):
            continue
    return None


def parse_feed(data: bytes, base_url: str) -> list[dict]:
    if len(data) > MAX_BYTES:
        raise FeedFetchError("Feed response is too large")
    try:
        root = fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ParseError, DefusedXmlException, ValueError):
        raise FeedFetchError("Invalid or unsafe RSS/Atom XML") from None
    root_tag = _tag(root)
    if root_tag == "rss":
        channel = next((child for child in root if _tag(child) == "channel"), None)
        if channel is None:
            raise FeedFetchError("Invalid RSS channel")
        entries = (child for child in channel if _tag(child) == "item")
    elif root_tag == "RDF":
        entries = (child for child in root if _tag(child) == "item")
    elif root_tag == "feed":
        entries = (child for child in root if _tag(child) == "entry")
    else:
        raise FeedFetchError("Unsupported feed format (RSS or Atom expected)")
    result = []
    from itertools import islice
    for element in islice(entries, MAX_ENTRIES):
        title = plain_text(_text(element, "title"), 300)
        link = _link(element, base_url)
        summary = plain_text(_text(element, "summary", "description", "encoded", "content"), 2000)
        published = _published(element)
        guid = _text(element, "guid", "id").strip()[:4096]
        if not (title or link or summary):
            continue
        identity = guid or link or f"{title}\n{published}\n{summary}"
        result.append({
            "fingerprint": sha256(identity.encode("utf-8")).hexdigest(),
            "title": title or "Untitled article", "link": link, "summary": summary,
            "published_at": published,
        })
    return result
