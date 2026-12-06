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
    assert "8 more documents on this topic are not in the email; they are in this week's full list." in b
    assert e["full_list"].count("left out of the email: over its limit for these") == 8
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
    assert "more document" not in e["body"] and "not in the email" not in e["body"]


# Rule revised 2026-12-05 (topic_mail.LLMCheck): a failed subject call is a failed call and holds (run.main hands the
# check to send()); a failed screen or pick call stops the build; one unfetchable document or one refusal is an item
# failure that holds only past half the items.
def test_a_failed_subject_call_is_recorded_and_the_subject_falls_back(monkeypatch):
    from topic_mail import LLMCheck
    monkeypatch.setattr(llm, "parse", fake_parse)   # conftest makes the subject call raise
    check = LLMCheck(required=False)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS], check=check)
    assert e["subject"] and e["meta"]["subject"]["how"].startswith("fallback")
    assert len(check.failures) == 1 and check.failures[0].startswith("subject: RuntimeError")
    assert e["meta"]["llm_check"]["failed"] == 1 and e["meta"]["llm_check"]["calls"] > 1


def test_a_working_subject_call_records_nothing(monkeypatch):
    from congress_common import subject
    from topic_mail import LLMCheck
    monkeypatch.setattr(llm, "parse", fake_parse)
    monkeypatch.setattr(subject, "ask", lambda name, top, client=None, max_chars=70: (["Export controls on computing"], 0.0))
    check = LLMCheck(required=False)
    run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS], check=check)
    assert check.problems == []


def test_one_failed_fetch_in_the_week_is_logged_and_does_not_hold(monkeypatch):
    from topic_mail import LLMCheck
    monkeypatch.setattr(llm, "parse", fake_parse)
    docs = [dict(x) for x in DOCS]
    docs[3]["fetch_errors"] = ["full text: error: https://x failed after 8 tries: HTTP 503"]
    check = LLMCheck(required=False)
    run.build(dt.date(2026, 11, 16), True, 2.0, docs, check=check)
    check.failures = [f for f in check.failures if not f.startswith("subject")]   # conftest's subject call raises
    assert check.failures == [] and len(check.item_failures) == 1
    assert check.item_failures[0].startswith(f"document {docs[3]['document_number']}: full text: error")
    assert check.notes == check.item_failures and not check.items_over_share
    assert not check.items_over_share


def test_more_than_half_of_the_weeks_documents_failing_to_fetch_holds(monkeypatch):
    from topic_mail import LLMCheck
    monkeypatch.setattr(llm, "parse", fake_parse)
    docs = [dict(x) for x in DOCS]
    for d in docs:
        d["fetch_errors"] = ["full text: error: HTTP 503"]
    check = LLMCheck(required=False)
    run.build(dt.date(2026, 11, 16), True, 2.0, docs, check=check)
    assert check.items_over_share and any("more than 50%" in p for p in check.problems)


def test_a_source_down_still_holds(monkeypatch):
    from topic_mail import LLMCheck
    check = LLMCheck(required=False)
    check.source_down("federal register listing", "HTTP 503")
    assert check.problems


def test_a_failed_pick_call_stops_the_build(monkeypatch):
    def boom(model, cls, *a, **k):
        if cls is classify.Pick:
            raise RuntimeError("overloaded after retries")
        return fake_parse(model, cls, *a, **k)
    monkeypatch.setattr(llm, "parse", boom)
    try:
        run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS])
    except RuntimeError:
        return
    raise AssertionError("a failed pick call did not stop the build")


def test_data_week_marks_every_unread_document_a_failed_item(monkeypatch):
    from fr_ai import data
    day = dt.date(2026, 11, 16)
    listed = [{"document_number": n, "raw_text_url": f"https://x/{n}.txt"} for n in ("A", "B", "C")]
    monkeypatch.setattr(data.api, "daily_counts", lambda a, b: {day.isoformat(): 3})
    monkeypatch.setattr(data.api, "documents_on", lambda d: ([dict(x) for x in listed], 3) if d == day else ([], 0))
    monkeypatch.setattr(data, "mirror_texts", lambda days: {})
    status = {"A": ("text", "ok"), "B": (None, "missing (HTTP 404)"), "C": (None, "error: failed after 8 tries")}
    monkeypatch.setattr(data.api, "raw_text", lambda url: status[url.rsplit("/", 1)[1][:-4]])
    by = {x["document_number"]: x for x in data.week(day)}
    assert "fetch_errors" not in by["A"]
    assert by["B"]["fetch_errors"] == ["full text: missing (HTTP 404)"]   # a 404 or empty text is an item failure too
    assert by["C"]["fetch_errors"] == ["full text: error: failed after 8 tries"]


def test_a_failed_corrected_document_fetch_is_recorded(monkeypatch):
    from fr_ai import data

    def down(*a, **k):
        raise data.api.FetchError("failed after 3 tries: HTTP 503")
    monkeypatch.setattr(data.api, "get", down)
    errors = []
    assert data.corrected({"document_number": "C1", "correction_of": "https://x/2026-1"}, errors) is None
    assert errors and "FetchError" in errors[0]
    monkeypatch.setattr(data.api, "get", lambda *a, **k: SimpleNamespace(status_code=404))
    errors = []
    assert data.corrected({"document_number": "C1", "correction_of": "https://x/2026-1"}, errors) is None and errors == []


# Owner's call 2026-12-05 (revised): a refusal (or no usable answer: llm.parse returns None) is one item failure.
def test_a_refused_screen_or_pick_is_an_item_failure_and_does_not_hold(monkeypatch):
    from congress_common import subject
    from topic_mail import LLMCheck
    monkeypatch.setattr(subject, "ask", lambda name, top, client=None, max_chars=70: (["Export controls on computing"], 0.0))

    def declines(model, cls, system, user, ledger, purpose, **kw):
        if purpose in ("screen 2026-90", "pick 2026-1"):   # an explored document's screen, the main document's pick
            ledger.add(model, SimpleNamespace(input_tokens=1000, output_tokens=0), purpose)
            return None
        return fake_parse(model, cls, system, user, ledger, purpose, **kw)
    monkeypatch.setattr(llm, "parse", declines)
    check = LLMCheck(required=False)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [dict(x) for x in DOCS], check=check)
    assert check.failures == []
    assert sorted(f.split(":")[0] for f in check.item_failures) == ["pick 2026-1", "screen 2026-90"]
    assert all(run.DECLINED in f for f in check.item_failures)
    assert check.problems == [] and check.notes == check.item_failures
    assert e["meta"]["llm_check"]["item_failures"] == check.item_failures
    assert e["meta"]["llm_check"]["items"] == len(DOCS)


def test_refused_reads_a_listed_documents_own_status():
    assert run.refused({"document_number": "x", "pick": {"status": "listed", "claude": {"status": "refused"}}}) == ["pick x"]
    assert run.refused({"document_number": "x", "screen": {"status": "ok"}, "pick": {"status": "failed checks"}}) == []
