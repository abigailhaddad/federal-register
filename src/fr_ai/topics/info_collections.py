"""Information collection notices in fr-workforce, fr-privacy, fr-nuclear and fr-transparency. A notice whose title
names an information collection goes to the full list only, without a model call, when it only extends, revises or
reinstates a collection OMB already approved. A new collection (a new form, survey or portal, such as OPM's Annual
Employee Survey, 2026-19042, or ICE's FOIA request form, 2026-21765), or one with no sign either way, goes to Claude,
which decides whether it belongs in the topic. Whether a collection is new is fr-pra's test (topics/fr_pra.py:
is_new, EXISTING), read from the notice's own words. Patterns are case-insensitive.
"""
import re

from . import fr_pra

# Titles of information collection notices.
TITLE = [
    r"Information Collection", r"Submission for (?:OMB )?Review", r"Proposals, Submissions, and Approvals",
    r"Paperwork Reduction Act",
]
_TITLE = [re.compile(p, re.I) for p in TITLE]


def title_words(doc: dict) -> str | None:
    """The words of the title that mark an information collection notice, or None."""
    for rx in _TITLE:
        m = rx.search(doc.get("title") or "")
        if m:
            return m.group(0)
    return None


def routine_reason(doc: dict) -> str | None:
    """The title's collection words (full list only) for a collection notice that fr-pra calls routine: an extension,
    revision or reinstatement of an approved collection, or a rule. None for a new collection, one with no sign either
    way, a notice about the Act itself, or a document whose title names no collection."""
    w = title_words(doc)
    return w if w and fr_pra.routine_reason(doc) else None
