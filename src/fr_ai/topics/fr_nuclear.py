"""The regex screen for fr-nuclear (name and prompts in config/fr-nuclear.yaml).

The topic is civilian nuclear energy: the Nuclear Regulatory Commission, DOE's Office of Nuclear Energy, and any
agency's document whose title, abstract or action line is about reactors, nuclear fuel, enrichment, spent fuel or
fusion energy. The screen does not read the full text.

Routine documents pass but go to the full list only, without a model call (FULL_LIST_ONLY): NRC's biweekly notices
of license amendments, Sunshine Act and other meeting notices, performance review boards, Privacy Act notices, and
anything about nuclear weapons. So do information collections that only extend, revise or reinstate an approved
collection; a new collection (NRC's collection for its Sunset Rule, 2026-20354) goes to Claude (routine_reason, from
info_collections.py). A notice with the same docket, type and title
as one earlier the same week goes to the full list too (run.mark_repeats); one re-published in a later week is
listed again, since each email stands alone. Patterns are case-insensitive.
"""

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
    r"Biweekly Notice", r"No Significant Hazards Consideration", r"Sunshine Act",
    r"\bMeetings?\b", r"Performance Review Board", r"Advisory Committee on the Medical Uses", r"Privacy Act",
    r"nuclear weapons?", r"\bSentinel\b", r"\bICBM\b", r"Stockpile",
]

# Information collections: renewals of approved ones go to the full list only; new ones go to Claude.
from .info_collections import routine_reason  # noqa: E402,F401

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
