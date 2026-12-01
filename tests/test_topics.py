"""The topics other than fr-ai: each is selected by --topic, screens its known positives, routine notices and false
hits as expected, and runs on the weekly schedule as its own job.

The screen is checked in a fresh process per topic (FR_TOPIC set), because the package reads a topic's config and
patterns once at import. Fixtures (tests/fixtures/topics/<slug>.json) are documents from the weeks of Oct 5 to
Nov 23, 2026 (fr-transparency: Sep 1 to Nov 27, plus the Jan-Nov 2026 congressional capacity cases, whose metadata
comes from the Hugging Face mirror), as FederalRegister.gov's API returned them; full text is kept only where it
decides the case.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fr_ai import config, run

ROOT = Path(__file__).resolve().parents[1]
NEW = [s for s in config.slugs() if s != "fr-ai"]

SCRIPT = """
import json, sys
from fr_ai import run, screen
out = {}
for e in json.load(open(sys.argv[1])):
    d = e["doc"]
    passed = bool(run.candidates([d]))
    out[d["document_number"]] = "out" if not passed else ("routine" if screen.routine(d) else "email")
print(json.dumps(out))
"""


def screen_in_topic(slug: str, fixture: Path) -> dict:
    env = {**os.environ, "FR_TOPIC": slug, "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    return json.loads(r.stdout)


ROUTINE_SCRIPT = """
import json, sys
from fr_ai import screen
print(json.dumps({e["doc"]["document_number"]: screen.routine(e["doc"]) for e in json.load(open(sys.argv[1]))}))
"""


def test_transparency_technical_changes_go_to_the_full_list(tmp_path):
    """Technical FOIA, records and ethics changes stay out of the fr-transparency email (Abigail, 2026-11-30): a
    title or abstract that says so sends the rule to the full list without a model call. 2026-22463 (Commerce,
    nomenclature) fails the screen, so this calls screen.routine() directly; Claude sees it only as an exploration
    sample, where the pick prompt makes a technical change 'passing'. OGE's 'technical amendments' that raise gift
    thresholds (2026-21997) or rename a component (2026-21059), and the FEC's dollar corrections (2026-22402), still
    go to Claude."""
    docs = json.loads((ROOT / "tests" / "fixtures" / "topics" / "fr-transparency.json").read_text())
    # A title the FULL_LIST_ONLY patterns match keeps their words (OSC's 2026-01142 collection says "No substantive
    # changes" in its abstract; the full list should still say 'Information Collection').
    docs.append({"doc": {"document_number": "X-1", "title": "Agency Information Collection; Request for Public Comment",
                         "abstract": "No substantive changes have been made to the form."}})
    fixture = tmp_path / "docs.json"
    fixture.write_text(json.dumps(docs))
    env = {**os.environ, "FR_TOPIC": "fr-transparency", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", ROUTINE_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    got = json.loads(r.stdout)
    assert got["2026-21851"] == "Change of Address"            # NMB FOIA address update
    assert got["2026-22463"] == "Nomenclature"                 # Commerce official's title, "without making any substantive changes"
    assert got["2026-18353"] == "Technical Amendments"         # FMSHRC Sunshine Act office renamed
    assert got["2026-17815"] == "Technical Amendments"         # FBI whistleblower rules conformed to a reorganization
    assert got["X-1"] == "Information Collection" and got["2026-23203"] == "Information Collection"
    for n in ("2026-21997", "2026-21059", "2026-22402", "2026-22165", "2026-19448"):
        assert got[n] is None, n
    c = config.load("fr-transparency")
    assert "technical" in c["text"]["full_routine"] and "technical" in c["text"]["full_passing"]
    assert "technical change is also 'passing'" in c["pick_system"]


CAPACITY_SCRIPT = """
import json, sys
from fr_ai import run, screen
docs = {e["doc"]["document_number"]: e["doc"] for e in json.load(open(sys.argv[1]))}
out = {n: sorted({h["group"] for h in screen.screen(d)["hits"]}) for n, d in docs.items()}
# a presidential document has no abstract: a bland title still passes on the full text's rare phrases
eo = dict(docs["2026-24114"], title="Enhancing Efficiencies in Federal Contracting", toc_doc=None,
          full_text="Protecting this information from disclosure ... The doctrine of executive privilege ...")
