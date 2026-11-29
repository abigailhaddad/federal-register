"""The fr-ai command. --topic picks config/<slug>.yaml (default fr-ai) before the rest of the package loads,
because the prompts, text and patterns are read once at import. Everything else is run.py.

    fr-ai --topic fr-nuclear --week 2026-11-16 --no-llm --mode dry-run
"""
from __future__ import annotations

import argparse
import os
import sys


def main(argv=None) -> int:
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--topic", default=os.environ.get("FR_TOPIC") or "fr-ai")
    a, _ = pre.parse_known_args(argv)
    os.environ["FR_TOPIC"] = a.topic
    from . import config
    if a.topic not in config.slugs():
        print(f"--topic must be one of {config.slugs()}", file=sys.stderr)
        return 2
    from . import run
    return run.main(argv)


if __name__ == "__main__":
    sys.exit(main())
