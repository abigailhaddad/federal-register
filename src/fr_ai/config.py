"""Loads config/fr-ai.yaml: the Claude prompts, scope, field descriptions, models, prices and cost cap."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

PATH = Path(__file__).resolve().parents[2] / "config" / "fr-ai.yaml"


@lru_cache(maxsize=1)
def load() -> dict:
    c = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    for k in ("scope", "negatives", "screen_system", "pick_system"):
        c[k] = c[k].removesuffix("\n")
    c["screen_system"] = c["screen_system"].replace("{scope}", c["scope"])
    c["pick_system"] = c["pick_system"].replace("{scope}", c["scope"]).replace("{negatives}", c["negatives"])
    return c
