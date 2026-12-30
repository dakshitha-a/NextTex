"""Re-run the jobs that never got a runner, of two workflows nobody waits on.

Run by `.github/workflows/install-retry.yml`.  GitHub gives up on a job that
has waited about fifteen minutes for a hosted runner and marks it cancelled,
which paints the run red although nothing in the repository was tested.  It
did that to both macOS jobs on 7 and 21 December 2026.  `timeout-minutes`
does not help, because it counts from when a job starts; only asking again
later does.  On 30 December 2026 it did it to the macOS job of `python` on
`master`, which left a red cross on the release.

So this looks at the latest weekly install run, and at the latest `python` run
on `master`.  A pull request's runs are its author's to watch.

A job that ran and failed is an answer, so it is never asked again: a run
holding one is left alone and stays red, even if other jobs in it never
started, because GitHub's re-run takes every unsuccessful job together.

Standard library only, on the runner's bare interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

WATCHED = (
    ("install.yml", "event=schedule"),
    ("python.yml", "event=push&branch=master"),
)

# The first attempt and four more.  A shortage that outlasts them is worth
# a person's attention, and so stays red.
MAX_ATTEMPTS = 5


def never_started(job: dict) -> bool:
    """Whether GitHub cancelled this job without ever giving it a machine."""
    return (
        job.get("conclusion") == "cancelled"
        and not job.get("runner_id")
        and not job.get("steps")
    )


def decide(run: dict, jobs: list[dict]) -> tuple[bool, str]:
    """Whether to re-run the run's unsuccessful jobs, and why."""
    if run.get("status") != "completed":
        return False, "it has not finished"
    # A run a person cancelled concludes `cancelled`, and that was meant.
    if run.get("conclusion") != "failure":
        return False, f"it concluded {run.get('conclusion')}"
    unsuccessful = [
        job for job in jobs if job.get("conclusion") not in ("success", "skipped")
    ]
    if not unsuccessful:
        return False, "no unsuccessful job is listed"
    real = [job["name"] for job in unsuccessful if not never_started(job)]
    if real:
        return False, "these ran and did not pass: " + ", ".join(real)
    names = ", ".join(job["name"] for job in unsuccessful)
    if run.get("run_attempt", 1) >= MAX_ATTEMPTS:
        return False, f"{MAX_ATTEMPTS} attempts found no runner for: {names}"
    return True, f"these never got a runner: {names}"


def gh(*args: str) -> dict:
    done = subprocess.run(
        ["gh", "api", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    )
    return json.loads(done.stdout or "{}")


def look(base: str, workflow: str, which: str) -> None:
    """Re-run the workflow's latest such run, if that is what it needs."""
    runs = gh(f"{base}/workflows/{workflow}/runs?{which}&per_page=1")
    if not runs["workflow_runs"]:
        print(f"{workflow}: no such run yet")
        return
    run = runs["workflow_runs"][0]
    jobs = gh(f"{base}/runs/{run['id']}/jobs?per_page=100")["jobs"]
    again, why = decide(run, jobs)
    print(f"{run['html_url']} attempt {run['run_attempt']}: {why}")
    if again:
        gh("-X", "POST", f"{base}/runs/{run['id']}/rerun-failed-jobs")
        print("re-running them")
    else:
        print("left alone")


def main() -> int:
    base = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions"
    failed = False
    for workflow, which in WATCHED:
        try:
            look(base, workflow, which)
        except subprocess.CalledProcessError as error:
            # Said, and red at the end, but the other is still looked at.
            print(f"{workflow}: {error}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
