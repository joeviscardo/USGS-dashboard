#!/usr/bin/env python3
"""
Closed-Business Scout
=====================

Watches a chain (for example, every Starbucks in Austin) with the Google
Places API (New). Each run it:

  1. scans every location of the chain in the city and records its
     business status;
  2. flags locations that just flipped to "Temporarily closed" or
     "Permanently closed", skipping ones that moved;
  3. checks the closed store's own web page as a second opinion;
  4. finds independent businesses of the same type within a radius
     (default 1 mile), leaving out chains;
  5. looks up each one's public business email on its own website;
  6. writes a lead sheet (CSV) and editable pitch drafts for a geofenced
     ad campaign around the closed store.

Standard library only (Python 3.9+). Nothing is ever sent: drafts are
written to disk for you to review and send yourself.

    export GOOGLE_PLACES_API_KEY=...
    python scout.py run                  # the nightly job
    python scout.py run --include-existing-closures   # first run: also use stores already closed
    python scout.py status               # what's in the database
    python scout.py dismiss PLACE_ID     # mark a closure as a false alarm

Run `python scout.py --help` for every option.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import http.client
import json
import math
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

HERE = Path(__file__).resolve().parent
PLACES_BASE = "https://places.googleapis.com/v1"
METERS_PER_MILE = 1609.344
CLOSED = ("CLOSED_TEMPORARILY", "CLOSED_PERMANENTLY")
OPERATIONAL = "OPERATIONAL"
USER_AGENT = "ClosedBusinessScout/1.0 (business contact lookup)"

# Field masks. Asking only for what we use keeps each call in the cheapest
# SKU tier that covers it. Text Search must list nextPageToken to paginate.
SCAN_MASK = ",".join(
    ["places." + f for f in
     ("id", "displayName", "formattedAddress", "location", "businessStatus", "googleMapsUri")]
    + ["nextPageToken"]
)
CITY_MASK = "places.id,places.displayName,places.viewport"
DETAILS_MASK = ("id,displayName,formattedAddress,location,businessStatus,googleMapsUri,"
                "websiteUri,movedPlaceId")
NEARBY_MASK = ",".join(
    "places." + f for f in
    ("id", "displayName", "formattedAddress", "location", "businessStatus", "googleMapsUri",
     "websiteUri", "nationalPhoneNumber", "rating", "userRatingCount", "primaryType")
)

DEFAULT_CONFIG = {
    "radius_miles": 1.0,
    "confirm_scans": 1,
    "skip_moved": True,
    "moved_radius_miles": 0.5,
    "max_api_calls_per_run": 400,
    "max_quadtree_depth": 4,
    "email_refresh_days": 30,
    "chain_blocklist": [],
    "watches": [],
    "pitch": {},
}
WATCH_DEFAULTS = {
    "enabled": True,
    "competitor_types": ["coffee_shop", "cafe"],
    "category_noun": "coffee shop",
    "exclude_chains": [],
    "bounds": None,
}
PITCH_DEFAULTS = {
    "sender_name": "Your Name",
    "agency": "Your Agency",
    "sender_address": "Your mailing address",
    "setup_fee": 600,
    "monthly_fee": 350,
    "min_ad_budget": 1000,
    "subject_template": "The {chain} at {closed_street} just closed",
    "body_template": (
        "Hi {business_name} team,\n\n"
        "The {chain} at {closed_address} is now listed on Google Maps as {closure_status_text}. "
        "It's {distance_mi} miles from you, and its regulars still need a {category_noun} nearby.\n\n"
        "I run geofenced ad campaigns. We'd show your ads on phones within {radius_miles} mile "
        "of that address, so the people who used to stop there see you instead.\n\n"
        "Proposal:\n"
        "  - ${setup_fee} one-time setup\n"
        "  - ${monthly_fee}/month ad management (static banners, optimization, reporting)\n"
        "  - Plus a ${min_ad_budget}/month minimum ad budget, paid to the ad platform\n\n"
        "Want me to put together a quick mockup?\n\n"
        "{sender_name}\n{agency}\n{sender_address}\n\n"
        "If you'd rather not hear from me, reply \"no thanks\" and I won't follow up.\n"
    ),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    place_id TEXT PRIMARY KEY,
    watch TEXT NOT NULL,
    name TEXT, address TEXT, lat REAL, lng REAL, maps_url TEXT,
    status TEXT,
    status_since TEXT,
    closed_streak INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT, last_seen TEXT,
    appeared_after_baseline INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS status_history (
    place_id TEXT NOT NULL, status TEXT, observed_at TEXT NOT NULL,
    PRIMARY KEY (place_id, observed_at)
);
CREATE TABLE IF NOT EXISTS closures (
    place_id TEXT PRIMARY KEY,
    watch TEXT NOT NULL,
    status TEXT,
    prev_status TEXT,
    detected_at TEXT,
    baseline INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'active',      -- active | reopened | moved | dismissed
    website TEXT, site_check TEXT, moved_to TEXT,
    vetted_at TEXT, competitors_checked_at TEXT
);
CREATE TABLE IF NOT EXISTS competitors (
    place_id TEXT PRIMARY KEY,
    name TEXT, address TEXT, lat REAL, lng REAL, primary_type TEXT,
    phone TEXT, website TEXT, maps_url TEXT, rating REAL, rating_count INTEGER,
    email TEXT, email_source TEXT, email_checked_at TEXT
);
CREATE TABLE IF NOT EXISTS leads (
    closure_id TEXT NOT NULL, competitor_id TEXT NOT NULL,
    distance_mi REAL, found_at TEXT,
    PRIMARY KEY (closure_id, competitor_id)
);
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch TEXT, started_at TEXT, places_seen INTEGER, api_calls INTEGER,
    complete INTEGER, baseline INTEGER
);
CREATE TABLE IF NOT EXISTS city_cache (
    city TEXT PRIMARY KEY, south REAL, west REAL, north REAL, east REAL, fetched_at TEXT
);
"""


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def days_ago(now_iso: str, days: float) -> str:
    return (dt.datetime.fromisoformat(now_iso) - dt.timedelta(days=days)).isoformat()


