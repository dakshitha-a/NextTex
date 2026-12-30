"""A lane is retried for want of a runner, and for nothing else.

The jobs below have the shape GitHub's API gave for the runs of 7 and
21 December 2026, whose macOS jobs were cancelled without a machine.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "retry_unstarted.py"
spec = importlib.util.spec_from_file_location("retry_unstarted", SCRIPT)
retry_unstarted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retry_unstarted)

PASSED = {"name": "native (ubuntu-latest)", "conclusion": "success",
          "runner_id": 7, "steps": [{"name": "Set up job"}]}
SKIPPED = {"name": "distros", "conclusion": "skipped", "runner_id": 0, "steps": []}
UNSTARTED = {"name": "native (macos-latest)", "conclusion": "cancelled",
             "runner_id": 0, "steps": []}
FAILED = {"name": "native (windows-latest)", "conclusion": "failure",
          "runner_id": 8, "steps": [{"name": "Set up job"}]}
# Reached its own timeout-minutes: cancelled too, but on a machine.
TIMED_OUT = {**FAILED, "name": "update (macos-latest)", "conclusion": "cancelled"}


def run(**changes) -> dict:
    return {"id": 1, "html_url": "https://example.invalid/1", "status": "completed",
            "conclusion": "failure", "run_attempt": 1, **changes}


def test_jobs_that_never_got_a_runner_are_asked_for_again():
    again, why = retry_unstarted.decide(run(), [PASSED, SKIPPED, UNSTARTED])
    assert again
    assert "native (macos-latest)" in why and "ubuntu" not in why


@pytest.mark.parametrize("real", [FAILED, TIMED_OUT])
def test_a_job_that_ran_and_did_not_pass_stays_red(real):
    again, why = retry_unstarted.decide(run(), [UNSTARTED, real])
    assert not again
    assert real["name"] in why


@pytest.mark.parametrize("changes", [
    {"conclusion": "success"},
    {"conclusion": "cancelled"},
    {"status": "in_progress", "conclusion": None},
    {"run_attempt": retry_unstarted.MAX_ATTEMPTS},
])
def test_a_run_that_is_not_waiting_on_a_runner_is_left_alone(changes):
    assert not retry_unstarted.decide(run(**changes), [UNSTARTED])[0]


BASE = "repos/someone/NextTex/actions"


def answered(monkeypatch, jobs: dict[str, list[dict]], broken: str = "") -> list[str]:
    """Run it against these jobs, by workflow; what it asked to re-run."""
    ids = {"install.yml": 1, "python.yml": 2}
    posts = []

    def gh(*args):
        if args[0] == "-X":
            posts.append(args[2])
            return {}
        for workflow, number in ids.items():
            if f"/workflows/{workflow}/" in args[0]:
                if workflow == broken:
                    raise subprocess.CalledProcessError(1, "gh")
                assert ("branch=master" in args[0]) == (workflow == "python.yml")
                return {"workflow_runs": [run(id=number)] if workflow in jobs else []}
            if f"/runs/{number}/jobs" in args[0]:
                return {"jobs": jobs[workflow]}
        raise AssertionError(args)

    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/NextTex")
    monkeypatch.setattr(retry_unstarted, "gh", gh)
    assert retry_unstarted.main() == (1 if broken else 0)
    return posts


@pytest.mark.parametrize("install, python, again", [
    ([UNSTARTED], [PASSED], [1]),
    ([PASSED], [PASSED, UNSTARTED], [2]),
    ([UNSTARTED], [UNSTARTED], [1, 2]),
    ([FAILED], [UNSTARTED, FAILED], []),
])
def test_each_workflow_is_decided_on_its_own(monkeypatch, install, python, again):
    posts = answered(monkeypatch, {"install.yml": install, "python.yml": python})
    assert posts == [f"{BASE}/runs/{number}/rerun-failed-jobs" for number in again]


def test_a_workflow_with_no_run_or_no_answer_does_not_stop_the_other(monkeypatch):
    again = [f"{BASE}/runs/2/rerun-failed-jobs"]
    assert answered(monkeypatch, {"python.yml": [UNSTARTED]}) == again
    assert answered(monkeypatch, {"python.yml": [UNSTARTED]}, broken="install.yml") == again
