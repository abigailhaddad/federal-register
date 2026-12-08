"""Calls to the official FederalRegister.gov API (no key) and to its full-text files.

Every request goes through get(), which retries 429/5xx/network errors with backoff and raises after the last try,
so a failure is never silently an empty result.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import time

import requests

BASE = "https://www.federalregister.gov/api/v1"
UA = {"User-Agent": "federal-register-mirror (github.com/abigailhaddad/federal-register)"}

# Every list-endpoint field except page_views, images and images_metadata (large, change daily, not about the document).
FIELDS = [
    "document_number", "publication_date", "type", "subtype", "title", "abstract", "action", "dates",
    "agencies", "cfr_references", "regulation_id_numbers", "docket_ids", "dockets", "comments_close_on",
    "comment_url", "regulations_dot_gov_url", "effective_on", "signing_date", "significant", "citation",
    "volume", "start_page", "end_page", "page_length", "executive_order_number", "executive_order_notes",
    "presidential_document_number", "proclamation_number", "correction_of", "corrections", "topics",
    "toc_subject", "toc_doc", "html_url", "pdf_url", "raw_text_url", "full_text_xml_url", "body_html_url",
    "json_url", "public_inspection_pdf_url", "disposition_notes", "not_received_for_publication",
]

_session = requests.Session()
_session.headers.update(UA)


class FetchError(RuntimeError):
    pass


def _read_body(r: requests.Response, deadline: float) -> None:
    """Read the whole body, giving up at `deadline` (time.monotonic). requests' timeout is per socket read, so a
    server that trickles bytes would otherwise hold a worker for as long as it likes."""
    chunks = []
    for chunk in r.iter_content(65536):
        if time.monotonic() > deadline:
            r.close()
            raise requests.Timeout("body not finished before the per-request time limit")
        chunks.append(chunk)
    r._content = b"".join(chunks)
    r._content_consumed = True


def get(url: str, params=None, tries: int = 8, timeout: int = 60, max_seconds: float = 300) -> requests.Response:
    """GET with retries. Returns the response for 200 and 404 (404 is an answer, not a transient error).
    Each try's connect, headers and body must finish within `timeout` seconds in all (a trickling body counts),
    and the call as a whole stops retrying after `max_seconds`: it raises FetchError instead of hanging."""
    last = None
    started = time.monotonic()
    for i in range(tries):
        if i and time.monotonic() - started > max_seconds:
            last = f"{last} (gave up after {max_seconds:.0f}s)"
            break
        try:
            r = _session.get(url, params=params, timeout=(15, timeout), allow_redirects=False, stream=True)
            _read_body(r, time.monotonic() + timeout)
            if r.status_code in (200, 404):
                return r
            if r.status_code in (301, 302, 303, 307, 308):
                # federalregister.gov sends bots to unblock.federalregister.gov; treat as throttling
                last = f"redirect to {r.headers.get('location')}"
            else:
                last = f"HTTP {r.status_code}"
                ra = r.headers.get("retry-after", "")
                if r.status_code == 429 and ra.isdigit():
                    time.sleep(min(300, int(ra), max(0, max_seconds - (time.monotonic() - started))))
                    continue
        except requests.RequestException as exc:
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(min(120, 2 ** (i + 1) + 1, max(0, max_seconds - (time.monotonic() - started))))
    raise FetchError(f"{url} failed after {i + 1} tries: {last}")


def documents_on(day: dt.date) -> tuple[list[dict], int]:
    """Every document the API lists for one publication date, and the API's own `count` for that query."""
    params = {"per_page": 1000, "order": "document_number",
              "conditions[publication_date][is]": day.isoformat(), "fields[]": FIELDS}
    r = get(f"{BASE}/documents.json", params=params)
    if r.status_code != 200:
        raise FetchError(f"documents for {day}: HTTP {r.status_code}")
    d = r.json()
    count = int(d.get("count") or 0)
    out = list(d.get("results") or [])
    nxt = d.get("next_page_url")
    while nxt:
        r = get(nxt)
        if r.status_code != 200:
            raise FetchError(f"next page for {day}: HTTP {r.status_code}")
        d = r.json()
        out.extend(d.get("results") or [])
        nxt = d.get("next_page_url")
    return out, count


