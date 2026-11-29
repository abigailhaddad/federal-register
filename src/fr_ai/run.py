"""Build (and optionally send) one week of a topic's email (name and text in config/<slug>.yaml; default fr-ai).

    fr-ai --week 2026-11-16 --mode dry-run --out out/
    fr-ai --topic fr-nuclear --week 2026-11-16 --no-llm --out out/

--topic is read by cli.py before this module loads (see config.py).
--week is the Monday the week starts (default: the last full Monday-Sunday week, Eastern time).
Stages: regex screen in code (patterns.py) -> claude-haiku-5-5 screen -> claude-sonnet-5-5 picks and reasons,
checked in code. --no-llm (or no ANTHROPIC_API_KEY) lists every regex candidate with a code-written reason
and never sends: a send without the model saves a draft instead and exits 2, so the scheduled run goes red.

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

from . import classify, data, explore, facts, llm, render
from .config import SLUG, load as _cfg, topic_patterns
from .screen import routine, screen, screen_text

TOPIC = render.TAG   # the Buttondown tag: topic-mail sends to it, posts/ front matter records it
patterns = topic_patterns()
LISTS = Path(_cfg().get("lists_dir", "lists"))   # each sent edition's full list; fr-ai: lists/
# Optional in a topic's patterns module: look this many days back for an earlier document with the same docket,
# type and title (a notice re-published every week); a repeat goes to the full list only.
REPEAT_DAYS = getattr(patterns, "REPEAT_LOOKBACK_DAYS", 0)
# Optional: same_collection(doc) -> key. Two documents of the same week with the same key are listed once (the first
# published); the other goes to the full list. Earlier weeks never count: each email stands alone.
SAME_KEY = getattr(patterns, "same_collection", None)


def eastern_today() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()


def candidates(docs: list[dict]) -> list[dict]:
    """Documents the regex passes: on their fields, or else on their full text. Full-text hits are attached either
    way, so the models see why a document matters even when its title says only "Information Collection"."""
    out = []
    for d in docs:
        s = screen(d)
        ft = screen_text(d.get("full_text"))
        if s["passed"]:
            hits, stage = s["hits"] + ft, "fields"
        elif ft:
            hits, stage = ft, "full_text"
        else:
            continue
        out.append({"doc": d, "hits": hits, "stage": stage, "groups": sorted({h["group"] for h in hits})})
    return out


def earlier_same(doc: dict, start: dt.date) -> dict | None:
    """An earlier document (within REPEAT_DAYS before the week) with the same docket, type and title, from
    FederalRegister.gov: {'document_number', 'publication_date'} or None."""
    from fr_mirror import api
    title = " ".join((doc.get("title") or "").split()).lower()
    for docket in sorted(doc.get("docket_ids") or [], key=lambda x: not x.startswith(("NRC-", "Docket"))):
        r = api.get(f"{api.BASE}/documents.json", params={
            "conditions[docket_id]": docket, "per_page": 100,
            "conditions[publication_date][gte]": (start - dt.timedelta(days=REPEAT_DAYS)).isoformat(),
            "conditions[publication_date][lte]": (start - dt.timedelta(days=1)).isoformat(),
            "fields[]": ["document_number", "title", "type", "publication_date"]})
        if r.status_code != 200:
            raise api.FetchError(f"documents in docket {docket}: HTTP {r.status_code}")
        same = [x for x in (r.json().get("results") or []) if x.get("type") == doc.get("type")
                and " ".join((x.get("title") or "").split()).lower() == title]
        if same:
            first = min(same, key=lambda x: x["publication_date"])
            return {"document_number": first["document_number"], "publication_date": first["publication_date"]}
    return None


def mark_repeats(cands: list[dict], start: dt.date, earlier=earlier_same) -> None:
    """c['repeat_of'] for a notice that repeats one with the same docket and title: an earlier one this week, or one
    in the REPEAT_DAYS before it. Only notices with a docket number are checked, and never corrections."""
    seen = {}
    for c in sorted(cands, key=lambda c: (c["doc"].get("publication_date") or "", c["doc"]["document_number"])):
        d = c["doc"]
        if c.get("routine") or not d.get("docket_ids") or d.get("type") != "Notice" or d.get("correction_of") \
                or d["document_number"].startswith("C"):   # notices only; a correction is not a re-publication
            continue
        key = (tuple(sorted(d["docket_ids"])), d.get("type"), " ".join((d.get("title") or "").split()).lower())
        if key in seen:
            c["repeat_of"] = seen[key]
            continue
        seen[key] = {"document_number": d["document_number"], "publication_date": d.get("publication_date")}
        e = earlier(d, start)
        if e:
            c["repeat_of"] = e


def mark_same_week(cands: list[dict], key=None) -> None:
    """c['repeat_of'] for a document whose same_collection() key matches one published earlier in the same week."""
    key = key or SAME_KEY
    seen = {}
    for c in sorted(cands, key=lambda c: (c["doc"].get("publication_date") or "", c["doc"]["document_number"])):
        if c.get("routine") or c.get("repeat_of"):
            continue
        k = key(c["doc"])
        if not k:
            continue
        if k in seen:
            c["repeat_of"] = seen[k]
        else:
            seen[k] = {"document_number": c["doc"]["document_number"], "publication_date": c["doc"].get("publication_date")}


def classify_one(c: dict, use_llm: bool, ledger: llm.Ledger) -> dict:
    """Same classification for every tier: Haiku screen, then Sonnet pick (or the code fallback without the model).
    Routine documents and repeats (topics that define them) go to the full list without a model call."""
    d = c["doc"]
    rec = {"document_number": d["document_number"], "type": d.get("type"), "title": d.get("title"),
           "agency": " and ".join(facts.readable(n) for n in facts.agencies(d)[0]), "html_url": d.get("html_url"), "tier": c["tier"], "stage": c.get("stage"),
           "groups": c.get("groups", []), "broad_terms": c.get("broad_terms", []),
           "hits": [{k: h.get(k) for k in ("group", "field", "match", "count")} for h in c.get("hits", [])][:20]}
    if c.get("routine"):
        return rec | {"routine": c["routine"]}
    if c.get("repeat_of"):
        return rec | {"repeat_of": c["repeat_of"]}
    hits = c.get("hits") or [{"group": "explore", "field": "title", "match": t, "context": ""} for t in c.get("broad_terms", [])]
    if c["tier"] != "main" and not use_llm:
        return rec   # exploration is only worth logging when Claude judged it
    if use_llm:
        sc = classify.screen_doc(d, hits, ledger)
        rec["screen"] = sc
        if not sc["relevant"]:
            return rec
        p = classify.pick_doc(d, hits, ledger)
        if c["tier"] != "main" and p["source"] == "code":
            p = {**p, "include": False}   # explored items go in the email only on Claude's checked judgment
    else:
        p = classify.fallback(d, hits, "no-llm", [])
    rec["pick"] = p
    return rec


def full_list(decisions: list[dict], start: dt.date) -> str:
    """Every document Claude was asked about, with what happened to it: kept (and how central), dropped by the
    screen model, declined, or kept off the email because Claude's answer failed the checks."""
    T = render.TEXT
    lines = [T["full_title"].format(week=start), ""]
    for r in decisions:
        p, sc = r.get("pick") or {}, r.get("screen") or {}
        if r.get("routine"):
            status = T["full_routine"].format(match=r["routine"])
        elif r.get("repeat_of"):
            status = T["full_repeat"].format(date=render.day(r["repeat_of"]["publication_date"]),
                                             number=r["repeat_of"]["document_number"])
        elif r.get("full_list_only"):
            status = T["full_failed"].format(problems="; ".join(p.get("problems") or []))
        elif p.get("include") and p.get("centrality") == "passing":
            status = T["full_passing"]
        elif p.get("include"):
            status = T["full_in_email"].format(centrality=p.get("centrality", "?"))
        elif p:
            status = T["full_declined"]
        elif sc and not sc.get("relevant"):
            status = T["full_dropped"].format(reason=sc.get("reason", ""))
        else:
            status = T["full_unclassified"]
        extra = T["full_note"].format(note=r["comment_date_note"]) if r.get("comment_date_note") else ""
        why = T["full_why"].format(why=p["why"]) if p.get("why") and p.get("include") else ""
        if p.get("quote") and p.get("include"):
            why += T["full_quote"].format(quote=p["quote"])
        lines.append(f"- [{r['tier']}] {r['document_number']} {r['type']}: [{r['title']}]({r['html_url']}) "
                     f"({r['agency']}). {status}.{why}{extra}")
    return "\n".join(lines) + "\n"


