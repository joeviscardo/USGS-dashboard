"""Who is behind a domain: RDAP registration data and SEC Form D filings.

RDAP is the structured successor to WHOIS. For .com it tells you the
registrar, the creation date and the nameservers; the registrant is usually
redacted, but corporate registrations sometimes show an organisation.

Form D is the notice a company files with the SEC within 15 days of first
selling securities in a private offering. A roll-up platform raising its
first fund tends to file one under the platform's name or its initials
("GGG I LLC" for Guild Garage Group), listing the amount raised and the
executives and promoters by name.
"""

from __future__ import annotations

import datetime as dt
import re
import urllib.parse
import xml.etree.ElementTree as ET

from . import config
from .match import Match
from .net import Client, HttpError

DAY = 86400
RDAP_BASES = {
    "com": "https://rdap.verisign.com/com/v1/",
    "net": "https://rdap.verisign.com/net/v1/",
}
RDAP_FALLBACK = "https://rdap.org/"
EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh_nodash}/"


# --------------------------------------------------------------------- RDAP

def _vcard(entity: dict) -> dict:
    out = {}
    arr = entity.get("vcardArray")
    if isinstance(arr, list) and len(arr) == 2:
        for item in arr[1]:
            if len(item) >= 4 and item[0] in ("fn", "org"):
                val = item[3]
                out[item[0]] = " ".join(val) if isinstance(val, list) else str(val)
    return out


def _walk_entities(entities):
    for e in entities or []:
        yield e
        yield from _walk_entities(e.get("entities"))


def _is_redacted(text: str | None) -> bool:
    if not text:
        return True
    low = text.lower()
    return any(m in low for m in config.REDACTED_MARKERS)


def parse_rdap(data: dict) -> dict:
    """Pull the useful fields out of an RDAP domain response."""
    out = {"created": None, "registrar": None, "registrant": None,
           "nameservers": [], "related": None}
    for ev in data.get("events", []):
        if ev.get("eventAction") == "registration" and ev.get("eventDate"):
            out["created"] = ev["eventDate"][:10]
    for e in _walk_entities(data.get("entities")):
        roles = e.get("roles", [])
        card = _vcard(e)
        if "registrar" in roles and not out["registrar"]:
            out["registrar"] = card.get("fn") or card.get("org")
        if "registrant" in roles and not out["registrant"]:
            name = card.get("org") or card.get("fn")
            if not _is_redacted(name):
                out["registrant"] = name
    out["nameservers"] = sorted(
        ns.get("ldhName", "").lower() for ns in data.get("nameservers", []) if ns.get("ldhName")
    )
    for link in data.get("links", []):
        if link.get("rel") == "related" and "rdap" in (link.get("type") or "") and link.get("href"):
            out["related"] = link["href"]
    return out


def rdap_lookup(client: Client, domain: str) -> dict:
    """Registry RDAP, then one hop to the registrar's RDAP for the registrant."""
    tld = domain.rsplit(".", 1)[-1]
    base = RDAP_BASES.get(tld, RDAP_FALLBACK)
    data = client.get_json(f"{base}domain/{domain}", ttl=7 * DAY, not_found_ok=True)
    if data is None:
        return {"status": "not_found"}
    info = parse_rdap(data)
    if info["related"] and not info["registrant"]:
        try:
            more = client.get_json(info["related"], ttl=7 * DAY, not_found_ok=True)
        except Exception:  # registrar RDAP servers vary a lot in quality
            more = None
        if more:
            extra = parse_rdap(more)
            info["registrant"] = extra["registrant"]
            info["registrar"] = info["registrar"] or extra["registrar"]
    info["status"] = "ok"
    return info


# -------------------------------------------------------------------- EDGAR

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def filing_urls(cik: str, adsh: str, filename: str = "primary_doc.xml") -> dict:
    base = ARCHIVE.format(cik=int(cik), adsh_nodash=adsh.replace("-", ""))
    return {"xml": base + filename, "index": base + f"{adsh}-index.htm"}


def efts_search(client: Client, phrase: str, start: dt.date, end: dt.date) -> list[dict]:
    """EDGAR full-text search for Form D filings containing an exact phrase."""
    q = urllib.parse.urlencode({
        # "D" matches by root form, so amendments (D/A) come back too. A
        # comma list such as "D,D/A" makes EDGAR return nothing at all.
        "q": f'"{phrase}"', "forms": "D", "dateRange": "custom",
        "startdt": start.isoformat(), "enddt": end.isoformat(),
    })
    data = client.get_json(f"{EFTS_URL}?{q}", ttl=3 * DAY)
    hits = []
    for h in (data or {}).get("hits", {}).get("hits", []):
        src = h.get("_source", {})
        doc_id = h.get("_id", "")
        adsh = src.get("adsh") or doc_id.split(":")[0]
        filename = doc_id.split(":", 1)[1] if ":" in doc_id else "primary_doc.xml"
        ciks = src.get("ciks") or []
        names = src.get("display_names") or []
        if not adsh or not ciks:
            continue
        entity = re.sub(r"\s*\(CIK \d+\)\s*$", "", names[0]).strip() if names else ""
        hits.append({
            "adsh": adsh, "cik": ciks[0], "entity": entity, "filename": filename,
            "file_date": src.get("file_date"), "form": src.get("form") or src.get("file_type"),
            "location": ", ".join(src.get("biz_locations") or []),
        })
    return hits


