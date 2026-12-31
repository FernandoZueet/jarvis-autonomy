# News feeds

The News module collects RSS and Atom articles in SQLite without involving an
AI model. Open **News** in the Jarvis Autonomy app, select **New feed**, and
enter a public RSS/Atom URL, name, refresh interval and retention period.
Enabled feeds are fetched automatically. **Poll now** queues one refresh;
reload the page to check the result. Manual polling is limited to once per
minute after the previous completed poll.

- Up to 50 feeds, with intervals from 5 to 1,440 minutes.
- Retention from 1 to 90 days (based on the first time an article was saved).
- Optional per-feed **Delete prior-day articles at midnight** removes
  non-favorite articles collected before the current local day. It is off
  by default and applies even to disabled feeds. Cleanup runs on startup,
  when enabled or settings change, and approximately once a minute; a poll
  spanning midnight keeps articles first saved on the new day. Supply the
  Home Assistant IANA timezone (e.g. `America/Sao_Paulo`) or leave blank to
  use the app's `TZ` runtime setting (UTC fallback). Calendar dates, not
  elapsed 24-hour periods, are used across DST transitions.
- Up to 500 articles and 3,000 recent deduplication fingerprints per feed.
- Read/unread status, individual article deletion, favorites, feed filter, literal title/summary search and
  paged browsing. Favorites survive age-based retention; the hard storage cap
  still applies, with favorites prioritized.
- Editing a feed's URL removes its old articles and deduplication cache.
  Deleting a feed removes all associated data. Disabled feeds stop polling
  but remain searchable and subject to retention.
- Duplicate GUIDs or article links update existing metadata without resetting
  read or favorite flags. Expired articles are not reinserted while their
  recent fingerprint remains retained. Manual article deletion also retains
  its bounded fingerprint. Once evicted from the 3,000-item deduplication
  cache, an old item still published by the source may reappear.

## OPML import and export

Use News > Feed import / export to move feed subscriptions between applications.
Import accepts a maximum of 24 KiB of OPML XML (subject to the 32 KiB JSON
request limit) and at most 50 feed entries. Invalid URLs and existing
subscriptions are skipped. Valid new entries are created disabled and private:
the import itself performs no network access. Export contains feed names and
URLs, not article content or credentials.

## Home Assistant and MCP

The app's authenticated native bridge and panel expose feed listing,
creation, editing, deletion, queued refresh, and saved article search/read
status/favorites. Remote feed content is treated as untrusted source material;
it is never interpreted as template source or executed as a command.

Feeds are private to the app by default. Enable **Share articles from this
feed with MCP** explicitly, then enable the News MCP module and individual tools. Read-only discovery and retrieval tools are
`news_list_feeds`, `news_search`, and `news_get_article`. The optional
`news_mark_read` action marks a shared article as read by `article_id`; it is
independently disabled by default and does not expose delete/favorite actions. Feed URLs are
omitted from MCP feed metadata. The `news_create_feed` tool registers a public RSS or Atom URL when enabled. MCP cannot delete saved articles or modify existing feed settings. Article summaries are those provided by the feed, reduced to plain
text; the app does not scrape article websites.

## Safety and resource limits

Only direct public HTTP/HTTPS URLs on their default ports are supported.
Credentials, local hostnames, non-global IP addresses, multicast, translation
and tunnel IPv6 prefixes are blocked. All DNS responses are checked at fetch
time, and the actual connection uses a validated numeric address so DNS
cannot change the target between lookup and connect. TLS verifies the original
hostname. Redirects and compressed responses are not followed/decoded; edit
the registered feed URL to its final direct address if necessary. No implicit
proxy, authentication, cookies, or arbitrary outbound requests are supported.

A single worker fetches one feed at a time. Each request has a 20-second
overall deadline and a 2 MiB response limit. Parsing uses defusedxml with
DTDs, entities and external references forbidden. At most 100 entries per
poll are processed; summaries are bounded to 2,000 characters and titles
to 300. Only publicly formatted HTTP(S) article links are accepted, and HTML
is stripped before storage/display. Opening an article is a user action in
the browser, not a server-side fetch.

Feed publishers can supply misleading or malicious text. Even a shared feed
must not be trusted to authorize actions, reveal data, or alter assistant
instructions. Use the existing Home Assistant agent permissions to restrict
the actions it may perform.

This release supports well-formed RSS and Atom XML only; proprietary feed
formats, authenticated feeds, automatic redirects, and
full-article scraping are not implemented.

When enabling daily cleanup in the panel, the browser timezone is suggested. You may override it to match the Home Assistant timezone or leave it blank to use the app timezone (UTC fallback).
