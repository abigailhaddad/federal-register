"""fr-pra: which information collection notices are new (to Claude) and which are routine (full list only); a
collection's two notices in one week are listed once; the link label is the collection's own title; the facts line
says the notice's stage. Documents are from the Federal Register, Oct 5 to Nov 23, 2026 (tests/fixtures/topics)."""
import json
import os
import subprocess
import sys
from pathlib import Path

from fr_ai import run
from fr_ai.topics import fr_pra

ROOT = Path(__file__).resolve().parents[1]
DOCS = {e["doc"]["document_number"]: e["doc"] for e in json.loads((ROOT / "tests/fixtures/topics/fr-pra.json").read_text())}


def notice(text, title="Agency Information Collection Activities; Comment Request", **kw):
    return {"document_number": kw.pop("n", "X"), "type": "Notice", "title": title, "abstract": "", "action": "",
            "full_text": text, "agency_names": ["Example Agency"], **kw}


def test_new_signals_go_to_claude():
    assert fr_pra.routine_reason(notice("Type of Request: New. OMB Control Number 1234-5678 covers the parent rule.")) is None
    assert fr_pra.routine_reason(notice("OMB Control Number: 1545-NEW. Comments due.")) is None
    assert fr_pra.routine_reason(notice("OMB Control No. 1234-0001.",
                                        title="Agency Information Collection Activities; New Information Collection: X")) is None
    cdc = "Proposed Project\n\nNational Survey of Something--New--National Center for Health Statistics"
    assert fr_pra.routine_reason(notice(cdc)) is None
    # the real ones: title, Type of Review: New and 1024-NEW, CDC bundle, 1545-NEW, OMB number None, OCC's wording
    for n in ("2026-20476", "2026-22736", "2026-21830", "2026-22384", "2026-21460", "2026-22036", "2026-20975"):
        assert fr_pra.routine_reason(DOCS[n]) is None, n


def test_extensions_revisions_and_rules_are_routine():
    assert fr_pra.routine_reason(notice("Type of Review: Extension of a currently approved collection. OMB 3060-1280."))
    assert fr_pra.routine_reason(notice("This is a request for revision of a currently\napproved information collection."))
    assert fr_pra.routine_reason(DOCS["2026-23408"]) == "OMB Control No. 3235-0176"   # SEC extension
    assert fr_pra.routine_reason(DOCS["2026-22750"]) == "Rule"   # a rule's paperwork section is not a notice
    # A notice that names OIRA (every notice sent to OMB does) is not about the Act itself.
    assert not fr_pra.about_the_act(notice("", title="Submission for OMB Review",
                                           abstract="sent to the Office of Information and Regulatory Affairs"))
    assert fr_pra.about_the_act({"title": "Paperwork Reduction Act Regulations", "abstract": "amends 5 CFR part 1320"})


def test_renewals_that_say_new_are_routine():
    """A renewal whose prose said "new" went to Claude as a new collection (2026-12-01). The notice's type field now
    outranks a phrase in the prose. Weeks of Sep 28 to Nov 23, 2026: every notice this changed."""
    assert fr_pra.routine_reason(notice("Current Action: Renewal of a Collection of Information. OMB Clearance Number: "
                                        "3145-0254. The burden for this new collection is estimated."))
    assert fr_pra.routine_reason(notice("Type of Review: Revision of a currently approved collection. OMB Control No.: "
                                        "3060-0678. The new information collection requirements remove a filing."))
    want = {
        # FMCSA: title "Renewal of a New Information Collection Request"; Type of Request: Renewal of a currently approved
        "2026-21647": "OMB Control No. 2126-0018",
        # NSF: Current Action: Renewal of a Collection of Information; "this new collection" in the burden estimate
        "2026-21707": "OMB Clearance Number: 3145-0254",
        # FCC: Type of Review: Revision; "The new information collection requirements" of a rule
        "2026-23042": "OMB 3060-0678",
        # NOAA: Type of Review: Regular submission--extension; "the new collection method" for memory cards
        "2026-23192": "OMB Control Number 0648-0543",
        # IHS: Type of Information Collection Request: Reinstatement, without revision; summary says "a new information
        # collection"
        "2026-23468": "OMB), Control Number 0917-0028",
    }
    assert {n: fr_pra.routine_reason(DOCS[n]) for n in want} == want


