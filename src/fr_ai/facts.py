"""Facts code writes into the email: readable agency names, short link labels, and checked comment deadlines."""
from __future__ import annotations

import datetime as dt
import re

# FederalRegister.gov names agencies inverted ("Industry and Security Bureau"). Readable names for the ones
# this topic meets most, with the short form used in entries. Anything not listed goes through readable().
KNOWN = {
    "Industry and Security Bureau": ("Bureau of Industry and Security", "BIS"),
    "National Institute of Standards and Technology": ("National Institute of Standards and Technology", "NIST"),
    "Cybersecurity and Infrastructure Security Agency": ("Cybersecurity and Infrastructure Security Agency", "CISA"),
    "Federal Communications Commission": ("Federal Communications Commission", "FCC"),
    "National Highway Traffic Safety Administration": ("National Highway Traffic Safety Administration", "NHTSA"),
    "Animal and Plant Health Inspection Service": ("Animal and Plant Health Inspection Service", "APHIS"),
    "Centers for Medicare & Medicaid Services": ("Centers for Medicare & Medicaid Services", "CMS"),
    "Labor Statistics Bureau": ("Bureau of Labor Statistics", "BLS"),
    "Administrative Conference of the United States": ("Administrative Conference of the United States", "ACUS"),
    "Federal Energy Regulatory Commission": ("Federal Energy Regulatory Commission", "FERC"),
    "Securities and Exchange Commission": ("Securities and Exchange Commission", "SEC"),
    "Federal Trade Commission": ("Federal Trade Commission", "FTC"),
    "Federal Aviation Administration": ("Federal Aviation Administration", "FAA"),
    "Transportation Security Administration": ("Transportation Security Administration", "TSA"),
    "National Telecommunications and Information Administration": ("National Telecommunications and Information Administration", "NTIA"),
    "Science and Technology Policy Office": ("Office of Science and Technology Policy", "OSTP"),
    "Management and Budget Office": ("Office of Management and Budget", "OMB"),
    "National Cyber Director Office": ("Office of the National Cyber Director", "ONCD"),
    "Office of the National Cyber Director": ("Office of the National Cyber Director", "ONCD"),
    "Foreign Assets Control Office": ("Office of Foreign Assets Control", "OFAC"),
    "Financial Crimes Enforcement Network": ("Financial Crimes Enforcement Network", "FinCEN"),
    "Personnel Management Office": ("Office of Personnel Management", "OPM"),
    "General Services Administration": ("General Services Administration", "GSA"),
    "National Science Foundation": ("National Science Foundation", "NSF"),
    "National Institutes of Health": ("National Institutes of Health", "NIH"),
    "Centers for Disease Control and Prevention": ("Centers for Disease Control and Prevention", "CDC"),
    "Food and Drug Administration": ("Food and Drug Administration", "FDA"),
    "Environmental Protection Agency": ("Environmental Protection Agency", "EPA"),
    "Nuclear Regulatory Commission": ("Nuclear Regulatory Commission", "NRC"),
    "Executive Office of the President": ("Executive Office of the President", "White House"),
    # legislative branch agencies whose names end in "Office" but don't turn into "Office of ..."
    "Government Accountability Office": ("Government Accountability Office", "GAO"),
    "Government Publishing Office": ("Government Publishing Office", "GPO"),
    "Congressional Budget Office": ("Congressional Budget Office", "CBO"),
    "Defense Department": ("Defense Department", "Defense Department"),
    "Homeland Security Department": ("Homeland Security Department", "DHS"),
    "Health and Human Services Department": ("Health and Human Services Department", "HHS"),
    "Commerce Department": ("Commerce Department", "Commerce"),
    "Energy Department": ("Energy Department", "Energy Department"),
}
GENERIC = {"Office of the Secretary", "Secretary of the Department", "Office of the Assistant Secretary"}


def readable(name: str) -> str:
    """'Labor Statistics Bureau' -> 'Bureau of Labor Statistics'; 'Foo Office' -> 'Office of Foo'."""
    if name in KNOWN:
        return KNOWN[name][0]
    for word in ("Bureau", "Office"):
        if name.endswith(" " + word) and not name.startswith(word):
            return f"{word} of {name[: -len(word) - 1]}"
    return name


