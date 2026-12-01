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
