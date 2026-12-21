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

from congress_common import subject as subject_line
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


def days_after(doc: dict, n: int) -> str:
    """The day n days after publication, with when()'s year rule: a notice saying comments are due "within 30 days
    of" publication, published Dec 15, 2026, gets "Jan 14, 2027" next to the source's own wording (fr-pra, Dec 14
    week: "comments due within 30 days of Dec 15" made the reader count)."""
    pub = doc.get("publication_date")
    return when((dt.date.fromisoformat(pub) + dt.timedelta(days=int(n))).isoformat(), doc) if pub else ""


def when(s: str | None, doc: dict) -> str:
    """A date next to its document's publication: "Dec 17", with the year when it is in another year or before
    publication ("Aug 24" for a date before publication read as next year). The lead and the facts line both use it."""
    pub = doc.get("publication_date") or ""
    return day(s, bool(s) and (s[:4] != pub[:4] or s < pub))


COMMENT_REQUEST_RX = re.compile(r"\s*(?:[;,]\s*|\bwith\s+)(?:an?\s+)?(?:opportunity\s+for\s+(?:public\s+)?comments?|"
                                r"requests?\s+for\s+(?:public\s+)?comments?)\b", re.I)


def action_kind(doc: dict) -> dict | None:
    """The yaml's text.action_kinds entry equal to the API's action line once "request for comments" is taken off
    (lower case, no closing full stop): the type word on the facts line and the verb of the lead. An action line
    with more in it (a withdrawal, a correction, a delayed effective date) matches no kind, so a notice withdrawing
    one isn't called one. None then; the document type's words are used."""
    a = COMMENT_REQUEST_RX.sub("", " ".join((doc.get("action") or "").split())).strip(" .;,").lower()
    return (TEXT.get("action_kinds") or {}).get(a) if a else None


ADVERSE_RX = re.compile(r"\badverse\b", re.I)
EXCEPT_RX = re.compile(r"\beffective\b[^.]*?\bexcept\b", re.I)
INDEFINITE_RX = re.compile(r"\bdelayed\s+indefinitely\b", re.I)


def effective_in_part(doc: dict) -> bool:
    """The API's dates line gives the effective date with exceptions ("These rules are effective December 17, 2026,
    except for instruction 2 ..."): only part of the rule takes effect then (2026-23385)."""
    return bool(EXCEPT_RX.search(doc.get("dates") or ""))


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


def presidential(doc: dict) -> dict | None:
    """A Presidential Document's words by the API's subtype (the yaml's text.presidential): {"word", "verb"} for the
    facts line and the lead, with the number from the API field the entry names when the document has one (2026-24114,
    EO 14439, was named only by its type until 2026-12-01). None for any other type, or a subtype not listed."""
    if doc.get("type") != "Presidential Document":
        return None
    k = (TEXT.get("presidential") or {}).get(" ".join(str(doc.get("subtype") or "").split()))
    if not k:
        return None
    n = " ".join(str(doc.get(k["number"]) or "").split()) if k.get("number") else ""
    num = k["numbered"].format(number=n) if n else ""
    return {"word": k["word"].format(number=num), "verb": k["verb"].format(number=num)}


def type_word(doc: dict) -> str:
    p = presidential(doc)
    if p:
        return p["word"]
    k = action_kind(doc)
    return k["word"] if k else TYPE_WORD.get(doc.get("type"), (doc.get("type") or TEXT["type_word_default"]).lower())


def shown_dates(doc: dict) -> list[str]:
    """The dates the facts line gives: a rule's effective date, and the comment deadline (open or closed)."""
    return [x for x in ((doc.get("effective_on") if doc.get("type") == "Rule" else None), deadline(doc)) if x]


