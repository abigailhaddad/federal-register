"""Fixes from Abigail's review of the Nov 16 example editions (2026-11-30), one test per point. Documents are as
FederalRegister.gov's API returned them (agencies, action, dates, effective_on, comments_close_on), trimmed."""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from fr_ai import classify, config, facts, llm, render, run

ROOT = Path(__file__).resolve().parents[1]
SENT = dt.date(2026, 11, 30)
WEEK = dt.date(2026, 11, 16)

DOD = [{"name": "Defense Department", "raw_name": "DEPARTMENT OF DEFENSE", "id": 103, "parent_id": None},
       {"name": None, "raw_name": "Office of the Secretary", "id": None, "parent_id": None}]
HHS_CMS = [{"name": "Health and Human Services Department", "raw_name": "DEPARTMENT OF HEALTH AND HUMAN SERVICES",
            "id": 221, "parent_id": None},
           {"name": None, "raw_name": "Centers for Medicare & Medicaid Services.", "id": None, "parent_id": None}]
NRC = [{"name": "Nuclear Regulatory Commission", "raw_name": "NUCLEAR REGULATORY COMMISSION", "id": 383, "parent_id": None}]
BIS = [{"name": "Commerce Department", "id": 54, "parent_id": None},
       {"name": "Industry and Security Bureau", "id": 241, "parent_id": 54}]

C1_TEXT = """DEPARTMENT OF DEFENSE

Office of the Secretary

[Docket ID: DOD-2026-OS-2215]

Privacy Act of 1974; Matching Program

Correction

    In notice document 2026-20951 beginning on page 65198 in the issue
of Wednesday, October 14, 2026, make the following correction:
    On page 65199, in the first column, in the DATES section, in the
second line, ``December 14, 2026'' should read ``November 13, 2026''.

[FR Doc. C1-2026-20951 Filed 11-13-26; 8:45 am]"""
CORRECTED_20951 = {
    "document_number": "2026-20951", "publication_date": "2026-10-14", "title": "Privacy Act of 1974; Matching Program",
    "action": "Notice of a new matching program.",
    "abstract": "... DoD, including its component Defense Health Agency (DHA), is establishing a new matching program "
                "consisting of the computerized comparison of its system of records for the Military Health "
                "Benefits--TRICARE West Region Program (West) program with the Do Not Pay (DNP) Working System, which "
                "is administered by Treasury's Bureau of the Fiscal Service.",
    "dates": "Comments will be accepted on or before December 14, 2026. This proposed action will be effective the day "
             "following the end of the comment period ...",
    "comments_close_on": "2026-12-14", "effective_on": None}


def doc(n, typ, title, agencies, **kw):
    d = {"document_number": n, "type": typ, "title": title, "agencies": agencies,
         "agency_names": [a.get("name") or a.get("raw_name") for a in agencies], "publication_date": "2026-11-17",
         "html_url": f"https://www.federalregister.gov/d/{n}", "comments_close_on": None, "effective_on": None,
         "action": None, "dates": None, "full_text": "", "abstract": "", "docket_ids": [], "regulation_id_numbers": []}
    d.update(kw)
    return d


def c1():
    return doc("C1-2026-20951", "Notice", "Privacy Act of 1974; Matching Program", DOD, publication_date="2026-11-16",
               full_text=C1_TEXT, correction_of="https://www.federalregister.gov/api/v1/documents/2026-20951",
               corrects=CORRECTED_20951)


def dfr():   # 2026-23343
    return doc("2026-23343", "Rule", "Advisory Committee on Reactor Safeguards Functions", NRC,
               action="Direct final rule.", effective_on="2027-02-01", comments_close_on="2026-12-17",
               dates="The final rule is effective on February 1, 2027, unless significant adverse comments are "
                     "received. Comments must be submitted ... by 11:59 p.m. eastern time on December 17, 2026.",
               docket_ids=["NRC-2025-0974"], regulation_id_numbers=["3150-AL43"],
               full_text="SUMMARY: The NRC is amending its regulations to limit the functions of the Advisory "
                         "Committee on Reactor Safeguards to those required by statute.")


