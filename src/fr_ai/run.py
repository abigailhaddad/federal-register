"""Build (and optionally send) one week of a topic's email (name and text in config/<slug>.yaml; default fr-ai).

    fr-ai --week 2026-11-16 --mode dry-run --out out/
    fr-ai --topic fr-nuclear --week 2026-11-16 --no-llm --out out/

--topic is read by cli.py before this module loads (see config.py).
--week is the Monday the week starts (default: the last full Monday-Sunday week, Eastern time).
Stages: regex screen in code (patterns.py) -> claude-haiku-5-5 screen -> claude-sonnet-5-5 picks and reasons,
checked in code. --no-llm (or no ANTHROPIC_API_KEY) lists every regex candidate with a code-written reason
and never sends: a send without the model saves a draft instead and exits 3, so the scheduled run goes red.

The LLMCheck rule (topic_mail.LLMCheck, one per run; revised 2026-12-05): a send is held (draft saved, exit 3)
when the API key is missing, or the subject call failed (the subject falls back to the top item's words, so the draft
still reads right), or a screen or pick call fails after its retries (that raises and stops the run), or more than
half the run's items fail. Items are the week's listed documents. One document of the
week that couldn't be fetched (data.py fetch_errors), or that the screen or pick model declined (a refusal or no
usable answer; refused()), is an item failure: it goes out as a plain line, is logged in meta.llm_check, and does not
hold. A week with nothing to email exits 3 instead of 0 when the check holds, and lists/ is not written. A pick the
code checks refuse (full list only) is not a failure.

--mode dry-run writes files only; draft saves a Buttondown draft (with --preview-to, also emails a test copy to
those addresses only); send sends to the topic's subscribers. --example labels the draft so it never counts as
the week's edition.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from topic_mail import HELD_EXIT, HeldSend, LLMCheck, posts, quiet_exit

from . import classify, data, explore, facts, llm, render
from .config import SLUG, load as _cfg, topic_patterns
from .screen import routine, screen, screen_text

TOPIC = render.TAG   # the Buttondown tag: topic-mail sends to it, posts/ front matter records it
patterns = topic_patterns()
# the subject's one call costs well under a cent (congress_common/subject.yaml); with less of the cap left, the run
# stops like any other reached cap (llm.CapReached)
SUBJECT_RESERVE_USD = 0.01
CAP_EXIT = 4   # a reached dollar cap: nothing drafted or sent, the run fails (3 is a held send, a saved draft)
LISTS = Path(_cfg().get("lists_dir", "lists"))   # each sent edition's full list; fr-ai: lists/
# Optional in a topic's patterns module: look this many days back for an earlier document with the same docket,
# type and title (a notice re-published every week); a repeat goes to the full list only.
SAME_WEEK_REPEATS = getattr(patterns, "SAME_WEEK_REPEATS", False)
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


def mark_repeats(cands: list[dict]) -> None:
    """c['repeat_of'] for a notice that repeats an earlier one THIS WEEK with the same docket, type and title. Earlier
    weeks never count: each email stands alone (Abigail, 2026-11-29), so a notice re-published in a later week is
    listed again. Only notices with a docket number are checked, and never corrections."""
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


# The API's action line of a rule that takes effect unless it draws adverse comments; the agency publishes the same
# change as a Proposed Rule the same day, to fall back on.
DIRECT_FINAL_RX = re.compile(r"^\s*direct\s+final\s+rule\b", re.I)


def mark_companions(cands: list[dict]) -> None:
    """Fold a Proposed Rule into the rule of the same week it is the companion of: same agencies and a shared docket
    or RIN, the rule's action line naming the procedure. The Proposed Rule gets c['companion_of'] (full list only,
    no model call); the rule gets c['companion'], shown with it (2026-23343 and 2026-23342, NRC, Nov 17: two entries
    with near-identical sentences)."""
    def keys(d):
        return set(d.get("docket_ids") or []) | set(d.get("regulation_id_numbers") or [])

    def who(d):
        return tuple(sorted(d.get("agency_names") or []))
    rules = [c for c in cands if c["doc"].get("type") == "Rule" and DIRECT_FINAL_RX.search(c["doc"].get("action") or "")
             and not c.get("routine") and not c.get("repeat_of")]
    for c in cands:
        d = c["doc"]
        if d.get("type") != "Proposed Rule" or c.get("routine") or c.get("repeat_of"):
            continue
        r = next((r for r in rules if not r.get("companion") and who(r["doc"]) == who(d) and keys(r["doc"]) & keys(d)), None)
        if r:
            r["companion"] = d
            c["companion_of"] = {"document_number": r["doc"]["document_number"],
                                 "publication_date": r["doc"].get("publication_date")}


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
    if c.get("companion_of"):
        return rec | {"companion_of": c["companion_of"]}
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
        elif r.get("companion_of"):
            status = T["full_companion"].format(number=r["companion_of"]["document_number"])
        elif r.get("explored_not_shown"):
            status = T["full_explored_cut"].format(limit=r["explored_not_shown"])
        elif r.get("full_list_only"):
            status = T["full_failed"].format(problems="; ".join(p.get("problems") or []))
        elif p.get("include") and p.get("centrality") == "passing":
            status = T["full_passing"]
        elif p.get("include") and p.get("source") == "list":   # a topic's code-written line (classify.listed)
            status = T["full_listed"]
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
        lines.append(f"- [{r['tier']}] [{r['document_number']}]({r['html_url']}) {r['type']}: {render.esc(r['title'])} "
                     f"({r['agency']}). {status}.{why}{extra}")
    return "\n".join(lines) + "\n"


DECLINED = "the model declined (a refusal or no usable answer)"


def refused(rec: dict) -> list[str]:
    """The calls behind one decision record that the model declined (classify: status 'refused'; a listed
    document keeps Claude's own status under 'claude'). Each is an item failure (check.refused): logged, and it
    holds the send only when more than half the run's items fail."""
    n, sc, p = rec.get("document_number"), rec.get("screen") or {}, rec.get("pick") or {}
    out = [f"screen {n}"] if sc.get("status") == "refused" else []
    if p.get("status") == "refused" or (p.get("claude") or {}).get("status") == "refused":
        out.append(f"pick {n}")
    return out


def _ask_subject(name: str, top: str, max_chars: int):
    """congress_common.subject.ask on this run's retrying client (it would otherwise build a plain anthropic.Anthropic)."""
    from congress_common import subject as subject_mod
    return subject_mod.ask(name, top, client=llm.client(), max_chars=max_chars)


def build(start: dt.date, use_llm: bool, cap: float, docs: list[dict] | None = None,
          check: LLMCheck | None = None) -> dict:
    """check: the run's topic_mail.LLMCheck; a document of the week that couldn't be fetched or that the model
    refused is an item failure there, a failed subject call is a failed call (main passes it to send(), which holds
    the send for the second and, past half the items, for the first)."""
    check = check if check is not None else LLMCheck(required=False)
    docs = docs if docs is not None else data.week(start)
    for d in docs:   # an upstream failure inside the week holds the send
        for why in d.get("fetch_errors") or []:
            check.item_failed(f"document {d.get('document_number')}", why)
    cands = candidates(docs)
    for c in cands:
        c["tier"] = "main"
        m = routine(c["doc"])
        if m:
            c["routine"] = m
    if SAME_WEEK_REPEATS:
        mark_repeats(cands)
    if SAME_KEY:
        mark_same_week(cands)
    mark_companions(cands)
    in_main = {c["doc"]["document_number"] for c in cands}
    sampled = explore.sample([d for d in docs if d["document_number"] not in in_main], start.isoformat())
    ledger = llm.Ledger(cap)
    decisions, items, explored = [], [], []
    for c in cands + sampled:   # llm.CapReached (any tier) propagates: the run stops, nothing is sent
        ledger.tier = c["tier"]
        rec = classify_one(c, use_llm, ledger)
        _, note = facts.comment_deadline(c["doc"])
        if note:
            rec["comment_date_note"] = note
        decisions.append(rec)
        for what in refused(rec):
            check.refused(what, DECLINED)
        p = rec.get("pick")
        if p and p["include"] and use_llm and p["source"] == "code":
            rec["full_list_only"] = True   # Claude's answer failed the checks (or no answer): not in the email
            continue
        if p and p["include"]:
            (items if c["tier"] == "main" else explored).append({"doc": c["doc"], "pick": p, "tier": c["tier"],
                                                                 "companion": c.get("companion")})
    explored.sort(key=lambda i: (-i["pick"]["consequence"], i["doc"]["document_number"]))
    eligible_explored = [i for i in explored if i["pick"].get("centrality") != "passing"]
    shown_explored = eligible_explored[:patterns.EMAIL_MAX_EXPLORED]
    # past the limit: the email says how many were left out, and the full list says why each one was
    cut = {i["doc"]["document_number"] for i in eligible_explored[patterns.EMAIL_MAX_EXPLORED:]}
    for r in decisions:
        if r["tier"] != "main" and r["document_number"] in cut:
            r["explored_not_shown"] = patterns.EMAIL_MAX_EXPLORED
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
            "explored_in_scope": len(explored), "explored_eligible": len(eligible_explored),
            "explored_in_email": len(shown_explored),
            "documents_without_text": sum(1 for d in docs if not d.get("full_text")),
            "llm": use_llm, "cost": ledger.summary(), "quiet": not (emailable or shown_explored)}
    if any(c.get("routine") for c in cands) or any(c.get("repeat_of") for c in cands):   # topics with these rules
        meta["full_list_only_routine"] = sum(1 for c in cands if c.get("routine"))
        meta["full_list_only_repeat"] = sum(1 for c in cands if c.get("repeat_of"))
    out = {"meta": meta, "decisions": decisions, "log": log, "subject": None, "body": None,
           "full_list": full_list(decisions, start)}
    if emailable or shown_explored:
        sent = eastern_today()
        # the subject (2026-12-01, no date): one cheap call (congress_common.subject), checked against the top item
        if use_llm and ledger.spent + SUBJECT_RESERVE_USD > ledger.cap:
            raise llm.CapReached(f"spent ${ledger.spent:.3f} of ${ledger.cap:.2f}; no room for the subject call")
        out["subject"], meta["subject"] = render.subject(items, sent, use_model=use_llm, ask_fn=_ask_subject)
        if use_llm and meta["subject"].get("error"):   # congress_common.subject fell back after a failed call
            check.failed("subject", meta["subject"]["error"])
        out["body"] = render.body(items, start, sent, any(i["pick"]["source"] == "claude" for i in items + shown_explored),
                                  llm.PICK_MODEL, explored=shown_explored, explored_total=len(eligible_explored))
    # Denominator: the week's listed documents. Every one is fetched, regex-screened and, if it passes, judged, so a
    # fetch failure or a refusal is one of them failing. Tradeoff: a model refusing a few candidates in a big week
    # stays under the share (an API failure still holds, whatever the count).
    check.items(len(docs))
    check.ok(len(ledger.calls))
    meta["llm_check"] = check.summary()
    if use_llm:
        from topic_mail import retry_waited
        meta["retry_waited_s"] = round(retry_waited(), 1)   # seconds spent waiting to retry model calls
    return out


