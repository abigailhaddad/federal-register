"""The weekly workflow uses topic-mail's send-mode action and notify workflow: a failed or cancelled run (a held send
exits 3, so it counts) opens an issue for scheduled runs and real dispatches, never for example, publish-example or
dry-run dispatches."""
from pathlib import Path

import yaml

WF = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "fr-ai-weekly.yml").read_text())
PIN = "@15335284bae4b61bf3212f8d4fb349de39259eed"   # GitHub needs the full commit in uses:


def test_notify_job_on_failure():
    job = WF["jobs"]["notify"]
    assert job["needs"] == "week" and job["if"] == "always()"
    assert job["uses"] == "abigailhaddad/topic-mail/.github/workflows/notify.yml" + PIN
    assert job["permissions"] == {"issues": "write"}
    w = job["with"]
    assert w["result"] == "${{ needs.week.result }}"
    assert w["example"] == "${{ inputs.example == true }}" and w["mode"] == "${{ inputs.mode || '' }}"
    assert w["test"] == "${{ inputs.publish_example_from_run != '' }}"
    for t in ("Federal Register weekly scheduled run failed", "{0} weekly run failed",
              "AI news in the Federal Register weekly run failed"):
        assert t in w["title"]
    assert WF["permissions"]["issues"] == "write" and WF["permissions"]["contents"] == "write"   # nothing removed


def test_build_step_uses_send_mode():
    steps = WF["jobs"]["week"]["steps"]
    build = next(s for s in steps if s.get("name") == "Build the week")
    assert build["uses"] == "abigailhaddad/topic-mail/.github/actions/send-mode" + PIN
    w = build["with"]
    assert w["scheduled-args"] == "--open-issues" and "on-held" not in w   # a held send fails the step: nothing is saved
    assert '"$@"' in w["run"] and "${{" not in w["run"]
    publish = next(s for s in steps if s.get("name") == "Publish an approved example")
    assert "publish_example_from_run" in publish["if"] and "publish_example_from_run" in build["if"]
    assert "${{" not in publish["run"]


def test_a_scheduled_dispatch_acts_as_the_scheduled_run():
    # The newsletter-cron Worker (abigailhaddad/topic-mail cron-trigger/) starts the Monday run with a dispatch,
    # scheduled: true, because GitHub's schedule fired hours late or not at all. That dispatch must run every topic,
    # send like a scheduled run, and notify like one.
    on = WF[True]
    assert on["workflow_dispatch"]["inputs"]["scheduled"] == {
        "description": "Act as the scheduled run (used by the newsletter-cron Worker)", "type": "boolean", "default": False}
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "fr-ai-weekly.yml").read_text()
    both = "(github.event_name == 'schedule' || inputs.scheduled)"
    assert text.count(both) == 2                                   # the topic matrix and the issue title
    assert "event_name == 'schedule'" not in text.replace(both, "")  # no test of the event that ignores the input
    assert WF["jobs"]["week"]["strategy"]["matrix"]["topic"].startswith("${{ " + both + " && fromJSON(")
    build = next(s for s in WF["jobs"]["week"]["steps"] if s.get("name") == "Build the week")
    assert build["with"]["scheduled"] == "${{ inputs.scheduled }}"
    assert WF["jobs"]["notify"]["with"]["scheduled"] == "${{ inputs.scheduled == true }}"


def test_mirror_workflows_notify_through_topic_mail():
    """The 2026-12-03 daily run hit its timeout (cancelled); an `if: failure()` step never ran. notify.yml sees it."""
    root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    for name, job in (("mirror-daily.yml", "daily"), ("mirror-backfill.yml", "backfill")):
        text = (root / name).read_text()
        wf = yaml.safe_load(text)
        assert "if: failure()" not in text
        n = wf["jobs"]["notify"]
        assert n["needs"] == job and n["if"] == "always()" and n["permissions"] == {"issues": "write"}
        assert n["uses"] == "abigailhaddad/topic-mail/.github/workflows/notify.yml" + PIN
        assert n["with"]["result"] == "${{ needs." + job + ".result }}"