def miles_between(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (great-circle) distance in miles."""
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def normalize_name(name: str) -> str:
    name = name.lower().replace("&", " and ")
    name = re.sub(r"[’'`.]", "", name)
    return re.sub(r"[^a-z0-9]+", " ", name).strip()


def is_chain(name: str, blocklist: list[str]) -> bool:
    padded = f" {normalize_name(name)} "
    return any(f" {normalize_name(b)} " in padded for b in blocklist if b.strip())


class ConfigError(Exception):
    pass


class PlacesError(RuntimeError):
    pass


class PlaceNotFound(PlacesError):
    pass


class BudgetExceeded(RuntimeError):
    pass


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Rect:
    south: float
    west: float
    north: float
    east: float

    @classmethod
    def from_viewport(cls, vp: dict) -> "Rect":
        return cls(vp["low"]["latitude"], vp["low"]["longitude"],
                   vp["high"]["latitude"], vp["high"]["longitude"])

    def split(self) -> list["Rect"]:
        mlat, mlng = (self.south + self.north) / 2, (self.west + self.east) / 2
        return [Rect(self.south, self.west, mlat, mlng), Rect(self.south, mlng, mlat, self.east),
                Rect(mlat, self.west, self.north, mlng), Rect(mlat, mlng, self.north, self.east)]

    def contains(self, lat: float, lng: float) -> bool:
        return self.south <= lat <= self.north and self.west <= lng <= self.east

    def to_api(self) -> dict:
        return {"low": {"latitude": self.south, "longitude": self.west},
                "high": {"latitude": self.north, "longitude": self.east}}


def parse_place(p: dict) -> dict:
    loc = p.get("location") or {}
    return {
        "place_id": p.get("id", ""),
        "name": (p.get("displayName") or {}).get("text", ""),
        "address": p.get("formattedAddress", ""),
        "lat": loc.get("latitude"),
        "lng": loc.get("longitude"),
        "status": p.get("businessStatus") or "UNKNOWN",
        "maps_url": p.get("googleMapsUri", ""),
        "website": p.get("websiteUri", ""),
        "phone": p.get("nationalPhoneNumber", ""),
        "rating": p.get("rating"),
        "rating_count": p.get("userRatingCount"),
        "primary_type": p.get("primaryType", ""),
        "moved_place_id": p.get("movedPlaceId", ""),
    }


# --------------------------------------------------------------------------
# Google Places API (New) client
# --------------------------------------------------------------------------

class PlacesBase:
    """Counts calls and stops the run at a per-run call budget."""

    def __init__(self, max_calls: int | None = None):
        self.calls = 0
        self.max_calls = max_calls

    def _spend(self) -> None:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise BudgetExceeded(f"hit max_api_calls_per_run ({self.max_calls})")
        self.calls += 1


class PlacesClient(PlacesBase):
    def __init__(self, api_key: str, max_calls: int | None = None, timeout: float = 30,
                 retries: int = 3, page_delay: float = 0.5):
        super().__init__(max_calls)
        self.api_key = api_key
        self.timeout = timeout
        self.retries = retries
        self.page_delay = page_delay

    def _call(self, method: str, path: str, field_mask: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(self.retries + 1):
            self._spend()
            req = urllib.request.Request(PLACES_BASE + path, data=data, method=method, headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": field_mask,
            })
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode("utf-8") or "{}")
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                try:
                    detail = json.loads(detail)["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    pass
                if e.code == 404:
                    raise PlaceNotFound(path) from None
                if e.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    time.sleep(2 ** attempt)
                    continue
                raise PlacesError(f"Places API HTTP {e.code} on {path}: {detail[:400]}") from None
            except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as e:
                if attempt < self.retries:
                    time.sleep(2 ** attempt)
                    continue
                raise PlacesError(f"Places API unreachable: {e}") from None
        raise PlacesError("unreachable")  # pragma: no cover

    def text_search_pages(self, query: str, field_mask: str, rect: Rect | None = None,
                          max_pages: int = 3) -> Iterator[list[dict]]:
        """Yield up to 3 pages of 20 results (Google's cap is 60 per query)."""
        body: dict = {"textQuery": query, "pageSize": 20}
        if rect is not None:
            body["locationRestriction"] = {"rectangle": rect.to_api()}
        token = None
        for _ in range(max_pages):
            if token:
                time.sleep(self.page_delay)
                body = {**body, "pageToken": token}
            data = self._call("POST", "/places:searchText", field_mask, body)
            yield data.get("places", [])
            token = data.get("nextPageToken")
            if not token:
                return

    def nearby(self, lat: float, lng: float, radius_m: float, included_types: list[str],
               field_mask: str, max_results: int = 20) -> list[dict]:
        body = {
            "includedTypes": included_types,
            "maxResultCount": max(1, min(20, max_results)),
            "rankPreference": "DISTANCE",
            "locationRestriction": {"circle": {
                "center": {"latitude": lat, "longitude": lng},
                "radius": min(radius_m, 50000.0),
            }},
        }
        return self._call("POST", "/places:searchNearby", field_mask, body).get("places", [])

    def details(self, place_id: str, field_mask: str) -> dict:
        return self._call("GET", "/places/" + urllib.parse.quote(place_id, safe=""), field_mask)


# --------------------------------------------------------------------------
# Web pages: store-site check and business email lookup
# --------------------------------------------------------------------------

@dataclass
class Page:
    url: str
    final_url: str
    status: int
    text: str
    blocked: bool = False


class Fetcher:
    """Small HTTP GET helper that honours robots.txt and caps page size."""

    def __init__(self, timeout: float = 12, max_bytes: int = 2_000_000,
                 respect_robots: bool = True, user_agent: str = USER_AGENT):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.respect_robots = respect_robots
        self.user_agent = user_agent
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._opener = urllib.request.build_opener()

    def _open(self, url: str):
        req = urllib.request.Request(url, headers={
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        })
        return self._opener.open(req, timeout=self.timeout)

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urllib.parse.urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        rp = self._robots.get(base)
        if rp is None:
            rp = urllib.robotparser.RobotFileParser()
            try:
                with self._open(base + "/robots.txt") as r:
                    rp.parse(r.read(500_000).decode("utf-8", "replace").splitlines())
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    rp.disallow_all = True
                else:
                    rp.allow_all = True
            except Exception:
                rp.allow_all = True
            self._robots[base] = rp
        return rp.can_fetch(self.user_agent, url)

    def get(self, url: str) -> Page | None:
        if not url.lower().startswith(("http://", "https://")):
            return None
        if not self.allowed(url):
            return Page(url, url, 0, "", blocked=True)
        try:
            with self._open(url) as r:
                ctype = r.headers.get("Content-Type", "")
                body = r.read(self.max_bytes)
                text = ""
                if not ctype or "html" in ctype or "text" in ctype:
                    text = body.decode(r.headers.get_content_charset() or "utf-8", "replace")
                return Page(url, r.geturl(), r.status, text)
        except urllib.error.HTTPError as e:
            try:
                text = e.read(200_000).decode("utf-8", "replace")
            except Exception:
                text = ""
            return Page(url, e.geturl() or url, e.code, text)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, http.client.HTTPException):
            return None


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
                      r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,24}")
