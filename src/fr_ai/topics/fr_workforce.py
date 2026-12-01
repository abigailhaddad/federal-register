"""The regex screen for fr-workforce (name and prompts in config/fr-workforce.yaml).

The topic is the federal civilian workforce: rules and notices from OPM, the Merit Systems Protection Board, the
Federal Labor Relations Authority, the Office of Special Counsel and the Federal Service Impasses Panel, which always
pass, plus any agency's document (the President's included) whose title, abstract or action line names a
civil-service subject. The screen does not read the full text.

Routine documents pass but go to the full list only, without a model call: Senior Executive Service performance
review board membership lists (FULL_LIST_ONLY), and Privacy Act notices and matching programs from any agency but OPM
(routine_reason), and information collections that only extend, revise or reinstate an approved collection (OPM's
retirement and benefit forms). OPM's Privacy Act notices cover the workforce's own records and go to Claude, as does a
new collection, such as OPM's Annual Employee Survey (2026-19042) (routine_reason, from info_collections.py).
Patterns are case-insensitive.
"""

import re

from . import info_collections

FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # The civil service and its appointment rules.
    "civil_service": [
        r"civil service", r"Schedule (?:Policy/Career|Policy-Career|F)\b", r"competitive service", r"excepted service",
        r"policy-influencing", r"merit system", r"prohibited personnel practice", r"veterans'? preference",
        r"(?:federal|civilian) (?:employees?|employment|workforce|personnel|hiring)", r"hiring freeze",
        r"Chief Human Capital Officers", r"human capital management",
    ],
    # Probation, removals, layoffs and appeals.
    "removals_layoffs": [
        r"probationary", r"reductions? in force", r"adverse actions?", r"administrative leave", r"deferred resignation",
        r"Personnel Appeals Board", r"suitability and fitness", r"suitability actions?",
    ],
    # Pay, leave, benefits and telework.
    "pay_benefits": [
        r"time-in-grade", r"locality pay", r"General Schedule", r"prevailing rate", r"Federal Wage System",
        r"Federal Employees'? (?:Retirement|Health Benefits|Group Life|Compensation|Dental|Long Term Care)",
        r"Thrift Savings Plan", r"telework", r"Senior Executive Service",
    ],
    # Federal labor relations.
    "labor_relations": [
        r"labor-management relations", r"official time", r"Federal Service Labor-Management", r"collective bargaining.{0,40}federal",
    ],
}

# Agencies whose documents always pass.
AGENCIES = [
    "Personnel Management Office",
    "Merit Systems Protection Board",
    "Federal Labor Relations Authority",
    "Special Counsel Office",
    "Federal Service Impasses Panel",
]

RINS: list[str] = []
FULL_TEXT: list[tuple[str, str, int, bool]] = []

# Routine documents: they pass, but go to the full list only. Matched on the title.
FULL_LIST_ONLY = [r"Performance Review Boards?"]

# Privacy Act notices and matching programs: full list only, except OPM's, which go to Claude. OPM's systems of
# records hold the workforce's own records (OPM/Central-21, the employee survey, 2026-22837); another agency's notice
# that passes the screen (SSA's match of FECA payments, 2026-23591) is about that agency's program. Matched on the title.
PRIVACY_ACT = [r"Privacy Act of 1974", r"Matching Program"]
_PRIVACY_ACT = [re.compile(p, re.I) for p in PRIVACY_ACT]
OPM = "Personnel Management Office"


def routine_reason(doc: dict) -> str | None:
    """The words that make a document routine (full list only), or None. Information collections: renewals of
    approved ones (info_collections.routine_reason); new ones go to Claude. Privacy Act notices and matching programs
    from any agency but OPM. Read by screen.routine() before FULL_LIST_ONLY."""
    r = info_collections.routine_reason(doc)
    if r:
        return r
    if OPM in (doc.get("agency_names") or []):
        return None
    for rx in _PRIVACY_ACT:
        m = rx.search(doc.get("title") or "")
        if m:
            return m.group(0)
    return None


EXPLORE: dict[str, str] = {
    "employee": r"\bemployee",
    "personnel": r"personnel",
    "workforce": r"workforce|staffing",
    "hiring": r"\bhir(?:e|ing)\b|appointment",
    "union": r"\bunion|bargaining",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
