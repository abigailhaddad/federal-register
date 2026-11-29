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