FILE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "avif", "ico", "css", "js", "pdf", "mp4", "woff", "woff2"}
JUNK_DOMAINS = ("example.com", "example.org", "domain.com", "email.com", "yourdomain.com",
                "yoursite.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com",
                "godaddy.com", "squarespace.com", "wix.com", "mysite.com", "address.com")
JUNK_LOCALS = {"example", "email", "name", "your", "yourname", "youremail", "username", "user",
               "someone", "test", "noreply", "no-reply", "donotreply", "do-not-reply", "firstname",
               "first.last", "john", "johndoe", "john.doe", "jane", "janedoe"}
ROLE_LOCALS = {"info", "hello", "hi", "contact", "owner", "owners", "team", "office", "orders",
               "catering", "events", "inquiries", "inquiry", "booking", "bookings", "manager",
               "general", "shop", "store", "cafe", "coffee", "howdy", "hey"}
LOW_VALUE_LOCALS = {"privacy", "legal", "abuse", "webmaster", "press", "media", "careers", "jobs",
                    "hiring", "accessibility", "ada", "dmca", "unsubscribe", "billing", "postmaster"}
FREE_MAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "aol.com",
             "me.com", "mac.com", "proton.me", "protonmail.com", "live.com", "msn.com", "ymail.com"}
PLATFORM_DOMAINS = ("instagram.com", "facebook.com", "fb.com", "tiktok.com", "twitter.com", "x.com",
                    "yelp.com", "doordash.com", "ubereats.com", "grubhub.com", "toasttab.com",
                    "chownow.com", "order.online", "google.com", "linkedin.com")
CLOSED_TEXT_RE = re.compile(
    r"permanently closed|temporarily closed|closed permanently|closed for good|"
    r"(?:this|our) (?:store|location|shop|cafe|caf\u00e9|restaurant|pharmacy) (?:is|has) (?:now )?(?:permanently )?closed|"
    r"(?:store|location) (?:is )?no longer (?:open|operating)",
    re.I,
)


def host_of(url: str) -> str:
    host = urllib.parse.urlsplit(url).netloc.lower().split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def registered_domain(host: str) -> str:
    parts = host.lower().strip(".").split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in {"co", "com", "org", "net", "gov", "edu", "ac"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def domain_matches(host: str, domains: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def cf_decode(hexstr: str) -> str:
    """Decode a Cloudflare email-protection string."""
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr) - 1, 2))
    except ValueError:
        return ""


def valid_email(e: str) -> bool:
    if not EMAIL_RE.fullmatch(e):
        return False
    local, _, domain = e.rpartition("@")
    if domain.rsplit(".", 1)[-1] in FILE_TLDS or domain_matches(domain, JUNK_DOMAINS):
        return False
    return local not in JUNK_LOCALS and not re.search(r"@\d+x\.", e)


