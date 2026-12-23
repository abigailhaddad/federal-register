"""Build and publish the Federal Register mirror, one month file at a time.

Layout on Hugging Face (dataset abigailhaddad/federal-register):

    data/year=YYYY/YYYY-MM.parquet   every document published that month, with metadata and full text
    checks/months/YYYY-MM.json       per-day completeness for that month, and what couldn't be fetched
    checks/daily_counts.parquet      all months' per-day checks in one table (rebuilt by `summary`)
    checks/failures.parquet          every document whose text couldn't be fetched (rebuilt by `summary`)

A month is "complete" when, for every day, the rows we hold equal the API's own count for that day and every
document number in FederalRegister.gov's issue table of contents is among them. The backfill skips complete
months, so it can be stopped and restarted (resumable). Text is re-fetched only for documents that don't
already have it, so re-running a month costs one listing call per day plus the new documents.

    fr-mirror month 2026-11                # (re)build one month and upload it
    fr-mirror daily                        # this month, and last month during the first 10 days
    fr-mirror backfill --from-year 1994 --minutes 330   # newest incomplete month first, until time runs out
    fr-mirror summary                      # rebuild checks/daily_counts.parquet and checks/failures.parquet
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from . import api

REPO = os.environ.get("HF_REPO", "abigailhaddad/federal-register")
FIRST = dt.date(1994, 1, 1)
WORKERS = int(os.environ.get("FR_WORKERS", "3"))  # FederalRegister.gov serves full text at about 1 file a second per client whatever the concurrency

AGENCY = pa.struct([("name", pa.string()), ("raw_name", pa.string()), ("id", pa.int64()),
                    ("slug", pa.string()), ("parent_id", pa.int64())])
CFR = pa.struct([("title", pa.int64()), ("part", pa.string()), ("chapter", pa.string())])
SCHEMA = pa.schema([
    ("document_number", pa.string()),
    ("publication_date", pa.date32()),
    ("type", pa.string()),
    ("subtype", pa.string()),
    ("title", pa.string()),
    ("abstract", pa.string()),
    ("action", pa.string()),
    ("dates", pa.string()),
    ("agency_names", pa.list_(pa.string())),
    ("agencies", pa.list_(AGENCY)),
    ("cfr_references", pa.list_(CFR)),
    ("regulation_id_numbers", pa.list_(pa.string())),
    ("docket_ids", pa.list_(pa.string())),
    ("dockets_json", pa.string()),
    ("comments_close_on", pa.date32()),
    ("comment_url", pa.string()),
    ("regulations_dot_gov_url", pa.string()),
    ("effective_on", pa.date32()),
    ("signing_date", pa.date32()),
    ("significant", pa.bool_()),
    ("citation", pa.string()),
    ("volume", pa.int64()),
    ("start_page", pa.int64()),
    ("end_page", pa.int64()),
    ("page_length", pa.int64()),
    ("executive_order_number", pa.string()),
    ("executive_order_notes", pa.string()),
    ("presidential_document_number", pa.string()),
    ("proclamation_number", pa.string()),
    ("correction_of", pa.string()),
    ("corrections", pa.list_(pa.string())),
    ("topics", pa.list_(pa.string())),
    ("toc_subject", pa.string()),
    ("toc_doc", pa.string()),
    ("disposition_notes", pa.string()),
    ("not_received_for_publication", pa.string()),
    ("html_url", pa.string()),
    ("pdf_url", pa.string()),
    ("raw_text_url", pa.string()),
    ("full_text_xml_url", pa.string()),
    ("body_html_url", pa.string()),
    ("json_url", pa.string()),
    ("public_inspection_pdf_url", pa.string()),
    ("full_text", pa.string()),
    ("text_status", pa.string()),
    ("metadata_fetched_at", pa.timestamp("s", tz="UTC")),
    ("text_fetched_at", pa.timestamp("s", tz="UTC")),
])


# ---------- rows ----------

def _date(s):
    return dt.date.fromisoformat(s) if s else None


def _int(x):
    try:
        return int(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _str(x):
    if x is None:
        return None
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def to_row(d: dict, now: dt.datetime) -> dict:
    ags = [a for a in (d.get("agencies") or []) if isinstance(a, dict)]
    return {
        "document_number": d["document_number"],
        "publication_date": _date(d.get("publication_date")),
        "type": d.get("type"),
        "subtype": d.get("subtype"),
        "title": d.get("title"),
        "abstract": d.get("abstract"),
        "action": d.get("action"),
        "dates": d.get("dates"),
        "agency_names": [a.get("name") or a.get("raw_name") for a in ags],
        "agencies": [{"name": a.get("name"), "raw_name": a.get("raw_name"), "id": _int(a.get("id")),
                      "slug": a.get("slug"), "parent_id": _int(a.get("parent_id"))} for a in ags],
        "cfr_references": [{"title": _int(c.get("title")), "part": _str(c.get("part")), "chapter": _str(c.get("chapter"))}
                           for c in (d.get("cfr_references") or []) if isinstance(c, dict)],
        "regulation_id_numbers": [str(x) for x in (d.get("regulation_id_numbers") or [])],
        "docket_ids": [str(x) for x in (d.get("docket_ids") or [])],
        "dockets_json": json.dumps(d.get("dockets"), ensure_ascii=False) if d.get("dockets") else None,
        "comments_close_on": _date(d.get("comments_close_on")),
        "comment_url": d.get("comment_url"),
        "regulations_dot_gov_url": d.get("regulations_dot_gov_url"),
        "effective_on": _date(d.get("effective_on")),
        "signing_date": _date(d.get("signing_date")),
        "significant": d.get("significant"),
        "citation": d.get("citation"),
        "volume": _int(d.get("volume")),
        "start_page": _int(d.get("start_page")),
        "end_page": _int(d.get("end_page")),
        "page_length": _int(d.get("page_length")),
        "executive_order_number": _str(d.get("executive_order_number")),
        "executive_order_notes": _str(d.get("executive_order_notes")),
        "presidential_document_number": _str(d.get("presidential_document_number")),
        "proclamation_number": _str(d.get("proclamation_number")),
        "correction_of": _str(d.get("correction_of")),
        "corrections": [_str(x) for x in (d.get("corrections") or [])],
        "topics": [_str(x) for x in (d.get("topics") or [])],
        "toc_subject": d.get("toc_subject"),
        "toc_doc": d.get("toc_doc"),
        "disposition_notes": _str(d.get("disposition_notes")),
        "not_received_for_publication": _str(d.get("not_received_for_publication")),
        "html_url": d.get("html_url"),
        "pdf_url": d.get("pdf_url"),
        "raw_text_url": d.get("raw_text_url"),
        "full_text_xml_url": d.get("full_text_xml_url"),
        "body_html_url": d.get("body_html_url"),
        "json_url": d.get("json_url"),
        "public_inspection_pdf_url": d.get("public_inspection_pdf_url"),
        "full_text": None,
        "text_status": None,
        "metadata_fetched_at": now,
        "text_fetched_at": None,
    }


# ---------- Hugging Face ----------

def hf():
    from huggingface_hub import HfApi
    return HfApi(token=os.environ.get("HF_TOKEN") or None)


def month_path(y: int, m: int) -> str:
    return f"data/year={y}/{y}-{m:02d}.parquet"


def check_path(y: int, m: int) -> str:
    return f"checks/months/{y}-{m:02d}.json"


def download(path: str) -> bytes | None:
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import EntryNotFoundError, RepositoryNotFoundError
    try:
        p = hf_hub_download(REPO, path, repo_type="dataset", token=os.environ.get("HF_TOKEN") or None)
    except (EntryNotFoundError, RepositoryNotFoundError):
        return None
    except Exception as exc:  # 404s surface under several class names across huggingface_hub versions
        if "404" in str(exc) or "Entry Not Found" in str(exc):
            return None
        raise
    return Path(p).read_bytes()


def existing_checks() -> dict[str, dict]:
    """Every checks/months/*.json on the Hub, keyed 'YYYY-MM'."""
    out = {}
    try:
        files = [f for f in hf().list_repo_files(REPO, repo_type="dataset") if f.startswith("checks/months/")]
    except Exception as exc:
        if "404" in str(exc):
            return {}
        raise
    for f in files:
        b = download(f)
        if b:
            out[Path(f).stem] = json.loads(b)
    return out


# ---------- one month ----------

TEXT_BUDGET_STATUS = "error: not fetched, run's time budget spent"

def days_of(y: int, m: int, through: dt.date) -> list[dt.date]:
    last = min(dt.date(y, m, calendar.monthrange(y, m)[1]), through)
    return [dt.date(y, m, d) for d in range(1, last.day + 1)] if last >= dt.date(y, m, 1) else []


def build_month(y: int, m: int, through: dt.date, log=print, text_deadline: float | None = None) -> tuple[pa.Table, dict]:
    """Fetch one month (through `through`), reuse text already on the Hub, check every day.
    Past `text_deadline` (time.time()) no more text is fetched: those documents get an "error: ..." text_status,
    so the month is still uploaded with everything fetched so far and a later run retries them."""
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    days = days_of(y, m, through)
    prev: dict[str, dict] = {}
    b = download(month_path(y, m))
    if b:
        for r in pq.read_table(io.BytesIO(b)).to_pylist():
            prev[r["document_number"]] = r
    # the facet leaves out a last day with nothing published yet, so a day it does not list counts as 0
    facet = {d.isoformat(): 0 for d in days} | api.daily_counts(days[0], days[-1])

    rows: dict[str, dict] = {}
    day_checks = []
    for day in days:
        docs, api_count = api.documents_on(day)
        listed = len(docs)
        nums = [d["document_number"] for d in docs]
        dupes = len(nums) - len(set(nums))
        wrong_date = [d["document_number"] for d in docs if d.get("publication_date") != day.isoformat()]
        for d in docs:
            if d.get("publication_date") == day.isoformat():
                rows[d["document_number"]] = to_row(d, now)
        toc = api.issue_toc(day) if facet[day.isoformat()] or listed else None
        have = set(nums)
        missing_from_listing, toc_stale = [], []
        for n in sorted((toc or set()) - have):
            # FederalRegister.gov's issue table of contents sometimes keeps an entry the API doesn't have on that
            # day: a document that 404s (withdrawn) or that the API dates to another day. GPO's own issue file
            # agreed with the listing on all three such days checked (2025-06-13, 2025-09-23, 2026-07-28), so these
            # are recorded, not counted as gaps.
            r = api.get(f"{api.BASE}/documents/{n}.json", params={"fields[]": ["publication_date"]})
            if r.status_code == 404 or (r.status_code == 200 and r.json().get("publication_date") != day.isoformat()):
                toc_stale.append({"document_number": n, "api": "404" if r.status_code == 404 else r.json().get("publication_date")})
            else:
                missing_from_listing.append(n)
        day_checks.append({
            "date": day.isoformat(), "facet_count": facet[day.isoformat()], "query_count": api_count,
            "listed": listed, "duplicates_in_listing": dupes, "listed_with_other_date": wrong_date,
            "toc_count": None if toc is None else len(toc), "toc_missing_from_listing": missing_from_listing,
            "toc_stale_entries": toc_stale,
            "listing_not_in_toc": None if toc is None else len(have - toc),
        })

    # text: reuse what we already have, fetch the rest
    need = []
    for num, r in rows.items():
        p = prev.get(num)
        if p and p.get("text_status") == "ok" and api.is_document(p.get("full_text")):
            r["full_text"], r["text_status"], r["text_fetched_at"] = p["full_text"], "ok", p["text_fetched_at"]
        else:
            need.append(r)
    if not day_checks[-1]["listed"]:
        log(f"{days[-1]}: no documents published (yet); the next daily run looks again")
    log(f"{y}-{m:02d}: {len(rows)} documents, fetching text for {len(need)}")

    def one(r):
        if text_deadline is not None and time.time() > text_deadline:
            return r, None, TEXT_BUDGET_STATUS
        t, s = api.raw_text(r["raw_text_url"])
        return r, t, s
    with ThreadPoolExecutor(WORKERS) as ex:
        for r, t, s in ex.map(one, need):
            r["full_text"], r["text_status"] = t, s
            r["text_fetched_at"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)

    ordered = sorted(rows.values(), key=lambda r: (r["publication_date"], r["document_number"]))
    check_shrink(f"{y}-{m:02d}", len(ordered), len(prev))
    table = pa.Table.from_pylist(ordered, schema=SCHEMA)

    by_day: dict[str, int] = {}
    for r in ordered:
        by_day[r["publication_date"].isoformat()] = by_day.get(r["publication_date"].isoformat(), 0) + 1
    problems = []
    for c in day_checks:
        c["rows"] = by_day.get(c["date"], 0)
        ok = (c["rows"] == c["facet_count"] == c["query_count"]) and not c["toc_missing_from_listing"]
        c["ok"] = ok
        if not ok:
            problems.append(c["date"])
    failures = [{"document_number": r["document_number"], "publication_date": r["publication_date"].isoformat(),
                 "type": r["type"], "raw_text_url": r["raw_text_url"], "text_status": r["text_status"]}
                for r in ordered if r["text_status"] != "ok"]
    check = {
        "month": f"{y}-{m:02d}", "through": days[-1].isoformat(), "checked_at": now.isoformat(),
        "rows": len(ordered), "unique_document_numbers": len({r["document_number"] for r in ordered}),
        "facet_total": sum(v for v in facet.values()), "days": day_checks, "days_with_problems": problems,
        "text_ok": sum(1 for r in ordered if r["text_status"] == "ok"), "text_failures": failures,
        # transient text errors (429, timeouts) keep a month incomplete so the backfill comes back for them;
        # permanent ones (404, empty file) don't
        "complete": (not problems and days[-1] == dt.date(y, m, calendar.monthrange(y, m)[1])
                     and not any((f["text_status"] or "").startswith("error") for f in failures)),
    }
    return table, check


MAX_SHRINK = 0.20  # a month file that loses more than this share of its rows is not uploaded


class ShrinkError(RuntimeError):
    pass


def check_shrink(month: str, new_rows: int, old_rows: int) -> None:
    """Refuse to replace a month file on the Hub with one that has sharply fewer documents (an API outage that
    lists empty days, say). Set ALLOW_SHRINK=1 to upload anyway after checking the source."""
    if old_rows and new_rows < old_rows * (1 - MAX_SHRINK) and os.environ.get("ALLOW_SHRINK") not in ("1", "true"):
        raise ShrinkError(f"{month}: {new_rows} documents now vs {old_rows} on the Hub (more than "
                          f"{MAX_SHRINK:.0%} fewer); not uploading. Set ALLOW_SHRINK=1 if the drop is real.")


def create_commit(api_, ops, msg: str) -> None:
    for attempt in range(5):
        try:
            api_.create_commit(REPO, ops, commit_message=msg, repo_type="dataset")
            return
        except Exception as exc:  # HF 412/429/5xx on busy repos: wait and retry the same commit
            if attempt == 4:
                raise
            print(f"upload retry {attempt + 1}: {exc}", file=sys.stderr)
            time.sleep(30 * (attempt + 1))


def upload_month(y: int, m: int, table: pa.Table, check: dict, api_=None) -> None:
    from huggingface_hub import CommitOperationAdd
    api_ = api_ or hf()
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd", row_group_size=2000)
    ops = [CommitOperationAdd(month_path(y, m), buf.getvalue()),
           CommitOperationAdd(check_path(y, m), json.dumps(check, indent=1).encode())]
    msg = (f"{y}-{m:02d}: {check['rows']} documents through {check['through']}, "
           f"{len(check['text_failures'])} without text, problem days: {len(check['days_with_problems'])}")
    create_commit(api_, ops, msg)


def run_month(y: int, m: int, through: dt.date, dry: bool = False, text_deadline: float | None = None) -> dict:
    t0 = time.time()
    table, check = build_month(y, m, through, text_deadline=text_deadline)
    if not dry:
        upload_month(y, m, table, check)
    print(json.dumps({"month": check["month"], "rows": check["rows"], "text_ok": check["text_ok"],
                      "text_failures": len(check["text_failures"]), "problem_days": check["days_with_problems"],
                      "complete": check["complete"], "seconds": round(time.time() - t0)}))
    return check


# ---------- commands ----------

def months_back(newest: dt.date, oldest: dt.date):
    y, m = newest.year, newest.month
    while (y, m) >= (oldest.year, oldest.month):
        yield y, m
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)


def today_et() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()


def count_mismatches(check: dict) -> list[str]:
    """Days where the rows we hold differ from the API's facet count or its per-day query count, or where the issue
    table of contents lists a document the API has on that day but the listing didn't return."""
    return [f"{d['date']}: rows {d['rows']}, facet {d['facet_count']}, query {d['query_count']}"
            + (f", missing from listing {d['toc_missing_from_listing']}" if d["toc_missing_from_listing"] else "")
            for d in check["days"] if not d["ok"]]


DAILY_MINUTES = float(os.environ.get("FR_DAILY_MINUTES", "60"))  # text-fetch budget for the whole daily run


def text_errors(check: dict) -> list[str]:
    """Documents whose text failed with an error (HTTP failures, timeouts, the budget running out). A 404 or an
    empty file is permanent and not listed; errors are retried by the next run."""
    return [f"{f['document_number']} ({f['publication_date']}): {f['text_status']}"
            for f in check["text_failures"] if (f["text_status"] or "").startswith("error")]


def cmd_daily(dry: bool) -> int:
    """Uploads each month, then fails (exit 1, so notify.yml opens an issue) when any day's rows don't match the
    API's count or any text fetch failed. Upload first: a short day is still better than a stale month, and the
    next run retries what is missing. After DAILY_MINUTES no more text is fetched, so a slow stretch ends in an
    upload and a failure instead of a two-hour hang that uploads nothing."""
    today = today_et()
    text_deadline = time.time() + DAILY_MINUTES * 60
    todo = [(today.year, today.month)]
    if today.day <= 10:
        p = today.replace(day=1) - dt.timedelta(days=1)
        todo.insert(0, (p.year, p.month))
    bad, no_text = [], []
    for y, m in todo:
        check = run_month(y, m, today, dry, text_deadline)
        bad += count_mismatches(check)
        no_text += text_errors(check)
    if bad:
        print("days whose rows don't match the API's count:\n  " + "\n  ".join(bad), file=sys.stderr)
    if no_text:
        print(f"{len(no_text)} documents without text (retried on the next run):\n  " + "\n  ".join(no_text[:50]),
              file=sys.stderr)
    return 1 if bad or no_text else 0


def cmd_backfill(from_year: int, to_year: int | None, minutes: float, dry: bool, recheck: bool,
                 lane: int = 0, lanes: int = 1) -> int:
    """Newest incomplete month first. With lanes > 1, this lane takes only years where year % lanes == lane,
    so parallel jobs never work on the same month."""
    deadline = time.time() + minutes * 60
    today = today_et()
    newest = dt.date(to_year, 12, 31) if to_year else today
    newest = min(newest, today)
    done = existing_checks()
    avg = 0.0
    n = 0
    for y, m in months_back(newest, dt.date(from_year, 1, 1)):
        key = f"{y}-{m:02d}"
        if y % lanes != lane:
            continue
        if not recheck and done.get(key, {}).get("complete"):
            continue
        if (y, m) == (today.year, today.month):
            continue  # the daily job owns the current month
        if n and time.time() + avg * 1.5 > deadline:
            print(f"stopping before {key}: time budget reached", file=sys.stderr)
            break
        t0 = time.time()
        run_month(y, m, today, dry)
        n += 1
        avg = ((avg * (n - 1)) + (time.time() - t0)) / n
    return 0


def cmd_summary(dry: bool) -> int:
    checks = existing_checks()
    days, fails = [], []
    for key, c in sorted(checks.items()):
        for d in c["days"]:
            days.append({"date": dt.date.fromisoformat(d["date"]), "facet_count": d["facet_count"],
                         "query_count": d["query_count"], "rows": d["rows"], "toc_count": d["toc_count"],
                         "toc_missing_from_listing": len(d["toc_missing_from_listing"]),
                         "listing_not_in_toc": d["listing_not_in_toc"], "ok": d["ok"], "checked_at": c["checked_at"]})
        fails.extend(c["text_failures"])
    dt_ = pa.Table.from_pylist(days)
    ft = pa.Table.from_pylist(fails, schema=pa.schema([("document_number", pa.string()), ("publication_date", pa.string()),
                                                         ("type", pa.string()), ("raw_text_url", pa.string()),
                                                         ("text_status", pa.string())]))
    summary = {"months": len(checks), "complete_months": sum(1 for c in checks.values() if c.get("complete")),
               "rows": sum(c["rows"] for c in checks.values()),
               "facet_total": sum(c["facet_total"] for c in checks.values()),
               "text_failures": len(fails),
               "problem_days": [d["date"].isoformat() for d in days if not d["ok"]],
               "oldest_month": min(checks) if checks else None, "newest_month": max(checks) if checks else None}
    print(json.dumps(summary, indent=1))
    if dry:
        return 0
    from huggingface_hub import CommitOperationAdd
    ops = []
    for name, t in (("checks/daily_counts.parquet", dt_), ("checks/failures.parquet", ft)):
        buf = io.BytesIO()
        pq.write_table(t, buf, compression="zstd")
        ops.append(CommitOperationAdd(name, buf.getvalue()))
    ops.append(CommitOperationAdd("checks/summary.json", json.dumps(summary, indent=1).encode()))
    create_commit(hf(), ops, f"checks: {summary['months']} months, {summary['rows']} documents")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fr-mirror")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("month"); a.add_argument("month"); a.add_argument("--dry", action="store_true")
    a = sub.add_parser("daily"); a.add_argument("--dry", action="store_true")
    a = sub.add_parser("backfill")
    a.add_argument("--from-year", type=int, default=1994)
    a.add_argument("--to-year", type=int)
    a.add_argument("--minutes", type=float, default=330)
    a.add_argument("--recheck", action="store_true", help="redo months already marked complete")
    a.add_argument("--lane", type=int, default=0)
    a.add_argument("--lanes", type=int, default=1)
    a.add_argument("--dry", action="store_true")
    a = sub.add_parser("summary"); a.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "month":
        y, m = map(int, a.month.split("-"))
        bad = count_mismatches(run_month(y, m, today_et(), a.dry))
        if bad:
            print("days whose rows don't match the API's count:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 1 if bad else 0
    if a.cmd == "daily":
        return cmd_daily(a.dry)
    if a.cmd == "backfill":
        return cmd_backfill(a.from_year, a.to_year, a.minutes, a.dry, a.recheck, a.lane, a.lanes)
    return cmd_summary(a.dry)


if __name__ == "__main__":
    sys.exit(main())