def daily_counts(start: dt.date, end: dt.date) -> dict[str, int]:
    """The API's per-day document counts (facets/daily), keyed by ISO date, start..end inclusive."""
    params = {"conditions[publication_date][gte]": start.isoformat(),
              "conditions[publication_date][lte]": end.isoformat()}
    r = get(f"{BASE}/documents/facets/daily", params=params)
    if r.status_code != 200:
        raise FetchError(f"daily facet {start}..{end}: HTTP {r.status_code}")
    return {k: int(v["count"]) for k, v in r.json().items()}


def issue_toc(day: dt.date) -> set[str] | None:
    """Document numbers in FederalRegister.gov's table of contents for that day's issue; None if no issue."""
    r = get(f"{BASE}/issues/{day.isoformat()}.json")
    if r.status_code == 404:
        return None
    nums: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "document_numbers" and isinstance(v, list):
                    nums.update(str(n) for n in v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(r.json())
    return nums


_PRE = re.compile(r"<pre>(.*)</pre>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")


def is_document(text: str | None) -> bool:
    """Every GPO plain-text document opens with "[Federal Register Volume ...]". FederalRegister.gov has served
    "error code: 525" and Cloudflare 500/502 pages in its place with status 200 (15 rows of the mirror held them,
    found 2026-12-07; all 509,585 others had the header)."""
    return bool(text) and "[Federal Register" in text[:600]


def govinfo_url(url: str) -> str | None:
    """GPO's own copy, from a .../full_text/text/YYYY/MM/DD/<number>.txt address."""
    m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/([^/]+)\.txt$", url)
    return m and f"https://www.govinfo.gov/content/pkg/FR-{m[1]}-{m[2]}-{m[3]}/html/{m[4]}.htm"


# The first go at FederalRegister.gov when GPO has a copy: give up early. With the full retries each slow document
# held a worker about five minutes, and on 2026-12-08 the daily run got 36 of 100 texts in its hour.
QUICK = {"tries": 2, "timeout": 20, "max_seconds": 30}


def _text_from(url: str, **limits) -> tuple[str | None, str]:
    try:
        r = get(url, **{"tries": 8, **limits})
    except FetchError as exc:
        return None, f"error: {exc}"
    if r.status_code == 404:
        return None, "missing (HTTP 404)"
    body = r.content.decode("utf-8", errors="replace")
    m = _PRE.search(body)
    text = m.group(1) if m else body
    text = html.unescape(_TAG.sub("", text)).strip("\n")
    if not text.strip():
        return None, "empty"
    if not is_document(text):
        return None, f"error: not the document: {' '.join(text.split())[:60]!r}"
    return text, "ok"


def raw_text(url: str) -> tuple[str | None, str]:
    """(text, status). The .txt is GPO's plain text wrapped in <html><pre>; the wrapper and the few links
    inside it are removed and HTML entities decoded. When FederalRegister.gov is slow or answers with something else,
    GPO's govinfo.gov copy is used; if that fails too, FederalRegister.gov gets its full retries. Every fallback is
    logged with the reason. status is 'ok', 'empty', 'missing (HTTP 404)' or an error."""
    if not url:
        return None, "no raw_text_url"
    other_url = govinfo_url(url)
    if not other_url:
        return _text_from(url)
    started = time.monotonic()
    text, status = _text_from(url, **QUICK)
    if text is not None or not status.startswith("error"):
        return text, status
    waited = time.monotonic() - started
    other, other_status = _text_from(other_url)
    print(f"text fallback after {waited:.0f}s: {url}: {status[:200]} | govinfo: {other_status[:200]}", flush=True)
    if other_status == "ok":
        return other, "ok"
    return _text_from(url)
