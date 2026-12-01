"""2026-11-30 (billions to one decimal: 2026-12-01): dollar figures in Claude's sentences follow the newsletters' rounding rule (llm.round_money), and the
number check accepts a correctly rounded figure for a dollar amount the document states but still rejects any other."""
import pytest

from fr_ai import classify, llm
from fr_ai.config import load, slugs


@pytest.mark.parametrize("x,want", [
    (4.7e6, "$4.7 million"), (5e6, "$5 million"), (9.94e6, "$9.9 million"), (9.95e6, "$10 million"),
    (10e6, "$10 million"), (10.4e6, "$10 million"), (10.5e6, "$11 million"), (135.6e6, "$136 million"),
    (315.7e6, "$316 million"), (999.4e6, "$999 million"), (999.5e6, "$1 billion"), (999.6e6, "$1 billion"),
    (1.05e9, "$1.1 billion"), (1.005e9, "$1 billion"), (1.2e9, "$1.2 billion"), (1_533_124_563, "$1.5 billion"),
    (63.55e9, "$63.6 billion"), (264.834e9, "$264.8 billion"), (2.2e9, "$2.2 billion"), (40e9, "$40 billion"),
    (-845.2e6, "-$845 million"),
])
def test_round_money(x, want):
    assert llm.round_money(x) == want


SRC = "The President proposes rescissions totaling $315,700,000, of which $135.6 million is for refugee assistance " \
      "and $1,534,000,000 in total budget authority; $4,712,000 is from the Fund and $250 Billion in assets."


@pytest.mark.parametrize("why", [
    "Proposes rescissions totaling $316 million",            # rounded from $315,700,000
    "Proposes rescissions totaling $316M",                   # same figure, other unit style
    "Proposes $136 million for refugee assistance",          # rounded from $135.6 million
    "Proposes $1.5 billion in budget authority",
    "Takes $4.7 million from the Fund",
    "Covers banks with $250 billion in assets",
    "Proposes rescissions totaling $315,700,000",            # the document's own figure, digit for digit
    "Proposes $135.6 million for refugee assistance",        # the document's own wording
])
def test_rounded_or_verbatim_figures_pass(why):
    assert llm.numbers_not_in(why, SRC) == set()


@pytest.mark.parametrize("why", [
    "Proposes rescissions totaling $300 million",            # wrongly rounded
    "Proposes rescissions totaling $315 million",            # truncated, not rounded
    "Proposes rescissions totaling $316.0 million",          # not the rule's form
    "Proposes $1.53 billion in budget authority",            # two decimals where the rule gives one
    "Proposes $137 million for refugee assistance",
    "Takes $5 million from the Fund",
])
def test_wrongly_rounded_figures_fail(why):
    assert llm.numbers_not_in(why, SRC)


def test_check_pick_uses_the_rounding_rule():
    doc = {"document_number": "2026-1", "type": "Presidential Document", "title": "Rescission proposals",
           "abstract": "", "full_text": SRC + " " + "proposes rescissions totaling a sum of budget authority for refugee "
           "and entrant assistance programs", "agencies": [], "agency_names": []}
    def pick(why):
        return classify.Pick(include=True, topic="Other", why=why, consequence=2, centrality="main",
                             says_what_it_does=True,
                             quote="proposes rescissions totaling a sum of budget authority for refugee and entrant")
    assert not any("numbers" in x for x in classify.check_pick(pick("Proposes rescissions totaling $316 million"), doc))
    assert any("numbers" in x for x in classify.check_pick(pick("Proposes rescissions totaling $320 million"), doc))


@pytest.mark.parametrize("slug", slugs())
def test_prompt_states_the_rounding_rule(slug):
    why = load(slug)["pick_fields"]["why"]
    assert "'$315,700,000' becomes '$316 million'" in why and "'$1,534,000,000' becomes '$1.5 billion'" in why
