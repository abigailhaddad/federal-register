"""The subject line (2026-12-01): the topic's readable name and a short, checked version of the top item, never a date;
the name alone when no item leads. congress_common.subject writes and checks it; here: that it gets this email's lead."""
import datetime as dt
import re

import pytest
from congress_common import subject as S

from fr_ai import render, run

from test_readability import SENT, doc, item

START = dt.date(2026, 11, 16)
BIS = item(doc())                     # BIS rule on remote access to advanced semiconductors (the fixture's default)


def test_written_from_the_lead_the_email_shows():
    top = render.top_text([BIS], SENT)
    lead = render.body([BIS], START, SENT, True, "m").split("**Top item**\n\n", 1)[1].split("\n\n", 1)[0]
    assert S.plain(lead) == top and "Requires licenses for exports of advanced chips to overseas data centers." in top


def test_a_checked_option_follows_the_readable_name():
    opts = ["BIS issues final rule on chip exports, effective Jan 5",            # a date, and "final"
            "BIS rule requires licenses to export advanced chips to data centers",  # 67 characters
            "BIS rule requires licenses for advanced chip exports"]
    s, how = render.subject([BIS], SENT, ask_fn=lambda n, t, m: (opts, 0.001))
    assert s == "AI news in the Federal Register: BIS rule requires licenses for advanced chip exports"
    assert [d["reason"] for d in how["turned_down"]] == [
        "number '5' not in the top item; names not in the top item: ['Jan']; says 'final', which the top item does not; says 'effective', which the top item does not; has a date: 'Jan 5'",
        "longer than 60 characters (67)"]


def test_no_date_or_week_in_any_subject():
    for use_model, fake in ((False, None), (True, lambda n, t, m: (["BIS rule on chips, Nov 19"], 0))):
        s, _ = render.subject([BIS], SENT, use_model=use_model, ask_fn=fake)
        assert s.startswith(render.NAME + ": ") and not re.search(r"week of|\b(?:Nov|November) \d", s), s


def test_no_lead_is_the_readable_name_alone():
    found = item(doc("9"), central="main")
    assert render.top_text([], SENT) is None                       # explored items never lead
    assert render.subject([], SENT, ask_fn=lambda *a: (_ for _ in ()).throw(AssertionError("no call")))[0] == render.NAME
    assert render.body([], START, SENT, True, "m", explored=[found]).startswith("**Rules**")


def test_edition_key_is_the_slug_and_week():
    assert run.edition_key(START) == "fr-ai-2026-11-16" and run.edition_key(START, True) == "fr-ai-2026-11-16-example"


def test_publish_example_checks_the_week_by_file_name(tmp_path):
    email = tmp_path / "2026-11-23_fr-ai.md"
    email.write_text("AI news in the Federal Register: BIS rule requires licenses\n\nBody.\n")
    with pytest.raises(SystemExit, match="another week"):
        run.publish_example(email, START, root=tmp_path)


def test_the_whole_build_writes_the_subject_from_its_lead(monkeypatch):
    from congress_common import subject as cs

    from fr_ai import llm
    from test_pipeline_fake import DOCS, fake_parse
    monkeypatch.setattr(llm, "parse", fake_parse)
    seen = []
    monkeypatch.setattr(llm, "client", lambda: "the run's client")
    monkeypatch.setattr(run, "eastern_today", lambda: SENT)          # build() reads today's date; pin it so "takes effect Dec 18" stays future tense
    monkeypatch.setattr(cs, "ask", lambda name, top, client=None, max_chars=60: seen.append(top) or (
        ["BIS rule revises advanced computing export controls"], 0.001))
    e = run.build(START, True, 2.0, [dict(x) for x in DOCS])
    assert e["subject"] == "AI news in the Federal Register: BIS rule revises advanced computing export controls"
    assert seen == [e["meta"]["subject"]["top"]] and seen[0].startswith("The Bureau of Industry and Security issued a rule")
    assert "It takes effect Dec 18." in seen[0]                       # the lead as shown, dates and all


def test_fallback_drops_the_agency_frame_and_has_no_ellipsis():
    s, how = render.subject([BIS], SENT, use_model=False)
    assert "…" not in s and " issued " not in s and how["how"] == "fallback: the top item's own words"
    assert s == "AI news in the Federal Register: Addressing Remote Access to Advanced Semiconductors"
