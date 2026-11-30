"""Readability fixes from Abigail's review of the first example (week of Nov 16, 2026), one test per point."""
import datetime as dt
from types import SimpleNamespace

from topic_mail import checks, how_url

from fr_ai import classify, facts, llm, render, run

SENT = dt.date(2026, 11, 24)


def doc(n="2026-23529", typ="Rule", title="Addressing Remote Access to Advanced Semiconductors", agencies=None, **kw):
    agencies = agencies or [{"name": "Commerce Department", "id": 54, "parent_id": None},
                            {"name": "Industry and Security Bureau", "id": 241, "parent_id": 54}]
    d = {"document_number": n, "type": typ, "title": title, "agencies": agencies,
         "agency_names": [a["name"] for a in agencies], "publication_date": "2026-11-19",
         "html_url": f"https://www.federalregister.gov/d/{n}", "comments_close_on": None, "effective_on": None,
         "full_text": "", "abstract": ""}
    d.update(kw)
    return d


def item(d, why="Requires licenses for exports of advanced chips to overseas data centers.", quote="", cons=3,
         central="main", source="claude"):
    return {"doc": d, "pick": {"why": why, "quote": quote, "consequence": cons, "centrality": central, "source": source}}


# 1. short link labels
def test_label_strips_boilerplate_and_stays_short():
    cases = {
        "Agency Information Collection Activities; Submission for OMB Review; American Time Use Survey (ATUS) Super Intelligence (SI) Questions":
            "American Time Use Survey (ATUS) Super Intelligence (SI) Questions",
        "Notice of Request for Approval of a New Information Collection; Highly Pathogenic Avian Influenza: Administration of Vaccine in Zoos":
            "Highly Pathogenic Avian Influenza: Administration of Vaccine in Zoos",
        "Sunshine Act; Open Commission Meeting Thursday, November 19, 2026": "Open Commission Meeting Thursday, November 19, 2026",
        "Federal Motor Vehicle Safety Standards; Modernization of FMVSS No. 108 To Accommodate ADS-Equipped Vehicles":
            "Modernization of FMVSS No. 108 To Accommodate ADS-Equipped Vehicles",
    }
    for title, want in cases.items():
        assert facts.label({"title": title}) == want


def test_generic_title_parts_never_become_the_label():
    t = "Policies on the Use of Generative Super Intelligence in Agency Adjudication; Request for Comments"
    assert facts.label({"title": t}) == "Policies on the Use of Generative Super Intelligence in Agency Adjudication"
    assert facts.label({"title": "Cyber Incident Reporting for Critical Infrastructure Act (CIRCIA) Reporting "
                                 "Requirements; Extension of Comment Period"}).startswith("Cyber Incident Reporting")


def test_long_title_cut_at_word_boundary():
    t = ("Review of Submarine Cable Landing License Rules and Procedures To Assess Evolving National Security, "
         "Law Enforcement, Foreign Policy, and Trade Policy Risks")
    lab = facts.label({"title": t})
    assert len(lab) <= facts.MAX_LABEL and lab.endswith("…") and t.startswith(lab[:-1])
    assert not lab[:-1].endswith((" ", ",", " To", " and"))
    assert lab == ("Review of Submarine Cable Landing License Rules and Procedures To Assess Evolving National Security, "
                   "Law Enforcement, Foreign Policy…")


