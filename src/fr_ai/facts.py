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


def agencies(doc: dict) -> tuple[list[str], str | None]:
    """(issuing agencies as the API names them, their parent department or None). Drops a department when one of
    its components is listed, and drops "Office of the Secretary" when anything else is listed."""
    ags = [a for a in (doc.get("agencies") or []) if isinstance(a, dict) and (a.get("name") or a.get("raw_name"))]
    names = [a.get("name") or a.get("raw_name") for a in ags]
    ids = {a.get("id"): a.get("name") or a.get("raw_name") for a in ags}
    parents = {a.get("parent_id") for a in ags if a.get("parent_id")}
    keep = [a.get("name") or a.get("raw_name") for a in ags if a.get("id") not in parents]
    if len(keep) > 1:
        keep = [n for n in keep if n not in GENERIC] or keep
    if not keep:
        keep = [n for n in (doc.get("agency_names") or []) if n not in GENERIC] or (doc.get("agency_names") or ["(no agency listed)"])
    keep = list(dict.fromkeys(_no_stop(n) for n in keep))
    parent = None
    if len(keep) == 1:
        child = next((a for a in ags if _no_stop(a.get("name") or a.get("raw_name")) == keep[0]), None)
        if child and child.get("parent_id") in ids:
            parent = _no_stop(ids[child["parent_id"]])
    return keep, parent


def _no_stop(name: str) -> str:
    """Some agency names in the Federal Register's data end in a full stop ("Centers for Medicare & Medicaid
    Services."), which then lands mid-sentence; an initial ("U.S.") keeps its own."""
    return name[:-1] if name.endswith(".") and not re.search(r"(^|[\s.])[A-Z]\.$", name) else name


def agency_short(doc: dict) -> str:
    return " and ".join(short(n) for n in agencies(doc)[0])


def agency_long(doc: dict) -> str:
    """For a sentence: "Commerce's Bureau of Industry and Security", "the Federal Communications Commission"."""
    keep, parent = agencies(doc)
    names = [readable(n) for n in keep]
    s = " and ".join(names)
    if parent and parent not in GENERIC:
        return f"{parent_word(parent)}'s {s}"
    the = "the " if names and names[0].split()[0] in ("Bureau", "Office", "Federal", "National", "Administrative",
                                                      "Securities", "Environmental", "Nuclear", "Centers", "General",
                                                      "Cybersecurity", "Animal", "Food", "Transportation",
                                                      "Defense", "Homeland", "Energy", "Commerce") else ""
    return the + s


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
    r"Notice of (?:Public )?Meeting[;:,]?\s*",
]
BOILER_RX = re.compile(r"^(?:" + "|".join(BOILERPLATE) + r")+", re.I)
# A title is shown whole up to this many characters. It was 72 until 2026-11-30, which cut "Notice of Intent To Prepare
# an Environmental Impact Statement…" before the project and "...for aUtistic Teens…" before "and Young Adults".
MAX_LABEL = 150
GENERIC_PART = re.compile(r"^(?:Request for (?:Comments?|Information|Public Comment)|Correction|Corrections?|"
                          r"Extension of (?:the )?Comment Period|Reopening of (?:the )?Comment Period|"
                          r"Notice of (?:Public )?Meetings?|Public Meetings?|Withdrawal|Final Rule|Interim Final Rule|"
                          r"Proposed Rule|Technical Amendments?|Correcting Amendments?|Delay of Effective Date)$", re.I)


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


def comment_deadline(doc: dict) -> tuple[str | None, str | None]:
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
