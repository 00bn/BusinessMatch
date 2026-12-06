import json
from datetime import date

import httpx
import pytest

from pipeline.fetch_contracts_finder import (
    MAX_ATTEMPTS,
    SEARCH_URL,
    fetch_pages,
    fetch_to_folder,
)

NEXT_URL = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search?cursor=abc"


def _package(ocids, next_url=None):
    package = {"releases": [{"ocid": o, "tender": {"title": o}} for o in ocids]}
    if next_url:
        package["links"] = {"next": next_url}
    return package


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_follows_next_links_and_writes_one_file_per_page(tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        if "cursor" in str(request.url):
            return httpx.Response(200, json=_package(["ocds-2", "ocds-3"]))
        return httpx.Response(200, json=_package(["ocds-1", "ocds-2"], next_url=NEXT_URL))

    stats = fetch_to_folder(
        _client(handler), date(2026, 11, 6), date(2026, 12, 6), tmp_path, sleep=lambda s: None
    )

    assert stats == {"pages": 2, "releases": 4, "tenders": 3}
    files = sorted(p.name for p in tmp_path.iterdir())
    assert files == [
        "contracts_finder_2026-11-06_2026-12-06_p0001.json",
        "contracts_finder_2026-11-06_2026-12-06_p0002.json",
    ]
    assert json.loads((tmp_path / files[0]).read_text())["releases"][0]["ocid"] == "ocds-1"

    first = requests[0].url
    assert str(first).startswith(SEARCH_URL)
    assert first.params["stages"] == "tender"
    assert first.params["limit"] == "100"
    assert first.params["publishedFrom"] == "2026-11-06T00:00:00"
    # --to is inclusive: the query runs up to the start of the following day.
    assert first.params["publishedTo"] == "2026-12-07T00:00:00"
    # The next link is followed as given, without re-adding the first query.
    assert str(requests[1].url) == NEXT_URL


def test_waits_as_told_on_rate_limit_then_retries():
    sleeps = []
    responses = iter([
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(200, json=_package(["ocds-1"])),
    ])

    pages = list(fetch_pages(_client(lambda r: next(responses)), date(2026, 12, 1), date(2026, 12, 1), sleeps.append))

    assert sleeps == [7.0]
    assert pages[0]["releases"][0]["ocid"] == "ocds-1"


def test_gives_up_after_repeated_server_errors():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    with pytest.raises(httpx.HTTPStatusError):
        list(fetch_pages(_client(handler), date(2026, 12, 1), date(2026, 12, 1), sleep=lambda s: None))
    assert len(calls) == MAX_ATTEMPTS


def test_refuses_a_next_link_to_another_site():
    def handler(request):
        return httpx.Response(200, json=_package(["ocds-1"], next_url="https://example.com/steal"))

    pages = fetch_pages(_client(handler), date(2026, 12, 1), date(2026, 12, 1), sleep=lambda s: None)
    with pytest.raises(ValueError, match="another site"):
        list(pages)


def test_fetched_pages_load_through_the_import_job(tmp_path):
    from pipeline.import_job import load_releases

    def handler(request):
        return httpx.Response(200, json=_package(["ocds-1", "ocds-2"]))

    fetch_to_folder(_client(handler), date(2026, 12, 1), date(2026, 12, 1), tmp_path, sleep=lambda s: None)
    assert [r["ocid"] for r in load_releases(tmp_path)] == ["ocds-1", "ocds-2"]
