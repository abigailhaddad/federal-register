"""The README links to the data and the site and holds nothing that goes stale (counts, dates, models, money)."""
import re
from pathlib import Path

from fr_ai.config import load, slugs

TEXT = (Path(__file__).resolve().parents[1] / "README.md").read_text()
PROSE = re.sub(r"```.*?```", "", TEXT, flags=re.S)          # code blocks aside
PROSE = re.sub(r"\]\([^)]*\)", "]", PROSE)                   # link targets aside
PROSE = re.sub(r"`[^`]*`", "", PROSE)                        # inline code aside
PROSE = re.sub(r"https?://\S+", "", PROSE)


def test_no_model_ids_money_or_numbers():
    assert "claude-" not in TEXT
    assert not re.search(r"\$\s*\d", TEXT)
    assert not re.search(r"\d", PROSE), re.findall(r".{20}\d.{20}", PROSE)


def test_links_data_and_site():
    assert "https://huggingface.co/datasets/abigailhaddad/federal-register" in TEXT
    assert "https://data-stories.abigailhaddad.com/fr-ai/" in TEXT
    assert "https://data-stories.abigailhaddad.com/fr-ai/#how" in TEXT


def test_every_topic_is_listed_with_its_config_and_methods():
    for s in slugs():
        assert f"`{load(s)['tag']}`" in TEXT
        if s == "fr-ai":
            continue
        assert load(s)["name"] in TEXT
        assert f"(config/{s}.yaml)" in TEXT and f"(methods/{s}.md)" in TEXT