# Labels posted cut before their key word (scan of the Nov 16 editions, 2026-11-30): title as shown -> new label.
POSTED_CUTS = {
    # fr-nuclear 2026-23629, was "...and Supplement: Use…"
    "Draft Revisions to Regulatory Issue Summary and Supplement: Use of EPRI/NEI Joint Task Force Report, Guideline on "
    "Licensing Digital Upgrades: EPRI TR-102348, Revision 1, NEI 01-01: A Revision of EPRI TR-102348":
        "Draft Revisions to Regulatory Issue Summary and Supplement: Use of EPRI/NEI Joint Task Force Report, Guideline on "
        "Licensing Digital Upgrades…",
    # fr-permitting 2026-23368, was "Notice of Intent To Prepare an Environmental Impact Statement…" (no project)
    "Notice of Intent To Prepare an Environmental Impact Statement for the Proposed Western Gateway Pipeline Project in "
    "Cochise, Graham, Maricopa, and Pinal Counties in Arizona; Chaves, Curry, Doña Ana, Eddy, Grant, Hidalgo, Luna, "
    "Otero, and Roosevelt Counties in New Mexico; and Hutchinson, Carson, Potter, Oldham, Deaf Smith, Parmer, Hudspeth, "
    "and El Paso Counties in Texas":
        "Notice of Intent To Prepare an Environmental Impact Statement for the Proposed Western Gateway Pipeline Project…",
    # fr-pra 2026-23238 (fr_pra.link_title), was "...from Motor Vehicle Safety…"
    "49 CFR part 555, Temporary Exemption from Motor Vehicle Safety and Bumper Standards":
        "49 CFR part 555, Temporary Exemption from Motor Vehicle Safety and Bumper Standards",
    # fr-pra 2026-23613 (fr_pra.link_title), was "...Grant Program, also known as…"
    "Stopping Threats on Pedestrians (STOP) Grant Program, also known as the Bollards Competitive Grant Program":
        "Stopping Threats on Pedestrians (STOP) Grant Program, also known as the Bollards Competitive Grant Program",
    # fr-pra 2026-23301 (fr_pra.link_title), was "...for aUtistic Teens…"
    "Survey to Promote Resources and Opportunities for aUtistic Teens and Young Adults (SPROUT)":
        "Survey to Promote Resources and Opportunities for aUtistic Teens and Young Adults (SPROUT)",
    # fr-transparency 2026-23512, was "...Documentation-Notice…"
    "Advisory Committee on Historical Diplomatic Documentation-Notice of Closed and Open Meeting in December 2026":
        "Advisory Committee on Historical Diplomatic Documentation-Notice of Closed and Open Meeting in December 2026",
}


def test_posted_cuts_keep_their_key_words():
    for title, want in POSTED_CUTS.items():
        assert facts.label({"title": title}) == want


def test_cut_prefers_breaks_and_never_ends_on_a_function_word():
    aka = ("Stopping Threats on Pedestrians (STOP) Grant Program for State, Local and Tribal Transit Agencies and Their "
           "Contractors, also known as the Transit Worker and Pedestrian Safety Grant Program of Fiscal Year 2026")
    assert facts.cut(aka) == ("Stopping Threats on Pedestrians (STOP) Grant Program for State, Local and Tribal Transit "
                              "Agencies and Their Contractors…")
    meeting = ("Advisory Committee on Historical Diplomatic Documentation and Records of the Foreign Relations of the "
               "United States Series-Notice of Closed and Open Meeting in December 2026 at the Department of State")
    assert facts.cut(meeting) == ("Advisory Committee on Historical Diplomatic Documentation and Records of the Foreign "
                                  "Relations of the United States Series…")
    for w in sorted(facts.FUNCTION_WORDS):
        t = "Implementation " * 9 + "Review " + w + " the Remaining Programs " + "Zzz " * 30
        c = facts.cut(t, 120)
        assert len(c) <= 120 and c.endswith("…") and c[:-1].split()[-1].lower() not in facts.FUNCTION_WORDS
    paren = ("Survey to Promote Resources and Opportunities for Autistic Teens and Young Adults in Rural Communities "
             "(SPROUT Rural Pilot, Phase Two)")
    assert facts.cut(paren, 110) == ("Survey to Promote Resources and Opportunities for Autistic Teens and Young Adults "
                                     "in Rural Communities…")
    eis = ("Notice of Intent To Prepare an Environmental Impact Statement for the Sample Creek Transmission Line in "
           "Adams, Brown, Clark, Dodge, Elk, Ford, Grant, Hale, Irwin, Jones, and Knox Counties, Kansas")
    assert facts.cut(eis) == ("Notice of Intent To Prepare an Environmental Impact Statement for the Sample Creek "
                              "Transmission Line…")


