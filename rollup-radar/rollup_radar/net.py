"""A small polite HTTP client: per-host rate limits, retries, and a cache.

Standard library only. SEC EDGAR asks automated clients to send a
User-Agent that names who is calling, and to stay under 10 requests a
second: set RADAR_CONTACT to something like "Jane Doe jane@example.com".
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_UA = "rollup-radar/0.1 (set RADAR_CONTACT to your name and email)"

# Minimum seconds between requests to one host.
_MIN_INTERVAL = {"efts.sec.gov": 0.15, "www.sec.gov": 0.15}
_DEFAULT_INTERVAL = 0.25


class HttpError(Exception):
    def __init__(self, url: str, status: int, body: str = ""):
        super().__init__(f"HTTP {status} for {url}")
        self.url, self.status, self.body = url, status, body


def user_agent() -> str:
    contact = os.environ.get("RADAR_CONTACT", "").strip()
    return f"rollup-radar/0.1 ({contact})" if contact else DEFAULT_UA


class Client:
    """GET with caching in SQLite. `ttl` is seconds; 0 disables the cache."""

    def __init__(self, cache: sqlite3.Connection | None = None, timeout: float = 30,
                 retries: int = 3):
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self._last: dict[str, float] = {}
        if cache is not None:
            cache.execute(
                "CREATE TABLE IF NOT EXISTS http_cache ("
                " url TEXT PRIMARY KEY, status INTEGER, body BLOB, fetched_at REAL)"
            )

    def _wait(self, host: str):
        gap = _MIN_INTERVAL.get(host, _DEFAULT_INTERVAL)
        since = time.monotonic() - self._last.get(host, 0)
        if since < gap:
            time.sleep(gap - since)
        self._last[host] = time.monotonic()

    def _cached(self, url: str, ttl: float):
        if self.cache is None or ttl <= 0:
            return None
        row = self.cache.execute(
            "SELECT status, body, fetched_at FROM http_cache WHERE url = ?", (url,)
        ).fetchone()
        if row and time.time() - row[2] < ttl:
            return row[0], row[1]
        return None

    def _store(self, url: str, status: int, body: bytes):
        if self.cache is not None:
            self.cache.execute(
                "INSERT OR REPLACE INTO http_cache VALUES (?, ?, ?, ?)",
                (url, status, body, time.time()),
            )
            self.cache.commit()

    def get(self, url: str, ttl: float = 0, accept: str = "*/*",
            not_found_ok: bool = False) -> bytes | None:
        """Fetch url. Returns None on 404 when not_found_ok, else raises."""
        hit = self._cached(url, ttl)
        if hit:
            status, body = hit
            if status == 404:
                if not_found_ok:
                    return None
                raise HttpError(url, 404)
            return body

        host = urllib.parse.urlsplit(url).hostname or ""
        req = urllib.request.Request(url, headers={
            "User-Agent": user_agent(),
            "Accept": accept,
            "Accept-Encoding": "identity",
        })
        delay = 1.0
        for attempt in range(self.retries + 1):
            self._wait(host)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = resp.read()
                self._store(url, 200, body)
                return body
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    self._store(url, 404, b"")
                    if not_found_ok:
                        return None
                    raise HttpError(url, 404) from None
                retryable = e.code in (429, 500, 502, 503, 504)
                if not retryable or attempt == self.retries:
                    raise HttpError(url, e.code, e.read()[:500].decode("utf-8", "replace")) from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                # A proxy or firewall refusing the host won't change on retry.
                if attempt == self.retries or "403" in str(getattr(e, "reason", e)):
                    raise
            time.sleep(delay)
            delay *= 2
        raise RuntimeError("unreachable")

    def get_json(self, url: str, ttl: float = 0, not_found_ok: bool = False):
        body = self.get(url, ttl=ttl, accept="application/json, application/rdap+json",
                        not_found_ok=not_found_ok)
        return None if body is None else json.loads(body)
