"""The regex screen for the fr-ai topic (name in config/fr-ai.yaml): edit this file to change what reaches Claude.

The screen is deliberately about topics, not AI words. CISA's CIRCIA rule (RIN 1670-AA04) never says
"artificial intelligence", and it is exactly the kind of document this list is for. A document passes if any
pattern below matches its title, abstract, action line, table-of-contents headings, CFR parts, RINs or agency
names (see screen.py for the exact fields). Passing only means Claude reads it; Claude decides what goes in the
email and has to quote the document to say why.

Each group is a name and a list of patterns. Patterns are Python regular expressions, matched case-insensitively,
with \\b word boundaries where a short word would otherwise match inside longer ones. Too broad is cheaper than
too narrow: a false pass costs about a tenth of a cent at the screen; a miss is a document nobody sees.
To check a change, run `pytest tests/test_recall.py` (known positives must still pass).
"""

GROUPS: dict[str, list[str]] = {
    # AI and machine learning in any wording, including frontier models and automated decision systems.
    "ai_ml": [
        r"artificial intelligence", r"\bA\.?I\.?\b(?!\s*[-–]?\s*\d)", r"machine[- ]learning", r"deep learning",
        r"neural network", r"large language model", r"\bLLMs?\b", r"generative", r"foundation models?",
        r"frontier models?", r"dual[- ]use (?:foundation )?models?", r"model weights", r"\balgorithm",
        r"automated decision", r"automated (?:system|tool|technolog)", r"autonomous (?:system|vehicle|weapon)",
        r"chatbot", r"computer vision", r"facial recognition", r"biometric",
    ],
    # Cyber incidents and cybersecurity rules, reporting and programs (CIRCIA lives here).
    "cyber": [
        r"cyber", r"ransomware", r"malware", r"incident report", r"data breach", r"\bbreach notification",
        r"information security", r"security controls?", r"vulnerabilit", r"zero[- ]day", r"intrusion",
        r"\bCIRCIA\b", r"\bFISMA\b", r"\bFedRAMP\b", r"secure software", r"software bill of materials", r"\bSBOM\b",
        r"encryption", r"cryptograph", r"post[- ]quantum", r"\bquantum",
    ],
    # Critical infrastructure protection and resilience, including the grid's reliability standards (CIP).
    "critical_infrastructure": [
        r"critical infrastructure", r"infrastructure security", r"\bresilien", r"critical (?:protection|asset)",
        r"\bCIP-\d", r"reliability standard", r"bulk[- ]power system", r"bulk electric system",
        r"pipeline security", r"sector risk management", r"national security emergency",
    ],
    # Export controls: the EAR, ECCNs, entity listings, chips and the tools to make them, compute, model weights.
    "export_controls": [
        r"export administration regulations", r"\bEAR\b", r"export control", r"\bECCNs?\b", r"\b[0-9][A-E][0-9]{3}\b",
        r"entity list", r"validated end[- ]user", r"foreign direct product", r"foreign[- ]produced direct product",
        r"end[- ]use(?:r)? (?:control|check)", r"\bdeemed export", r"military end[- ]use", r"license (?:review )?policy",
        r"semiconductor", r"integrated circuits?", r"\bchips?\b", r"advanced (?:computing|node|packaging)",
        r"supercomputer", r"\bGPUs?\b", r"high[- ]performance comput", r"\bcomputing (?:power|capacity|items?|commodit)",
        r"remote access", r"infrastructure as a service", r"\bIaaS\b", r"outbound investment",
        r"wassenaar", r"national security (?:review|risk|threat)", r"countries of concern",
    ],
    # The CHIPS Act: funding notices, CHIPS Program Office and NIST collections, incentives, the National
    # Semiconductor Technology Center (NSTC, run by Natcast), guardrails and clawbacks. All in scope (Abigail,
    # 2026-11-28: "Anything about the CHIPS Act we want").
    "chips_act": [
        r"\bCHIPS\b", r"CHIPS and Science Act", r"CHIPS Program Office", r"semiconductor incentives?",
        r"15 U\.?S\.?C\.? 4652", r"\bNSTC\b", r"\bNatcast\b", r"National Semiconductor Technology Center",
        r"semiconductor (?:materials|manufacturing|research|supply chain)", r"advanced packaging",
    ],
    # Information and communications technology supply chain and foreign-adversary technology rules.
    "ict_supply_chain": [
        r"information and communications technology", r"\bICTS\b", r"supply chain", r"foreign adversar",
        r"connected vehicle", r"covered list", r"untrusted", r"\bdrones?\b", r"unmanned aircraft", r"\bUAS\b",
        r"telecommunications (?:equipment|network)", r"\b5G\b", r"undersea cable", r"submarine cable",
    ],
    # Biosecurity: DNA and gene synthesis, select agents, pathogens and dual-use research.
    "biosecurity": [
        r"\bbiosecurity", r"\bbiosafety", r"biological (?:research|weapon|agent|threat)", r"bioterror",
        r"select agents?", r"\btoxins?\b", r"pathogen", r"gain[- ]of[- ]function", r"dual[- ]use research",
        r"\bDURC\b", r"\bPEPP\b", r"(?:nucleic acid|DNA|gene) synthesis", r"synthetic (?:DNA|nucleic|biology)",
        r"biotechnolog", r"\bbiodefense", r"chemical (?:weapon|and biological)", r"\bCBRN",
    ],
    # Standards bodies and AI/tech standards work: NIST (including CAISI), OSTP, frameworks, testing, evaluation.
    "standards": [
        r"National Institute of Standards", r"\bNIST\b", r"\bCAISI\b", r"AI Safety Institute",
        r"Center for AI Standards", r"technical standards?", r"risk management framework", r"\bframework for\b",
        r"red[- ]team", r"\bbenchmark", r"testing and evaluation", r"conformity assessment",
        r"Science and Technology Policy", r"\bOSTP\b", r"National Science Foundation",
    ],
    # Data centers, computing facilities and the power they need.
    "data_centers_energy": [
        r"data cent(?:er|re)s?", r"hyperscale", r"large loads?", r"co-?locat", r"interconnection",
        r"speed to power", r"load growth", r"grid reliability", r"resource adequacy", r"transmission planning",
        r"small modular reactor", r"advanced (?:nuclear )?reactor",
    ],
    # Synthetic media, impersonation, identity verification and online harms.
    "synthetic_media_identity": [
        r"deep ?fakes?", r"synthetic (?:media|content|image|video|voice)", r"digital replica", r"voice clon",
        r"impersonat", r"robocall", r"identity (?:verification|proofing|theft)", r"digital identity",
        r"content (?:provenance|authenticity|moderation)", r"watermark", r"non-?consensual", r"child sexual abuse material",
        r"online (?:safety|platform)", r"social media", r"misinformation|disinformation",
    ],
    # Government technology use and procurement: IT, software, cloud, data, automation in agencies.
    "government_it": [
        r"information technology", r"\bIT (?:systems?|modernization|acquisition)", r"\bsoftware\b", r"\bcloud\b",
        r"\bdata (?:sharing|governance|analytics|privacy|protection|broker)", r"use case inventor",
        r"\bprivacy act\b", r"system of records", r"computer matching", r"Federal Acquisition Regulation",
        r"\bFAR\b(?: Case)?", r"\bDFARS\b", r"Defense Federal Acquisition", r"\bOMB (?:memorand|circular)",
        r"chief (?:information|data|AI) officer", r"digital (?:service|government|modernization)",
        r"emerging technolog", r"technology modernization",
    ],
    # Defense and intelligence technology, and advisory committees that often take up these topics.
    "defense_tech_advisory": [
        r"Defense Science Board", r"Defense Innovation Board", r"Defense Advanced Research", r"\bDARPA\b",
        r"National Security Commission", r"Intelligence Advisory", r"Science Advisory Board",
        r"advisory committee on (?:information|cyber|technolog)", r"President's Council of Advisors",
        r"\bPCAST\b", r"hypersonic", r"directed energy", r"\bspace (?:security|systems?)",
    ],
    # Financial-sector technology risk: algorithmic trading, model risk, fintech, crypto custody and AML tech.
    "financial_tech": [
        r"model risk", r"algorithmic trading", r"predictive (?:data )?analytics", r"robo-?advis",
        r"digital (?:asset|engagement practices)", r"\bcrypto", r"stablecoin", r"\bfintech",
    ],
}