def short(name: str) -> str:
    return KNOWN[name][1] if name in KNOWN else readable(name)


def parent_word(name: str) -> str:
    """'Commerce Department' -> 'Commerce' (for "Commerce's Bureau of Industry and Security")."""
    return name[: -len(" Department")] if name.endswith(" Department") else readable(name)


def possessive(name: str) -> str:
    """The parent department as it reads before "'s": its acronym when it has one ("HHS's", "DHS's"), else its name
    without "Department" ("Commerce's")."""
    s = short(name)
    return s if s.isupper() else parent_word(name)


def _components(ags: list[dict]) -> list[dict]:
    """The API's agency list with each raw-name-only entry (no id: FederalRegister.gov doesn't know it as an agency)
    that follows a department given the department as its parent. HHS + "Centers for Medicare & Medicaid
    Services." is HHS's component, not a second agency (2026-23237)."""
    out, dept = [], None
    for a in ags:
        n = a.get("name") or a.get("raw_name")
        if a.get("id") is not None:
            if not a.get("parent_id") and n.endswith(" Department"):
                dept = a.get("id")
            out.append(a)
        elif dept is not None and _no_stop(n) not in GENERIC:
            out.append({**a, "id": f"raw:{n}", "parent_id": dept})
        else:
            out.append(a)
    return out


def agencies(doc: dict) -> tuple[list[str], str | None]:
    """(issuing agencies as the API names them, their parent department or None). Drops a department when one of
    its components is listed (a raw-name-only entry after a department counts as its component), and drops "Office of
    the Secretary" when anything else is listed."""
    ags = _components([a for a in (doc.get("agencies") or []) if isinstance(a, dict) and (a.get("name") or a.get("raw_name"))])
    ids = {a.get("id"): a.get("name") or a.get("raw_name") for a in ags}
    parents = {a.get("parent_id") for a in ags if a.get("parent_id")}
    keep = [a.get("name") or a.get("raw_name") for a in ags if a.get("id") not in parents]
    if len(keep) > 1:
        keep = [n for n in keep if _no_stop(n) not in GENERIC] or keep
    if not keep:
        keep = [n for n in (doc.get("agency_names") or []) if n not in GENERIC] or (doc.get("agency_names") or ["(no agency listed)"])
    keep = list(dict.fromkeys(_no_stop(n) for n in keep))
    parent = None
    if len(keep) == 1:
        child = next((a for a in ags if _no_stop(a.get("name") or a.get("raw_name")) == keep[0]), None)
        if child and child.get("parent_id") is not None and child["parent_id"] in ids:
            parent = _no_stop(ids[child["parent_id"]])
    return keep, parent


def _no_stop(name: str) -> str:
    """Some agency names in the Federal Register's data end in a full stop ("Centers for Medicare & Medicaid
    Services."), which then lands mid-sentence; an initial ("U.S.") keeps its own."""
    return name[:-1] if name.endswith(".") and not re.search(r"(^|[\s.])[A-Z]\.$", name) else name


def agency_short(doc: dict) -> str:
    return " and ".join(short(n) for n in agencies(doc)[0])


# An agency name takes "the" when it starts or ends with one of these words ("the Bureau of ...", "the Social
# Security Administration", "the Health and Human Services Department", "the Executive Office of the President").
INSTITUTION = frozenset("Bureau Office Department Administration Agency Commission Service Services Board Council "
                        "Institute Institutes Foundation Corporation Authority Committee Conference Center Centers "
                        "Survey Corps Guard Network Directorate Command Library Archives Endowment Trust Fund Executive "
                        "Federal National Securities Environmental Nuclear General Cybersecurity Animal Food "
                        "Transportation Defense Homeland Energy Commerce Administrative".split())


def article(name: str) -> str:
    words = name.split()
    return "the " if words and (words[0] in INSTITUTION or words[-1] in INSTITUTION) else ""


