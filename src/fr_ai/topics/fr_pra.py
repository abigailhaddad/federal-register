"""The regex screen for fr-pra (name and prompts in config/fr-pra.yaml).

The topic is the Paperwork Reduction Act, narrowly: brand-new information collections (a form, survey or reporting
requirement an agency asks OMB to approve for the first time), and documents about the Act itself (OMB's rules at
5 CFR part 1320, OIRA guidance, generic clearance policy).

Every information collection notice passes the screen (title, abstract or action line). Then routine_reason() reads
the notice's own words: a notice with a sign that the collection is new ("Type of Request: New", an OMB number like
1545-NEW or "to be assigned", "New Information Collection" in the title, CDC's "--New--" project tag, "a new
information collection") goes to Claude, including bundles where only one of several collections is new. A phrase
in the prose counts only when no type field ("Type of Review", "Current Action") says extension, revision,
reinstatement or renewal: renewals say "new" in passing ("this new collection", "the new collection method"). A notice
that only extends, revises or reinstates an existing collection (an approved OMB control number, "Type of Review:
Extension") goes to the full list only, without a model call, as do rules, final or proposed, unless they are about
the Act itself. A notice with neither kind of sign goes to Claude, which decides.

Each email stands alone: a collection's 30-day notice in a later week is listed again in that week. Within one
week, a collection's two notices (same agency and collection title) are listed once (same_collection, used by
run.build). link_title() gives the collection's own title from the notice text, since most notice titles are
generic ("Submission for OMB Review; Comment Request"); stage() says whether the notice is the opening one or the one
sent to OMB, for the facts line. Patterns are case-insensitive.
"""
import datetime as dt
import re

FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # Information collection notices.
    "information_collection": [
        r"information collections?", r"collection of information", r"data collection", r"submission for (?:OMB|office of management and budget) review",
        r"OMB review", r"OMB control n", r"proposals, submissions,? and approvals", r"generic clearance",
        r"forms? (?:undergoing|submitted)", r"recordkeeping requirements", r"previously approved collection",
        r"existing collection", r"new collection", r"reinstated collection", r"extension of approval",
        r"submission for review", r"paperwork reduction act review",
    ],
    # The Act itself.
    "pra_itself": [
        r"5 CFR (?:part )?1320", r"Paperwork Reduction Act (?:guidance|implementation|regulations?|rules?)\b",
        r"generic clearances? (?:policy|policies|guidance|process)",
        # Not "Office of Information and Regulatory Affairs": every notice sent to OMB names it.
    ],
}

AGENCIES: list[str] = []
RINS: list[str] = []
FULL_TEXT: list[tuple[str, str, int, bool]] = []
FULL_LIST_ONLY: list[str] = []   # routine_reason() decides instead of title patterns

PRA_ITSELF = [re.compile(p, re.I) for p in GROUPS["pra_itself"]]

# Signs that a collection is new.
TYPE_FIELD = re.compile(r"Type of (?:Request|Review|Information Collection(?: Request)?|Submission|Collection)\s*[:.]?\s*([^\n.;]{0,80})", re.I)
NEW_NUMBER = re.compile(r"OMB (?:Control )?(?:No|Number)\.?\s*:?\s*(?:(?:\d{4}|XXXX)-(?:NEW|XXXX|0NEW)\b|(?:To be assigned|TBD|None|Pending|New)\b)", re.I)
NEW_IN_TITLE = re.compile(r"\bnew (?:information |data )?collection\b|new OMB control|\bnew\b[^;:]{0,20}\binformation collection|proposed new survey", re.I)
NEW_PHRASE = re.compile(r"(?:This|The) (?:is a )?(?:proposed )?new (?:information )?collection|request (?:for|of) (?:a )?new (?:OMB control number|information collection|collection)|"
                        r"new information collection request|approval of a new (?:information )?collection|\ba new information collection\b|new generic (?:information )?collection", re.I)
