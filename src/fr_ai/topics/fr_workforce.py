"""The regex screen for fr-workforce (name and prompts in config/fr-workforce.yaml).

The topic is the federal civilian workforce: rules and notices from OPM, the Merit Systems Protection Board, the
Federal Labor Relations Authority, the Office of Special Counsel and the Federal Service Impasses Panel, which always
pass, plus any agency's document (the President's included) whose title, abstract or action line names a
civil-service subject. The screen does not read the full text.

Routine documents pass but go to the full list only, without a model call (FULL_LIST_ONLY): information collections
(OPM's retirement and benefit forms), Privacy Act notices and matching programs, and Senior Executive Service
performance review board membership lists. Patterns are case-insensitive.
"""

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
FULL_LIST_ONLY = [
    r"Information Collection", r"Submission for (?:OMB )?Review", r"Proposals, Submissions, and Approvals",
    r"Privacy Act of 1974", r"Matching Program", r"Performance Review Boards?",
]

GROUP_WORDS = {"civil_service": "the civil service", "removals_layoffs": "removals and layoffs",
               "pay_benefits": "pay and benefits", "labor_relations": "federal labor relations"}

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