ica = dict(docs["2026-19965"], title="Budget Notice", abstract=None, action=None,
           full_text="pursuant to section 1012 of the Congressional Budget and Impoundment\\nControl Act of 1974")
dam = dict(docs["2026-02599"], full_text="surface impoundments ... the impoundment of water behind the dam")
out["eo_full_text"] = [c["stage"] for c in run.candidates([eo])]
out["ica_full_text"] = [c["stage"] for c in run.candidates([ica])]
out["dam_full_text"] = [c["stage"] for c in run.candidates([dam])]
print(json.dumps(out))
"""


def test_congressional_capacity_cases():
    """The topic widened to the executive branch's side of Congress's power and capacity (2026-11-30), and every
    real case of Jan-Nov 2026 in the Hugging Face mirror is in the fixture: the one Impoundment Control Act special
    message (OMB's rescission proposals, 2026-19965), the one executive order on congressional requests (EO 14439,
    2026-24114), and GAO's and GPO's documents. GAO's nomination calls, its bid protest citation update and GPO's
    Depository Library Council meeting go to the full list only; trade-review "rescissions", fishing "apportionments",
    coal ash "impoundments", an appropriations act named in a dairy rule, a sequestration order, the PAYGO report and
    a Touhy rule stay out."""
    fixture = ROOT / "tests" / "fixtures" / "topics" / "fr-transparency.json"
    env = {**os.environ, "FR_TOPIC": "fr-transparency", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", CAPACITY_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    got = json.loads(r.stdout)
    assert "impoundment" in got["2026-19965"]
    assert "congress_oversight" in got["2026-24114"]
    for n in ("2026-16108", "2026-23866", "2026-23168", "2026-00282", "2026-02937"):
        assert "legislative_agencies" in got[n] and "agency" in got[n], n
    assert "legislative_agencies" in got["2026-03910"]          # FAR collection on the Comptroller General's access
    assert got["eo_full_text"] == ["full_text"] and got["ica_full_text"] == ["full_text"]
    assert got["dam_full_text"] == []
    from fr_ai import facts   # "Government Accountability Office" came out "Office of Government Accountability"
    assert facts.readable("Government Accountability Office") == "Government Accountability Office"
    assert facts.readable("Government Publishing Office") == "Government Publishing Office"
    assert facts.readable("Government Ethics Office") == "Office of Government Ethics"
    c = config.load("fr-transparency")
    assert c["name"] == "Transparency, ethics and congressional capacity in the Federal Register"
    assert c["tag"] == "Transparency, ethics and congressional capacity"
    assert "Impoundment Control Act" in c["scope"] and "Congress.gov" in c["scope"] and "twelve areas" in c["pick_system"]
    # the longer scope made the screen model drop the FEC's dollar correction (2026-22402) 7 times in 10 with its full
    # text, until the screen prompt said small changes to in-scope rules count
    assert "however small" in c["screen_system"]


LISTED_SCRIPT = """
import json, sys
from fr_ai import classify, run, screen
docs = {e["doc"]["document_number"]: e["doc"] for e in json.load(open(sys.argv[1]))}
d = docs["2026-23931"]
hits = screen.screen(d)["hits"] + screen.screen_text(d["full_text"])
thin = {"status": "ok", "include": True, "topic": "Other", "why": "Opens comment on records schedules.", "quote": "",
        "consequence": 2, "centrality": "passing", "problems": [], "source": "claude"}
good = dict(thin, centrality="main", why="Lists schedules from the Central Intelligence Agency and others.")
failed = dict(thin, status="failed checks", source="code", problems=["names not in the document: ['CIA']"])
bare = dict(d, full_text=d["full_text"].split("Schedules Pending")[0])
r = classify.listed(d, thin)
out = {"excerpt": classify.excerpt(d, hits), "thin": r, "good": classify.listed(d, good),
       "failed": classify.listed(d, failed),
       "bare": classify.listed(bare, thin), "other": classify.listed(docs["2026-22165"], thin),
       "full": run.full_list([{"tier": "main", "document_number": "2026-23931", "type": "Notice", "title": "t",
                               "html_url": "u", "agency": "x", "pick": r}], run.dt.date(2026, 11, 23))}
