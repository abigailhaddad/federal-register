"""The regex screen for fr-transparency (name and prompts in config/fr-transparency.yaml).

The topic is government transparency and ethics: FOIA and other rules on public access to agency records, open
government and government data, federal records management (including NARA's notices of agencies' proposed records
schedules), classification and declassification, whistleblower protections, inspectors general, executive branch
ethics (OGE, financial disclosure, conflicts of interest, gifts, the Hatch Act, agencies' supplemental ethics rules),
lobbying and foreign agents registration, and campaign finance (the FEC). Documents from the Office of Government
Ethics, the FEC, the National Archives, the Civil Rights Cold Case Records Review Board, CIGIE and the Office of
Special Counsel always pass; any other agency's document passes when its title, abstract or action line names one of
these subjects. The screen does not read the full text.

Routine or out-of-scope documents pass but go to the full list only, without a model call (FULL_LIST_ONLY):
information collections, Sunshine Act meeting notices, Senior Executive Service performance review board lists,
self-regulatory organization filings, and Privacy Act system of records and matching program notices (those are
fr-privacy's; a FOIA and Privacy Act rule still goes to Claude). So do technical changes whose title or abstract says
so (routine_reason: a change of address, nomenclature, "no substantive changes"). Patterns are case-insensitive.
"""
import re


FIELDS = ["title", "abstract", "action"]

GROUPS: dict[str, list[str]] = {
    # FOIA and agencies' other rules on public access to their records.
    "foia": [
        r"Freedom of Information", r"\bFOIA\b", r"5 U\.S\.C\.? 552(?!a)\b", r"public access to (?:agency )?(?:information|records)",
        r"availability of (?:agency )?(?:records|information) to the public", r"\brecords? requests?\b", r"requested records",
    ],
    # Open government, government data and the Sunshine and advisory committee laws themselves.
    "open_government": [
        r"open government", r"OPEN Government Data", r"Evidence-Based Policymaking", r"\bEvidence Act\b",
        r"Government in the Sunshine", r"Federal Advisory Committee (?:Act )?(?:Management|regulations?)",
        r"comprehensive data inventor", r"\bdata\.gov\b",
    ],
    # Federal records: management, schedules and disposal, presidential records.
    "records": [
        r"records schedules?", r"General Records Schedule", r"records management", r"records disposition",
        r"disposal of (?:federal |agency )?records", r"Federal Records Act", r"Presidential Records", r"federal records",
    ],
    # Classification, declassification and controlled unclassified information; records release reviews.
    "classification": [
        r"declassif", r"classified national security information", r"security classification", r"classified information",
        r"controlled unclassified information", r"Information Security Oversight Office", r"Records Review Board",
        r"records release", r"Historical Diplomatic Documentation", r"Foreign Relations of the United States",
        r"Public Interest Declassification",
    ],
    "whistleblowers": [r"whistle-?blow"],
    "inspectors_general": [r"inspectors? general", r"Integrity and Efficiency"],
    # Executive branch ethics.
    "ethics": [
        r"Government Ethics", r"\bethics\b", r"standards of (?:ethical )?conduct", r"financial disclosure",
        r"conflicts? of interest", r"post-employment", r"revolving door", r"\brecusal", r"impartiality",
        r"gifts? from outside sources", r"acceptance of (?:gifts|travel|payments)", r"\bemoluments?\b", r"Hatch Act",
        r"political activit(?:y|ies)", r"outside (?:employment|activities)", r"OGE Form",
    ],
    "lobbying": [
        r"\blobby", r"Foreign Agents Registration", r"\bFARA\b", r"foreign principals?",
    ],
    "campaign_finance": [
        r"Federal Election Campaign", r"campaign finance", r"political contributions?", r"pay[- ]to[- ]play",
        r"contribution limits?", r"independent expenditures?", r"electioneering communications?", r"political committees?",
        r"52 U\.?S\.?C\.? 30\d{3}",
    ],
}

# Agencies whose documents always pass.
AGENCIES = [
    "Government Ethics Office",
    "Federal Election Commission",
    "National Archives and Records Administration",
    "Civil Rights Cold Case Records Review Board",
    "Council of the Inspectors General on Integrity and Efficiency",
    "Special Counsel Office",
]

RINS: list[str] = []
# Second pass, over the full text: a rule (final or proposed) that amends a CFR part on FOIA, public records, employee
# ethics, whistleblowers or the Sunshine Act, found by the part's heading in the amendatory text ("PART 203--FREEDOM
# OF INFORMATION ACT: POLICIES AND PROCEDURES"). The Copyright Office's Nov 2026 fee rule rewrote its FOIA fees this
# way without saying so in the title or abstract. Headings are capitals in GPO's text and wrap across lines. Each
# entry is named by its heading words, so the model's excerpt (classify.excerpt) quotes the passages that use them.
# Each entry: (name, pattern, minimum count, case-sensitive?)
PART_HEADINGS = [
    "FREEDOM OF INFORMATION", "PUBLIC ACCESS TO INFORMATION", "AVAILABILITY OF INFORMATION", "AVAILABILITY OF RECORDS",
    "DISCLOSURE OF RECORDS", "PUBLIC RECORDS", "STANDARDS OF CONDUCT", "STANDARDS OF ETHICAL CONDUCT",
    "EMPLOYEE RESPONSIBILITIES", "FINANCIAL DISCLOSURE", "WHISTLEBLOWER", "GOVERNMENT IN THE SUNSHINE",
    "NATIONAL SECURITY INFORMATION", "RECORDS MANAGEMENT",
]
FULL_TEXT: list[tuple[str, str, int, bool]] = [
    (h, r"PART\s+\d+[a-zA-Z]?\s*--\s*(?:[A-Z,;:'\s]{0,60}?\b)?" + h.replace(" ", r"\s+"), 1, True) for h in PART_HEADINGS
]

