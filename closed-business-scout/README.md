# Closed-Business Scout

When a chain store closes, its regulars still need somewhere to go. This tool finds those moments and turns them into a lead list:

1. **Scan.** Every night, it checks every location of a chain in a city (for example, every Starbucks in Austin) with the Google Places API and records each store's business status.
2. **Flag.** It catches stores that just flipped to *Temporarily closed* or *Permanently closed*. It skips stores that moved, and checks the store's own web page as a second opinion.
3. **Find.** It finds independent businesses of the same type within 1 mile of each closure, leaving chains out.
4. **Contact.** It looks up each business's public email on its own website.
5. **Pitch.** It writes `leads.csv` (opens in Google Sheets or Excel) and one editable pitch draft per business, offering a geofenced ad campaign around the closed store.

Nothing is sent automatically. You review the leads and send the drafts yourself.

It needs only Python 3.9+ and no packages.

## Setup

1. **Get a Google Places API key.** In [Google Cloud Console](https://console.cloud.google.com/), create a project, turn on billing, enable **Places API (New)**, and create an API key. Restrict the key to Places API (New).
2. **Configure.** Copy `config.example.json` to `config.json`, then set your city, the chain to watch, and your name and prices for the pitch.
3. **Run:**

```bash
cd closed-business-scout
export GOOGLE_PLACES_API_KEY=your-key
python scout.py run
```

The first run is a **baseline**: it records which stores are open today, so it can't report closures yet. Each later run compares against the last one.

If you want leads on day one, add `--include-existing-closures`. That treats stores that are *already* closed as closures. Google keeps permanently closed places listed for a long time, so some of these closures may be old. `closures.csv` marks them `already closed at first scan`.

## Output (`out/`)

| File | What's in it |
|---|---|
| `leads.csv` | One row per (closed store, nearby business). Columns: closed store, closure status and date, site check, business, address, straight-line distance, email and the page it came from, phone, website, rating, and Google Maps links. |
| `closures.csv` | Every closure found, with its state: `active`, `moved`, `reopened` or `dismissed`. Also shows the site-check result and the lead count. |
| `drafts/*.txt` | One pitch per business, addressed to its email, using the nearest closure. These files are regenerated on every run, so copy a draft out before you edit it. |

## Commands

```bash
python scout.py run                       # scan, flag, find, look up emails, export (the nightly job)
python scout.py run --no-email            # skip the website email lookup
python scout.py scan                      # only scan and record closures
python scout.py leads                     # only vet closures, find nearby businesses, look up emails
python scout.py export                    # rewrite the CSVs and drafts from the database
python scout.py status                    # what's been seen so far
python scout.py dismiss PLACE_ID          # mark a false alarm; it stops producing leads
```

Global options go before the command: `--config`, `--db` (default `data/scout.db`) and `--out` (default `out/`).

## Configuration

```jsonc
{
  "radius_miles": 1.0,          // how far from the closed store to look for businesses
  "confirm_scans": 1,           // nights a store must show as closed before it produces leads; 2 filters data glitches
  "skip_moved": true,           // no leads for stores that relocated
  "max_api_calls_per_run": 400, // cost guard; the run stops cleanly at this limit
  // also: "moved_radius_miles": 0.5, "max_quadtree_depth": 4, "email_refresh_days": 30
  "watches": [
    {
      "name": "starbucks-austin",            // unique id
      "city": "Austin, TX",                  // looked up once for its map bounds
      "chain": "Starbucks",                  // search text; also excluded from leads
      "competitor_types": ["coffee_shop", "cafe"],  // Google place types to pitch
      "category_noun": "coffee shop",        // used in the pitch text
      "exclude_chains": [],                  // extra chains to skip for this watch
      "bounds": null                         // optional [south, west, north, east] instead of the city's bounds
      // optional: "chain_query" (search text) and "chain_name_regex" (which result names count as the chain)
    }
  ],
  "chain_blocklist": ["Dunkin", "Peet's Coffee", "..."],   // never pitched
  "pitch": {
    "sender_name": "...", "agency": "...", "sender_address": "...",
    "setup_fee": 600, "monthly_fee": 350, "min_ad_budget": 1000
    // optional: "subject_template", "body_template" (placeholders: {business_name}, {chain},
    // {closed_address}, {closed_street}, {closure_status_text}, {distance_mi}, {radius_miles},
    // {category_noun}, plus every pitch field)
  }
}
```

The scout works with any chain. The example config includes a Walgreens watch, turned off, that pitches independent pharmacies. Place types are listed on Google's [place types](https://developers.google.com/maps/documentation/places/web-service/place-types) page.

## How it decides

- **Finding every store.** Google returns at most 60 results per search. The scout searches the city's bounding box, and whenever a box hits that cap it splits the box into four and searches each part (up to 4 levels deep).
- **Stores that drop out of search.** If a store from last night doesn't appear in tonight's search, the scout looks it up by place ID. If Google no longer knows the place at all, it's marked `NOT_FOUND` and not treated as a closure, because place IDs can be retired for other reasons.
- **Moved, not closed.** A store counts as moved if Google gives a `movedPlaceId`, or if a new location of the same chain appeared within 0.5 miles in the last 60 days.
- **Site check.** The scout fetches the closed store's own page (from Google's `websiteUri`). A 404 or the words "permanently closed" support the closure; a live page means check it by hand. Treat the result as a hint, not proof.
- **Reopenings.** If a closed store comes back as operational, its closure becomes `reopened` and its leads leave the export.
- **Chains.** Any business whose name matches the watched chain, `chain_blocklist` or the watch's `exclude_chains` is skipped. Add regional chains for your area to the blocklist.
- **Emails.** The scout reads the business's homepage, then up to 3 contact or about pages on the same site. It checks `robots.txt` first, decodes common obfuscation (`info [at] cafe [dot] com`, Cloudflare-protected addresses), and prefers an address on the site's own domain (`info@`, `hello@`) over a free-mail address, and either of those over an unrelated one. Sites hosted on Instagram, Facebook, Yelp or ordering platforms are listed for you to look up by hand.

