"""Known positives must pass the regex screen. Most of them never say "AI": CISA's CIRCIA rule (RIN 1670-AA04),
BIS advanced-computing export rules, CISA critical-infrastructure notices, the grid's CIP reliability standard,
TSA pipeline cybersecurity, DNA-synthesis screening guidance, the select-agents rule, and others.

The fixture holds each document's metadata as FederalRegister.gov's API returned it on 2026-11-27. To add a
positive the screen missed: fetch /api/v1/documents/<number>.json, add it to the fixture with a note below, and
widen patterns.py until this test passes.
"""
import json
from pathlib import Path

from fr_ai.screen import screen

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "recall_positives.json").read_text())

WHY = {  # document number: why it's a known positive
    "2024-06526": "CISA CIRCIA proposed rule: cyber incident reporting for critical infrastructure",
    "2024-09505": "CIRCIA comment period extension",
    "2024-12084": "CIRCIA correction",
    "2023-23055": "BIS advanced computing and supercomputer export controls",
    "2024-07004": "BIS advanced computing export controls, corrections and clarifications",
    "2026-23529": "BIS remote access to advanced semiconductors",
    "2024-22587": "BIS data center validated end-user authorization",
    "2026-00789": "BIS license review policy for advanced computing commodities",
    "2026-13268": "CISA critical infrastructure councils",
    "2026-10893": "CISA State and Local Cybersecurity Grant Program collection",
    "2026-18868": "FERC order approving a CIP (critical infrastructure protection) reliability standard",
    "2026-17894": "TSA cybersecurity measures collection",
    "E9-28328": "HHS screening framework for synthetic double-stranded DNA providers",
    "2025-08266": "Executive order on the safety and security of biological research",
    "2024-29583": "Select agents and toxins biennial review rule",
    "2025-00592": "BIS connected vehicles ICTS supply chain rule",
    "2026-04826": "Executive order on cybercrime",
    "2025-18058": "DOE speed to power for data centers",
    "2024-22974": "NIST safety considerations for chemical and biological AI models",
    "2026-23720": "NIST CHIPS 'Streamlined Supply Chain' information collection (CHIPS Act: in scope, added 2026-11-28)",
}


def test_fixture_is_the_list():
    assert {d["document_number"] for d in FIXTURE} == set(WHY)


def test_every_known_positive_passes():
    missed = [d["document_number"] for d in FIXTURE if not screen(d)["passed"]]
    assert not missed, f"regex screen missed known positives: {missed}"


def test_circia_passes_without_ai_words():
    circia = [d for d in FIXTURE if "1670-AA04" in (d.get("regulation_id_numbers") or [])]
    assert len(circia) == 3
    for d in circia:
        groups = set(screen(d)["groups"])
        assert groups & {"cyber", "critical_infrastructure"}, d["document_number"]


def test_precision_set_is_named_and_separate():
    p = json.loads((Path(__file__).parent / "fixtures" / "precision_negatives.json").read_text())
    assert set(p["negatives"]) == {"2026-23255", "2026-23467", "2026-23302", "2026-23644", "2026-23400", "2026-23461"}
    assert not set(p["negatives"]) & set(WHY) and not set(p["negatives"]) & set(p["keep"])


def test_chips_act_documents_pass_without_nist_or_bis():
    for title in ("CHIPS Incentives Program; Notice of Funding Opportunity", "National Semiconductor Technology Center "
                  "Research Agenda", "Clawback Procedures Under 15 U.S.C. 4652"):
        d = {"document_number": "x", "title": title, "agency_names": ["Commerce Department"]}
        assert "chips_act" in screen(d)["groups"], title


def test_negatives_are_named_in_the_prompt():
    from fr_ai import classify
    for phrase in ("submarine-cable", "open-meeting agenda", "zoo animals", "arms-sale", "SIM-swap", "VPN"):
        assert phrase in classify.PICK_SYSTEM


def test_full_text_hits_ride_along_with_field_hits():
    from fr_ai import run
    d = {"document_number": "2026-23720", "title": "Streamlined Supply Chain Information Collection Request",
         "agency_names": ["National Institute of Standards and Technology"],
         "full_text": "applicants to the CHIPS Program Office funding opportunity for semiconductor materials"}
    (c,) = run.candidates([d])
    assert c["stage"] == "fields" and "full_text" in c["groups"]
