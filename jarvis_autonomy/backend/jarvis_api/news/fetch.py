"""Small bounded HTTP(S) fetcher with DNS validation and a pinned socket peer.

Only ordinary connection-close HTTP/1.1 responses on default web ports are used.
No redirects, compression, proxies, cookies, authentication or URL credentials.
"""
from __future__ import annotations

import asyncio
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

import h11

MAX_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT = 20
# Include special-purpose ranges that older Python ipaddress versions may
# classify differently. Conservative rejection is intentional.
_BLOCK_V4 = tuple(map(ipaddress.ip_network, ("192.0.0.0/24", "192.88.99.0/24")))
_BLOCK_V6 = tuple(map(ipaddress.ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2001::/23", "3fff::/20", "5f00::/16")))


class FeedFetchError(ValueError):
    """A sanitized feed error suitable for display."""


@dataclass(frozen=True)
class FeedURL:
    scheme: str
    hostname: str
    authority: str
    port: int
    target: str
    url: str


def is_public_address(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    if "%" in value or not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_private:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        # Tunnel/translation prefixes can conceal otherwise blocked IPv4 peers.
        if ip.ipv4_mapped or ip.teredo or ip.sixtofour or ip.is_site_local or any(ip in network for network in _BLOCK_V6):
            return False
    elif any(ip in network for network in _BLOCK_V4):
        return False
    return True


def validate_url(value: str) -> FeedURL:
    """Canonicalize an HTTP(S) URL, rejecting local names and literal peers."""
    if not isinstance(value, str) or not value or len(value) > 2048 or any(ord(c) < 33 or ord(c) == 127 or c == "\\" for c in value):
        raise FeedFetchError("Invalid feed URL")
    try:
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} or parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
            raise FeedFetchError("Use a public HTTP(S) URL without credentials")
        if not parsed.hostname:
            raise FeedFetchError("Missing feed hostname")
        hostname = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        if "%" in hostname or not hostname:
            raise FeedFetchError("Invalid feed hostname")
        port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
        if port != (443 if scheme == "https" else 80):
            raise FeedFetchError("Only default HTTP(S) ports are allowed")
        try:
            ip = ipaddress.ip_address(hostname)
        except ValueError:
            ip = None
        if ip is not None:
            if not is_public_address(hostname):
                raise FeedFetchError("Private or non-public network addresses are blocked")
        else:
            # Reject ambiguous numeric hostnames and all single-label/private names.
            labels = hostname.split(".")
            if len(labels) < 2 or any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") or
                any(not (c.isascii() and (c.isalnum() or c == "-")) for c in label) for label in labels):
                raise FeedFetchError("A public fully qualified hostname is required")
            if labels[-1].isdigit() or labels[-1] in {"localhost", "local", "localdomain", "internal", "lan", "home", "invalid", "test"} or hostname.endswith(".home.arpa"):
                raise FeedFetchError("Private or non-public hostnames are blocked")
        authority = f"[{hostname}]" if ip and ip.version == 6 else hostname
        path = quote(parsed.path or "/", safe="/:@!$&'()*+,;=-._~%")
        query = quote(parsed.query, safe="/?:@!$&'()*+,;=-._~%")
        target = path + ("?" + query if query else "")
        url = urlunsplit((scheme, authority, path, query, ""))
        if len(url) > 2048:
            raise FeedFetchError("Feed URL is too long")
        return FeedURL(scheme, hostname, authority, port, target, url)
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, FeedFetchError):
            raise
        raise FeedFetchError("Invalid feed URL") from None


async def resolve_public(url: FeedURL) -> tuple[tuple[int, str], ...]:
    """Validate every DNS answer and return numeric peer addresses."""
    loop = asyncio.get_running_loop()
    answers = await loop.getaddrinfo(url.hostname, url.port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    peers = []
    for family, _, _, _, addr in answers:
        if family not in {socket.AF_INET, socket.AF_INET6} or not is_public_address(addr[0]):
            raise FeedFetchError("Feed resolves to a blocked network address")
        if (family, addr[0]) not in peers:
            peers.append((family, addr[0]))
    if not peers:
        raise FeedFetchError("Feed hostname could not be resolved")
    return tuple(peers)


async def _read_response(reader, conn: h11.Connection) -> bytes:
    body = bytearray()
    headers_seen = False
    while True:
        event = conn.next_event()
        if event is h11.NEED_DATA:
            data = await reader.read(16384)
            conn.receive_data(data)
            continue
        if isinstance(event, h11.InformationalResponse):
            continue
        if isinstance(event, h11.Response):
            if event.status_code != 200:
                raise FeedFetchError("Feed HTTP request failed (redirects are not followed)")
            for key, value in event.headers:
                if key.lower() == b"content-encoding" and value.lower().strip() not in {b"", b"identity"}:
                    raise FeedFetchError("Compressed feed responses are not supported")
                if key.lower() == b"content-length" and int(value) > MAX_BYTES:
                    raise FeedFetchError("Feed response is too large")
            headers_seen = True
        elif isinstance(event, h11.Data):
            if not headers_seen or len(body) + len(event.data) > MAX_BYTES:
                raise FeedFetchError("Feed response is too large")
            body.extend(event.data)
        elif isinstance(event, h11.EndOfMessage):
            if not headers_seen:
                raise FeedFetchError("Invalid feed HTTP response")
            return bytes(body)
        else:
            raise FeedFetchError("Incomplete feed HTTP response")


async def fetch_feed(value: str) -> bytes:
    url = validate_url(value)
    writer = None
    try:
        async with asyncio.timeout(REQUEST_TIMEOUT):
            async with asyncio.timeout(5):
                peers = await resolve_public(url)
            # Try up to four prevalidated numeric addresses. Never pass the
            # hostname to connect; TLS still authenticates the original hostname.
            ssl_context = ssl.create_default_context() if url.scheme == "https" else None
            for family, peer in peers[:4]:
                try:
                    async with asyncio.timeout(4):
                        reader, writer = await asyncio.open_connection(
                            peer, url.port, family=family, flags=socket.AI_NUMERICHOST,
                            ssl=ssl_context, server_hostname=url.hostname if ssl_context else None,
                            ssl_handshake_timeout=4 if ssl_context else None,
                            limit=65536,
                        )
                    break
                except (OSError, TimeoutError):
                    continue
            if writer is None:
                raise FeedFetchError("Feed connection failed")
            conn = h11.Connection(h11.CLIENT, max_incomplete_event_size=16384)
            request = h11.Request(method="GET", target=url.target, headers=[
                ("Host", url.authority), ("User-Agent", "Jarvis-Autonomy/1.0"),
                ("Accept", "application/rss+xml, application/atom+xml, application/xml, text/xml"),
                ("Accept-Encoding", "identity"), ("Connection", "close"),
            ])
            writer.write(conn.send(request) + conn.send(h11.EndOfMessage()))
            await writer.drain()
            return await _read_response(reader, conn)
    except FeedFetchError:
        raise
    except (OSError, TimeoutError, h11.ProtocolError, ValueError):
        raise FeedFetchError("Feed request failed or timed out") from None
    finally:
        if writer is not None:
            writer.close()
            try:
                async with asyncio.timeout(1):
                    await writer.wait_closed()
            except (OSError, TimeoutError):
                pass
