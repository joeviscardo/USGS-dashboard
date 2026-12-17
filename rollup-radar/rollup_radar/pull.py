"""Get the daily list of newly registered domains.

WhoisDS publishes a free zip of every domain registered on a given day
(tens of thousands of names). Its download link is the base64 of
"YYYY-MM-DD.zip"; the zip holds one file, domain-names.txt.
"""

from __future__ import annotations

import base64
import datetime as dt
import io
import zipfile
from pathlib import Path

from .net import Client, HttpError

WHOISDS_URL = "https://www.whoisds.com/whois-database/newly-registered-domains/{token}/nrd"


def whoisds_url(day: dt.date) -> str:
    token = base64.b64encode(f"{day.isoformat()}.zip".encode()).decode()
    return WHOISDS_URL.format(token=token)


def read_names(data: bytes) -> list[str]:
    """Domain names from a zip or plain-text payload, one per line."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = [n for n in zf.namelist() if n.endswith(".txt")] or zf.namelist()
            data = b"\n".join(zf.read(n) for n in members)
    text = data.decode("utf-8", "replace")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def load_file(path: str | Path) -> list[str]:
    return read_names(Path(path).read_bytes())


def download(client: Client, day: dt.date | None = None, save_dir: Path | None = None,
             lookback: int = 3) -> tuple[dt.date, list[str]]:
    """Download the newest available list, starting at `day` (default yesterday, UTC).

    The free list for a date appears a little after that day ends, so when a
    date is not published yet this steps back up to `lookback` days.
    """
    start = day or (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1))
    last_err = None
    for back in range(lookback + 1):
        d = start - dt.timedelta(days=back)
        cached = save_dir / f"{d.isoformat()}.txt" if save_dir else None
        if cached and cached.exists():
            return d, load_file(cached)
        try:
            data = client.get(whoisds_url(d), ttl=0)
        except HttpError as e:
            last_err = e
            continue
        if data[:2] != b"PK":
            # WhoisDS answers an unpublished date with an HTML page, not a 404.
            last_err = RuntimeError(f"no list published for {d}")
            continue
        names = read_names(data)
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_text("\n".join(names) + "\n")
        return d, names
    raise RuntimeError(f"could not download a domain list near {start}: {last_err}")
