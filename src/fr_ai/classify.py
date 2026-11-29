"""Stages 2 and 3: Claude reads what the regex screen passed.

Stage 2 (the screen model) is a generous yes/no that removes documents plainly outside the scope. Stage 3 (the
pick model) decides, says in one sentence what the document does, and returns a supporting passage. Code then
checks the passage word for word against the document and the sentence for names and numbers the document lacks,
length, restating the title, and banned phrasing. Models, prompts and scope are in config/fr-ai.yaml.
"""
from __future__ import annotations

import re
import sys
from typing import Literal

from pydantic import BaseModel, Field

from . import llm

from .config import load as _cfg, topic_patterns

# Prompts, scope, topics and field descriptions live in config/<slug>.yaml (fr-ai: config/fr-ai.yaml).
_C = _cfg()
TOPICS = tuple(_C["topics"])
SCOPE = _C["scope"]
NEGATIVES = _C["negatives"]
_F, _S = _C["pick_fields"], _C["screen_fields"]


class Screen(BaseModel):
    relevant: bool = Field(description=_S["relevant"])
    reason: str = Field(description=_S["reason"])


class Pick(BaseModel):
    include: bool
    topic: Literal[TOPICS]  # type: ignore[valid-type]
    centrality: Literal["main", "substantial", "passing"] = Field(description=_F["centrality"])
    says_what_it_does: bool = Field(description=_F["says_what_it_does"])
    why: str = Field(description=_F["why"])
    quote: str = Field(description=_F["quote"])
    consequence: int = Field(ge=1, le=3, description=_F["consequence"])


SCREEN_SYSTEM = _C["screen_system"]
PICK_SYSTEM = _C["pick_system"]


def header(doc: dict) -> str:
    return "\n".join([
        f"Document number: {doc['document_number']}",
        f"Type: {doc.get('type')}",
        f"Agency: {'; '.join(doc.get('agency_names') or [])}",
        f"Title: {doc.get('title') or ''}",
        f"Action: {doc.get('action') or ''}",
        f"Abstract: {doc.get('abstract') or '(none)'}",
    ])


def hits_text(hits: list[dict]) -> str:
    seen, out = set(), []
    for h in hits:
        k = (h["group"], h["match"].lower())
        if k in seen:
            continue
        seen.add(k)
        out.append(f"- {h['group']} matched '{h['match']}' in {h['field']}" + (f": ...{h['context']}..." if h.get("context") else ""))
    return "\n".join(out[:12])


SUMMARY_RX = re.compile(r"\bSUMMARY:", re.I)


def excerpt(doc: dict, hits: list[dict], budget: int = 18000, first: int = 6000) -> str:
    """The summary section and the passages around each screen hit, from the full text, within `budget` chars."""
    text = doc.get("full_text") or ""
    if not text:
        return doc.get("abstract") or ""
    parts = []
    m = SUMMARY_RX.search(text)
    start = m.start() if m else 0
    if not m:   # no SUMMARY: skip GPO's page header, start at the agency heading
        h = re.search(r"\n-{20,}\n", text)
        start = h.end() if h else 0
    parts.append(text[start:start + min(first, budget)])
    used = len(parts[0])
    terms = {h["match"] for h in hits if h.get("match") and h["group"] not in ("agency", "rin")}
    for t in sorted(terms, key=len, reverse=True):
        rx = re.compile(re.escape(t), re.I) if not t.startswith(("AI (", "CIRCIA", "DNA", "ECCN")) else None
        if rx is None:
            continue
        for mm in list(rx.finditer(text))[:2]:
            a, b = max(0, mm.start() - 700), min(len(text), mm.end() + 700)
            if a >= start and b <= start + min(first, budget):
                continue
            chunk = text[a:b]
            if used + len(chunk) > budget:
                break
            parts.append(chunk)
            used += len(chunk)
    return "\n[...]\n".join(parts)


def screen_doc(doc: dict, hits: list[dict], ledger: llm.Ledger) -> dict:
    user = (header(doc) + "\n\nWhy the code screen passed it:\n" + hits_text(hits) +
            "\n\nStart of the document text:\n" + excerpt(doc, hits, budget=2500, first=2500))
    try:
        r = llm.parse(llm.SCREEN_MODEL, Screen, SCREEN_SYSTEM, user, ledger, f"screen {doc['document_number']}",
                      max_tokens=1500, effort="low")
    except llm.CapReached as exc:
        return {"status": "cap", "relevant": True, "reason": str(exc)}
    if r is None:  # refusal: keep it, the picker decides
        return {"status": "refused", "relevant": True, "reason": "screen model declined; passed on"}
    return {"status": "ok", "relevant": r.relevant, "reason": r.reason}


ALLOWED_NAMES = {"AI", "U.S.", "US", "United States", "Federal Register"}
ABBREV = {"AI": "artificial intelligence", "GenAI": "generative artificial intelligence"}
MONTH_NAMES = {"January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December"}


def names_in(sentence: str) -> list[str]:
    """Capitalized words and acronyms after the first word: the names a sentence asserts."""
    words = re.findall(r"[A-Za-z][\w.&'-]*", sentence)
    out = []
    for w in words[1:]:
        w = w.rstrip(".'")
        if (w[:1].isupper() or any(c.isdigit() for c in w)) and w not in MONTH_NAMES and len(w) > 1:
            out.append(w.removesuffix("'s"))
    return out


def name_in_source(name: str, source: str) -> bool:
    if name in ALLOWED_NAMES:
        return True
    low = source.lower()
    if name.lower() in low:
        return True
    if "-" in name:   # "H200-class": the name part is "H200"
        parts = [x for x in name.split("-") if x[:1].isupper() or any(c.isdigit() for c in x)]
        if parts and all(x.lower() in low for x in parts):
            return True
    return name in ABBREV and ABBREV[name] in low


