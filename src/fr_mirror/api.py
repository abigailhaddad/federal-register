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


def get(url: str, params=None, tries: int = 8, timeout: int = 60) -> requests.Response:
    """GET with retries. Returns the response for 200 and 404 (404 is an answer, not a transient error)."""
    last = None
    for i in range(tries):
        try:
            r = _session.get(url, params=params, timeout=timeout, allow_redirects=False)
            if r.status_code in (200, 404):
                return r
            if r.status_code in (301, 302, 303, 307, 308):
                # federalregister.gov sends bots to unblock.federalregister.gov; treat as throttling
                last = f"redirect to {r.headers.get('location')}"
            else:
                last = f"HTTP {r.status_code}"
                ra = r.headers.get("retry-after", "")
                if r.status_code == 429 and ra.isdigit():
                    time.sleep(min(300, int(ra)))
                    continue
        except requests.RequestException as exc:
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(min(120, 2 ** (i + 1) + 1))
    raise FetchError(f"{url} failed after {tries} tries: {last}")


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


def raw_text(url: str) -> tuple[str | None, str]:
    """(text, status). The .txt is GPO's plain text wrapped in <html><pre>; the wrapper and the few links
    inside it are removed and HTML entities decoded. status is 'ok', 'empty', 'missing (HTTP 404)' or an error."""
    if not url:
        return None, "no raw_text_url"
    try:
        r = get(url, tries=8)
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
    return text, "ok"