def proposed():   # 2026-23342
    return doc("2026-23342", "Proposed Rule", "Advisory Committee on Reactor Safeguards Functions", NRC,
               action="Proposed rule.", comments_close_on="2026-12-17", docket_ids=["NRC-2025-0974"],
               regulation_id_numbers=["3150-AL43"],
               full_text="SUMMARY: The NRC is proposing to amend its regulations to limit the functions of the "
                         "Advisory Committee on Reactor Safeguards to those required by statute.")


def ifr():   # 2026-23529
    return doc("2026-23529", "Rule", "Addressing Remote Access to Advanced Semiconductors", BIS,
               action="Interim final rule.", publication_date="2026-11-19", effective_on="2026-11-19",
               comments_close_on="2027-01-19", dates="Effective date: This rule is effective November 19, 2026.")


def item(d, why="Limits the committee to the reviews the statute requires.", **kw):
    return {"doc": d, "pick": {"why": why, "quote": "", "consequence": 3, "centrality": "main", "source": "claude"}, **kw}


def lead(it):
    return render.body([it], WEEK, SENT, True, "m").split("\n\n")[1]


# 1. corrections: the model sees the corrected document and the correction's publication date, and the rule is in
#    every topic's pick prompt
def test_correction_prompt_carries_the_corrected_document():
    h = classify.header(c1())
    assert "Published: 2026-11-16" in h
    assert "corrects document 2026-20951, published 2026-10-14" in h
    assert "Do Not Pay" in h and "Comments will be accepted on or before December 14, 2026" in h


def test_correction_sentence_may_name_the_corrected_program():
    p = classify.Pick(include=True, topic="Other", centrality="main", says_what_it_does=True, consequence=1,
                      why="Moves the comment deadline for the TRICARE West match with Do Not Pay from December 14 "
                          "to November 13, 2026, before this correction was published.",
                      quote="``December 14, 2026'' should read ``November 13, 2026''")
    assert classify.check_pick(p, c1()) == []
    bare = {k: v for k, v in c1().items() if k != "corrects"}
    assert any("names not in the document" in x for x in classify.check_pick(p, bare))


@pytest.mark.parametrize("slug", config.slugs())
def test_every_topic_pick_prompt_has_the_correction_and_wording_rules(slug):
    c = config.load(slug)
    assert "which field the correction changes" in c["pick_system"]
    assert "before the correction's own publication date" in c["pick_system"]
    why = c["pick_fields"]["why"]
    assert "Country" in why and "Group D:5" in why and "six or fewer countries" in why
    assert "the AI Diffusion Rule" in why
    assert "Spell out every acronym the first time it appears, even a well-known one" in why
    assert "Resource Conservation and Recovery Act (RCRA)" in why and "National Environmental Policy Act (NEPA)" in why
    assert "term the document doesn't use" in why
    assert "Leave out the effective date and the comment deadline" in why   # the lead and line give them


# 2. agency names
def test_raw_name_after_its_department_is_its_component():
    d = doc("2026-23237", "Notice", "Privacy Act of 1974; Matching Program", HHS_CMS)
    assert facts.agency_long(d) == "HHS's Centers for Medicare & Medicaid Services"
    assert facts.agency_short(d) == "CMS"
    it = item(d, why="Creates a match of Education enrollment records.")
    assert lead(it).startswith("HHS's Centers for Medicare & Medicaid Services published a notice: ")


def test_names_take_the_article():
    assert facts.agency_long(doc("1", "Notice", "T", DOD)) == "the Defense Department"
    hhs = [{"name": "Health and Human Services Department", "id": 221, "parent_id": None}]
    assert facts.agency_long(doc("1", "Notice", "T", hhs)) == "the Health and Human Services Department"
    eop = [{"name": "Executive Office of the President", "id": 538, "parent_id": None}]
    assert lead(item(doc("1", "Notice", "T", eop))).startswith("The Executive Office of the President published")
    ssa = [{"name": "Social Security Administration", "id": 470, "parent_id": None}]
    assert facts.agency_long(doc("1", "Notice", "T", ssa)) == "the Social Security Administration"
    assert facts.agency_long(doc("1", "Rule", "T", BIS)) == "Commerce's Bureau of Industry and Security"


def test_defense_department_is_named_as_the_agency_list_names_it():
    assert facts.api_names("Matches Department of War (DoW) records") == "Matches Department of Defense (DoD) records"
    assert facts.api_names("Dow Jones") == "Dow Jones"