def build(start: dt.date, use_llm: bool, cap: float, docs: list[dict] | None = None) -> dict:
    docs = docs if docs is not None else data.week(start)
    cands = candidates(docs)
    for c in cands:
        c["tier"] = "main"
        m = routine(c["doc"])
        if m:
            c["routine"] = m
    if REPEAT_DAYS:
        mark_repeats(cands, start)
    if SAME_KEY:
        mark_same_week(cands)
    in_main = {c["doc"]["document_number"] for c in cands}
    sampled = explore.sample([d for d in docs if d["document_number"] not in in_main], start.isoformat())
    ledger = llm.Ledger(cap)
    decisions, items, explored = [], [], []
    for c in cands + sampled:   # main tier first, so a reached cap falls on exploration
        ledger.tier = c["tier"]
        rec = classify_one(c, use_llm, ledger)
        _, note = facts.comment_deadline(c["doc"])
        if note:
            rec["comment_date_note"] = note
        decisions.append(rec)
        p = rec.get("pick")
        if p and p["include"] and use_llm and p["source"] == "code":
            rec["full_list_only"] = True   # Claude's answer failed the checks (or no answer): not in the email
            continue
        if p and p["include"]:
            (items if c["tier"] == "main" else explored).append({"doc": c["doc"], "pick": p, "tier": c["tier"]})
    explored.sort(key=lambda i: (-i["pick"]["consequence"], i["doc"]["document_number"]))
    shown_explored = [i for i in explored if i["pick"].get("centrality") != "passing"][:patterns.EMAIL_MAX_EXPLORED]
    emailable = [i for i in items if i["pick"].get("centrality") != "passing"]   # passing mentions: full list only
    log = [explore.log_row(start.isoformat(), r, r["tier"], r["broad_terms"]) for r in decisions]
    meta = {"topic": TOPIC, "week_start": start.isoformat(), "week_end": (start + dt.timedelta(days=6)).isoformat(),
            "documents": len(docs), "regex_passed": len(cands),
            "regex_passed_fields": sum(1 for c in cands if c["stage"] == "fields"),
            "regex_passed_full_text": sum(1 for c in cands if c["stage"] == "full_text"),
            "screen_kept": sum(1 for r in decisions if r["tier"] == "main" and r.get("screen", {}).get("relevant", True)),
            "included": len(items), "included_by_code": sum(1 for i in items if i["pick"]["source"] == "code"),
            "full_list_only": [r["document_number"] for r in decisions if r.get("full_list_only")],
            "passing": sum(1 for i in items if i["pick"].get("centrality") == "passing"),
            "explore_sampled": sum(1 for c in sampled if c["tier"] == "explore"),
            "control_sampled": sum(1 for c in sampled if c["tier"] == "control"),
            "explored_in_scope": len(explored), "explored_in_email": len(shown_explored),
            "documents_without_text": sum(1 for d in docs if not d.get("full_text")),
            "llm": use_llm, "cost": ledger.summary(), "quiet": not (emailable or shown_explored)}
    if any(c.get("routine") for c in cands) or any(c.get("repeat_of") for c in cands):   # topics with these rules
        meta["full_list_only_routine"] = sum(1 for c in cands if c.get("routine"))
        meta["full_list_only_repeat"] = sum(1 for c in cands if c.get("repeat_of"))
    out = {"meta": meta, "decisions": decisions, "log": log, "subject": None, "body": None,
           "full_list": full_list(decisions, start)}
    if emailable or shown_explored:
        sent = eastern_today()
        out["subject"] = render.subject(start)
        out["body"] = render.body(items, start, sent, any(i["pick"]["source"] == "claude" for i in items + shown_explored),
                                  llm.PICK_MODEL, explored=shown_explored)
    return out


