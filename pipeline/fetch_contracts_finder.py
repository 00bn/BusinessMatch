"""Download every Contracts Finder tender notice published in a date range,
as OCDS release packages, into a folder the import job reads.

    python -m pipeline.fetch_contracts_finder --from 2026-11-06 --to 2026-12-06
    python -m pipeline.import_job --path data/raw/

It deliberately takes no keywords or company filter: the tender pool should
be whatever buyers actually published, not tenders picked to match the
companies we test with, or evaluation results would flatter the rankers.
"""
from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import httpx

SEARCH_URL = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search"
PAGE_SIZE = 100  # the API's maximum
# Opportunities only: not planning (early market engagement) or award notices.
STAGES = "tender"
USER_AGENT = "BusinessMatch tender importer"
SECONDS_BETWEEN_PAGES = 1.0
MAX_ATTEMPTS = 5
RETRY_STATUSES = {429, 500, 502, 503, 504}
DEFAULT_OUT = Path("data/raw")


def _wait_seconds(response: httpx.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After", "")
    if retry_after.isdigit():
        return float(retry_after)
    return 5.0 * 2**attempt  # 5, 10, 20, 40 s


def _get_json(
    client: httpx.Client, url: str, params: dict | None, sleep: Callable[[float], None]
) -> dict:
    for attempt in range(MAX_ATTEMPTS):
        response = client.get(url, params=params)
        if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
            sleep(_wait_seconds(response, attempt))
            continue
        response.raise_for_status()
        return response.json()
    raise AssertionError("unreachable: the last attempt either returns or raises")


def fetch_pages(
    client: httpx.Client,
    published_from: date,
    published_to: date,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[dict]:
    """Yield each page (an OCDS release package) of tender notices published
    from `published_from` to `published_to`, both days included, following the
    API's `links.next` until there are no more pages."""
    params: dict | None = {
        "stages": STAGES,
        "publishedFrom": f"{published_from.isoformat()}T00:00:00",
        "publishedTo": f"{(published_to + timedelta(days=1)).isoformat()}T00:00:00",
        "limit": PAGE_SIZE,
    }
    url: str | None = SEARCH_URL
    while url:
        package = _get_json(client, url, params, sleep)
        yield package

        next_url = (package.get("links") or {}).get("next")
        if next_url and urlparse(next_url).netloc != urlparse(SEARCH_URL).netloc:
            raise ValueError(f"Refusing to follow a next-page link to another site: {next_url}")
        url, params = next_url, None  # the next link already carries the query
        if url:
            sleep(SECONDS_BETWEEN_PAGES)


def fetch_to_folder(
    client: httpx.Client,
    published_from: date,
    published_to: date,
    out_dir: Path,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, int]:
    """Write each page as its own JSON file in `out_dir`. Re-running the same
    range overwrites the same files; the import job dedupes by ocid anyway."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"contracts_finder_{published_from.isoformat()}_{published_to.isoformat()}"
    pages = releases = 0
    ocids: set[str] = set()
    for pages, package in enumerate(fetch_pages(client, published_from, published_to, sleep), start=1):
        page_releases = package.get("releases") or []
        releases += len(page_releases)
        ocids.update(r["ocid"] for r in page_releases if r.get("ocid"))
        (out_dir / f"{stem}_p{pages:04d}.json").write_text(json.dumps(package))
    return {"pages": pages, "releases": releases, "tenders": len(ocids)}


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--from", dest="published_from", type=_parse_date, required=True,
                        help="first publication day, YYYY-MM-DD")
    parser.add_argument("--to", dest="published_to", type=_parse_date, default=date.today(),
                        help="last publication day, YYYY-MM-DD, included (default: today)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help=f"folder for the downloaded pages (default: {DEFAULT_OUT})")
    args = parser.parse_args()
    if args.published_to < args.published_from:
        parser.error("--to is before --from")

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60.0) as client:
        stats = fetch_to_folder(client, args.published_from, args.published_to, args.out)
    print(
        f"Fetched {stats['pages']} pages, {stats['releases']} releases "
        f"({stats['tenders']} distinct tenders) into {args.out}/"
    )
    print(f"Next: python -m pipeline.import_job --path {args.out}/")


if __name__ == "__main__":
    main()
