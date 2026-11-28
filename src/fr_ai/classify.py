"""Stages 2 and 3: Claude reads what the regex screen passed.

Stage 2 (claude-haiku-5-5) is a generous yes/no on title, abstract and the screen's hits: it only removes
documents that plainly have nothing to do with the topic (a fishery rule that matched "chips").
Stage 3 (claude-sonnet-5-5) reads the summary and the passages around each hit, decides, and writes one
sentence on why, plus a quote. Code then checks the quote word for word against the full text, and checks the
sentence for numbers that aren't in the document and for banned phrasing. A document that fails the checks
twice, or that Claude couldn't be asked about (refusal, cost cap, no key), stays in the email with a reason
written by code from the screen's own match, quoted from the document. Over-inclusion is the rule.
"""
from __future__ import annotations

import re
import sys
from typing import Literal

from pydantic import BaseModel, Field

from . import llm

TOPICS = ("AI and machine learning", "Cybersecurity and cyber incidents", "Critical infrastructure",
          "Export controls and chips", "Technology supply chain", "Biosecurity", "Standards and evaluation",
          "Data centers and energy", "Synthetic media and identity", "Government technology use",
          "Defense technology", "Other")

SCOPE = """The list is "AI safety in the Federal Register", read broadly. In scope: artificial intelligence and
machine learning; frontier models; NIST, CAISI and AI or cybersecurity standards; export controls on chips,
semiconductor equipment, advanced computing and model weights, and the entity listings that carry them out;
critical-infrastructure cybersecurity, cyber incident reporting (for example CISA's CIRCIA rule), ransomware;
technology supply-chain and foreign-adversary technology rules; biosecurity, pathogens, select agents and DNA
synthesis screening; government use and procurement of AI, software and automated systems; deepfakes,
synthetic media, impersonation and identity verification; data centers and the electricity they need; and
similar topics a person tracking risks from advanced technology would want to see. A document does not need to
mention AI to be in scope."""


class Screen(BaseModel):
    relevant: bool = Field(description="True unless the document plainly has nothing to do with the scope")
    reason: str = Field(description="A few words on why")


class Pick(BaseModel):
    include: bool
    topic: Literal[TOPICS]  # type: ignore[valid-type]
    why: str = Field(description="One plain sentence, at most 30 words, saying what the document does that puts it "
                                 "in scope. Facts only; no advice, no hype, no he/she.")
    quote: str = Field(description="8 to 40 consecutive words copied exactly from the document text above that "
                                   "support the sentence. Copy character for character; do not paraphrase or join "
                                   "separate passages.")
    consequence: int = Field(ge=1, le=3, description="3: binding rule, executive order or major new requirement or "
                                                     "program; 2: proposal, guidance, open comment request or "
                                                     "notable action; 1: routine (meeting, information collection, "
                                                     "single license or listing)")


SCREEN_SYSTEM = ("You screen Federal Register documents for a weekly email. " + SCOPE + " Say relevant=false only "
                 "when the document plainly has nothing to do with this scope; when unsure, say true.")
PICK_SYSTEM = ("You choose and explain items for a weekly email about Federal Register documents. " + SCOPE +
               " Include a document when a reader tracking these topics would want to know it was published, even "
               "if the connection is one part of a larger document; leave out documents whose only link is "
               "boilerplate (for example a Paperwork Reduction Act notice that mentions 'information technology' "
               "as a way to submit comments). Write the sentence in plain words, as facts about what the document "
               "does. The quote must be copied exactly from the document text given.")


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


def excerpt(doc: dict, hits: list[dict], budget: int = 18000) -> str:
    """The summary section and the passages around each screen hit, from the full text, within `budget` chars."""
    text = doc.get("full_text") or ""
    if not text:
        return doc.get("abstract") or ""
    parts = []
    m = SUMMARY_RX.search(text)
    start = m.start() if m else 0
    parts.append(text[start:start + 6000])
    used = len(parts[0])
    terms = {h["match"] for h in hits if h.get("match") and h["group"] not in ("agency", "rin")}
    for t in sorted(terms, key=len, reverse=True):
        rx = re.compile(re.escape(t), re.I) if not t.startswith(("AI (", "CIRCIA", "DNA", "ECCN")) else None
        if rx is None:
            continue
        for mm in list(rx.finditer(text))[:2]:
            a, b = max(0, mm.start() - 700), min(len(text), mm.end() + 700)
            if a >= start and b <= start + 6000:
                continue
            chunk = text[a:b]
            if used + len(chunk) > budget:
                break
            parts.append(chunk)
            used += len(chunk)
    return "\n[...]\n".join(parts)


def screen_doc(doc: dict, hits: list[dict], ledger: llm.Ledger) -> dict:
    user = header(doc) + "\n\nWhy the code screen passed it:\n" + hits_text(hits)
    try:
        r = llm.parse(llm.SCREEN_MODEL, Screen, SCREEN_SYSTEM, user, ledger, f"screen {doc['document_number']}",
                      max_tokens=1500, effort="low")
    except llm.CapReached as exc:
        return {"status": "cap", "relevant": True, "reason": str(exc)}
    if r is None:  # refusal: keep it, the picker decides
        return {"status": "refused", "relevant": True, "reason": "screen model declined; passed on"}
    return {"status": "ok", "relevant": r.relevant, "reason": r.reason}


def check_pick(p: Pick, doc: dict) -> list[str]:
    problems = []
    source = "\n".join([doc.get("full_text") or "", doc.get("title") or "", doc.get("abstract") or ""])
    if not llm.quote_in(p.quote, source):
        problems.append("quote not found word for word in the document")
    if len(p.quote.split()) > 45:
        problems.append("quote longer than 45 words")
    if len(p.why.split()) > 35:
        problems.append("sentence longer than 35 words")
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
    for attempt in range(2):
        try:
            p = llm.parse(llm.PICK_MODEL, Pick, PICK_SYSTEM, user, ledger, f"pick {doc['document_number']}",
                          max_tokens=4000, effort="medium")
        except llm.CapReached as exc:
            return fallback(doc, hits, "cap", [str(exc)])
        if p is None:
            return fallback(doc, hits, "refused", ["model declined"])
        if not p.include:
            return {"status": "ok", "include": False, "topic": p.topic, "why": p.why, "quote": p.quote,
                    "consequence": p.consequence, "problems": [], "source": "claude"}
        problems = check_pick(p, doc)
        if not problems:
            return {"status": "ok", "include": True, "topic": p.topic, "why": p.why.strip(), "quote": p.quote.strip(),
                    "consequence": p.consequence, "problems": [], "source": "claude"}
        print(f"{doc['document_number']}: attempt {attempt + 1} failed checks: {'; '.join(problems)}", file=sys.stderr)
        user = base + "\n\nYour previous answer failed these checks: " + "; ".join(problems) + \
            ". Answer again; copy the quote exactly from the document text."
    return fallback(doc, hits, "failed checks", problems)


GROUP_WORDS = {
    "ai_ml": "AI and machine learning", "cyber": "cybersecurity", "critical_infrastructure": "critical infrastructure",
    "export_controls": "export controls", "ict_supply_chain": "technology supply chain", "biosecurity": "biosecurity",
    "standards": "standards", "data_centers_energy": "data centers and energy",
    "synthetic_media_identity": "synthetic media and identity", "government_it": "government technology",
    "defense_tech_advisory": "defense technology", "financial_tech": "financial technology",
    "agency": "agency", "rin": "rulemaking", "full_text": "full text",
}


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
            "problems": problems, "source": "code"}