CDC_NEW = re.compile(r"[-—]{1,2}\s*New\s*[-—]{1,2}")
# NSF and the IRS state the type as "Current Action(s): ..." instead of "Type of Review: ...".
CURRENT_ACTION = re.compile(r"Current Actions?\s*:\s*([^\n.;]{0,80})", re.I)
# A type field with one of these words is an existing collection.
RENEWAL_TYPE = re.compile(r"revis|extens|reinstat|renew", re.I)
# Signs that a collection already exists.
EXISTING = re.compile(r"Type of (?:Request|Review|Information Collection(?: Request)?|Submission|Collection)\s*[:.]?\s*(?:Regular(?: submission)?[,;-]*\s*)?(?:Revision|Extension|Reinstatement|Renewal|Extending|Revising|Reinstating)[^\n.;]{0,60}|"
                      r"[-—]{2}\s*(?:Revision|Extension|Reinstatement)\s*[-—]{2}|request(?:ing|s)? (?:a )?(?:\d|three)-year extension|proposed extension[^.\n]{0,40}|"
                      r"reinstatement with change|currently approved (?:information )?collection|previously approved (?:information )?collection|"
                      r"(?:OMB|Control|Clearance)[^\n]{0,40}?\b\d{4}-\s?\d{4}\b|"
                      # ACF's "Office of Management and Budget #: 0970-0114", SBA's "PRA Number: 3245-0188"
                      r"(?:Office of Management and Budget|PRA) (?:#|Number|No\.?)\s*:?\s*\d{4}-\s?\d{4}\b|"
                      # NIH's "0925-0778: Expiration Date 09/30/2026, Revision", "0925-0766--09/30/2026 Revision",
                      # "0925-0698, REVISION"
                      r"\b\d{4}-\d{4}(?::\s*Expiration Date [\d/ ]+|--[\d/]+|,)\s*,?\s*(?:Revision|Extension|Reinstatement)\b", re.I)


def _flat(s: str | None) -> str:
    return " ".join((s or "").split())   # GPO's text wraps lines mid-phrase


def _text(doc: dict) -> str:
    return " ".join(_flat(doc.get(k)) for k in ("title", "abstract", "action", "full_text"))


def types(ft: str) -> list[str]:
    """Every value the notice gives for the collection's type ("Type of Review: Extension of ...", NSF's "Current
    Action: Renewal of ..."). A notice that bundles several collections has one for each."""
    return [m.group(1) for rx in (TYPE_FIELD, CURRENT_ACTION) for m in rx.finditer(ft)]


def is_new(doc: dict) -> bool:
    """A strong sign makes a collection new: the title, a type field that says new, a new OMB number, CDC's --New--
    tag. A phrase in the prose ("a new information collection") counts only when no type field calls the collection
    an extension, revision, reinstatement or renewal. IHS's summary called its reinstatement of 0917-0028 "a new
    information collection" (2026-23468); NSF's renewal of 3145-0254 spoke of "this new collection" (2026-21707)."""
    t, ft = doc.get("title") or "", _flat(doc.get("full_text"))
    if NEW_IN_TITLE.search(t) and not re.search(r"revis|extension|reinstat|renew", t, re.I):
        return True
    ts = types(ft)
    if any(re.search(r"\bnew\b", v, re.I) and not RENEWAL_TYPE.search(v) for v in ts):
        return True
    if NEW_NUMBER.search(ft) or CDC_NEW.search(ft):
        return True
    if any(RENEWAL_TYPE.search(v) for v in ts):
        return False
    return bool(NEW_PHRASE.search(ft) or NEW_PHRASE.search(doc.get("abstract") or ""))


def about_the_act(doc: dict) -> bool:
    s = " ".join(doc.get(k) or "" for k in ("title", "abstract", "action"))
    return any(rx.search(s) for rx in PRA_ITSELF)


def routine_reason(doc: dict) -> str | None:
    """The document's words that make it routine (full list only), or None to send it to Claude."""
    if about_the_act(doc):
        return None
    if doc.get("type") != "Notice":   # a rule's own paperwork section is not a collection notice
        return doc.get("type") or "not a notice"
    if is_new(doc):
        return None
    m = EXISTING.search(_text(doc))
    return " ".join(m.group(0).split()) if m else None


# The collection's own title, from the notice text ("Title:", "Title of Collection:", CDC's "Project--New--").
LABEL = (r"(?:\(\d\)\s*)?(?:Title of (?:the )?(?:Form/)?(?:Information )?Collection(?: Request)?|(?:Information )?Collection Request Title|"
         r"Title and OMB (?:Control )?Number|Title[;,] Associated Form[;,]? and OMB Number|Title)\s*:\s*")
STOP = (r"(?:[.;,]?\s*\(?\s*(?:OMB\b|(?:Agency )?Form (?:Number|No)|Forms?(?: Numbers?)?(?:\(s\))?\s*:|Type of [^:\n]{0,40}:|Abstract\s*:|"
        r"Affected Public|Frequency\s*:|Respondents?\s*:|Number of |Description\s*:|Purpose\s*:|Needs and Uses|\(\d\)|"
        r"Current Actions|Summary of Collection|Estimated |Agency\s*:|ICR Reference|Expiration Date|Background\s*:)|\.\s+\d+\.\s|"
        r"\.\s*\n\s+(?=[A-Z][\w ,'/()-]{2,50}:)|\.\s*\n\s*\n|\n\s*\n|$)")
