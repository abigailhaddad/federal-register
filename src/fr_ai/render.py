"""The email. Code writes every fact (short title, agency, type, dates, links); Claude's words are only each item's
"why" sentence, which arrives already checked, and the quote, which code found in the document.

Layout of an entry (three lines, so nothing runs on):

    [2026-23529](link) Short title
    BIS · rule · published Nov 19 · comments due Jan 19, 2027
    What the document does, in one sentence.

The link text is only the document number, as the Congress emails link "H.R. 9381"; the short title is plain text
after it (Abigail, 2026-11-29: a whole title as the link read as a paragraph of blue).

The supporting quote Claude returns is checked word for word but appears only in the full list.

Items Claude marked "passing" never appear in the email; they are in the week's full list only.
"""
from __future__ import annotations

import datetime as dt
import os
import re

from topic_mail import footer, how_url

from . import facts
from .config import SLUG, load as _cfg, topic_patterns

NAME = _cfg()["name"]   # the readable name the subject line starts with, config/<slug>.yaml
TAG = _cfg()["tag"]     # the Buttondown tag (and posts/ front matter topic:); never shown to readers
TEXT = _cfg()["text"]   # every fixed word of the email, config/fr-ai.yaml

# The code link in the footer: this repo, from GITHUB_REPOSITORY in Actions, else the default.
REPO_URL = "https://github.com/" + (os.environ.get("GITHUB_REPOSITORY") or "abigailhaddad/federal-register")
SECTIONS = list(TEXT["sections"].items())
TYPE_RANK = {"Rule": 0, "Presidential Document": 1, "Proposed Rule": 2, "Notice": 3}
TYPE_WORD = TEXT["type_word"]
LEAD_VERB = TEXT["lead_verb"]
CENTRAL = {"main": 0, "substantial": 1, "passing": 2}
MAX_QUOTE_WORDS = 30
# Optional in a topic's patterns module (fr-pra): link_title(doc), a better label from the document's text when
# its title is generic; stage(doc), a key into the yaml's text.stage, shown on the facts line.
_P = topic_patterns()
LINK_TITLE = getattr(_P, "link_title", None)
STAGE = getattr(_P, "stage", None)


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
    bits = [facts.agency_short(doc), TYPE_WORD.get(doc.get("type"), (doc.get("type") or TEXT["type_word_default"]).lower()),
            TEXT["published"].format(date=day(doc.get("publication_date")))]
    if doc.get("type") == "Rule" and doc.get("effective_on"):
        bits.append(TEXT["effective"].format(date=day(doc["effective_on"])))
    c = deadline(doc)
    if c:
        later_year = c[:4] != (doc.get("publication_date") or "")[:4]
        bits.append(TEXT["comments_due" if open_comments(doc, sent) else "comments_closed"].format(date=day(c, later_year)))
    st = STAGE(doc) if STAGE else None
    if st:
        bits.append(TEXT["stage"][st])
    return " · ".join(bits)


def label(doc: dict) -> str:
    """The short title shown as plain text (facts.label), from the topic's link_title() when it has a better one."""
    own = LINK_TITLE(doc) if LINK_TITLE else None
    return facts.label({"title": own} if own else doc)


def link(doc: dict) -> str:
    """The document number, linked: short link text, never a title."""
    return f"[{doc['document_number']}]({doc.get('html_url')})"


def head(doc: dict) -> str:
    """'[2026-23529](link) Addressing Remote Access to Advanced Semiconductors'."""
    return f"{link(doc)} {esc(label(doc))}"


def quote_md(p: dict) -> str:
    return f'> "{esc(short_quote(p["quote"]))}"' if p.get("quote") else ""


def sentence(s: str) -> str:
    """Claude's one-sentence "what it does", ending in a full stop (one came back without, 2026-11-29)."""
    s = (s or "").rstrip()
    return s if not s or s[-1] in ".!?" else s + "."


def item_md(item: dict, sent: dt.date) -> str:
    """Link, facts, what the document does. The supporting quote is checked but shown only in the full list
    (Abigail, 2026-11-28: the quotes felt redundant next to the sentence)."""
    d, p = item["doc"], item["pick"]
    return "  \n".join([head(d), facts_line(d, sent), sentence(p["why"])])


def lead_md(item: dict, sent: dt.date) -> str:
    d, p = item["doc"], item["pick"]
    s = lead_plain(item)
    if open_comments(d, sent):
        c = deadline(d)
        s += TEXT["lead_comments_due"].format(date=day(c, c[:4] != (d.get("publication_date") or "")[:4]))
    elif d.get("type") == "Rule" and d.get("effective_on") and d["effective_on"] >= (d.get("publication_date") or ""):
        s += TEXT["lead_takes_effect"].format(date=day(d["effective_on"]))
    return s


def lead_plain(item: dict) -> str:
    """The lead without the comment deadline or effective date."""
    d = item["doc"]
    who = facts.agency_long(d)
    return TEXT["lead"].format(agency=f"{who[0].upper()}{who[1:]}", verb=LEAD_VERB.get(d.get("type"), TEXT["lead_verb_default"]),
                               title=esc(label(d)), link=link(d), why=sentence(item["pick"]["why"]))


def numbers_outside_links(s: str) -> int:
    no_links = re.sub(r"\[[^\]]*\]\([^)]*\)", "", s)
    return len(re.findall(r"\d[\d,]*(?:\.\d+)?", no_links))


def body(items: list[dict], start: dt.date, sent: dt.date, any_claude: bool, model: str,
         explored: list[dict] | None = None) -> str:
    # Explored items (found by sampling outside the regex) sit in their normal section like any other item,
    # but never lead.
    explored = explored or []
    full = sorted([i for i in items if centrality(i) != "passing"], key=lambda i: lead_key(i, sent))
    extra = [i for i in explored if centrality(i) != "passing"]
    # Passing mentions never appear in the email (house rule, 2026-11-28); they are in the full list only.
    out = []
    if full or extra:
        lead, rest = (full[0], full[1:] + extra) if full else (None, extra)
        if lead:
            lead_text = lead_md(lead, sent)
            # house style: at most one number in the lead, not counting the title's own ("FMVSS No. 108")
            if numbers_outside_links(lead_text.replace(esc(label(lead["doc"])), "", 1)) > 1:
                lead_text = lead_plain(lead)
            out.append(f"**{TEXT['top_section']}**")
            out.append(lead_text)
        for typ, heading in SECTIONS + [(None, TEXT["other_section"])]:
            sec = [i for i in rest if (i["doc"].get("type") == typ if typ else i["doc"].get("type") not in dict(SECTIONS))]
            if not sec:
                continue
            sec.sort(key=lambda i: lead_key(i, sent))
            out.append(f"**{heading}**")
            out.extend(item_md(i, sent) for i in sec)
    out.append("---\n" + footer(how_url(SLUG), REPO_URL, claude=any_claude))   # the --- line is this repo's own
    return "\n\n".join(out) + "\n"


def subject(start: dt.date) -> str:
    return TEXT["subject"].format(topic=NAME, week=week_label(start))
