"""The regex screen for fr-nuclear (name and prompts in config/fr-nuclear.yaml).

The topic is civilian nuclear energy: the Nuclear Regulatory Commission, DOE's Office of Nuclear Energy, and any
agency's document whose title, abstract or action line is about reactors, nuclear fuel, enrichment, spent fuel or
fusion energy. The screen does not read the full text.

Routine documents pass but go to the full list only, without a model call (FULL_LIST_ONLY): NRC's biweekly notices
of license amendments, information collections, Sunshine Act and other meeting notices, performance review boards,
Privacy Act notices, and anything about nuclear weapons. NRC re-publishes some application notices every week for
several weeks; a document with the same docket, type and title as one published in the REPEAT_LOOKBACK_DAYS before
it (or earlier the same week) goes to the full list too (run.mark_repeats). Patterns are case-insensitive.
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
    r"Biweekly Notice", r"No Significant Hazards Consideration", r"Information Collection", r"Sunshine Act",
    r"\bMeetings?\b", r"Performance Review Board", r"Advisory Committee on the Medical Uses", r"Privacy Act",
    r"Submission for OMB Review", r"nuclear weapons?", r"\bSentinel\b", r"\bICBM\b", r"Stockpile",
]

# Days back to look for an earlier document with the same docket, type and title (a re-published notice).
REPEAT_LOOKBACK_DAYS = 42

GROUP_WORDS = {"reactors": "reactors and nuclear power", "fuel_cycle": "the nuclear fuel cycle", "fusion": "fusion energy"}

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
