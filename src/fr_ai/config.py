"""Loads config/<slug>.yaml for the topic being run: the Claude prompts, scope, field descriptions, models, prices,
cost cap and every fixed word of the email. The topic is FR_TOPIC (set by `fr-ai --topic <slug>`, see cli.py);
without it, fr-ai. Each topic's regex screen is the Python module its yaml names under `patterns`
(fr-ai: src/fr_ai/patterns.py)."""
from __future__ import annotations

import importlib
import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SLUG = os.environ.get("FR_TOPIC") or "fr-ai"
PATH = ROOT / "config" / f"{SLUG}.yaml"
SHARED = ROOT / "config" / "common" / "pick_rules.yaml"   # pick rules every topic gets


def slugs() -> list[str]:
    """Every topic this repo can run: one config/<slug>.yaml each."""
    return sorted(p.stem for p in (ROOT / "config").glob("*.yaml"))


@lru_cache(maxsize=None)
def load(slug: str | None = None) -> dict:
    path = PATH if slug is None else ROOT / "config" / f"{slug}.yaml"
    c = yaml.safe_load(path.read_text(encoding="utf-8"))
    shared = yaml.safe_load(SHARED.read_text(encoding="utf-8"))
    c["pick_system"] = c["pick_system"].removesuffix("\n") + "\n\n" + shared["pick_system"]
    c["pick_fields"]["why"] = c["pick_fields"]["why"].rstrip() + " " + shared["why"].strip()
    for k in ("scope", "negatives", "screen_system", "pick_system"):
        c[k] = c[k].removesuffix("\n")
    c["screen_system"] = c["screen_system"].replace("{scope}", c["scope"])
    c["pick_system"] = c["pick_system"].replace("{scope}", c["scope"]).replace("{negatives}", c["negatives"])
    return c


def topic_patterns(slug: str | None = None):
    """The topic's regex screen module (yaml key `patterns`; fr-ai's yaml has none and uses fr_ai.patterns)."""
    return importlib.import_module(load(slug).get("patterns", "fr_ai.patterns"))
