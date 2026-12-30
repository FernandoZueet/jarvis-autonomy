"""Bounded OPML interchange. Import is purely local, never fetches URLs."""
from xml.etree.ElementTree import Element, SubElement, tostring, ParseError
from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from pydantic import ValidationError

from .models import FeedInput
from .store import MAX_FEEDS

MAX_OPML_BYTES = 24 * 1024


def parse_opml(value):
    try:
        raw = value.encode("utf-8")
        if len(raw) > MAX_OPML_BYTES:
            raise ValueError("OPML exceeds size limit")
        root = fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (DefusedXmlException, ParseError, UnicodeError):
        raise ValueError("Invalid or unsafe OPML") from None
    if root.tag.lower() != "opml":
        raise ValueError("OPML document expected")
    body = root.find("body")
    if body is None:
        raise ValueError("Missing OPML body")
    feeds, skipped = [], 0
    for outline in body.iter("outline"):
        url = outline.get("xmlUrl")
        if not url:
            continue
        if len(feeds) + skipped >= MAX_FEEDS:
            raise ValueError("Import supports up to 50 feed entries")
        name = (outline.get("title") or outline.get("text") or url).strip()[:120]
        try:
            feeds.append(FeedInput(name=name, url=url, enabled=False, mcp_enabled=False))
        except (ValidationError, ValueError):
            skipped += 1
    return feeds, skipped


def export_opml(feeds):
    root = Element("opml", version="2.0")
    head = SubElement(root, "head")
    SubElement(head, "title").text = "Jarvis Autonomy feeds"
    body = SubElement(root, "body")
    for feed in feeds:
        SubElement(body, "outline", text=feed["name"], title=feed["name"], type="rss", xmlUrl=feed["url"])
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + tostring(root, encoding="unicode")
