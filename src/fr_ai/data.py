"""The week's documents: metadata from the FederalRegister.gov API, full text from the Hugging Face mirror
(abigailhaddad/federal-register) when it has it, otherwise from the document's raw text URL.

A document whose text fetch fails after its retries (status "error: ...", not a 404 or an empty file), or whose
corrected document can't be fetched, gets doc["fetch_errors"]; run.build records each in the run's LLMCheck, which
holds a send (2026-12-06 rule: an upstream failure inside the email's week holds it)."""
from __future__ import annotations

import datetime as dt
import io
import sys
from concurrent.futures import ThreadPoolExecutor

from fr_mirror import api, mirror


def last_full_week(today: dt.date) -> dt.date:
    """Monday of the most recent Monday-Sunday week that has ended."""
    return today - dt.timedelta(days=today.weekday() + 7)


def mirror_texts(days: list[dt.date]) -> dict[str, str]:
    out = {}
    for y, m in sorted({(d.year, d.month) for d in days}):
        try:
            b = mirror.download(mirror.month_path(y, m))
        except Exception as exc:
            print(f"mirror {y}-{m:02d} unavailable ({exc}); fetching text from FederalRegister.gov", file=sys.stderr)
            continue
        if not b:
            continue
        import pyarrow.parquet as pq
        t = pq.read_table(io.BytesIO(b), columns=["document_number", "full_text", "text_status"])
        for num, txt, st in zip(*(t.column(c).to_pylist() for c in ("document_number", "full_text", "text_status"))):
            if st == "ok" and txt:
                out[num] = txt
    return out


CORRECTED_FIELDS = ["document_number", "publication_date", "title", "action", "abstract", "dates", "comments_close_on",
                    "effective_on"]


def corrected(doc: dict, errors: list | None = None) -> dict | None:
    """The document a correction corrects (its correction_of link), as the API gives it, or None when there is none or
    the API doesn't answer. The model needs it to say what a correction changes (classify.corrected_lines).
    A fetch that fails (an exception, or an answer other than 200 or 404) is appended to errors: run.build records
    it in the run's LLMCheck, which holds the send (2026-12-06 rule)."""
    url = doc.get("correction_of")
    if not url or not isinstance(url, str):
        return None
    try:
        r = api.get(url if url.endswith(".json") else url + ".json", params={"fields[]": CORRECTED_FIELDS}, tries=3)
        if r.status_code == 200:
            return r.json()
        if r.status_code != 404 and errors is not None:
            errors.append(f"corrected document {url}: HTTP {r.status_code}")
        return None
    except Exception as exc:
        print(f"{doc.get('document_number')}: corrected document {url} unavailable ({exc})", file=sys.stderr)
        if errors is not None:
            errors.append(f"corrected document {url}: {type(exc).__name__}: {exc}")
        return None


def week(start: dt.date) -> list[dict]:
    days = [start + dt.timedelta(days=i) for i in range(7)]
    docs = []
    counts = api.daily_counts(days[0], days[-1])
    for d in days:
        ds, n = api.documents_on(d)
        if len(ds) != counts.get(d.isoformat(), 0) or len(ds) != n:
            raise RuntimeError(f"{d}: listed {len(ds)} documents but the API counts {counts.get(d.isoformat())} / {n}")
        for x in ds:
            x["agency_names"] = [a.get("name") or a.get("raw_name") for a in (x.get("agencies") or []) if isinstance(a, dict)]
            docs.append(x)
    texts = mirror_texts(days)
    need = [x for x in docs if x["document_number"] not in texts]
    print(f"week {start}: {len(docs)} documents; text from mirror for {len(docs) - len(need)}, fetching {len(need)}",
          file=sys.stderr)

    def one(x):
        return x["document_number"], api.raw_text(x.get("raw_text_url"))
    errors = {}
    with ThreadPoolExecutor(3) as ex:
        for num, (t, st) in ex.map(one, need):
            if t:
                texts[num] = t
            else:
                print(f"{num}: no full text ({st}); screened on metadata only", file=sys.stderr)
                if st.startswith("error"):   # a fetch that failed after its retries, not a 404 or an empty file
                    errors[num] = st
    for x in docs:
        x["full_text"] = texts.get(x["document_number"])
        if x["document_number"] in errors:
            x["fetch_errors"] = [f"full text: {errors[x['document_number']]}"]
        if x.get("correction_of"):
            x["corrects"] = corrected(x, x.setdefault("fetch_errors", []))
            if not x["fetch_errors"]:
                del x["fetch_errors"]
    return docs