# Agencies whose documents always pass, whatever their title says: their whole remit is in scope.
AGENCIES = [
    "Cybersecurity and Infrastructure Security Agency",
    "Industry and Security Bureau",
    "National Institute of Standards and Technology",
    "Office of the National Cyber Director",
    "Science and Technology Policy Office",
    "National Telecommunications and Information Administration",
]

# RINs that always pass (rulemakings known to be in scope). Add a RIN when a rule in its series was missed.
RINS = [
    "1670-AA04",  # CISA, CIRCIA cyber incident reporting
]

# Second pass, over the full text, for documents the fields above didn't catch. Only specific phrases, each with
# the number of times it must appear: one mention of "cybersecurity" in boilerplate shouldn't pass a document,
# repeated ones should. Generic phrases ("information technology", "export control") are left out on purpose:
# they're boilerplate in every Paperwork Reduction Act notice and every arms-sale notification.
# Each entry: (name, pattern, minimum count, case-sensitive?)
FULL_TEXT: list[tuple[str, str, int, bool]] = [
    ("artificial intelligence", r"artificial intelligence", 1, False),
    ("AI (capitals)", r"\bAI\b", 2, True),
    ("machine learning", r"machine[- ]learning", 1, False),
    ("language / foundation / frontier models", r"(?:large language|foundation|frontier) models?", 1, False),
    ("model weights", r"model weights", 1, False),
    ("deepfakes / synthetic media", r"deep ?fakes?|synthetic (?:media|content)|digital replica", 1, False),
    ("DNA synthesis", r"(?:nucleic acid|DNA|gene) synthesis|synthetic DNA", 1, False),
    ("CIRCIA / cyber incident", r"\bCIRCIA\b|cyber ?incident", 1, False),
    ("ransomware", r"ransomware", 1, False),
    ("advanced computing", r"advanced computing|supercomputer", 1, False),
    ("critical infrastructure", r"critical infrastructure", 2, False),
    ("cybersecurity", r"cyber ?security", 3, False),
    ("data centers", r"data cent(?:er|re)s?", 2, False),
    ("semiconductors", r"semiconductor", 2, False),
    ("biosecurity / select agents", r"biosecurity|select agents?|gain[- ]of[- ]function|dual[- ]use research", 1, False),
    ("CHIPS Act", r"\bCHIPS\b|CHIPS and Science Act|National Semiconductor Technology Center|\bNatcast\b", 1, True),
    ("ECCN", r"\bECCNs?\b|\b[0-9][A-E][0-9]{3}\b", 2, True),
    # Added 2026-11-27 after the recall check: an FAA petition for an "Autonomous Aerial Light" drone and
    # arms-sale notices describing autonomous targeting said "autonomous" only in the body.
    ("autonomous", r"\bautonomous(?:ly)?\b", 1, False),
]


