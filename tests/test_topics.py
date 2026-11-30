"""The topics other than fr-ai: each is selected by --topic, screens its known positives, routine notices and false
hits as expected, and runs on the weekly schedule as its own job.

The screen is checked in a fresh process per topic (FR_TOPIC set), because the package reads a topic's config and
patterns once at import. Fixtures (tests/fixtures/topics/<slug>.json) are documents from the weeks of Oct 5 to
Nov 23, 2026 (fr-transparency: Sep 1 to Nov 27), as FederalRegister.gov's API returned them; full text is kept only
where it decides the case.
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
    assert on["schedule"] == [{"cron": "0 14 * * 1"}]
    job = wf["jobs"]["week"]
    assert job["env"]["TOPIC"] == "${{ matrix.topic }}"
    strat = job["strategy"]
    assert strat["fail-fast"] is False
    m = strat["matrix"]["topic"].replace(" ", "")
    sched = m.split("fromJSON('", 1)[1].split("')", 1)[0]
    assert m.startswith("${{github.event_name=='schedule'&&fromJSON('")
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
