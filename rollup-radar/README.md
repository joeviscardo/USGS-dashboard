# Roll-up Radar

Spot private-equity roll-ups early by watching new domain registrations.

Before a buyer starts rolling up a fragmented local trade (garage doors, HVAC,
vet clinics), it needs a platform name, and a name needs a website. The domain
is often the first public trace, months before anything else:

```
domain registered        ->  Form D filed with the SEC  ->  press release  ->  acquisitions
<brand><trade>group.com      "<BRAND> I LLC", $35M,         "announces first
                             Private Equity Fund            partnership"
```

The radar automates the first two steps. Every day it:

1. **Pulls** the WhoisDS list of every domain registered the day before (tens of thousands of names).
2. **Filters** it to `.com` names shaped like `<brand><trade><group|partners|holdings|alliance|brands>`, such as `guildgaragegroup.com`, across about 55 trades that private equity buys.
3. **Checks** who is behind each one: RDAP for the registrar, date and registrant (when it isn't redacted), and SEC EDGAR full-text search for a Form D under the name or its initials. When it finds one, it reads the amount raised, the fund type and the people named.
4. **Scores** each name 1 to 10, gives the reasons, and keeps a running sheet. It re-checks older finds every week, because the Form D usually arrives months after the domain.
5. **Reports** the results as `out/report.html`, with a trade-by-week heatmap and a sortable candidate table, plus `out/radar_sheet.csv`.

Standard library only: Python 3.9+ and nothing to install.

## Quick start

```bash
cd rollup-radar
export RADAR_CONTACT="Your Name you@example.com"   # SEC asks bots to identify themselves
python radar.py run                                 # newest list -> sheet + report
open out/report.html
```

To preview the report without going online:

```bash
python radar.py demo          # made-up data, bannered as such -> out/demo/report.html
```

## Example

The pattern the radar looks for, checked live against public records:

```
$ python radar.py check guildgaragegroup.com

guildgaragegroup.com  score 9/10  (verified)
  name guess : Guild Garage Group  (initials GGG)
  registered : 2023-07-09 via GoDaddy.com, LLC
  registrant : redacted
  Form D     : GGG I LLC (initials match) filed 2024-03-06, $35,000,000, Private Equity Fund
               (plus the three executives and promoters named in the filing)
               https://www.sec.gov/Archives/edgar/data/2013182/000101359424000253/0001013594-24-000253-index.htm
```

The domain came eight months before the filing. Run every day, the radar would have flagged the name the day it was registered, then picked up the Form D on a weekly re-check.

## Commands

| Command | What it does |
|---|---|
| `python radar.py run` | Scan every unscanned WhoisDS list from the last four days, enrich, score, re-check older finds, write the report and `summary.md` |
| `python radar.py run --date 2026-12-15` | One specific day (WhoisDS keeps only the last few days free) |
| `python radar.py run --file domain-names.txt` | Use a list you already have (`.txt` or `.zip`) |
| `python radar.py run --no-enrich` | Filter and score on the name alone, with no lookups |
| `python radar.py run --limit 25` | Enrich only the 25 best-looking names (faster) |
| `python radar.py scan list.txt` | Just filter a list and print matches (`--json` for JSON) |
| `python radar.py check guildgaragegroup.com` | Look up specific domains you spotted yourself |
| `python radar.py recheck` | Ask EDGAR about earlier finds again |
| `python radar.py report` | Rebuild the report and CSV from the database |
| `python radar.py demo` | Build a report from made-up data, offline |

Everything lands in `out/`: `radar.db` (SQLite: the running sheet and filings), `cache.db` (cached HTTP responses), `radar_sheet.csv`, `report.html`, `summary.md`, and the downloaded lists in `out/lists/`. Add `--state FILE.sql` to any command to restore the running sheet from a SQL dump first and save it back after (see below).

## Scoring

Every point comes with a written reason, shown under "Why" in the report.

| Signal | Points |
|---|---|
| Trade word plus holding-company suffix (the base for any match) | +3 |
| Suffix is partners, holdings, alliance or brands rather than group | +1 |
| A coined brand (`guild`, `northstar`) | +1 |
| ...that is a typical platform word (`summit`, `legacy`, `apex`) | +1 |
| No brand at all (`roofinggroup.com`), or a place name (`texasroofinggroup.com`) | -1 |
| Corporate registrar (MarkMonitor, CSC, Com Laude...) | +1 |
| Visible registrant that reads like an investor (Capital, Partners, Equity...) | +2 |
| Form D under the name / under the initials | +3 / +2 |
| Form D filed as a private equity or pooled investment fund | +1 |
| Raised $10M or more | +1 |
| The trade is spiking: at least 2x its usual pace over the last 7 days | +1 |

The total is clamped to 1 to 10. A row is **verified** once a Form D or a visible registrant ties it to someone; everything else is a lead.

## Tuning

All the word lists live in [`rollup_radar/config.py`](rollup_radar/config.py): trades and their spellings, suffixes, platform brand words, place names, corporate registrars, and the exclusion list that stops `liverpoolgroup.com` from counting as a pool company. Edit them freely; the tests in `tests/` will tell you if a change breaks a known case.

```bash
python -m pytest tests -q     # 66 offline tests, no network
```

## Running it every day

The radar is meant to run daily: names are only useful if you see them the day they're registered, and the weekly EDGAR re-checks only work if the running sheet survives from one day to the next.

`daily.sh` does one scheduled run on a machine that starts empty each time (a cloud session, a CI job):

```bash
RADAR_CONTACT="Your Name you@example.com" bash rollup-radar/daily.sh
```

It rebuilds the database from `state/radar.sql`, scans every unscanned list from the last four days (so a missed day is made up the next morning), re-checks older names, then writes and stages:

| File in `state/` | What it is |
|---|---|
| `radar.sql` | The running sheet as a plain SQL dump: the state that carries over |
| `summary.md` | What this run turned up: lists scanned, new Form D matches, best new names |
| `radar_sheet.csv` | Every name tracked, best evidence first (GitHub shows it as a table) |
| `report.html` | The full report |

Commit and push those files and tomorrow's run picks up where today's left off. The HTTP cache (`state/cache.db`), the rebuilt database and downloaded lists stay out of git.

On a machine that keeps its files, plain cron works too, without `--state`:

```cron
30 7 * * *  cd /path/to/rollup-radar && RADAR_CONTACT="Your Name you@example.com" python3 radar.py run
```

A run takes about a minute per day of lists, rate-limited well under the SEC's 10 requests a second.

There is also [`PROMPT.md`](PROMPT.md), the same workflow written as instructions for an AI agent, if you would rather have Claude run and interpret it.

## Limits

- **It's a heuristic.** Plenty of flagged names are ordinary local businesses or domain speculators. Initials matches ("GGG I LLC") especially need checking by hand.
- **Most registrants are redacted.** RDAP still gives the registrar and date, but the owner usually stays hidden. EDGAR is where the real evidence comes from.
- **The filing trails the domain.** A name flagged today will rarely have a Form D yet. The weekly re-check keeps looking for a year.
- **Coined brands aren't split into words.** `bluesky` stays one word, so a filer called "Blue Sky Garage Group" is only found if EDGAR matches the initials.
- **The WhoisDS free list** holds at most 70,000 names a day (a sample, not every registration) and only the last few days. A missed day is gone unless you pay for their archive.
- **Registrant lookups need the registrar's RDAP server**, which differs by registrar (rdap.godaddy.com, rdap.cloudflare.com...). On a locked-down network that only allows the registry (rdap.verisign.com), you still get the date and registrar, just not the registrant.
- **"Auto group" is skipped on purpose.** Those are nearly always car dealerships.

## Responsible use

The radar reads public data only: a published domain list, RDAP, and SEC filings. It identifies itself to the SEC and stays inside the SEC's fair-access limits. It never contacts anyone. People named in Form D filings are executives and promoters of an offering, and the filings name them publicly. Treat the output as leads for your own research, not as investment advice or as proof of who owns a domain.