def agency_long(doc: dict) -> str:
    """For a sentence: "Commerce's Bureau of Industry and Security", "HHS's Centers for Medicare & Medicaid
    Services", "the Federal Communications Commission", "the Health and Human Services Department"."""
    keep, parent = agencies(doc)
    names = [readable(n) for n in keep]
    if parent and parent not in GENERIC:
        return f"{possessive(parent)}'s {' and '.join(names)}"
    return " and ".join(article(n) + n for n in names)


# The Federal Register's agency list still names the Defense Department (agency 103, "DEPARTMENT OF DEFENSE"), while
# recent documents call it the Department of War. Claude's sentences use the agency list's name, as the
# facts line does.
API_NAMES = {"Department of War": "Department of Defense", "War Department": "Defense Department",
             "DoW": "DoD"}
API_NAMES_RX = re.compile(r"\b(" + "|".join(map(re.escape, API_NAMES)) + r")\b")


def api_names(s: str) -> str:
    return API_NAMES_RX.sub(lambda m: API_NAMES[m.group(1)], s or "")


# ---------- short link labels ----------

BOILERPLATE = [
    r"Agency Information Collection Activities?[;:,]?\s*",
    r"(?:Notice of )?(?:Proposed )?(?:Information Collection(?: Activities| Activity)?|Collection of Information)"
    r"(?: Being Reviewed by [^;:]+)?[;:,]\s*",
    r"Notice of Request for (?:Approval of a New|Extension of (?:a )?(?:Currently )?Approved|Revision of a Currently Approved) Information Collection[;:,]?\s*",
    r"Notice of (?:Intent to )?Request (?:for )?(?:Approval|Extension|Revision)[^;:]*[;:]\s*",
    r"(?:Proposed |Revision of |Extension of |Reinstatement (?:With|Without) Revision of )?Agency Information Collection Activity Under OMB Review[;:,]?\s*",
    r"Submission (?:to the Office of Management and Budget \(OMB\) )?for (?:OMB )?Review(?: and Approval)?[;:,]?\s*",
    r"Comment Request[;:,]?\s*",
    r"Proposed (?:Extension|Collection)[;:,]?\s*",
    r"Sunshine Act(?: Meetings?)?[;:,]?\s*",
    r"Federal Motor Vehicle Safety Standards[;:,]?\s*",
    r"Self-Regulatory Organizations[;:,]?\s*",
    r"Notice of (?:Public )?Meeting(?:[;:,]\s*|$)",   # not "Meetings of the Maryland…" (left "s of the Maryland…")
]
BOILER_RX = re.compile(r"^(?:" + "|".join(BOILERPLATE) + r")+", re.I)
# A title is shown whole up to this many characters. It was 72 until 2026-11-30, which cut "Notice of Intent To Prepare
# an Environmental Impact Statement…" before the project and "...for aUtistic Teens…" before "and Young Adults".
MAX_LABEL = 150
GENERIC_PART = re.compile(r"^(?:Request for (?:Comments?|Information|Public Comment)|Correction|Corrections?|"
                          r"Extension of (?:the )?Comment Period|Reopening of (?:the )?Comment Period|"
                          r"Notice of (?:Public )?Meetings?|Public Meetings?|Withdrawal|Final Rule|Interim Final Rule|"
                          r"Proposed Rule|Technical Amendments?|Correcting Amendments?|Delay of Effective Date|"
                          r"(?:Agency )?Information Collection (?:Activities|Extension|Revision)|Comment Request|"
                          r"Submission (?:for|to) (?:OMB|(?:the )?Office of Management and Budget)(?: \(OMB\))?"
                          r"(?: for)? Review(?: and Approval)?|Agency Information Collection Extension)$", re.I)


def generic_title(doc: dict) -> bool:
    """Nothing in the title says what the document is about: every part of it is boilerplate."""
    t = " ".join((doc.get("title") or "").split())
    rest = BOILER_RX.sub("", t).strip(" ;:,")
    return all(GENERIC_PART.match(p.strip(" .,:")) for p in re.split(r";\s+", rest or t) if p.strip())


