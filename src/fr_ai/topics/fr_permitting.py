"""The regex screen for fr-permitting (name and prompts in config/fr-permitting.yaml).

The topic is how federal environmental review and permitting work: agency NEPA implementing procedures, CEQ actions,
categorical exclusions adopted by rule, FAST-41 and the Permitting Council, NEPA assignment to states, objection
rules, and the notices of intent, records of decision and terminations for programmatic or major environmental
impact statements. The screen reads the title, abstract and action line (FIELDS), and the full text only for the wording
of a presidential exemption (FULL_TEXT): almost every rule has a boilerplate paragraph saying it is categorically
excluded under NEPA, and that never counts.

Routine project notices (environmental assessments, scoping periods, schedules, EPA's weekly list of EIS filings,
FHWA's limitation-on-claims notices) pass the screen but go to the full list only, without a model call
(FULL_LIST_ONLY). Environmental impact statements for single projects go to Claude, which decides whether the
project is major. Patterns are Python regular expressions, matched case-insensitively.
"""

FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # NEPA itself, agency implementing procedures, categorical exclusions, CEQ.
    "nepa_procedures": [
        r"National Environmental Policy Act", r"\bNEPA\b", r"implementing procedures", r"categorical(?:ly)? exclu",
        r"Council on Environmental Quality", r"environmental review (?:procedures|process|polic|regulations|requirements)",
    ],
    # FAST-41, the Permitting Council, NEPA assignment to states, objection and pre-decisional review rules,
    # land-use planning.
    "permitting_process": [
        r"FAST-41", r"Permitting Council", r"Permitting Improvement", r"permitting (?:reform|process|efficienc|timeline|dashboard)",
        r"Surface Transportation Project Delivery", r"Memorandum of Understanding.{0,80}(?:Environmental|NEPA)",
        r"objection (?:process|procedures|regulations)", r"pre-?decisional administrative review",
        # Land-use planning rules (BLM's FLPMA planning rule of Nov 10, 2026 says only "land use plans").
        r"land use plan", r"resource management plan",
    ],
    # Environmental impact statements and their milestones (programmatic ones especially).
    "eis": [
        r"programmatic environmental impact statement", r"\bPEIS\b", r"environmental impact statements?",
        r"record of decision", r"environmental assessments?", r"finding of no significant impact",
        r"scoping (?:period|comment|meeting|session)", r"limitation on claims",
    ],
}

# Agencies whose documents always pass: their whole remit is the topic.
AGENCIES = [
    "Council on Environmental Quality",
    "Federal Permitting Improvement Steering Council",
]

RINS: list[str] = []

# The full text is read for one thing only: the wording of a presidential exemption from an environmental law
# ("paramount interest of the United States", as in the Nov 10, 2026 wildfire determination under 33 U.S.C. 1323,
# which has no abstract and no permitting word in its title). NEPA and categorical-exclusion wording is left out on
# purpose: that boilerplate is in nearly every rule. Each entry: (name, pattern, minimum count, case-sensitive?)
FULL_TEXT: list[tuple[str, str, int, bool]] = [
    ("presidential exemption", r"paramount\s+interest\s+of\s+the\s+United\s+States", 1, False),   # GPO text wraps lines
]

# Routine project notices: they pass, but go to the full list only, without a model call. Matched on the title.
# A programmatic environmental impact statement is never routine (the first pattern's lookahead); the matched words
# shown in the full list are the pattern's group.
FULL_LIST_ONLY = [
    r"^(?!.*(?:programmatic environmental|\bPEIS\b)).*?(Environmental Assessment|Finding of No Significant Impact|"
    r"Notice of Scoping|Scoping (?:Period|Comment Sessions|Meetings?))",
    r"Notice of (?:Revised )?Schedule for (?:the Preparation of an )?Environmental",
    r"Onsite Environmental Review|Environmental Site Review",
    r"^Environmental Impact Statements; Notice of Availability",
    r"Final Federal Agency Actions? on",
]

GROUP_WORDS = {"nepa_procedures": "NEPA procedures", "permitting_process": "the permitting process",
               "eis": "environmental impact statements"}

# Exploration (explore.py): looser terms, sampled only when the model runs, to find what the screen misses.
EXPLORE: dict[str, str] = {
    "environmental": r"environmental",
    "permit": r"\bpermit",
    "review": r"\breview",
    "infrastructure": r"infrastructure|pipeline|transmission|highway|broadband",
    "land use": r"land use|resource management plan|right-of-way",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
