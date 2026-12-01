"""Fixes from the review of the Nov 23 week's sends (2026-12-01): a date said twice in one entry, and a presidential
document named only by its type. Documents are as FederalRegister.gov's API returned them on 2026-12-01, trimmed;
Claude's sentences are the ones in that week's runs."""
import datetime as dt

import pytest
from congress_common import subject as subject_line

from fr_ai import render

SENT = dt.date(2026, 11, 30)
NARA = [{"name": "National Archives and Records Administration", "raw_name": "NATIONAL ARCHIVES AND RECORDS ADMINISTRATION",
         "id": 304, "parent_id": None}]
EOP = [{"name": "Executive Office of the President", "raw_name": "EXECUTIVE OFFICE OF THE PRESIDENT", "id": 538,
        "parent_id": None}]


def doc(n, typ, title, agencies, **kw):
    d = {"document_number": n, "type": typ, "title": title, "agencies": agencies,
         "agency_names": [a.get("name") or a.get("raw_name") for a in agencies], "publication_date": "2026-11-24",
         "html_url": f"https://www.federalregister.gov/d/{n}", "comments_close_on": None, "effective_on": None,
         "action": None, "dates": None, "full_text": "", "abstract": "", "docket_ids": [], "regulation_id_numbers": [],
         "subtype": None, "executive_order_number": None, "proclamation_number": None,
         "presidential_document_number": None}
    d.update(kw)
    return d


def item(d, why):
    return {"doc": d, "pick": {"why": why, "centrality": "main", "consequence": 2, "source": "claude"}, "tier": "main"}


# 2026-23931 (fr-transparency, sent 2026-11-30): the API has no comments_close_on; the deadline is from DATES.
NARA_DOC = doc("2026-23931", "Notice", "Records Schedules; Availability and Request for Comments", NARA,
               action="Notice of availability of proposed records schedules; request for comments.",
               dates="We must receive responses on the schedules listed in this notice by January 8, 2027.",
               full_text="DATES: We must receive responses on the schedules listed in this notice by January 8, 2027.")
NARA_WHY = ("Lists schedules from the Department of Transportation and the Central Intelligence Agency covering budget and "
            "rulemaking records, among others; comments due January 8, 2027.")


def test_nara_deadline_is_said_once():
    md = render.item_md(item(NARA_DOC, NARA_WHY), SENT)
    assert render.deadline(NARA_DOC) == "2027-01-08"
    lines = md.split("  \n")
    assert lines[1] == "National Archives and Records Administration · notice · published Nov 24 · comments due Jan 8, 2027"
    assert lines[2] == ("Lists schedules from the Department of Transportation and the Central Intelligence Agency "
                        "covering budget and rulemaking records, among others.")
    assert "January 8" not in md and md.count("Jan 8") == 1


def test_nara_as_the_lead_says_its_deadline_once():
    s = render.lead_md(item(NARA_DOC, NARA_WHY), SENT)
    assert s.endswith("among others. Comments are due Jan 8, 2027.") and "January 8" not in s


@pytest.mark.parametrize("why,kept", [
    # closing clauses and sentences that only give the date come off
    ("Lists schedules for budget records; comments due January 8, 2027.", "Lists schedules for budget records."),
    ("Lists schedules for budget records, with comments due by January 8, 2027.", "Lists schedules for budget records."),
    ("Lists schedules for budget records. Comments are due January 8, 2027.", "Lists schedules for budget records."),
    ("Lists schedules for budget records; the comment period closes Jan. 8, 2027.", "Lists schedules for budget records."),
    ("Lists schedules for budget records and comments must be received by January 8.", "Lists schedules for budget records."),
])
def test_a_closing_deadline_clause_comes_off(why, kept):
    md = render.item_md(item(NARA_DOC, why), SENT)
    assert md.split("  \n")[2] == kept and md.count("Jan 8, 2027") == 1


def test_a_date_inside_the_sentence_stays_and_the_facts_line_leaves_it_out():
    why = "Moves the comment deadline on the schedules to January 8, 2027, from December 9."
    md = render.item_md(item(NARA_DOC, why), SENT)
    assert md.split("  \n")[2] == why
    assert md.split("  \n")[1] == "National Archives and Records Administration · notice · published Nov 24"


def test_another_date_in_the_sentence_is_left_alone():
    why = "Lists schedules for records created before January 1, 2000."
    md = render.item_md(item(NARA_DOC, why), SENT)
    assert md.split("  \n")[2] == why and md.split("  \n")[1].endswith("comments due Jan 8, 2027")