# Where a title too long to show whole is cut, in order of preference (the part before reads as a whole title)
STRONG_BREAKS = ("; ", ": ", " — ", " – ", " - ", ", also known as ", "-Notice ")
WEAK_BREAKS = (" (", ", ")
MIN_KEPT = 0.5          # a break is used only when what precedes it is at least half the limit
# A cut never ends on one of these: "...Infrastructure for…" promises a word the reader never gets.
FUNCTION_WORDS = frozenset("a an and as at by during for from in into of on or over the to under via with also "
                           "including between among against about".split())
OPENERS = {"(": ")", "“": "”", "[": "]"}
# "Notice of Intent To Prepare an Environmental Impact Statement for the Proposed Western Gateway Pipeline Project in
# Cochise, Graham, ... Counties in Texas": the project is named after "for"; the places it runs through come after " in "
EIS_FOR = re.compile(r"Environmental (?:Impact Statements?|Assessments?)\b.*?\bfor\b", re.I)


def _clean_end(head: str) -> str:
    """head with no unclosed parenthesis or quote, no trailing punctuation and no trailing function word."""
    while True:
        before = head
        for o, c in OPENERS.items():
            if head.count(o) > head.count(c):
                head = head[:head.rfind(o)]
        if head.count('"') % 2:
            head = head[:head.rfind('"')]
        head = head.rstrip(" ,;:—–-")
        words = head.split(" ")
        if len(words) > 1 and words[-1].lower().strip(",;:.") in FUNCTION_WORDS:
            head = " ".join(words[:-1])
        if head == before:
            return head


def cut(s: str, n: int = MAX_LABEL) -> str:
    """s whole when it is at most n characters; else at most n characters ending in "…": for an environmental review,
    the title up to the places after the project's name; else at a natural break ("; ", ": ", ", also known as",
    "-Notice", then ", " or " (") that keeps at least half the limit; else before the last function word that keeps
    half; else at a word. Never ending on a function word, an unclosed parenthesis or quote, or punctuation."""
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    room = n - 1                                     # the "…"
    m = EIS_FOR.search(s)
    if m:
        p = s.find(" in ", m.end())
        if n * MIN_KEPT <= p <= room:
            return _clean_end(s[:p]) + "…"
    for breaks in (STRONG_BREAKS, WEAK_BREAKS):
        at = [x.start() for b in breaks for x in re.finditer(re.escape(b), s) if n * MIN_KEPT <= x.start() <= room]
        if at:
            head = _clean_end(s[:max(at)])
            if len(head) >= n * MIN_KEPT:
                return head + "…"
    head = s[:room] if s[room] == " " or " " not in s[:room] else s[:room + 1].rsplit(" ", 1)[0]
    words = head.split(" ")
    last = max((i for i, w in enumerate(words) if i and w.lower().strip(",;:.") in FUNCTION_WORDS), default=0)
    if last and len(" ".join(words[:last])) >= n * MIN_KEPT:
        head = " ".join(words[:last])
    head = _clean_end(head)
    return (head or s[:room]) + "…"


def label(doc: dict) -> str:
    """The title as shown: without boilerplate prefixes and generic parts ("; Request for Comments"), whole up to
    MAX_LABEL characters, else cut (cut())."""
    t = " ".join((doc.get("title") or "").split())
    t2 = BOILER_RX.sub("", t).strip(" ;:,") or t
    parts = [p.strip() for p in re.split(r";\s+", t2) if p.strip()]
    real = [p for p in parts if not GENERIC_PART.match(p.strip(" .,:"))] or parts
    return cut("; ".join(real))


# ---------- comment deadlines ----------

MONTHS = ("January February March April May June July August September October November December").split()
DATE_RX = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?\s*(?:-{5,}\s*)?(\d{4})")


# What a comment deadline's DATES text says near the date: the API's comments_close_on is also set for dates that
# aren't one (2026-24107: "Applications ... may be submitted beginning November 30, 2026").
COMMENT_RX = re.compile(r"\bcomment|\brespons|\brespond|\binput\b|\bfeedback\b|\bviews\b|\bobjections?\b|"
                        r"\bsuggestions?\b|\binterventions?\b|\bprotests?\b|\bstatements?\b|\brecommendations?\b",
                        re.I)
OPENS_RX = re.compile(r"\b(?:beginning|begins?|starting|starts?|opens?|after|no earlier than|as of|from)\s*(?:on\s*)?$",
                      re.I)
