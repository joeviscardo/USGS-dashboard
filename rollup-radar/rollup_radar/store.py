"""The running sheet: every candidate ever flagged, kept in SQLite."""

from __future__ import annotations

import csv
import datetime as dt
import json
import sqlite3
from pathlib import Path

from .match import Match

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
    scan_date TEXT PRIMARY KEY,   -- the date of the domain list
    source TEXT,
    total INTEGER,
    flagged INTEGER,
    ran_at TEXT
);
CREATE TABLE IF NOT EXISTS candidates (
    domain TEXT PRIMARY KEY,
    first_seen TEXT,              -- date of the list it appeared in
    trade TEXT, brand TEXT, token TEXT, filler TEXT, suffix TEXT,
    name_guess TEXT, initials TEXT,
    created TEXT, registrar TEXT, registrant TEXT, nameservers TEXT,
    rdap_checked TEXT, edgar_checked TEXT,
    score INTEGER, reasons TEXT, verified INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS filings (
    domain TEXT, adsh TEXT, cik TEXT, entity TEXT, match TEXT,
    file_date TEXT, form TEXT, industry TEXT, fund_type TEXT,
    amount_offered INTEGER, amount_sold INTEGER, first_sale TEXT,
    location TEXT, persons TEXT, url TEXT,
    PRIMARY KEY (domain, adsh)
);
CREATE INDEX IF NOT EXISTS idx_cand_seen ON candidates(first_seen);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def record_scan(db, scan_date: str, source: str, total: int, flagged: int):
    db.execute(
        "INSERT OR REPLACE INTO scans VALUES (?, ?, ?, ?, ?)",
        (scan_date, source, total, flagged, dt.datetime.now().isoformat(timespec="seconds")),
    )
    db.commit()


def upsert_candidate(db, m: Match, first_seen: str):
    """Insert a new candidate; an existing one keeps its first_seen date."""
    db.execute(
        """INSERT INTO candidates (domain, first_seen, trade, brand, token, filler,
               suffix, name_guess, initials)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(domain) DO NOTHING""",
        (m.domain, first_seen, m.trade, m.brand, m.token, m.filler, m.suffix,
         m.name_guess, m.initials),
    )


def save_rdap(db, domain: str, info: dict):
    db.execute(
        """UPDATE candidates SET created = ?, registrar = ?, registrant = ?,
               nameservers = ?, rdap_checked = ? WHERE domain = ?""",
        (info.get("created"), info.get("registrar"), info.get("registrant"),
         ",".join(info.get("nameservers") or []), dt.date.today().isoformat(), domain),
    )


def save_filings(db, domain: str, filings: list[dict]):
    for f in filings:
        db.execute(
            """INSERT OR REPLACE INTO filings VALUES
               (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (domain, f["adsh"], f["cik"], f.get("entity"), f["match"], f.get("file_date"),
             f.get("form"), f.get("industry"), f.get("fund_type"), f.get("amount_offered"),
             f.get("amount_sold"), f.get("first_sale"), f.get("location"),
             json.dumps(f.get("persons") or []), f.get("url")),
        )
    db.execute("UPDATE candidates SET edgar_checked = ? WHERE domain = ?",
               (dt.date.today().isoformat(), domain))


def save_score(db, domain: str, score: int, reasons: list[str], verified: bool):
    db.execute("UPDATE candidates SET score = ?, reasons = ?, verified = ? WHERE domain = ?",
               (score, json.dumps(reasons), int(verified), domain))


def load_rdap(row) -> dict | None:
    if not row["rdap_checked"]:
        return None
    return {"status": "ok", "created": row["created"], "registrar": row["registrar"],
            "registrant": row["registrant"],
            "nameservers": (row["nameservers"] or "").split(",") if row["nameservers"] else []}


def load_filings(db, domain: str) -> list[dict]:
    rows = db.execute(
        "SELECT * FROM filings WHERE domain = ? ORDER BY match != 'name', file_date DESC",
        (domain,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["persons"] = json.loads(d["persons"] or "[]")
        out.append(d)
    return out


def due_for_recheck(db, max_age_days: int = 365, every_days: int = 7,
                    min_score: int = 4) -> list[sqlite3.Row]:
    """Candidates worth asking EDGAR about again.

    The domain usually comes months before the Form D, so a name flagged
    today should keep getting checked for a while.
    """
    today = dt.date.today()
    oldest = (today - dt.timedelta(days=max_age_days)).isoformat()
    stale = (today - dt.timedelta(days=every_days)).isoformat()
    return db.execute(
        """SELECT * FROM candidates
           WHERE first_seen >= ? AND brand != '' AND COALESCE(score, 0) >= ?
             AND (edgar_checked IS NULL OR edgar_checked <= ?)
           ORDER BY score DESC, first_seen DESC""",
        (oldest, min_score, stale),
    ).fetchall()


def week_of(day: str) -> str:
    """Monday of the ISO week that contains `day`."""
    d = dt.date.fromisoformat(day)
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def trade_weeks(db, weeks: int = 12, until: str | None = None) -> dict:
    """{trade: {week_monday: count}} over the last `weeks` weeks."""
    end = dt.date.fromisoformat(until) if until else dt.date.today()
    start = end - dt.timedelta(weeks=weeks)
    out: dict[str, dict[str, int]] = {}
    for r in db.execute(
        "SELECT trade, first_seen FROM candidates WHERE first_seen > ?", (start.isoformat(),)
    ):
        wk = week_of(r["first_seen"])
        out.setdefault(r["trade"], {}).setdefault(wk, 0)
        out[r["trade"]][wk] += 1
    return out


def trade_counts(db, start: dt.date, end: dt.date) -> dict[str, int]:
    """{trade: names first seen in [start, end]}."""
    return {r["trade"]: r["n"] for r in db.execute(
        "SELECT trade, COUNT(*) n FROM candidates WHERE first_seen BETWEEN ? AND ? GROUP BY trade",
        (start.isoformat(), end.isoformat()),
    )}


def hot_trades(db, until: str | None = None, ratio: float = 2.0, floor: int = 3) -> set[str]:
    """Trades whose last 7 days ran at least `ratio`x their weekly pace over
    the 28 days before that (and at least `floor` names)."""
    end = dt.date.fromisoformat(until) if until else dt.date.today()
    recent = trade_counts(db, end - dt.timedelta(days=6), end)
    prior = trade_counts(db, end - dt.timedelta(days=34), end - dt.timedelta(days=7))
    return {
        t for t, n in recent.items()
        if n >= floor and n >= ratio * max(prior.get(t, 0) / 4, 0.5)
    }


SHEET_COLUMNS = [
    "score", "verified", "domain", "trade", "name_guess", "first_seen", "created",
    "registrar", "registrant", "form_d_entity", "form_d_match", "form_d_date",
    "form_d_amount", "form_d_fund_type", "form_d_people", "form_d_url", "reasons",
]


def sheet_rows(db) -> list[dict]:
    rows = []
    for c in db.execute("SELECT * FROM candidates ORDER BY score DESC, first_seen DESC"):
        f = load_filings(db, c["domain"])
        best = f[0] if f else {}
        rows.append({
            "score": c["score"], "verified": "yes" if c["verified"] else "unverified",
            "domain": c["domain"], "trade": c["trade"], "name_guess": c["name_guess"],
            "first_seen": c["first_seen"], "created": c["created"],
            "registrar": c["registrar"], "registrant": c["registrant"],
            "form_d_entity": best.get("entity"), "form_d_match": best.get("match"),
            "form_d_date": best.get("file_date"),
            "form_d_amount": best.get("amount_sold") or best.get("amount_offered"),
            "form_d_fund_type": best.get("fund_type") or best.get("industry"),
            "form_d_people": "; ".join(best.get("persons") or []),
            "form_d_url": best.get("url"),
            "reasons": " | ".join(json.loads(c["reasons"] or "[]")),
        })
    return rows


def export_csv(db, path: str | Path):
    rows = sheet_rows(db)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)
