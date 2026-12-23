import datetime as dt

import pyarrow as pa

import pytest
from fr_mirror import api, mirror

DOC = {"document_number": "2026-23732", "publication_date": "2026-11-20", "type": "Rule", "title": "T",
       "agencies": [{"raw_name": "OPM", "name": "Personnel Management Office", "id": 406, "slug": "x", "parent_id": None}],
       "cfr_references": [{"title": 5, "part": "2", "chapter": None}], "regulation_id_numbers": ["3206-AP19"],
       "docket_ids": ["OPM-2026-0562"], "comments_close_on": None, "volume": 91, "start_page": 75161,
       "corrections": [], "topics": ["Government employees"], "significant": None,
       "executive_order_number": 14000, "raw_text_url": "https://x/2026-23732.txt"}


def test_row_fits_schema():
    r = mirror.to_row(DOC, dt.datetime(2026, 11, 27, tzinfo=dt.timezone.utc))
    t = pa.Table.from_pylist([r], schema=mirror.SCHEMA)
    assert t.num_rows == 1
    assert r["agency_names"] == ["Personnel Management Office"]
    assert r["executive_order_number"] == "14000"
    assert r["publication_date"] == dt.date(2026, 11, 20)


def test_raw_text_strips_wrapper(monkeypatch):
    class R:
        status_code = 200
        content = b"<html><head><title>x</title></head><body><pre>\n[Federal Register Volume 91]\nA &amp; B <a href='y'>link</a>\n</pre></body></html>"
    monkeypatch.setattr(api, "get", lambda url, **limits: R())
    t, s = api.raw_text("https://x")
    assert s == "ok" and t == "[Federal Register Volume 91]\nA & B link"


def test_months_back_order():
    got = list(mirror.months_back(dt.date(2026, 2, 5), dt.date(2025, 11, 1)))
    assert got == [(2026, 2), (2026, 1), (2025, 12), (2025, 11)]


def test_stale_toc_entry_is_recorded_not_a_gap(monkeypatch):
    """2025-06-13: the issue TOC lists 2025-10750, which the API 404s and GPO's issue file doesn't contain."""
    day = dt.date(2025, 6, 13)
    doc = dict(DOC, document_number="2025-10751", publication_date="2025-06-13")
    monkeypatch.setattr(mirror, "download", lambda path: None)
    monkeypatch.setattr(api, "daily_counts", lambda a, b: {d.isoformat(): (1 if d == day else 0)
                                                            for d in (a + dt.timedelta(i) for i in range((b - a).days + 1))})
    monkeypatch.setattr(api, "documents_on", lambda d: ([doc], 1) if d == day else ([], 0))
    monkeypatch.setattr(api, "issue_toc", lambda d: {"2025-10751", "2025-10750"})
    monkeypatch.setattr(api, "raw_text", lambda url: ("text", "ok"))

    class R:
        status_code = 404
    monkeypatch.setattr(api, "get", lambda url, params=None: R())
    _, check = mirror.build_month(2025, 6, day)
    d = next(x for x in check["days"] if x["date"] == "2025-06-13")
    assert d["ok"] and d["toc_missing_from_listing"] == [] and d["toc_stale_entries"][0]["document_number"] == "2025-10750"


def test_month_that_shrinks_sharply_is_not_built(monkeypatch):
    """The Hub has 10 documents for the month; the API now lists 1 (an outage, say): refuse unless ALLOW_SHRINK."""
    import io

    import pyarrow.parquet as pq
    import pytest
    day = dt.date(2026, 11, 2)
    old = [mirror.to_row(dict(DOC, document_number=f"2026-0000{i}", publication_date="2026-11-02"),
                         dt.datetime(2026, 11, 27, tzinfo=dt.timezone.utc)) for i in range(10)]
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(old, schema=mirror.SCHEMA), buf)
    monkeypatch.setattr(mirror, "download", lambda path: buf.getvalue())
    doc = dict(DOC, document_number="2026-00000", publication_date="2026-11-02")
    monkeypatch.setattr(api, "daily_counts", lambda a, b: {day.isoformat(): 1})
    monkeypatch.setattr(api, "documents_on", lambda d: ([doc], 1) if d == day else ([], 0))
    monkeypatch.setattr(api, "issue_toc", lambda d: {"2026-00000"})
    monkeypatch.setattr(api, "raw_text", lambda url: ("text", "ok"))
    monkeypatch.delenv("ALLOW_SHRINK", raising=False)
    with pytest.raises(mirror.ShrinkError):
        mirror.build_month(2026, 11, day)
    monkeypatch.setenv("ALLOW_SHRINK", "1")
    table, _ = mirror.build_month(2026, 11, day)
    assert table.num_rows == 1


