"""Every fixed word of each topic's email lives in its config/<slug>.yaml (text:, name:, tag:); none of it is typed into the
code too."""
from pathlib import Path

import pytest
from topic_mail import checks

from fr_ai.config import load, slugs

ROOT = Path(__file__).resolve().parents[1]
CODE = sorted((ROOT / "src").rglob("*.py"))


@pytest.mark.parametrize("slug", slugs())
def test_no_text_typed_into_code(slug):
    # Not the tag: it only routes the email in Buttondown, and some tags are the name of a law the screen must match
    # ("Paperwork Reduction Act"). literals=False: the whole source, comments included, as before.
    assert not checks.text_in_code_problems({"name": load(slug)["name"], **load(slug)["text"]}, CODE, literals=False)


@pytest.mark.parametrize("slug", slugs())
def test_every_text_key_is_used(slug):
    assert not checks.unused_text_keys(load(slug)["text"], CODE, depth=1)


def test_each_topic_has_its_own_tag_and_name():
    tags = [load(s)["tag"] for s in slugs()]
    names = [load(s)["name"] for s in slugs()]
    assert len(set(tags)) == len(tags) and len(set(names)) == len(names)
    for s in slugs():   # the tag is the issue (shared with the Congress email); the name is what subjects show
        assert load(s)["name"].endswith(" in the Federal Register") and load(s)["name"] != load(s)["tag"], s


def test_label_keeps_meeting_titles_whole():
    """'Notice of Public Meetings of the Maryland Advisory Committee…' was shown as 's of the Maryland…'."""
    from fr_ai import facts
    for title in ("Notice of Public Meetings of the Maryland Advisory Committee to the US Commission on Civil Rights",
                  "Notice of Public Meeting of the South Carolina Advisory Committee to the US Commission on Civil Rights"):
        assert facts.label({"title": title}) == title
    assert facts.label({"title": "Notice of Public Meeting: Foo Committee"}) == "Foo Committee"