print(json.dumps(out))
"""


def test_records_schedule_notices_are_always_in_the_email():
    """NARA's records schedule notices are the public's comment window before records are destroyed, so each one is
    in the fr-transparency email (Abigail, 2026-11-30). 2026-23931 (Nov 24) came back "too thin" and passing: its
    "Schedules Pending" list starts about 6,100 characters after SUMMARY:, past the excerpt's opening 6,000, and no
    screen hit fell near it (2026-22257 on Nov 2 got its list only because a hit, 'Records Disposition Schedule', sat
    inside it). Now the excerpt always carries the list, and when Claude's sentence still can't be used, code writes
    one from the list and the DATES section."""
    fixture = ROOT / "tests" / "fixtures" / "topics" / "fr-transparency.json"
    env = {**os.environ, "FR_TOPIC": "fr-transparency", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", LISTED_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    got = json.loads(r.stdout)
    # every one of the nine schedules reaches the pick model
    for name in ("Department of Transportation, Budget Records", "Central Intelligence Agency, Rulemaking Records",
                 "United States Capitol Police, Public Affairs Records"):
        assert name in " ".join(got["excerpt"].split()), name
    line = ("Lists 9 proposed records schedules from Department of Transportation, American Battle Monuments "
            "Commission and 7 other agencies; comments are due January 8, 2027.")
    for k in ("thin", "failed"):
        p = got[k]
        assert (p["include"], p["centrality"], p["source"], p["why"]) == (True, "main", "list", line), k
        assert p["quote"] == "We must receive responses on the schedules listed in this notice by January 8, 2027"
    assert got["good"]["source"] == "claude" and got["good"]["why"].startswith("Lists schedules from the Central")
    assert got["bare"]["why"] == "Lists proposed records schedules from federal agencies, open for public comment."
    assert got["other"]["centrality"] == "passing"             # only records schedule notices are always listed
    assert "with a sentence written by code" in got["full"]


COLLECTIONS = {
    # new collections: to Claude (routine() is None)
    "fr-workforce": {"2026-19042": None, "2026-13443": None, "2026-21375": None, "2026-21378": None,
                     "2026-21380": None, "2026-13804": None,
                     # renewals of approved collections: full list only, with the title's words. IHS's reinstatement
                     # of 0917-0028 calls itself "a new information collection" in its summary; its type field says
                     # "Reinstatement, without revision" (fr-pra's is_new, 2026-12-01)
                     "2026-22224": "Information Collection", "2026-21374": "Information Collection",
                     "2026-24111": "Information Collection", "2026-23760": "Information Collection",
                     "2026-23044": "Information Collection", "2026-23468": "Information Collection",
                     # OPM's own Privacy Act notice goes to Claude (test_workforce_privacy_act_notices)
                     "2026-22837": None, "2026-22813": "Performance Review Boards"},
    "fr-nuclear": {"2026-20354": None, "2026-04527": None,
                   "2026-02684": None,   # FEMA: "existing information collection in use without an OMB control number"
                   "2026-21631": "Information Collection", "2026-24158": "Information Collection",
                   "2026-21373": "Information Collection"},
    "fr-transparency": {"2026-21765": None, "2026-04300": None,
                        "2026-21229": "Information Collection", "2026-21262": "Information Collection",
                        "2026-22672": "Information Collection", "2026-23203": "Information Collection",
                        "2026-03910": "Submission for OMB Review"},
    "fr-privacy": {"2026-22129": "Information Collection"},
}


@pytest.mark.parametrize("slug", sorted(COLLECTIONS))
def test_new_information_collections_reach_claude(slug):
    """An information collection notice went to the full list on its title alone, so a new OPM survey (the Annual
    Employee Survey that replaced FEVS, 2026-19042) never reached Claude for fr-workforce, nor ICE's new FOIA request
    form (2026-21765) for fr-transparency, nor NRC's Sunset Rule collection (2026-20354) for fr-nuclear (2026-12-01).
    Now only a renewal of an approved collection (fr-pra's test) goes to the full list without a model call."""
    fixture = ROOT / "tests" / "fixtures" / "topics" / f"{slug}.json"
    env = {**os.environ, "FR_TOPIC": slug, "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", ROUTINE_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    got = json.loads(r.stdout)
    want = COLLECTIONS[slug]
    assert {n: got[n] for n in want} == want


def test_a_new_collection_still_obeys_the_other_title_patterns(tmp_path):
    """A new collection whose title also names something the topic leaves out (fr-transparency: Privacy Act notices,
    which are fr-privacy's) still goes to the full list on that pattern."""
    doc = {"document_number": "X-2", "type": "Notice", "abstract": "", "action": "",
           "title": "Agency Information Collection Activities: Privacy Act Request Form",
           "full_text": "OMB Control Number: 1234-NEW. Type of Review: New collection."}
    fixture = tmp_path / "docs.json"
    fixture.write_text(json.dumps([{"doc": doc}]))
    env = {**os.environ, "FR_TOPIC": "fr-transparency", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", ROUTINE_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    assert json.loads(r.stdout)["X-2"] == "Privacy Act"


def routine_in_topic(slug: str, docs: list[dict], tmp_path: Path) -> dict:
    fixture = tmp_path / f"{slug}.json"
    fixture.write_text(json.dumps([{"doc": d} for d in docs]))
    env = {**os.environ, "FR_TOPIC": slug, "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-c", ROUTINE_SCRIPT, str(fixture)], env=env, capture_output=True, text=True,
                       check=True)
    return json.loads(r.stdout)


def test_workforce_privacy_act_notices():
    """OPM's Privacy Act notices went to the full list on their title alone, so Claude never read OPM's systems of
    records on the workforce's own records (2026-12-01). Now OPM's go to Claude: the Annual Employee Survey system
    (2026-22837) and a matching program with Treasury (2026-17369). Another agency's that passes the screen stays on
    the full list: MSPB's appeals system (2025-16313), SSA's FECA match (2026-23591), DOL's FECA system (2026-09081)."""
    got = screen_in_topic("fr-workforce", ROOT / "tests" / "fixtures" / "topics" / "fr-workforce.json")
    assert {n: got[n] for n in ("2026-22837", "2026-17369")} == {"2026-22837": "email", "2026-17369": "email"}
    assert {n: got[n] for n in ("2025-16313", "2026-23591", "2026-09081")} == dict.fromkeys(
        ("2025-16313", "2026-23591", "2026-09081"), "routine")


# Real notices from the week of Nov 16, 2026 that are not about nuclear energy (abstracts as the API gives them,
# shortened). They fail the fr-nuclear screen; routine() is what would decide if they passed.
OFF_TOPIC = [
    {"document_number": "2026-23375", "type": "Notice", "title": "National Library of Medicine; Notice of Meeting",
     "abstract": None, "action": None, "agency_names": ["Health and Human Services Department", "National Institutes of Health"]},
    {"document_number": "2026-23359", "type": "Notice", "title": "Sunshine Act Meeting Notice", "abstract": None,
     "action": None, "agency_names": ["Energy Department", "Federal Energy Regulatory Commission"]},
    {"document_number": "2026-23616", "type": "Notice", "title": "Privacy Act of 1974; Matching Program",
     "action": "Notice of a new matching program.", "agency_names": ["Education Department"],
     "abstract": "This matching program will support the U.S. Department of Education (ED) and the Department of War "
                 "(DoW) in meeting the requirements set forth in Section 559(b) of the Servicemember Quality of Life "
                 "Improvement and National Defense Authorization Act for Fiscal Year 2025"},
]


def test_nuclear_meeting_and_privacy_act_notices_must_be_nuclear(tmp_path):
    """fr-nuclear sent any meeting, Sunshine Act or Privacy Act notice that passed the screen to the full list as
    routine, without Claude, whatever it was about (2026-12-01). Now only nuclear ones: from NRC or the Nuclear Waste
    Technical Review Board, with a nuclear subject in the title (the FERC-NRC joint meeting, 2026-21434; Commerce's
    Civil Nuclear Trade Advisory Committee, 2025-01847), or from DOE with one in the abstract (the Defense Production
    Act meetings on nuclear fuel, 2026-03687; the Office of Nuclear Incident Response system, 2026-05690). Another
    agency's goes to Claude. No such notice passed the screen from Jan 2025 to Nov 2026, so the passing case below is
    made up: a real NIH meeting notice with "nuclear" added to its abstract."""
    got = screen_in_topic("fr-nuclear", ROOT / "tests" / "fixtures" / "topics" / "fr-nuclear.json")
    for n in ("2026-20438", "2026-21434", "2026-05690", "2026-03687", "2025-01847", "2026-23013", "2026-21776"):
        assert got[n] == "routine", n
    assert routine_in_topic("fr-nuclear", OFF_TOPIC, tmp_path) == dict.fromkeys(
        (d["document_number"] for d in OFF_TOPIC), None)
    made_up = {**OFF_TOPIC[0], "document_number": "X-3",
               "abstract": "The meeting will discuss nuclear medicine imaging research."}
    fixture = tmp_path / "made_up.json"
    fixture.write_text(json.dumps([{"expect": "email", "doc": made_up}]))
    assert screen_in_topic("fr-nuclear", fixture) == {"X-3": "email"}


def test_the_new_topics():
    assert sorted(NEW) == ["fr-nuclear", "fr-permitting", "fr-pra", "fr-privacy", "fr-transparency", "fr-workforce"]


@pytest.mark.parametrize("slug", NEW)
def test_screen_known_cases(slug):
    fixture = ROOT / "tests" / "fixtures" / "topics" / f"{slug}.json"
    got = screen_in_topic(slug, fixture)
    want = {e["doc"]["document_number"]: e["expect"] for e in json.loads(fixture.read_text())}
    wrong = {n: (want[n], got.get(n)) for n in want if got.get(n) != want[n]}
    assert not wrong, f"(expected, got): {wrong}"


@pytest.mark.parametrize("slug", NEW)
def test_topic_config_is_complete(slug):
    c = config.load(slug)
    p = config.topic_patterns(slug)
    for name in ("GROUPS", "AGENCIES", "RINS", "FULL_TEXT", "EXPLORE", "EXPLORE_SAMPLE", "CONTROL_SAMPLE",
                 "PROMOTE_MIN_HITS", "PROMOTE_MIN_RATE", "PROMOTE_WEEKS", "EMAIL_MAX_EXPLORED", "FULL_LIST_ONLY"):
        assert hasattr(p, name), name
    assert set(c["text"]) >= set(config.load("fr-ai")["text"]) | {"full_routine", "full_repeat"}
    assert c["lists_dir"] == f"lists/{slug}" and c["exploration_log"] == f"exploration/{slug}.csv"
    assert c["topics"] and c["tag"] != config.load("fr-ai")["tag"] and c["name"] != config.load("fr-ai")["name"]
    # the full list's words for each screen group live in the yaml, not the patterns module
    assert set(c["group_words"]) == set(p.GROUPS) and not hasattr(p, "GROUP_WORDS")


def test_fr_ai_is_the_default():
    env = {k: v for k, v in os.environ.items() if k != "FR_TOPIC"}
    env["PYTHONPATH"] = str(ROOT / "src")
    r = subprocess.run([sys.executable, "-c", "from fr_ai import config, run; print(config.SLUG, run.SLUG, run.TOPIC)"],
                       env=env, capture_output=True, text=True, check=True)
    assert r.stdout.split()[:2] == ["fr-ai", "fr-ai"]


def test_cli_rejects_unknown_topic(capsys):
    from fr_ai import cli
    old = os.environ.get("FR_TOPIC")
    try:
        assert cli.main(["--topic", "fr-nope", "--week", "2026-11-16", "--no-llm"]) == 2
    finally:
        os.environ.pop("FR_TOPIC", None) if old is None else os.environ.__setitem__("FR_TOPIC", old)


def test_run_refuses_a_topic_it_did_not_load():
    with pytest.raises(SystemExit):
        run.main(["--topic", "fr-nuclear", "--week", "2026-11-16", "--no-llm"])


def notice(n, date, title="SMR, LLC; Palisades SMR, LLC; Pioneer Units 1 and 2; Receipt of Construction Permit Application",
           dockets=("Docket Nos. 50-616 and 50-617", "NRC-2026-0265"), typ="Notice"):
    return {"doc": {"document_number": n, "publication_date": date, "title": title, "type": typ,
                    "docket_ids": list(dockets)}}


def test_repeats_only_within_the_week():
    """NRC ran the same application notice on Nov 10 and Nov 17, 2026 (2026-22884, 2026-23355). Each email stands
    alone (Abigail, 2026-11-29), so the Nov 17 one is listed again; only a repeat within the same week shows once."""
    cands = [notice("2026-23355", "2026-11-17"),
             notice("2026-23400", "2026-11-19"),                                   # same notice twice in one week
             notice("2026-23401", "2026-11-19", title="Other Plant; License Amendment Application"),
             notice("C1-2026-21030", "2026-11-12", typ="Rule"),                   # a correction: never a repeat
             {"doc": {"document_number": "2026-23236", "title": "Sunshine Act Meetings", "type": "Notice",
                      "docket_ids": ["NRC-2026-0001"], "publication_date": "2026-11-17"}, "routine": "Sunshine Act"}]
    run.mark_repeats(cands)
    rep = {c["doc"]["document_number"]: c.get("repeat_of") for c in cands}
    assert rep["2026-23355"] is None                                               # an earlier week never counts
    assert rep["2026-23400"] == {"document_number": "2026-23355", "publication_date": "2026-11-17"}
    assert rep["2026-23401"] is None and rep["C1-2026-21030"] is None and rep["2026-23236"] is None


def test_full_list_says_why_a_document_is_left_out():
    T = {"full_title": "# {week}", "full_routine": "R {match}", "full_repeat": "P {date} {number}"}
    old = run.render.TEXT
    run.render.TEXT = T
    try:
        out = run.full_list([
            {"tier": "main", "document_number": "A", "type": "Notice", "title": "t", "html_url": "u", "agency": "x",
             "routine": "Sunshine Act"},
            {"tier": "main", "document_number": "B", "type": "Notice", "title": "t", "html_url": "u", "agency": "x",
             "repeat_of": {"document_number": "Z", "publication_date": "2026-11-10"}}], dt.date(2026, 11, 16))
    finally:
        run.render.TEXT = old
    assert "R Sunshine Act." in out and "P Nov 10 Z." in out


def test_schedule_runs_every_topic_each_in_its_own_job():
    """Scheduled runs build and send every topic, one matrix job each (each sends to its own tag); one failing
    doesn't cancel the others; SEND_ENABLED gates sends exactly as before; dispatches run the chosen topic only."""
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "fr-ai-weekly.yml").read_text())
    on = wf[True] if True in wf else wf["on"]   # PyYAML reads the key `on` as True
    assert list(on) == ["workflow_dispatch"]   # no GitHub schedule: only the Worker's dispatch starts the run
    job = wf["jobs"]["week"]
    assert job["env"]["TOPIC"] == "${{ matrix.topic }}"
    strat = job["strategy"]
    assert strat["fail-fast"] is False
    m = strat["matrix"]["topic"].replace(" ", "")
    sched = m.split("fromJSON('", 1)[1].split("')", 1)[0]
    assert m.startswith("${{(github.event_name=='schedule'||inputs.scheduled)&&fromJSON('")   # or the Worker's dispatch
    # a topic with `scheduled: false` in its yaml is dispatch-only (awaiting approval): listed as an option, not scheduled
    scheduled = [s for s in config.slugs() if config.load(s).get("scheduled", True)]
    assert sorted(json.loads(sched)) == scheduled and json.loads(sched)[0] == "fr-ai"
    assert "||fromJSON(format('[\"{0}\"]',inputs.topic||'fr-ai'))}}" in m
    assert on["workflow_dispatch"]["inputs"]["topic"]["default"] == "fr-ai"
    assert set(on["workflow_dispatch"]["inputs"]["topic"]["options"]) == set(config.slugs())
    steps = job["steps"]
    build = next(s for s in steps if s.get("name") == "Build the week")["with"]
    assert 'fr-ai --topic "$TOPIC"' in build["run"]
    assert build["send-enabled"] == "${{ vars.SEND_ENABLED }}"   # send-mode: a scheduled run sends only when "true"
    keep = next(s for s in steps if s.get("name") == "Keep the email and log")
    assert keep["with"]["name"] == "${{ env.TOPIC }}-${{ github.run_id }}"   # one artifact per topic
    save = next(s for s in steps if s.get("name") == "Save sent editions and the exploration log")
    assert "github.ref == 'refs/heads/main'" in save["if"]