def edition_key(start: dt.date, example: bool = False) -> str:
    """topic-mail's once-only key for (tag, edition). The tag is shared with the Congress email on the same issue,
    so the key starts with this topic's slug: fr-ai-2026-11-16, or fr-ai-2026-11-16-example for an example."""
    return f"{SLUG}-{start}" + ("-example" if example else "")


def publish_example(email_md: Path, start: dt.date, root: Path = Path(".")) -> Path:
    """posts/<slug>/<week>.md from an approved example's email file (first line subject, blank line, body).
    The body is published exactly as approved. Front matter gets example: true (the hub then shows the week
    instead of a sent date). Nothing is emailed."""
    text = email_md.read_text(encoding="utf-8")
    subject, _, body = text.partition("\n\n")
    subject = subject.removeprefix(render.TEXT["example_prefix"]).strip()
    if not subject.startswith(render.NAME) or not body.strip():
        raise SystemExit(f"{email_md} doesn't look like an {SLUG} email")
    if not email_md.name.startswith(f"{start}_"):     # out/<week>_<slug>.md; the subject no longer names the week
        raise SystemExit(f"{email_md} is for another week")
    full = email_md.with_name(email_md.name.replace(".md", ".full.md"))
    if full.exists():   # the approved run's full list goes with its edition
        (root / LISTS).mkdir(parents=True, exist_ok=True)
        (root / LISTS / f"{start}.md").write_text(full.read_text(encoding="utf-8"), encoding="utf-8")
    return posts.write_post(root, TOPIC, SLUG, str(start), subject, body, example=True)


