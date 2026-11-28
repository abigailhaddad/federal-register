"""Check the model against the named test sets: the 19 recall positives (tests/fixtures/recall_positives.json)
and the precision set from the Nov 16, 2026 review (tests/fixtures/precision_negatives.json).

    fr-ai-eval --out out/          # needs ANTHROPIC_API_KEY; about $0.50 per run

For each document: did the regex pass it, did the screen model keep it, did the picker include it, and how
central. Prints a table and writes out/eval.json. Positives the picker leaves out are recall losses and are
listed as such; negatives it includes as full entries (main or substantial) are precision failures.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

from fr_mirror import api

from . import classify, llm, run

FIX = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def fetch(nums: list[str]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(nums), 20):
        chunk = nums[i:i + 20]
        r = requests.get(f"{api.BASE}/documents/{','.join(chunk)}.json", params={"fields[]": api.FIELDS}, timeout=60)
        r.raise_for_status()
        for d in r.json().get("results", []):
            d["agency_names"] = [a.get("name") or a.get("raw_name") for a in (d.get("agencies") or []) if isinstance(a, dict)]
            d["full_text"], _ = api.raw_text(d.get("raw_text_url"))
            out[d["document_number"]] = d
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fr-ai-eval")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--cap", type=float, default=1.50)
    a = ap.parse_args(argv)
    recall = [d["document_number"] for d in json.loads((FIX / "recall_positives.json").read_text())]
    prec = json.loads((FIX / "precision_negatives.json").read_text())
    in_recall = set(recall)
    sets = {n: "recall positive" for n in recall}
    sets.update({n: "keep" for n in prec["keep"]})
    sets.update({n: "borderline" for n in prec["borderline"]})
    sets.update({n: "negative" for n in prec["negatives"]})
    docs = fetch(sorted(sets))
    ledger = llm.Ledger(a.cap)
    rows = []
    for n, kind in sets.items():
        d = docs.get(n)
        if not d:
            rows.append({"document_number": n, "set": kind, "error": "not returned by the API"})
            continue
        cands = run.candidates([d])
        hits = cands[0]["hits"] if cands else [{"group": "eval", "field": "title", "match": "", "context": ""}]
        rec = run.classify_one({"doc": d, "hits": hits, "tier": "main", "stage": cands[0]["stage"] if cands else None},
                               True, ledger)
        p, sc = rec.get("pick") or {}, rec.get("screen") or {}
        rows.append({"document_number": n, "set": kind, "recall": n in in_recall, "title": d.get("title"),
                     "regex_passed": bool(cands),
                     "screen_kept": sc.get("relevant"), "include": p.get("include"), "centrality": p.get("centrality"),
                     "source": p.get("source"), "why": p.get("why"), "problems": p.get("problems")})
    full = lambda r: bool(r.get("include")) and r.get("source") == "claude" and r.get("centrality") in ("main", "substantial")
    summary = {
        "recall_positives": len(recall),
        "recall_regex_passed": sum(1 for r in rows if r.get("recall") and r.get("regex_passed")),
        "recall_model_kept_full": sum(1 for r in rows if r.get("recall") and full(r)),
        "recall_model_kept_any": sum(1 for r in rows if r.get("recall") and r.get("include") and r.get("source") == "claude"),
        "recall_losses": [(r["document_number"], r.get("title")) for r in rows if r.get("recall") and not full(r)],
        "keep_kept_full": [r["document_number"] for r in rows if r["set"] == "keep" and full(r)],
        "negatives_in_email": [r["document_number"] for r in rows if r["set"] == "negative" and r.get("include")],
        "negatives_as_full_entries": [r["document_number"] for r in rows if r["set"] == "negative" and full(r)],
        "borderline": [(r["document_number"], r.get("include"), r.get("centrality")) for r in rows if r["set"] == "borderline"],
        "cost": ledger.summary(),
    }
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "eval.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False))
    for r in rows:
        print(f"{r['set']:16s} {r['document_number']:12s} regex={r.get('regex_passed')!s:5s} screen={r.get('screen_kept')!s:5s} "
              f"include={r.get('include')!s:5s} {r.get('centrality') or '':11s} {(r.get('title') or '')[:60]} | {r.get('why') or ''}")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
