"""Offline tests: no network. Run with `python -m pytest tests` from rollup-radar/."""

import base64
import datetime as dt
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rollup_radar import enrich, pipeline, pull, report, store  # noqa: E402
from rollup_radar.match import match_domain, scan, split_words  # noqa: E402
from rollup_radar.net import HttpError  # noqa: E402
from rollup_radar.score import score  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


class FakeClient:
    """Answers URLs from fixtures by substring; records every request."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, ttl=0, accept="*/*", not_found_ok=False):
        self.calls.append(url)
        for key, value in self.routes.items():
            if key in url:
                return value if isinstance(value, bytes) else value.encode()
        if not_found_ok:
            return None
        raise HttpError(url, 404)

    def get_json(self, url, ttl=0, not_found_ok=False):
        body = self.get(url, ttl=ttl, not_found_ok=not_found_ok)
        return None if body is None else json.loads(body)


def fx(name):
    return (FIX / name).read_bytes()


# ------------------------------------------------------------------ matching

@pytest.mark.parametrize("domain,trade,brand,suffix", [
    ("guildgaragegroup.com", "Garage Door", "guild", "group"),
    ("guild-garage-group.com", "Garage Door", "guild", "group"),
    ("boldbuildersgroup.com", "Construction", "bold", "group"),
    ("jetbuildinggroup.com", "Construction", "jet", "group"),
    ("ravertconstructiongroup.com", "Construction", "ravert", "group"),
    ("summitplumbingholdings.com", "Plumbing", "summit", "holdings"),
    ("northstarhvacpartners.com", "HVAC", "northstar", "partners"),
    ("unitedveterinarycaregroup.com", "Veterinary", "united", "group"),
    ("keystoneroofingservicesgroup.com", "Roofing", "keystone", "group"),
    ("pinnaclepestcontrolbrands.com", "Pest Control", "pinnacle", "brands"),
    ("apexhomeservicespartners.com", "Home Services", "apex", "partners"),
    ("summitgaragedoorsholdingsgroup.com", "Garage Door", "summit", "holdings group"),
    ("roofinggroupllc.com", "Roofing", "", "group"),
    ("vetgroup.com", "Veterinary", "", "group"),
    ("acme-tax-group.com", "Accounting & Tax", "acme", "group"),
])
def test_matches(domain, trade, brand, suffix):
    m = match_domain(domain)
    assert m is not None, domain
    assert (m.trade, m.brand, m.suffix) == (trade, brand, suffix)


@pytest.mark.parametrize("domain", [
    "liverpoolgroup.com",        # not a pool company
    "velvetgroup.com",           # not a vet
    "safeharborgroup.com",       # not an arborist
    "tempestgroup.com",          # not pest control
    "commonwealthgroup.com",     # not wealth management
    "interiordesignsgroup.com",  # not signage
    "outdoorsgroup.com",         # not doors
    "teambuildinggroup.com",     # not construction
    "syntaxgroup.com",           # short token without a boundary
    "acmeconsultinggroup.com",   # not a tracked trade
    "guildgaragegroup.net",      # .com only by default
    "dentalgroup.se",
    "123roofinggroup.com",       # digits
    "xn--roofinggroup-abc.com",  # punycode
    "roofing.com",               # no holding-company suffix
    "group.com",
    "",
])
def test_rejects(domain):
    assert match_domain(domain) is None


def test_other_tlds_when_asked():
    assert match_domain("dentalgroup.se", tlds=("se",)).trade == "Dental"
    assert match_domain("guildgaragegroup.net", tlds=None) is not None


def test_names_and_initials():
    m = match_domain("guildgaragegroup.com")
    assert m.name_guess == "Guild Garage Group"
    assert m.initials == "GGG"
    m = match_domain("pinnaclepestcontrolbrands.com")
    assert m.name_guess == "Pinnacle Pest Control Brands"
    assert m.initials == "PPCB"
    assert match_domain("northstarhvacpartners.com").name_guess == "Northstar HVAC Partners"


def test_split_words():
    assert split_words("pestcontrol") == ["pest", "control"]
    assert split_words("firelifesafety") == ["fire", "life", "safety"]
    assert split_words("carpet") == ["carpet"]       # not "car pet"
    assert split_words("roofing") == ["roofing"]
    assert split_words("guild") == ["guild"]


def test_scan_dedupes_and_filters():
    names = ["guildgaragegroup.com", "GuildGarageGroup.com.", "bakery.com", "txnearby.us"]
    hits = list(scan(names))
    assert [m.domain for m in hits] == ["guildgaragegroup.com"]


# ---------------------------------------------------------------------- pull

def test_whoisds_url_is_base64_of_zip_name():
    url = pull.whoisds_url(dt.date(2026, 12, 16))
    token = url.split("/")[-2]
    assert base64.b64decode(token).decode() == "2026-12-16.zip"


def _zip(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("domain-names.txt", text)
    return buf.getvalue()


def test_read_names_zip_and_text():
    assert pull.read_names(_zip("a.com\nb.net\n\n")) == ["a.com", "b.net"]
    assert pull.read_names(b"a.com\r\n# comment\nb.net") == ["a.com", "b.net"]


def test_download_steps_back_past_unpublished_days(tmp_path):
    day = dt.date(2026, 12, 16)
    client = FakeClient({
        pull.whoisds_url(day).split("/")[-2]: b"<html>not yet</html>",
        pull.whoisds_url(day - dt.timedelta(days=1)).split("/")[-2]: _zip("guildgaragegroup.com\n"),
    })
    got, names = pull.download(client, day, save_dir=tmp_path)
    assert got == day - dt.timedelta(days=1)
    assert names == ["guildgaragegroup.com"]
    assert (tmp_path / "2026-12-15.txt").exists()


# ---------------------------------------------------------------------- RDAP

def test_parse_rdap_registry():
    info = enrich.parse_rdap(json.loads(fx("rdap_registry.json")))
    assert info["created"] == "2025-03-04"
    assert info["registrar"] == "MarkMonitor Inc."
    assert info["registrant"] is None
    assert info["nameservers"] == ["ns1.exampledns.net", "ns2.exampledns.net"]
    assert info["related"].startswith("https://rdap.registrar.example/")


def test_rdap_follows_registrar_for_registrant():
    client = FakeClient({
        "rdap.verisign.com": fx("rdap_registry.json"),
        "rdap.registrar.example": fx("rdap_registrar.json"),
    })
    info = enrich.rdap_lookup(client, "cindergaragegroup.com")
    assert info["registrant"] == "Cinder Capital Partners LLC"
    assert info["registrar"] == "MarkMonitor Inc."


def test_redacted_registrant_is_ignored():
    info = enrich.parse_rdap(json.loads(fx("rdap_redacted.json")))
    assert info["registrant"] is None


def test_rdap_not_found():
    assert enrich.rdap_lookup(FakeClient({}), "nothing.com") == {"status": "not_found"}


# --------------------------------------------------------------------- EDGAR

def test_parse_form_d():
    d = enrich.parse_form_d(fx("form_d.xml"))
    assert d["entity"] == "Cinder Garage Group Holdings LLC"
    assert d["amount_offered"] == 35_000_000
    assert d["amount_sold"] == 35_000_000
    assert d["industry"] == "Pooled Investment Fund"
    assert d["fund_type"] == "Private Equity Fund"
    assert d["jurisdiction"] == "DELAWARE"
    assert d["first_sale"] == "2025-09-01"
    assert d["persons"] == ["Avery Example (Executive Officer, Director)", "Jordan Sample (Promoter)"]


def test_parse_form_d_indefinite_amount():
    xml = fx("form_d.xml").replace(b"<totalOfferingAmount>35000000", b"<totalOfferingAmount>Indefinite")
    d = enrich.parse_form_d(xml)
    assert d["amount_offered"] is None and d["amount_offered_text"] == "Indefinite"


def test_search_queries():
    m = match_domain("cindergaragegroup.com")
    assert enrich.search_queries(m) == ["Cinder Garage", "CGG I LLC", "CGG Holdings"]
    assert enrich.search_queries(match_domain("roofinggroupllc.com")) == []


def test_classify_hit():
    m = match_domain("cindergaragegroup.com")
    assert enrich.classify_hit(m, "Cinder Garage Group Holdings LLC") == "name"
    assert enrich.classify_hit(m, "CGG I LLC") == "initials"
    assert enrich.classify_hit(m, "CGGX Partners LP") is None
    assert enrich.classify_hit(m, "Unrelated Widget Fund LP") is None


def test_efts_search_parses_hits():
    client = FakeClient({"efts.sec.gov": fx("efts_search.json")})
    hits = enrich.efts_search(client, "Cinder Garage", dt.date(2024, 1, 1), dt.date(2026, 1, 1))
    assert hits[0]["entity"] == "Cinder Garage Group Holdings LLC"
    assert hits[0]["adsh"] == "0009999001-25-000002"
    assert hits[0]["filename"] == "primary_doc.xml"
    q = client.calls[0]
    assert "forms=D&" in q and "%22Cinder+Garage%22" in q


def test_edgar_lookup_end_to_end():
    client = FakeClient({"efts.sec.gov": fx("efts_search.json"), "primary_doc.xml": fx("form_d.xml")})
    m = match_domain("cindergaragegroup.com")
    filings = enrich.edgar_lookup(client, m, since=dt.date(2024, 1, 1))
    assert [f["match"] for f in filings] == ["name", "initials"]  # widget fund dropped
    best = filings[0]
    assert best["amount_sold"] == 35_000_000
    assert best["url"] == ("https://www.sec.gov/Archives/edgar/data/9999001/"
                           "000999900125000002/0009999001-25-000002-index.htm")


# --------------------------------------------------------------------- score

def test_score_name_only():
    s, reasons, verified = score(match_domain("guildgaragegroup.com"))
    assert s == 5 and not verified          # 3 base + coined brand + platform word
    s, _, _ = score(match_domain("texasroofinggroup.com"))
    assert s == 2                            # local operator
    s, _, _ = score(match_domain("roofinggroupllc.com"))
    assert s == 2                            # no brand


def test_score_with_evidence_caps_at_10():
    m = match_domain("cindergaragegroup.com")
    rdap = {"status": "ok", "registrar": "MarkMonitor Inc.", "registrant": "Cinder Capital Partners LLC"}
    filings = [{"match": "name", "entity": "Cinder Garage Group Holdings LLC", "file_date": "2025-09-12",
                "fund_type": "Private Equity Fund", "amount_sold": 35_000_000}]
    s, reasons, verified = score(m, rdap, filings, hot_trades={"Garage Door"})
    assert s == 10 and verified
    assert any("Form D filed under the name" in r for r in reasons)


def test_initials_match_scores_lower_than_name():
    m = match_domain("cindergaragegroup.com")
    base = {"entity": "x", "file_date": "2025-01-01"}
    s_name, _, _ = score(m, filings=[{**base, "match": "name"}])
    s_init, _, _ = score(m, filings=[{**base, "match": "initials"}])
    assert s_name == s_init + 1


# --------------------------------------------------------- store + pipeline

@pytest.fixture
def db(tmp_path):
    return store.connect(tmp_path / "radar.db")


def test_run_scan_without_network(db):
    names = ["guildgaragegroup.com", "bakery.com", "texasroofinggroup.com", "summitplumbingholdings.com"]
    hits = pipeline.run_scan(db, None, names, "2026-12-16", "test", do_enrich=False)
    assert {m.domain for m in hits} == {"guildgaragegroup.com", "texasroofinggroup.com",
                                         "summitplumbingholdings.com"}
    scan_row = db.execute("SELECT * FROM scans").fetchone()
    assert (scan_row["total"], scan_row["flagged"]) == (4, 3)
    top = db.execute("SELECT domain, score FROM candidates ORDER BY score DESC").fetchone()
    assert top["domain"] == "summitplumbingholdings.com"


def test_first_seen_is_kept_on_rescan(db):
    pipeline.run_scan(db, None, ["guildgaragegroup.com"], "2026-12-01", "a", do_enrich=False)
    pipeline.run_scan(db, None, ["guildgaragegroup.com"], "2026-12-16", "b", do_enrich=False)
    assert db.execute("SELECT first_seen FROM candidates").fetchone()[0] == "2026-12-01"


def test_run_scan_with_enrichment(db):
    client = FakeClient({
        "rdap.verisign.com": fx("rdap_registry.json"),
        "rdap.registrar.example": fx("rdap_registrar.json"),
        "efts.sec.gov": fx("efts_search.json"),
        "primary_doc.xml": fx("form_d.xml"),
    })
    pipeline.run_scan(db, client, ["cindergaragegroup.com"], "2026-12-16", "test")
    row = db.execute("SELECT * FROM candidates").fetchone()
    assert row["registrant"] == "Cinder Capital Partners LLC"
    assert row["verified"] == 1 and row["score"] == 10
    assert len(store.load_filings(db, "cindergaragegroup.com")) == 2


def test_hot_trades(db):
    end = dt.date(2026, 12, 16)
    brands = ["alpha", "bravo", "cobalt", "delta", "ember", "falcon"]
    for i, b in enumerate(brands):  # six garage names in the last week
        store.upsert_candidate(db, match_domain(f"{b}garagegroup.com"), (end - dt.timedelta(days=i)).isoformat())
    store.upsert_candidate(db, match_domain("alphahvacgroup.com"), (end - dt.timedelta(days=20)).isoformat())
    db.commit()
    assert store.hot_trades(db, until=end.isoformat()) == set()  # under four weeks of history
    store.upsert_candidate(db, match_domain("bravohvacgroup.com"), (end - dt.timedelta(days=40)).isoformat())
    db.commit()
    assert store.hot_trades(db, until=end.isoformat()) == {"Garage Door"}


def test_due_for_recheck(db):
    today = dt.date.today()
    for d in ["summitplumbingholdings.com", "roofinggroupllc.com"]:
        store.upsert_candidate(db, match_domain(d), (today - dt.timedelta(days=30)).isoformat())
    pipeline.rescore(db)
    due = [r["domain"] for r in store.due_for_recheck(db)]
    assert due == ["summitplumbingholdings.com"]  # no brand, nothing to search


def test_export_and_report(db, tmp_path):
    pipeline.run_scan(db, None, ["guildgaragegroup.com", "summitplumbingholdings.com"],
                      "2026-12-16", "test", do_enrich=False)
    assert store.export_csv(db, tmp_path / "sheet.csv") == 2
    report.write(db, tmp_path / "report.html")
    html = (tmp_path / "report.html").read_text()
    assert "guildgaragegroup.com" in html and "__DATA__" not in html


def test_report_escapes_script_breakout(db, tmp_path):
    m = match_domain("guildgaragegroup.com")
    store.upsert_candidate(db, m, "2026-12-16")
    store.save_rdap(db, m.domain, {"registrant": "</script><script>alert(1)</script>"})
    db.commit()
    report.write(db, tmp_path / "r.html")
    html = (tmp_path / "r.html").read_text()
    assert "</script><script>alert(1)" not in html


# ------------------------------------------------------- scheduled-run state

def test_dump_and_restore_round_trip(db, tmp_path):
    pipeline.run_scan(db, None, ["guildgaragegroup.com", "summitplumbingholdings.com"],
                      "2026-12-16", "test", do_enrich=False)
    store.save_filings(db, "guildgaragegroup.com", [{
        "adsh": "0000000001-24-000001", "cik": "1", "entity": "GGG I LLC", "match": "initials",
        "file_date": "2024-03-06", "persons": ["A Person (Promoter)"]}], today="2026-12-16")
    db.commit()
    sql = tmp_path / "state" / "radar.sql"
    store.dump(db, sql)
    text = sql.read_text()
    assert "guildgaragegroup.com" in text and "http_cache" not in text

    again = store.restore(tmp_path / "other.db", sql)
    assert again.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 2
    f = store.load_filings(again, "guildgaragegroup.com")[0]
    assert f["persons"] == ["A Person (Promoter)"] and f["found_on"] == "2026-12-16"


def test_restore_replaces_stale_database(db, tmp_path):
    pipeline.run_scan(db, None, ["guildgaragegroup.com"], "2026-12-16", "a", do_enrich=False)
    sql = tmp_path / "radar.sql"
    store.dump(db, sql)
    stale = store.connect(tmp_path / "stale.db")
    pipeline.run_scan(stale, None, ["summitplumbingholdings.com"], "2026-12-01", "b", do_enrich=False)
    stale.close()
    fresh = store.restore(tmp_path / "stale.db", sql)
    assert [r[0] for r in fresh.execute("SELECT domain FROM candidates")] == ["guildgaragegroup.com"]


def test_found_on_survives_a_later_save(db):
    pipeline.run_scan(db, None, ["guildgaragegroup.com"], "2026-12-16", "a", do_enrich=False)
    filing = {"adsh": "x-1", "cik": "1", "entity": "GGG I LLC", "match": "initials", "file_date": "2024-03-06"}
    store.save_filings(db, "guildgaragegroup.com", [filing], today="2026-12-01")
    store.save_filings(db, "guildgaragegroup.com", [{**filing, "amount_sold": 5}], today="2026-12-16")
    f = store.load_filings(db, "guildgaragegroup.com")[0]
    assert f["found_on"] == "2026-12-01" and f["amount_sold"] == 5


def test_old_database_gets_found_on_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    raw = sqlite3.connect(str(path))
    raw.execute("CREATE TABLE filings (domain TEXT, adsh TEXT, cik TEXT, entity TEXT, match TEXT,"
                " file_date TEXT, form TEXT, industry TEXT, fund_type TEXT, amount_offered INTEGER,"
                " amount_sold INTEGER, first_sale TEXT, location TEXT, persons TEXT, url TEXT,"
                " PRIMARY KEY (domain, adsh))")
    raw.close()
    db = store.connect(path)
    assert "found_on" in {r["name"] for r in db.execute("PRAGMA table_info(filings)")}


def test_summary_reports_what_is_new(db, tmp_path):
    pipeline.run_scan(db, None, ["guildgaragegroup.com", "texasroofinggroup.com"],
                      "2026-12-16", "test", do_enrich=False)
    store.save_filings(db, "guildgaragegroup.com", [{
        "adsh": "a-1", "cik": "1", "entity": "GGG I LLC", "match": "initials", "file_date": "2024-03-06",
        "fund_type": "Private Equity Fund", "amount_sold": 35_000_000,
        "url": "https://www.sec.gov/x-index.htm"}], today="2026-12-17")
    pipeline.rescore(db)
    info = store.summary(db, ["2026-12-16"], today="2026-12-17")
    assert info["noteworthy"]
    assert [f["domain"] for f in info["new_filings"]] == ["guildgaragegroup.com"]
    assert [c["domain"] for c in info["top_new"]] == ["guildgaragegroup.com"]
    store.write_summary(info, tmp_path / "summary.md")
    md = (tmp_path / "summary.md").read_text()
    assert "GGG I LLC" in md and "$35M" in md and "[filing](https://www.sec.gov/x-index.htm)" in md


def test_summary_when_nothing_new(db):
    info = store.summary(db, [], today="2026-12-17")
    assert not info["noteworthy"] and info["scans"] == []


def _cli(*args):
    import radar
    radar.main(list(args))


def test_cli_run_catches_up_on_unscanned_days(tmp_path, monkeypatch):
    yesterday = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    lists = {
        yesterday - dt.timedelta(days=2): ["guildgaragegroup.com"],
        yesterday: ["summitplumbingholdings.com", "bakery.com"],
    }
    asked = []

    def fake_download(client, day, save_dir=None, lookback=3):
        asked.append(day)
        if day not in lists:
            raise RuntimeError("not published")
        return day, lists[day]

    monkeypatch.setattr(pull, "download", fake_download)
    out, state = tmp_path / "out", tmp_path / "state.sql"
    _cli("--out", str(out), "--state", str(state), "run", "--no-enrich")
    assert asked == [yesterday - dt.timedelta(days=k) for k in (3, 2, 1, 0)]
    assert state.exists() and (out / "summary.md").exists()

    asked.clear()  # second run: the two scanned days are skipped
    _cli("--out", str(out), "--state", str(state), "run", "--no-enrich")
    assert asked == [yesterday - dt.timedelta(days=k) for k in (3, 1)]
    db = store.connect(out / "radar.db")
    assert db.execute("SELECT COUNT(*) FROM scans").fetchone()[0] == 2