def already_sent(edition: str) -> bool:
    """True when Buttondown already has this edition sent or scheduled (topic-mail's own once-only test)."""
    from topic_mail.core import DONE, find_edition
    return any(e.get("status") in DONE for e in find_edition(TOPIC, edition))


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
    if a.mode == "send" and not a.example and os.environ.get("BUTTONDOWN_API_KEY", "").strip() \
            and already_sent(edition_key(start)):
        # A second run of the same week (the automatic retry after a send): nothing to build. Without this it would
        # repeat every model call, then overwrite lists/<week>.md and the exploration log with a different run's
        # answers than the email people got. send() would skip the email either way.
        print(json.dumps({"topic": TOPIC, "week_start": str(start), "action": "skipped: already sent or scheduled",
                          "model_calls": 0}))
        return 0
    use_llm = not a.no_llm and bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
    if not use_llm and not a.no_llm:
        print("ANTHROPIC_API_KEY is not set: listing regex candidates with code-written reasons", file=sys.stderr)
    check = LLMCheck()   # no ANTHROPIC_API_KEY or a failed call: send() holds the send (item failures only past half the items)
    if a.no_llm and a.mode == "send":
        check.failed("model", "--no-llm: the model judged none of the documents")
    try:
        e = build(start, use_llm, a.cap, check=check)
    except llm.CapReached as exc:   # before any file, draft, send, post or log: the run fails and notify fires
        print(f"FAILED: the dollar cap for this run was reached ({exc}). Nothing was drafted or sent. "
              f"Raise weekly_cap_usd in config/{SLUG}.yaml (or FR_AI_WEEKLY_CAP_USD) if this week is genuinely "
              f"bigger, then rerun.", file=sys.stderr)
        return CAP_EXIT
    a.out.mkdir(parents=True, exist_ok=True)
    stem = a.out / f"{start}_{SLUG}"
    stem.with_suffix(".json").write_text(json.dumps({"meta": e["meta"], "decisions": e["decisions"]}, indent=1,
                                                    ensure_ascii=False, default=str))
    (a.out / f"{start}_{SLUG}.full.md").write_text(e["full_list"])
    print(json.dumps({k: e["meta"][k] for k in ("week_start", "documents", "regex_passed", "screen_kept", "included",
                                                "included_by_code", "explore_sampled", "control_sampled",
                                                "explored_in_scope", "passing", "full_list_only", "quiet")} | {"cost": e["meta"]["cost"]}))
    sending = a.mode == "send" and not a.example
    if use_llm:
        if sending and not check.problems:   # lists/ holds the full list behind each edition people got
            LISTS.mkdir(parents=True, exist_ok=True)
            (LISTS / f"{start}.md").write_text(e["full_list"])
        explore.write_log(e["log"], a.log)
        props = explore.proposals(explore.read_log(a.log), eastern_today())
        print(json.dumps({"proposals": [t for t, _ in props]}))
        if a.open_issues:
            print(json.dumps({"issues_opened": explore.open_issues(props)}))
    if e["meta"]["quiet"]:
        # a quiet week built on failed calls or fetches, or on an empty listing, isn't quiet
        problems = list(check.problems) if sending else []
        if sending and not e["meta"]["documents"]:
            problems.append("the API listed no documents for the whole week")
        return quiet_exit(problems, f"{SLUG} {start}")
    stem.with_suffix(".md").write_text(e["subject"] + "\n\n" + e["body"])
    if e["meta"]["full_list_only"]:
        print(f"kept off the email (Claude's answer failed the checks; see the full list): "
              f"{', '.join(e['meta']['full_list_only'])}", file=sys.stderr)
    mode = a.mode
    if mode == "dry-run":
        return 0
    from topic_mail import send
    subject = (render.TEXT["example_prefix"] if a.example else "") + e["subject"]
    edition = edition_key(start, a.example)
    try:
        # a held send (check.problems: no model, a failed call or fetch) saves a draft and raises HeldSend
        r = send(TOPIC, subject[:250], e["body"], edition=edition, mode=mode, preview_to=a.preview_to or None,
                 llm=check)
    except HeldSend as exc:
        print(f"HELD: {exc}; failing the run", file=sys.stderr)
        return HELD_EXIT   # 3: topic-mail's send-mode action and every pipeline use 3 (argparse exits 2)
    print(json.dumps({"topic": TOPIC, **{x: r.get(x) for x in ("action", "id", "status", "tag_id")}}))
    if mode == "send" and not a.example:
        if posts.was_sent(r):
            subj, text, when = posts.sent_copy(r, e["subject"], e["body"])
            p = posts.write_post(Path("."), TOPIC, SLUG, str(start), subj, text, sent_at=when)
            print(json.dumps({"post": str(p)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
