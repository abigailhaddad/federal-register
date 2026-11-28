import datetime as dt

from fr_ai import classify, llm, render
from fr_ai.screen import screen, screen_text

TEXT = """SUMMARY: The Cybersecurity and Infrastructure Security Agency (CISA) is proposing a rule to imple-
ment the Cyber Incident Reporting for Critical Infrastructure Act of 2022 (CIRCIA) reporting require­ments.
Comments must be received by June 3, 2024."""

DOC = {"document_number": "2024-06526", "type": "Proposed Rule", "title": "CIRCIA Reporting Requirements",
       "abstract": "CISA is proposing a rule to implement CIRCIA.", "full_text": TEXT,
       "agencies": [{"name": "Homeland Security Department", "id": 227, "parent_id": None},
                    {"name": "Cybersecurity and Infrastructure Security Agency", "id": 900, "parent_id": 227}],
       "agency_names": ["Homeland Security Department", "Cybersecurity and Infrastructure Security Agency"],
       "publication_date": "2024-04-04", "comments_close_on": "2024-06-03", "html_url": "https://example.gov/x"}


def test_quote_survives_line_hyphenation_and_soft_hyphens():
    assert llm.quote_in("proposing a rule to implement the Cyber Incident Reporting for Critical Infrastructure Act", TEXT)
    assert llm.quote_in("reporting requirements", TEXT, min_words=2)


def test_paraphrase_fails():
    assert not llm.quote_in("CISA proposes a rule implementing the Cyber Incident Reporting Act", TEXT)
    assert not llm.quote_in("CIRCIA", TEXT)  # too short to count as a quote


def pick(**kw):
    base = dict(include=True, topic="Cybersecurity and cyber incidents",
                why="CISA proposes the reporting rules for cyber incidents at critical infrastructure.",
                quote="proposing a rule to implement the Cyber Incident Reporting for Critical Infrastructure Act",
                consequence=2)
    base.update(kw)
    return classify.Pick(**base)


def test_check_pick_passes_good_answer():
    assert classify.check_pick(pick(), DOC) == []


def test_check_pick_rejects_invented_number_and_advice():
    p = pick(why="It covers 316,000 entities; readers should comment.")
    probs = classify.check_pick(p, DOC)
    assert any("numbers" in x for x in probs) and any("banned" in x for x in probs)


def test_fallback_quote_is_verbatim():
    s = screen(DOC)
    fb = classify.fallback(DOC, s["hits"], "no-llm", [])
    src = "\n".join([DOC["title"], DOC["abstract"], DOC["full_text"]])
    assert fb["quote"] and llm.norm(fb["quote"]) in llm.norm(src)


def test_full_text_pass_needs_repeats():
    assert not screen_text("We use cybersecurity best practices.")
    assert screen_text("cybersecurity. cybersecurity. cybersecurity.")
    assert screen_text("This rule addresses artificial intelligence.")


def test_render_lead_and_sections():
    items = [{"doc": DOC, "pick": {"consequence": 2, "why": "CISA proposes cyber incident reporting rules.",
                                   "quote": "proposing a rule to implement", "source": "claude"}},
             {"doc": {**DOC, "document_number": "2", "type": "Notice", "title": "A notice", "comments_close_on": None},
              "pick": {"consequence": 1, "why": "Matched the screen.", "quote": "", "source": "code"}}]
    b = render.body(items, dt.date(2024, 4, 1), dt.date(2024, 4, 8), True, "claude-sonnet-5-5")
    assert b.startswith("The proposed rule to know this week: [CIRCIA Reporting Requirements]")
    assert "from Cybersecurity and Infrastructure Security Agency." in b  # the component, not the department
    assert "**Notices**" in b and "Written with Claude" in b and "fr-ai/#how" in b
    assert "Comments are due Jun 3." in b
    assert render.numbers_outside_links(b.split("\n\n")[0]) <= 1


def test_subject_has_no_count():
    s = render.subject(dt.date(2026, 11, 16))
    assert s == "AI safety in the Federal Register: week of Nov 16"


def test_ledger_cap_blocks_call():
    led = llm.Ledger(cap=0.001)
    try:
        led.check(llm.PICK_MODEL, 30000, 4000)
    except llm.CapReached:
        return
    raise AssertionError("cap not enforced")


def test_comment_date_before_publication_is_not_shown():
    d = {**DOC, "publication_date": "2026-11-19", "comments_close_on": "2026-01-19"}   # 2026-23539 as the API has it
    line = render.facts_line(d, dt.date(2026, 11, 24))
    assert "Jan 19" not in line and "lists a date before publication" in line
    assert not render.open_comments(d, dt.date(2026, 11, 24))
