"""
Turns the raw recording of tools/record_containers.py into the data files of Labs 3 and 4 of the course:

    python tools/container_data.py <recording folder> <course data folder> [<folder of a --timed recording>]

    image_builds.json    every build: what changed, the time of each step (or cached), the total time
    image_layers.json    every layer of the images isoko, isoko-colleague and isoko-test: sizes, folders, packages
    compose_runs.json    starts of Isoko and PostgreSQL, what survives, the kills, the backups and restores

It also prints the facts that the lessons quote, so that each number in the text can be traced to the recording.
Nothing personal goes into the data: no paths, no passwords, no names of other images or volumes.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from statistics import mean

RECORDED = "25 December 2026"
MACHINE = "a laptop with an Intel i7-1255U (Windows 11, Docker Desktop with WSL 2)"
GOOD_STEPS = [("FROM python:3.12-slim@sha256:…", ["base"]), ("RUN useradd --uid 10001 isoko", []), ("WORKDIR /app", []),
              ("COPY requirements.txt .", ["requirements.txt"]),
              ("RUN pip install --no-cache-dir -r requirements.txt", []), ("COPY prices.csv .", ["prices.csv"]),
              ("COPY app.py isoko_core.py ./", ["app.py", "isoko_core.py"])]
CONTEXT = ["requirements.txt", "requirements-dev.txt", "prices.csv", "app.py", "isoko_core.py", "test_isoko.py",
           "README.md", ".venv", "logs", "tools"]
COLLEAGUE_STEPS = [("FROM python:3.12-slim", ["base"]), ("WORKDIR /app", []), ("COPY . .", sorted(CONTEXT)),
                   ("RUN pip install -r requirements.txt", []), ("RUN rm -rf /root/.cache/pip", [])]
CHANGE = {"first": "first", "nothing": "nothing", "app-line": "app.py", "app-back": "app.py back", "readme": "README.md",
          "august": "prices.csv", "test-target": "--target test", "requirements": "requirements.txt"}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def commands(phase: Path) -> list[dict]:
    return [json.loads(line) for line in (phase / "commands.jsonl").read_text(encoding="utf-8").splitlines() if line]


def output(phase: Path, n: int, name: str, err: bool = False) -> str:
    path = phase / f"{n:03d}-{name}.{'err' if err else 'out'}"
    return path.read_text(encoding="utf-8") if path.exists() else ""


# ------------------------------------------------------------------------------------------------------------ builds

STEP = re.compile(r"^#(\d+) \[(?:[\w-]+ )?\d+/\d+\] (.+)$")
END = re.compile(r"^#(\d+) (?:DONE (\d+(?:\.\d+)?)s|(CACHED))$")
CONTEXT_SIZE = re.compile(r"^#\d+ transferring context: (\d+(?:\.\d+)?)([kMG]?B)")


def normal(step: str) -> str:
    """The words of a step as the Dockerfile has them (BuildKit writes FROM with the full name and the digest)."""
    step = step.strip()
    if step.startswith("FROM "):
        return "FROM python:3.12-slim@sha256:…" if "@sha256:" in step else "FROM python:3.12-slim"
    return step


def parse_build(log: str) -> dict:
    names, times, context = {}, {}, None
    for line in log.splitlines():
        if m := STEP.match(line):
            names[m.group(1)] = normal(m.group(2))
        elif m := END.match(line):
            times[m.group(1)] = None if m.group(3) else float(m.group(2))
        elif m := CONTEXT_SIZE.match(line):               # the .dockerignore file counts too: keep the biggest
            context = max(context or 0, float(m.group(1)) * {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9}[m.group(2)])
    return {"steps": {names[k]: times.get(k) for k in names}, "context_bytes": context}


def builds(lab3: Path) -> tuple[list[dict], dict]:
    facts = load(lab3 / "facts.json")
    result = []
    for b in facts["builds"]:
        dockerfile, rest = b["label"].split("-", 1)
        kind = re.sub(r"-\d+$", "", rest)
        log = output(lab3, b["n"], f"build-{b['label']}", err=True) + output(lab3, b["n"], f"build-{b['label']}")
        parsed = parse_build(log)
        chain = [s for s, _ in (GOOD_STEPS if dockerfile == "good" else COLLEAGUE_STEPS)]
        steps = {s: parsed["steps"].get(s) for s in chain} if kind != "test-target" else parsed["steps"]
        if kind == "first":
            steps = {s: (t if t is not None else 0.0) for s, t in steps.items()}   # FROM of a local image: nothing to do
        elif kind != "test-target":                       # FROM with a digest says DONE after looking the digest up; the
            steps = {s: None if s.startswith("FROM") else t for s, t in steps.items()}    # base itself is not built again
        result.append({"label": b["label"], "dockerfile": dockerfile, "change": CHANGE[kind], "seconds": b["seconds"],
                       "context_mb": round(parsed["context_bytes"] / 1e6, 3) if parsed["context_bytes"] else None,
                       "steps": steps, "ok": b["code"] == 0})
    return result, facts


# ------------------------------------------------------------------------------------------------------------ layers

def clean_created_by(text: str) -> str:
    text = re.sub(r"\s*# buildkit$", "", text.strip())
    return text.replace("RUN /bin/sh -c ", "RUN ").replace("|1 ", "").strip()


def base_label(text: str, index: int) -> str:
    t = text.lower()
    if "debian.sh" in t or t.startswith("# debian") or "add file:" in t or index == 0:
        return "the Debian files (the operating system)"
    if "./configure" in t or "make -j" in t:
        return "Python, built from its source code"
    if "ln -svt" in t or "for src in" in t:
        return "short names: python, pip, pydoc"
    if "apt-get install" in t:
        return "apt-get install: certificates, time zones"
    return clean_created_by(text)[:60]


def layers(lab3: Path, image: str, base_count: int) -> dict:
    files = sorted(lab3.glob(f"*-layers-{image}.json"))
    raw = load(files[-1])
    out = []
    for i, layer in enumerate(raw["layers"]):
        from_base = i < base_count
        step = base_label(layer["created_by"], i) if from_base else normal(clean_created_by(layer["created_by"]))
        entry = {"step": step, "from_base": from_base, "stored": layer["stored_bytes"], "size": layer["file_bytes"],
                 "files": layer["files"], "top": layer["top"][:8], "whiteouts": layer["whiteouts"][:10]}
        if layer["packages"]:
            entry["packages"] = [[re.sub(r"\.libs$", " (libraries)", n), s] for n, s in layer["packages"][:12]]
        else:
            entry["packages"] = []
        out.append(entry)
    return {"layers": out, "save_seconds": raw["seconds"]}


# ------------------------------------------------------------------------------------------------------------ compose

TS = re.compile(r"^(?P<service>[\w-]+)\s*\|\s*(?P<ts>\d{4}-\d\d-\d\dT[\d:.]+Z)\s(?P<text>.*)$")


def when(stamp: str) -> datetime:
    stamp = stamp.rstrip("Z")
    head, _, frac = stamp.partition(".")
    return datetime.fromisoformat(f"{head}.{(frac + '000000')[:6]}")


def boot_facts(lab4: Path, boot: dict, n_logs: int) -> dict:
    logs = output(lab4, n_logs, f"{boot['label']}-logs")
    states = boot["states"]
    db_start = when(states["db"]["StartedAt"]) if states.get("db") else None
    ready, started, error = None, None, None
    for line in logs.splitlines():
        m = TS.match(line)
        if not m:
            continue
        service, t, text = m.group("service"), when(m.group("ts")), m.group("text")
        if service.startswith("db") and "ready to accept connections" in text:
            ready = t                                              # the last one counts (after the first-boot set-up)
        if service.startswith("isoko") and '"event": "started"' in text and started is None:
            started = t
        if service.startswith("isoko") and "giving up" in text:
            error = json.loads(text[text.index("{"):]).get("error", "").strip()
    isoko_start = when(states["isoko"]["StartedAt"]) if states.get("isoko") else None
    return {"label": boot["label"], "compose": boot["variant"], "volume": "empty" if boot["fresh"] else "full",
            "db_ready_s": round((ready - db_start).total_seconds(), 2) if ready and db_start else None,
            "first_answer_s": round((started - db_start).total_seconds(), 2) if started and db_start else None,
            "isoko_answer_s": round((started - isoko_start).total_seconds(), 2) if started and isoko_start else None,
            "answer_from_up_s": boot["first_answer_s"], "isoko_error": error,
            "isoko_exit": states["isoko"]["ExitCode"] if states.get("isoko") and states["isoko"]["Status"] == "exited" else None}


def compose_runs(out: Path, timed: Path) -> dict:
    lab4 = timed / "lab4"                                    # seconds, kills and restores; what survives comes from `out`
    facts = load(lab4 / "facts.json")
    kept = load(out / "lab4" / "facts.json")
    log_numbers = {c["name"]: c["n"] for c in commands(lab4)}
    boots = []
    for boot in facts["boots"]:
        if boot["label"].startswith(("good-", "colleague-", "interval-")):
            boots.append(boot_facts(lab4, boot, log_numbers[f"{boot['label']}-logs"]))
    later = [b for b in boots if b["compose"] == "good" and b["volume"] == "full"]
    state = {}
    for variant in ("good", "novolume"):
        state[variant] = kept[f"state_{variant}"]
    steps = []
    for a, b in zip(state["good"], state["novolume"]):
        def show(x):
            return "-" if x["rows"] is None else x["rows"]
        note = "-" if a["note"] is None else ("yes" if a["note"] else "no")
        steps.append(f"note {note}, {show(a)} / {show(b)}")
    kills = []
    for k in facts["kills"]:
        acked = [a for a in k["answers"] if a["status"] == 201]
        kills.append({"commit": "on" if k["variant"] == "good" else "off", "run": k["run"], "sent": k["sent"],
                      "acknowledged": k["acknowledged"], "refused": k["statuses"].get("503", 0), "lost": len(k["lost"]),
                      "before_kill": sum(1 for a in acked if a["t"] < k["killed_at"]),
                      "reads_ok": k["reads"].get("200", 0), "reads": sum(k["reads"].values()), "db_back_s": k["db_back_s"]})
    fsync_text = output(lab4, log_numbers["pg-test-fsync"], "pg-test-fsync")
    m = re.search(r"^\s*fdatasync\s+([\d.]+) ops/sec\s+(\d+) usecs/op", fsync_text, re.M)
    drills = facts["drills"]
    return {"recorded": RECORDED, "machine": MACHINE,
            "boots": boots,
            "later_boot": {"db_ready_s": [b["db_ready_s"] for b in later],
                           "isoko_answer_s": [b["isoko_answer_s"] for b in later]},
            "state": {"steps": steps, "left_behind": kept["state_novolume_volumes"]["orphans"],
                      "rows_in_left_volume": kept["state_novolume_volumes"]["rows_in_oldest_orphan"]},
            "kills": kills,
            "fsync": {"ops": float(m.group(1)), "usecs": float(m.group(2))} if m else None,
            "backup": {"reports": int(facts["backup_rows"]), "custom_bytes": facts["dump_bytes"]["custom"],
                       "plain_bytes": facts["dump_bytes"]["plain"],
                       "dump_s": [c["seconds"] for c in commands(lab4) if c["name"].startswith("pg-dump-") and c["name"][-1].isdigit()],
                       "drills": [{"down_s": d["down_s"], "db_s": d["db_healthy_s"], "restore_s": d["restore_s"],
                                   "isoko_s": d["isoko_answer_s"], "total_s": d["total_s"], "rows": int(d["rows"])}
                                  for d in drills]}}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    out, data = Path(sys.argv[1]), Path(sys.argv[2])
    timed = Path(sys.argv[3]) if len(sys.argv) > 3 else out
    check = load(out / "check" / "facts.json")
    lab3 = out / "lab3"
    build_list, lab3_facts = builds(timed / "lab3")
    assert lab3_facts["base_digest"] == load(lab3 / "facts.json")["base_digest"], "the two recordings used different base images"
    pull = next(c for c in commands(lab3) if c["name"] == "pull-base")
    versions = check["versions"]
    image_builds = {"recorded": RECORDED, "machine": MACHINE, "docker": versions["engine"],
                    "compose": versions["compose"], "base": f"python:3.12-slim@{lab3_facts['base_digest']}",
                    "pull_seconds": round(pull["seconds"], 1),
                    "steps": {"good": [{"step": s, "uses": u} for s, u in GOOD_STEPS],
                              "colleague": [{"step": s, "uses": u} for s, u in COLLEAGUE_STEPS]},
                    "builds": build_list}
    base_inspect = json.loads(output(lab3, next(c["n"] for c in commands(lab3) if c["name"] == "base-inspect"),
                                     "base-inspect"))[0]
    base_count = len(base_inspect["RootFS"]["Layers"])
    image_layers = {"recorded": RECORDED, "base": image_builds["base"],
                    "images": {name: layers(lab3, name, base_count) for name in ("isoko", "isoko-colleague", "isoko-test")}}
    runs = compose_runs(out, timed)
    runs["docker"], runs["compose"] = versions["engine"], versions["compose"]
    for name, value in (("image_builds.json", image_builds), ("image_layers.json", image_layers),
                        ("compose_runs.json", runs)):
        text = json.dumps(value, indent=1, ensure_ascii=False)
        (data / name).write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{name}: {len(text) / 1000:.1f} kB")


if __name__ == "__main__":
    main()
