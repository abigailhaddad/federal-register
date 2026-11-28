"""Stage 1, in code: which of the week's documents Claude reads. Patterns live in patterns.py."""
from __future__ import annotations

import re

from . import patterns

COMPILED = {g: [re.compile(p, re.I) for p in ps] for g, ps in patterns.GROUPS.items()}
AGENCIES = {a.lower() for a in patterns.AGENCIES}
RINS = set(patterns.RINS)


def fields(doc: dict) -> dict[str, str]:
    """The text the screen reads. Not the full text: boilerplate there ("information technology",
    "software", "cybersecurity") would pass nearly every notice."""
    cfr = "; ".join(f"{c.get('title')} CFR {c.get('part')}" for c in (doc.get("cfr_references") or []) if c)
    return {
        "title": doc.get("title") or "",
        "abstract": doc.get("abstract") or "",
        "action": doc.get("action") or "",
        "toc": " ".join(x for x in (doc.get("toc_subject"), doc.get("toc_doc")) if x),
        "agencies": "; ".join(doc.get("agency_names") or []),
        "topics": "; ".join(doc.get("topics") or []),
        "cfr": cfr,
    }


def screen(doc: dict) -> dict:
    """{'passed': bool, 'groups': [...], 'hits': [{'group','field','match','context'}]} for one document."""
    hits = []
    for name, text in fields(doc).items():
        if not text:
            continue
        for g, regs in COMPILED.items():
            for rx in regs:
                m = rx.search(text)
                if m:
                    a, b = max(0, m.start() - 80), min(len(text), m.end() + 80)
                    hits.append({"group": g, "field": name, "match": m.group(0), "context": text[a:b]})
    ags = {a.lower() for a in (doc.get("agency_names") or [])}
    if ags & AGENCIES:
        hits.append({"group": "agency", "field": "agencies", "match": sorted(ags & AGENCIES)[0], "context": ""})
    rins = set(doc.get("regulation_id_numbers") or []) & RINS
    if rins:
        hits.append({"group": "rin", "field": "regulation_id_numbers", "match": sorted(rins)[0], "context": ""})
    groups = sorted({h["group"] for h in hits})
    return {"passed": bool(hits), "groups": groups, "hits": hits}


FULL = [(n, re.compile(p, 0 if cs else re.I), k) for n, p, k, cs in patterns.FULL_TEXT]


def screen_text(text: str | None) -> list[dict]:
    """Full-text hits for the second pass: [{'group': 'full_text', 'field': 'full_text', 'match', 'count', 'context'}]."""
    if not text:
        return []
    out = []
    for name, rx, k in FULL:
        ms = list(rx.finditer(text))
        if len(ms) >= k:
            m = ms[0]
            a, b = max(0, m.start() - 120), min(len(text), m.end() + 120)
            out.append({"group": "full_text", "field": "full_text", "match": name, "count": len(ms),
                        "context": " ".join(text[a:b].split())})
    return out