def test_a_predicate_with_the_date_is_kept_and_the_facts_line_leaves_the_date_out():
    """2026-23730 (fr-workforce, week of Nov 16, as the API gives it): the sentence's own verb is "took effect"; cutting
    it off would leave "Confirms that the rule ... agency details." (caught re-rendering the saved run)."""
    d = doc("2026-23730", "Rule", "FLSA Claims and Compliance", [{"name": "Personnel Management Office", "id": 406,
            "parent_id": None}], action="Direct final rule; confirmation of effective date.",
            publication_date="2026-11-20", effective_on="2026-09-29")
    why = ("Confirms that the rule requiring FLSA claims to be filed through OPM's eFile system, with signature and "
           "agency details, took effect September 29, 2026.")
    md = render.item_md(item(d, why), SENT)
    assert md.split("  \n")[2] == why
    assert "Sep 29" not in md.split("  \n")[1] and md.count("September 29") == 1


def test_an_effective_date_is_said_once():
    d = doc("2026-23866", "Rule", "Personnel Appeals Board; Procedural Rules",
            [{"name": "Government Accountability Office", "id": 1, "parent_id": None}], action="Final rule.",
            effective_on="2026-12-24")
    md = render.item_md(item(d, "Lets parties file pleadings electronically; it takes effect December 24, 2026."), SENT)
    assert md.split("  \n")[2] == "Lets parties file pleadings electronically."
    assert md.split("  \n")[1].endswith("effective Dec 24") and "December 24" not in md


# 2026-24114 (fr-transparency lead, sent 2026-11-30): "The Executive Office of the President published a presidential
# document: Protecting the Executive's Privileges ..."
EO = doc("2026-24114", "Presidential Document",
         "Protecting the Executive's Privileges and Enhancing Efficiencies in Federal Contracting", EOP,
         publication_date="2026-11-25", subtype="Executive Order", executive_order_number="14439",
         presidential_document_number="14439")
EO_WHY = ("Requires federal contractors to notify the White House and agencies before answering congressional requests "
          "about their work, and follow instructions on withholding privileged communications.")


def test_an_executive_order_is_named_with_its_number():
    s = render.lead_md(item(EO, EO_WHY), SENT)
    assert s.startswith("The Executive Office of the President published an executive order (EO 14439): Protecting the "
                        "Executive's Privileges and Enhancing Efficiencies in Federal Contracting ([2026-24114](")
    assert "presidential document" not in s
    assert render.facts_line(EO, SENT) == "White House · executive order (EO 14439) · published Nov 25"


def test_the_subject_fallback_still_drops_the_frame():
    top = subject_line.plain(render.lead_md(item(EO, EO_WHY), SENT))
    fb = subject_line.fallback(top)
    assert not fb.startswith("The Executive Office") and "EO 14439" not in fb, fb


@pytest.mark.parametrize("n,subtype,nums,word,verb", [
    ("2026-24113", "Proclamation", {"proclamation_number": "11082", "presidential_document_number": "11082"},
     "proclamation (Proc. 11082)", "published a proclamation (Proc. 11082)"),
    ("2026-24236", "Memorandum", {}, "presidential memorandum", "published a presidential memorandum"),
    ("2026-23349", "Determination", {"presidential_document_number": "2027-03"},
     "presidential determination (No. 2027-03)", "published a presidential determination (No. 2027-03)"),
    ("2026-22688", "Notice", {}, "presidential notice", "published a presidential notice"),
    ("2026-06962", "Presidential Order", {}, "presidential order", "published a presidential order"),
    # an executive order the API gives no number for yet: the kind alone
    ("2026-24114", "Executive Order", {}, "executive order", "published an executive order"),
])
def test_each_presidential_subtype(n, subtype, nums, word, verb):
    d = doc(n, "Presidential Document", "Title", EOP, subtype=subtype, **nums)
    assert render.type_word(d) == word
    assert render.presidential(d)["verb"] == verb
    assert f" {verb}: Title (" in render.lead_md(item(d, "Does something."), SENT)


@pytest.mark.parametrize("subtype", ["Other", None, ""])
def test_a_subtype_not_listed_keeps_the_type_words(subtype):
    d = doc("2026-17372", "Presidential Document", "The National Space Transportation Policy", EOP, subtype=subtype)
    assert render.presidential(d) is None
    assert render.type_word(d) == render.TEXT["type_word"]["Presidential Document"]
    assert f" {render.TEXT['lead_verb']['Presidential Document']}: " in render.lead_md(item(d, "Sets policy."), SENT)


def test_a_rule_is_unchanged():
    d = doc("1", "Rule", "T", NARA, subtype="Executive Order", executive_order_number="1")
    assert render.presidential(d) is None and render.type_word(d) == "rule"
