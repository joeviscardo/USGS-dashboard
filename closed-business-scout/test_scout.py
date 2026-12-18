"""Offline tests: a fake Places API world plus a local web server. Run: python -m unittest -v"""

from __future__ import annotations

import csv
import http.server
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import scout

def setUpModule():
    patcher = mock.patch.object(scout, "log", lambda msg: None)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


MI = 1 / 69.0  # degrees of latitude per mile (close enough for tests)
VIEWPORT = {"low": {"latitude": 30.10, "longitude": -97.95}, "high": {"latitude": 30.50, "longitude": -97.55}}
DAY1, DAY2, DAY3 = "2026-12-01T09:00:00+00:00", "2026-12-02T09:00:00+00:00", "2026-12-03T09:00:00+00:00"


def mk(pid, name, lat, lng, status="OPERATIONAL", types=("coffee_shop",), website=None, **extra):
    p = {"id": pid, "displayName": {"text": name}, "formattedAddress": f"{pid} Main St, Austin, TX",
         "location": {"latitude": lat, "longitude": lng}, "businessStatus": status,
         "googleMapsUri": f"https://maps.google.com/?cid={pid}", "types": list(types),
         "primaryType": types[0], "nationalPhoneNumber": "(512) 555-0100"}
    if website:
        p["websiteUri"] = website
    p.update(extra)
    return p


class FakePlaces(scout.PlacesBase):
    """Mimics the parts of the Places API (New) that the scout uses."""

    def __init__(self, places, max_calls=None):
        super().__init__(max_calls)
        self.places = {p["id"]: p for p in places}
        self.hidden: set[str] = set()   # in Place Details, but dropped from search results
        self.removed: set[str] = set()  # gone entirely (404)
        self.requests: list[tuple] = []

    def text_search_pages(self, query, field_mask, rect=None, max_pages=3):
        self.requests.append(("text", query, rect))
        if rect is None:
            self._spend()
            yield [{"id": "city", "displayName": {"text": query}, "viewport": VIEWPORT}]
            return
        live = [p for pid, p in self.places.items() if pid not in self.hidden | self.removed
                and rect.contains(p["location"]["latitude"], p["location"]["longitude"])]
        q = query.lower()
        hits = sorted((p for p in live if q in p["displayName"]["text"].lower()), key=lambda p: p["id"])
        rest = sorted((p for p in live if q not in p["displayName"]["text"].lower()), key=lambda p: p["id"])
        results = (hits + rest)[:60]
        for i in range(0, max(len(results), 1), 20):
            if i // 20 >= max_pages:
                return
            self._spend()
            yield results[i:i + 20]

    def nearby(self, lat, lng, radius_m, included_types, field_mask, max_results=20):
        self._spend()
        self.requests.append(("nearby", lat, lng, radius_m, tuple(included_types)))
        out = []
        for pid, p in self.places.items():
            if pid in self.removed or not set(p["types"]) & set(included_types):
                continue
            d = scout.miles_between(lat, lng, p["location"]["latitude"], p["location"]["longitude"])
            if d * scout.METERS_PER_MILE <= radius_m:
                out.append((d, p))
        return [p for _, p in sorted(out, key=lambda t: t[0])][:max_results]

    def details(self, place_id, field_mask):
        self._spend()
        self.requests.append(("details", place_id))
        if place_id in self.removed or place_id not in self.places:
            raise scout.PlaceNotFound(place_id)
        return self.places[place_id]


class FakeFetcher(scout.Fetcher):
    def __init__(self, pages=None):
        super().__init__()
        self.pages = pages or {}
        self.fetched: list[str] = []

    def get(self, url):
        self.fetched.append(url)
        if url not in self.pages:
            return None
        status, text = self.pages[url]
        return scout.Page(url, url, status, text)


def base_config(**overrides):
    raw = {
        "watches": [{"name": "sbux-atx", "city": "Austin, TX", "chain": "Starbucks",
                     "competitor_types": ["coffee_shop", "cafe"]}],
        "chain_blocklist": ["Dunkin", "Peet's Coffee"],
        "pitch": {"sender_name": "Sam", "agency": "Geo Ads Co", "sender_address": "1 Test Way"},
    }
    raw.update(overrides)
    return scout.normalize_config(raw)


A_LAT, A_LNG = 30.2700, -97.7400


