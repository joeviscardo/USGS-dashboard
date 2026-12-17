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
    found_on TEXT,                -- the day the radar first saw this filing
    PRIMARY KEY (domain, adsh)
);
CREATE INDEX IF NOT EXISTS idx_cand_seen ON candidates(first_seen);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    cols = {r["name"] for r in db.execute("PRAGMA table_info(filings)")}
    if "found_on" not in cols:  # databases made before found_on existed
        db.execute("ALTER TABLE filings ADD COLUMN found_on TEXT")
    db.commit()
    return db


# The running sheet travels between machines (say, a scheduled job that starts
# in a fresh container each day) as a plain SQL dump: small, diffable text.

def dump(db, path: str | Path):
    """Write the database as SQL text, leaving out any cached HTTP bodies."""
    lines = [line for line in db.iterdump() if "http_cache" not in line]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def restore(db_path: str | Path, sql_path: str | Path) -> sqlite3.Connection:
    """Rebuild db_path from a dump made by dump(), replacing what was there."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-journal", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    raw = sqlite3.connect(str(db_path))
    raw.executescript(Path(sql_path).read_text(encoding="utf-8"))
    raw.close()
    return connect(db_path)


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


_FILING_COLS = ["domain", "adsh", "cik", "entity", "match", "file_date", "form", "industry",
                "fund_type", "amount_offered", "amount_sold", "first_sale", "location",
                "persons", "url", "found_on"]


def save_filings(db, domain: str, filings: list[dict], today: str | None = None):
    """Store filings; a filing seen before keeps the day it was first found."""
    today = today or dt.date.today().isoformat()
    updates = ", ".join(f"{c} = excluded.{c}" for c in _FILING_COLS[2:-1])
    for f in filings:
        db.execute(
            f"""INSERT INTO filings ({", ".join(_FILING_COLS)})
                VALUES ({", ".join("?" * len(_FILING_COLS))})
                ON CONFLICT(domain, adsh) DO UPDATE SET {updates}""",
            (domain, f["adsh"], f["cik"], f.get("entity"), f["match"], f.get("file_date"),
             f.get("form"), f.get("industry"), f.get("fund_type"), f.get("amount_offered"),
             f.get("amount_sold"), f.get("first_sale"), f.get("location"),
             json.dumps(f.get("persons") or []), f.get("url"), today),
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
    first = db.execute("SELECT MIN(first_seen) FROM candidates").fetchone()[0]
    if not first or dt.date.fromisoformat(first) > end - dt.timedelta(days=28):
        return set()  # under four weeks of history: no baseline to spike against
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


def _money(v) -> str:
    if not v:
        return ""
    return f"${v / 1e6:,.1f}M".replace(".0M", "M") if v >= 1e6 else f"${v:,.0f}"


def _cell(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def summary(db, scan_dates: list[str], today: str | None = None) -> dict:
    """What this run turned up: lists scanned, new Form D links, best new names."""
    today = today or dt.date.today().isoformat()
    marks = ",".join("?" * len(scan_dates)) or "''"
    scans = [dict(r) for r in db.execute(
        f"SELECT * FROM scans WHERE scan_date IN ({marks}) ORDER BY scan_date", scan_dates)]
    new_filings = []
    for r in db.execute(
        """SELECT f.*, c.trade, c.score FROM filings f JOIN candidates c USING (domain)
           WHERE f.found_on = ? ORDER BY c.score DESC, f.file_date DESC""", (today,)):
        d = dict(r)
        d["persons"] = json.loads(d["persons"] or "[]")
        new_filings.append(d)
    top_new = [dict(r) for r in db.execute(
        f"""SELECT * FROM candidates WHERE first_seen IN ({marks}) AND score >= 6
            ORDER BY score DESC, domain LIMIT 15""", scan_dates)]
    end = max(scan_dates) if scan_dates else today
    totals = db.execute(
        """SELECT COUNT(*) n, SUM(EXISTS (SELECT 1 FROM filings f WHERE f.domain = c.domain)) d
           FROM candidates c""").fetchone()
    return {
        "date": today, "scans": scans, "new_filings": new_filings, "top_new": top_new,
        "hot": sorted(hot_trades(db, until=end)),
        "tracked": totals["n"], "with_form_d": totals["d"] or 0,
        "noteworthy": bool(new_filings or top_new),
    }


def write_summary(info: dict, path: str | Path):
    out = [f"# Roll-up Radar: {info['date']}", ""]
    if info["scans"]:
        for s in info["scans"]:
            out.append(f"- Scanned the {s['scan_date']} list: {s['total']:,} domains, "
                       f"{s['flagged']} roll-up-shaped name{'' if s['flagged'] == 1 else 's'}.")
    else:
        out.append("- No new domain list this run (already scanned, or not published yet).")
    out.append(f"- Tracking {info['tracked']} names; {info['with_form_d']} tied to a Form D.")
    out.append(f"- Trades spiking: {', '.join(info['hot']) if info['hot'] else 'none'}"
               " (needs four weeks of history).")
    out += ["", "## New Form D matches", ""]
    if info["new_filings"]:
        out += ["| Score | Domain | Trade | Filer | Match | Filed | Amount | Fund type | People | Link |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for f in info["new_filings"]:
            out.append("| " + " | ".join(_cell(x) for x in (
                f["score"], f["domain"], f["trade"], f["entity"], f["match"], f["file_date"],
                _money(f["amount_sold"] or f["amount_offered"]), f["fund_type"] or f["industry"],
                "; ".join(f["persons"][:3]), f"[filing]({f['url']})" if f["url"] else "")) + " |")
    else:
        out.append("None this run.")
    out += ["", "## Best new names (score 6+)", ""]
    if info["top_new"]:
        out += ["| Score | Domain | Trade | Name | Registrar |", "|---|---|---|---|---|"]
        for c in info["top_new"]:
            out.append("| " + " | ".join(_cell(x) for x in (
                c["score"], c["domain"], c["trade"], c["name_guess"], c["registrar"])) + " |")
    else:
        out.append("None this run.")
    Path(path).write_text("\n".join(out) + "\n", encoding="utf-8")