# 4. dates: the year when a date is before publication or in another year; the lead and the lines agree
def test_effective_date_before_publication_shows_the_year():
    d = doc("1", "Rule", "T", NRC, publication_date="2026-11-17", effective_on="2026-08-24")
    assert "took effect Aug 24, 2026" in render.facts_line(d, SENT)
    d2 = doc("1", "Rule", "T", NRC, publication_date="2026-11-17", effective_on="2026-12-17")
    assert "effective Dec 17 " in render.facts_line(d2, SENT) + " "


def test_lead_and_line_write_dates_alike():
    it = item(dfr())
    line = render.facts_line(it["doc"], SENT)
    assert "effective Feb 1, 2027" in line and "comments due Dec 17" in line
    assert "Feb 1, 2027" in lead(it) and "Dec 17" in lead(it)


# 5. the lead: the kind of rule from the action line, every date, the companion folded in
def test_direct_final_rule_lead():
    s = lead(item(dfr()))
    assert s.startswith("The Nuclear Regulatory Commission issued a direct final rule: ")
    assert s.endswith(" It takes effect Feb 1, 2027 unless adverse comments received by Dec 17 lead the agency to "
                      "withdraw it.")
    assert "NRC · direct final rule · published Nov 17" in render.facts_line(dfr(), SENT)


def test_interim_final_rule_lead_keeps_its_dates_even_with_numbers_in_the_sentence():
    s = lead(item(ifr(), why="Requires licenses for chips going to data centers serving Country Group D:5 companies."))
    assert s.startswith("Commerce's Bureau of Industry and Security issued an interim final rule: ")
    assert s.endswith(" It took effect Nov 19. Comments are due Jan 19, 2027.")


def test_action_kind_needs_the_whole_action_line():
    assert render.action_kind({"action": "Interim final rule; request for comments."})["word"] == "interim final rule"
    assert render.action_kind({"action": "Interim final rule with request for comments."}) is not None
    assert render.action_kind({"action": "Direct final rule; withdrawal."}) is None
    assert render.action_kind({"action": "Final rule; delay of effective date."}) is None
    assert render.type_word({"type": "Rule", "action": "Final rule."}) == "rule"


def fake_parse(model, cls, system, user, ledger, purpose, max_tokens, effort):
    ledger.add(model, SimpleNamespace(input_tokens=10, output_tokens=10), purpose)
    if cls is classify.Screen:
        return classify.Screen(relevant=True, reason="ok")
    text = user.split("Document text (summary and passages around the matches):\n", 1)[1]
    return classify.Pick(says_what_it_does=True, include=True, topic="Other", centrality="main", consequence=3,
                         why="Limits the committee to the reviews the statute requires.",
                         quote=" ".join(text.split()[:10]))


def test_companion_proposed_rule_is_folded_into_its_direct_final_rule(monkeypatch):
    monkeypatch.setattr(llm, "parse", fake_parse)
    cands = [{"doc": dfr()}, {"doc": proposed()}]
    run.mark_companions(cands)
    assert cands[1]["companion_of"]["document_number"] == "2026-23343"
    assert cands[0]["companion"]["document_number"] == "2026-23342"
    it = item(dfr(), companion=proposed())
    b = render.body([it], WEEK, SENT, True, "m")
    assert b.count("[2026-23342](") == 1 and "A companion proposed rule ([2026-23342](" in b
    line = render.facts_line(dfr(), SENT, proposed())
    assert line.endswith("companion proposed rule [2026-23342](https://www.federalregister.gov/d/2026-23342)")
    other = proposed() | {"docket_ids": ["NRC-2099-0001"], "regulation_id_numbers": []}
    cands = [{"doc": dfr()}, {"doc": other}]
    run.mark_companions(cands)
    assert "companion_of" not in cands[1]


# 7. a rule only part of which takes effect on its effective date (2026-23385: 52 of its 68 amendatory instructions
#    are delayed indefinitely)
def test_rule_effective_in_part():
    d = doc("2026-23385", "Rule", "Modernizing the Commission's National Environmental Policy Act Rules",
            [{"name": "Federal Communications Commission", "id": 161, "parent_id": None}], action="Final rule.",
            effective_on="2026-12-17",
            dates="These rules are effective December 17, 2026, except for instruction 2 (Sec. 1.61), ... and "
                  "instruction 68 (Sec. 101.1523), which are delayed indefinitely.")
    assert lead(item(d)).endswith(" Parts of it take effect Dec 17; the rest are delayed indefinitely.")
    assert "partly effective Dec 17" in render.facts_line(d, SENT)


