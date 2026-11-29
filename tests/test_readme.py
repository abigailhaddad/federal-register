"""The README links to the data and the site and holds nothing that goes stale (counts, dates, models, money)."""
from pathlib import Path

from topic_mail import checks

from fr_ai.config import load, slugs

README = Path(__file__).resolve().parents[1] / "README.md"
TEXT = README.read_text()
LINKS = ["https://huggingface.co/datasets/abigailhaddad/federal-register", "https://data-stories.abigailhaddad.com/fr-ai/",
         "https://data-stories.abigailhaddad.com/fr-ai/#how"]


def test_readme_house_rules():
    assert not checks.readme_problems(README, must_link=LINKS)


def test_every_topic_is_listed_with_its_config_and_methods():
    for s in slugs():
        assert f"`{load(s)['tag']}`" in TEXT
        if s == "fr-ai":
            continue
        assert load(s)["name"] in TEXT
        assert f"(config/{s}.yaml)" in TEXT and f"(methods/{s}.md)" in TEXT
