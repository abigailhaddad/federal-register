"""The email. Code writes every fact (title, agency, type, dates, links); Claude's words are only each item's
"why" sentence, which arrives already checked, and the quote, which code found in the document."""
from __future__ import annotations

import datetime as dt
import re

HUB = "https://data-stories.abigailhaddad.com/fr-ai/#how"
SECTIONS = [("Rule", "Rules"), ("Proposed Rule", "Proposed rules"), ("Presidential Document", "Presidential documents"),
            ("Notice", "Notices")]
TYPE_RANK = {"Rule": 0, "Presidential Document": 1, "Proposed Rule": 2, "Notice": 3}
TYPE_WORD = {"Rule": "final rule", "Proposed Rule": "proposed rule", "Presidential Document": "presidential document",
             "Notice": "notice"}


def day(s: str | None) -> str:
    if not s:
        return ""
    d = dt.date.fromisoformat(s)
    return f"{d:%b} {d.day}"


def week_label(start: dt.date) -> str:
    return f"{start:%b} {start.day}"


def agency(doc: dict) -> str:
    """The most specific agencies: drop a department when one of its components is also listed."""
    ags = [a for a in (doc.get("agencies") or []) if isinstance(a, dict)]
    parents = {a.get("parent_id") for a in ags if a.get("parent_id")}
    names = [a.get("name") or a.get("raw_name") for a in ags if a.get("id") not in parents]
    names = [n for n in names if n] or (doc.get("agency_names") or ["(no agency listed)"])
    return " and ".join(dict.fromkeys(names))


def bad_comment_date(doc: dict) -> bool:
    """FederalRegister.gov sometimes parses the deadline's year wrong when the date breaks across a page
    (2026-23539: the document says January 19, 2027; the API says 2026-01-19). A deadline before the
    publication date can't be right, so it isn't shown as a date."""
    c, p = doc.get("comments_close_on"), doc.get("publication_date")
    return bool(c and p and c < p)


def open_comments(doc: dict, sent: dt.date) -> bool:
    c = doc.get("comments_close_on")
    return bool(c) and not bad_comment_date(doc) and dt.date.fromisoformat(c) >= sent


def lead_key(item: dict, sent: dt.date):
    d = item["doc"]
    return (-item["pick"]["consequence"], TYPE_RANK.get(d.get("type"), 4), not open_comments(d, sent),
            d.get("publication_date") or "", d["document_number"])


def esc(s: str) -> str:
    return re.sub(r"([\[\]])", r"\\\1", " ".join((s or "").split()))


def facts_line(doc: dict, sent: dt.date) -> str:
    bits = [agency(doc), f"published {day(doc.get('publication_date'))}"]
    if doc.get("type") == "Rule" and doc.get("effective_on"):
        bits.append(f"effective {day(doc['effective_on'])}")
    if bad_comment_date(doc):
        bits.append("comment deadline in the document (FederalRegister.gov lists a date before publication)")
    elif doc.get("comments_close_on"):
        word = "comments due" if open_comments(doc, sent) else "comments closed"
        bits.append(f"{word} {day(doc['comments_close_on'])}")
    return "; ".join(bits)


def item_md(item: dict, sent: dt.date) -> str:
    d, p = item["doc"], item["pick"]
    q = f' "{esc(p["quote"])}"' if p.get("quote") else ""
    return f"- [{esc(d.get('title'))}]({d.get('html_url')}) ({facts_line(d, sent)}). {p['why']}{q}"


def lead_md(item: dict, sent: dt.date) -> str:
    d, p = item["doc"], item["pick"]
    s = f"The {TYPE_WORD.get(d.get('type'), 'document')} to know this week: [{esc(d.get('title'))}]({d.get('html_url')}), from {agency(d)}."
    if open_comments(d, sent):
        s += f" Comments are due {day(d['comments_close_on'])}."
    elif d.get("type") == "Rule" and d.get("effective_on"):
        s += f" It takes effect {day(d['effective_on'])}."
    return s + f" {p['why']}"


def numbers_outside_links(s: str) -> int:
    no_links = re.sub(r"\[[^\]]*\]\([^)]*\)", "", s)
    return len(re.findall(r"\d[\d,]*(?:\.\d+)?", no_links))


def body(items: list[dict], start: dt.date, sent: dt.date, any_claude: bool, model: str,
         explored: list[dict] | None = None) -> str:
    explored = explored or []
    if not items:   # only explored items this week: the first one leads
        items, explored = explored[:1], explored[1:]
    items = sorted(items, key=lambda i: lead_key(i, sent))
    lead, rest = items[0], items[1:]
    lead_text = lead_md(lead, sent)
    if numbers_outside_links(lead_text) > 1:   # house style: at most one number in the lead
        lead_text = (f"The {TYPE_WORD.get(lead['doc'].get('type'), 'document')} to know this week: "
                     f"[{esc(lead['doc'].get('title'))}]({lead['doc'].get('html_url')}), from {agency(lead['doc'])}. "
                     f"{lead['pick']['why']}")
    out = [lead_text]
    if lead["pick"].get("quote"):
        out.append(f'> {esc(lead["pick"]["quote"])}')
    for typ, heading in SECTIONS:
        sec = [i for i in rest if i["doc"].get("type") == typ]
        if not sec:
            continue
        sec.sort(key=lambda i: (-i["pick"]["consequence"], i["doc"].get("publication_date") or "", i["doc"]["document_number"]))
        out.append(f"**{heading}**")
        out.append("\n".join(item_md(i, sent) for i in sec))
    other = [i for i in rest if i["doc"].get("type") not in dict(SECTIONS)]
    if other:
        out.append("**Other documents**")
        out.append("\n".join(item_md(i, sent) for i in other))
    if explored:
        out.append("**Found outside the usual search**")
        out.append("\n".join(item_md(i, sent) for i in explored))
    code_only = [i for i in items if i["pick"]["source"] == "code"]
    note = []
    if any_claude:
        note.append(f"Written with Claude ({model}): it chose the items and wrote each reason; code checked every "
                    f"quote word for word against the document and wrote the agencies, dates and links.")
    if code_only:
        note.append("Items whose reason starts \"Matched the screen\" were listed by code without a Claude reason.")
    note.append(f"[How this list is made]({HUB})")
    out.append("---\n" + " ".join(note))
    return "\n\n".join(out) + "\n"


def subject(start: dt.date) -> str:
    return f"AI safety in the Federal Register: week of {week_label(start)}"