# 6. methods pages
@pytest.mark.parametrize("slug", config.slugs())
def test_methods_first_line_names_the_week(slug):
    # until 2026-12-01 "the week named in the subject line"; subjects no longer carry a date
    first = (ROOT / "methods" / f"{slug}.md").read_text().splitlines()[0]
    assert first.startswith("Federal Register documents published in the Monday-to-Sunday week before each email ")


# 7. fr-privacy: the entry's title names the program or system Claude found; checked like the sentence
PRIVACY = """
import json, sys
from fr_ai import classify, render
d = json.loads(sys.argv[1])
p = {"why": "Creates a match.", "quote": "", "consequence": 2, "centrality": "main", "source": "claude",
     "name": "TRICARE West payments against the Do Not Pay system"}
pk = classify.Pick(include=True, topic=classify.TOPICS[0], centrality="main", says_what_it_does=True, consequence=1,
                   why="Moves the comment deadline from December 14 to November 13, 2026.",
                   quote="in the first column, in the DATES section, in the second line", name="TRICARE West payments against the Do Not Pay system")
bad = pk.model_copy(update={"name": "Medicare Advantage payments against the Do Not Pay system"})
print(json.dumps([render.head(d, p), render.head(d), classify.check_pick(pk, d), classify.check_pick(bad, d)]))
"""


def test_privacy_label_names_the_program():
    env = {**os.environ, "FR_TOPIC": "fr-privacy", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", PRIVACY, json.dumps(c1())], env=env, capture_output=True, text=True,
                       check=True)
    named, plain, ok, bad = json.loads(r.stdout)
    assert named.endswith(") Matching Program: TRICARE West payments against the Do Not Pay system")
    assert plain.endswith(") Privacy Act of 1974; Matching Program")
    assert ok == [] and any("Medicare" in x for x in bad)


# The API's comments_close_on is shown only when the document's DATES text gives that date as a deadline for comments or
# responses (2026-24107: applications may be submitted BEGINNING November 30, 2026; the API calls it the comment date).
def test_opening_date_is_not_a_comment_deadline():
    d = doc("2026-24107", "Notice", "American SI Exports Program; On-Demand Consortia for Specific Foreign Opportunities",
            BIS, publication_date="2026-11-27", comments_close_on="2026-11-30",
            dates="Applications for designation under the On-Demand Consortia pathway may be submitted beginning "
                  "November 30, 2026. The Department",
            full_text="SUMMARY: ...\nDATES: Applications for designation under the On-Demand Consortia pathway may "
                      "be submitted beginning November 30, 2026.\n\nADDRESSES: ...")
    c, note = facts.comment_deadline(d)
    assert c is None and "not given as a comment or response deadline" in note
    assert "comments" not in render.facts_line(d, SENT) and "Comments" not in lead(item(d))


@pytest.mark.parametrize("number,api,dates,shown", [
    # normal deadlines keep working
    ("2026-23343", "2026-12-17", "DATES: The final rule is effective on February 1, 2027, unless significant adverse "
     "comments are received. Comments must be submitted electronically using https://www.regulations.gov by 11:59 p.m. "
     "eastern time on December 17, 2026.", "2026-12-17"),
    ("2026-23529", "2027-01-19", "DATES: Effective date: This rule is effective November 19, 2026. Comment due date: "
     "Comments on the revisions and additions in this rule must be received by BIS no later than January 19, 2027.",
     "2027-01-19"),
    ("2026-20766", "2026-12-08", "DATES: Anyone with knowledge that any of the dates as published (see SUPPLEMENTARY "
     "INFORMATION) are incorrect may submit either electronic or written comments and ask for a redetermination by "
     "December 8, 2026.", "2026-12-08"),
    # the API's date is another date in the DATES text
    ("2026-18289", "2026-09-15", "DATES: Comments must be received on or before September 14, 2026. The contractor's "
     "and subcontractors' access to information collected under the CAA, APPS, AIM will begin on September 15, 2026.",
     None),
    ("2026-22533", "2026-12-04", "DATES: Submit nominations on or before December 4, 2026.", None),
])
def test_deadline_needs_the_dates_text(number, api, dates, shown):
    d = doc(number, "Notice", "T", NRC, publication_date="2026-08-14", comments_close_on=api, full_text=dates + "\n\nADDRESSES: x")
    assert facts.comment_deadline(d)[0] == shown