## Run it nightly

**GitHub Actions.** `.github/workflows/closed-business-scout.yml` runs every night at 09:17 UTC:

1. Add your key as a repository secret named `GOOGLE_PLACES_API_KEY` (Settings → Secrets and variables → Actions).
2. Merge the workflow to the default branch. GitHub only runs scheduled workflows from there.
3. Each run's `out/` folder is uploaded as an artifact named `leads-<run number>`.

The scan history is kept in the Actions cache. If the cache is ever evicted, the next run becomes a new baseline. You can also start a run by hand from the Actions tab.

**Or cron on your own machine:**

```
17 3 * * * cd /path/to/closed-business-scout && GOOGLE_PLACES_API_KEY=... python3 scout.py run >> scout.log 2>&1
```

## Cost

Google bills Places API requests by the fields they ask for. The scout asks for as few as it can:

- **Nightly scan.** Uses Text Search with basic fields: a few requests per city per night (more for big cities, which need more boxes).
- **Per closure.** One Place Details request and one Nearby Search request. These include website, phone and rating, which are billed at a higher tier.

Each run prints how many API calls it made, and `max_api_calls_per_run` caps it. Google includes a monthly free allowance for each request type. Check [current pricing](https://developers.google.com/maps/billing-and-pricing/pricing) against your own call counts.

## Before you send anything

- **Confirm the closure.** Look at the site-check column and click the Maps link, especially for *Temporarily closed* stores (renovations happen). `confirm_scans: 2` filters out one-night data glitches.
- **Cold email rules.** In the US, CAN-SPAM requires a truthful subject line, your physical address, and a working way to opt out. The default draft includes the last two. Honor every "no thanks". Other countries have stricter rules; Canada's CASL and the EU's GDPR, for example, may require consent first.
- **Google's terms.** The Google Maps Platform terms limit storing Places content (place IDs may be kept indefinitely) and showing it on non-Google maps. Keep the database private, and read the [Places API policies](https://developers.google.com/maps/documentation/places/web-service/policies) if you plan to build on this data.

## Tests

```bash
python -m unittest -v
```

The tests run offline against a fake Places API and a local web server. They cover baseline and closure detection, splitting boxes past the 60-result cap, moved and reopened stores, stores missing from search, the cost cap, chain filtering, email extraction and the request format.
