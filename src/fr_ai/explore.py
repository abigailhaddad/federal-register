"""Exploration: sample outside the main screen, log what Claude finds, and propose new screen terms.

1. sample(): of the week's documents the main screen missed, a seeded random sample of those that match a
   broad term in patterns.EXPLORE, plus a smaller sample of documents that match nothing (control).
2. The run classifies them exactly like main-screen candidates; log_rows() records each one in
   exploration/log.csv (one row per week and document, main-screen candidates included, so word mining sees
   every in-scope pick).
3. proposals(): broad terms whose in-scope rate passes the threshold over the last 8 weeks, and frequent words
   or phrases in in-scope picks that no pattern covers. open_issues() files each as a GitHub issue for review;
   nothing edits patterns.py.
"""
from __future__ import annotations

import collections
import csv
import datetime as dt
import json
import os
import random
import re
from pathlib import Path

from .config import SLUG, load, topic_patterns
from .screen import fields

patterns = topic_patterns()
LOG = Path(load().get("exploration_log", "exploration/log.csv"))
PATTERNS_FILE = "src/" + patterns.__name__.replace(".", "/") + ".py"
COLUMNS = ["week", "document_number", "tier", "broad_terms", "title", "type", "agency", "html_url",
           "screen_relevant", "in_scope", "why", "quote", "source"]
EXPLORE_RX = {k: re.compile(v, re.I) for k, v in patterns.EXPLORE.items()}


def broad_terms(doc: dict) -> list[str]:
    text = "\n".join(fields(doc).values())
    return [k for k, rx in EXPLORE_RX.items() if rx.search(text)]


def sample(missed: list[dict], week: str, n_explore: int = patterns.EXPLORE_SAMPLE,
           n_control: int = patterns.CONTROL_SAMPLE) -> list[dict]:
    """[{'doc', 'tier': 'explore'|'control', 'broad_terms'}], reproducible for a given week (seeded by it)."""
    rng = random.Random(f"{SLUG}-explore-{week}")
    missed = sorted(missed, key=lambda d: d["document_number"])
    tagged = [(d, broad_terms(d)) for d in missed]
    broad = [(d, t) for d, t in tagged if t]
    none = [(d, t) for d, t in tagged if not t]
    # Stratified by term: round-robin over the broad terms in a shuffled order, one unsampled document per term
    # per round, so a term that matches dozens of routine documents ("model" in airworthiness directives)
    # doesn't use up the whole sample.
    rng.shuffle(broad)
    terms = sorted({t for _, ts in broad for t in ts})
    rng.shuffle(terms)
    pick_b, taken = [], set()
    while len(pick_b) < n_explore and len(taken) < len(broad):
        progressed = False
        for term in terms:
            if len(pick_b) >= n_explore:
                break
            nxt = next(((d, ts) for d, ts in broad if term in ts and d["document_number"] not in taken), None)
            if nxt:
                pick_b.append(nxt)
                taken.add(nxt[0]["document_number"])
                progressed = True
        if not progressed:
            break
    pick_c = rng.sample(none, min(n_control, len(none)))
    return ([{"doc": d, "tier": "explore", "broad_terms": t} for d, t in pick_b] +
            [{"doc": d, "tier": "control", "broad_terms": []} for d, _ in pick_c])


# ---------- log ----------

def read_log(path: Path = LOG) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def latest(rows: list[dict]) -> list[dict]:
    """One row per (week, document): the last one given wins. Re-running a week (dry runs, examples) must not
    count its documents twice."""
    out: dict[tuple[str, str], dict] = {}
    for r in rows:
        out[(r["week"], r["document_number"])] = r
    return list(out.values())