def _strip_ns(root: ET.Element) -> ET.Element:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _money(text: str | None):
    if not text:
        return None
    digits = re.sub(r"[^\d.]", "", text)
    return int(float(digits)) if digits else None


def parse_form_d(xml: bytes) -> dict:
    """Read the fields that matter from a Form D primary_doc.xml."""
    root = _strip_ns(ET.fromstring(xml))

    def t(path):
        el = root.find(path)
        return el.text.strip() if el is not None and el.text and el.text.strip() else None

    persons = []
    for p in root.findall("relatedPersonsList/relatedPersonInfo"):
        name = " ".join(filter(None, (
            (p.findtext("relatedPersonName/firstName") or "").strip(),
            (p.findtext("relatedPersonName/lastName") or "").strip(),
        )))
        roles = [r.text.strip() for r in p.findall("relatedPersonRelationshipList/relationship") if r.text]
        if name:
            persons.append(f"{name} ({', '.join(roles)})" if roles else name)

    offered_raw = t("offeringData/offeringSalesAmounts/totalOfferingAmount")
    return {
        "entity": t("primaryIssuer/entityName"),
        "cik": t("primaryIssuer/cik"),
        "entity_type": t("primaryIssuer/entityType"),
        "jurisdiction": t("primaryIssuer/jurisdictionOfInc"),
        "year_of_inc": t("primaryIssuer/yearOfInc/value"),
        "city": t("primaryIssuer/issuerAddress/city"),
        "state": t("primaryIssuer/issuerAddress/stateOrCountry"),
        "industry": t("offeringData/industryGroup/industryGroupType"),
        "fund_type": t("offeringData/industryGroup/investmentFundInfo/investmentFundType"),
        "amount_offered": _money(offered_raw),
        "amount_offered_text": offered_raw,
        "amount_sold": _money(t("offeringData/offeringSalesAmounts/totalAmountSold")),
        "first_sale": t("offeringData/typeOfFiling/dateOfFirstSale/value"),
        "is_amendment": t("offeringData/typeOfFiling/newOrAmendment/isAmendment") == "true",
        "persons": persons,
    }


def classify_hit(m: Match, entity: str) -> str | None:
    """'name' if the filer is named like the domain, 'initials' if it uses
    the initials ("GGG I LLC"), otherwise None."""
    if not entity:
        return None
    ent = _norm(entity)
    core = _norm(m.core_name)
    if m.brand and core and core in ent:
        return "name"
    if len(m.initials) >= 3 and re.match(rf"^{re.escape(m.initials)}\b", entity.upper()):
        return "initials"
    return None


def search_queries(m: Match) -> list[str]:
    """Phrases to look for. No brand means a generic name: nothing to search."""
    if not m.brand:
        return []
    queries = [m.core_name]
    if len(m.initials) >= 3:
        queries += [f"{m.initials} I LLC", f"{m.initials} Holdings"]
    return queries


def edgar_lookup(client: Client, m: Match, since: dt.date | None = None,
                 max_docs: int = 3) -> list[dict]:
    """Form D filings that plausibly belong to the company behind `m`."""
    today = dt.date.today()
    start = since or today - dt.timedelta(days=3 * 365)
    found: dict[str, dict] = {}
    for phrase in search_queries(m):
        for hit in efts_search(client, phrase, start, today):
            kind = classify_hit(m, hit["entity"])
            if not kind:
                continue
            prev = found.get(hit["adsh"])
            if prev is None or (prev["match"] == "initials" and kind == "name"):
                found[hit["adsh"]] = {**hit, "match": kind}

    # Name matches before initials, newest first within each, then read the
    # filing itself.
    ranked = sorted(found.values(), key=lambda h: h["file_date"] or "", reverse=True)
    ranked.sort(key=lambda h: h["match"] != "name")
    out = []
    for hit in ranked[:max_docs]:
        urls = filing_urls(hit["cik"], hit["adsh"], hit["filename"])
        detail = {}
        try:
            xml = client.get(urls["xml"], ttl=365 * DAY, accept="application/xml")
            detail = parse_form_d(xml)
        except (HttpError, ET.ParseError):
            pass
        out.append({**hit, **detail, "entity": detail.get("entity") or hit["entity"],
                    "url": urls["index"]})
    return out
