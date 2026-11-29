"""A scheduled send that is turned into a draft (no model) still saves the draft, then exits non-zero so the
workflow run goes red and the notify job opens an issue. Dry-run and draft modes without the model stay green."""
import datetime as dt
import sys
import types

from fr_ai import run

META = {k: 0 for k in ("week_start", "documents", "regex_passed", "screen_kept", "included", "included_by_code",
                       "explore_sampled", "control_sampled", "explored_in_scope", "passing")}
META |= {"full_list_only": [], "quiet": False, "cost": {}, "cap_unreviewed": []}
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


def test_cap_on_main_documents_holds_the_send(monkeypatch, tmp_path, capsys):
    sent = setup(monkeypatch, tmp_path, cap_unreviewed=["2026-1"])
    _with_model(monkeypatch)
    rc = run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")])
    assert rc == 3 and sent == ["draft"] and "HELD" in capsys.readouterr().err
    assert not (tmp_path / "posts").exists()


def test_cap_hold_on_a_quiet_week_still_fails(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path, cap_unreviewed=["2026-1"], quiet=True)
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 3
    assert sent == []


def test_cap_on_main_documents_does_not_block_a_draft(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path, cap_unreviewed=["2026-1"])
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "draft", "--out", str(tmp_path / "out")]) == 0
    assert sent == ["draft"]