def facts_line(doc: dict, sent: dt.date, companion: dict | None = None, said: str = "") -> str:
    """said: the item's sentence; a date it gives is not given again here (said_once)."""
    bits = [facts.agency_short(doc), type_word(doc), TEXT["published"].format(date=day(doc.get("publication_date")))]
    e = doc.get("effective_on")
    if doc.get("type") == "Rule" and e and not says_date(said, e):
        key = "took_effect" if e < (doc.get("publication_date") or "") else \
            "effective_part" if effective_in_part(doc) else "effective"
        bits.append(TEXT[key].format(date=when(e, doc)))
    c = deadline(doc)
    if c and not says_date(said, c):
        bits.append(TEXT["comments_due" if open_comments(doc, sent) else "comments_closed"].format(date=when(c, doc)))
    n = facts.comment_days(doc)
    if n:
        bits.append(TEXT["comments_within"].format(n=n, date=day(doc.get("publication_date")), due=days_after(doc, n)))
    st = STAGE(doc) if STAGE else None
    if st:
        bits.append(TEXT["stage"][st])
    if companion:
        bits.append(TEXT["companion_line"].format(link=link(companion)))
    return " · ".join(bits)


def label(doc: dict, pick: dict | None = None) -> str:
    """The short title shown as plain text (facts.label), from the topic's link_title() when it has a better one,
    else, in a topic whose yaml has text.named_label (fr-privacy), from the name Claude gave the program or system
    when the title doesn't name it ("Privacy Act of 1974; Matching Program" -> "Matching Program: ...")."""
    own = LINK_TITLE(doc) if LINK_TITLE else None
    if not own and facts.generic_title(doc):   # any topic: the collection's own title from the notice text
        from .topics.fr_pra import link_title
        own = link_title(doc)
    name = " ".join(((pick or {}).get("name") or "").split()).strip(" .;")
    if not own and name and TEXT.get("named_label"):
        kind = [x.strip() for x in (doc.get("title") or "").split(";") if x.strip()][-1:] or [""]
        own = TEXT["named_label"].format(kind=kind[0], name=name)
    return facts.label({"title": own} if own else doc)


def link(doc: dict) -> str:
    """The document number, linked: short link text, never a title."""
    return f"[{doc['document_number']}]({doc.get('html_url')})"


def head(doc: dict, pick: dict | None = None) -> str:
    """'[2026-23529](link) Addressing Remote Access to Advanced Semiconductors'."""
    return f"{link(doc)} {esc(label(doc, pick))}"


def quote_md(p: dict) -> str:
    return f'> "{esc(short_quote(p["quote"]))}"' if p.get("quote") else ""


def sentence(s: str) -> str:
    """Claude's one-sentence "what it does", ending in a full stop (one came back without, 2026-11-29)."""
    s = (s or "").rstrip()
    return s if not s or s[-1] in ".!?" else s + "."


def item_md(item: dict, sent: dt.date) -> str:
    """Link, facts, what the document does. The supporting quote is checked but shown only in the full list
    (Abigail, 2026-11-28: the quotes felt redundant next to the sentence). Each date is given once (said_once)."""
    d, p = item["doc"], item["pick"]
    why = said_once(sentence(p["why"]), shown_dates(d))
    return "  \n".join([head(d, p), facts_line(d, sent, item.get("companion"), said=why), why])


def _date_rx(iso: str) -> str:
    x = dt.date.fromisoformat(iso)
    return rf"(?:{x:%B}|{x:%b})\.?\s+{x.day}(?:st|nd|rd|th)?(?:,?\s+{x.year})?\b"


def says_date(s: str, iso: str | None) -> bool:
    """Whether a sentence already gives this date ("October 13" or "Oct 13", any year)."""
    if not iso:
        return False
    x = dt.date.fromisoformat(iso)
    return bool(re.search(rf"\b(?:{x:%B}|{x:%b})\.?\s+{x.day}\b", s or ""))


