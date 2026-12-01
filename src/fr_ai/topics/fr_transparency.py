"""The regex screen for fr-transparency (name and prompts in config/fr-transparency.yaml).

The topic is transparency, ethics and congressional capacity: FOIA and other rules on public access to agency
records, open government and government data, federal records management (including NARA's notices of agencies'
proposed records schedules), classification and declassification, whistleblower protections, inspectors general,
executive branch ethics (OGE, financial disclosure, conflicts of interest, gifts, the Hatch Act, agencies'
supplemental ethics rules), lobbying and foreign agents registration, campaign finance (the FEC), and the executive
branch's side of Congress's power of the purse and oversight: the President's special messages under the Impoundment
Control Act, apportionment and impoundment of appropriated funds, executive orders and agency actions on answering
Congress's requests for information, and GAO and the legislative branch's information agencies (GPO and the Federal
Depository Library Program, the Library of Congress's legislative information, CRS, CBO). Documents from the Office of
Government Ethics, the FEC, the National Archives, the Civil Rights Cold Case Records Review Board, CIGIE, the Office
of Special Counsel, GAO and GPO always pass; any other agency's document passes when its title, abstract or action
line names one of these subjects. The screen reads the full text only for the part headings and phrases in FULL_TEXT.

Routine or out-of-scope documents pass but go to the full list only, without a model call (FULL_LIST_ONLY):
information collections that only extend, revise or reinstate an approved collection (a new one, such as ICE's FOIA
request form, 2026-21765, goes to Claude: info_collections.py), Sunshine Act meeting notices, Senior Executive Service performance review board lists,
self-regulatory organization filings, and Privacy Act system of records and matching program notices (those are
fr-privacy's; a FOIA and Privacy Act rule still goes to Claude). So do technical changes whose title or abstract says
so (routine_reason: a change of address, nomenclature, "no substantive changes"). Patterns are case-insensitive.
"""
import re

from . import info_collections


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
    # The power of the purse: the President's special messages under the Impoundment Control Act (proposed
    # rescissions and deferrals; OMB published one on Sep 30, 2026, 2026-19965) and apportionment or impoundment of
    # appropriated funds. Not the bare word "impoundment" (dams, coal ash ponds) or "rescission" (trade reviews, rules
    # rescinded) or "apportionment" (fishing quotas, tax deductions).
    "impoundment": [
        r"Impoundment Control", r"Congressional Budget and Impoundment", r"impoundment of (?:appropriated |federal )?funds",
        r"rescissions? (?:of budget authority|proposals?)", r"proposed rescissions? of (?:budget authority|funds)",
        r"\bdeferrals? of budget authority", r"special messages? (?:from|of) the President", r"pocket rescission",
        r"apportion(?:ment|ed|ing)? (?:of )?(?:appropriated|appropriations|budget authority)", r"2 U\.S\.C\.? 68[1-8]\b",
    ],
    # Congress's oversight and its access to executive branch information: executive orders, memoranda and agency
    # rules on how agencies, officials or contractors answer congressional requests (EO 14439, Nov 25, 2026,
    # 2026-24114, requires contractors to notify the White House before answering one).
    "congress_oversight": [
        r"executive privilege", r"Executive'?s Privileges?", r"congressional (?:requests?|inquir|oversight|subpoenas?|investigations?|testimony)",
        r"requests? (?:from|by) (?:Members of |committees of )?(?:the )?Congress", r"(?:respond|responses?|responding) to (?:requests from )?(?:the )?Congress\b",
        r"testimony before (?:the )?Congress",
        # not an appropriations act's name ("Continuing Appropriations, Agriculture, Legislative Branch, ...", 2026-03985)
        r"legislative branch(?!,| appropriations)",
    ],
    # GAO and the legislative branch's information agencies: GAO and the Comptroller General, GPO (GovInfo and the
    # Federal Depository Library Program), Congress.gov, CRS and CBO. The Library of Congress as a whole is not listed:
    # its documents are almost all the Copyright Office's.
    "legislative_agencies": [
        r"Government Accountability Office", r"Comptroller General", r"\bGAO\b", r"Government Publishing Office",
        r"Depository Librar", r"\bFDLP\b", r"\bgovinfo\b", r"Congress\.gov", r"Congressional Research Service",
        r"Congressional Budget Office",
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
    "Government Accountability Office",
    "Government Publishing Office",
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
] + [
    # Phrases rare enough to read in the full text of any document: an executive order has no abstract, and its
    # title need not say what it does. In Jan-Nov 2026 each phrase appeared in one document only (the Impoundment
    # Control Act in 2026-19965; executive privilege in EO 14439, 2026-24114).
    ("Impoundment Control Act", r"Impoundment\s+Control\s+Act", 1, False),
    ("executive privilege", r"executive\s+privilege", 1, False),
]