def world():
    return [
        mk("sbux-a", "Starbucks", A_LAT, A_LNG, website="https://stores.example/sbux-a"),
        mk("sbux-b", "Starbucks", 30.3500, -97.7000),
        mk("mozart", "Mozart's Coffee Roasters", A_LAT + 0.3 * MI, A_LNG, website="https://mozarts.test/"),
        mk("dunkin", "Dunkin'", A_LAT + 0.2 * MI, A_LNG, types=("coffee_shop", "donut_shop")),
        mk("far", "Far Away Cafe", A_LAT + 2.0 * MI, A_LNG, types=("cafe",)),
        mk("shut", "Shuttered Cafe", A_LAT - 0.4 * MI, A_LNG, status="CLOSED_PERMANENTLY", types=("cafe",)),
        mk("rx", "Corner Pharmacy", A_LAT + 0.1 * MI, A_LNG, types=("pharmacy",)),
        mk("bean", "Little Bean", A_LAT - 0.6 * MI, A_LNG, types=("cafe",), website="https://www.littlebean.test/"),
    ]


SITES = {
    "https://stores.example/sbux-a": (404, "<h1>Not found</h1>"),
    "https://mozarts.test/": (200, '<p>Call us!</p><a href="mailto:hello@mozarts.test">Email</a>'),
    "https://www.littlebean.test/": (200, '<a href="/contact-us">Contact</a><a href="/menu">Menu</a>'),
    "https://www.littlebean.test/contact-us": (200, "<p>Write to owner [at] littlebean [dot] test</p>"),
}


class ScoutFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "out"
        self.db = scout.open_db(Path(self.tmp.name) / "scout.db")
        self.api = FakePlaces(world())
        self.fetcher = FakeFetcher(SITES)
        self.cfg = base_config()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def run_day(self, now, include_existing=False, cfg=None):
        s = scout.Scout(cfg or self.cfg, self.db, self.api, self.fetcher, now=now)
        scout.run_pipeline(s, {"scan", "leads", "email", "export"}, include_existing, self.out)
        return s

    def read_leads(self):
        with open(self.out / "leads.csv", newline="") as f:
            return list(csv.DictReader(f))

    def closure(self, pid):
        return self.db.execute("SELECT * FROM closures WHERE place_id = ?", (pid,)).fetchone()

    def test_baseline_records_statuses_without_closures(self):
        self.run_day(DAY1)
        n = self.db.execute("SELECT COUNT(*) FROM places").fetchone()[0]
        self.assertEqual(n, 2)  # only Starbucks locations, not other businesses in the results
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM closures").fetchone()[0], 0)
        self.assertEqual(self.read_leads(), [])

    def test_new_closure_produces_independent_leads_with_emails_and_drafts(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.run_day(DAY2)

        c = self.closure("sbux-a")
        self.assertEqual((c["state"], c["prev_status"], c["status"]), ("active", "OPERATIONAL", "CLOSED_PERMANENTLY"))
        self.assertIn("404", c["site_check"])

        leads = {r["lead_business"]: r for r in self.read_leads()}
        # Dunkin' (chain), Far Away (2 mi), Shuttered (closed), pharmacy (wrong type) all excluded.
        self.assertEqual(set(leads), {"Mozart's Coffee Roasters", "Little Bean"})
        self.assertEqual(leads["Mozart's Coffee Roasters"]["email"], "hello@mozarts.test")
        self.assertEqual(leads["Mozart's Coffee Roasters"]["distance_mi"], "0.3")
        self.assertEqual(leads["Little Bean"]["email"], "owner@littlebean.test")
        self.assertEqual(leads["Little Bean"]["email_source"], "https://www.littlebean.test/contact-us")
        self.assertEqual(leads["Little Bean"]["closure_detected"], "2026-12-02")

        nearby = [r for r in self.api.requests if r[0] == "nearby"]
        self.assertEqual(len(nearby), 1)
        self.assertAlmostEqual(nearby[0][3], scout.METERS_PER_MILE)

        draft = (self.out / "drafts" / "mozarts-coffee-roasters.txt").read_text()
        self.assertIn("To: hello@mozarts.test", draft)
        self.assertIn("Subject: The Starbucks at sbux-a Main St just closed", draft)
        self.assertIn("permanently closed", draft)
        self.assertIn("$600 one-time setup", draft)
        self.assertIn("$350/month", draft)
        self.assertIn("$1,000/month minimum ad budget", draft)
        self.assertIn("Geo Ads Co", draft)

        closures = list(csv.DictReader(open(self.out / "closures.csv", newline="")))
        self.assertEqual(closures[0]["leads"], "2")

    def test_second_run_does_not_repeat_work(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.run_day(DAY2)
        before = len([r for r in self.api.requests if r[0] in ("nearby", "details")])
        fetched = len(self.fetcher.fetched)
        self.run_day(DAY3)
        after = len([r for r in self.api.requests if r[0] in ("nearby", "details")])
        self.assertEqual(before, after)
        self.assertEqual(fetched, len(self.fetcher.fetched))
        self.assertEqual(len(self.read_leads()), 2)

    def test_quadtree_splits_past_the_60_result_cap(self):
        grid = [mk(f"s{i:03d}", "Starbucks", 30.12 + (i // 15) * 0.035, -97.93 + (i % 15) * 0.025)
                for i in range(150)]
        self.api = FakePlaces(grid)
        s = scout.Scout(self.cfg, self.db, self.api, self.fetcher, now=DAY1)
        s.scan_watch(self.cfg["watches"][0])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM places").fetchone()[0], 150)

    def test_moved_store_is_skipped(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.api.places["sbux-new"] = mk("sbux-new", "Starbucks", A_LAT + 0.2 * MI, A_LNG + 0.01 * MI)
        self.run_day(DAY2)
        c = self.closure("sbux-a")
        self.assertEqual(c["state"], "moved")
        self.assertIn("sbux-new", c["moved_to"])
        self.assertEqual(self.read_leads(), [])

    def test_moved_place_id_from_google_is_respected(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"].update(businessStatus="CLOSED_PERMANENTLY", movedPlaceId="sbux-b")
        self.run_day(DAY2)
        c = self.closure("sbux-a")
        self.assertEqual(c["state"], "moved")
        self.assertIn("sbux-b Main St", c["moved_to"])

    def test_reopened_store_drops_out_of_leads(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_TEMPORARILY"
        self.run_day(DAY2)
        self.assertEqual(len(self.read_leads()), 2)
        self.api.places["sbux-a"]["businessStatus"] = "OPERATIONAL"
        self.run_day(DAY3)
        self.assertEqual(self.closure("sbux-a")["state"], "reopened")
        self.assertEqual(self.read_leads(), [])

    def test_temporary_then_permanent_updates_status(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_TEMPORARILY"
        self.run_day(DAY2)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.run_day(DAY3)
        self.assertEqual(self.closure("sbux-a")["status"], "CLOSED_PERMANENTLY")

    def test_store_missing_from_search_is_checked_with_place_details(self):
        self.run_day(DAY1)
        self.api.hidden.add("sbux-a")
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.api.removed.add("sbux-b")
        self.run_day(DAY2)
        self.assertEqual(self.closure("sbux-a")["state"], "active")
        self.assertIsNone(self.closure("sbux-b"))
        status_b = self.db.execute("SELECT status FROM places WHERE place_id = 'sbux-b'").fetchone()[0]
        self.assertEqual(status_b, "NOT_FOUND")

    def test_include_existing_closures_on_first_run(self):
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.run_day(DAY1)
        self.assertIsNone(self.closure("sbux-a"))
        self.run_day(DAY2, include_existing=True)
        self.assertEqual(self.closure("sbux-a")["baseline"], 1)
        leads = self.read_leads()
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0]["closure_detected"], "already closed at first scan")

    def test_confirm_scans_waits_for_a_second_sighting(self):
        cfg = base_config(confirm_scans=2)
        self.run_day(DAY1, cfg=cfg)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.run_day(DAY2, cfg=cfg)
        self.assertEqual(self.read_leads(), [])
        self.run_day(DAY3, cfg=cfg)
        self.assertEqual(len(self.read_leads()), 2)

    def test_dismissed_closure_is_excluded(self):
        self.run_day(DAY1)
        self.api.places["sbux-a"]["businessStatus"] = "CLOSED_PERMANENTLY"
        s = self.run_day(DAY2)
        self.assertTrue(s.dismiss("sbux-a"))
        s.export(self.out)
        self.assertEqual(self.read_leads(), [])
        self.assertEqual(list((self.out / "drafts").glob("*.txt")), [])

    def test_budget_stop_marks_scan_incomplete(self):
        self.run_day(DAY1)
        self.api.hidden.add("sbux-b")
        self.api.places["sbux-b"]["businessStatus"] = "CLOSED_PERMANENTLY"
        self.api.max_calls = self.api.calls + 1  # the search page fits; the details lookup does not
        s = scout.Scout(self.cfg, self.db, self.api, self.fetcher, now=DAY2)
        s.scan_watch(self.cfg["watches"][0])
        self.assertIsNone(self.closure("sbux-b"))
        last = self.db.execute("SELECT complete FROM scans ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertEqual(last, 0)
        status_b = self.db.execute("SELECT status FROM places WHERE place_id = 'sbux-b'").fetchone()[0]
        self.assertEqual(status_b, "OPERATIONAL")  # unseen is not the same as closed


class TextHelpersTests(unittest.TestCase):
    def test_extract_emails_handles_common_formats(self):
        page = """
          <a href="mailto:Info@CafeOne.com?subject=Hi">Mail</a>
          <p>orders&#64;cafeone.com</p>
          <a href="/cdn-cgi/l/email-protection#{cf}">[email&#160;protected]</a>
          <p>events (at) cafeone (dot) com</p>
          <img src="logo@2x.png"> <script>var x = "tracker@sentry.io";</script>
          <p>you@example.com</p>
        """.format(cf=self._cf("owner@cafeone.com"))
        emails = scout.extract_emails(page)
        self.assertEqual(emails[:2], ["owner@cafeone.com", "info@cafeone.com"])
        self.assertIn("orders@cafeone.com", emails)
        self.assertIn("events@cafeone.com", emails)
        self.assertNotIn("you@example.com", emails)
        self.assertFalse(any("png" in e or "sentry" in e for e in emails))

    @staticmethod
    def _cf(email, key=0x42):
        return f"{key:02x}" + "".join(f"{ord(ch) ^ key:02x}" for ch in email)

    def test_pick_best_prefers_site_domain_role_address(self):
        emails = ["webdesigner@agency.com", "privacy@cafeone.com", "jane.smith@gmail.com", "hello@cafeone.com"]
        self.assertEqual(scout.pick_best_email(emails, "cafeone.com"), "hello@cafeone.com")
        self.assertEqual(scout.pick_best_email(["webdesigner@agency.com", "beans@gmail.com"], "cafeone.com"),
                         "beans@gmail.com")

    def test_chain_matching(self):
        block = ["Dunkin", "Peet's Coffee", "Starbucks", "7 Brew"]
        self.assertTrue(scout.is_chain("Dunkin'", block))
        self.assertTrue(scout.is_chain("Peets Coffee & Tea", block))
        self.assertTrue(scout.is_chain("STARBUCKS RESERVE", block))
        self.assertTrue(scout.is_chain("7 Brew Drive-Thru Coffee", block))
        self.assertFalse(scout.is_chain("Mozart's Coffee Roasters", block))
        self.assertFalse(scout.is_chain("Dunkinson Cafe", block))

    def test_registered_domain(self):
        self.assertEqual(scout.registered_domain("shop.cafe.co.uk"), "cafe.co.uk")
        self.assertEqual(scout.registered_domain("order.mycafe.com"), "mycafe.com")

    def test_platform_websites_are_not_scraped(self):
        f = FakeFetcher()
        email, source = scout.find_business_email(f, "https://www.instagram.com/littlecafe/")
        self.assertEqual(email, "")
        self.assertIn("instagram.com", source)
        self.assertEqual(f.fetched, [])

    def test_config_validation(self):
        with self.assertRaises(scout.ConfigError):
            scout.normalize_config({"watches": [{"name": "x", "city": "Austin"}]})
        with self.assertRaises(scout.ConfigError):
            scout.normalize_config({"watches": [{"name": "x", "city": "A", "chain": "B", "bounds": [1, 2]}]})
        cfg = scout.normalize_config(json.loads(Path(scout.HERE, "config.example.json").read_text()))
        self.assertEqual([w["name"] for w in cfg["watches"]], ["starbucks-austin", "walgreens-austin"])
        self.assertFalse(cfg["watches"][1]["enabled"])
        self.assertNotIn("_note", cfg["watches"][1])


class Handler(http.server.BaseHTTPRequestHandler):
    routes = {
        "/robots.txt": (200, "User-agent: *\nDisallow: /private\n"),
        "/": (200, '<a href="/about">About us</a> <a href="/contact">Contact</a> <a href="https://other.test/contact">x</a>'),
        "/contact": (200, "<p>Reach us at <a href='mailto:hi@127.0.0.1.test'>hi</a> or beans@gmail.com</p>"),
        "/about": (200, "<p>Family owned since 1999.</p>"),
        "/private": (200, "secret@gmail.com"),
        "/store-closed": (200, "<h2>This store is permanently closed.</h2>"),
        "/store-live": (200, "<h2>Open 6am-9pm</h2>"),
    }

    def do_GET(self):
        if self.path == "/old-store":
            self.send_response(301)
            self.send_header("Location", "/store-locator")
            self.end_headers()
            return
        if self.path == "/store-locator":
            status, body = 200, "<h1>Find a store</h1>"
        else:
            status, body = self.routes.get(self.path, (404, "nope"))
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class FetcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_follows_contact_link_and_prefers_free_mail_over_unrelated_domain(self):
        email, source = scout.find_business_email(scout.Fetcher(), self.base + "/")
        self.assertEqual(email, "beans@gmail.com")
        self.assertEqual(source, self.base + "/contact")

    def test_robots_txt_is_respected(self):
        page = scout.Fetcher().get(self.base + "/private")
        self.assertTrue(page.blocked)

    def test_store_site_checks(self):
        f = scout.Fetcher()
        self.assertIn("404", scout.check_store_site(f, self.base + "/gone"))
        self.assertIn("mentions closure", scout.check_store_site(f, self.base + "/store-closed"))
        self.assertIn("redirects", scout.check_store_site(f, self.base + "/old-store"))
        self.assertIn("still live", scout.check_store_site(f, self.base + "/store-live"))
        self.assertEqual(scout.check_store_site(f, ""), "no store page listed")


class PlacesClientTests(unittest.TestCase):
    def test_text_search_request_shape_and_pagination(self):
        sent = []
        pages = [{"places": [{"id": "1"}], "nextPageToken": "tok"}, {"places": [{"id": "2"}]}]

        def fake_urlopen(req, timeout):
            sent.append(req)
            return io.BytesIO(json.dumps(pages[len(sent) - 1]).encode())

        client = scout.PlacesClient("KEY", page_delay=0)
        rect = scout.Rect(30.1, -97.9, 30.5, -97.5)
        with mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            got = [p for page in client.text_search_pages("Starbucks", scout.SCAN_MASK, rect) for p in page]
        self.assertEqual([p["id"] for p in got], ["1", "2"])
        self.assertEqual(client.calls, 2)
        first, second = (json.loads(r.data) for r in sent)
        self.assertEqual(sent[0].full_url, "https://places.googleapis.com/v1/places:searchText")
        self.assertEqual(sent[0].get_header("X-goog-api-key"), "KEY")
        self.assertIn("nextPageToken", sent[0].get_header("X-goog-fieldmask"))
        self.assertEqual(first, {"textQuery": "Starbucks", "pageSize": 20, "locationRestriction": {"rectangle": {
            "low": {"latitude": 30.1, "longitude": -97.9}, "high": {"latitude": 30.5, "longitude": -97.5}}}})
        self.assertEqual(second["pageToken"], "tok")

    def test_nearby_and_details_requests(self):
        sent = []

        def fake_urlopen(req, timeout):
            sent.append(req)
            return io.BytesIO(b'{"places": []}')

        client = scout.PlacesClient("KEY")
        with mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            client.nearby(30.0, -97.0, 1609.344, ["coffee_shop"], scout.NEARBY_MASK)
            client.details("ChIJ/abc", scout.DETAILS_MASK)
        body = json.loads(sent[0].data)
        self.assertEqual(body["locationRestriction"]["circle"]["radius"], 1609.344)
        self.assertEqual(body["rankPreference"], "DISTANCE")
        self.assertEqual(body["maxResultCount"], 20)
        self.assertEqual(sent[1].full_url, "https://places.googleapis.com/v1/places/ChIJ%2Fabc")
        self.assertEqual(sent[1].get_method(), "GET")
        self.assertIn("movedPlaceId", sent[1].get_header("X-goog-fieldmask"))

    def test_budget_is_enforced(self):
        client = scout.PlacesClient("KEY", max_calls=0)
        with self.assertRaises(scout.BudgetExceeded):
            client.details("x", scout.DETAILS_MASK)


class CliTests(unittest.TestCase):
    def test_run_without_key_explains_setup(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {}, clear=True):
            code = scout.main(["--db", f"{tmp}/s.db", "--out", f"{tmp}/out", "run"])
        self.assertEqual(code, 2)

    def test_status_and_export_work_offline(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(scout.main(["--db", f"{tmp}/s.db", "--out", f"{tmp}/out", "status"]), 0)
            self.assertEqual(scout.main(["--db", f"{tmp}/s.db", "--out", f"{tmp}/out", "export"]), 0)
            self.assertTrue(Path(tmp, "out", "leads.csv").exists())


if __name__ == "__main__":
    unittest.main()
