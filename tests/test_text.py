"""Every fixed word of each topic's email lives in its config/<slug>.yaml (text:, name:, tag:); none of it is typed into the
code too."""
import re
from pathlib import Path

import pytest

from fr_ai.config import load, slugs

ROOT = Path(__file__).resolve().parents[1]
CODE = {p: p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py")}


def strings(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    else:
        yield v


@pytest.mark.parametrize("slug", slugs())
def test_no_text_typed_into_code(slug):
    # Not the tag: it only routes the email in Buttondown, and some tags are the name of a law the screen must match
    # ("Paperwork Reduction Act").
    for s in [load(slug)["name"], *strings(load(slug)["text"])]:
        head = s.strip()[:40]
        if len(head) < 12:          # short words ("rule", "Notices") also name document types in the logic
            continue
        for p, code in CODE.items():
            assert head not in code, f"{p.name} repeats config text: {head!r}"


@pytest.mark.parametrize("slug", slugs())
def test_every_text_key_is_used(slug):
    code = "\n".join(CODE.values())
    for k in load(slug)["text"]:
        assert re.search(rf"""TEXT\[["']{k}["']\]|T\[["']{k}["']\]|\[["']{k}["' ]""", code) or f'"{k}' in code, k


def test_each_topic_has_its_own_tag_name_and_methods_link():
    tags = [load(s)["tag"] for s in slugs()]
    names = [load(s)["name"] for s in slugs()]
    assert len(set(tags)) == len(tags) and len(set(names)) == len(names)
    for s in slugs():   # the tag is the issue (shared with the Congress email); the name is what subjects show
        assert load(s)["name"].endswith(" in the Federal Register") and load(s)["name"] != load(s)["tag"], s
    for s in slugs():
        assert load(s)["text"]["methods_url"] == f"https://data-stories.abigailhaddad.com/{s}/#how"