def extract_emails(page_html: str) -> list[str]:
    """Pull public email addresses out of a page, in order of appearance."""
    text = html.unescape(page_html)
    found: list[str] = []
    for hexstr in re.findall(r'data-cfemail="([0-9a-fA-F]+)"', text):
        found.append(cf_decode(hexstr))
    for hexstr in re.findall(r"/cdn-cgi/l/email-protection#([0-9a-fA-F]+)", text):
        found.append(cf_decode(hexstr))
    for m in re.findall(r"mailto:([^\"'?\s<>]+)", text, re.I):
        found.append(urllib.parse.unquote(m))
    visible = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.I | re.S)
    visible = re.sub(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", "@", visible, flags=re.I)
    visible = re.sub(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", ".", visible, flags=re.I)
    found.extend(EMAIL_RE.findall(visible))
    out: list[str] = []
    for e in found:
        e = e.strip().strip(".").lower()
        if valid_email(e) and e not in out:
            out.append(e)
    return out


def score_email(email: str, site_domain: str) -> int:
    local, _, domain = email.rpartition("@")
    score = 0
    if site_domain and registered_domain(domain) == site_domain:
        score += 10
    elif domain in FREE_MAIL:
        score += 4
    if local in ROLE_LOCALS:
        score += 3
    if local in LOW_VALUE_LOCALS:
        score -= 6
    return score


def pick_best_email(emails: list[str], site_domain: str) -> str:
    if not emails:
        return ""
    return max(emails, key=lambda e: (score_email(e, site_domain), -emails.index(e)))


CONTACT_WORDS = [r"contact", r"about|our story|who we are", r"connect|get in touch|reach|info|visit|find us|location|wholesale|catering"]


def contact_links(page_html: str, base_url: str, limit: int = 3) -> list[str]:
    base_host = host_of(base_url)
    ranked: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for i, (href, inner) in enumerate(re.findall(
            r"<a\s[^>]*?href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", page_html, re.I | re.S)):
        url = urllib.parse.urljoin(base_url, html.unescape(href.strip()))
        if not url.startswith(("http://", "https://")) or host_of(url) != base_host:
            continue
        url = url.split("#")[0]
        if url in seen or url.rstrip("/") == base_url.rstrip("/"):
            continue
        label = (href + " " + re.sub(r"<[^>]+>", " ", inner)).lower()
        for rank, pattern in enumerate(CONTACT_WORDS):
            if re.search(pattern, label):
                ranked.append((rank, i, url))
                seen.add(url)
                break
    return [u for _, _, u in sorted(ranked)[:limit]]


def find_business_email(fetcher: Fetcher, website: str) -> tuple[str, str]:
    """Return (email, source) where source is the page it came from or why none was found."""
    host = host_of(website)
    if not host:
        return "", "no website listed"
    if domain_matches(host, PLATFORM_DOMAINS):
        return "", f"website is a {registered_domain(host)} page (look up manually)"
    page = fetcher.get(website)
    if page is None:
        return "", "website unreachable"
    if page.blocked:
        return "", "robots.txt disallows lookup"
    if page.status >= 400:
        return "", f"website returned HTTP {page.status}"
    site_domain = registered_domain(host_of(page.final_url) or host)
    sources: dict[str, str] = {e: page.final_url for e in extract_emails(page.text)}
    checked = 1
    if not any(score_email(e, site_domain) > 0 for e in sources):
        for link in contact_links(page.text, page.final_url):
            sub = fetcher.get(link)
            checked += 1
            if sub is None or sub.blocked or sub.status >= 400:
                continue
            for e in extract_emails(sub.text):
                sources.setdefault(e, sub.final_url)
            if any(score_email(e, site_domain) > 0 for e in sources):
                break
    best = pick_best_email(list(sources), site_domain)
    if best:
        return best, sources[best]
    return "", f"no email on site ({checked} page{'s' if checked != 1 else ''} checked)"


def check_store_site(fetcher: Fetcher, url: str) -> str:
    """Second opinion on a closure from the store's own page. A hint for review, not proof."""
    if not url:
        return "no store page listed"
    page = fetcher.get(url)
    if page is None:
        return "store page unreachable"
    if page.blocked:
        return "robots.txt disallows check"
    if page.status in (404, 410):
        return f"store page returns HTTP {page.status} (supports closure)"
    if page.status >= 400:
        return f"store page returns HTTP {page.status}"
    if CLOSED_TEXT_RE.search(re.sub(r"<[^>]+>", " ", page.text)):
        return "store page mentions closure (supports closure)"
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(page.final_url)
    if (host_of(url), a.path.rstrip("/")) != (host_of(page.final_url), b.path.rstrip("/")):
        return "store page redirects elsewhere (check manually)"
    return "store page still live (check manually)"


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

def load_config(path: Path | None) -> dict:
    if path is None:
        path = HERE / "config.json"
        if not path.exists():
            path = HERE / "config.example.json"
            log(f"No config.json found; using {path.name}. Copy it to config.json to customize.")
    try:
        raw = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise ConfigError(f"Config file not found: {path}") from None
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}") from None
    return normalize_config(raw)


def normalize_config(raw: dict) -> dict:
    cfg = {**DEFAULT_CONFIG, **{k: v for k, v in raw.items() if not k.startswith("_")}}
    cfg["pitch"] = {**PITCH_DEFAULTS, **raw.get("pitch", {})}
    watches = []
    for i, w in enumerate(raw.get("watches", [])):
        w = {**WATCH_DEFAULTS, **{k: v for k, v in w.items() if not k.startswith("_")}}
        for key in ("name", "city", "chain"):
            if not w.get(key):
                raise ConfigError(f"watches[{i}] is missing '{key}'")
        w.setdefault("chain_query", w["chain"])
        w.setdefault("chain_name_regex", r"\b" + re.escape(w["chain"]) + r"\b")
        try:
            w["_name_re"] = re.compile(w["chain_name_regex"], re.I)
        except re.error as e:
            raise ConfigError(f"watches[{i}].chain_name_regex is invalid: {e}") from None
        if w["bounds"] is not None and len(w["bounds"]) != 4:
            raise ConfigError(f"watches[{i}].bounds must be [south, west, north, east]")
        watches.append(w)
    names = [w["name"] for w in watches]
    if len(names) != len(set(names)):
        raise ConfigError("watch names must be unique")
    cfg["watches"] = watches
    return cfg


# --------------------------------------------------------------------------
# The scout
# --------------------------------------------------------------------------

def open_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


class SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


class Scout:
    def __init__(self, config: dict, db: sqlite3.Connection, client: PlacesBase,
                 fetcher: Fetcher | None = None, now: str | None = None):
        self.cfg = config
        self.db = db
        self.client = client
        self.fetcher = fetcher or Fetcher()
        self.now = now or utcnow()
        self.watches = {w["name"]: w for w in config["watches"]}

    # ---- scanning --------------------------------------------------------

    def city_bounds(self, w: dict) -> Rect:
        if w.get("bounds"):
            return Rect(*map(float, w["bounds"]))
        row = self.db.execute("SELECT * FROM city_cache WHERE city = ? AND fetched_at >= ?",
                              (w["city"], days_ago(self.now, 30))).fetchone()
        if row:
            return Rect(row["south"], row["west"], row["north"], row["east"])
        first_page = next(self.client.text_search_pages(w["city"], CITY_MASK, max_pages=1), [])
        if not first_page or "viewport" not in first_page[0]:
            raise ConfigError(f"Couldn't find map bounds for {w['city']!r}. "
                              "Set \"bounds\": [south, west, north, east] on the watch.")
        rect = Rect.from_viewport(first_page[0]["viewport"])
        self.db.execute("INSERT OR REPLACE INTO city_cache VALUES (?,?,?,?,?,?)",
                        (w["city"], rect.south, rect.west, rect.north, rect.east, self.now))
        return rect

    def _search_area(self, w: dict, rect: Rect, seen: dict, depth: int) -> None:
        """Text-search the rectangle; split it in four while results hit Google's 60 cap."""
        raw = 0
        last_page_matched = False
        for page in self.client.text_search_pages(w["chain_query"], SCAN_MASK, rect):
            raw += len(page)
            matched = [p for p in map(parse_place, page)
                       if w["_name_re"].search(p["name"]) and p["lat"] is not None
                       and rect.contains(p["lat"], p["lng"])]
            for p in matched:
                seen[p["place_id"]] = p
            last_page_matched = bool(matched)
            if not matched:
                break  # results have drifted to other businesses
        if raw >= 60 and last_page_matched and depth < self.cfg["max_quadtree_depth"]:
            for sub in rect.split():
                self._search_area(w, sub, seen, depth + 1)

    def scan_watch(self, w: dict, include_existing: bool = False) -> list[str]:
        """Scan one chain in one city. Returns place IDs of newly detected closures."""
        baseline = self.db.execute("SELECT 1 FROM scans WHERE watch = ? AND complete = 1",
                                   (w["name"],)).fetchone() is None
        calls_before = self.client.calls
        seen: dict[str, dict] = {}
        complete = True
        new: list[str] = []
        try:
            self._search_area(w, self.city_bounds(w), seen, 0)
        except BudgetExceeded as e:
            complete = False
            log(f"  [{w['name']}] scan stopped early: {e}")
        for p in seen.values():
            cid = self._observe(w, p, baseline)
            if cid:
                new.append(cid)
        if complete:
            try:
                new += self._check_missing(w, set(seen))
            except BudgetExceeded as e:
                complete = False
                log(f"  [{w['name']}] missing-store check stopped early: {e}")
        if include_existing:
            new += self._adopt_existing_closures(w)
        self.db.execute(
            "INSERT INTO scans (watch, started_at, places_seen, api_calls, complete, baseline) "
            "VALUES (?,?,?,?,?,?)",
            (w["name"], self.now, len(seen), self.client.calls - calls_before, int(complete), int(baseline)))
        self.db.commit()
        note = " (baseline: recording current statuses)" if baseline else ""
        log(f"  [{w['name']}] {len(seen)} locations found, {len(new)} new closure(s){note}")
        return new

    def _observe(self, w: dict, p: dict, baseline: bool) -> str | None:
        status = p["status"]
        closed = status in CLOSED
        row = self.db.execute("SELECT * FROM places WHERE place_id = ?", (p["place_id"],)).fetchone()
        if row is None:
            self.db.execute(
                "INSERT INTO places (place_id, watch, name, address, lat, lng, maps_url, status, "
                "status_since, closed_streak, first_seen, last_seen, appeared_after_baseline) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (p["place_id"], w["name"], p["name"], p["address"], p["lat"], p["lng"], p["maps_url"],
                 status, self.now, int(closed), self.now, self.now, int(not baseline)))
            self.db.execute("INSERT OR IGNORE INTO status_history VALUES (?,?,?)",
                            (p["place_id"], status, self.now))
            return None

        prev = row["status"]
        changed = status != prev
        self.db.execute(
            "UPDATE places SET name = ?, address = ?, lat = ?, lng = ?, maps_url = ?, status = ?, "
            "status_since = ?, closed_streak = ?, last_seen = ? WHERE place_id = ?",
            (p["name"] or row["name"], p["address"] or row["address"],
             p["lat"] if p["lat"] is not None else row["lat"],
             p["lng"] if p["lng"] is not None else row["lng"],
             p["maps_url"] or row["maps_url"], status,
             self.now if changed else row["status_since"],
             row["closed_streak"] + 1 if closed else 0, self.now, p["place_id"]))
        if changed:
            self.db.execute("INSERT OR IGNORE INTO status_history VALUES (?,?,?)",
                            (p["place_id"], status, self.now))

        closure = self.db.execute("SELECT * FROM closures WHERE place_id = ?", (p["place_id"],)).fetchone()
        if closed and prev not in CLOSED:
            if closure is None:
                self.db.execute(
                    "INSERT INTO closures (place_id, watch, status, prev_status, detected_at) VALUES (?,?,?,?,?)",
                    (p["place_id"], w["name"], status, prev, self.now))
                return p["place_id"]
            if closure["state"] == "reopened":
                self.db.execute(
                    "UPDATE closures SET state = 'active', status = ?, prev_status = ?, detected_at = ?, "
                    "vetted_at = NULL WHERE place_id = ?", (status, prev, self.now, p["place_id"]))
                return p["place_id"]
        elif closed and closure is not None:
            self.db.execute("UPDATE closures SET status = ? WHERE place_id = ?", (status, p["place_id"]))
        elif not closed and prev in CLOSED and closure is not None and closure["state"] == "active":
            self.db.execute("UPDATE closures SET state = 'reopened', status = ? WHERE place_id = ?",
                            (status, p["place_id"]))
            log(f"  {row['name']} at {row['address']} reopened")
        return None

    def _check_missing(self, w: dict, seen_ids: set[str]) -> list[str]:
        """Stores that dropped out of search results: ask Place Details what happened."""
        rows = self.db.execute(
            "SELECT * FROM places WHERE watch = ? AND status NOT IN ('CLOSED_PERMANENTLY', 'NOT_FOUND')",
            (w["name"],)).fetchall()
        new: list[str] = []
        for row in rows:
            if row["place_id"] in seen_ids:
                continue
            try:
                p = parse_place(self.client.details(row["place_id"], DETAILS_MASK))
            except PlaceNotFound:
                self.db.execute("UPDATE places SET status = 'NOT_FOUND', status_since = ?, last_seen = ? "
                                "WHERE place_id = ?", (self.now, self.now, row["place_id"]))
                self.db.execute("INSERT OR IGNORE INTO status_history VALUES (?,?,?)",
                                (row["place_id"], "NOT_FOUND", self.now))
                continue
            p["place_id"] = row["place_id"]
            cid = self._observe(w, p, baseline=False)
            if cid:
                new.append(cid)
        return new

    def _adopt_existing_closures(self, w: dict) -> list[str]:
        rows = self.db.execute(
            "SELECT p.place_id, p.status FROM places p LEFT JOIN closures c ON c.place_id = p.place_id "
            "WHERE p.watch = ? AND p.status IN (?, ?) AND c.place_id IS NULL",
            (w["name"], *CLOSED)).fetchall()
        for r in rows:
            self.db.execute(
                "INSERT INTO closures (place_id, watch, status, prev_status, detected_at, baseline) "
                "VALUES (?,?,?,NULL,?,1)", (r["place_id"], w["name"], r["status"], self.now))
        return [r["place_id"] for r in rows]

    # ---- vetting -----------------------------------------------------------

    def vet_pending(self) -> None:
        """For each new closure: did it move? What does the store's own page say?"""
        rows = self.db.execute(
            "SELECT c.*, p.name, p.address, p.lat, p.lng FROM closures c JOIN places p USING (place_id) "
            "WHERE c.state = 'active' AND c.vetted_at IS NULL").fetchall()
        for c in rows:
            w = self.watches.get(c["watch"])
            if w is None:
                continue
            try:
                d = parse_place(self.client.details(c["place_id"], DETAILS_MASK))
            except PlaceNotFound:
                d = parse_place({})
            moved_to = self._moved_to(w, c, d.get("moved_place_id", ""))
            site_check = check_store_site(self.fetcher, d["website"])
            state = "moved" if moved_to and self.cfg["skip_moved"] else "active"
            self.db.execute(
                "UPDATE closures SET website = ?, site_check = ?, moved_to = ?, state = ?, vetted_at = ? "
                "WHERE place_id = ?", (d["website"], site_check, moved_to, state, self.now, c["place_id"]))
            self.db.commit()
            verdict = f"moved -> {moved_to}" if moved_to else site_check
            log(f"  closure: {c['name']}, {c['address']} [{c['status']}] - {verdict}")

    def _moved_to(self, w: dict, c: sqlite3.Row, moved_place_id: str) -> str:
        if moved_place_id:
            r = self.db.execute("SELECT name, address FROM places WHERE place_id = ?",
                                (moved_place_id,)).fetchone()
            return f"{r['name']}, {r['address']}" if r else f"place {moved_place_id} (per Google)"
        if c["lat"] is None:
            return ""
        # Heuristic: a new location of the same chain opened close by.
        for r in self.db.execute(
                "SELECT * FROM places WHERE watch = ? AND place_id != ? AND appeared_after_baseline = 1 "
                "AND status = ? AND first_seen >= ?",
                (w["name"], c["place_id"], OPERATIONAL, days_ago(self.now, 60))):
            if r["lat"] is not None and miles_between(c["lat"], c["lng"], r["lat"], r["lng"]) <= self.cfg["moved_radius_miles"]:
                return f"possibly {r['name']}, {r['address']} (new nearby location)"
        return ""

    def dismiss(self, place_id: str) -> bool:
        cur = self.db.execute("UPDATE closures SET state = 'dismissed' WHERE place_id = ?", (place_id,))
        self.db.commit()
        return cur.rowcount > 0

    # ---- leads -------------------------------------------------------------

    def find_competitors_pending(self) -> int:
        rows = self.db.execute(
            "SELECT c.place_id, c.watch, p.name, p.lat, p.lng FROM closures c JOIN places p USING (place_id) "
            "WHERE c.state = 'active' AND c.vetted_at IS NOT NULL AND c.competitors_checked_at IS NULL "
            "AND (p.closed_streak >= ? OR c.baseline = 1)", (self.cfg["confirm_scans"],)).fetchall()
        radius_m = self.cfg["radius_miles"] * METERS_PER_MILE
        found = 0
        for c in rows:
            w = self.watches.get(c["watch"])
            if w is None or c["lat"] is None:
                continue
            blocklist = list(self.cfg["chain_blocklist"]) + list(w["exclude_chains"]) + [w["chain"]]
            results = self.client.nearby(c["lat"], c["lng"], radius_m, w["competitor_types"], NEARBY_MASK)
            kept = 0
            for k in map(parse_place, results):
                if (not k["place_id"] or k["place_id"] == c["place_id"] or k["lat"] is None
                        or k["status"] not in (OPERATIONAL, "UNKNOWN")
                        or w["_name_re"].search(k["name"]) or is_chain(k["name"], blocklist)):
                    continue
                dist = miles_between(c["lat"], c["lng"], k["lat"], k["lng"])
                if dist > self.cfg["radius_miles"] + 0.01:
                    continue
                self.db.execute(
                    "INSERT INTO competitors (place_id, name, address, lat, lng, primary_type, phone, website, "
                    "maps_url, rating, rating_count) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(place_id) DO UPDATE SET name=excluded.name, address=excluded.address, "
                    "phone=excluded.phone, website=excluded.website, maps_url=excluded.maps_url, "
                    "rating=excluded.rating, rating_count=excluded.rating_count",
                    (k["place_id"], k["name"], k["address"], k["lat"], k["lng"], k["primary_type"],
                     k["phone"], k["website"], k["maps_url"], k["rating"], k["rating_count"]))
                cur = self.db.execute("INSERT OR IGNORE INTO leads VALUES (?,?,?,?)",
                                      (c["place_id"], k["place_id"], round(dist, 2), self.now))
                found += cur.rowcount
                kept += 1
            self.db.execute("UPDATE closures SET competitors_checked_at = ? WHERE place_id = ?",
                            (self.now, c["place_id"]))
            self.db.commit()
            log(f"  {c['name']}: {len(results)} nearby {'/'.join(w['competitor_types'])}, "
                f"{kept} independent within {self.cfg['radius_miles']:g} mi")
        return found

    def enrich_emails(self) -> int:
        cutoff = days_ago(self.now, self.cfg["email_refresh_days"])
        rows = self.db.execute(
            "SELECT DISTINCT k.* FROM competitors k JOIN leads l ON l.competitor_id = k.place_id "
            "JOIN closures c ON c.place_id = l.closure_id WHERE c.state = 'active' AND "
            "(k.email_checked_at IS NULL OR (COALESCE(k.email, '') = '' AND k.email_checked_at < ?))",
            (cutoff,)).fetchall()
        hits = 0
        for k in rows:
            email, source = find_business_email(self.fetcher, k["website"] or "")
            hits += bool(email)
            self.db.execute("UPDATE competitors SET email = ?, email_source = ?, email_checked_at = ? "
                            "WHERE place_id = ?", (email, source, self.now, k["place_id"]))
            self.db.commit()
        if rows:
            log(f"  emails: found {hits} of {len(rows)} checked")
        return hits

    # ---- output ------------------------------------------------------------

    def export(self, out_dir: Path) -> dict:
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = self.db.execute("""
            SELECT l.found_at, l.distance_mi, c.watch, c.status AS closure_status, c.detected_at,
                   c.baseline, c.site_check, c.place_id AS closure_id,
                   p.name AS closed_name, p.address AS closed_address, p.maps_url AS closed_maps_url,
                   k.place_id AS lead_id, k.name AS lead_name, k.address AS lead_address,
                   k.email, k.email_source, k.phone, k.website, k.rating, k.rating_count,
                   k.maps_url AS lead_maps_url
            FROM leads l
            JOIN closures c ON c.place_id = l.closure_id
            JOIN places p ON p.place_id = c.place_id
            JOIN competitors k ON k.place_id = l.competitor_id
            WHERE c.state = 'active'
            ORDER BY c.detected_at DESC, p.name, l.distance_mi
        """).fetchall()

        lead_cols = [
            ("found_at", "found_at"), ("chain", None), ("closed_store", "closed_name"),
            ("closed_address", "closed_address"), ("closure_status", "closure_status"),
            ("closure_detected", None), ("site_check", "site_check"),
            ("lead_business", "lead_name"), ("lead_address", "lead_address"),
            ("distance_mi", "distance_mi"), ("email", "email"), ("email_source", "email_source"),
            ("phone", "phone"), ("website", "website"), ("rating", "rating"),
            ("reviews", "rating_count"), ("lead_maps_url", "lead_maps_url"),
            ("closed_store_maps_url", "closed_maps_url"),
        ]
        with open(out_dir / "leads.csv", "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow([c for c, _ in lead_cols])
            for r in rows:
                w = self.watches.get(r["watch"], {})
                derived = {
                    "chain": w.get("chain", r["watch"]),
                    "closure_detected": ("already closed at first scan" if r["baseline"]
                                         else r["detected_at"][:10]),
                }
                wr.writerow([derived[c] if src is None else (r[src] if r[src] is not None else "")
                             for c, src in lead_cols])

        closures = self.db.execute("""
            SELECT c.*, p.name, p.address, p.maps_url,
                   (SELECT COUNT(*) FROM leads l WHERE l.closure_id = c.place_id) AS leads
            FROM closures c JOIN places p USING (place_id) ORDER BY c.detected_at DESC
        """).fetchall()
        with open(out_dir / "closures.csv", "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["detected", "watch", "store", "address", "status", "previous_status", "state",
                         "site_check", "moved_to", "leads", "place_id", "maps_url"])
            for c in closures:
                wr.writerow([c["detected_at"][:10], c["watch"], c["name"], c["address"], c["status"],
                             c["prev_status"] or ("(first scan)" if c["baseline"] else ""), c["state"],
                             c["site_check"] or "", c["moved_to"] or "", c["leads"], c["place_id"],
                             c["maps_url"] or ""])

        drafts = self._write_drafts(out_dir / "drafts", rows)
        return {"leads": len(rows), "closures": len(closures), "drafts": drafts}

    def _write_drafts(self, drafts_dir: Path, rows: list[sqlite3.Row]) -> int:
        drafts_dir.mkdir(parents=True, exist_ok=True)
        for old in drafts_dir.glob("*.txt"):
            old.unlink()
        nearest: dict[str, sqlite3.Row] = {}
        for r in rows:
            if r["lead_id"] not in nearest or r["distance_mi"] < nearest[r["lead_id"]]["distance_mi"]:
                nearest[r["lead_id"]] = r
        pitch = self.cfg["pitch"]
        used: set[str] = set()
        for r in nearest.values():
            w = self.watches.get(r["watch"], {})
            fields = SafeDict(pitch)
            for key in ("setup_fee", "monthly_fee", "min_ad_budget"):
                v = pitch.get(key)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    fields[key] = f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}"
            fields.update({
                "business_name": r["lead_name"],
                "chain": w.get("chain", r["watch"]),
                "closed_address": r["closed_address"],
                "closed_street": (r["closed_address"] or "").split(",")[0],
                "closure_status_text": ("permanently closed" if r["closure_status"] == "CLOSED_PERMANENTLY"
                                        else "temporarily closed"),
                "distance_mi": f"{r['distance_mi']:.1f}",
                "radius_miles": f"{self.cfg['radius_miles']:g}",
                "category_noun": w.get("category_noun", "business"),
            })
            subject = pitch["subject_template"].format_map(fields)
            body = pitch["body_template"].format_map(fields)
            to = r["email"] or f"(no email found: {r['email_source'] or 'not checked'}; website {r['website'] or 'none'})"
            header = (f"To: {to}\nSubject: {subject}\n"
                      f"# Review before sending. Closure check: {r['site_check'] or 'n/a'}\n"
                      f"# Lead: {r['lead_address']} | {r['phone'] or 'no phone'} | {r['lead_maps_url'] or ''}\n\n")
            slug = re.sub(r"[^a-z0-9]+", "-", normalize_name(r["lead_name"])).strip("-")[:60] or "lead"
            name, n = slug, 2
            while name in used:
                name, n = f"{slug}-{n}", n + 1
            used.add(name)
            (drafts_dir / f"{name}.txt").write_text(header + body, encoding="utf-8")
        return len(nearest)

    def status_report(self) -> str:
        lines = []
        for w in self.cfg["watches"]:
            counts = dict(self.db.execute(
                "SELECT status, COUNT(*) FROM places WHERE watch = ? GROUP BY status", (w["name"],)).fetchall())
            last = self.db.execute("SELECT started_at FROM scans WHERE watch = ? ORDER BY id DESC LIMIT 1",
                                   (w["name"],)).fetchone()
            lines.append(f"{w['name']} ({w['chain']} in {w['city']}){'' if w['enabled'] else ' [disabled]'}")
            lines.append(f"  last scan: {last[0] if last else 'never'}")
            lines.append("  locations: " + (", ".join(f"{k.lower()}={v}" for k, v in sorted(counts.items())) or "none yet"))
        lines.append("")
        lines.append("Closures:")
        rows = self.db.execute("""
            SELECT c.*, p.name, p.address,
                   (SELECT COUNT(*) FROM leads l WHERE l.closure_id = c.place_id) AS n
            FROM closures c JOIN places p USING (place_id) ORDER BY c.detected_at DESC LIMIT 25""").fetchall()
        for c in rows or []:
            lines.append(f"  {c['detected_at'][:10]}  {c['state']:<9} {c['status']:<19} {c['name']}, "
                         f"{c['address']}  ({c['n']} leads)  id={c['place_id']}")
        if not rows:
            lines.append("  none yet")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def run_pipeline(scout: Scout, steps: set[str], include_existing: bool, out_dir: Path) -> int:
    try:
        if "scan" in steps:
            for w in scout.cfg["watches"]:
                if w["enabled"]:
                    scout.scan_watch(w, include_existing=include_existing)
        if "leads" in steps:
            scout.vet_pending()
            n = scout.find_competitors_pending()
            log(f"  {n} new lead(s)")
        if "email" in steps:
            scout.enrich_emails()
    except BudgetExceeded as e:
        log(f"Stopped: {e}. Raise max_api_calls_per_run or run again later to continue.")
    finally:
        scout.db.commit()
    if "export" in steps:
        summary = scout.export(out_dir)
        log(f"Wrote {out_dir / 'leads.csv'} ({summary['leads']} leads), closures.csv "
            f"({summary['closures']}), {summary['drafts']} draft(s) in {out_dir / 'drafts'}")
    log(f"Places API calls this run: {scout.client.calls}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Find chain-store closures and nearby independent businesses to pitch.")
    ap.add_argument("--config", type=Path, help="config file (default: config.json, else config.example.json)")
    ap.add_argument("--db", type=Path, default=HERE / "data" / "scout.db", help="state database")
    ap.add_argument("--out", type=Path, default=HERE / "out", help="output folder for CSVs and drafts")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_text in [("run", "scan, find leads, look up emails, export (the nightly job)"),
                            ("scan", "only scan chains and record closures"),
                            ("leads", "vet closures and find nearby independents, then look up emails")]:
        p = sub.add_parser(name, help=help_text)
        if name in ("run", "scan"):
            p.add_argument("--include-existing-closures", action="store_true",
                           help="also treat stores that are already closed as closures (handy on the first run)")
        if name in ("run", "leads"):
            p.add_argument("--no-email", action="store_true", help="skip the website email lookup")
    sub.add_parser("export", help="rewrite leads.csv, closures.csv and drafts from the database")
    sub.add_parser("status", help="summarize what's in the database")
    d = sub.add_parser("dismiss", help="mark a closure as a false alarm so it stops producing leads")
    d.add_argument("place_id")
    args = ap.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as e:
        log(f"Config error: {e}")
        return 2
    db = open_db(args.db)

    needs_api = args.cmd in ("run", "scan", "leads")
    key = os.environ.get("GOOGLE_PLACES_API_KEY") or os.environ.get("GOOGLE_MAPS_API_KEY")
    if needs_api and not key:
        log("Set GOOGLE_PLACES_API_KEY to a Google Maps Platform key with the Places API (New) enabled.")
        return 2
    client: PlacesBase = PlacesClient(key, max_calls=cfg["max_api_calls_per_run"]) if key else PlacesBase()
    scout = Scout(cfg, db, client)

    if args.cmd == "status":
        print(scout.status_report())
        return 0
    if args.cmd == "dismiss":
        ok = scout.dismiss(args.place_id)
        log("Dismissed." if ok else "No closure with that place ID.")
        if ok:
            scout.export(args.out)
        return 0 if ok else 1

    steps = {"run": {"scan", "leads", "email", "export"}, "scan": {"scan", "export"},
             "leads": {"leads", "email", "export"}, "export": {"export"}}[args.cmd]
    if getattr(args, "no_email", False):
        steps.discard("email")
    try:
        return run_pipeline(scout, steps, getattr(args, "include_existing_closures", False), args.out)
    except (PlacesError, ConfigError) as e:
        log(f"Error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
