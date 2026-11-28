import datetime as dt

import pyarrow as pa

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
        content = b"<html><head><title>x</title></head><body><pre>\n[FR Doc No: 1]\nA &amp; B <a href='y'>link</a>\n</pre></body></html>"
    monkeypatch.setattr(api, "get", lambda url, tries=5: R())
    t, s = api.raw_text("https://x")
    assert s == "ok" and t == "[FR Doc No: 1]\nA & B link"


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