# A closing clause or sentence of Claude's that only gives a date the code also gives (the comment deadline, the
# effective date). 2026-23931 (NARA records schedules, fr-transparency, Nov 23 week): "...covering budget and
# rulemaking records, among others; comments due January 8, 2027." under a facts line ending "comments due Jan 8,
# 2027". A verb with no subject of its own is the sentence's own predicate, not a clause to drop: "Confirms that the
# rule requiring FLSA claims ..., with signature and agency details, took effect September 29, 2026." (fr-workforce,
# Nov 16 week) keeps its date, and the facts line leaves it out. {d} is the date.
_DATE_ONLY_TAIL = (r"(?:[;,]\s*(?:and\s+)?|\s+and\s+|\.\s+|\s+(?=with\s))"
                   r"(?:with\s+)?(?:(?:the\s+)?(?:public\s+|written\s+)?(?:comments?|comment\s+period)\s+"
                   r"(?:(?:are|is|were|was|will\s+be)\s+)?(?:due|accepted|open|closes?|closed|ends?|"
                   r"must\s+be\s+(?:received|submitted))"
                   r"|(?:it|the\s+rule)\s+(?:takes|took|will\s+take)\s+effect|it\s+is\s+effective|(?<=[;,]\s)effective)"
                   r"\s+(?:(?:by|on|through|until)\s+)?{d}\s*\.?\s*$")


def said_once(why: str, dates: list[str]) -> str:
    """Claude's sentence without a closing clause or sentence that only gives one of these dates, which the email
    gives in its own words next to it (the facts line, or the lead's closing dates). A date given inside the sentence
    stays there, and the facts line and the lead then leave it out (says_date). Deadlines are said once (2026-12-01)."""
    s = why or ""
    for iso in dates:
        m = re.search(_DATE_ONLY_TAIL.format(d=_date_rx(iso)), s, re.I)
        if m and len(s[:m.start()].split()) >= 4:
            s = s[:m.start()].rstrip(" ,;") + "."
    return s


def lead_dates(d: dict, sent: dt.date, why: str = "") -> str:
    """When a rule takes (or took) effect and when comments are due, as the lead says them. A kind with its own
    wording (text.action_kinds.<kind>.lead_dates) says both at once. A date Claude's sentence already gives is not said
    again (2026-23732, Nov 20: "...took effect October 13, 2026, after four comments... It took effect Oct 13, 2026."):
    the pick rules let the sentence give a date when the document is about that date."""
    e, c = lead_date_keys(d, sent)
    e = None if says_date(why, e) else e
    c = None if says_date(why, c) else c
    k = action_kind(d) or {}
    if e and c and k.get("lead_dates") and e >= sent.isoformat() and ADVERSE_RX.search(d.get("dates") or ""):
        return k["lead_dates"].format(effective=when(e, d), comments=when(c, d))
    s = ""
    if e:
        if e < sent.isoformat():
            s += TEXT["lead_took_effect"].format(date=when(e, d))
        elif effective_in_part(d):
            s += TEXT["lead_part_delayed" if INDEFINITE_RX.search(d.get("dates") or "") else "lead_takes_effect_part"].format(date=when(e, d))
        else:
            s += TEXT["lead_takes_effect"].format(date=when(e, d))
    if c:
        s += TEXT["lead_comments_due"].format(date=when(c, d))
    elif facts.comment_days(d):
        s += TEXT["lead_comments_within"].format(n=facts.comment_days(d), date=day(d.get("publication_date")),
                                                 due=days_after(d, facts.comment_days(d)))
    return s


def lead_date_keys(d: dict, sent: dt.date) -> tuple[str | None, str | None]:
    """(effective date, comment deadline) the lead closes with when its sentence doesn't give them: a rule's
    effective date, and the deadline while comments are open."""
    return (d.get("effective_on") if d.get("type") == "Rule" else None,
            deadline(d) if open_comments(d, sent) else None)


def lead_why(item: dict, sent: dt.date) -> str:
    """Claude's sentence as the lead shows it: without a closing clause that only gives a date the lead's own closing
    dates give (said_once)."""
    return said_once(sentence(item["pick"].get("why") or ""), [x for x in lead_date_keys(item["doc"], sent) if x])


def lead_md(item: dict, sent: dt.date) -> str:
    """The lead: who did what, Claude's sentence, then the effective date and comment deadline when there are, then
    the companion folded into it (run.mark_companions). Every date is shown (until 2026-11-30 a lead with more than one
    number dropped its dates, so the fr-nuclear and fr-ai leads of Nov 16 lost theirs), once."""
    why = lead_why(item, sent)
    s = lead_plain(item, why) + lead_dates(item["doc"], sent, why)
    if item.get("companion"):
        s += TEXT["lead_companion"].format(link=link(item["companion"]))
    return s


