"""The email. Code writes every fact (short title, agency, type, dates, links); Claude's words are only each item's
"why" sentence, which arrives already checked, and the quote, which code found in the document.

Layout of an entry (three lines, so nothing runs on):

    [Short title](link)
    BIS · rule · published Nov 19 · comments due Jan 19, 2027
    What the document does, in one sentence.

The supporting quote Claude returns is checked word for word but appears only in the full list.

Items Claude marked "passing" go in a one-line "Also in the Register" list and never lead.
"""
from __future__ import annotations

import datetime as dt
import re

from . import facts

HUB = "https://data-stories.abigailhaddad.com/fr-ai/#how"
SECTIONS = [("Rule", "Rules"), ("Proposed Rule", "Proposed rules"), ("Presidential Document", "Presidential documents"),
            ("Notice", "Notices")]
TYPE_RANK = {"Rule": 0, "Presidential Document": 1, "Proposed Rule": 2, "Notice": 3}
TYPE_WORD = {"Rule": "rule", "Proposed Rule": "proposed rule", "Presidential Document": "presidential document",
             "Notice": "notice"}
LEAD_VERB = {"Rule": "issued a rule", "Proposed Rule": "proposed a rule", "Notice": "published a notice",
             "Presidential Document": "published a presidential document"}
CENTRAL = {"main": 0, "substantial": 1, "passing": 2}
MAX_QUOTE_WORDS = 30


def day(s: str | None, year: bool = False) -> str:
    if not s:
        return ""
    d = dt.date.fromisoformat(s)
    return f"{d:%b} {d.day}" + (f", {d.year}" if year else "")


def week_label(start: dt.date) -> str:
    return f"{start:%b} {start.day}"


def deadline(doc: dict) -> str | None:
    return facts.comment_deadline(doc)[0]


def open_comments(doc: dict, sent: dt.date) -> bool:
    c = deadline(doc)
    return bool(c) and dt.date.fromisoformat(c) >= sent


def esc(s: str) -> str:
    return re.sub(r"([\[\]])", r"\\\1", " ".join((s or "").split()))


def short_quote(q: str, n: int = MAX_QUOTE_WORDS) -> str:
    """At most n words, cut at the last clause boundary (, ; : .) after word 12 if there is one, with "…".
    The result is a prefix of the checked quote, so it is still word for word in the document. GPO footnote
    markers (\\1\\) are removed."""
    q = re.sub(r"\\\d+\\", "", " ".join((q or "").split())).strip()
    words = q.split()
    if len(words) <= n:
        return q
    head = words[:n]
    cut = max((i for i, w in enumerate(head) if i >= 11 and w[-1] in ",;:."), default=None)
    head = head[: cut + 1] if cut is not None else head
    return " ".join(head).rstrip(",;:.") + "…"


def centrality(item: dict) -> str:
    return item["pick"].get("centrality") or "substantial"


def lead_key(item: dict, sent: dt.date):
    d = item["doc"]
    return (CENTRAL.get(centrality(item), 1), -item["pick"]["consequence"], TYPE_RANK.get(d.get("type"), 4),
            not open_comments(d, sent), d.get("publication_date") or "", d["document_number"])


def facts_line(doc: dict, sent: dt.date) -> str:
    bits = [facts.agency_short(doc), TYPE_WORD.get(doc.get("type"), (doc.get("type") or "document").lower()),
            f"published {day(doc.get('publication_date'))}"]
    if doc.get("type") == "Rule" and doc.get("effective_on"):
        bits.append(f"effective {day(doc['effective_on'])}")
    c = deadline(doc)
    if c:
        later_year = c[:4] != (doc.get("publication_date") or "")[:4]
        bits.append(f"{'comments due' if open_comments(doc, sent) else 'comments closed'} {day(c, later_year)}")
    return " · ".join(bits)


def link(doc: dict) -> str:
    return f"[{esc(facts.label(doc))}]({doc.get('html_url')})"


