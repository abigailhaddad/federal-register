import datetime as dt

from fr_ai import explore, patterns


def doc(n, title):
    return {"document_number": n, "title": title, "abstract": "", "agency_names": ["X"]}


DOCS = ([doc(f"A{i:02d}", f"Airworthiness Directives; Model {i} airplanes") for i in range(40)] +
        [doc(f"B{i:02d}", f"Automated enrollment rule {i}") for i in range(5)] +
        [doc(f"C{i:02d}", f"Softwood lumber review {i}") for i in range(20)])


def test_sample_is_seeded_and_reproducible():
    a = explore.sample(DOCS, "2026-11-16")
    b = explore.sample(list(reversed(DOCS)), "2026-11-16")   # input order doesn't matter
    assert [x["doc"]["document_number"] for x in a] == [x["doc"]["document_number"] for x in b]
    c = explore.sample(DOCS, "2026-11-23")
    assert [x["doc"]["document_number"] for x in a] != [x["doc"]["document_number"] for x in c]


def test_sample_caps_and_tiers():
    s = explore.sample(DOCS, "2026-11-16", n_explore=10, n_control=3)
    ex = [x for x in s if x["tier"] == "explore"]
    co = [x for x in s if x["tier"] == "control"]
    assert len(ex) == 10 and len(co) == 3
    assert all(x["broad_terms"] for x in ex) and all(not explore.broad_terms(x["doc"]) for x in co)


def test_sample_is_stratified_by_term():
    s = explore.sample(DOCS, "2026-11-16", n_explore=10, n_control=0)
    terms = {t for x in s for t in x["broad_terms"]}
    assert {"model", "automated"} <= terms   # 40 "model" documents don't crowd out the 5 "automated" ones


def row(week, n, term, in_scope, tier="explore", title="T", quote="q q q q q q"):
    return {"week": week, "document_number": n, "tier": tier, "broad_terms": term, "title": title, "type": "Notice",
            "agency": "A", "html_url": f"https://fr/{n}", "screen_relevant": "true",
            "in_scope": "true" if in_scope else "false", "why": "Because.", "quote": quote if in_scope else "",
            "source": "claude"}


def test_threshold_needs_both_hits_and_rate():
    today = dt.date(2026, 11, 30)
    rows = ([row("2026-11-16", f"m{i}", "model", i < 3) for i in range(20)] +      # 3 hits, 15%: no
            [row("2026-11-16", f"a{i}", "automated", i < 3) for i in range(6)] +    # 3 hits, 50%: yes
            [row("2026-11-16", f"s{i}", "synthetic", i < 2) for i in range(2)])     # 2 hits, 100%: no
    st = explore.term_stats(explore.recent(rows, today))
    assert explore.promotable(st) == ["automated"]
    assert st["model"]["sampled"] == 20 and st["model"]["in_scope"] == 3


def test_threshold_window_drops_old_weeks():
    rows = [row("2026-08-03", f"a{i}", "automated", True) for i in range(5)]
    assert explore.promotable(explore.term_stats(explore.recent(rows, dt.date(2026, 11, 30)))) == []


def test_unjudged_rows_dont_count():
    r = row("2026-11-16", "x", "automated", False)
    r["in_scope"] = "unknown"
    assert explore.term_stats([r]) == {}


def test_term_proposal_text_has_evidence():
    rows = [row("2026-11-16", f"a{i}", "automated", i < 3, title=f"Automated thing {i}",
                quote="the agency will use automated systems to review claims") for i in range(6)]
    st = explore.term_stats(rows)
    title, body = explore.term_proposal("automated", st["automated"])
    assert title == "Screen proposal: move 'automated' into the main patterns"
    assert "6 sampled documents" in body and "3 of them in scope (50%)" in body
    assert "https://fr/a0" in body and '"the agency will use automated systems to review claims"' in body
    assert "Nothing changes until a person edits patterns.py" in body


def test_mined_terms_skip_covered_phrases():
    rows = [row("2026-11-16", f"d{i}", "", True, tier="main", title=f"Quantum sensing and cybersecurity rule {i}",
                quote="rules for orbital debris mitigation in low earth orbit") for i in range(3)]
    mined = dict(explore.mined_terms(rows))
    assert "orbital debris" in mined           # in 3 in-scope picks, no pattern matches it
    assert not any("cybersecurity" in p for p in mined)   # already covered by the main screen
    t, body = explore.phrase_proposal("orbital debris", mined["orbital debris"])
    assert t == "Screen proposal: new term 'orbital debris'" and "3 documents" in body


def test_log_merge_replaces_same_week_and_document(tmp_path):
    p = tmp_path / "log.csv"
    explore.write_log([row("2026-11-16", "a", "automated", False)], p)
    explore.write_log([row("2026-11-16", "a", "automated", True), row("2026-11-23", "b", "model", False)], p)
    got = explore.read_log(p)
    assert [(r["week"], r["document_number"], r["in_scope"]) for r in got] == [("2026-11-16", "a", "true"),
                                                                               ("2026-11-23", "b", "false")]


def test_thresholds_are_the_agreed_ones():
    assert (patterns.PROMOTE_MIN_HITS, patterns.PROMOTE_MIN_RATE, patterns.PROMOTE_WEEKS) == (3, 0.30, 8)
    assert patterns.EMAIL_MAX_EXPLORED <= 2


def test_rerunning_a_week_never_inflates_proposals(tmp_path):
    """Nov 16 was run many times on 2026-11-28; each (week, document) must count once."""
    p = tmp_path / "log.csv"
    one = [row("2026-11-16", f"a{i}", "automated", i < 2) for i in range(6)]   # 2 of 6 in scope: below threshold
    for _ in range(5):                                                          # five reruns of the same week
        explore.write_log(one, p)
    rows = explore.read_log(p)
    assert len(rows) == 6
    dup = rows + rows + rows                                                    # even if a file had duplicates
    st = explore.term_stats(explore.recent(explore.latest(dup), dt.date(2026, 11, 30)))
    assert st["automated"]["sampled"] == 6 and st["automated"]["in_scope"] == 2
    assert explore.proposals(dup, dt.date(2026, 11, 30)) == [] or all("automated" not in t for t, _ in explore.proposals(dup, dt.date(2026, 11, 30)))
