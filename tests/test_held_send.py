"""A scheduled send that is turned into a draft (no model) still saves the draft, then exits non-zero so the
workflow run goes red and the notify job opens an issue. Dry-run and draft modes without the model stay green."""
import datetime as dt
import sys
import types

from fr_ai import run

META = {k: 0 for k in ("week_start", "documents", "regex_passed", "screen_kept", "included", "included_by_code",
                       "explore_sampled", "control_sampled", "explored_in_scope", "passing")}
META |= {"full_list_only": [], "quiet": False, "cost": {}}
EDITIONS = []


def setup(monkeypatch, tmp_path, **meta):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run, "eastern_today", lambda: dt.date(2026, 11, 28))
    monkeypatch.setattr(run, "build", lambda start, use_llm, cap: {
        "meta": dict(META) | meta, "decisions": [], "full_list": "list", "subject": "S", "body": "B", "log": []})
    sent = []
    fake = types.ModuleType("topic_mail")
    fake.send = lambda topic, subject, body, edition, mode, preview_to: (sent.append(mode), EDITIONS.append(edition)) and {"action": "draft"}
    monkeypatch.setitem(sys.modules, "topic_mail", fake)
    return sent


def test_held_send_saves_draft_and_fails(monkeypatch, tmp_path, capsys):
    sent = setup(monkeypatch, tmp_path)
    rc = run.main(["--week", "2026-11-16", "--mode", "send", "--no-llm", "--out", str(tmp_path / "out")])
    assert rc == 3                                # held: the exit code send-mode reads as a held send
    assert sent == ["draft"]                      # the draft is still saved
    assert "HELD" in capsys.readouterr().err
    assert not (tmp_path / "posts").exists()      # no post: nothing was sent


def test_dry_run_and_draft_without_model_stay_green(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path)
    assert run.main(["--week", "2026-11-16", "--mode", "dry-run", "--no-llm", "--out", str(tmp_path / "out")]) == 0
    assert run.main(["--week", "2026-11-16", "--mode", "draft", "--no-llm", "--out", str(tmp_path / "out")]) == 0
    assert sent == ["draft"]


def test_edition_key_starts_with_the_slug(monkeypatch, tmp_path):
    """The tag is shared with the Congress email on the same issue; topic-mail's once-only key is (tag, edition),
    so the edition must name this source."""
    setup(monkeypatch, tmp_path)
    EDITIONS.clear()
    run.main(["--week", "2026-11-16", "--mode", "draft", "--no-llm", "--out", str(tmp_path / "out")])
    run.main(["--week", "2026-11-16", "--mode", "draft", "--example", "--no-llm", "--out", str(tmp_path / "out")])
    assert EDITIONS == ["fr-ai-2026-11-16", "fr-ai-2026-11-16-example"]
    assert run.edition_key(dt.date(2026, 11, 16)) == f"{run.SLUG}-2026-11-16"


def _with_model(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    for f in ("write_log", "read_log", "proposals"):
        monkeypatch.setattr(run.explore, f, lambda *a, **k: [])
    monkeypatch.setattr(run, "LISTS", run.Path("lists"))


# A reached dollar cap (2026-12-01, Abigail): the email must not go out at all, not as a send, not as a draft, not
# with a note. The run exits CAP_EXIT before anything is written, drafted, sent, posted or logged.
def _cap(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path)
    _with_model(monkeypatch)
    logged = []
    monkeypatch.setattr(run.explore, "write_log", lambda *a, **k: logged.append(a))

    def capped(start, use_llm, cap):
        raise run.llm.CapReached("spent $4.990 of $5.00; next claude-sonnet-5-5 call could exceed the cap")
    monkeypatch.setattr(run, "build", capped)
    return sent, logged


def test_cap_reached_fails_the_run_and_sends_nothing(monkeypatch, tmp_path, capsys):
    for mode in ("send", "draft", "dry-run"):
        sent, logged = _cap(monkeypatch, tmp_path)
        rc = run.main(["--week", "2026-11-16", "--mode", mode, "--out", str(tmp_path / "out")])
        assert rc == run.CAP_EXIT == 4, mode
        assert sent == [] and logged == [], mode               # topic_mail.send never called; no log written
        assert "dollar cap" in capsys.readouterr().err
    assert not (tmp_path / "posts").exists() and not (tmp_path / "lists").exists()   # no post, no edition list
    assert not (tmp_path / "out").exists()                                             # no email file either
