"""
Reads the public times of a real pipeline from GitHub, without a login (Lab 5 of the course).

    python -I tools/record_pipelines.py <new folder>            about 10 requests; GitHub allows 60 an hour without a login

The pipeline is the workflow "Test" of FastAPI, the library that Isoko uses: the last successful runs on its main branch.
Kept per run: number, link, event, attempt, start and end. Kept per job: name, kind of machine, created, start, end, result, and
the same for its steps. Everything else in GitHub's answer (accounts, names, e-mail addresses, commit messages) is dropped
in memory, before anything is written to the disk. No token is read or sent.
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO, WORKFLOW, RUNS = "fastapi/fastapi", "test.yml", 8
API = f"https://api.github.com/repos/{REPO}/actions"


def get(url: str) -> dict:
    request = urllib.request.Request(url, headers={"accept": "application/vnd.github+json", "user-agent": "course-recorder"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        left = answer.headers.get("x-ratelimit-remaining")
        print(f"{left:>3} requests left  {url}")
        return json.load(answer)


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True)                                  # a new folder each time: a recording is never overwritten
    found = get(f"{API}/workflows/{WORKFLOW}/runs?branch=master&event=push&status=success&per_page=30")
    runs = []
    for run in found["workflow_runs"][:RUNS]:
        jobs = get(f"{API}/runs/{run['id']}/jobs?per_page=100")
        if jobs["total_count"] != len(jobs["jobs"]):
            raise SystemExit(f"run {run['run_number']}: more than one page of jobs")
        runs.append({"number": run["run_number"], "link": run["html_url"], "event": run["event"], "attempt": run["run_attempt"],
                     "created": run["created_at"], "started": run["run_started_at"], "updated": run["updated_at"],
                     "result": run["conclusion"],
                     "jobs": [{"name": j["name"], "machine": j["labels"], "created": j["created_at"], "started": j["started_at"],
                               "completed": j["completed_at"], "result": j["conclusion"],
                               "steps": [{"name": s["name"], "started": s["started_at"], "completed": s["completed_at"],
                                          "result": s["conclusion"]} for s in j["steps"]]} for j in jobs["jobs"]]})
    recording = {"read": datetime.now(timezone.utc).isoformat(timespec="seconds"), "repository": REPO, "workflow": WORKFLOW,
                 "found": found["total_count"], "runs": runs}
    (out / "runs.json").write_text(json.dumps(recording, indent=1), encoding="utf-8", newline="\n")
    print(f"{len(runs)} runs, {sum(len(r['jobs']) for r in runs)} jobs")


if __name__ == "__main__":
    main()
