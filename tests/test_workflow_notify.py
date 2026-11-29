"""The weekly workflow uses topic-mail's send-mode action and notify workflow: a failed or cancelled run (a held send
exits 3, so it counts) opens an issue for scheduled runs and real dispatches, never for example, publish-example or
dry-run dispatches."""
from pathlib import Path

import yaml

WF = yaml.safe_load((Path(__file__).resolve().parents[1] / ".github" / "workflows" / "fr-ai-weekly.yml").read_text())
PIN = "@3d09370028740339283578e4c96206193b0f730a"   # GitHub needs the full commit in uses:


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