def write_log(rows: list[dict], path: Path = LOG) -> None:
    """Merge rows into the log, replacing any earlier row for the same week and document."""
    old = read_log(path)
    new_keys = {(r["week"], r["document_number"]) for r in rows}
    merged = latest([r for r in old if (r["week"], r["document_number"]) not in new_keys] + rows)
    merged.sort(key=lambda r: (r["week"], r["tier"], r["document_number"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in merged:
            w.writerow({k: r.get(k, "") for k in COLUMNS})


def log_row(week: str, rec: dict, tier: str, terms: list[str]) -> dict:
    sc = rec.get("screen") or {}
    p = rec.get("pick") or {}
    in_scope = bool(p.get("include")) and p.get("source") == "claude"
    return {"week": week, "document_number": rec["document_number"], "tier": tier, "broad_terms": ";".join(terms),
            "title": rec.get("title") or "", "type": rec.get("type") or "", "agency": rec.get("agency") or "",
            "html_url": rec.get("html_url") or "",
            "screen_relevant": "" if not sc else str(bool(sc.get("relevant"))).lower(),
            "in_scope": "unknown" if not p or p.get("source") != "claude" else str(in_scope).lower(),
            "why": p.get("why", "") if in_scope else "", "quote": p.get("quote", "") if in_scope else "",
            "source": p.get("source", "") or ("screen" if sc else "")}


# ---------- proposals ----------

def recent(rows: list[dict], today: dt.date, weeks: int = patterns.PROMOTE_WEEKS) -> list[dict]:
    cutoff = (today - dt.timedelta(weeks=weeks)).isoformat()
    return [r for r in rows if r["week"] >= cutoff]


def judged(r: dict) -> bool:
    """A row counts toward a rate only when Claude decided it: dropped by the screen model, or picked/declined."""
    return r["in_scope"] in ("true", "false") or r["screen_relevant"] == "false"


def term_stats(rows: list[dict]) -> dict[str, dict]:
    stats = collections.defaultdict(lambda: {"sampled": 0, "in_scope": 0, "examples": []})
    for r in rows:
        if r["tier"] != "explore" or not judged(r):
            continue
        for t in filter(None, r["broad_terms"].split(";")):
            s = stats[t]
            s["sampled"] += 1
            if r["in_scope"] == "true":
                s["in_scope"] += 1
                s["examples"].append(r)
    for s in stats.values():
        s["rate"] = s["in_scope"] / s["sampled"] if s["sampled"] else 0.0
    return dict(stats)


def promotable(stats: dict[str, dict], min_hits: int = patterns.PROMOTE_MIN_HITS,
               min_rate: float = patterns.PROMOTE_MIN_RATE) -> list[str]:
    return sorted((t for t, s in stats.items() if s["in_scope"] >= min_hits and s["rate"] >= min_rate),
                  key=lambda t: (-stats[t]["rate"], -stats[t]["in_scope"], t))


STOP = set("""a an and are as at be by for from has have in into is it its of on or that the their this to was were
will with under not new final rule rules proposed notice notices request requests comment comments information
collection activities agency office department federal national program programs act public meeting meetings
review approval submission omb year years united states section part parts amendments amendment regulations
regulation docket also any may other such these those which within upon each date dates only use used
security safety policy policies service services requirement requirements system systems risk risks
provide provides including include includes related certain additional""".split())

ALL_PATTERNS = ([re.compile(p, re.I) for ps in patterns.GROUPS.values() for p in ps] +
                [re.compile(p, re.I) for p in patterns.EXPLORE.values()] +
                [re.compile(p, 0 if cs else re.I) for _, p, _, cs in patterns.FULL_TEXT])


def covered(phrase: str) -> bool:
    return any(rx.search(phrase) for rx in ALL_PATTERNS)


def phrases(text: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z][a-z\-]{2,}", (text or "").lower())]
    out = {w for w in words if w not in STOP}
    out |= {f"{a} {b}" for a, b in zip(words, words[1:]) if a not in STOP and b not in STOP}
    return out


def mined_terms(rows: list[dict], min_docs: int = patterns.PROMOTE_MIN_HITS) -> list[tuple[str, list[dict]]]:
    """Words and two-word phrases in the titles and quotes of in-scope picks (any tier) that appear in at least
    `min_docs` different documents and that no pattern in patterns.py already matches."""
    docs: dict[str, dict] = {}
    for r in rows:
        if r["in_scope"] == "true":
            docs[r["document_number"]] = r
    seen = collections.defaultdict(list)
    for r in docs.values():
        for ph in phrases(r["title"] + " " + r["quote"]):
            seen[ph].append(r)
    out = [(ph, rs) for ph, rs in seen.items() if len(rs) >= min_docs and not covered(ph)]
    out.sort(key=lambda x: (-len(x[1]), x[0]))
    # drop single words that only appear inside a kept two-word phrase with the same documents
    keep = []
    for ph, rs in out:
        ids = {r["document_number"] for r in rs}
        if " " not in ph and any(ph in p2.split() and {r["document_number"] for r in r2} == ids for p2, r2 in out if " " in p2):
            continue
        keep.append((ph, rs))
    return keep[:10]


def example_lines(rs: list[dict], n: int = 5) -> str:
    lines = []
    for r in rs[:n]:
        q = f' "{r["quote"]}"' if r.get("quote") else ""
        lines.append(f"- [{r['title']}]({r['html_url']}) ({r['agency']}, week of {r['week']}): {r['why']}{q}")
    return "\n".join(lines)


def term_proposal(term: str, s: dict, weeks: int = patterns.PROMOTE_WEEKS) -> tuple[str, str]:
    title = f"Screen proposal: move '{term}' into the main patterns"
    body = (f"The exploration term **{term}** (`{patterns.EXPLORE.get(term, '')}` in `{PATTERNS_FILE}`, "
            f"EXPLORE) matched {s['sampled']} sampled documents outside the main screen over the last {weeks} "
            f"weeks; Claude judged {s['in_scope']} of them in scope ({s['rate']:.0%}). The threshold is at least "
            f"{patterns.PROMOTE_MIN_HITS} and at least {patterns.PROMOTE_MIN_RATE:.0%}.\n\n"
            f"In-scope examples:\n{example_lines(s['examples'])}\n\n"
            f"To accept, add a pattern for it to the right group in GROUPS (and a known positive to "
            f"tests/fixtures/recall_positives.json if one fits). To reject, close this issue. Nothing changes "
            f"until a person edits {PATTERNS_FILE.rsplit('/', 1)[-1]}.\n\nOpened by the weekly {SLUG} run from {LOG}.")
    return title, body


def phrase_proposal(ph: str, rs: list[dict], weeks: int = patterns.PROMOTE_WEEKS) -> tuple[str, str]:
    title = f"Screen proposal: new term '{ph}'"
    body = (f"**{ph}** appears in the titles or quotes of {len(rs)} documents Claude judged in scope over the last "
            f"{weeks} weeks, and no pattern in `{PATTERNS_FILE}` matches it.\n\nExamples:\n{example_lines(rs)}\n\n"
            f"To accept, add a pattern to GROUPS (to screen on it) or EXPLORE (to keep sampling it). To reject, close "
            f"this issue.\n\nOpened by the weekly {SLUG} run from {LOG}.")
    return title, body


def proposals(rows: list[dict], today: dt.date) -> list[tuple[str, str]]:
    rr = recent(latest(rows), today)
    stats = term_stats(rr)
    out = [term_proposal(t, stats[t]) for t in promotable(stats)]
    out += [phrase_proposal(ph, rs) for ph, rs in mined_terms(rr)]
    return out


def open_issues(props: list[tuple[str, str]], repo: str | None = None, token: str | None = None) -> list[str]:
    """One issue per proposal, skipped when an issue (open or closed) with the same title exists, so a rejected
    proposal isn't reopened every week. Returns the issue URLs opened."""
    import requests
    repo = repo or os.environ.get("GITHUB_REPOSITORY", "abigailhaddad/federal-register")
    token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token or not props:
        return []
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    existing, page = set(), 1
    while True:
        r = requests.get(f"https://api.github.com/repos/{repo}/issues", headers=h,
                         params={"state": "all", "per_page": 100, "page": page, "labels": "screen-proposal"}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        existing |= {i["title"] for i in batch}
        if len(batch) < 100:
            break
        page += 1
    opened = []
    for title, body in props:
        if title in existing:
            continue
        r = requests.post(f"https://api.github.com/repos/{repo}/issues", headers=h,
                          data=json.dumps({"title": title, "body": body, "labels": ["screen-proposal"]}), timeout=30)
        r.raise_for_status()
        opened.append(r.json()["html_url"])
    return opened
