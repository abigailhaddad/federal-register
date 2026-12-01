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
                why="Proposes the reporting rules for cyber incidents at critical infrastructure.",
                quote="proposing a rule to implement the Cyber Incident Reporting for Critical Infrastructure Act",
                consequence=2, centrality="main")
    base.update(kw)
    return classify.Pick(says_what_it_does=True, **base)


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


def test_subject_has_no_count_or_week():
    s, _ = render.subject([], dt.date(2026, 11, 24))
    assert s == "AI news in the Federal Register"            # no top item: the readable name alone


def test_ledger_cap_blocks_call():
    led = llm.Ledger(cap=0.001)
    try:
        led.check(llm.PICK_MODEL, 30000, 4000)
    except llm.CapReached:
        return
    raise AssertionError("cap not enforced")




def test_quote_survives_gpo_page_and_footnote_markers():
    text = ("requesting public input on the use of generative artificial intelligence,\\1\\ by agency\n[[Page 74535]]\n"
            "adjudicators and other personnel. Comments by January 19,\n-----------------------\n2027.")
    assert llm.quote_in("generative artificial intelligence, by agency adjudicators and other personnel", text)
    assert llm.quote_in("Comments by January 19, 2027", text, min_words=3)


def test_quote_survives_gpo_double_backtick_quotation_marks():
    # 2026-12-01: OPM's 2026-22837 raw text writes quotation marks as ``...''; Claude quotes them as "...", and the
    # check threw the answer out, so the notice fell out of the email.
    raw = ("Personnel Management (OPM) proposes to modify and republish in full a \nsystem of records previously titled "
           "``OPM/Central-21, Federal Employee \nViewpoint Survey'' which will be renamed ``OPM/Central-21, Annual \n"
           "Employee Survey.''")
    q = ('and republish in full a system of records previously titled "OPM/Central-21, Federal Employee Viewpoint '
         'Survey" which will be renamed "OPM/Central-21, Annual Employee')
    assert llm.quote_in(q, raw)
    assert not llm.quote_in(q.replace("Annual", "Yearly"), raw)


# 2026-23865 (NRC, week of 2026-11-23): Claude's quote was thrown out three times. The raw text, verbatim from
# https://www.federalregister.gov/documents/full_text/text/2026/11/24/2026-23865.txt (whitespace as GPO wraps it):
RAW_23865 = ("approving the direct transfer of control of NRC license number SUB-\n1011, (Docket No. 40-9086) from "
             "International Isotopes Fluoride \nProducts, Inc. (IIFP) to HALEU Energy Fuel, Inc. (HALEU). IIFP holds \n"
             "the license to a depleted uranium deconversion and fluorine processing \nventure.\n"
             "sell assets related to its depleted uranium deconversion and fluorine \nprocessing venture--including "
             "license SUB-1011--to HALEU, a wholly \nowned Nano Nuclear Energy, Inc. subsidiary")


def test_quote_survives_gpo_double_hyphen_dash():
    # GPO writes an em dash as "--"; Claude writes "—" (or "--", or " - ")
    for dash in ("—", "--", " — ", " - "):
        q = f"fluorine processing venture{dash}including license SUB-1011{dash}to HALEU, a wholly owned"
        assert llm.quote_in(q, RAW_23865), dash
    assert not llm.quote_in("fluorine processing venture—including license SUB-1012—to HALEU", RAW_23865)


def test_quote_survives_real_hyphen_at_gpo_line_end():
    # "SUB-\n1011" is a real hyphen at a line end, not a word split by the line
    assert llm.quote_in("approving the direct transfer of control of NRC license number SUB-1011, (Docket No. 40-9086)",
                        RAW_23865)
    # a word split across a line still matches when quoted whole
    assert llm.quote_in("proposes to modify the regulation governing federal records",
                        "proposes to modify the regu-\nlation governing federal records")
    assert not llm.quote_in("approving the direct transfer of control of NRC license number SUB-1012", RAW_23865)


def test_rejected_quote_is_named_in_the_problem():
    # the full list and the run log must show the quote that was checked, not only the code fallback's
    from types import SimpleNamespace
    doc = {"document_number": "2026-23865", "title": "International Isotopes Fluorine Products, Inc.; Consideration",
           "abstract": "", "full_text": RAW_23865, "agencies": [{"name": "Nuclear Regulatory Commission"}],
           "agency_names": ["Nuclear Regulatory Commission"]}
    p = SimpleNamespace(quote="IIFP holds the license to a uranium enrichment venture in Ohio", why="Considers a transfer.",
                        name="")
    probs = classify.check_pick(p, doc)
    assert any(x.startswith("quote not found word for word") and "uranium enrichment venture in Ohio" in x for x in probs)
