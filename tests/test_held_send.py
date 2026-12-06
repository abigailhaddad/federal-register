"""A scheduled send that is turned into a draft (no model) still saves the draft, then exits non-zero so the
workflow run goes red and the notify job opens an issue. Dry-run and draft modes without the model stay green."""
import datetime as dt
import sys
import types

import topic_mail

from fr_ai import run

META = {k: 0 for k in ("week_start", "documents", "regex_passed", "screen_kept", "included", "included_by_code",
                       "explore_sampled", "control_sampled", "explored_in_scope", "passing")}
META |= {"full_list_only": [], "quiet": False, "cost": {}}
EDITIONS = []


def setup(monkeypatch, tmp_path, fail=None, **meta):
    """fail: (what, why) recorded in the run's LLMCheck by the faked build, as a failed call or fetch would be."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(run, "eastern_today", lambda: dt.date(2026, 11, 28))

    def build(start, use_llm, cap, check=None):
        if fail:
            check.failed(*fail)
        return {"meta": dict(META) | meta, "decisions": [], "full_list": "list", "subject": "S", "body": "B", "log": []}
    monkeypatch.setattr(run, "build", build)
    sent = []

    def send(topic, subject, body, edition, mode, preview_to, llm=None):
        """topic_mail.send's hold, without the network: mode send with llm problems saves a draft and raises."""
        if mode == "send" and llm is not None and llm.problems:
            sent.append("draft")
            EDITIONS.append(edition)
            raise topic_mail.HeldSend(list(llm.problems), {"action": "draft"})
        sent.append(mode)
        EDITIONS.append(edition)
        return {"action": mode}
    fake = types.ModuleType("topic_mail")
    fake.send = send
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

    def capped(start, use_llm, cap, check=None):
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


# 2026-12-06 rule (topic_mail.LLMCheck): any failed model call or upstream fetch holds the send.
def test_a_failed_subject_call_holds_the_send_and_saves_a_draft(monkeypatch, tmp_path, capsys):
    sent = setup(monkeypatch, tmp_path, fail=("subject", "APIConnectionError: timed out"))
    _with_model(monkeypatch)
    rc = run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")])
    assert rc == run.HELD_EXIT == 3 and sent == ["draft"]
    assert "subject: APIConnectionError" in capsys.readouterr().err
    assert not (tmp_path / "posts").exists() and not (tmp_path / "lists").exists()   # no post, no edition list


def test_a_failed_fetch_holds_a_quiet_week_instead_of_exiting_0(monkeypatch, tmp_path, capsys):
    sent = setup(monkeypatch, tmp_path, fail=("document 2026-12345", "full text: error: timed out"), quiet=True)
    _with_model(monkeypatch)
    rc = run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")])
    assert rc == 3 and sent == []                          # nothing to draft, but the run fails
    assert "HELD" in capsys.readouterr().err and not (tmp_path / "lists").exists()


def test_a_quiet_week_with_an_empty_listing_is_held(monkeypatch, tmp_path, capsys):
    """Nothing listed at all looks the same as a quiet week; quiet_exit holds it."""
    sent = setup(monkeypatch, tmp_path, quiet=True, documents=0)
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 3 and sent == []
    assert "listed no documents" in capsys.readouterr().err


def test_a_quiet_week_without_failures_still_exits_0(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path, quiet=True, documents=40)
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 0 and sent == []
    assert (tmp_path / "lists" / "2026-11-16.md").exists()


def test_a_missing_key_holds_the_send(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 3
    assert sent == ["draft"]


def test_a_missing_key_holds_a_quiet_week(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path, quiet=True)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 3 and sent == []


def test_a_clean_run_sends(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path)
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 0
    assert sent == ["send"]


def test_failures_do_not_stop_drafts(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path, fail=("subject", "boom"))
    _with_model(monkeypatch)
    assert run.main(["--week", "2026-11-16", "--mode", "draft", "--out", str(tmp_path / "out")]) == 0
    assert sent == ["draft"]


def test_the_model_client_is_topic_mails_retrying_one(monkeypatch):
    from fr_ai import llm
    made = []
    monkeypatch.setattr(topic_mail, "anthropic_client", lambda **kw: made.append(kw) or "retrying client")
    monkeypatch.setattr(llm, "_client", None)
    assert llm.client() == "retrying client" and llm.client() == "retrying client" and made == [{}]


def test_a_rerun_of_a_sent_week_builds_and_calls_nothing(monkeypatch, tmp_path, capsys):
    """The automatic retry after a send: the edition is already out, so no model call, no lists/ or log rewrite."""
    sent = setup(monkeypatch, tmp_path)
    monkeypatch.setenv("BUTTONDOWN_API_KEY", "k")
    asked = []
    monkeypatch.setattr(run, "already_sent", lambda edition: asked.append(edition) or True)
    monkeypatch.setattr(run, "build", lambda *a, **k: (_ for _ in ()).throw(AssertionError("built")))
    rc = run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")])
    assert rc == 0 and sent == [] and asked == [run.edition_key(dt.date(2026, 11, 16))]
    assert not (tmp_path / "lists").exists() and not (tmp_path / "out").exists()
    assert "already sent" in capsys.readouterr().out


def test_a_rerun_of_a_held_week_still_builds_and_sends(monkeypatch, tmp_path):
    sent = setup(monkeypatch, tmp_path)
    monkeypatch.setenv("BUTTONDOWN_API_KEY", "k")
    monkeypatch.setattr(run, "already_sent", lambda edition: False)   # a held week left a draft: not sent
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--no-llm", "--out", str(tmp_path / "out")]) == 3
    assert sent == ["draft"]


def test_the_post_is_written_from_sent_copy(monkeypatch, tmp_path):
    """A rerun that gets "skipped: already sent" archives what Buttondown sent, not the rebuilt text."""
    sent = setup(monkeypatch, tmp_path)
    _with_model(monkeypatch)
    monkeypatch.setattr(sys.modules["topic_mail"], "send", lambda *a, **k: {
        "action": "skipped: already sent", "status": "sent", "subject": "What went out", "body": "Sent body",
        "publish_date": "2026-11-17T14:00:00Z"})
    assert run.main(["--week", "2026-11-16", "--mode", "send", "--out", str(tmp_path / "out")]) == 0
    post = (tmp_path / "posts" / run.SLUG / "2026-11-16.md").read_text()
    assert "What went out" in post and "Sent body" in post and "\nB" not in post