DAY_RX = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})\b")
DAYS_RX = re.compile(r"\b(?:\d+|ten|fifteen|twenty|thirty|forty|forty-five|sixty|ninety)[- ](?:calendar |business )?days?\b",
                     re.I)
# A full stop that ends a sentence, not one in "p.m.", "a.m.", "U.S." or "No."
SENTENCE_END = re.compile(r"(?<!\bp\.m)(?<!\ba\.m)(?<!\bU\.S)(?<!\bNo)\.\s+(?=[A-Z])")


def dates_text(doc: dict) -> str:
    """The document's DATES section from its full text (up to ADDRESSES or FOR FURTHER INFORMATION), else the
    API's dates line, which FederalRegister.gov sometimes cuts off mid-sentence."""
    text = doc.get("full_text") or ""
    m = re.search(r"\bDATES?:", text)
    if m:
        sec = text[m.end(): m.end() + 2500]
        stop = re.search(r"\bADDRESSES?:|FOR FURTHER INFORMATION", sec)
        return " ".join((sec[: stop.start()] if stop else sec).split())
    return " ".join((doc.get("dates") or "").split())


def _clause(text: str, at: int, end: int) -> str:
    """The sentence around text[at:end]."""
    starts = [x.end() for x in SENTENCE_END.finditer(text, 0, at)]
    stop = SENTENCE_END.search(text, end)
    return text[starts[-1] if starts else 0: stop.start() if stop else len(text)]


def deadline_supported(doc: dict, date: str) -> bool | None:
    """Whether the DATES text gives `date` as a deadline for comments or responses: a sentence that names the date
    (month and day) or a number of days, says comments/responses/input..., and doesn't open on that date
    ("beginning November 30"). None when there is nothing to check against: no DATES text, or only the API's dates
    line and it doesn't name the date."""
    text = dates_text(doc)
    if not text:
        return None
    d = dt.date.fromisoformat(date)
    found = False
    for m in DAY_RX.finditer(text):
        if (MONTHS.index(m.group(1)) + 1, int(m.group(2))) != (d.month, d.day):
            continue
        found = True
        if OPENS_RX.search(text[max(0, m.start() - 40): m.start()]):
            continue
        if COMMENT_RX.search(_clause(text, m.start(), m.end())):
            return True
    if found:
        return False
    if any(COMMENT_RX.search(_clause(text, m.start(), m.end())) for m in DAYS_RX.finditer(text)):
        return True
    # The API's dates line alone may be cut before the comment sentence (2026-23529's stops after the effective date):
    # without the document's own DATES section, a date it doesn't name can't be ruled out.
    return False if re.search(r"\bDATES?:", doc.get("full_text") or "") else None


def comment_deadline(doc: dict) -> tuple[str | None, str | None]:
    """(deadline ISO date or None, note for the log or None): _api_deadline(), shown only when the document's DATES
    text supports it as a deadline for comments or responses (deadline_supported); a document without DATES text
    keeps the API's date."""
    c, note = _api_deadline(doc)
    if c and deadline_supported(doc, c) is False:
        return None, (f"comments_close_on {c} is not given as a comment or response deadline in the document's "
                      f"DATES text; deadline left out")
    if not doc.get("comments_close_on"):
        return deadline_from_dates(doc)
    return c, note


# Words just before a date that make it a deadline ("received on or before December 21, 2026"; "until midnight on");
# not "will go into effect without further notice on October 13, 2026, unless ... comments" (2026-20827)
DEADLINE_RX = re.compile(r"\b(?:by|before|no later than|not later than|until|due|deadline|close[sd]?|received|"
                         r"submitted|on or before)\b", re.I)


# For a deadline taken from the DATES text, comments themselves: not objections, protests or hearing requests, which
# pesticide tolerance rules and land notices give dates for and the email would mislabel "comments due".
ASKS_COMMENT_RX = re.compile(r"\bcomment|\brespons|\binput\b|\bfeedback\b|\bviews\b|\bstatements?\b", re.I)


