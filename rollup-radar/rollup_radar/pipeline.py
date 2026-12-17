"""Glue: scan a domain list, enrich the hits, score them, keep the sheet."""

from __future__ import annotations

import datetime as dt
import sys

from . import enrich, store
from .match import Match, match_domain, scan
from .score import score


def log(msg: str):
    print(msg, file=sys.stderr, flush=True)


def _match_from_row(row) -> Match | None:
    return match_domain(row["domain"], tlds=None)


def rescore(db, domains=None, until: str | None = None):
    """Recompute scores from stored evidence (cheap: no network)."""
    hot = store.hot_trades(db, until=until)
    for row in db.execute("SELECT * FROM candidates").fetchall():
        if domains is not None and row["domain"] not in domains:
            continue
        m = _match_from_row(row)
        if not m:
            continue
        s, reasons, verified = score(m, store.load_rdap(row), store.load_filings(db, m.domain), hot)
        store.save_score(db, m.domain, s, reasons, verified)
    db.commit()
    return hot


def enrich_one(db, client, m: Match, rdap: bool = True, edgar: bool = True,
               since: dt.date | None = None):
    if rdap:
        try:
            info = enrich.rdap_lookup(client, m.domain)
            if info.get("status") == "ok":
                store.save_rdap(db, m.domain, info)
        except Exception as e:  # keep going: one bad lookup should not stop a run
            log(f"  rdap {m.domain}: {e}")
    if edgar and m.brand:
        try:
            created = db.execute("SELECT created FROM candidates WHERE domain = ?",
                                 (m.domain,)).fetchone()
            start = since
            if not start and created and created["created"]:
                start = dt.date.fromisoformat(created["created"]) - dt.timedelta(days=365)
            store.save_filings(db, m.domain, enrich.edgar_lookup(client, m, since=start))
        except Exception as e:
            log(f"  edgar {m.domain}: {e}")
    db.commit()


def run_scan(db, client, names: list[str], scan_date: str, source: str,
             tlds=("com",), do_enrich: bool = True, rdap: bool = True,
             edgar: bool = True, limit: int | None = None) -> list[Match]:
    matches = list(scan(names, tlds))
    log(f"Loaded {len(names):,} domains from {source}; {len(matches)} look like a roll-up name.")
    for m in matches:
        store.upsert_candidate(db, m, scan_date)
    store.record_scan(db, scan_date, source, len(names), len(matches))
    db.commit()

    # Score on the name alone first, so enrichment starts with the best leads.
    rescore(db, {m.domain for m in matches}, until=scan_date)
    if do_enrich:
        scored = {r["domain"]: r["score"] for r in db.execute(
            "SELECT domain, score FROM candidates WHERE first_seen = ?", (scan_date,))}
        todo = sorted((m for m in matches if m.brand), key=lambda m: -(scored.get(m.domain) or 0))
        if limit:
            todo = todo[:limit]
        for i, m in enumerate(todo, 1):
            log(f"  [{i}/{len(todo)}] checking {m.domain}")
            enrich_one(db, client, m, rdap=rdap, edgar=edgar)
        rescore(db, until=scan_date)
    return matches


def recheck(db, client, max_age_days: int = 365, every_days: int = 7, min_score: int = 4,
            limit: int | None = None):
    """Ask EDGAR again about older candidates: the Form D comes later."""
    rows = store.due_for_recheck(db, max_age_days, every_days, min_score)
    if limit:
        rows = rows[:limit]
    log(f"Re-checking {len(rows)} earlier candidates against EDGAR.")
    for row in rows:
        m = _match_from_row(row)
        if m:
            enrich_one(db, client, m, rdap=False, edgar=True)
    rescore(db)
    return len(rows)


def check_domains(db, client, domains: list[str], today: str) -> list[dict]:
    """Ad-hoc lookup of specific domains, e.g. one you spotted yourself."""
    out = []
    for d in domains:
        m = match_domain(d, tlds=None)
        if not m:
            log(f"{d}: does not look like <brand><trade><suffix>; skipping")
            continue
        store.upsert_candidate(db, m, today)
        enrich_one(db, client, m)
        out.append(m.domain)
    rescore(db, set(out))
    return out