def test_api_dates_line_cut_short_keeps_the_deadline():
    # without full text, the API's dates line for 2026-23529 stops after the effective date: nothing to rule it out
    assert facts.comment_deadline(ifr())[0] == "2027-01-19"


def test_acronym_in_parentheses_does_not_count_toward_the_length():
    why = ("Proposes revised National Environmental Policy Act (NEPA) procedures under Directive 023, replacing the 2014 "
           "procedures and opening public comment on the draft directive for its review.")
    assert len(why.split()) == 26
    d = doc("2026-23515", "Notice", "Notice of Revised National Environmental Policy Act Implementing Procedures",
            [{"name": "Homeland Security Department", "id": 227, "parent_id": None}],
            full_text=why + " ccc")
    p = classify.Pick(include=True, topic=classify.TOPICS[0], centrality="main", says_what_it_does=True,
                      consequence=2, why=why, quote=why[:80].rsplit(" ", 1)[0])
    assert not any("longer than 25" in x for x in classify.check_pick(p, d))


# A date Claude's sentence already gives isn't said again in the lead (2026-23732, fr-workforce, Nov 20)
def test_lead_does_not_repeat_a_date_the_sentence_gives():
    opm = [{"name": "Personnel Management Office", "id": 1, "parent_id": None}]
    d = doc("2026-23732", "Rule", "Updates and Amendments to the Civil Service Rules", opm, action="Final rule.",
            publication_date="2026-11-20", effective_on="2026-10-13")
    s = lead(item(d, why="Confirms the rule removing or updating obsolete Civil Service Rules provisions took effect "
                         "October 13, 2026, after four comments, none significant and adverse."))
    assert "took effect October 13, 2026" in s and "It took effect" not in s and "Oct 13" not in s
    assert lead(item(d, why="Removes obsolete Civil Service Rules provisions.")).endswith(" It took effect Oct 13, 2026.")
    # a closing clause that only gives the deadline comes off, and the lead's own dates give it (2026-12-01: said once)
    s = lead(item(dfr(), why="Cuts the committee's functions; comments are due December 17, 2026."))
    assert s.endswith("Cuts the committee's functions. It takes effect Feb 1, 2027 unless adverse comments received by "
                      "Dec 17 lead the agency to withdraw it.")
    assert "December 17" not in s and s.count("Dec 17") == 1


# No comments_close_on in the API: the deadline comes from a DATES sentence that asks for comments, sets a deadline
# right before the date, doesn't open on it, and is the only such date (2026-23620, FMCS Go.gov, Nov 20)
@pytest.mark.parametrize("number,dates,shown", [
    ("2026-23620", "DATES: This system of records will be effective without further notice on December 21, 2026 unless "
     "otherwise revised pursuant to comments received. New routine uses will be effective on December 21, 2026. "
     "Comments must be received on or before December 21, 2026.", "2026-12-21"),
    ("2026-20838", "DATES: ATF encourages comments on this information collection. You may submit written comments "
     "until midnight on December 14, 2026.", "2026-12-14"),
    # an effective date with "unless ... comments" is not a deadline
    ("2026-20827", "DATES: This modified system of records will go into effect without further notice on October 13, "
     "2026, unless otherwise revised pursuant to comments received.", None),
    # objections and hearing requests are not comments
    ("2026-23667", "DATES: This rule is effective on November 20, 2026. Objections and requests for hearings must be "
     "received on or before January 19, 2027.", None),
    # two deadlines: left out
    ("2026-21948", "DATES: Comments on the budget must be received on or before November 12, 2026. Written statements "
     "must be received on or before November 30, 2026.", None),
    ("2026-24107", "DATES: Comments may be submitted beginning November 30, 2026.", None),
])
def test_deadline_from_dates_when_the_api_has_none(number, dates, shown):
    d = doc(number, "Notice", "T", NRC, publication_date="2026-09-20", full_text=dates + "\n\nADDRESSES: x")
    c, note = facts.comment_deadline(d)
    assert c == shown
    if shown:
        assert "used " + shown in note and f"comments due {render.when(shown, d)}" in render.facts_line(d, SENT)
