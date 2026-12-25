"""
Turns the raw recordings into the data files of Labs 5 and 6 of the course:

    python -I tools/delivery_data.py <analytics/cloud> <course data folder>

    pipeline_runs.json    8 runs of FastAPI's workflow "Test" on GitHub: jobs, steps and seconds (tools/record_pipelines.py)
    isoko_steps.json      Isoko's own steps on our laptop (tools/time_steps.py), the digests of the images that Lab 3 built
                          (tools/record_containers.py), and a test that fails only sometimes (tools/record_flaky.py)
    release_runs.json     wrong answers of a version without its lock at different loads (tools/record_load.py), and three canaries of
                          five minutes with canary.py and farmers.py

It reads, in the first folder: labs56/github/recording-1/runs.json, labs56/isoko/steps.json, labs56/isoko/flaky.json,
labs56/load2/*.json, labs56/canary/five-*/proxy-5-40.txt and labs34-timed-2026-12-25/lab3/*-build-*.err. Nothing personal is in the recordings or in the data.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

NEEDS = {"changes": [], "test": ["changes"], "benchmark": ["changes"], "benchmark-walltime": ["changes"],
         "regression-test": [], "coverage-combine": ["test"],
         "test-alls-green": ["test", "coverage-combine", "benchmark", "regression-test"]}     # `needs:` in test.yml
MACHINES = {"ubuntu-latest": "Linux", "windows-latest": "Windows", "macos-latest": "macOS"}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def seconds(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def pipeline_runs(raw: dict) -> dict:
    runs = []
    for run in raw["runs"]:
        jobs = [j for j in run["jobs"] if j["result"] != "skipped"]
        zero = min(seconds(j["created"]) for j in jobs)
        rows = []
        for j in sorted(jobs, key=lambda j: (seconds(j["started"]), j["name"])):
            kind = j["name"].split(" (")[0]
            steps: dict[str, int] = {}
            for s in j["steps"]:
                if s["result"] != "skipped":
                    took = int(seconds(s["completed"]) - seconds(s["started"]))
                    if took:
                        steps[s["name"]] = steps.get(s["name"], 0) + took
            rows.append({"name": j["name"], "kind": kind, "needs": NEEDS[kind], "machine": MACHINES.get(j["machine"][0], "own machine"),
                         "ready": int(seconds(j["created"]) - zero), "start": int(seconds(j["started"]) - zero),
                         "end": int(seconds(j["completed"]) - zero), "result": j["result"], "steps": steps})
        runs.append({"run": run["number"], "link": run["link"], "when": run["created"], "jobs": rows})
    return {"read": raw["read"][:10], "source": "GitHub's public API, without a login", "repository": raw["repository"],
            "workflow": raw["workflow"], "runs": runs}


def digests(lab3: Path) -> list[dict]:
    """The digest of every image that Lab 3 built, in the order of the builds."""
    out = []
    for path in sorted(lab3.glob("*-build-*.err")):
        label = re.sub(r"^\d+-build-", "", path.stem)
        found = re.search(r"exporting manifest (sha256:[0-9a-f]{64})", path.read_text(encoding="utf-8"))
        if label.startswith("good-") and found and "test-target" not in label:
            out.append({"build": label.removeprefix("good-"), "digest": found.group(1)})
    return out


def isoko_steps(cloud: Path) -> dict:
    rounds = load(cloud / "labs56/isoko/steps.json")
    flaky = load(cloud / "labs56/isoko/flaky.json")
    return {"recorded": "25 December 2026", "machine": "a laptop with an Intel i7-1255U, Windows 11, Python " + rounds[0]["python"],
            "rounds": [{s["step"]: s["seconds"] for s in r["steps"] if not s["step"].startswith("(")} for r in rounds],
            "cache_mb": rounds[0]["cache_mb"], "green": rounds[0]["green"], "red": rounds[0]["red"][-1],
            "digests": digests(cloud / "labs34-timed-2026-12-25/lab3"),
            "flaky": {"threads": flaky["threads"], "questions": flaky["questions"], "without the lock": flaky["without the lock"],
                      "with the lock": flaky["with the lock"]}}


def release_runs(cloud: Path) -> dict:
    rows = []
    for path in sorted((cloud / "labs56/load2").glob("*.json")):
        rows += load(path)
    rows.sort(key=lambda r: (r["per_second"], r["when"]))
    keep = ("per_second", "seconds", "requests", "errors", "wrong_status", "wrong_body", "no_answer")

    def canary(folder: Path) -> dict:
        """The last line of the proxy: what both versions had given by then. And what the farmers got."""
        last = re.findall(r"^ *([\d.]+) s  share ([\d.]+) % +old: (\d+) answers, (\d+) errors +new: (\d+) answers, (\d+) errors",
                          (folder / "proxy-5-40.txt").read_text(encoding="utf-8"), re.M)[-1]
        farmers = (folder / "farmers-5-40.txt").read_text(encoding="utf-8")
        polite = re.search(r"\b404: (\d+)", farmers)             # every question of farmers.py has a price: a 404 is wrong
        return {"share": 5, "per_second": 40, "seconds": 300, "new_answers": int(last[4]), "new_errors": int(last[5]),
                "old_errors": int(last[3]), "wrong_404": int(polite[1]) if polite else 0}

    canaries = [canary(folder) for folder in sorted((cloud / "labs56/canary").glob("five-*"))]
    return {"recorded": "25 December 2026", "machine": "a laptop with an Intel i7-1255U (its slow cores), Windows 11, Python "
            + rows[0]["python"], "version": "Isoko without its lock (no_lock.py)", "runs": [{k: r[k] for k in keep} for r in rows],
            "canaries": canaries}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cloud, data = Path(sys.argv[1]), Path(sys.argv[2])
    files = {"pipeline_runs.json": lambda: pipeline_runs(load(cloud / "labs56/github/recording-1/runs.json")),
             "isoko_steps.json": lambda: isoko_steps(cloud), "release_runs.json": lambda: release_runs(cloud)}
    for name in sys.argv[3:] or files:
        text = json.dumps(files[name](), indent=None if name == "pipeline_runs.json" else 1, ensure_ascii=False)
        (data / name).write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{name}: {len(text) / 1000:.1f} kB")


if __name__ == "__main__":
    main()
