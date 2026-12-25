"""
Times the steps of Isoko's pipeline on this computer (Lab 5 of the course). Nothing leaves the computer except pip's downloads.

    python tools/time_steps.py <new work folder> <result.json>        one round; the result is added to the file

One round, in a copy of the project and with new virtual environments, like a new machine of a pipeline:

    check       python isoko_core.py check prices.csv               no libraries needed
    venv        python -m venv
    install     pip install -r requirements-dev.txt                  everything from the internet (--no-cache-dir)
    fill        the same into a second environment, with an empty cache folder: fills the cache (not a step of the pipeline)
    install, cached     the same into a third environment, from the cache folder
    tests       python -m pytest -q
    tests, one file changed     the same with the change of Friday evening (see lab): the exit code must be 1

The work folder is about 200 MB; delete it after the round.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
FILES = ["app.py", "isoko_core.py", "reports.py", "prices.csv", "test_isoko.py", "test_reports.py", "requirements.txt",
         "requirements-dev.txt"]
FRIDAY = ("order by price_rwf, market\", (item, month)).fetchall()\n        if not rows:",
          "order by price_rwf desc, market\", (item, month)).fetchall()\n        if not rows:")


def main() -> None:
    work, result = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    work.mkdir(parents=True)
    code = work / "isoko"
    code.mkdir()
    for name in FILES:
        shutil.copyfile(PROJECT / name, code / name)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "ISOKO_"))}
    env.update(PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    steps, notes = [], {}

    def python_of(name: str) -> str:
        return str(work / name / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))

    def step(name: str, *command: str, expect: int = 0) -> str:
        began = time.perf_counter()
        done = subprocess.run(command, cwd=code, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=300)
        seconds = round(time.perf_counter() - began, 2)
        if done.returncode != expect:
            raise SystemExit(f"{name}: exit code {done.returncode}\n{done.stdout[-1500:]}\n{done.stderr[-1500:]}")
        steps.append({"step": name, "seconds": seconds, "code": done.returncode})
        print(f"{seconds:7.2f} s  {name}", flush=True)
        return done.stdout

    install = ["-m", "pip", "install", "--quiet", "-r", "requirements-dev.txt"]
    step("check", sys.executable, "isoko_core.py", "check", "prices.csv")
    step("venv", sys.executable, "-m", "venv", str(work / "cold"))
    step("install", python_of("cold"), *install, "--no-cache-dir")
    step("(second venv)", sys.executable, "-m", "venv", str(work / "fill"))
    step("(fill the cache)", python_of("fill"), *install, "--cache-dir", str(work / "cache"))
    step("(third venv)", sys.executable, "-m", "venv", str(work / "warm"))
    step("install, cached", python_of("warm"), *install, "--cache-dir", str(work / "cache"))
    tests = ["-m", "pytest", "-q", "-p", "no:cacheprovider"]
    green = step("tests", python_of("warm"), *tests)
    core = (code / "isoko_core.py").read_text(encoding="utf-8")
    assert core.count(FRIDAY[0]) == 1, "the line of the Friday change was not found once"
    (code / "isoko_core.py").write_text(core.replace(*FRIDAY), encoding="utf-8")
    red = step("tests, the Friday change", python_of("warm"), *tests, expect=1)
    notes["green"] = green.strip().splitlines()[-1]
    notes["red"] = [line for line in red.splitlines() if re.match(r"^(E  |FAILED|\d+ failed)", line)][:12]
    notes["cache_mb"] = round(sum(p.stat().st_size for p in (work / "cache").rglob("*") if p.is_file()) / 1e6, 1)
    rounds = json.loads(result.read_text(encoding="utf-8")) if result.exists() else []
    rounds.append({"when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "python": platform.python_version(),
                   "system": f"{platform.system()} {platform.release()}", "steps": steps, **notes})
    result.write_text(json.dumps(rounds, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(notes, indent=1))


if __name__ == "__main__":
    main()