CONTENT = re.compile(r"[a-z][a-z-]{3,}")


def content_words(s: str) -> set[str]:
    stop = {"that", "this", "with", "from", "into", "under", "about", "their", "which", "would", "will", "under",
            "other", "such", "than", "them", "they", "have", "been", "also", "more"}
    return {w for w in CONTENT.findall((s or "").lower()) if w not in stop}


def restates_title(why: str, title: str) -> bool:
    w, t = content_words(why), content_words(title)
    return bool(w) and len(w & t) / len(w) >= 0.8


def quote_adds_nothing(quote: str, why: str) -> bool:
    q, w = content_words(quote), content_words(why)
    return bool(q) and len(q - w) <= max(1, len(q) // 6)


def check_pick(p: Pick, doc: dict) -> list[str]:
    from . import facts
    problems = []
    keep, parent = facts.agencies(doc)
    names = {n for a in keep + ([parent] if parent else []) for n in (a, facts.readable(a), facts.short(a),
                                                                       facts.parent_word(a))}
    first = " ".join(p.why.split()[:4]).lower()
    named = sorted(n for n in names if n and len(n) > 2 and n.lower() in first)
    if named:
        problems.append(f"names the issuing agency ({named[0]}) at the start; start with a verb instead")
    source = "\n".join([doc.get("full_text") or "", doc.get("title") or "", doc.get("abstract") or ""])
    if not llm.quote_in(p.quote, source):
        problems.append("quote not found word for word in the document")
    if len(p.quote.split()) > 45:
        problems.append("quote longer than 45 words")
    n = len(p.why.split())
    if n > 25:
        problems.append(f"sentence longer than 25 words (it has {n}; write 18 or fewer)")
    missing = [n for n in names_in(p.why) if not name_in_source(n, source)]
    if missing:
        problems.append(f"names not in the document: {missing}")
    if restates_title(p.why, doc.get("title") or ""):
        problems.append("sentence restates the title instead of saying what the document does")
    extra = llm.numbers(p.why) - llm.numbers(source)
    if extra:
        problems.append(f"numbers not in the document: {sorted(extra)}")
    b = llm.BANNED.search(p.why)
    if b:
        problems.append(f"banned phrasing: '{b.group(0)}'")
    return problems


def pick_doc(doc: dict, hits: list[dict], ledger: llm.Ledger) -> dict:
    """{'status', 'include', 'topic', 'why', 'quote', 'consequence', 'problems', 'source'} for one document."""
    base = header(doc) + "\n\nWhy the code screen passed it:\n" + hits_text(hits) + \
        "\n\nDocument text (summary and passages around the matches):\n" + excerpt(doc, hits)
    user, problems = base, []
    for attempt in range(3):
        try:
            p = llm.parse(llm.PICK_MODEL, Pick, PICK_SYSTEM, user, ledger, f"pick {doc['document_number']}",
                          max_tokens=4000, effort="medium")
        except llm.CapReached as exc:
            return fallback(doc, hits, "cap", [str(exc)])
        if p is None:
            return fallback(doc, hits, "refused", ["model declined"])
        if not p.include:
            return {"status": "ok", "include": False, "topic": p.topic, "why": p.why, "quote": p.quote,
                    "consequence": p.consequence, "centrality": p.centrality, "problems": [], "source": "claude"}
        problems = check_pick(p, doc)
        if not problems:
            central = p.centrality if p.says_what_it_does else "passing"   # too thin for a full entry
            quote = p.quote.strip()   # kept for the full list; the email shows only the sentence
            return {"status": "ok", "include": True, "topic": p.topic, "why": p.why.strip(), "quote": quote,
                    "consequence": p.consequence, "centrality": central, "problems": [], "source": "claude",
                    "says_what_it_does": p.says_what_it_does}
        print(f"{doc['document_number']}: attempt {attempt + 1} failed checks: {'; '.join(problems)}", file=sys.stderr)
        user = base + "\n\nYour previous answer failed these checks: " + "; ".join(problems) + \
            ". Answer again; copy the quote exactly from the document text, and start the sentence with a verb."
    return fallback(doc, hits, "failed checks", problems)


GROUP_WORDS = {
    "ai_ml": "AI and machine learning", "cyber": "cybersecurity", "critical_infrastructure": "critical infrastructure",
    "export_controls": "export controls", "ict_supply_chain": "technology supply chain", "biosecurity": "biosecurity",
    "standards": "standards", "data_centers_energy": "data centers and energy",
    "synthetic_media_identity": "synthetic media and identity", "government_it": "government technology",
    "defense_tech_advisory": "defense technology", "financial_tech": "financial technology",
    "agency": "agency", "rin": "rulemaking", "full_text": "full text",
}
GROUP_WORDS |= getattr(topic_patterns(), "GROUP_WORDS", {})   # a topic's own group names, from its patterns module


def fallback(doc: dict, hits: list[dict], status: str, problems: list[str]) -> dict:
    """Code-written reason: which screen pattern matched, quoted from the document itself."""
    h = next((h for h in hits if h.get("context")), hits[0] if hits else None)
    if h is None:
        why, quote = "Passed the screen.", ""
    else:
        why = f"Matched the screen for {GROUP_WORDS.get(h['group'], h['group'])} ('{h['match']}')."
        words = (h.get("context") or "").split()
        quote = " ".join(words[1:-1] if len(words) > 6 else words)   # drop the words the window cut in half
    return {"status": status, "include": True, "topic": "Other", "why": why, "quote": quote, "consequence": 1,
            "centrality": "passing",
            "problems": problems, "source": "code"}
