"""Build (and optionally send) one week of "AI safety in the Federal Register".

    fr-ai --week 2026-11-16 --mode dry-run --out out/

--week is the Monday the week starts (default: the last full Monday-Sunday week, Eastern time).
Stages: regex screen in code (patterns.py) -> claude-haiku-5-5 screen -> claude-sonnet-5-5 picks and reasons,
checked in code. --no-llm (or no ANTHROPIC_API_KEY) lists every regex candidate with a code-written reason
and never sends: a send without the model saves a draft instead.

--mode dry-run writes files only; draft saves a Buttondown draft (with --preview-to, also emails a test copy to
those addresses only); send sends to the topic's subscribers. --example labels the draft so it never counts as
the week's edition.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

from . import classify, data, llm, render
from .screen import screen, screen_text

TOPIC = "AI safety in the Federal Register"
SLUG = "fr-ai"


def eastern_today() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()


def candidates(docs: list[dict]) -> list[dict]:
    out = []
    for d in docs:
        s = screen(d)
        hits = s["hits"]
        stage = "fields"
        if not s["passed"]:
            hits = screen_text(d.get("full_text"))
            stage = "full_text"
        if hits:
            out.append({"doc": d, "hits": hits, "stage": stage, "groups": sorted({h["group"] for h in hits})})
    return out


def build(start: dt.date, use_llm: bool, cap: float, docs: list[dict] | None = None) -> dict:
    docs = docs if docs is not None else data.week(start)
    cands = candidates(docs)
    ledger = llm.Ledger(cap)
    items, decisions = [], []
    for c in cands:
        d = c["doc"]
        rec = {"document_number": d["document_number"], "type": d.get("type"), "title": d.get("title"),
               "agency": render.agency(d), "html_url": d.get("html_url"), "stage": c["stage"], "groups": c["groups"],
               "hits": [{k: h.get(k) for k in ("group", "field", "match", "count")} for h in c["hits"]][:20]}
        if use_llm:
            sc = classify.screen_doc(d, c["hits"], ledger)
            rec["screen"] = sc
            if not sc["relevant"]:
                decisions.append(rec)
                continue
            p = classify.pick_doc(d, c["hits"], ledger)
        else:
            p = classify.fallback(d, c["hits"], "no-llm", [])
        rec["pick"] = p
        decisions.append(rec)
        if p["include"]:
            items.append({"doc": d, "pick": p})
    meta = {"topic": TOPIC, "week_start": start.isoformat(), "week_end": (start + dt.timedelta(days=6)).isoformat(),
            "documents": len(docs), "regex_passed": len(cands),
            "regex_passed_fields": sum(1 for c in cands if c["stage"] == "fields"),
            "regex_passed_full_text": sum(1 for c in cands if c["stage"] == "full_text"),
            "screen_kept": sum(1 for r in decisions if r.get("screen", {}).get("relevant", True)),
            "included": len(items), "included_by_code": sum(1 for i in items if i["pick"]["source"] == "code"),
            "documents_without_text": sum(1 for d in docs if not d.get("full_text")),
            "llm": use_llm, "cost": ledger.summary(), "quiet": not items}
    out = {"meta": meta, "decisions": decisions, "subject": None, "body": None}
    if items:
        sent = eastern_today()
        out["subject"] = render.subject(start)
        out["body"] = render.body(items, start, sent, any(i["pick"]["source"] == "claude" for i in items), llm.PICK_MODEL)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fr-ai")
    ap.add_argument("--week", help="Monday the week starts (default: last full week)")
    ap.add_argument("--mode", choices=["dry-run", "draft", "send"], default="dry-run")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--preview-to", action="append", default=[])
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--cap", type=float, default=llm.WEEKLY_CAP, help="hard dollar cap on model calls for the run")
    a = ap.parse_args(argv)
    if a.preview_to and a.mode != "draft":
        ap.error("--preview-to needs --mode draft")
    start = dt.date.fromisoformat(a.week) if a.week else data.last_full_week(eastern_today())
    if start.weekday() != 0:
        ap.error("--week must be a Monday")
    if eastern_today() <= start + dt.timedelta(days=6):
        ap.error("that week hasn't ended")
    use_llm = not a.no_llm and bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
    if not use_llm and not a.no_llm:
        print("ANTHROPIC_API_KEY is not set: listing regex candidates with code-written reasons", file=sys.stderr)
    e = build(start, use_llm, a.cap)
    a.out.mkdir(parents=True, exist_ok=True)
    stem = a.out / f"{start}_{SLUG}"
    stem.with_suffix(".json").write_text(json.dumps({"meta": e["meta"], "decisions": e["decisions"]}, indent=1,
                                                    ensure_ascii=False, default=str))
    print(json.dumps({k: e["meta"][k] for k in ("week_start", "documents", "regex_passed", "screen_kept", "included",
                                                "included_by_code", "quiet")} | {"usd": e["meta"]["cost"]["spent_usd"]}))
    if e["meta"]["quiet"]:
        return 0
    stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"])
    mode = a.mode
    if mode == "send" and not use_llm:
        print("NOT SENDING without the model: saving a draft instead", file=sys.stderr)
        mode = "draft"
    if mode == "dry-run":
        return 0
    from topic_mail import send
    subject = ("[Example] " if a.example else "") + e["subject"]
    edition = f"{start}-example" if a.example else str(start)
    r = send(TOPIC, subject[:250], e["body"], edition=edition, mode=mode, preview_to=a.preview_to or None)
    print(json.dumps({"topic": TOPIC, **{x: r.get(x) for x in ("action", "id", "status", "tag_id")}}))
    if mode == "send" and not a.example:
        from .posts import was_sent, write_post
        if was_sent(r):
            p = write_post(Path("."), TOPIC, SLUG, str(start), e["subject"], e["body"])
            print(json.dumps({"post": str(p)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