# Routine or out-of-scope documents: they pass, but go to the full list only. Matched on the title.
FULL_LIST_ONLY = [
    r"Information Collection", r"Submission for (?:OMB )?Review", r"Proposals, Submissions, and Approvals",
    r"Paperwork Reduction Act", r"Performance Review Boards?", r"Self-Regulatory Organizations",
    r"^(?!.*Government in the Sunshine).*?(Sunshine Act)",
    r"^(?!.*(?:Freedom of Information|FOIA)).*?(Privacy Act|Matching Program|Systems? of Records)",
]

# Technical changes: a rule that only updates an address, an office's or official's name, or nomenclature, and says
# so in its title or abstract. They go to the full list only (routine_reason). Examples: the National Mediation
# Board's "Change of Address; Technical Amendment" to its FOIA rules (2026-21851) and Commerce's "Nomenclature Change
# Related to Assistant General Counsel Titles" ("without making any substantive changes", 2026-22463). Not the action
# line's "technical amendments" alone: OGE uses it for rules that raise dollar thresholds (2026-21997), which go to
# Claude. Technical changes these words miss are left to Claude (the pick prompt makes them 'passing').
TECHNICAL = {
    "title": [r"Change of Address", r"Address Change", r"Nomenclature", r"Technical Amendments?"],
    "abstract": [r"nomenclature changes?", r"\b(?:no|without (?:making )?any) substantive changes?", r"non-?substantive",
                 r"editorial in nature"],
}
_TECHNICAL = {f: [re.compile(p, re.I) for p in ps] for f, ps in TECHNICAL.items()}


def routine_reason(doc: dict) -> str | None:
    """The words of the title or abstract that mark a technical change (full list only), or None. Read by
    screen.routine() before the FULL_LIST_ONLY title patterns; a title those match keeps their words in the full list."""
    if any(re.search(p, doc.get("title") or "", re.I) for p in FULL_LIST_ONLY):
        return None
    for field, regs in _TECHNICAL.items():
        text = " ".join((doc.get(field) or "").split())   # abstracts wrap mid-phrase
        for rx in regs:
            m = rx.search(text)
            if m:
                return m.group(0)
    return None


# NARA's records schedule notices list the schedules at the very end ("Schedules Pending"), about 6,100 characters
# after SUMMARY:, past the 6,000 the pick model's excerpt opens with. classify.excerpt adds this section, so Claude
# sees which agencies and records the notice covers (2026-23931 came back "too thin" without it).
EXCERPT_ALWAYS = [r"Schedules Pending\b[\s\S]{0,5000}"]

# "    5. Federal Energy Regulatory Commission, 549C--Standards for\nBusiness Practices ... (DAA-0138-2026-\n0004)."
_SCHEDULE_ENTRY = re.compile(r"^\s*(\d{1,3})\.\s+([\s\S]+?)\s*\((?:DAA|N\d)-[^)]*\)\.", re.M)
_DEADLINE = re.compile(r"DATES?:\s*([\s\S]{0,300}?\bby\s+((?:January|February|March|April|May|June|July|August|September|"
                       r"October|November|December)\s+\d{1,2},\s+\d{4}))")


def listed_facts(doc: dict) -> dict | None:
    """For a NARA records schedule notice, the facts of the code-written line used when Claude's answer can't go in
    the email (too thin, a passing mention, failed checks, declined): {'n', 'agencies', 'date', 'quote'} from the
    notice's "Schedules Pending" list and DATES section, any of them None when the text lacks it. None for any other
    document. Records schedule notices are the public's comment window before records are destroyed, so they are
    always listed (classify.pick_doc and the yaml's listed_line)."""
    ags = " ".join(doc.get("agency_names") or [])
    if doc.get("type") != "Notice" or "National Archives" not in ags or \
            not re.search(r"Records Schedules", doc.get("title") or "", re.I):
        return None
    text = doc.get("full_text") or ""
    pend = re.search(r"Schedules Pending\b", text)
    found = list(_SCHEDULE_ENTRY.finditer(text, pend.end())) if pend else []
    entries = [" ".join(m.group(2).split()) for m in found]
    if [int(m.group(1)) for m in found] != list(range(1, len(found) + 1)):
        entries = []   # numbering skipped or restarted: the list wasn't read right, so nothing from it is used
    agencies = []
    for e in entries:
        a = e.split(",", 1)[0].strip()
        if a not in agencies:
            agencies.append(a)
    d = _DEADLINE.search(text)
    return {"n": len(entries) or None, "agencies": agencies or None, "date": " ".join(d.group(2).split()) if d else None,
            "quote": " ".join(d.group(1).split()) if d else None}   # the deadline sentence, for the full list


EXPLORE: dict[str, str] = {
    "disclosure": r"disclos",
    "records": r"\brecords\b",
    "transparency": r"transparen",
    "oversight": r"oversight|accountab",
    "misconduct": r"misconduct|fraud, waste|\bwaste\b",
    "political": r"\bpolitical\b|\belection",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