def quote_md(p: dict) -> str:
    return f'> "{esc(short_quote(p["quote"]))}"' if p.get("quote") else ""


def item_md(item: dict, sent: dt.date) -> str:
    """Link, facts, what the document does. The supporting quote is checked but shown only in the full list
    (Abigail, 2026-11-28: the quotes felt redundant next to the sentence)."""
    d, p = item["doc"], item["pick"]
    return "  \n".join([link(d), facts_line(d, sent), p["why"]])


def also_md(item: dict) -> str:
    d, p = item["doc"], item["pick"]
    return f"- {link(d)} ({facts.agency_short(d)} {TYPE_WORD.get(d.get('type'), 'document')}): {p['why']}"


def lead_md(item: dict, sent: dt.date) -> str:
    d, p = item["doc"], item["pick"]
    who = facts.agency_long(d)
    s = f"{who[0].upper()}{who[1:]} {LEAD_VERB.get(d.get('type'), 'published a document')}: {link(d)}. {p['why']}"
    if open_comments(d, sent):
        c = deadline(d)
        s += f" Comments are due {day(c, c[:4] != (d.get('publication_date') or '')[:4])}."
    elif d.get("type") == "Rule" and d.get("effective_on") and d["effective_on"] >= (d.get("publication_date") or ""):
        s += f" It takes effect {day(d['effective_on'])}."
    return s


def numbers_outside_links(s: str) -> int:
    no_links = re.sub(r"\[[^\]]*\]\([^)]*\)", "", s)
    return len(re.findall(r"\d[\d,]*(?:\.\d+)?", no_links))


def body(items: list[dict], start: dt.date, sent: dt.date, any_claude: bool, model: str,
         explored: list[dict] | None = None) -> str:
    # Explored items (found by sampling outside the regex) sit in their normal section like any other item,
    # but never lead; passing items from either tier go to "Also in the Register".
    explored = explored or []
    full = sorted([i for i in items if centrality(i) != "passing"], key=lambda i: lead_key(i, sent))
    extra = [i for i in explored if centrality(i) != "passing"]
    passing = sorted([i for i in items + explored if centrality(i) == "passing"],
                     key=lambda i: (TYPE_RANK.get(i["doc"].get("type"), 4), i["doc"]["document_number"]))
    out = []
    if full or extra:
        lead, rest = (full[0], full[1:] + extra) if full else (None, extra)
        if lead:
            lead_text = lead_md(lead, sent)
            if numbers_outside_links(lead_text) > 1:   # house style: at most one number in the lead
                who = facts.agency_long(lead["doc"])
                lead_text = (f"{who[0].upper()}{who[1:]} {LEAD_VERB.get(lead['doc'].get('type'), 'published a document')}: "
                             f"{link(lead['doc'])}. {lead['pick']['why']}")
            out.append(lead_text)
        for typ, heading in SECTIONS + [(None, "Other documents")]:
            sec = [i for i in rest if (i["doc"].get("type") == typ if typ else i["doc"].get("type") not in dict(SECTIONS))]
            if not sec:
                continue
            sec.sort(key=lambda i: lead_key(i, sent))
            out.append(f"**{heading}**")
            out.extend(item_md(i, sent) for i in sec)
    if passing:
        out.append("**Also in the Register**")
        out.append("\n".join(also_md(i) for i in passing))
    note = []
    if any_claude:
        note.append(f"Written with Claude ({model}): it chose the items and wrote each description; code checked "
                    f"that each description is backed by a passage quoted word for word from the document, and "
                    f"wrote the agencies, dates and links.")
    if any(i["pick"]["source"] == "code" for i in items + explored):
        note.append("Items whose reason starts \"Matched the screen\" were listed by code without a Claude reason.")
    note.append(f"[How this list is made]({HUB})")
    out.append("---\n" + " ".join(note))
    return "\n\n".join(out) + "\n"


def subject(start: dt.date) -> str:
    return f"AI safety in the Federal Register: week of {week_label(start)}"
