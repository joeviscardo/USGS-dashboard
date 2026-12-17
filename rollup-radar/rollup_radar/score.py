"""Turn the evidence into a 1-10 "roll-up about to start" score.

Every point comes with a reason, so the sheet shows *why* a row scored what
it did. The weights are a starting point: tune them once you have a few
weeks of results to check against.
"""

from __future__ import annotations

from . import config
from .match import Match

AMOUNT_BIG = 10_000_000


def _has_any(text: str, words) -> bool:
    return any(w in text for w in words)


def score(m: Match, rdap: dict | None = None, filings: list[dict] | None = None,
          hot_trades: set[str] | None = None) -> tuple[int, list[str], bool]:
    """Return (score 1-10, reasons, verified)."""
    pts = 3
    reasons = [f"+3 {m.trade} name with a holding-company suffix ({m.suffix})"]

    suffix_words = set(m.suffix.split())
    if suffix_words & config.STRONG_SUFFIXES:
        pts += 1
        reasons.append(f"+1 '{m.suffix}' reads more like a platform than 'group'")

    brand = m.brand
    if not brand:
        pts -= 1
        reasons.append("-1 no brand word: a generic name, often a domain investor")
    elif _has_any(brand, config.LOCAL_WORDS):
        pts -= 1
        reasons.append(f"-1 place name in '{brand}': likely a local operator")
    else:
        pts += 1
        reasons.append(f"+1 coined brand '{brand}'")
        if any(brand == w or brand.startswith(w) or brand.endswith(w) for w in config.PLATFORM_WORDS):
            pts += 1
            reasons.append(f"+1 '{brand}' is a typical platform brand word")

    verified = False
    if rdap and rdap.get("status") == "ok":
        registrar = (rdap.get("registrar") or "").lower()
        if _has_any(registrar, config.CORPORATE_REGISTRARS):
            pts += 1
            reasons.append(f"+1 corporate registrar ({rdap['registrar']})")
        registrant = rdap.get("registrant")
        if registrant:
            verified = True
            low = registrant.lower()
            if _has_any(low, config.INVESTOR_WORDS):
                pts += 2
                reasons.append(f"+2 registrant looks like an investor ({registrant})")
            else:
                reasons.append(f"+0 registrant visible ({registrant})")

    if filings:
        best = filings[0]
        verified = True
        if best["match"] == "name":
            pts += 3
            reasons.append(f"+3 Form D filed under the name ({best['entity']}, {best.get('file_date')})")
        else:
            pts += 2
            reasons.append(f"+2 Form D under matching initials ({best['entity']}, {best.get('file_date')}); check by hand")
        if (best.get("fund_type") or "").lower() == "private equity fund" or \
                (best.get("industry") or "").lower() == "pooled investment fund":
            pts += 1
            reasons.append(f"+1 filed as {best.get('fund_type') or best.get('industry')}")
        amount = best.get("amount_sold") or best.get("amount_offered") or 0
        if amount >= AMOUNT_BIG:
            pts += 1
            reasons.append(f"+1 raised ${amount:,.0f}")

    if hot_trades and m.trade in hot_trades:
        pts += 1
        reasons.append(f"+1 {m.trade} names are spiking this week")

    return max(1, min(10, pts)), reasons, verified
