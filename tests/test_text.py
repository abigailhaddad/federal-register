"""Every fixed word of the email lives in config/fr-ai.yaml (text:, tag:); none of it is typed into the code too."""
import re
from pathlib import Path

from fr_ai.config import load

ROOT = Path(__file__).resolve().parents[1]
CODE = {p: p.read_text(encoding="utf-8") for p in (ROOT / "src").rglob("*.py")}
TEXT = load()["text"]


def strings(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    else:
        yield v


def test_no_text_typed_into_code():
    for s in [load()["tag"], *strings(TEXT)]:
        head = s.strip()[:40]
        if len(head) < 12:          # short words ("rule", "Notices") also name document types in the logic
            continue
        for p, code in CODE.items():
            assert head not in code, f"{p.name} repeats config text: {head!r}"


def test_every_text_key_is_used():
    code = "\n".join(CODE.values())
    for k in TEXT:
        assert re.search(rf"""TEXT\[["']{k}["']\]|T\[["']{k}["']\]|\[["']{k}["' ]""", code) or f'"{k}' in code, k
