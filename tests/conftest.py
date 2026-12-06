import pytest


@pytest.fixture(autouse=True)
def no_live_subject_call(monkeypatch):
    """Tests never call the model for the subject line (congress_common.subject.ask): the subject falls back to the
    top item's text unless a test passes its own ask_fn."""
    from congress_common import subject

    def refuse(*a, **k):
        raise RuntimeError("no model call in tests")
    monkeypatch.setattr(subject, "ask", refuse)


@pytest.fixture(autouse=True)
def no_live_edition_lookup(monkeypatch):
    """Tests never ask Buttondown whether an edition went out (run.already_sent); a test sets its own answer."""
    from fr_ai import run
    monkeypatch.setattr(run, "already_sent", lambda edition: False)