def test_new_collections_that_mention_renewals_still_go_to_claude():
    """The other direction: a new collection whose notice also names an approved one, or bundles new and renewed
    collections, still goes to Claude."""
    # IRS: "Current Actions: This is a new information collection"
    assert fr_pra.routine_reason(notice("Current Actions: This is a new information collection. Type of Review: New "
                                        "collection of information. Related OMB 1545-0123.")) is None
    # a bundle: the first collection is extended, the second is new
    assert fr_pra.routine_reason(notice("1. Type of Information Collection Request: Extension of a currently approved "
                                        "collection; OMB 0938-1234. 2. Type of Information Collection Request: New "
                                        "collection (Request for a new OMB control number)")) is None
    # CMS bundles with a new collection (0938-New) among extensions and revisions; BLS's 1220-0NEW questions added to
    # the American Time Use Survey (1220-0175); OCC's 1557-NEW stablecoin forms; HRSA's 0906-xxxx--New report
    for n in ("2026-24026", "2026-23506", "2026-21704", "2026-23221"):
        assert fr_pra.routine_reason(DOCS[n]) is None, n


def test_a_collections_two_notices_in_one_week_show_once():
    text60 = "Title: Driver Survey of Rest Breaks. OMB Control Number: 2126-NEW. Type of Request: New."
    first = {"doc": notice(text60, n="A", publication_date="2026-11-16", comments_close_on="2027-01-15")}
    second = {"doc": notice(text60, n="B", title="Submission for OMB Review; Comment Request",
                            publication_date="2026-11-19", comments_close_on="2026-12-19")}
    other = {"doc": notice("Title: Another Survey. OMB Control Number: 2126-NEW.", n="C", publication_date="2026-11-17")}
    cands = [second, other, first]
    run.mark_same_week(cands, key=fr_pra.same_collection)
    assert first.get("repeat_of") is None and other.get("repeat_of") is None
    assert second["repeat_of"] == {"document_number": "A", "publication_date": "2026-11-16"}


def test_link_title_and_stage():
    assert fr_pra.link_title(DOCS["2026-22736"]) == "National Park Service Concessioner Services Customer Satisfaction Survey"
    assert fr_pra.link_title(DOCS["2026-20476"]).startswith("Hours of Service of Drivers: Pilot Program")
    assert fr_pra.link_title(DOCS["2026-21830"]) == "National Tuberculosis (TB) Laboratory Services Survey"
    assert fr_pra.link_title(notice("No title field here.")) is None
    assert fr_pra.stage(notice("DATES: Comments must be received within 60 days.", publication_date="2026-11-16",
                               comments_close_on="2027-01-15")) == "first_notice"
    assert fr_pra.stage(notice("DATES: Comments within 30 days.", title="Submission for OMB Review; Comment Request",
                               publication_date="2026-11-16", comments_close_on="2026-12-16")) == "sent_to_omb"
    # signs that disagree (NOAA's 60-day notice titled "Submission to OMB"): no stage shown
    assert fr_pra.stage(notice("", title="Submission for OMB Review", publication_date="2026-11-13",
                               comments_close_on="2027-01-12")) is None


SCRIPT = """
import datetime as dt, json, sys
from fr_ai import render
d = json.load(open(sys.argv[1]))
print(json.dumps([render.head(d), render.facts_line(d, dt.date(2026, 11, 30))]))
"""


