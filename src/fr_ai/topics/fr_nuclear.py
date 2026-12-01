"""The regex screen for fr-nuclear (name and prompts in config/fr-nuclear.yaml).

The topic is civilian nuclear energy: the Nuclear Regulatory Commission, DOE's Office of Nuclear Energy, and any
agency's document whose title, abstract or action line is about reactors, nuclear fuel, enrichment, spent fuel or
fusion energy. The screen does not read the full text.

Routine documents pass but go to the full list only, without a model call (FULL_LIST_ONLY): NRC's biweekly notices
of license amendments, performance review boards, and anything about nuclear weapons. So do Sunshine Act and other
meeting notices and Privacy Act notices, but only nuclear ones (routine_reason: from a nuclear agency, a title that
names a nuclear subject, or a DOE notice whose abstract does); another agency's goes to Claude. So do information
collections that only extend, revise or reinstate an approved collection; a new collection (NRC's collection for its Sunset Rule, 2026-20354) goes to Claude (routine_reason, from
info_collections.py). A notice with the same docket, type and title
as one earlier the same week goes to the full list too (run.mark_repeats); one re-published in a later week is
listed again, since each email stands alone. Patterns are case-insensitive.
"""

import re

from . import info_collections

FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # Reactors and nuclear power in any agency's document. Not "Atomic Energy Act": in DOE abstracts it is mostly
    # security rules (a site's 229 boundary), and NRC documents pass on the agency anyway.
    "reactors": [
        r"\bnuclear\b", r"\breactors?\b", r"small modular", r"microreactor",
    ],
    # Fuel cycle: uranium, enrichment, HALEU, fuel fabrication, reprocessing, spent fuel and waste.
    "fuel_cycle": [
        r"\buranium", r"\benrichment (?:facility|plant)", r"high-assay low-enriched", r"\bHALEU\b",
        r"fuel fabrication", r"reprocessing", r"spent (?:nuclear )?fuel", r"radioactive waste", r"\bISFSI\b",
    ],
    # Fusion energy (not "fusion" alone: transfusion, the Ford Fusion).
    "fusion": [r"fusion (?:energy|power|machines?|systems?|facilit)"],
}

# Agencies whose documents always pass.
AGENCIES = [
    "Nuclear Regulatory Commission",
    "Nuclear Energy Office",
    "Nuclear Waste Technical Review Board",
]

RINS: list[str] = []
FULL_TEXT: list[tuple[str, str, int, bool]] = []

# Routine or out-of-scope documents: they pass, but go to the full list only. Matched on the title.
FULL_LIST_ONLY = [
    r"Biweekly Notice", r"No Significant Hazards Consideration", r"Performance Review Board",
    r"Advisory Committee on the Medical Uses", r"nuclear weapons?", r"\bSentinel\b", r"\bICBM\b", r"Stockpile",
]

# Meeting and Privacy Act notices: full list only when they are nuclear themselves (nuclear_itself), such as NRC's
# ACRS meetings (2026-23013), the FERC-NRC joint meeting (2026-21434), NRC's systems of records (2026-20438) and DOE's
# Office of Nuclear Incident Response system (2026-05690). Any other agency's meeting or Privacy Act notice that passes
# the screen on a word in its abstract goes to Claude, which decides. Matched on the title.
NUCLEAR_ONLY = [r"Sunshine Act", r"\bMeetings?\b", r"Privacy Act"]
_NUCLEAR_ONLY = [re.compile(p, re.I) for p in NUCLEAR_ONLY]
_GROUPS = [re.compile(p, re.I) for ps in GROUPS.values() for p in ps]


def _names(text: str | None) -> bool:
    return any(rx.search(" ".join((text or "").split())) for rx in _GROUPS)


def nuclear_itself(doc: dict) -> bool:
    """From NRC, DOE's Office of Nuclear Energy or the Nuclear Waste Technical Review Board; or a title that names
    reactors, the fuel cycle or fusion; or a DOE notice whose abstract or action line does (DOE's nuclear offices
    publish as the Energy Department: the Defense Production Act meetings on nuclear fuel, 2026-03687)."""
    ags = set(doc.get("agency_names") or [])
    if ags & set(AGENCIES) or _names(doc.get("title")):
        return True
    return "Energy Department" in ags and (_names(doc.get("abstract")) or _names(doc.get("action")))


def routine_reason(doc: dict) -> str | None:
    """The words that make a document routine (full list only), or None. Information collections: renewals of
    approved ones (info_collections.routine_reason); new ones go to Claude. Meeting and Privacy Act notices that are
    nuclear themselves. Read by screen.routine() before FULL_LIST_ONLY."""
    r = info_collections.routine_reason(doc)
    if r:
        return r
    for rx in _NUCLEAR_ONLY:
        m = rx.search(doc.get("title") or "")
        if m and nuclear_itself(doc):
            return m.group(0)
    return None

# Show a notice re-published within the same week once (same docket, type and title). Earlier weeks never count.
SAME_WEEK_REPEATS = True


EXPLORE: dict[str, str] = {
    "radiation": r"radiat|radiolog|radioactiv",
    "isotope": r"isotope",
    "energy": r"\benergy\b",
    "license": r"\blicens",
    "decommissioning": r"decommission",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
