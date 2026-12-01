"""Every topic's price table is Anthropic's list price (claude-api pricing table, cached 2026-11-03), checked
2026-12-01: Claude Sonnet 5.5 $2 input / $10 output per million tokens, Claude Haiku 5.5 $0.10 / $0.50 (prompts up to
100K tokens; a screen prompt is passages within a character budget, far under that). The cap (weekly_cap_usd) is
counted at these prices, and every model a topic calls must have one."""
import pytest

from fr_ai.config import load, slugs

LIST = {"claude-sonnet-5-5": {"input": 2.0, "output": 10.0}, "claude-haiku-5-5": {"input": 0.1, "output": 0.5}}


@pytest.mark.parametrize("slug", slugs())
def test_prices_are_the_list_prices(slug):
    c = load(slug)
    assert c["prices_per_million_tokens"] == LIST
    assert set(c["models"].values()) <= set(LIST)


def test_subject_line_price():
    # the subject's Haiku 5.5 call is priced in congress-common (subject.yaml); it was $0.50 / $2.50 before acc8011
    from congress_common import subject as S
    assert S.CONFIG["model"] == "claude-haiku-5-5" and list(S.CONFIG["price_per_mtok"]) == [0.10, 0.50]
