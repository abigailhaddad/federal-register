"""The methods page links to the prompts and the keyword screen instead of copying them, so it never goes stale."""
import re
from pathlib import Path

from fr_ai import patterns

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "methods" / "fr-ai.md").read_text()
PROSE = re.sub(r"\]\([^)]*\)", "]", TEXT)   # link targets aside


def test_no_model_ids_or_dollar_amounts():
    assert not re.search(r"claude-[a-z]+-\d|haiku|sonnet|opus", PROSE, re.I)
    assert not re.search(r"\$\s*\d", PROSE)


def test_no_numbers_or_counts_in_prose():
    assert not re.search(r"\d", PROSE)


def plain(p: str) -> str | None:
    """A multi-word pattern that is plain words (no regex syntax beyond \\b), lower-cased, or None. Single
    stems ("cyber") are ordinary words in prose; a run of copied phrases is a pasted term list."""
    q = p.replace("\\b", "")
    return q.lower() if re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)+", q) else None


def test_no_copied_pattern_lists():
    pats = [p for ps in patterns.GROUPS.values() for p in ps] + list(patterns.EXPLORE.values()) + \
           [p for _, p, _, _ in patterns.FULL_TEXT]
    found = sorted({q for q in map(plain, pats) if q and re.search(rf"\b{re.escape(q)}\b", PROSE.lower())})
    assert len(found) < 3, f"methods page copies keyword patterns; link to patterns.py instead: {found}"


def test_one_sentence_then_one_bullet_per_step():
    paras = [p for p in TEXT.strip().split("\n\n")]
    assert len(paras) == 2 and paras[0].count(". ") == 0
    bullets = paras[1].split("\n")
    assert [b.split(":")[0] for b in bullets] == ["- Data", "- Keyword screen", "- Claude", "- Checks", "- Full lists"]
    assert all("](https://" in b for b in bullets)


def test_links_to_the_sources():
    for path in ("blob/main/config/fr-ai.yaml", "blob/main/src/fr_ai/patterns.py", "tree/main/lists",
                 "blob/main/src/fr_ai/classify.py"):
        assert f"github.com/abigailhaddad/federal-register/{path}" in TEXT
    assert (ROOT / "config" / "fr-ai.yaml").exists()
