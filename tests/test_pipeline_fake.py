"""The whole weekly build with Claude replaced by a fake, so the stages, tiers, log and email are exercised
without an API key. The fake says every document is relevant and in scope, quoting the document's first words."""
import datetime as dt
from types import SimpleNamespace

from fr_ai import classify, llm, run


def fake_parse(model, cls, system, user, ledger, purpose, max_tokens, effort):
    ledger.add(model, SimpleNamespace(input_tokens=1000, output_tokens=200), purpose)
    if cls is classify.Screen:
        return classify.Screen(relevant=True, reason="ok")
    text = user.split("Document text (summary and passages around the matches):\n", 1)[1]
    quote = " ".join(text.split()[:10])
    return classify.Pick(says_what_it_does=True, include=True, topic="Other", why="Sets rules for the technology.", quote=quote, consequence=2, centrality="main")


def d(n, typ, title, text, agency="Industry and Security Bureau"):
    return {"document_number": n, "type": typ, "title": title, "abstract": None, "action": None,
            "agencies": [{"name": agency, "id": 1, "parent_id": None}], "agency_names": [agency],
            "publication_date": "2026-11-18", "html_url": f"https://www.federalregister.gov/d/{n}",
            "comments_close_on": None, "effective_on": "2026-12-18", "full_text": text}


DOCS = ([d("2026-1", "Rule", "Export Controls on Advanced Computing Items", "SUMMARY: This rule revises controls on advanced computing items and semiconductors for export.")] +
        [d(f"2026-9{i}", "Notice", f"Automated enrollment notice {i}", "SUMMARY: The agency announces automated enrollment procedures for the program this year.", "Labor Department") for i in range(5)] +
        [d(f"2026-8{i}", "Notice", f"Softwood lumber review {i}", "SUMMARY: Commerce announces results of the review of softwood lumber from Canada this year.", "International Trade Administration") for i in range(5)])


def test_build_with_fake_model(monkeypatch):
    monkeypatch.setattr(llm, "parse", fake_parse)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS])
    m = e["meta"]
    assert m["regex_passed"] == 1 and m["explore_sampled"] == 5 and m["control_sampled"] == 5
    assert m["explored_in_scope"] == 10 and m["explored_in_email"] == 2       # capped at two in the email
    assert set(m["cost"]["by_tier"]) == {"main", "explore", "control"}
    b = e["body"]
    assert b.startswith("**Top item**\n\nThe Bureau of Industry and Security issued a rule: Export Controls on Advanced "
                        "Computing Items ([2026-1](")
    assert "Found outside the usual search" not in b
    shown = [x["title"] for x in DOCS[1:] if f") {x['title']}  \n" in b]
    assert len(shown) == 2                                   # two explored items, in the Notices section
    assert all(b.index("**Notices**") < b.index(f") {t}  \n") for t in shown)
    assert "[explore]" in e["full_list"]
    # the limit of two is said in the email with its numbers, and each one left out says why in the full list
    assert "Shown from documents found outside the usual keyword search: 2 of 10. The rest are in this week's full list." in b
    assert e["full_list"].count("not in the email: found outside the usual search, past the 2 such documents") == 8
    assert m["explored_eligible"] == 10
    assert "- [main] [2026-1](" in e["full_list"] and "Rule: Export Controls on Advanced Computing Items (" in e["full_list"]
    assert "Written with Claude." in b
    tiers = sorted({r["tier"] for r in e["log"]})
    assert tiers == ["control", "explore", "main"] and all(r["in_scope"] == "true" for r in e["log"])


def _fake_client(monkeypatch, in_tokens=1000, out_tokens=200):
    """The real llm.parse (its up-front worst-case check and the ledger's running tally), with a fake API client."""
    def answer(model, max_tokens, system, messages, output_config, output_format, **kw):
        r = fake_parse(model, output_format, system, messages[0]["content"], llm.Ledger(1e9), "", max_tokens, "")
        return SimpleNamespace(model=model, usage=SimpleNamespace(input_tokens=in_tokens, output_tokens=out_tokens),
                               stop_reason="end_turn", parsed_output=r)
    monkeypatch.setattr(llm, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=answer))))


def test_cap_on_any_tier_stops_the_build(monkeypatch):
    """Any reached cap raises out of build, on the main tier or exploration: no email is built from part of the week
    (it used to fall on exploration and send anyway, or hold a draft with documents Claude never judged)."""
    _fake_client(monkeypatch)
    e = run.build(dt.date(2026, 11, 16), True, 5.0, [dict(x) for x in DOCS])   # the real cap: the week fits
    assert e["body"] and 0 < e["meta"]["cost"]["spent_usd"] < 5.0
    for cap in (0.0001, 0.02, e["meta"]["cost"]["spent_usd"] - 0.0001):   # before the first call, mid-run, at the end
        try:
            run.build(dt.date(2026, 11, 16), True, cap, [dict(x) for x in DOCS])
        except llm.CapReached:
            continue
        raise AssertionError(f"cap {cap} did not stop the build")


def test_running_tally_over_the_cap_stops_the_build(monkeypatch):
    """A call that costs more than its up-front estimate (here 1M output tokens) trips the running tally."""
    _fake_client(monkeypatch, out_tokens=1_000_000)
    try:
        run.build(dt.date(2026, 11, 16), True, 0.5, [dict(x) for x in DOCS])
    except llm.CapReached as exc:
        assert "over the $0.50 cap" in str(exc)
        return
    raise AssertionError("running tally not enforced")


def test_no_limit_note_when_nothing_was_left_out(monkeypatch):
    monkeypatch.setattr(llm, "parse", fake_parse)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS[:1]])
    assert "Shown from documents" not in e["body"] and "Not read by Claude" not in e["body"]