# ---------------------------------------------------------------------------------------------------------------
# EXPLORATION. Looser terms, used only to sample documents the screen above missed (explore.py). Each week a
# capped random sample of documents that match one of these, plus a few that match nothing at all, goes through
# the same Claude classification. Every result is logged in exploration/log.csv. When a term here keeps turning
# up in-scope documents (at least 3, and at least 30% of its sampled documents, over the last 8 weeks), the
# weekly run opens a GitHub issue proposing to move it up into GROUPS. Nothing moves automatically.
# Matched against the same fields as GROUPS (title, abstract, action, headings, agencies, topics, CFR parts).
EXPLORE: dict[str, str] = {
    "automated": r"\bautomat",
    "algorithm": r"algorithm",
    "model": r"\bmodel(?:s|ing|ling)?\b",
    "autonomous": r"autonom",
    "synthetic": r"synthetic",
    "compute": r"\bcomput",
    "chips": r"\bchips?\b|microelectronic",
    "cloud": r"\bcloud\b",
    "critical infrastructure": r"critical infrastructure",
    "resilience": r"resilien",
    "biological": r"biolog",
    "laboratory": r"laborator",
    "data": r"\bdata\b|database|dataset",
    "digital": r"\bdigital",
    "software": r"software",
    "network": r"\bnetwork",
    "electronic": r"electronic",
    "technology": r"technolog",
    "sensor": r"\bsensor|surveillance|monitoring system",
    "satellite": r"satellite|spectrum",
    "privacy": r"privacy|personal information|personally identifiable",
    "robot": r"robot",
    "simulation": r"simulat",
    "telecommunications": r"telecommunicat|broadband|wireless",
    "power demand": r"electric(?:ity)? (?:demand|load)|power plant|generating (?:unit|facilit)|transmission line",
    "research security": r"research security|foreign talent|foreign (?:country|entity) of concern",
    "national security": r"national security|national defense|defense production",
    "detection": r"\bdetect|screening",
    "safety standard": r"safety standard|performance standard|testing procedure",
}

EXPLORE_SAMPLE = 25    # documents per week that miss GROUPS but match EXPLORE
CONTROL_SAMPLE = 8     # documents per week that match nothing (pure control)
PROMOTE_MIN_HITS = 3   # in-scope documents a term needs over the window ...
PROMOTE_MIN_RATE = 0.30  # ... and the share of its sampled documents that were in scope
PROMOTE_WEEKS = 8
EMAIL_MAX_EXPLORED = 2  # explored in-scope items shown in the email, marked "found outside the usual search"
