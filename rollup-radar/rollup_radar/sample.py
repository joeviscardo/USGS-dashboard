"""Made-up data for previewing the report without touching the network.

Every brand, filer and person here is invented. The report built from it
carries a "Sample data" banner and its filings link nowhere.
"""

from __future__ import annotations

import datetime as dt
import random

from . import store
from .match import match_domain
from .pipeline import rescore

BRANDS = ["cobalt", "ridgeline", "lumen", "harborview", "brightpath", "ironleaf",
          "keystone", "summit", "northgate", "bluefin", "copperline", "evergreen",
          "pinnacle", "silverpine", "westbrook", "redstone", "clearview", "oakmont",
          "trueline", "fieldstone", "beacon", "granite", "meridian", "sterling"]
LOCAL = ["texas", "austin", "ohio", "denver", "tampa"]
TRADES = ["garage", "hvac", "plumbing", "roofing", "pestcontrol", "veterinary",
          "dental", "landscaping", "electrical", "poolservice", "carwash", "medspa",
          "restoration", "fireprotection", "homeservices", "physicaltherapy"]
SUFFIXES = ["group", "group", "group", "partners", "holdings", "brands", "alliance"]
NOISE = ["bestdealsnow", "mybakery22", "crypto-moon-x", "janesmithphotography",
         "shopfast", "localnews24", "fitwithkate", "tacoexpress", "dreamhomes-realty"]
PEOPLE = ["Avery Lin", "Jordan Pike", "Morgan Hale", "Riley Chen", "Casey Ward",
          "Quinn Ortiz", "Taylor Brooks", "Drew Patel"]


def _domain(rng: random.Random, trade_weights) -> str:
    trade = rng.choices(TRADES, weights=trade_weights)[0]
    brand = rng.choice(LOCAL) if rng.random() < 0.15 else rng.choice(BRANDS)
    if rng.random() < 0.08:
        brand = ""
    return f"{brand}{trade}{rng.choice(SUFFIXES)}.com"


def build(db, today: dt.date | None = None, weeks: int = 12, seed: int = 7) -> str:
    """Fill `db` with ~`weeks` weeks of invented scans. Returns the last scan date."""
    rng = random.Random(seed)
    today = today or dt.date.today()
    start = today - dt.timedelta(weeks=weeks)
    days = [start + dt.timedelta(days=i) for i in range((today - start).days)]
    for day in days:
        # Garage-door names surge over the last two weeks: the story the
        # heatmap should make obvious.
        late = (today - day).days < 12
        weights = [24 if late else 1] + [1] * (len(TRADES) - 1)
        n = rng.randint(1, 4) + (2 if late else 0)
        names = [_domain(rng, weights) for _ in range(n)]
        flagged = 0
        for d in names:
            m = match_domain(d)
            if not m or db.execute("SELECT 1 FROM candidates WHERE domain = ?",
                                   (m.domain,)).fetchone():
                continue
            flagged += 1
            store.upsert_candidate(db, m, day.isoformat())
            store.save_rdap(db, m.domain, {
                "created": day.isoformat(),
                "registrar": rng.choice(["GoDaddy.com, LLC", "NameCheap, Inc.",
                                         "Squarespace Domains II LLC", "MarkMonitor Inc."]),
                "registrant": rng.choice([None] * 9 + ["Fieldstone Capital Partners LLC"]),
                "nameservers": [],
            })
            if m.brand and rng.random() < 0.10 and (today - day).days > 75:
                amount = rng.choice([8, 15, 25, 35, 60]) * 1_000_000
                by_initials = rng.random() < 0.4
                store.save_filings(db, m.domain, [{
                    "adsh": f"sample-{m.domain}", "cik": "0", "entity": (
                        f"{m.initials} I LLC" if by_initials else f"{m.name_guess} LLC"),
                    "match": "initials" if by_initials else "name",
                    "file_date": (day + dt.timedelta(days=rng.randint(20, 70))).isoformat(),
                    "form": "D", "industry": "Pooled Investment Fund",
                    "fund_type": "Private Equity Fund", "amount_offered": amount,
                    "amount_sold": amount, "location": "",
                    "persons": [f"{p} (Executive Officer)" for p in rng.sample(PEOPLE, 2)],
                    "url": None,
                }])
        total = rng.randint(62_000, 78_000)
        store.record_scan(db, day.isoformat(), f"sample list {day.isoformat()}", total,
                          flagged + rng.randint(0, 2))
    db.commit()
    last = days[-1].isoformat()
    rescore(db, until=last)
    return last


def sample_names(rng_seed: int = 3, n: int = 400) -> list[str]:
    """A fake day's list: mostly noise, a few roll-up-shaped names."""
    rng = random.Random(rng_seed)
    out = []
    for i in range(n):
        if rng.random() < 0.06:
            out.append(_domain(rng, [1] * len(TRADES)))
        else:
            out.append(f"{rng.choice(NOISE)}{i}.{rng.choice(['com', 'net', 'xyz', 'shop'])}")
    return out