def test_email_uses_the_collection_title_and_stage_in_fr_pra(tmp_path):
    f = tmp_path / "d.json"
    f.write_text(json.dumps(DOCS["2026-22736"]))
    env = {**os.environ, "FR_TOPIC": "fr-pra", "PYTHONPATH": str(ROOT / "src")}
    link, facts = json.loads(subprocess.run([sys.executable, "-c", SCRIPT, str(f)], env=env, capture_output=True,
                                            text=True, check=True).stdout)
    assert link.startswith("[2026-22736](https://")
    assert link.endswith(") National Park Service Concessioner Services Customer Satisfaction Survey")
    assert facts == "National Park Service · notice · published Nov 9 · comments due Dec 9 · sent to OMB for approval"


def test_other_topics_keep_the_document_title():
    from fr_ai import render
    assert render.LINK_TITLE is None and render.STAGE is None   # this process runs fr-ai
    d = {"document_number": "2026-1", "title": "Export Controls on Advanced Computing Items", "html_url": "u"}
    assert render.head(d) == "[2026-1](u) Export Controls on Advanced Computing Items"
    assert run.SAME_KEY is None


def test_renewals_in_nih_acf_and_sba_formats_are_routine():
    """Renewals whose control number the existing-collection test didn't read went to Claude with no sign either way
    (2026-12-01): NIH's "0925-0778: Expiration Date 09/30/2026, Revision", ACF's "Office of Management and Budget #:
    0970-0114", SBA's "PRA Number: 3245-0188". Weeks of Sep 28 to Nov 23, 2026: every notice this changed."""
    want = {
        "2026-19806": "0925-0778: Expiration Date 09/ 30/2026, Revision",
        "2026-19804": "0925-0766--09/30/2026 Revision",
        "2026-21904": "0925-0698, REVISION",
        "2026-21703": "Office of Management and Budget #: 0970-0114",   # "an extension without changes"
        "2026-22610": "Office of Management and Budget #: 0970-0278",   # "proposes to revise two existing instruments"
        "2026-22520": "PRA Number: 3245-0188",                          # "plans to revise ... Form 413"
    }
    assert {n: fr_pra.routine_reason(DOCS[n]) for n in want} == want


def test_new_collections_in_those_formats_still_go_to_claude():
    """The other direction: ACF's new evaluation that cites an approved survey (0970-0536) and SBA's new generic
    clearance ("PRA Number: To be assigned") still go to Claude, as does a made-up ACF notice with a new number."""
    assert fr_pra.routine_reason(DOCS["2026-22551"]) is None
    assert fr_pra.routine_reason(DOCS["2026-21752"]) is None
    assert fr_pra.routine_reason(notice("[Office of Management and Budget #: 0970-New] Proposed Information Collection")) is None


def test_a_pending_collection_is_not_called_created():
    from fr_ai.topics import fr_pra
    doc = {"type": "Notice", "title": "30-Day Notice of Proposed Information Collection: X", "abstract": "", "action": "Notice."}
    assert fr_pra.why_problems(doc, "Creates a new generic clearance for grant reports.")
    assert fr_pra.why_problems(doc, "Collects one-time proposals from entities.")
    assert not fr_pra.why_problems(doc, "Proposes a new generic clearance for grant reports.")
    assert not fr_pra.why_problems(doc, "Seeks approval for a new survey.")
    assert fr_pra.subject_overstates(doc, ": HUD creates grant reporting clearance")
    assert not fr_pra.subject_overstates(doc, ": HUD seeks approval for grant reporting clearance")
    assert not fr_pra.why_problems({**doc, "type": "Rule"}, "Creates a clearance process.")


def test_deadline_said_only_as_days_is_shown_as_days():
    from fr_ai import facts
    base = {"type": "Notice", "publication_date": "2026-12-02", "comments_close_on": None}
    nea = ("DATES: Written comments must be submitted to the office listed in the address section below within 60 days "
           "from the date of this publication in the Federal Register. ADDRESSES: x")
    faa = "Please submit any written comments to FAA within 30 days of the date this notice is published."
    assert facts.comment_days({**base, "full_text": nea}) == 60
    assert facts.comment_days({**base, "full_text": faa}) == 30
    assert facts.comment_days({**base, "full_text": "Comments close soon. FAA replies within 30 days of publication."}) is None
    assert facts.comment_days({**base, "full_text": nea, "comments_close_on": "2027-02-01"}) is None
    assert facts.comment_days({**base, "type": "Rule", "full_text": nea}) is None


