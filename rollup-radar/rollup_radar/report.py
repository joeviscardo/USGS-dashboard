"""Write report.html: one self-contained page, data embedded, no CDN."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import store

WEEKS = 12
MAX_TRADES = 14


def build_payload(db, sample: bool = False) -> dict:
    scans = [dict(r) for r in db.execute("SELECT * FROM scans ORDER BY scan_date DESC LIMIT 60")]
    latest = scans[0] if scans else None
    until = latest["scan_date"] if latest else dt.date.today().isoformat()

    end_week = dt.date.fromisoformat(store.week_of(until))
    weeks = [(end_week - dt.timedelta(weeks=k)).isoformat() for k in range(WEEKS - 1, -1, -1)]
    by_trade = store.trade_weeks(db, weeks=WEEKS, until=until)
    trades = sorted(
        ({"trade": t, "counts": [c.get(w, 0) for w in weeks]} for t, c in by_trade.items()),
        key=lambda r: (-sum(r["counts"]), r["trade"]),
    )
    for t in trades:
        t["total"] = sum(t["counts"])
    if len(trades) > MAX_TRADES:
        rest = trades[MAX_TRADES - 1:]
        trades = trades[: MAX_TRADES - 1] + [{
            "trade": f"Other ({len(rest)} trades)",
            "counts": [sum(r["counts"][i] for r in rest) for i in range(WEEKS)],
            "total": sum(r["total"] for r in rest), "other": True,
        }]

    end = dt.date.fromisoformat(until)
    last7 = store.trade_counts(db, end - dt.timedelta(days=6), end)
    prior = store.trade_counts(db, end - dt.timedelta(days=34), end - dt.timedelta(days=7))
    top_trade = max(sorted(last7.items()), key=lambda kv: kv[1], default=(None, 0))

    cands = []
    for c in db.execute("SELECT * FROM candidates ORDER BY score DESC, first_seen DESC"):
        f = store.load_filings(db, c["domain"])
        best = f[0] if f else None
        cands.append({
            "domain": c["domain"], "trade": c["trade"], "name": c["name_guess"],
            "initials": c["initials"], "seen": c["first_seen"], "created": c["created"],
            "registrar": c["registrar"], "registrant": c["registrant"],
            "score": c["score"] or 0, "verified": bool(c["verified"]),
            "reasons": json.loads(c["reasons"] or "[]"),
            "filing": None if not best else {
                "entity": best.get("entity"), "match": best.get("match"),
                "date": best.get("file_date"),
                "amount": best.get("amount_sold") or best.get("amount_offered"),
                "fund": best.get("fund_type") or best.get("industry"),
                "persons": best.get("persons") or [], "url": best.get("url"),
            },
        })

    return {
        "generated": dt.datetime.now().isoformat(timespec="minutes"),
        "sample": sample,
        "latest": latest,
        "weeks": weeks,
        "trades": trades,
        "hot": sorted(store.hot_trades(db, until=until)),
        # A "busiest" trade needs at least two names and no tie for first.
        "top_trade": {"trade": top_trade[0], "count": top_trade[1],
                      "prior_weekly": round(prior.get(top_trade[0], 0) / 4, 1)}
                     if top_trade[1] >= 2 and list(last7.values()).count(top_trade[1]) == 1
                     else None,
        "candidates": cands,
        "totals": {
            "candidates": len(cands),
            "verified": sum(1 for c in cands if c["verified"]),
            "form_d": sum(1 for c in cands if c["filing"]),
        },
    }


def render(payload: dict) -> str:
    data = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", data)


def write(db, path: str | Path, sample: bool = False):
    Path(path).write_text(render(build_payload(db, sample=sample)), encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Roll-up Radar</title>
<style>
:root {
  color-scheme: light;
  --plane: #f9f9f9; --surface: #ffffff;
  --ink: #191919; --ink-2: #666666;
  --hair: #e7e7e7; --axis: #c2c2c2; --ring: rgba(11,11,11,0.10);
  --accent: #257de0; --track: #cce3fd; --good: #006c10;
  --seq-0: #f1f1f1;
  --seq-1: #cce3fd; --seq-2: #9dc8f7; --seq-3: #6aabf1;
  --seq-4: #338ced; --seq-5: #2370cd; --seq-6: #1757ac; --seq-7: #0e3d7e;
  --seq-ink-light: #0b0b0b; --seq-ink-dark: #ffffff;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --plane: #0b0b0b; --surface: #191919;
    --ink: #efefef; --ink-2: #9c9c9c;
    --hair: #303030; --axis: #474747; --ring: rgba(255,255,255,0.10);
    --accent: #338ced; --track: #0f4a96; --good: #53c556;
    --seq-0: #222222;
    --seq-1: #0f4a96; --seq-2: #1b64be; --seq-3: #257de0;
    --seq-4: #519ced; --seq-5: #84b9f3; --seq-6: #b6d5f8; --seq-7: #cce3fd;
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --plane: #0b0b0b; --surface: #191919;
  --ink: #efefef; --ink-2: #9c9c9c;
  --hair: #303030; --axis: #474747; --ring: rgba(255,255,255,0.10);
  --accent: #338ced; --track: #0f4a96; --good: #53c556;
  --seq-0: #222222;
  --seq-1: #0f4a96; --seq-2: #1b64be; --seq-3: #257de0;
  --seq-4: #519ced; --seq-5: #84b9f3; --seq-6: #b6d5f8; --seq-7: #cce3fd;
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--plane); color: var(--ink);
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 1240px; margin: 0 auto; padding: 28px 24px 60px; }
header { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
h1 { font-size: 24px; margin: 0 0 4px; font-weight: 650; letter-spacing: -0.01em; }
h2 { font-size: 16px; margin: 0; font-weight: 600; }
.sub { color: var(--ink-2); margin: 0; }
.banner { margin: 16px 0 0; padding: 10px 14px; border-radius: 8px; border: 1px solid var(--ring);
  background: var(--surface); color: var(--ink-2); }
.banner strong { color: var(--ink); }
button.ghost { font: inherit; color: var(--ink-2); background: none; border: 1px solid var(--ring);
  border-radius: 6px; padding: 5px 10px; cursor: pointer; }
button.ghost:hover { color: var(--ink); }
.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 20px 0; }
.tile, .card { background: var(--surface); border: 1px solid var(--ring); border-radius: 12px; }
.tile { padding: 14px 16px; }
.tile .label { color: var(--ink-2); font-size: 13px; }
.tile .value { font-size: 26px; font-weight: 600; margin-top: 4px; }
.tile .note { color: var(--ink-2); font-size: 12px; margin-top: 2px; }
.card { padding: 18px 18px 14px; margin-bottom: 16px; }
.card-head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
.card-head > div { flex: 1 1 420px; }
.card-head > button { flex: none; }
.card-head p { margin: 2px 0 0; color: var(--ink-2); font-size: 13px; max-width: 860px; }

/* heatmap */
.heat-scroll { overflow-x: auto; }
table.heat { border-collapse: separate; border-spacing: 2px; font-variant-numeric: tabular-nums; width: 100%; }
table.heat th { font-weight: 400; color: var(--ink-2); font-size: 12px; white-space: nowrap; }
table.heat thead th { padding: 0 0 4px; text-align: center; min-width: 40px; }
table.heat thead th:first-child { text-align: left; }
table.heat tbody th { text-align: left; padding-right: 10px; color: var(--ink); font-size: 13px; }
table.heat td.cell { min-width: 40px; height: 28px; border-radius: 4px; text-align: center; font-size: 12px;
  background: var(--seq-0); cursor: default; outline-offset: 1px; }
table.heat td.cell:focus-visible { outline: 2px solid var(--ink); }
table.heat td.total { color: var(--ink-2); padding-left: 10px; font-size: 12px; text-align: right; }
table.heat.as-table td.cell { background: transparent !important; color: var(--ink) !important; }
.hot-dot { display: inline-block; font-size: 11px; color: var(--ink-2); border: 1px solid var(--ring);
  border-radius: 999px; padding: 0 6px; margin-left: 6px; }
.scale { display: flex; align-items: center; gap: 6px; color: var(--ink-2); font-size: 12px; margin-top: 10px; }
.scale span.sw { width: 22px; height: 10px; border-radius: 3px; display: inline-block; }
.tip { position: fixed; pointer-events: none; background: var(--surface); color: var(--ink);
  border: 1px solid var(--ring); border-radius: 8px; padding: 6px 9px; font-size: 12px;
  box-shadow: 0 4px 14px rgba(0,0,0,0.12); display: none; z-index: 10; max-width: 260px; }
.tip b { font-weight: 600; }

/* filters + table */
.filters { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
.filters input[type=search], .filters select {
  font: inherit; color: var(--ink); background: var(--surface); border: 1px solid var(--axis);
  border-radius: 6px; padding: 6px 9px; }
.filters input[type=search] { min-width: 220px; }
.filters label { color: var(--ink-2); display: flex; align-items: center; gap: 6px; }
.count { color: var(--ink-2); margin-left: auto; font-size: 13px; }
.table-scroll { overflow-x: auto; }
table.cands { width: 100%; border-collapse: collapse; }
table.cands th { text-align: left; font-weight: 500; color: var(--ink-2); font-size: 12px;
  border-bottom: 1px solid var(--axis); padding: 6px 8px; white-space: nowrap; user-select: none; }
table.cands th.sortable { cursor: pointer; }
table.cands th.sorted::after { content: " \2193"; }
table.cands th.sorted.asc::after { content: " \2191"; }
table.cands td { border-bottom: 1px solid var(--hair); padding: 9px 8px; vertical-align: top; }
td.num { font-variant-numeric: tabular-nums; white-space: nowrap; }
.score { display: flex; align-items: center; gap: 8px; }
.score b { width: 18px; text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }
.meter { width: 54px; height: 6px; border-radius: 999px; background: var(--track); overflow: hidden; }
.meter i { display: block; height: 100%; border-radius: 999px; background: var(--accent); }
.dom { font-weight: 550; white-space: nowrap; }
.muted { color: var(--ink-2); }
.small { font-size: 12px; }
.ev-ok { color: var(--good); font-weight: 550; }
details summary { cursor: pointer; color: var(--ink-2); font-size: 12px; }
details ul { margin: 6px 0 0; padding-left: 16px; font-size: 12px; color: var(--ink-2); }
.more { text-align: center; margin-top: 12px; }
footer { color: var(--ink-2); font-size: 12px; margin-top: 24px; line-height: 1.6; }
footer p { margin: 0 0 6px; }
.empty { color: var(--ink-2); padding: 18px 0; text-align: center; }
@media (max-width: 820px) { .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Roll-up Radar</h1>
      <p class="sub" id="subtitle"></p>
    </div>
    <button class="ghost" id="theme" type="button" aria-label="Toggle light or dark theme">Theme</button>
  </header>
  <div class="banner" id="sample-banner" hidden><strong>Sample data.</strong> These names were made up to show how the report reads. Run <code>python radar.py run</code> to fill it with a real day's domains.</div>

  <section class="tiles" id="tiles" aria-label="Summary"></section>

  <section class="card" aria-labelledby="heat-title">
    <div class="card-head">
      <div>
        <h2 id="heat-title">Trades flagged by week</h2>
        <p>Roll-up-shaped names per trade, by the week their domain list came out (weeks start Monday; the last column is the week so far). "Spiking" marks a trade running at twice its usual pace over the last 7 days.</p>
      </div>
      <button class="ghost" id="heat-toggle" type="button" aria-pressed="false">Table view</button>
    </div>
    <div class="heat-scroll"><table class="heat" id="heat"></table></div>
    <div class="scale" id="scale" aria-hidden="true"></div>
  </section>

  <section class="card" aria-labelledby="cand-title">
    <div class="card-head">
      <div>
        <h2 id="cand-title">Candidates</h2>
        <p>Every name the radar flagged, best evidence first. "Unverified" means nothing ties it to an investor yet: the Form D usually comes months after the domain.</p>
      </div>
    </div>
    <div class="filters" role="group" aria-label="Filter candidates">
      <input type="search" id="q" placeholder="Search domain, name, filer, person" aria-label="Search">
      <select id="trade" aria-label="Trade"><option value="">All trades</option></select>
      <label>Min score <select id="min"><option>1</option><option>3</option><option selected>4</option><option>5</option><option>6</option><option>7</option><option>8</option></select></label>
      <label><input type="checkbox" id="verified"> Evidence only</label>
      <span class="count" id="count" aria-live="polite"></span>
    </div>
    <div class="table-scroll">
      <table class="cands">
        <thead><tr>
          <th class="sortable sorted" data-k="score">Score</th>
          <th class="sortable" data-k="domain">Domain</th>
          <th class="sortable" data-k="trade">Trade</th>
          <th class="sortable" data-k="seen">Seen</th>
          <th>Registration</th>
          <th>Evidence</th>
          <th>Why</th>
        </tr></thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
    <div class="more"><button class="ghost" id="more" type="button" hidden>Show more</button></div>
  </section>

  <footer>
    <p><b>How it works.</b> Each day WhoisDS publishes every newly registered domain. The radar keeps .com names shaped like &lt;brand&gt;&lt;trade&gt;&lt;group | partners | holdings | alliance | brands&gt;, looks each one up in RDAP (registrar, date, registrant when not redacted) and searches SEC EDGAR for a Form D filed under the name or its initials, then scores it 1&ndash;10. Older finds are re-checked weekly because the filing usually trails the domain.</p>
    <p><b>Read it as a lead list, not a conclusion.</b> Scores are heuristics; initials matches in particular need checking by hand. Sources: whoisds.com, RDAP (rdap.verisign.com), SEC EDGAR full-text search.</p>
  </footer>
</div>
<div class="tip" id="tip" role="tooltip"></div>
<script type="application/json" id="data">__DATA__</script>
<script>
(function () {
  "use strict";
  var D = JSON.parse(document.getElementById("data").textContent);
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) for (var k in attrs) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "cls") n.className = attrs[k];
      else n.setAttribute(k, attrs[k]);
    }
    (kids || []).forEach(function (c) { if (c != null) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return n;
  }
  var fmt = new Intl.NumberFormat("en-US");
  function money(v) {
    if (v == null) return "";
    if (v >= 1e9) return "$" + (v / 1e9).toFixed(1).replace(/\.0$/, "") + "B";
    if (v >= 1e6) return "$" + (v / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
    if (v >= 1e3) return "$" + Math.round(v / 1e3) + "K";
    return "$" + fmt.format(v);
  }
  function shortDate(iso) {
    if (!iso) return "";
    var d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  }
  function longDate(iso) {
    if (!iso) return "";
    var d = new Date(iso + "T00:00:00");
    return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  // theme toggle: OS setting by default, the button overrides both ways
  $("theme").addEventListener("click", function () {
    var root = document.documentElement;
    var dark = root.dataset.theme ? root.dataset.theme === "dark"
      : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
  });

  // header
  var L = D.latest;
  $("subtitle").textContent = L
    ? "Domain list of " + longDate(L.scan_date) + " (" + L.source + ") \u00b7 built " + D.generated.replace("T", " ")
    : "No scans yet \u00b7 built " + D.generated.replace("T", " ");
  if (D.sample) $("sample-banner").hidden = false;

  // tiles
  var tiles = [
    { label: "Domains scanned", value: L ? fmt.format(L.total) : "\u2013", note: L ? "on " + longDate(L.scan_date) : "" },
    { label: "Flagged", value: L ? fmt.format(L.flagged) : "\u2013", note: L ? "roll-up-shaped names that day" : "" },
    { label: "Tied to a Form D", value: fmt.format(D.totals.form_d), note: "of " + fmt.format(D.totals.candidates) + " names tracked" },
    { label: "Busiest trade, last 7 days", value: D.top_trade ? D.top_trade.trade : "None stands out",
      note: D.top_trade ? D.top_trade.count + " new names, vs " + D.top_trade.prior_weekly + " a week over the 4 weeks before"
                        : "no single trade has 2+ new names" }
  ];
  tiles.forEach(function (t) {
    $("tiles").appendChild(el("div", { cls: "tile" }, [
      el("div", { cls: "label", text: t.label }),
      el("div", { cls: "value", text: t.value }),
      el("div", { cls: "note", text: t.note })
    ]));
  });

  // heatmap
  var max = 0;
  D.trades.forEach(function (t) { t.counts.forEach(function (c) { if (c > max) max = c; }); });
  function step(c) {
    if (!c) return 0;
    if (max <= 7) return Math.min(7, c);
    return Math.max(1, Math.min(7, Math.ceil((c / max) * 7)));
  }
  var heat = $("heat"), tip = $("tip");
  if (!D.trades.length) {
    heat.appendChild(el("tbody", null, [el("tr", null, [el("td", { cls: "empty", text: "Nothing flagged yet." })])]));
  } else {
    var hr = el("tr", null, [el("th", { scope: "col" }, [el("span", { text: "Trade" })])]);
    D.weeks.forEach(function (w) { hr.appendChild(el("th", { scope: "col", text: shortDate(w) })); });
    hr.appendChild(el("th", { scope: "col", text: "Total" }));
    heat.appendChild(el("thead", null, [hr]));
    var body = el("tbody");
    D.trades.forEach(function (t) {
      var name = el("th", { scope: "row" }, [t.trade]);
      if (D.hot.indexOf(t.trade) >= 0) name.appendChild(el("span", { cls: "hot-dot", text: "spiking" }));
      var tr = el("tr", null, [name]);
      t.counts.forEach(function (c, i) {
        var s = step(c);
        var wk = "week of " + longDate(D.weeks[i]) + (i === D.weeks.length - 1 ? " (so far)" : "");
        var label = t.trade + ", " + wk + ": " + c + (c === 1 ? " name" : " names");
        var td = el("td", { cls: "cell", tabindex: "0", "aria-label": label });
        td.style.background = "var(--seq-" + s + ")";
        td.style.color = s >= 4 ? "var(--seq-ink-dark)" : "var(--seq-ink-light)";
        td.dataset.count = c;
        td.dataset.label = label;
        tr.appendChild(td);
      });
      tr.appendChild(el("td", { cls: "total", text: fmt.format(t.total) }));
      body.appendChild(tr);
    });
    heat.appendChild(body);
  }
  function showTip(target, x, y) {
    tip.textContent = "";
    var parts = target.dataset.label.split(": ");
    tip.appendChild(el("b", { text: parts[1] }));
    tip.appendChild(document.createTextNode(" \u00b7 " + parts[0]));
    tip.style.display = "block";
    var w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(window.innerWidth - w - 8, x + 12) + "px";
    tip.style.top = Math.max(8, y - h - 10) + "px";
  }
  heat.addEventListener("mousemove", function (e) {
    var c = e.target.closest("td.cell");
    if (c && !heat.classList.contains("as-table")) showTip(c, e.clientX, e.clientY); else tip.style.display = "none";
  });
  heat.addEventListener("mouseleave", function () { tip.style.display = "none"; });
  heat.addEventListener("focusin", function (e) {
    var c = e.target.closest("td.cell");
    if (c && !heat.classList.contains("as-table")) { var r = c.getBoundingClientRect(); showTip(c, r.right, r.top); }
  });
  heat.addEventListener("focusout", function () { tip.style.display = "none"; });
  $("heat-toggle").addEventListener("click", function () {
    var on = heat.classList.toggle("as-table");
    this.setAttribute("aria-pressed", on);
    this.textContent = on ? "Heatmap view" : "Table view";
    heat.querySelectorAll("td.cell").forEach(function (td) { td.textContent = on ? td.dataset.count : ""; });
  });
  // scale legend
  var sc = $("scale");
  sc.appendChild(el("span", { text: "Fewer" }));
  for (var i = 1; i <= 7; i++) { var sw = el("span", { cls: "sw" }); sw.style.background = "var(--seq-" + i + ")"; sc.appendChild(sw); }
  sc.appendChild(el("span", { text: "More (max " + max + " a week)" }));
  var none = el("span", { cls: "sw" }); none.style.background = "var(--seq-0)"; none.style.marginLeft = "12px";
  sc.appendChild(none); sc.appendChild(el("span", { text: "None" }));

  // candidates
  var trades = {};
  D.candidates.forEach(function (c) { trades[c.trade] = (trades[c.trade] || 0) + 1; });
  Object.keys(trades).sort().forEach(function (t) {
    $("trade").appendChild(el("option", { value: t, text: t + " (" + trades[t] + ")" }));
  });
  var sortKey = "score", sortAsc = false, shown = 100;

  function haystack(c) {
    var f = c.filing || {};
    return [c.domain, c.name, c.trade, c.registrant, c.registrar, f.entity, (f.persons || []).join(" ")].join(" ").toLowerCase();
  }
  function filtered() {
    var q = $("q").value.trim().toLowerCase(), t = $("trade").value,
        min = +$("min").value, ev = $("verified").checked;
    var out = D.candidates.filter(function (c) {
      return c.score >= min && (!t || c.trade === t) && (!ev || c.verified) && (!q || haystack(c).indexOf(q) >= 0);
    });
    out.sort(function (a, b) {
      var x = a[sortKey] || "", y = b[sortKey] || "";
      var r = x < y ? -1 : x > y ? 1 : 0;
      if (!r) r = (b.score - a.score) || ((b.seen || "") < (a.seen || "") ? -1 : 1);
      return sortAsc ? r : -r;
    });
    return out;
  }
  function evidence(c) {
    var f = c.filing;
    if (f) {
      var kids = [
        el("div", null, [el("span", { cls: "ev-ok", text: "\u2713 Form D " }),
          f.url ? el("a", { href: f.url, target: "_blank", rel: "noopener", text: f.entity || "filing" }) : (f.entity || "")]),
        el("div", { cls: "muted small", text: [
          f.match === "initials" ? "initials match, check by hand" : "name match",
          f.date ? "filed " + longDate(f.date) : "", f.amount ? money(f.amount) : "", f.fund || ""
        ].filter(Boolean).join(" \u00b7 ") })
      ];
      if (f.persons && f.persons.length) kids.push(el("div", { cls: "muted small", text: f.persons.slice(0, 3).join("; ") + (f.persons.length > 3 ? "; \u2026" : "") }));
      return el("td", null, kids);
    }
    if (c.registrant) return el("td", null, [el("div", { text: "Registrant: " + c.registrant })]);
    return el("td", { cls: "muted", text: "Unverified" });
  }
  function render() {
    var list = filtered(), tb = $("rows");
    tb.textContent = "";
    $("count").textContent = fmt.format(list.length) + " of " + fmt.format(D.candidates.length);
    if (!list.length) {
      tb.appendChild(el("tr", null, [el("td", { colspan: "7", cls: "empty", text: "No candidates match these filters." })]));
    }
    list.slice(0, shown).forEach(function (c) {
      var meter = el("span", { cls: "meter", "aria-hidden": "true" }, [el("i")]);
      meter.firstChild.style.width = (c.score * 10) + "%";
      var whois = "https://lookup.icann.org/en/lookup?name=" + encodeURIComponent(c.domain);
      tb.appendChild(el("tr", null, [
        el("td", null, [el("span", { cls: "score", "aria-label": "Score " + c.score + " of 10" }, [el("b", { text: String(c.score) }), meter])]),
        el("td", null, [el("div", { cls: "dom" }, [el("a", { href: whois, target: "_blank", rel: "noopener", text: c.domain })]),
                        el("div", { cls: "muted small", text: c.name })]),
        el("td", { text: c.trade }),
        el("td", { cls: "num", text: longDate(c.seen) }),
        el("td", null, [el("div", { cls: "num", text: c.created ? longDate(c.created) : "\u2013" }),
                        el("div", { cls: "muted small", text: c.registrar || "" })]),
        evidence(c),
        el("td", null, [el("details", null, [el("summary", { text: c.reasons.length + " signals" }),
          el("ul", null, c.reasons.map(function (r) { return el("li", { text: r }); }))])])
      ]));
    });
    $("more").hidden = list.length <= shown;
  }
  ["q", "trade", "min", "verified"].forEach(function (id) {
    $(id).addEventListener(id === "q" ? "input" : "change", function () { shown = 100; render(); });
  });
  $("more").addEventListener("click", function () { shown += 100; render(); });
  document.querySelectorAll("th.sortable").forEach(function (th) {
    th.addEventListener("click", function () {
      var k = th.dataset.k;
      if (k === sortKey) sortAsc = !sortAsc; else { sortKey = k; sortAsc = k === "domain" || k === "trade"; }
      document.querySelectorAll("th.sortable").forEach(function (o) { o.classList.remove("sorted", "asc"); });
      th.classList.add("sorted"); if (sortAsc) th.classList.add("asc");
      render();
    });
  });
  if (!D.candidates.some(function (c) { return c.score >= 4; })) $("min").value = "1";
  render();
})();
</script>
</body>
</html>
"""