def deadline_from_dates(doc: dict) -> tuple[str | None, str | None]:
    """When the API has no comments_close_on: the date (month, day and year) of a DATES sentence that passes the
    deadline_supported() test, says by/before/due..., doesn't open on the date, and falls on or after publication
    (2026-23620: "Comments must be received on or before December 21, 2026", API field empty). Only when the DATES
    text gives exactly one such date; two (comments and reply comments, say) are left out. The by/before/due words must
    come right before the date."""
    text, p = dates_text(doc), doc.get("publication_date") or ""
    if not text or not re.search(r"\bDATES?:", doc.get("full_text") or ""):
        return None, None
    found, used = set(), {}
    for m in DATE_RX.finditer(text):
        try:
            d = dt.date(int(m.group(3)), MONTHS.index(m.group(1)) + 1, int(m.group(2))).isoformat()
        except ValueError:
            continue
        clause = _clause(text, m.start(), m.end())
        before = text[max(0, m.start() - 45): m.start()]
        if d >= p and ASKS_COMMENT_RX.search(clause) and DEADLINE_RX.search(before) and not OPENS_RX.search(before):
            found.add(d)
            used[d] = clause
    if len(found) == 1:
        d = found.pop()
        return d, f"no comments_close_on in the API; used {d} from the document's DATES section"
    if found:
        return None, f"no comments_close_on in the API; DATES gives several deadlines ({', '.join(sorted(found))}); left out"
    return None, None


# "comments ... within 60 days from the date of this publication": no date to show, so the days are shown as said
# (2026-12-07: 2026-24439 and 2026-24414 went out with no deadline). No date is computed: the day it lands on can be a
# weekend or holiday.
WITHIN_RX = re.compile(r"\bwithin\s+(\d{2}|thirty|sixty)\s+(?:calendar\s+)?days\s+(?:of|from|after)\s+"
                       r"(?:the\s+)?(?:date\s+(?:of\s+)?(?:this|its|the)\b[^.]{0,60}?publi|publication)", re.I)


def comment_days(doc: dict) -> int | None:
    """Days after publication that comments are due, when the document says it only that way: exactly one such number,
    in a sentence about comments. None when there is a date (comment_deadline) or the document is a final rule."""
    if doc.get("type") not in ("Notice", "Proposed Rule") or comment_deadline(doc)[0] or doc.get("comments_close_on"):
        return None
    text = " ".join((doc.get("full_text") or "").split())
    found = set()
    for m in WITHIN_RX.finditer(text):
        if re.search(r"\bcomments?\b", _clause(text, m.start(), m.end()), re.I):
            n = m.group(1).lower()
            found.add({"thirty": 30, "sixty": 60}.get(n) or int(n))
    return found.pop() if len(found) == 1 else None


def _api_deadline(doc: dict) -> tuple[str | None, str | None]:
    """(deadline ISO date or None, note for the log or None).

    The API's comments_close_on, unless it falls before publication, which can't be right: FederalRegister.gov
    misreads the year when GPO's text breaks the date across a page (2026-23539: the document says January 19,
    2027; the API says 2026-01-19). Then the date is taken from the document's DATES section, accepted only if
    its month and day match the API's and it falls after publication; otherwise no deadline is shown."""
    c, p = doc.get("comments_close_on"), doc.get("publication_date")
    if not c:
        return None, None
    if not p or c >= p:
        return c, None
    api = dt.date.fromisoformat(c)
    text = doc.get("full_text") or ""
    m = re.search(r"\bDATES?:", text)
    if m:
        sec = text[m.end(): m.end() + 2500]
        stop = re.search(r"\bADDRESSES?:|FOR FURTHER INFORMATION", sec)
        sec = sec[: stop.start()] if stop else sec
        for mm in DATE_RX.finditer(sec):
            try:
                d = dt.date(int(mm.group(3)), MONTHS.index(mm.group(1)) + 1, int(mm.group(2)))
            except ValueError:
                continue
            if (d.month, d.day) == (api.month, api.day) and d.isoformat() >= p:
                return d.isoformat(), (f"comments_close_on {c} is before publication {p}; used {d.isoformat()} "
                                       f"from the document's DATES section")
    return None, f"comments_close_on {c} is before publication {p}; no matching date in the document; deadline left out"