def test_boilerplate_title_parts_are_dropped():
    from fr_ai import facts
    t = ("Information Collection Activities; Submission to the Office of Management and Budget for Review and "
         "Approval; Comment Request; Cybersecurity and Infrastructure Security Agency Vulnerability Assessments")
    assert facts.label({"title": t}) == "Cybersecurity and Infrastructure Security Agency Vulnerability Assessments"
    assert facts.generic_title({"title": "Agency Information Collection Extension"})
    assert not facts.generic_title({"title": t})


def test_a_pending_system_of_records_is_not_called_created():
    from fr_ai.topics import fr_privacy as p
    # real DATES text: 2026-24516, 2026-23620, 2026-22540 wait; the rest are in effect or only routine uses wait
    waits = ["Comments will be accepted on or before January 4, 2027. This proposed action will be effective on the date "
             "following the end of the comment period unless comments are received which result in a contrary determination.",
             "This system of records will be effective without further notice on December 21, 2026 unless otherwise revised "
             "pursuant to comments received.",
             "These new systems of records will become final and effective without further notice on December 7, 2026 unless "
             "modified by subsequent notice.",
             "If no public comment is received during the period allowed for comment or unless otherwise published, the "
             "modified system of records will become effective a minimum of 30 days after publication."]
    in_effect = ["This proposed action will be effective upon publication, except for any new or modified routine uses, "
                 "which will be effective on the date following the end of the comment period unless comments are received.",
                 "This system of records will become effective on November 27, 2026. The routine uses will become effective "
                 "on December 28, 2026, unless written comments are received.",
                 "The routine uses in this action will become effective on December 23, 2026 unless written comments are received.",
                 "This new system will be effective immediately. The routine uses will be effective December 3, 2026."]
    for dates in waits:
        doc = {"type": "Notice", "dates": dates}
        assert p.why_problems(doc, "Creates a system of records for grants."), dates
        assert not p.why_problems(doc, "Proposes a system of records for grants."), dates
        assert p.subject_overstates(doc, ": HUD creates grants records system"), dates
        assert not p.subject_overstates(doc, ": HUD proposes grants records system"), dates
    for dates in in_effect:
        assert not p.why_problems({"type": "Notice", "dates": dates}, "Creates a system of records for grants."), dates
    # effective "as of" the publication day itself (2026-21697's wording): in effect
    same_day = {"type": "Notice", "publication_date": "2026-10-23",
                "dates": "This modified system of records is effective as of October 23, 2026 unless modified by a later notice."}
    assert not p.pending(same_day)
    assert p.pending({**same_day, "publication_date": "2026-10-01"})


def test_a_deadline_said_only_as_days_also_gives_the_date(tmp_path):
    """fr-pra, Dec 14 week: "comments due within 30 days of Dec 15" left the reader to count. The source's own wording
    stays and the day it comes to is added: 30 days after Dec 15, 2026 is Jan 14, 2027."""
    doc = notice("Written comments and recommendations for the proposed information collection should be submitted "
                 "within 30 days of the publication of this notice.", title="Submission for OMB Review; Comment Request",
                 publication_date="2026-12-15", comments_close_on=None, html_url="https://www.federalregister.gov/d/X")
    f = tmp_path / "d.json"
    f.write_text(json.dumps(doc))
    env = {**os.environ, "FR_TOPIC": "fr-pra", "PYTHONPATH": str(ROOT / "src")}
    _, facts_ = json.loads(subprocess.run([sys.executable, "-c", SCRIPT, str(f)], env=env, capture_output=True,
                                          text=True, check=True).stdout)
    assert "comments due within 30 days of Dec 15 (Jan 14, 2027)" in facts_, facts_