def lead_plain(item: dict, why: str | None = None) -> str:
    """The lead without the comment deadline or effective date. why: the sentence to use (default Claude's)."""
    d = item["doc"]
    who = facts.agency_long(d)
    p = presidential(d)
    k = action_kind(d)
    verb = p["verb"] if p else k["verb"] if k else LEAD_VERB.get(d.get("type"), TEXT["lead_verb_default"])
    return TEXT["lead"].format(agency=f"{who[0].upper()}{who[1:]}", verb=verb,
                               title=esc(label(d, item["pick"])), link=link(d),
                               why=sentence(item["pick"]["why"]) if why is None else why)


def emailed(items: list[dict], sent: dt.date) -> list[dict]:
    """The main-tier items the email shows, the lead first."""
    return sorted([i for i in items if centrality(i) != "passing"], key=lambda i: lead_key(i, sent))


def top_text(items: list[dict], sent: dt.date) -> str | None:
    """The top item as the reader sees it (lead_md), in plain text, or None when no item leads. The subject line is
    written from this and checked against it (congress_common.subject), which keeps its dates out of the subject."""
    full = emailed(items, sent)
    return subject_line.plain(lead_md(full[0], sent)) if full else None


def body(items: list[dict], start: dt.date, sent: dt.date, any_claude: bool, model: str,
         explored: list[dict] | None = None, explored_total: int = 0) -> str:
    """The email. `explored` is what is shown of the documents found outside the keyword search, `explored_total`
    how many qualified before the limit (patterns.EMAIL_MAX_EXPLORED). When that limit leaves documents out, the
    email says how many. (A reached cost cap stops the run before this: nothing is sent.)"""
    # Explored items (found by sampling outside the regex) sit in their normal section like any other item,
    # but never lead.
    explored = explored or []
    full = emailed(items, sent)
    extra = [i for i in explored if centrality(i) != "passing"]
    # Passing mentions never appear in the email (house rule, 2026-11-28); they are in the full list only.
    out = []
    if full or extra:
        lead, rest = (full[0], full[1:] + extra) if full else (None, extra)
        if lead:
            out.append(f"**{TEXT['top_section']}**")
            out.append(lead_md(lead, sent))
        for typ, heading in SECTIONS + [(None, TEXT["other_section"])]:
            sec = [i for i in rest if (i["doc"].get("type") == typ if typ else i["doc"].get("type") not in dict(SECTIONS))]
            if not sec:
                continue
            sec.sort(key=lambda i: lead_key(i, sent))
            out.append(f"**{heading}**")
            out.extend(item_md(i, sent) for i in sec)
    if explored_total > len(extra):
        out.append((TEXT["email_explored_more_one"] if explored_total - len(extra) == 1
                   else TEXT["email_explored_more"].format(more=explored_total - len(extra))))
    out.append("---\n" + footer(how_url(SLUG), REPO_URL, claude=any_claude))   # the --- line is this repo's own
    return "\n\n".join(out) + "\n"


def subject(items: list[dict], sent: dt.date, use_model: bool = True, ask_fn=None) -> tuple[str, dict]:
    """(the subject, how it was written): the readable name and a short, checked version of the top item, or the name
    alone when no item leads (an email of explored items only). No date (2026-12-01)."""
    top = top_text(items, sent)
    written, how = subject_line.write(NAME, top, use_model=use_model, ask_fn=ask_fn)
    over = getattr(_P, "subject_overstates", None)
    lead = emailed(items, sent)
    if over and top and lead and over(lead[0]["doc"], written.removeprefix(NAME)):
        written, again = subject_line.write(NAME, top, use_model=False)   # the top item's own words
        how = {**how, "overstated": how.get("written"), "written": again.get("written"), "how": again.get("how")}
    return written, how