# Routine or out-of-scope documents: they pass, but go to the full list only. Matched on the title.
FULL_LIST_ONLY = [
    r"Performance Review Boards?", r"Self-Regulatory Organizations",
    r"^(?!.*Government in the Sunshine).*?(Sunshine Act)",
    r"^(?!.*(?:Freedom of Information|FOIA)).*?(Privacy Act|Matching Program|Systems? of Records)",
    # GPO's Depository Library Council meeting notices (2026-02937, the only FDLP document of Jan-Nov 2026; GPO does
    # not publish depository designations in the Federal Register). Changes to the program itself still go to Claude.
    r"Depository Library Council (Meeting)",
]

# Technical changes: a rule that only updates an address, an office's or official's name, or nomenclature, and says
# so in its title or abstract. They go to the full list only (routine_reason). Examples: the National Mediation
# Board's "Change of Address; Technical Amendment" to its FOIA rules (2026-21851) and Commerce's "Nomenclature Change
# Related to Assistant General Counsel Titles" ("without making any substantive changes", 2026-22463). Not the action
# line's "technical amendments" alone: OGE uses it for rules that raise dollar thresholds (2026-21997), which go to
# Claude. Technical changes these words miss are left to Claude (the pick prompt makes them 'passing').
TECHNICAL = {
    # "Update to Statutory Citations and Internet Address": GAO's bid protest rule of Nov 13, 2026 (2026-23168)
    "title": [r"Change of Address", r"Address Change", r"Nomenclature", r"Technical Amendments?",
              r"Statutory Citations and Internet Address"],
    "abstract": [r"nomenclature changes?", r"\b(?:no|without (?:making )?any) substantive changes?", r"non-?substantive",
                 r"editorial in nature"],
}
_TECHNICAL = {f: [re.compile(p, re.I) for p in ps] for f, ps in TECHNICAL.items()}


# GAO's calls for nominations to the health advisory bodies whose members the Comptroller General appoints (MedPAC,
# PCORI's board, PTAC: 2026-00282, 2026-06303, 2026-11457). GAO documents always pass the screen; these are routine
# and not about Congress's oversight of the executive, so they go to the full list only.
_GAO_NOMINATIONS = re.compile(r"\bNominations\b", re.I)


def routine_reason(doc: dict) -> str | None:
    """The words of the title or abstract that mark a technical change (full list only), or None. Read by
    screen.routine() before the FULL_LIST_ONLY title patterns; a title those match keeps their words in the full list.
    Also GAO's calls for nominations (the word 'Nominations'). An information collection notice is routine only when
    it renews an approved collection (info_collections.routine_reason); a new one goes to Claude."""
    if info_collections.title_words(doc):
        return info_collections.routine_reason(doc)
    if any(re.search(p, doc.get("title") or "", re.I) for p in FULL_LIST_ONLY):
        return None
    if "Government Accountability Office" in (doc.get("agency_names") or []):
        m = _GAO_NOMINATIONS.search(doc.get("title") or "")
        if m:
            return m.group(0)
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
    "congress": r"\bCongress\b|congressional|appropriat",
}
EXPLORE_SAMPLE = 10
CONTROL_SAMPLE = 4
PROMOTE_MIN_HITS = 3
PROMOTE_MIN_RATE = 0.30
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2