def test_shrink_guard_edges():
    mirror.check_shrink("2026-11", 0, 0)      # nothing before, nothing now
    mirror.check_shrink("2026-11", 5, 0)      # first build of a month
    mirror.check_shrink("2026-11", 80, 100)   # exactly 20% fewer is allowed
    import pytest
    with pytest.raises(mirror.ShrinkError):
        mirror.check_shrink("2026-11", 79, 100)


def test_daily_fails_when_a_day_is_short(monkeypatch):
    """The daily job uploads, then exits 1 when a day's rows differ from the API's count (2026-12-01 audit)."""
    day = dt.date(2026, 11, 20)
    docs = [dict(DOC, document_number=f"2026-2373{i}") for i in range(3)]
    monkeypatch.setattr(mirror, "today_et", lambda: day)
    monkeypatch.setattr(mirror, "download", lambda path: None)
    monkeypatch.setattr(api, "daily_counts", lambda a, b: {d.isoformat(): (3 if d == day else 0)
                                                            for d in (a + dt.timedelta(i) for i in range((b - a).days + 1))})
    monkeypatch.setattr(api, "issue_toc", lambda d: None)
    monkeypatch.setattr(api, "raw_text", lambda url: ("text", "ok"))
    monkeypatch.setattr(api, "documents_on", lambda d: (docs[:2], 3) if d == day else ([], 0))   # listing short by one
    assert mirror.cmd_daily(dry=True) == 1
    monkeypatch.setattr(api, "documents_on", lambda d: (docs, 3) if d == day else ([], 0))
    assert mirror.cmd_daily(dry=True) == 0


def _one_day(monkeypatch, n_docs, text):
    day = dt.date(2026, 11, 20)
    docs = [dict(DOC, document_number=f"2026-2373{i}") for i in range(n_docs)]
    monkeypatch.setattr(mirror, "today_et", lambda: day)
    monkeypatch.setattr(mirror, "download", lambda path: None)
    monkeypatch.setattr(api, "daily_counts", lambda a, b: {d.isoformat(): (n_docs if d == day else 0)
                                                            for d in (a + dt.timedelta(i) for i in range((b - a).days + 1))})
    monkeypatch.setattr(api, "issue_toc", lambda d: None)
    monkeypatch.setattr(api, "raw_text", text)
    monkeypatch.setattr(api, "documents_on", lambda d: (docs, n_docs) if d == day else ([], 0))


def test_daily_fails_when_a_text_fetch_errors(monkeypatch, capsys):
    """A text fetch that failed after its retries used to leave the daily run green."""
    _one_day(monkeypatch, 3, lambda url: (None, "error: HTTP 503"))
    assert mirror.cmd_daily(dry=True) == 1
    assert "without text" in capsys.readouterr().err
    _one_day(monkeypatch, 3, lambda url: (None, "missing (HTTP 404)"))   # a permanent 404 is not a run failure
    assert mirror.cmd_daily(dry=True) == 0


def test_daily_budget_stops_fetching_text_uploads_and_fails(monkeypatch, capsys):
    """After the time budget no more text is fetched; the month is still uploaded, the missing documents are marked
    for retry (an error status keeps the month incomplete) and the run fails."""
    calls = []
    _one_day(monkeypatch, 3, lambda url: calls.append(url) or ("t", "ok"))
    monkeypatch.setattr(mirror, "DAILY_MINUTES", -1)   # the deadline has already passed
    uploaded = []
    monkeypatch.setattr(mirror, "upload_month", lambda y, m, table, check, api_=None: uploaded.append(check))
    assert mirror.cmd_daily(dry=False) == 1
    assert calls == [] and len(uploaded) == 1
    assert uploaded[0]["text_ok"] == 0 and not uploaded[0]["complete"]
    assert all(f["text_status"] == mirror.TEXT_BUDGET_STATUS for f in uploaded[0]["text_failures"])


def test_get_gives_up_on_a_body_that_trickles(monkeypatch):
    """requests' timeout is per read: a server sending a byte at a time must still stop at the per-request limit."""
    import pytest

    class Trickle:
        status_code = 200
        headers = {}

        def iter_content(self, n):
            while True:
                yield b"x"

        def close(self):
            pass
    monkeypatch.setattr(api._session, "get", lambda *a, **k: Trickle())
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    with pytest.raises(api.FetchError):
        api.get("https://x", tries=2, timeout=0, max_seconds=0)


def test_get_stops_retrying_after_max_seconds(monkeypatch):
    import pytest

    class Down:
        status_code = 503
        headers = {}

        def iter_content(self, n):
            yield b""
    n = []
    monkeypatch.setattr(api._session, "get", lambda *a, **k: n.append(1) or Down())
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    with pytest.raises(api.FetchError, match="gave up"):
        api.get("https://x", tries=8, max_seconds=-1)
    assert len(n) == 1