def edition_key(start: dt.date, example: bool = False) -> str:
    """topic-mail's once-only key for (tag, edition). The tag is shared with the Congress email on the same issue,
    so the key starts with this topic's slug: fr-ai-2026-11-16, or fr-ai-2026-11-16-example for an example."""
    return f"{SLUG}-{start}" + ("-example" if example else "")


def publish_example(email_md: Path, start: dt.date, root: Path = Path(".")) -> Path:
    """posts/<slug>/<week>.md from an approved example's email file (first line subject, blank line, body).
    The body is published exactly as approved. Front matter gets example: true (the hub then shows the week
    instead of a sent date). Nothing is emailed."""
    from .posts import write_post
    text = email_md.read_text(encoding="utf-8")
    subject, _, body = text.partition("\n\n")
    subject = subject.removeprefix("[Example] ").strip()
    if not subject.startswith(render.NAME) or not body.strip():
        raise SystemExit(f"{email_md} doesn't look like an {SLUG} email")
    if f"week of {render.week_label(start)}" not in subject:
        raise SystemExit(f"{email_md} is for another week ({subject})")
    full = email_md.with_name(email_md.name.replace(".md", ".full.md"))
    if full.exists():   # the approved run's full list goes with its edition
        (root / LISTS).mkdir(parents=True, exist_ok=True)
        (root / LISTS / f"{start}.md").write_text(full.read_text(encoding="utf-8"), encoding="utf-8")
    return write_post(root, TOPIC, SLUG, str(start), subject, body, example=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fr-ai")
    ap.add_argument("--topic", default=SLUG, help="config/<slug>.yaml to run (default fr-ai)")
    ap.add_argument("--week", help="Monday the week starts (default: last full week)")
    ap.add_argument("--mode", choices=["dry-run", "draft", "send"], default="dry-run")
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--preview-to", action="append", default=[])
    ap.add_argument("--example", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--log", type=Path, default=explore.LOG,
                    help="exploration log to update (only when the model ran)")
    ap.add_argument("--open-issues", action="store_true",
                    help="open GitHub issues for screen proposals (needs GITHUB_TOKEN)")
    ap.add_argument("--publish-example", type=Path, metavar="EMAIL_MD",
                    help="write this already-built email (out/<week>_<slug>.md from an approved example run) to "
                         "posts/<slug>/<week>.md for the hub (front matter example: true); emails no one")
    ap.add_argument("--cap", type=float, default=llm.WEEKLY_CAP, help="hard dollar cap on model calls for the run")
    a = ap.parse_args(argv)
    if a.topic != SLUG:
        ap.error(f"--topic {a.topic} but this process loaded {SLUG}: run the fr-ai command, or set FR_TOPIC")
    if a.preview_to and a.mode != "draft":
        ap.error("--preview-to needs --mode draft")
    start = dt.date.fromisoformat(a.week) if a.week else data.last_full_week(eastern_today())
    if start.weekday() != 0:
        ap.error("--week must be a Monday")
    if eastern_today() <= start + dt.timedelta(days=6):
        ap.error("that week hasn't ended")
    if a.publish_example:
        p = publish_example(a.publish_example, start)
        print(json.dumps({"post": str(p)}))
        return 0
    use_llm = not a.no_llm and bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
    if not use_llm and not a.no_llm:
        print("ANTHROPIC_API_KEY is not set: listing regex candidates with code-written reasons", file=sys.stderr)
    e = build(start, use_llm, a.cap)
    a.out.mkdir(parents=True, exist_ok=True)
    stem = a.out / f"{start}_{SLUG}"
    stem.with_suffix(".json").write_text(json.dumps({"meta": e["meta"], "decisions": e["decisions"]}, indent=1,
                                                    ensure_ascii=False, default=str))
    (a.out / f"{start}_{SLUG}.full.md").write_text(e["full_list"])
    print(json.dumps({k: e["meta"][k] for k in ("week_start", "documents", "regex_passed", "screen_kept", "included",
                                                "included_by_code", "explore_sampled", "control_sampled",
                                                "explored_in_scope", "passing", "full_list_only", "quiet")} | {"cost": e["meta"]["cost"]}))
    if use_llm:
        if a.mode == "send" and not a.example:   # lists/ holds the full list behind each edition people got
            LISTS.mkdir(parents=True, exist_ok=True)
            (LISTS / f"{start}.md").write_text(e["full_list"])
        explore.write_log(e["log"], a.log)
        props = explore.proposals(explore.read_log(a.log), eastern_today())
        print(json.dumps({"proposals": [t for t, _ in props]}))
        if a.open_issues:
            print(json.dumps({"issues_opened": explore.open_issues(props)}))
    if e["meta"]["quiet"]:
        return 0
    stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"])
    if e["meta"]["full_list_only"]:
        print(f"kept off the email (Claude's answer failed the checks; see the full list): "
              f"{', '.join(e['meta']['full_list_only'])}", file=sys.stderr)
    mode = a.mode
    held = mode == "send" and not use_llm   # a held send saves a draft and then fails the run, so someone notices
    if held:
        print("NOT SENDING without the model: saving a draft instead", file=sys.stderr)
        mode = "draft"
    if mode == "dry-run":
        return 0
    from topic_mail import send
    subject = ("[Example] " if a.example else "") + e["subject"]
    edition = edition_key(start, a.example)
    r = send(TOPIC, subject[:250], e["body"], edition=edition, mode=mode, preview_to=a.preview_to or None)
    print(json.dumps({"topic": TOPIC, **{x: r.get(x) for x in ("action", "id", "status", "tag_id")}}))
    if mode == "send" and not a.example:
        from .posts import was_sent, write_post
        if was_sent(r):
            p = write_post(Path("."), TOPIC, SLUG, str(start), e["subject"], e["body"])
            print(json.dumps({"post": str(p)}))
    if held:
        print("HELD: the scheduled send was saved as a draft because the model did not run; failing the run",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
