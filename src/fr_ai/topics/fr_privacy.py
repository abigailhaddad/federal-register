"""The regex screen for fr-privacy (name and prompts in config/fr-privacy.yaml).

The topic is the Privacy Act of 1974: system of records notices (new, modified, rescinded), computer matching
program notices, agencies' Privacy Act rules and exemptions, and Privacy Act guidance. Nearly all of these carry
"Privacy Act" or "Matching Program" in the title, so the screen reads only the title, abstract and action line; it
does not read the full text, where the Privacy Act is cited in boilerplate (comment and docket privacy statements).

No agency always passes. Routine documents pass but go to the full list only, without a model call
(FULL_LIST_ONLY): Sunshine Act and other meeting notices, and HIPAA documents. So do information collections (some
name a Privacy Act release form in the title) that only extend, revise or reinstate an approved collection; a new
collection goes to Claude (routine_reason, from info_collections.py). Repeats are not collapsed: several agencies give every system of records
notice the same docket number and title, so docket and title don't identify a re-published notice here.
Patterns are case-insensitive.
"""

import re
from datetime import date

FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # The Act itself, by name or citation.
    "privacy_act": [r"\bPrivacy Act\b", r"5 U\.S\.C\.? 552a\b"],
    # System of records notices.
    "systems_of_records": [r"\bsystems? of records\b", r"\bSORNs?\b"],
    # Computer matching programs and agreements.
    "matching": [r"computer matching", r"matching programs?\b", r"matching agreements?\b"],
}

AGENCIES: list[str] = []
RINS: list[str] = []
FULL_TEXT: list[tuple[str, str, int, bool]] = []

# Routine or out-of-scope documents: they pass, but go to the full list only. Matched on the title.
FULL_LIST_ONLY = [r"Sunshine Act", r"\bMeetings?\b", r"\bHIPAA\b"]

# Information collections: renewals of approved ones go to the full list only; new ones go to Claude.
from .info_collections import routine_reason  # noqa: E402,F401


# Some notices don't take effect until the comment period is over ("This proposed action will be effective on the date
# following the end of the comment period unless comments are received"), so nothing is created or changed yet
# (2026-12-07: 2026-24516 went out as HUD "creates" a system). The sentence and the subject have to say so. Most
# notices are in effect on publication and only their routine uses wait: those are not pending.
IN_EFFECT = re.compile(r"\b(?:upon|on)\s+(?:its\s+)?publication\b|\bimmediately\b", re.I)
WAITS = re.compile(r"\b(?:effective|go(?:es)? into effect)\b[^.]*?(?:\bunless\b|\b(?:following|after)\s+(?:the\s+)?"
                   r"(?:end\s+of\s+the\s+)?comment)|\bif no (?:public )?comments?\b[^.]*\beffective\b", re.I)
DONE_VERBS = re.compile(r"\b(?:creates?|created|establishes|established|launches|launched|adopts|adopted|modifies|modified|"
                        r"updates|updated|changes|changed|adds|added|expands|expanded|revises|revised|rescinds|rescinded|"
                        r"renews|renewed|re-establishes|sets up)\b", re.I)


def pending(doc: dict) -> bool:
    """A system of records notice whose DATES say the system or the change itself (not only routine uses) waits."""
    if doc.get("type") != "Notice":
        return False
    dates = " ".join((doc.get("dates") or "").split())
    if IN_EFFECT.search(dates):
        return False
    # "is effective as of October 23, 2026 unless modified", on a notice published October 23: in effect
    published = doc.get("publication_date")
    if published:
        d = date.fromisoformat(published)
        if re.search(rf"\beffective (?:as of|on) {d:%B} {d.day}, {d.year}\b", dates):
            return False
    for s in re.split(r"(?<=\.)\s+", dates):
        m = WAITS.search(s)
        if m and not re.search(r"\broutine uses?\b", s[:m.end()].split(",")[-1] if s.lower().startswith("if no") else
                               re.split(r"effective|go(?:es)? into effect", s)[0], re.I):
            return True
    return False


def why_problems(doc: dict, why: str) -> list[str]:
    if pending(doc) and not re.match(r"\s*Proposes\b", why or ""):
        return ["the notice has not taken effect yet: start the sentence with 'Proposes'"]
    return []


def subject_overstates(doc: dict, subject: str) -> bool:
    return pending(doc) and bool(DONE_VERBS.search(subject or ""))


EXPLORE: dict[str, str] = {
    "personal_information": r"personally identifiable|personal (?:information|data)|\bPII\b",
    "records": r"\brecords\b",
    "data_sharing": r"data[- ]sharing|information sharing|disclos",
    "foia": r"Freedom of Information|\bFOIA\b",
    "privacy": r"\bprivacy\b",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