# 2. agency names
def test_agency_names_read_normally():
    assert facts.readable("Industry and Security Bureau") == "Bureau of Industry and Security"
    assert facts.readable("Labor Statistics Bureau") == "Bureau of Labor Statistics"
    assert facts.readable("Foreign Agricultural Service Office") == "Office of Foreign Agricultural Service"
    dod = doc(agencies=[{"name": "Defense Department", "id": 103, "parent_id": None},
                        {"name": "Office of the Secretary", "id": 9, "parent_id": None}])
    assert facts.agency_short(dod) == "Defense Department"
    cms = doc(agencies=[{"name": "Centers for Medicare & Medicaid Services", "id": 45, "parent_id": None},
                        {"name": "Office of the Secretary", "id": 9, "parent_id": None}])
    assert facts.agency_short(cms) == "CMS"


# 2. link text is only the document number; the short title is plain text (2026-11-29: a whole title as the link
#    read as a paragraph of blue)
def test_links_are_document_numbers_never_titles():
    import re
    items = [item(doc()), item(doc("2026-23239", "Proposed Rule", "Federal Motor Vehicle Safety Standards; Modernization "
                                   "of FMVSS No. 108 To Accommodate ADS-Equipped Vehicles", comments_close_on="2026-12-10"),
                               cons=2, central="substantial", why="Extends the comment period on vehicle lighting rules.")]
    b = render.body(items, dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5")
    texts = re.findall(r"\[([^\]]+)\]\(", b)
    assert texts and all(re.fullmatch(r"\d{4}-\d+|How this is made|Code", t) for t in texts), texts
    assert "[2026-23239](https://www.federalregister.gov/d/2026-23239) Modernization of FMVSS No. 108 To Accommodate " \
           "ADS-Equipped Vehicles  \n" in b


def test_numbers_in_the_title_dont_count_against_the_lead():
    d = doc("2026-23239", "Proposed Rule", "Modernization of FMVSS No. 108", comments_close_on="2026-12-10")
    b = render.body([item(d)], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5")
    assert "Modernization of FMVSS No. 108 ([2026-23239](" in b and "Comments are due Dec 10." in b


def test_every_topic_lead_links_only_the_number():
    import pathlib
    import yaml
    for p in sorted(pathlib.Path(__file__).parents[1].glob("config/fr-*.yaml")):
        lead = yaml.safe_load(p.read_text())["text"]["lead"]
        out = lead.format(agency="A", verb="issued a rule", title="Short Title", link="[2026-1](u)", why="Why.")
        assert "Short Title ([2026-1](u))" in out, p.name


# 3. the lead
def test_lead_names_agency_once_in_plain_words():
    b = render.body([item(doc())], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5")
    first = b.split("\n\n")[1]
    assert b.split("\n\n")[0] == "**Top item**"
    assert first.startswith("Commerce's Bureau of Industry and Security issued a rule: Addressing Remote Access to "
                            "Advanced Semiconductors ([2026-23529](https://www.federalregister.gov/d/2026-23529)). Requires")
    assert "to know this week" not in first and "Industry and Security Bureau" not in first


def test_reason_that_restates_the_agency_is_rejected():
    p = classify.Pick(says_what_it_does=True, include=True, topic="Export controls and chips", centrality="main", consequence=3,
                      why="Commerce's BIS adds license requirements for advanced chips.",
                      quote="a license will be required to export advanced semiconductors")
    d = doc(full_text="a license will be required to export advanced semiconductors")
    assert any("names the issuing agency" in x for x in classify.check_pick(p, d))


# 4. comment deadlines
ACUS_TEXT = ("SUMMARY: ...\nDATES: Comments must be received no later than 10 a.m. (ET) January 19,\n\n"
             "---------------------------------------------------------------------------\n\n2027.\n"
             "ADDRESSES: You may submit comments by email")


def test_bad_api_deadline_replaced_from_document():
    d = doc("2026-23539", "Notice", comments_close_on="2026-01-19", full_text=ACUS_TEXT)
    c, note = facts.comment_deadline(d)
    assert c == "2027-01-19" and "used 2027-01-19" in note
    line = render.facts_line(d, SENT)
    assert "comments due Jan 19, 2027" in line and "FederalRegister.gov" not in line


def test_bad_api_deadline_without_match_is_left_out():
    d = doc("2026-23539", "Notice", comments_close_on="2026-01-19", full_text="DATES: Comments by March 3, 2027.")
    assert facts.comment_deadline(d)[0] is None
    assert "comments" not in render.facts_line(d, SENT)


# 5. items Claude didn't keep stay out of the email
def test_failed_checks_go_to_full_list_not_email(monkeypatch):
    arms = doc("2026-23644", "Notice", "Arms Sales Notification",
               agencies=[{"name": "Defense Department", "id": 103, "parent_id": None}],
               full_text="This configuration allows the GAM-67 to maintain autonomous target acquisition and tracking.")
    rule = doc(full_text="SUMMARY: This rule revises controls on advanced computing items and semiconductors.")

    def fake(model, cls, system, user, ledger, purpose, max_tokens, effort):
        ledger.add(model, SimpleNamespace(input_tokens=10, output_tokens=10), purpose)
        if cls is classify.Screen:
            return classify.Screen(relevant=True, reason="ok")
        q = "invented words that are not in the document at all" if "2026-23644" in user else \
            "This rule revises controls on advanced computing items and semiconductors"
        return classify.Pick(says_what_it_does=True, include=True, topic="Other", why="Revises chip export controls.", quote=q,
                             consequence=2, centrality="main")
    monkeypatch.setattr(llm, "parse", fake)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [arms, rule])
    assert "Arms Sales" not in e["body"] and "Matched the screen" not in e["body"]
    assert e["meta"]["full_list_only"] == ["2026-23644"]
    assert "2026-23644" in e["full_list"] and "failed the checks" in e["full_list"]


# 6. passing mentions: never in the email (house rule), full list only
def test_passing_items_never_appear_in_the_email():
    big = item(doc("1", "Rule", "Comprehensive Regulations To Uncover Suspicious Healthcare"), cons=3, central="passing",
               why="Bars routing Exchange traffic through servers outside the United States.")
    small = item(doc("2", "Notice", "Policies on the Use of Generative Super Intelligence in Agency Adjudication",
                     agencies=[{"name": "Administrative Conference of the United States", "id": 3, "parent_id": None}]),
                 cons=2, central="main", why="Requests comment on policies for generative AI in adjudication.")
    found = item(doc("3", "Notice", "Passing explored notice"), central="passing", why="Mentions chips once.")
    b = render.body([big, small], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5", explored=[found])
    assert b.startswith("**Top item**\n\nThe Administrative Conference of the United States published a notice")
    assert "Also in the Register" not in b and "Comprehensive Regulations" not in b and "Passing explored" not in b
    assert not hasattr(render, "also_md")


def test_week_with_only_passing_items_is_quiet(monkeypatch):
    d = doc(full_text="SUMMARY: This rule revises controls on advanced computing items and semiconductors.")

    def fake(model, cls, system, user, ledger, purpose, max_tokens, effort):
        if cls is classify.Screen:
            return classify.Screen(relevant=True, reason="ok")
        return classify.Pick(says_what_it_does=True, include=True, topic="Other", why="Revises chip export controls.",
                             quote="This rule revises controls on advanced computing items and semiconductors",
                             consequence=2, centrality="passing")
    monkeypatch.setattr(llm, "parse", fake)
    e = run.build(dt.date(2026, 11, 16), True, 2.0, [d])
    assert e["meta"]["quiet"] and e["body"] is None
    assert "passing mention" in e["full_list"]


# 7. entries on separate lines, short quotes
def test_entry_has_link_facts_and_sentence_on_separate_lines_and_no_quote():
    q = "initiating a program to cooperate with State animal health officials to allow zoos to vaccinate animals"
    e = render.item_md(item(doc("3", "Notice", "Highly Pathogenic Avian Influenza", comments_close_on="2027-01-15"),
                            quote=q, central="substantial", why="Seeks comment on zoo vaccination plans."), SENT)
    lines = e.split("  \n")
    assert lines[0] == "[3](https://www.federalregister.gov/d/3) Highly Pathogenic Avian Influenza"
    assert lines[1] == "BIS · notice · published Nov 19 · comments due Jan 15, 2027"
    assert lines[2] == "Seeks comment on zoo vaccination plans."
    assert len(lines) == 3 and "zoos to vaccinate" not in e and ">" not in e


def test_lead_has_no_quote_and_footer_describes_the_check():
    b = render.body([item(doc(), quote="a license will be required to export advanced semiconductors")],
                    dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5")
    assert "a license will be required" not in b and "\n> " not in b
    assert b.rstrip().split("\n")[-2] == "---"          # this repo's own rule line above the shared footer
    assert not checks.footer_problems(b, how_url("fr-ai"), "https://github.com/abigailhaddad/federal-register", claude=True)


def test_short_quote_keeps_short_ones_and_strips_footnote_markers():
    assert render.short_quote("a license will be required to export") == "a license will be required to export"
    assert render.short_quote("generative artificial intelligence,\\1\\ by agency adjudicators") == \
        "generative artificial intelligence, by agency adjudicators"


# 8. footer
def test_footer_kept():
    b = render.body([item(doc())], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5")
    assert not checks.footer_problems(b, how_url("fr-ai"), "https://github.com/abigailhaddad/federal-register", claude=True)
    b = render.body([item(doc())], dt.date(2026, 11, 16), SENT, False, "claude-sonnet-5-5")   # no Claude text
    assert not checks.footer_problems(b, how_url("fr-ai"), "https://github.com/abigailhaddad/federal-register", claude=False)


# exploration items: no special heading, normal section, never the lead
def test_explored_items_sit_in_their_section_and_never_lead():
    found = item(doc("9", "Rule", "Protecting Consumers From SIM-Swap and Port-Out Fraud",
                     agencies=[{"name": "Federal Communications Commission", "id": 161, "parent_id": None}]),
                 cons=3, central="main", why="Requires carriers to authenticate SIM change requests.")
    main = item(doc("2", "Notice", "Policies on the Use of Generative Super Intelligence in Agency Adjudication",
                    agencies=[{"name": "Administrative Conference of the United States", "id": 3, "parent_id": None}]),
                cons=1, central="main", why="Requests comment on policies for generative AI in adjudication.")
    b = render.body([main], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5", explored=[found])
    assert b.startswith("**Top item**\n\nThe Administrative Conference")
    assert "Found outside" not in b and b.index("**Rules**") < b.index(") Protecting Consumers From SIM-Swap")
    only = render.body([], dt.date(2026, 11, 16), SENT, True, "claude-sonnet-5-5", explored=[found])
    assert only.startswith("**Rules**")


def test_publish_example_writes_post_with_note_and_no_email(tmp_path, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "topic_mail", None)   # any attempt to import the mailer fails the test
    email = tmp_path / "2026-11-16_fr-ai.md"
    email.write_text("[Example] AI news in the Federal Register: week of Nov 16\n\nCommerce's Bureau of Industry "
                     "and Security issued a rule: [X](https://fr/x). Requires licenses.\n")
    (tmp_path / "2026-11-16_fr-ai.full.md").write_text("# Full list, week of 2026-11-16\n")
    p = run.publish_example(email, dt.date(2026, 11, 16), root=tmp_path)
    assert (tmp_path / "lists" / "2026-11-16.md").read_text() == "# Full list, week of 2026-11-16\n"
    text = p.read_text()
    assert p == tmp_path / "posts" / "fr-ai" / "2026-11-16.md"
    assert 'subject: "AI news in the Federal Register: week of Nov 16"' in text and "[Example]" not in text
    assert '\ntopic: "AI news"\n' in text   # front matter topic: is the Buttondown tag, not the name
    assert "\nexample: true\n" in text.split("---\n", 2)[1] + "\n"
    body = text.split("---\n", 2)[2]
    assert body.startswith("Commerce's Bureau of Industry and Security issued a rule") and "Example" not in body


# plain "what it does" sentence (Abigail's general rule, 2026-11-28)
TEXT = ("SUMMARY: BIS is establishing a license requirement to export advanced semiconductors to data centers in "
        "Indonesia, Malaysia, Singapore, Thailand, or Brazil. The rule rescinds the AI Diffusion Rule.")
D = doc(full_text=TEXT)


def pk(**kw):
    base = dict(says_what_it_does=True, include=True, topic="Export controls and chips", centrality="main",
                consequence=3, why="Requires a license to send advanced chips to data centers in Malaysia, Singapore "
                                    "and three other countries.",
                quote="establishing a license requirement to export advanced semiconductors to data centers")
    base.update(kw)
    return classify.Pick(**base)


def test_plain_sentence_passes():
    assert classify.check_pick(pk(), D) == []


def test_sentence_over_25_words_fails():
    long = " ".join(["Requires"] + ["licenses"] * 26)
    assert any("25 words" in x for x in classify.check_pick(pk(why=long), D))


def test_names_must_appear_in_document():
    probs = classify.check_pick(pk(why="Requires a license to send advanced chips to data centers in Vietnam."), D)
    assert any("names not in the document" in x and "Vietnam" in x for x in probs)


def test_sentence_that_restates_the_title_fails():
    probs = classify.check_pick(pk(why="Addresses remote access to advanced semiconductors."), D)
    assert any("restates the title" in x for x in probs)


def test_thin_documents_go_to_one_line_and_keep_their_quote_for_the_full_list(monkeypatch):
    def fake(model, cls, system, user, ledger, purpose, max_tokens, effort):
        return pk(why="Requires a license to export advanced semiconductors to data centers in Indonesia.",
                  quote="a license requirement to export advanced semiconductors to data centers in Indonesia",
                  says_what_it_does=False)
    monkeypatch.setattr(llm, "parse", fake)
    r = classify.pick_doc(D, [], llm.Ledger())
    assert r["source"] == "claude" and r["quote"] and r["centrality"] == "passing"   # quote kept for the full list


def test_hyphenated_name_checks_its_name_part():
    assert classify.name_in_source("H200-class", "exports of NVIDIA H200 chips")
    assert not classify.name_in_source("B300-class", "exports of NVIDIA H200 chips")


def test_every_post_topic_is_its_slugs_tag():
    """The hub refuses a post whose topic: isn't its topic's tag (data-stories build), and the rest of its contract."""
    from pathlib import Path

    from fr_ai.config import load, slugs
    root = Path(__file__).resolve().parents[1]
    assert list(root.glob("posts/*/*.md"))
    assert not checks.post_problems(root, {s: load(s)["tag"] for s in slugs()})


def test_agency_names_lose_a_closing_full_stop_but_initials_keep_theirs():
    from fr_ai import facts
    doc = {"agencies": [{"name": "Health and Human Services Department", "id": 1},
                        {"name": "Centers for Medicare & Medicaid Services.", "id": 2}]}
    assert facts.agencies(doc)[0] == ["Health and Human Services Department", "Centers for Medicare & Medicaid Services"]
    assert facts._no_stop("Office of the U.S.") == "Office of the U.S."
    assert facts._no_stop("Justice Department") == "Justice Department"


def test_what_it_does_sentence_always_ends_with_a_full_stop():
    from fr_ai import render
    assert render.sentence("Renames the Training Files system") == "Renames the Training Files system."
    assert render.sentence("Creates a match.") == "Creates a match."
    assert render.sentence("") == ""
