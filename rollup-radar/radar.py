#!/usr/bin/env python3
"""Roll-up Radar: spot private-equity roll-ups from newly registered domains.

  python radar.py run                      # new lists since last run -> sheet + report
  python radar.py run --file domains.txt   # use a list you already have
  python radar.py scan domains.txt         # filter only, no lookups
  python radar.py check guildgaragegroup.com
  python radar.py recheck                  # ask EDGAR about older finds again
  python radar.py report                   # rebuild report.html and the CSV
  python radar.py demo                     # preview the report with made-up data

Set RADAR_CONTACT="Your Name you@example.com" first: the SEC asks automated
clients to identify themselves.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from rollup_radar import pipeline, pull, report, store  # noqa: E402
from rollup_radar.match import scan  # noqa: E402
from rollup_radar.net import Client  # noqa: E402


def _paths(args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    return out, Path(args.db) if args.db else out / "radar.db"


def _open(args):
    """Database (rebuilt from --state when given) and an HTTP client whose
    cache lives in its own file, so it never ends up in the state dump."""
    out, db_path = _paths(args)
    if args.state and Path(args.state).exists():
        db = store.restore(db_path, args.state)
        pipeline.log(f"Restored the running sheet from {args.state}")
    else:
        db = store.connect(db_path)
    client = Client(cache=sqlite3.connect(str(out / "cache.db")))
    return out, db, client


def _finish(db, out: Path, args=None):
    n = store.export_csv(db, out / "radar_sheet.csv")
    report.write(db, out / "report.html")
    pipeline.log(f"Sheet: {out / 'radar_sheet.csv'} ({n} rows)")
    pipeline.log(f"Report: {out / 'report.html'}")
    if args is not None and args.state:
        store.dump(db, args.state)
        pipeline.log(f"Saved the running sheet to {args.state}")


def _print_top(db, scan_date: str | None = None, n: int = 15):
    q = "SELECT * FROM candidates"
    params: tuple = ()
    if scan_date:
        q += " WHERE first_seen = ?"
        params = (scan_date,)
    rows = db.execute(q + " ORDER BY score DESC, domain LIMIT ?", params + (n,)).fetchall()
    if not rows:
        print("No candidates.")
        return
    print(f"\n{'score':>5}  {'domain':40} {'trade':24} evidence")
    for r in rows:
        f = store.load_filings(db, r["domain"])
        ev = f"Form D: {f[0]['entity']}" if f else (r["registrant"] or "unverified")
        print(f"{r['score'] or 0:>5}  {r['domain']:40} {r['trade']:24} {ev}")


def _lists_to_scan(db, client, out: Path, args):
    """Yield (date, names) for each list to scan.

    With no --date, catch up: every day in the free window (yesterday and the
    three days before) that has not been scanned yet, oldest first. A missed
    run is then made up the next day.
    """
    if args.date:
        days = [dt.date.fromisoformat(args.date)]
    else:
        yesterday = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
        scanned = {r[0] for r in db.execute("SELECT scan_date FROM scans")}
        days = [yesterday - dt.timedelta(days=k) for k in range(3, -1, -1)]
        days = [d for d in days if d.isoformat() not in scanned]
        if not days:
            pipeline.log("Every list in the free window is already scanned.")
    for day in days:
        try:
            got, names = pull.download(client, day, save_dir=out / "lists", lookback=0)
        except Exception as e:
            pipeline.log(f"No list for {day}: {e}")
            continue
        yield got, names


def cmd_run(args):
    out, db, client = _open(args)
    scanned = []
    if args.file:
        names = pull.load_file(args.file)
        batches = [(args.date or dt.date.today().isoformat(), Path(args.file).name, names)]
    else:
        batches = ((d.isoformat(), f"WhoisDS {d.isoformat()}", n)
                   for d, n in _lists_to_scan(db, client, out, args))
    for scan_date, source, names in batches:
        pipeline.run_scan(
            db, client, names, scan_date, source, tlds=tuple(args.tlds.split(",")),
            do_enrich=not args.no_enrich, rdap=not args.no_rdap, edgar=not args.no_edgar,
            limit=args.limit,
        )
        scanned.append(scan_date)
    if not args.no_enrich and not args.no_edgar and not args.no_recheck:
        pipeline.recheck(db, client, limit=args.limit)
    for scan_date in scanned:
        _print_top(db, scan_date)
    info = store.summary(db, scanned)
    store.write_summary(info, out / "summary.md")
    pipeline.log(f"Summary: {out / 'summary.md'}"
                 f" ({'something new' if info['noteworthy'] else 'nothing new'})")
    _finish(db, out, args)


def cmd_scan(args):
    names = pull.load_file(args.file)
    hits = list(scan(names, tuple(args.tlds.split(","))))
    print(f"{len(names):,} domains, {len(hits)} roll-up-shaped names\n")
    if args.json:
        print(json.dumps([m.to_dict() for m in hits], indent=2))
        return
    for m in hits:
        print(f"{m.domain:42} {m.trade:26} {m.name_guess}")


def cmd_check(args):
    out, db, client = _open(args)
    done = pipeline.check_domains(db, client, args.domains, dt.date.today().isoformat())
    for d in done:
        r = db.execute("SELECT * FROM candidates WHERE domain = ?", (d,)).fetchone()
        print(f"\n{d}  score {r['score']}/10  ({'verified' if r['verified'] else 'unverified'})")
        print(f"  name guess : {r['name_guess']}  (initials {r['initials']})")
        print(f"  registered : {r['created'] or '?'} via {r['registrar'] or '?'}")
        print(f"  registrant : {r['registrant'] or 'redacted'}")
        for f in store.load_filings(db, d):
            amt = f.get("amount_sold") or f.get("amount_offered")
            print(f"  Form D     : {f['entity']} ({f['match']} match) filed {f['file_date']}"
                  f"{f', $' + format(amt, ',') if amt else ''}"
                  f"{', ' + f['fund_type'] if f.get('fund_type') else ''}")
            for p in f.get("persons") or []:
                print(f"               {p}")
            print(f"               {f['url']}")
        for reason in json.loads(r["reasons"] or "[]"):
            print(f"    {reason}")
    _finish(db, out, args)


def cmd_recheck(args):
    out, db, client = _open(args)
    pipeline.recheck(db, client, args.max_age, args.every, args.min_score, args.limit)
    _print_top(db)
    _finish(db, out, args)


def cmd_demo(args):
    from rollup_radar import sample
    out = Path(args.out) / "demo"
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / "demo.db"
    if db_path.exists():
        db_path.unlink()
    db = store.connect(db_path)
    sample.build(db)
    store.export_csv(db, out / "radar_sheet.csv")
    report.write(db, out / "report.html", sample=True)
    pipeline.log(f"Sample report (made-up data): {out / 'report.html'}")


def cmd_report(args):
    out, db, _ = _open(args)
    pipeline.rescore(db)
    _finish(db, out, args)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(HERE / "out"), help="output folder (default: ./out)")
    p.add_argument("--db", help="SQLite file (default: <out>/radar.db)")
    p.add_argument("--state", help="SQL dump to restore the running sheet from before the "
                                   "command and save it to afterwards (for scheduled runs)")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="pull a day's domains, flag, enrich, score, report")
    r.add_argument("--date", help="scan one list date YYYY-MM-DD (default: every unscanned "
                                  "day of the last four)")
    r.add_argument("--file", help="use a local domain list (.txt or .zip) instead")
    r.add_argument("--tlds", default="com", help="comma list of TLDs to keep (default: com)")
    r.add_argument("--no-enrich", action="store_true", help="skip RDAP and EDGAR lookups")
    r.add_argument("--no-rdap", action="store_true")
    r.add_argument("--no-edgar", action="store_true")
    r.add_argument("--no-recheck", action="store_true", help="skip re-checking older finds")
    r.add_argument("--limit", type=int, help="enrich at most N candidates")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("scan", help="filter a domain list, nothing else")
    s.add_argument("file")
    s.add_argument("--tlds", default="com")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_scan)

    c = sub.add_parser("check", help="look up specific domains")
    c.add_argument("domains", nargs="+")
    c.set_defaults(func=cmd_check)

    rc = sub.add_parser("recheck", help="ask EDGAR about older candidates again")
    rc.add_argument("--max-age", type=int, default=365, help="days back to keep checking")
    rc.add_argument("--every", type=int, default=7, help="days between checks of one domain")
    rc.add_argument("--min-score", type=int, default=4)
    rc.add_argument("--limit", type=int)
    rc.set_defaults(func=cmd_recheck)

    rp = sub.add_parser("report", help="rebuild report.html and radar_sheet.csv")
    rp.set_defaults(func=cmd_report)

    dm = sub.add_parser("demo", help="build a report from made-up data, offline")
    dm.set_defaults(func=cmd_demo)

    args = p.parse_args(argv)
    try:
        args.func(args)
    except BrokenPipeError:  # e.g. `python radar.py scan list.txt | head`
        sys.stderr.close()
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