TITLE_RX = re.compile(r"(?<![A-Za-z])" + LABEL + r"([\s\S]{5,300}?)\s*(?=" + STOP + ")")
CDC_TITLE = re.compile(r"(?:^|\n\s*\n)\s*(?:Proposed Project\s+)?([^\n][\s\S]{4,250}?)\s*(?:\((?:OMB )?(?:Control )?No\.?[^)]*\))?\s*[-—]{1,2}\s*New\s*[-—]{1,2}")


def link_title(doc: dict) -> str | None:
    if doc.get("type") != "Notice":
        return None
    ft = doc.get("full_text") or ""
    for rx in (TITLE_RX, CDC_TITLE):
        m = rx.search(ft)
        if m:
            t = " ".join(m.group(1).split())
            t = re.sub(r"^Proposed Project\s+", "", t)
            t = re.sub(r"[;,]?\s*OMB (?:Control )?(?:No|Number)\.?.*$", "", t)
            t = re.sub(r"\s*[-—]+\s*NEW$", "", t, flags=re.I).strip(" .;,-")
            if len(t) >= 5:
                return t
    return None


def same_collection(doc: dict) -> str | None:
    """Agency and collection title, for listing a collection's two notices once within a week."""
    t = link_title(doc)
    if not t:
        return None
    return "; ".join(sorted(doc.get("agency_names") or [])) + " | " + re.sub(r"\W+", " ", t).lower().strip()


STAGE_OMB = re.compile(r"30-Day|Submission (?:for|to) (?:OMB|the Office of Management and Budget)|Under (?:OMB|Office of Management and Budget) Review|"
                       r"Being Submitted for Review|Undergoing Paperwork Reduction Act Review|Submission for (?:Office of Management and Budget )?Review", re.I)
STAGE_FIRST = re.compile(r"60-Day", re.I)


DATES_DAYS = re.compile(r"DATES?:[^\n]{0,300}?\b(30|60|sixty|thirty)[- ]days?\b", re.I)


def stage(doc: dict) -> str | None:
    """'first_notice' for the agency's opening notice (the Act's 60-day comment period), 'sent_to_omb' for the notice
    that goes with the request to OMB (30 days), or None. Three signs, each used when present: the comment period
    from the API, the title and action line, and the days the DATES section names. Agencies are inconsistent (NOAA
    titled a 60-day notice "Submission to OMB"; DOJ's 60-day notice said "30 days"), so any disagreement gives None."""
    if doc.get("type") != "Notice":
        return None
    votes = set()
    c, p = doc.get("comments_close_on"), doc.get("publication_date")
    if c and p:
        days = (dt.date.fromisoformat(c) - dt.date.fromisoformat(p)).days
        if 50 <= days <= 75:
            votes.add("first_notice")
        elif 25 <= days <= 40:
            votes.add("sent_to_omb")
    s = " ".join(doc.get(k) or "" for k in ("title", "action"))
    if STAGE_OMB.search(s):
        votes.add("sent_to_omb")
    if STAGE_FIRST.search(s):
        votes.add("first_notice")
    m = DATES_DAYS.search(_flat(doc.get("full_text")).replace("DATES:", "\nDATES:"))
    if m:
        votes.add("first_notice" if m.group(1).lower() in ("60", "sixty") else "sent_to_omb")
    return votes.pop() if len(votes) == 1 else None


# A new collection's notice only asks for approval: nothing is created or collected yet (2026-12-07: the email said
# HUD "creates" a clearance it had asked OMB to approve). The sentence and the subject have to say so.
PENDING_START = re.compile(r"^\s*(?:Proposes|Seeks)\b")
DONE_VERBS = re.compile(r"\b(?:creates?|created|establishes|established|launches|launched|adopts|adopted|approves|"
                        r"approved|starts|started|sets up|collects)\b", re.I)


def pending(doc: dict) -> bool:
    return doc.get("type") == "Notice" and not about_the_act(doc)


def why_problems(doc: dict, why: str) -> list[str]:
    if pending(doc) and not PENDING_START.match(why or ""):
        return ["the collection is not approved yet: start the sentence with 'Proposes' or 'Seeks'"]
    return []


def subject_overstates(doc: dict, subject: str) -> bool:
    return pending(doc) and bool(DONE_VERBS.search(subject or ""))


EXPLORE: dict[str, str] = {
    "survey": r"\bsurvey",
    "form": r"\bforms?\b",
    "reporting": r"reporting requirements?|recordkeeping",
    "burden": r"paperwork|burden",
    "omb": r"Office of Management and Budget|\bOMB\b",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
