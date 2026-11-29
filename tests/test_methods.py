"""Each topic's methods page links to its prompts and keyword screen instead of copying them, so it never goes stale."""
import re
from pathlib import Path

import pytest
from topic_mail import checks

from fr_ai import config

ROOT = Path(__file__).resolve().parents[1]
SLUGS = config.slugs()
REPO = "github.com/abigailhaddad/federal-register"


def text(slug):
    return (ROOT / "methods" / f"{slug}.md").read_text()


def prose(slug):
    return re.sub(r"\]\([^)]*\)", "]", text(slug))   # link targets aside


def test_every_topic_has_a_methods_page():
    assert "fr-ai" in SLUGS
    for slug in SLUGS:
        assert (ROOT / "methods" / f"{slug}.md").exists(), slug


@pytest.mark.parametrize("slug", SLUGS)
def test_no_model_ids_or_dollar_amounts(slug):
    assert not re.search(r"claude-[a-z]+-\d|haiku|sonnet|opus", prose(slug), re.I)
    assert not re.search(r"\$\s*\d", prose(slug))


@pytest.mark.parametrize("slug", SLUGS)
def test_methods_house_rules(slug):
    assert not checks.methods_problems(ROOT / "methods" / f"{slug}.md")


def plain(p: str) -> str | None:
    """A multi-word pattern that is plain words (no regex syntax beyond \\b), lower-cased, or None. Single
    stems ("cyber") are ordinary words in prose; a run of copied phrases is a pasted term list."""
    q = p.replace("\\b", "")
    return q.lower() if re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)+", q) else None


@pytest.mark.parametrize("slug", SLUGS)
def test_no_copied_pattern_lists(slug):
    patterns = config.topic_patterns(slug)
    pats = [p for ps in patterns.GROUPS.values() for p in ps] + list(patterns.EXPLORE.values()) + \
           [p for _, p, _, _ in patterns.FULL_TEXT] + list(getattr(patterns, "FULL_LIST_ONLY", []))
    found = sorted({q for q in map(plain, pats) if q and re.search(rf"\b{re.escape(q)}\b", prose(slug).lower())})
    assert len(found) < 3, f"methods page copies keyword patterns; link to the patterns module instead: {found}"


@pytest.mark.parametrize("slug", SLUGS)
def test_one_sentence_then_one_bullet_per_step(slug):
    paras = [p for p in text(slug).strip().split("\n\n")]
    assert len(paras) == 2 and paras[0].count(". ") == 0
    bullets = paras[1].split("\n")
    assert [b.split(":")[0] for b in bullets] == ["- Data", "- Keyword screen", "- Claude", "- Checks", "- Full lists"]
    assert all("](https://" in b for b in bullets)


@pytest.mark.parametrize("slug", SLUGS)
def test_links_to_the_sources(slug):
    c = config.load(slug)
    pfile = "src/" + c.get("patterns", "fr_ai.patterns").replace(".", "/") + ".py"
    for path in (f"blob/main/config/{slug}.yaml", f"blob/main/{pfile}", f"tree/main/{c.get('lists_dir', 'lists')}",
                 "blob/main/src/fr_ai/classify.py"):
        assert f"{REPO}/{path}" in text(slug), path
        assert path.startswith("tree/") or (ROOT / path.split("/", 2)[2]).exists(), path