class _Resp:
    status_code = 200

    def __init__(self, body):
        self.content = body.encode()


GOOD = "<html><body><pre>\n[Federal Register Volume 90]\n[FR Doc No: 2025-23144]\nText.\n</pre></body></html>"
TXT = "https://www.federalregister.gov/documents/full_text/text/2025/12/17/2025-23144.txt"


@pytest.mark.parametrize("junk", ["error code: 525",
                                  "<html><head><title>502 Bad Gateway</title></head><body>502 Bad Gateway</body></html>",
                                  "<html><body><h2>Request Access</h2>Please complete the CAPTCHA.</body></html>"])
def test_error_page_is_never_the_document(monkeypatch, junk):
    monkeypatch.setattr(api, "get", lambda url, **k: _Resp(junk))
    text, status = api.raw_text(TXT)
    assert text is None and status.startswith("error")


def test_error_page_falls_back_to_govinfo(monkeypatch):
    seen = []

    def get(url, **k):
        seen.append(url)
        return _Resp(GOOD if "govinfo" in url else "error code: 525")

    monkeypatch.setattr(api, "get", get)
    text, status = api.raw_text(TXT)
    assert status == "ok" and "[FR Doc No" in text
    assert seen[1] == "https://www.govinfo.gov/content/pkg/FR-2025-12-17/html/2025-23144.htm"


HEADER = "[Federal Register Volume 91]"
SLOW_TXT = "https://www.federalregister.gov/documents/full_text/text/2026/12/08/2026-24793.txt"


def _sources(monkeypatch, fr, govinfo):
    """Fake the two sites; returns the (site, limits) of every call."""
    calls = []

    def text_from(url, **limits):
        site = "govinfo" if "govinfo.gov" in url else "fr"
        calls.append((site, limits))
        return (govinfo if site == "govinfo" else fr)(limits)
    monkeypatch.setattr(api, "_text_from", text_from)
    return calls


def test_a_slow_federalregister_gets_a_short_try_then_govinfo(monkeypatch, capsys):
    calls = _sources(monkeypatch, lambda lim: (None, "error: gave up after 30s"), lambda lim: (HEADER, "ok"))
    assert api.raw_text(SLOW_TXT) == (HEADER, "ok")
    assert calls == [("fr", api.QUICK), ("govinfo", {})]
    assert "gave up after 30s" in capsys.readouterr().out


def test_without_a_govinfo_copy_federalregister_still_gets_its_full_retries(monkeypatch):
    slow_then_ok = lambda lim: (None, "error: slow") if lim else (HEADER, "ok")
    calls = _sources(monkeypatch, slow_then_ok, lambda lim: (None, "missing (HTTP 404)"))
    assert api.raw_text(SLOW_TXT) == (HEADER, "ok")
    assert [c[0] for c in calls] == ["fr", "govinfo", "fr"]


def test_a_429_wait_does_not_outlast_the_call_limit(monkeypatch):
    import pytest

    class R:
        status_code = 429
        headers = {"retry-after": "300"}

    class S:
        def get(self, *a, **k):
            return R()
    waits = []
    monkeypatch.setattr(api, "_session", S())
    monkeypatch.setattr(api, "_read_body", lambda r, d: None)
    monkeypatch.setattr(api.time, "sleep", waits.append)
    with pytest.raises(api.FetchError):
        api.get("https://x", tries=2, max_seconds=30)
    assert waits and max(waits) <= 30


@pytest.mark.parametrize("n_docs, problems", [(0, []), (1, ["2026-12-23"])])
def test_a_day_the_facet_leaves_out_is_a_problem_only_when_it_has_documents(monkeypatch, n_docs, problems):
    # 2026-12-23 at 8 a.m.: nothing published yet, the facet stopped at the 22nd, and the run failed
    day = dt.date(2026, 12, 23)
    doc = {**DOC, "publication_date": day.isoformat()}
    monkeypatch.setattr(api, "daily_counts", lambda a, b: {d.isoformat(): 0 for d in mirror.days_of(2026, 12, dt.date(2026, 12, 22))})
    monkeypatch.setattr(api, "documents_on", lambda d: ([doc] * n_docs, n_docs) if d == day else ([], 0))
    monkeypatch.setattr(api, "issue_toc", lambda d: {doc["document_number"]})
    monkeypatch.setattr(api, "raw_text", lambda url: ("text", "ok"))
    monkeypatch.setattr(mirror, "download", lambda path: None)
    _, check = mirror.build_month(2026, 12, day)
    assert check["days_with_problems"] == problems
