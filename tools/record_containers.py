"""
Records what Labs 3 and 4 of the course show about containers: real builds, layers, starts, volumes and backups of
Isoko with Docker and Docker Compose, on this machine. It only records; tools/container_data.py turns the recording into
the course's data files.

    python tools/record_containers.py prepare <work>              build contexts in <work> (no Docker needed)
    python tools/record_containers.py check   <work> <out>        versions, and what exists before (kept in <work>)
    python tools/record_containers.py lab3    <work> <out>        19 builds, history, layers, runs
    python tools/record_containers.py lab4    <work> <out>        compose: starts, state, backups, a kill, fsync
    python tools/record_containers.py ubuntu  <work> <out>        the laptop commands of Labs 1 and 2 in ubuntu:24.04
    python tools/record_containers.py cleanup <work> <out>        removes exactly what the other phases created

lab3 and lab4 with --timed record only the steps whose seconds the lessons quote (the builds; the starts, kills, restores
and the disk), after a full recording and on a quiet computer. container_data.py takes that folder as a third argument.

<work> is a scratch folder (contexts, the list of what existed before, dumps); <out> keeps the raw recording: every
command with its time, exit code and output, and the measurements. Nothing secret is written to <out>: the database
password lives only in <work>/lab4/.env. Images used: python:3.12-slim, postgres:17-alpine, ubuntu:24.04. Ports: 8230-8233
on 127.0.0.1 (the tests of test_reports.py use 8240-8249).
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
COURSE_DATA = PROJECT.parents[1] / "courses" / "cloud-devops-labs" / "data"
BASE, DB_IMAGE, UBUNTU = "python:3.12-slim", "postgres:17-alpine", "ubuntu:24.04"
LAB3_PORT, COLLEAGUE_PORT, LAB4_PORT = 8230, 8231, 8232
MIN_FREE_GB = 8.3
REQUIREMENTS_LAB3 = "fastapi==0.168.4\nuvicorn==0.58.0\n"
PSYCOPG = "psycopg[binary]==3.3.11\n"
PROJECT_NAME = "isoko"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def free_gb() -> float:
    return shutil.disk_usage("C:\\" if sys.platform == "win32" else "/").free / 1e9


class Recorder:
    """Runs commands and keeps everything: one line per command in commands.jsonl, outputs in files beside it."""

    def __init__(self, out: Path, phase: str) -> None:
        self.dir = out / phase
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = open(self.dir / "commands.jsonl", "a", encoding="utf-8")
        self.n = len((self.dir / "commands.jsonl").read_text(encoding="utf-8").splitlines())
        self.facts: dict = {}
        facts = self.dir / "facts.json"
        if facts.exists():
            self.facts = json.loads(facts.read_text(encoding="utf-8"))

    def run(self, args: list[str], name: str, cwd: Path | None = None, input_bytes: bytes | None = None,
            timeout: float = 900, binary_out: Path | None = None) -> tuple[int, str, str, float]:
        self.n += 1
        stem = f"{self.n:03d}-{name}"
        started, t0 = now(), time.perf_counter()
        try:
            done = subprocess.run(args, cwd=cwd, input=input_bytes, capture_output=True, timeout=timeout)
            code, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired as error:
            code, out, err = -1, error.stdout or b"", (error.stderr or b"") + b"\n[timeout]"
        seconds = time.perf_counter() - t0
        if binary_out is not None:
            binary_out.write_bytes(out)
            text_out = f"[{len(out)} bytes written to {binary_out.name}]"
        else:
            text_out = out.decode("utf-8", "replace")
        text_err = err.decode("utf-8", "replace")
        (self.dir / f"{stem}.out").write_text(text_out, encoding="utf-8")
        if text_err:
            (self.dir / f"{stem}.err").write_text(text_err, encoding="utf-8")
        self.log.write(json.dumps({"n": self.n, "name": name, "args": args, "start": started,
                                   "seconds": round(seconds, 3), "code": code, "out_bytes": len(out)}) + "\n")
        self.log.flush()
        print(f"[{self.n:03d}] {name}: exit {code}, {seconds:.1f} s", flush=True)
        return code, text_out, text_err, seconds

    def note(self, key: str, value) -> None:
        self.facts[key] = value
        (self.dir / "facts.json").write_text(json.dumps(self.facts, indent=1, ensure_ascii=False), encoding="utf-8")

    def guard(self) -> None:
        gb = free_gb()
        if gb < MIN_FREE_GB:
            raise SystemExit(f"stop: only {gb:.2f} GB free on C:, the limit is {MIN_FREE_GB} GB")


# ----------------------------------------------------------------------------------------------- prepare (no Docker)

COLLEAGUE_DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -r requirements.txt
RUN rm -rf /root/.cache/pip
CMD uvicorn app:app --host 0.0.0.0 --port 8000
"""


def lab3_dockerfile(digest: str) -> str:
    """The project's Dockerfile as it is in Lab 3: no reports.py yet."""
    text = (PROJECT / "Dockerfile").read_text(encoding="utf-8")
    text = text.replace("COPY app.py isoko_core.py reports.py ./", "COPY app.py isoko_core.py ./")
    return text.replace("@sha256:FILL_IN_AT_RECORDING", f"@{digest}")


def july_prices() -> str:
    with open(PROJECT / "prices.csv", encoding="utf-8", newline="") as f:
        lines = f.read().splitlines(keepends=True)
    return lines[0] + "".join(line for line in lines[1:] if not line.startswith("2026-08"))


def prepare(work: Path) -> None:
    """Three build contexts, as a learner's folder looks after Lab 1 (with its .venv), and the Lab 4 folder."""
    ctx = work / "ctx"
    if ctx.exists():
        shutil.rmtree(ctx)
    for name in ("good", "colleague"):
        d = ctx / name
        d.mkdir(parents=True)
        for f in ("app.py", "isoko_core.py", "requirements-dev.txt", "test_isoko.py", "README.md"):
            shutil.copyfile(PROJECT / f, d / f)
        (d / "requirements.txt").write_text(REQUIREMENTS_LAB3, encoding="utf-8", newline="\n")
        (d / "prices.csv").write_text(july_prices(), encoding="utf-8", newline="")
        shutil.copytree(PROJECT / "logs", d / "logs")
        shutil.copytree(PROJECT / "tools", d / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(PROJECT / ".dockerignore", ctx / "good" / ".dockerignore")
    (ctx / "colleague" / "Dockerfile").write_text(COLLEAGUE_DOCKERFILE, encoding="utf-8", newline="\n")
    # The .venv of Lab 1 (python -m venv .venv; pip install fastapi uvicorn), made once and copied into both folders.
    venv = work / "lab1-venv"
    if not venv.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        pip = venv / ("Scripts" if sys.platform == "win32" else "bin") / "python"
        subprocess.run([str(pip), "-m", "pip", "install", "-q", "fastapi==0.168.4", "uvicorn==0.58.0"], check=True)
    for name in ("good", "colleague"):
        shutil.copytree(venv, ctx / name / ".venv", symlinks=True)
    lab4 = ctx / "lab4"
    lab4.mkdir()
    for f in ("app.py", "isoko_core.py", "reports.py", "prices.csv", "requirements.txt", "requirements-dev.txt",
              "test_isoko.py", "test_reports.py", ".dockerignore", "compose.yaml"):
        shutil.copyfile(PROJECT / f, lab4 / f)
    password = secrets.token_hex(16)
    (lab4 / ".env").write_text(f"DB_PASSWORD={password}\nISOKO_PORT={LAB4_PORT}\n", encoding="utf-8", newline="\n")
    size = sum(p.stat().st_size for p in (ctx / "good" / ".venv").rglob("*") if p.is_file())
    print(f"contexts ready in {ctx}; the .venv of Lab 1 holds {size / 1e6:.1f} MB")


# ----------------------------------------------------------------------------------------------- check

def check(work: Path, out: Path) -> None:
    r = Recorder(out, "check")
    r.guard()
    code, text, _, _ = r.run(["docker", "version", "--format", "{{json .}}"], "docker-version")
    if code:
        raise SystemExit("Docker is not running")
    v = json.loads(text)
    _, compose, _, _ = r.run(["docker", "compose", "version", "--short"], "compose-version")
    _, buildx, _, _ = r.run(["docker", "buildx", "version"], "buildx-version")
    _, info_text, _, _ = r.run(["docker", "info", "--format", "{{json .}}"], "docker-info")
    info = json.loads(info_text)
    keep = {k: info.get(k) for k in ("ServerVersion", "OperatingSystem", "OSType", "KernelVersion", "NCPU", "MemTotal",
                                     "Driver", "CgroupVersion", "Architecture")}
    keep["containerd_snapshotter"] = any("io.containerd.snapshotter" in str(x) for x in info.get("DriverStatus") or [])
    (r.dir / f"{r.n:03d}-docker-info.out").write_text(json.dumps(keep, indent=1), encoding="utf-8")   # only these
    r.note("versions", {"client": v["Client"].get("Version"), "engine": v["Server"].get("Version"),
                        "desktop": (v["Server"].get("Platform") or {}).get("Name"), "compose": compose.strip(),
                        "buildx": buildx.strip(), "info": keep, "date": now()})
    before = {}
    for key, args in (("containers", ["docker", "ps", "-aq", "--no-trunc"]),
                      ("images", ["docker", "images", "-q", "--no-trunc"]),
                      ("image_names", ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"]),
                      ("volumes", ["docker", "volume", "ls", "-q"]),
                      ("networks", ["docker", "network", "ls", "-q", "--no-trunc"])):
        res = subprocess.run(args, capture_output=True, text=True)
        before[key] = sorted(set(res.stdout.split()))
    res = subprocess.run(["docker", "buildx", "du", "--verbose"], capture_output=True, text=True)
    before["cache_ids"] = sorted(set(re.findall(r"^ID:\s+(\S+)", res.stdout, re.M)))
    res = subprocess.run(["docker", "system", "df"], capture_output=True, text=True)
    before["system_df"] = res.stdout
    (work / "before.json").write_text(json.dumps(before, indent=1), encoding="utf-8")   # scratch only: names of others
    clash = [n for n in before["image_names"] if n.split(":")[0] in ("isoko", "isoko-colleague", "isoko-test",
                                                                      "isoko-isoko", "isoko-bridge")]
    clash += [n for n in before["volumes"] if n.startswith(f"{PROJECT_NAME}_")]
    names = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
    clash += [n for n in names if n in ("isoko", "isoko-colleague", "labs34-ubuntu", "labs34-venv", "labs34-orphan")
              or n.startswith(f"{PROJECT_NAME}-")]
    r.note("clash", clash)
    if clash:
        raise SystemExit(f"stop: these names exist already and belong to somebody else: {clash}")
    r.note("present_before", {img: img in before["image_names"] for img in (BASE, DB_IMAGE, UBUNTU, "busybox:latest")})
    print("versions:", json.dumps(r.facts["versions"]))
    print("already there:", r.facts["present_before"], "clash:", clash)
    print("free on C:", round(free_gb(), 2), "GB")


# ----------------------------------------------------------------------------------------------- layers of an image

def summarize_layer(data: bytes) -> dict:
    """Files of one layer blob: count, bytes, whiteouts, bytes by folder, the biggest files."""
    if data[:2] == b"\x1f\x8b":
        raw, compression = gzip.decompress(data), "gzip"
    elif data[:4] == b"\x28\xb5\x2f\xfd":
        from compression import zstd                 # Python 3.14
        raw, compression = zstd.decompress(data), "zstd"
    else:
        raw, compression = data, "none"
    files, total, pyc, whiteouts, biggest = 0, 0, 0, [], []
    top, folders, packages = {}, {}, {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as layer:
        for m in layer:
            path = "/" + m.name.removeprefix("./").lstrip("/")
            base = path.rsplit("/", 1)[-1]
            if base.startswith(".wh."):
                whiteouts.append(path.rsplit("/", 1)[0] + "/" + base[4:])
                continue
            if not m.isfile():
                continue
            files += 1
            total += m.size
            if path.endswith(".pyc"):
                pyc += m.size
            parts = path.split("/")
            for view, depth in ((top, 3), (folders, 4)):
                key = "/".join(parts[:depth])
                view[key] = view.get(key, 0) + m.size
            if "/site-packages/" in path:
                name = path.split("/site-packages/", 1)[1].split("/")[0]
                name = re.sub(r"-[0-9][^/]*\.dist-info$", ".dist-info", name)
                packages[name] = packages.get(name, 0) + m.size
            biggest.append((m.size, path))
    biggest.sort(reverse=True)

    def ranked(view: dict, n: int) -> list:
        return sorted(([k, v] for k, v in view.items()), key=lambda kv: -kv[1])[:n]

    return {"compression": compression, "stored_bytes": len(data), "diff_id": "sha256:" + hashlib.sha256(raw).hexdigest(),
            "tar_bytes": len(raw), "files": files, "file_bytes": total, "pyc_bytes": pyc, "whiteouts": whiteouts[:50],
            "whiteout_count": len(whiteouts), "top": ranked(top, 15), "folders": ranked(folders, 25),
            "packages": ranked(packages, 40), "biggest": [[p, s] for s, p in biggest[:15]]}


def read_save(args: list[str]) -> tuple[dict, dict, int, str]:
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    small, layers = {}, {}
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for m in tar:
                if not m.isfile():
                    continue
                data = tar.extractfile(m).read()
                if m.size < 2_000_000 and data[:1] in (b"{", b"["):
                    try:
                        small[m.name] = json.loads(data)
                        continue
                    except ValueError:
                        pass
                try:
                    layers[m.name] = summarize_layer(data)
                except (tarfile.TarError, OSError, EOFError) as error:
                    layers[m.name] = {"error": str(error), "stored_bytes": len(data)}
    except tarfile.TarError as error:
        small["_error"] = str(error)
    finally:
        err = proc.stderr.read().decode("utf-8", "replace")
        proc.wait()
    return small, layers, proc.returncode, err


def image_layers(r: Recorder, image: str) -> dict:
    """docker save, read as a stream: no tar file is written to disk."""
    r.n += 1
    started = time.perf_counter()
    small, layers, code, err = read_save(["docker", "save", "--platform", "linux/amd64", image])
    if code or "manifest.json" not in small:
        small, layers, code, err2 = read_save(["docker", "save", image])
        err = err + "\n[retried without --platform]\n" + err2
    proc = type("P", (), {"returncode": code})
    manifest = small.get("manifest.json") or []
    result = {"image": image, "seconds": round(time.perf_counter() - started, 2), "code": proc.returncode, "stderr": err,
              "layers": []}
    if manifest:
        entry = manifest[0]
        config = small.get(entry["Config"], {})
        history = [h for h in config.get("history", []) if not h.get("empty_layer")]
        result["config_history"] = config.get("history", [])
        for i, name in enumerate(entry["Layers"]):
            item = dict(layers.get(name, {"missing": True}))
            item["blob"] = name
            item["created_by"] = history[i].get("created_by", "") if i < len(history) else ""
            result["layers"].append(item)
    (r.dir / f"{r.n:03d}-layers-{image.replace(':', '_').replace('/', '_')}.json").write_text(
        json.dumps(result, indent=1), encoding="utf-8")
    print(f"[{r.n:03d}] layers of {image}: {len(result['layers'])} layers, exit {proc.returncode}", flush=True)
    return result


# ----------------------------------------------------------------------------------------------- lab 3

def http_get(url: str, timeout: float = 2.0) -> tuple[int | None, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as answer:
            return answer.status, answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")
    except OSError as error:
        return None, type(error).__name__


def wait_healthy(r: Recorder, container: str, limit: float = 90) -> list:
    """Poll the container's state and health until it is healthy (or the limit), keep every change with its time."""
    t0, seen, last = time.perf_counter(), [], None
    while time.perf_counter() - t0 < limit:
        res = subprocess.run(["docker", "inspect", "--format",
                              "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
                              container], capture_output=True, text=True)
        state = res.stdout.strip()
        if state != last:
            seen.append([round(time.perf_counter() - t0, 2), state])
            last = state
        if state.endswith(" healthy") or state.startswith("exited"):
            break
        time.sleep(0.2)
    return seen


def keep_plain(member: tarfile.TarInfo, path: str) -> tarfile.TarInfo | None:
    """Unpack a Linux .venv on Windows: its few links (bin/python, lib64) are left out, every file is kept."""
    if member.issym() or member.islnk():
        return None
    return tarfile.data_filter(member, path)


def linux_venv(r: Recorder, work: Path) -> None:
    """The .venv of Lab 1 as a learner's Linux laptop has it (python -m venv; pip install), made in python:3.12-slim."""
    tar_path = work / "linux-venv.tar"
    code, _, _, _ = r.run(["docker", "run", "--rm", "--name", "labs34-venv", BASE, "sh", "-c",
                           "python -m venv /w/.venv >&2 && /w/.venv/bin/pip install -q --disable-pip-version-check "
                           "fastapi==0.168.4 uvicorn==0.58.0 >&2 && tar -C /w -cf - .venv"],
                          "linux-venv", binary_out=tar_path, timeout=600)
    if code or tar_path.stat().st_size < 1_000_000:
        r.note("venv", "made on Windows (the Linux one failed)")
        return
    for name in ("good", "colleague"):
        target = work / "ctx" / name
        shutil.rmtree(target / ".venv")
        with tarfile.open(tar_path) as tar:
            tar.extractall(target, filter=keep_plain)
    size = sum(p.stat().st_size for p in (work / "ctx" / "good" / ".venv").rglob("*") if p.is_file())
    r.note("venv", {"made_in": BASE, "bytes": size})
    tar_path.unlink()


def lab3(work: Path, out: Path, timed: bool = False) -> None:
    r = Recorder(out, "lab3")
    r.guard()
    good, colleague = work / "ctx" / "good", work / "ctx" / "colleague"
    if not good.exists():
        raise SystemExit("run prepare first")
    r.run(["docker", "pull", BASE], "pull-base", timeout=900)
    r.guard()
    if timed:                                            # the folders as they were at the start of the full recording
        for d in (good, colleague):
            shutil.copyfile(PROJECT / "app.py", d / "app.py")
            shutil.copyfile(PROJECT / "README.md", d / "README.md")
            (d / "requirements.txt").write_text(REQUIREMENTS_LAB3, encoding="utf-8", newline="\n")
            (d / "prices.csv").write_text(july_prices(), encoding="utf-8", newline="")
    else:
        linux_venv(r, work)
    _, digests, _, _ = r.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", BASE], "base-digest")
    digest = json.loads(digests)[0].split("@", 1)[1]
    r.note("base_digest", digest)
    r.run(["docker", "image", "inspect", BASE], "base-inspect")
    r.run(["docker", "history", "--no-trunc", "--human=false", "--format", "{{json .}}", BASE], "base-history")
    (good / "Dockerfile").write_text(lab3_dockerfile(digest), encoding="utf-8", newline="\n")
    builds = []

    def build(ctx: Path, tag: str, label: str, *extra: str) -> None:
        r.guard()
        code, _, err, seconds = r.run(["docker", "build", "--progress=plain", *extra, "-t", tag, "."],
                                      f"build-{label}", cwd=ctx)
        res = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}} {{.Size}}", tag],
                             capture_output=True, text=True)
        builds.append({"label": label, "tag": tag, "n": r.n, "code": code, "seconds": round(seconds, 2),
                       "image": res.stdout.strip()})
        r.note("builds", builds)

    app_py = (good / "app.py").read_text(encoding="utf-8")
    readme = (good / "README.md").read_text(encoding="utf-8")
    for k in (1, 2, 3):
        build(good, "isoko", f"good-first-{k}", "--no-cache")
    build(good, "isoko", "good-nothing")
    for k in (1, 2, 3):                                  # echo "# a change" >> app.py, as the lesson does
        (good / "app.py").write_text(app_py + "# a change\n" * k, encoding="utf-8", newline="\n")
        build(good, "isoko", f"good-app-line-{k}")
    (good / "app.py").write_text(app_py, encoding="utf-8", newline="\n")
    build(good, "isoko", "good-app-back")
    (good / "README.md").write_text(readme + "\nA line for the build test.\n", encoding="utf-8", newline="\n")
    build(good, "isoko", "good-readme")
    shutil.copyfile(PROJECT / "prices.csv", good / "prices.csv")                     # August arrives
    build(good, "isoko", "good-august")
    build(good, "isoko-test", "good-test-target", "--target", "test")
    (good / "requirements.txt").write_text(REQUIREMENTS_LAB3 + PSYCOPG, encoding="utf-8", newline="\n")
    build(good, "isoko-bridge", "good-requirements")
    (good / "requirements.txt").write_text(REQUIREMENTS_LAB3, encoding="utf-8", newline="\n")
    for k in (1, 2, 3):
        build(colleague, "isoko-colleague", f"colleague-first-{k}", "--no-cache")
    build(colleague, "isoko-colleague", "colleague-nothing")
    for k in (1, 2, 3):
        (colleague / "app.py").write_text(app_py + "# a change\n" * k, encoding="utf-8", newline="\n")
        build(colleague, "isoko-colleague", f"colleague-app-line-{k}")
    (colleague / "app.py").write_text(app_py, encoding="utf-8", newline="\n")
    build(colleague, "isoko-colleague", "colleague-app-back")
    (colleague / "README.md").write_text(readme + "\nA line for the build test.\n", encoding="utf-8", newline="\n")
    build(colleague, "isoko-colleague", "colleague-readme")
    shutil.copyfile(PROJECT / "prices.csv", colleague / "prices.csv")
    build(colleague, "isoko-colleague", "colleague-august")
    if timed:
        print("lab3, timed steps done; free on C:", round(free_gb(), 2), "GB")
        return

    for image in ("isoko", "isoko-colleague", "isoko-test"):
        r.run(["docker", "history", "--no-trunc", "--human=false", "--format", "{{json .}}", image], f"history-{image}")
        r.run(["docker", "image", "inspect", image], f"inspect-{image}")
    r.run(["docker", "history", "isoko"], "history-isoko-table")
    r.run(["docker", "image", "ls", "--format", "{{json .}}"], "image-ls")
    r.run(["docker", "image", "ls", "isoko"], "image-ls-isoko-table")
    r.run(["docker", "system", "df"], "system-df-after-builds")
    for image in ("isoko", "isoko-colleague", "isoko-test"):
        image_layers(r, image)
        r.guard()

    # Isoko runs, with the commands of the lesson (port 8230 instead of 8000): healthy, its answer, its user, a stop, a kill.
    price = "/prices?market=Kabuga&item=Beans%20(dry)"
    ps = ["docker", "ps", "--filter", "name=isoko", "--format", "{{.Names}}  {{.Status}}"]
    r.run(["docker", "run", "-d", "--name", "isoko", "-p", f"127.0.0.1:{LAB3_PORT}:8000", "isoko"], "run-isoko")
    r.run(ps, "ps-isoko-at-once")
    r.note("run_health", wait_healthy(r, "isoko"))
    r.run(ps, "ps-isoko-healthy")
    for path in (price, "/healthz"):
        r.note(f"get {path}", http_get(f"http://127.0.0.1:{LAB3_PORT}{path}"))
    r.run(["docker", "exec", "isoko", "id"], "exec-id")
    r.run(["docker", "exec", "isoko", "touch", "/app/x"], "exec-touch-app")
    r.run(["docker", "exec", "isoko", "sh", "-c", "tr '\\0' ' ' < /proc/1/cmdline"], "exec-pid1")
    r.run(["docker", "top", "isoko"], "top-isoko")
    r.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", "isoko"], "stats-isoko")
    r.run(["docker", "logs", "isoko"], "logs-isoko-before-stop")
    r.run(["docker", "stop", "isoko"], "stop-isoko")
    r.run(["docker", "inspect", "--format", "{{.State.ExitCode}}", "isoko"], "exit-isoko")
    r.run(["docker", "logs", "--tail", "8", "isoko"], "logs-isoko-after-stop")
    r.run(["docker", "rm", "isoko"], "rm-isoko")
    r.run(["docker", "run", "-d", "--name", "isoko", "-p", f"127.0.0.1:{LAB3_PORT}:8000", "isoko"], "run-isoko-again")
    r.note("kill_health", wait_healthy(r, "isoko"))
    r.run(["docker", "kill", "isoko"], "kill-isoko")
    time.sleep(1)
    r.run(["docker", "inspect", "--format", "{{.State.ExitCode}}", "isoko"], "exit-isoko-kill")
    r.run(["docker", "logs", "--tail", "4", "isoko"], "logs-isoko-kill")
    r.run(["docker", "rm", "isoko"], "rm-isoko-kill")
    # The colleague's image: who runs it, what is inside, how it stops.
    r.run(["docker", "run", "-d", "--name", "isoko-colleague", "-p", f"127.0.0.1:{COLLEAGUE_PORT}:8000",
           "isoko-colleague"], "run-colleague")
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < 60 and http_get(f"http://127.0.0.1:{COLLEAGUE_PORT}/healthz")[0] != 200:
        time.sleep(0.2)
    r.note("colleague_first_answer_s", round(time.perf_counter() - t0, 2))
    r.run(["docker", "exec", "isoko-colleague", "id"], "colleague-id")
    r.run(["docker", "exec", "isoko-colleague", "sh", "-c", "tr '\\0' ' ' < /proc/1/cmdline"], "colleague-pid1")
    r.run(["docker", "top", "isoko-colleague"], "top-colleague")
    r.run(["docker", "exec", "isoko-colleague", "sh", "-c",
           "ls -a /app; du -s --block-size=1 /app/.venv /app/logs /app/tools /root/.cache 2>&1"], "colleague-inside")
    r.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", "isoko-colleague"], "stats-colleague")
    r.run(["docker", "stop", "isoko-colleague"], "stop-colleague")
    r.run(["docker", "inspect", "--format", "{{.State.ExitCode}}", "isoko-colleague"], "exit-colleague")
    r.run(["docker", "logs", "--tail", "6", "isoko-colleague"], "logs-colleague-after-stop")
    r.run(["docker", "rm", "isoko-colleague"], "rm-colleague")
    print("lab3 done; free on C:", round(free_gb(), 2), "GB")


# ----------------------------------------------------------------------------------------------- lab 4

def compose_file(lab4: Path, name: str, text: str) -> Path:
    path = lab4 / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def variants(lab4: Path) -> dict[str, Path]:
    good = (lab4 / "compose.yaml").read_text(encoding="utf-8")
    colleague = good.replace("""    depends_on:
      db:
        condition: service_healthy
    restart: on-failure
""", """    depends_on: [db]
""").replace('      ISOKO_UNTIL: "2026-07"', '      ISOKO_UNTIL: "2026-07"\n      ISOKO_DB_ATTEMPTS: "1"')
    assert colleague != good and "service_healthy" not in colleague
    novolume = good.replace("    volumes:\n      - pgdata:/var/lib/postgresql/data       # the reports live here, outside every container\n", "")
    novolume = novolume.replace("\nvolumes:\n  pgdata:\n", "\n")
    assert novolume != good and "pgdata" not in novolume
    asynchronous = good.replace("    image: postgres:17-alpine\n",
                                "    image: postgres:17-alpine\n    command: [\"postgres\", \"-c\", \"synchronous_commit=off\"]\n")
    files = {"good": lab4 / "compose.yaml",
             "colleague": compose_file(lab4, "compose-colleague.yaml", colleague),
             "novolume": compose_file(lab4, "compose-novolume.yaml", novolume),
             "async": compose_file(lab4, "compose-async.yaml", asynchronous),
             "testport": compose_file(lab4, "compose-testport.yaml",
                                      "services:\n  db:\n    ports:\n      - \"127.0.0.1:8233:5432\"\n")}
    for interval in (1, 5, 10, 30):
        text = good.replace("      interval: 30s\n      timeout: 3s\n      retries: 3\n      start_period: 30s\n      start_interval: 1s\n",
                            f"      interval: {interval}s\n      timeout: 3s\n      retries: 3\n")
        assert text != good
        files[f"interval-{interval}"] = compose_file(lab4, f"compose-interval-{interval}.yaml", text)
    return files


class Compose:
    def __init__(self, r: Recorder, lab4: Path, files: dict[str, Path]) -> None:
        self.r, self.lab4, self.files = r, lab4, files

    def __call__(self, variant: str, *args: str, name: str, timeout: float = 600, input_bytes: bytes | None = None,
                 binary_out: Path | None = None, extra: tuple[str, ...] = ()):
        cmd = ["docker", "compose", "-f", self.files[variant].name, *[x for e in extra for x in ("-f", self.files[e].name)],
               *args]
        return self.r.run(cmd, name, cwd=self.lab4, timeout=timeout, input_bytes=input_bytes, binary_out=binary_out)


def boot(r: Recorder, c: Compose, variant: str, label: str, fresh: bool, limit: float = 75) -> dict:
    """Start the two services and watch: when does Isoko give its first answer, or stop for good?"""
    if fresh:
        c(variant, "down", "-v", name=f"{label}-down-v")
    else:
        c(variant, "down", name=f"{label}-down")
    url = f"http://127.0.0.1:{LAB4_PORT}/healthz"
    t0 = time.perf_counter()
    start_wall = now()
    proc = subprocess.Popen(["docker", "compose", "-f", c.files[variant].name, "up", "-d"], cwd=c.lab4,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    first, up_done, gone = None, None, None
    while time.perf_counter() - t0 < limit:
        if up_done is None and proc.poll() is not None:
            up_done = round(time.perf_counter() - t0, 2)
        status, _ = http_get(url, timeout=0.5)
        if status == 200:
            first = round(time.perf_counter() - t0, 2)
            break
        if up_done is not None:
            res = subprocess.run(["docker", "inspect", "--format", "{{.State.Status}} {{.RestartCount}}",
                                  f"{PROJECT_NAME}-isoko-1"], capture_output=True, text=True)
            if res.stdout.startswith("exited"):
                gone = gone or time.perf_counter()
                if time.perf_counter() - gone > 6:
                    break
            else:
                gone = None
        time.sleep(0.1)
    up_out = proc.communicate(timeout=180)[0].decode("utf-8", "replace")
    up_done = up_done or round(time.perf_counter() - t0, 2)
    code, logs, _, _ = c(variant, "logs", "--timestamps", "--no-color", name=f"{label}-logs")
    states = {}
    for service in ("db", "isoko"):
        res = subprocess.run(["docker", "inspect", "--format", "{{json .State}}", f"{PROJECT_NAME}-{service}-1"],
                             capture_output=True, text=True)
        try:
            states[service] = json.loads(res.stdout)
        except ValueError:
            states[service] = None
    result = {"label": label, "variant": variant, "fresh": fresh, "start": start_wall, "up_seconds": up_done,
              "first_answer_s": first, "up_output": up_out[-3000:], "states": states}
    boots = r.facts.get("boots", [])
    boots.append(result)
    r.note("boots", boots)
    print(f"  boot {label}: first answer {first} s, compose up {up_done} s", flush=True)
    return result


def post_reports(rows: list[dict], threads: int = 4, until: float | None = None, kill_at: float | None = None,
                 kill=None) -> dict:
    """Agents send reports. Each answer is kept: 201 with the id, or the status, or the error. One reader asks prices."""
    url = f"http://127.0.0.1:{LAB4_PORT}/reports"
    lock, answers, reads, stop = threading.Lock(), [], [], threading.Event()
    index = {"next": 0}
    t0 = time.perf_counter()

    def take():
        with lock:
            i = index["next"]
            index["next"] += 1
        if until is None and i >= len(rows):
            return None
        return i, rows[i % len(rows)]

    def agent(k: int) -> None:
        while not stop.is_set():
            got = take()
            if got is None:
                return
            i, row = got
            body = json.dumps({"agent": f"a-{k}", "market": row["market"], "item": row["item"],
                               "month": row["month"], "price_rwf": float(row["price_rwf"])}).encode()
            req = urllib.request.Request(url, data=body, method="POST", headers={"content-type": "application/json"})
            sent = time.perf_counter() - t0
            try:
                with urllib.request.urlopen(req, timeout=10) as answer:
                    status, payload = answer.status, json.loads(answer.read())
            except urllib.error.HTTPError as error:
                status, payload = error.code, {}
            except OSError as error:
                status, payload = None, {"error": type(error).__name__}
            with lock:
                answers.append({"t": round(sent, 3), "status": status, "id": payload.get("id"),
                                "error": payload.get("error")})
            if until is not None and time.perf_counter() - t0 > until:
                return

    def reader() -> None:
        while not stop.is_set():
            sent = time.perf_counter() - t0
            status, _ = http_get(f"http://127.0.0.1:{LAB4_PORT}/prices?market=Kabuga&item=Beans%20(dry)", timeout=2)
            with lock:
                reads.append({"t": round(sent, 3), "status": status})
            time.sleep(0.1)

    workers = [threading.Thread(target=agent, args=(k + 1,)) for k in range(threads)]
    watcher = threading.Thread(target=reader)
    for w in workers + [watcher]:
        w.start()
    killed = None
    if kill_at is not None:
        while time.perf_counter() - t0 < kill_at:
            time.sleep(0.01)
        killed = round(time.perf_counter() - t0, 3)
        kill()
    for w in workers:
        w.join()
    stop.set()
    watcher.join()
    return {"answers": sorted(answers, key=lambda a: a["t"]), "reads": reads, "killed_at": killed,
            "seconds": round(time.perf_counter() - t0, 3)}


def psql(c: Compose, variant: str, sql: str, name: str) -> str:
    return c(variant, "exec", "-T", "db", "psql", "-U", "isoko", "-d", "isoko", "-tAc", sql, name=name)[1].strip()


def wait_db(c: Compose, variant: str, label: str, limit: float = 60) -> float:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limit:
        res = subprocess.run(["docker", "inspect", "--format", "{{.State.Health.Status}}", f"{PROJECT_NAME}-db-1"],
                             capture_output=True, text=True)
        if res.stdout.strip() == "healthy":
            break
        time.sleep(0.2)
    return round(time.perf_counter() - t0, 2)


def wait_answer(want: float, limit: float = 90) -> float | None:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < limit:
        status, body = http_get(f"http://127.0.0.1:{LAB4_PORT}/prices?market=Kabuga&item=Beans%20(dry)", timeout=1)
        if status == 200 and json.loads(body).get("price_rwf") == want:
            return round(time.perf_counter() - t0, 2)
        time.sleep(0.1)
    return None


def kabuga(r: Recorder, key: str) -> None:
    status, body = http_get(f"http://127.0.0.1:{LAB4_PORT}/prices?market=Kabuga&item=Beans%20(dry)")
    answer = json.loads(body) if status == 200 else body
    r.note(key, {"status": status, "month": answer.get("month") if isinstance(answer, dict) else None,
                 "price_rwf": answer.get("price_rwf") if isinstance(answer, dict) else None})


LESSON_REPORT = {"agent": "a-07", "market": "Kabuga", "item": "Beans (dry)", "month": "2026-08", "price_rwf": 800}


def post_one(body: dict) -> tuple[int | None, str]:
    req = urllib.request.Request(f"http://127.0.0.1:{LAB4_PORT}/reports", data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as answer:
            return answer.status, answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")
    except OSError as error:
        return None, type(error).__name__


def laptop4(r: Recorder, c: Compose, dumps: Path) -> None:
    """The laptop part of Lab 4, command by command as the lesson shows it (port 8232 instead of 8000)."""
    price = f"http://127.0.0.1:{LAB4_PORT}/prices?market=Kabuga&item=Beans%20(dry)"
    seen = {}
    c("good", "down", "-v", name="laptop-clean")
    c("good", "up", "-d", "--build", name="laptop-up-build", timeout=600)
    seen["answer_after_up_s"] = wait_answer(650.0)
    c("good", "ps", "--format", "table {{.Service}}\t{{.Status}}", name="laptop-ps")
    seen["get_1"] = http_get(price)
    seen["post"] = post_one(LESSON_REPORT)
    seen["get_2"] = http_get(price)
    c("good", "down", name="laptop-down")
    c("good", "up", "-d", name="laptop-up")
    seen["answer_after_down_up_s"] = wait_answer(800.0)
    seen["get_3"] = http_get(price)
    r.run(["docker", "volume", "ls", "--filter", "name=isoko"], "laptop-volume-ls")
    c("good", "down", "-v", name="laptop-down-v")
    c("good", "up", "-d", name="laptop-up-after-v")
    seen["answer_after_down_v_s"] = wait_answer(650.0)
    seen["get_4"] = http_get(price)
    seen["post_again"] = post_one(LESSON_REPORT)
    c("good", "exec", "-T", "db", "pg_dump", "-U", "isoko", "-Fc", "isoko", name="laptop-pg-dump",
      binary_out=dumps / "laptop.dump")
    seen["dump_bytes"] = (dumps / "laptop.dump").stat().st_size
    c("good", "down", "-v", name="laptop-disaster")
    seen["up_wait_db_s"] = round(c("good", "up", "-d", "--wait", "db", name="laptop-up-wait-db")[3], 2)
    code, _, err, seconds = c("good", "exec", "-T", "db", "pg_restore", "-U", "isoko", "-d", "isoko", "--exit-on-error",
                              name="laptop-restore", input_bytes=(dumps / "laptop.dump").read_bytes())
    seen["restore"] = {"code": code, "seconds": round(seconds, 2), "stderr": err[-500:]}
    c("good", "up", "-d", name="laptop-up-after-restore")
    seen["answer_after_restore_s"] = wait_answer(800.0)
    seen["get_5"] = http_get(price)
    c("good", "logs", "--no-color", "isoko", name="laptop-isoko-logs")
    r.note("laptop", seen)
    c("good", "down", "-v", name="laptop-end")


def db_volume() -> str | None:
    res = subprocess.run(["docker", "inspect", "--format", "{{json .Mounts}}", f"{PROJECT_NAME}-db-1"],
                         capture_output=True, text=True)
    try:
        mounts = json.loads(res.stdout)
    except ValueError:
        return None
    names = [m.get("Name") for m in mounts if m.get("Type") == "volume"]
    return names[0] if names else None


def count_rows(c: Compose, variant: str, name: str) -> str:
    out = psql(c, variant, "select count(*) from reports", name)
    return out if out.isdigit() else f"error: {out[:80]}"


def state_sequence(r: Recorder, c: Compose, variant: str, august: list[dict]) -> None:
    """up, 134 reports, a note in Isoko, restart, recreate, down, up, down -v, up: what is left after each."""
    steps, volumes_seen = [], []

    def look(action: str, want: float | None) -> None:
        answer = wait_answer(want) if want is not None else None
        note = c(variant, "exec", "-T", "isoko", "cat", "/tmp/note.txt", name=f"{variant}-note-{len(steps)}")[0] == 0 \
            if want is not None else None
        volume = db_volume() if want is not None else None
        if volume and volume not in volumes_seen:
            volumes_seen.append(volume)
        rows = count_rows(c, variant, f"{variant}-count-{len(steps)}") if want is not None else None
        steps.append({"action": action, "rows": rows, "note": note, "answer_s": answer,
                      "volume": None if volume is None else (volume if not re.fullmatch(r"[0-9a-f]{64}", volume)
                                                              else f"anonymous-{volumes_seen.index(volume) + 1}")})
        r.note(f"state_{variant}", steps)

    c(variant, "down", "-v", name=f"{variant}-state-clean")
    c(variant, "up", "-d", name=f"{variant}-state-up")
    look("up", 650.0)
    sent = post_reports(august)
    r.note(f"state_{variant}_post", {"sent": len(sent["answers"]), "created": sum(a["status"] == 201 for a in sent["answers"]),
                                     "seconds": sent["seconds"]})
    look("send 134 reports", 800.0)
    c(variant, "exec", "-T", "isoko", "sh", "-c", "echo 'a note' > /tmp/note.txt", name=f"{variant}-write-note")
    look("write a note in Isoko", 800.0)
    c(variant, "restart", name=f"{variant}-restart")
    look("restart", 800.0)
    c(variant, "up", "-d", "--force-recreate", name=f"{variant}-recreate")
    look("recreate", 800.0)
    c(variant, "down", name=f"{variant}-down")
    r.run(["docker", "volume", "ls", "--filter", "name=isoko"], f"{variant}-volumes-after-down")
    look("down", None)
    c(variant, "up", "-d", name=f"{variant}-up-again")
    look("up", 800.0 if variant == "good" else 650.0)
    c(variant, "down", "-v", name=f"{variant}-down-v")
    look("down -v", None)
    c(variant, "up", "-d", name=f"{variant}-up-after-v")
    look("up", 650.0)
    # Which of the volumes that PostgreSQL used are still on the disk, and what is in the oldest one?
    left = [v for v in volumes_seen
            if subprocess.run(["docker", "volume", "inspect", v], capture_output=True).returncode == 0]
    in_use = db_volume()
    orphans = [v for v in left if v != in_use]
    found = None
    if orphans:
        r.run(["docker", "run", "-d", "--name", "labs34-orphan", "-v", f"{orphans[0]}:/var/lib/postgresql/data", DB_IMAGE],
              f"{variant}-orphan-start")
        for _ in range(60):
            code, out, _, _ = r.run(["docker", "exec", "labs34-orphan", "pg_isready", "-U", "isoko"], f"{variant}-orphan-ready")
            if code == 0:
                break
            time.sleep(0.5)
        found = r.run(["docker", "exec", "labs34-orphan", "psql", "-U", "isoko", "-d", "isoko", "-tAc",
                       "select count(*) from reports"], f"{variant}-orphan-count")[1].strip()
        r.run(["docker", "rm", "-f", "labs34-orphan"], f"{variant}-orphan-rm")
    r.note(f"state_{variant}_volumes", {"seen": len(volumes_seen), "left": len(left), "orphans": len(orphans),
                                        "rows_in_oldest_orphan": found})
    c(variant, "down", "-v", name=f"{variant}-state-end")


def lab4(work: Path, out: Path, timed: bool = False) -> None:
    r = Recorder(out, "lab4")
    r.guard()
    lab4dir = work / "ctx" / "lab4"
    digest = json.loads((out / "lab3" / "facts.json").read_text(encoding="utf-8"))["base_digest"]
    dockerfile = (PROJECT / "Dockerfile").read_text(encoding="utf-8").replace("@sha256:FILL_IN_AT_RECORDING", f"@{digest}")
    (lab4dir / "Dockerfile").write_text(dockerfile, encoding="utf-8", newline="\n")
    files = variants(lab4dir)
    c = Compose(r, lab4dir, files)
    august = [row for row in csv.DictReader(open(PROJECT / "prices.csv", encoding="utf-8")) if row["month"] == "2026-08"]
    r.note("august_reports", len(august))

    r.run(["docker", "pull", DB_IMAGE], "pull-db", timeout=900)
    r.guard()
    r.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}} {{json .Config.Volumes}} {{.Size}}", DB_IMAGE],
          "db-inspect")
    code, _, _, _ = r.run(["docker", "compose", "--progress", "plain", "-f", "compose.yaml", "build"], "compose-build",
                          cwd=lab4dir)
    if code:
        c("good", "build", name="compose-build-again")
    r.guard()
    dumps = work / "dumps"
    dumps.mkdir(exist_ok=True)
    if not timed:
        laptop4(r, c, dumps)

    # 1. Starts: the first one with an empty volume, and later ones.
    for k in (1, 2, 3):
        boot(r, c, "good", f"good-first-{k}", fresh=True)
    for k in (1, 2, 3):
        boot(r, c, "good", f"good-later-{k}", fresh=False)
    for k in (1, 2, 3):
        boot(r, c, "colleague", f"colleague-first-{k}", fresh=True)
    for k in (1, 2):
        boot(r, c, "colleague", f"colleague-later-{k}", fresh=False)
    c("colleague", "down", name="colleague-down")
    for interval in (1, 5, 10, 30):
        boot(r, c, f"interval-{interval}", f"interval-{interval}", fresh=False, limit=90)
        c(f"interval-{interval}", "down", name=f"interval-{interval}-down")

    # 2. State: the same nine commands with a named volume ("good") and without one ("novolume", the colleague's).
    for variant in () if timed else ("good", "novolume"):
        state_sequence(r, c, variant, august)

    # 4. Backup, and a restore that is tested and timed.
    boot(r, c, "good", "backup-fresh", fresh=True)
    post_reports(august)
    r.note("backup_rows", psql(c, "good", "select count(*) from reports", "backup-count"))
    for k in (1, 2, 3):
        c("good", "exec", "-T", "db", "pg_dump", "-U", "isoko", "-Fc", "isoko", name=f"pg-dump-{k}",
          binary_out=dumps / f"isoko-{k}.dump")
    c("good", "exec", "-T", "db", "pg_dump", "-U", "isoko", "isoko", name="pg-dump-plain",
      binary_out=dumps / "isoko.sql")
    r.note("dump_bytes", {"custom": (dumps / "isoko-1.dump").stat().st_size, "plain": (dumps / "isoko.sql").stat().st_size})
    drills = []
    for k in (1, 2, 3):
        t0 = time.perf_counter()
        c("good", "down", "-v", name=f"drill-{k}-disaster")
        t_down = time.perf_counter() - t0
        t_db = round(c("good", "up", "-d", "--wait", "db", name=f"drill-{k}-db-up-wait")[3], 2)
        code, _, err, t_restore = c("good", "exec", "-T", "db", "pg_restore", "-U", "isoko", "-d", "isoko",
                                    "--exit-on-error", name=f"drill-{k}-restore",
                                    input_bytes=(dumps / "isoko-1.dump").read_bytes())
        t1 = time.perf_counter()
        c("good", "up", "-d", "isoko", name=f"drill-{k}-isoko-up")
        answer = wait_answer(800.0)
        drills.append({"down_s": round(t_down, 2), "db_healthy_s": t_db, "restore_s": round(t_restore, 2),
                       "restore_code": code, "isoko_answer_s": round(time.perf_counter() - t1, 2) if answer else None,
                       "total_s": round(time.perf_counter() - t0, 2),
                       "rows": psql(c, "good", "select count(*) from reports", f"drill-{k}-count")})
        r.note("drills", drills)
    kabuga(r, "kabuga_after_restore")

    # 5. A kill of the database while agents send reports: synchronous commit (the default) and off.
    kills = []
    for variant in ("good", "async"):
        for k in (1, 2, 3):
            boot(r, c, variant, f"kill-{variant}-{k}", fresh=True)
            name = f"{PROJECT_NAME}-db-1"
            res = post_reports(august, until=5.0, kill_at=2.0,
                               kill=lambda: subprocess.run(["docker", "kill", name], capture_output=True))
            c(variant, "up", "-d", "db", name=f"kill-{variant}-{k}-db-up")
            t_back = wait_db(c, variant, f"kill-{variant}-{k}")
            after = post_reports(august[:10])
            ids = psql(c, variant, "select id from reports", f"kill-{variant}-{k}-ids")
            present = {int(x) for x in ids.split()} if ids else set()
            acked = [a["id"] for a in res["answers"] if a["status"] == 201]
            kills.append({"variant": variant, "run": k, "killed_at": res["killed_at"], "sent": len(res["answers"]),
                          "acknowledged": len(acked), "lost": sorted(set(acked) - present),
                          "present": len(present), "statuses": {str(s): sum(a["status"] == s for a in res["answers"])
                                                                 for s in {a["status"] for a in res["answers"]}},
                          "reads": {str(s): sum(x["status"] == s for x in res["reads"])
                                    for s in {x["status"] for x in res["reads"]}},
                          "after_statuses": sorted(str(a["status"]) for a in after["answers"]),
                          "db_back_s": t_back, "answers": res["answers"], "read_log": res["reads"]})
            r.note("kills", kills)
            c(variant, "logs", "--timestamps", "--no-color", "db", name=f"kill-{variant}-{k}-db-logs")
            c(variant, "logs", "--timestamps", "--no-color", "isoko", name=f"kill-{variant}-{k}-isoko-logs")

    # 6. The disk under the database, and the memory of both services.
    boot(r, c, "good", "fsync", fresh=False)
    c("good", "exec", "-T", "db", "pg_test_fsync", "-s", "1", "-f", "/var/lib/postgresql/data/pg_test_fsync.out",
      name="pg-test-fsync", timeout=300)
    c("good", "exec", "-T", "db", "rm", "-f", "/var/lib/postgresql/data/pg_test_fsync.out", name="rm-fsync-file")
    r.run(["docker", "stats", "--no-stream", "--format", "{{json .}}", f"{PROJECT_NAME}-db-1", f"{PROJECT_NAME}-isoko-1"],
          "stats-lab4")
    c("good", "ps", name="compose-ps")
    c("good", "exec", "-T", "db", "psql", "-U", "isoko", "-d", "isoko", "-c", "select version()", name="pg-version")

    if timed:
        c("good", "down", "-v", name="final-down-v")
        print("lab4, timed steps done; free on C:", round(free_gb(), 2), "GB")
        return

    # 7. The tests of reports.py against this database, from the laptop.
    c("good", "down", name="down-before-tests")
    c("good", "up", "-d", "db", name="db-for-tests", extra=("testport",))
    wait_db(c, "good", "tests")
    password = [line.split("=", 1)[1] for line in (lab4dir / ".env").read_text().splitlines()
                if line.startswith("DB_PASSWORD=")][0]
    env = dict(__import__("os").environ, ISOKO_TEST_DATABASE_URL=f"postgresql://isoko:{password}@127.0.0.1:8233/isoko")
    t0 = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_reports.py",
                           "test_isoko.py"], cwd=PROJECT, env=env, capture_output=True, text=True, timeout=600)
    (r.dir / "pytest-reports.out").write_text(done.stdout + done.stderr, encoding="utf-8")
    r.note("pytest", {"code": done.returncode, "seconds": round(time.perf_counter() - t0, 1),
                      "last": done.stdout.strip().splitlines()[-1] if done.stdout.strip() else ""})
    c("good", "down", "-v", name="final-down-v", extra=("testport",))
    print("lab4 done; free on C:", round(free_gb(), 2), "GB")


# ----------------------------------------------------------------------------------------------- ubuntu (Labs 1 and 2)

UBUNTU_SCRIPT = r"""
set +e
export DEBIAN_FRONTEND=noninteractive
step() { echo; echo "### $*"; }
step apt: the packages the lessons name
apt-get update -qq > /tmp/apt-update.log 2>&1; echo "apt-get update: exit $?"
apt-get install -y -qq --no-install-recommends python3 python3-venv curl ca-certificates dnsutils iproute2 procps openssl > /tmp/apt-install.log 2>&1
code=$?; echo "apt-get install: exit $code"; [ $code -ne 0 ] && tail -15 /tmp/apt-install.log
grep -E '^Setting up (python3 |python3-venv|dnsutils|bind9-dnsutils|curl |iproute2|procps|openssl )' /tmp/apt-install.log
. /etc/os-release; echo "$PRETTY_NAME"; python3 --version; curl --version | head -1; dig -v 2>&1; openssl version; ss -V
cd /root/isoko
step Lab 1: python3 -m venv .venv, pip install
python3 -m venv .venv; echo "venv: exit $?"
. .venv/bin/activate
pip install -q fastapi==0.168.4 uvicorn==0.58.0; echo "pip install: exit $?"
pip list 2>/dev/null | grep -iE '^(fastapi|uvicorn|starlette|pydantic|pydantic_core|anyio|click|h11) '
step Lab 1: start Isoko, the price, ps, ss
ISOKO_DATA=prices.csv uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log > /tmp/isoko-1.log 2>&1 &
pid=$!
for i in $(seq 1 100); do curl -s -o /dev/null http://127.0.0.1:8000/healthz && break; sleep 0.1; done
echo "answered after about $i tenths of a second"
curl -s "http://127.0.0.1:8000/prices?market=Kabuga&item=Beans%20(dry)"; echo
ps -eo pid,ppid,etime,rss,args | grep [u]vicorn
ss -tlnp | grep 8000
step Lab 2: ss -tlnp while Isoko runs
ss -tlnp
step Lab 1: kill -TERM
kill -TERM $pid; wait $pid; echo "exit code after kill -TERM: $?"
cat /tmp/isoko-1.log
step Lab 1: kill -KILL
ISOKO_DATA=prices.csv uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log > /tmp/isoko-2.log 2>&1 &
pid=$!
for i in $(seq 1 100); do curl -s -o /dev/null http://127.0.0.1:8000/healthz && break; sleep 0.1; done
kill -KILL $pid; wait $pid; echo "exit code after kill -KILL: $?"
cat /tmp/isoko-2.log
step Lab 2: dig isoko.example
dig isoko.example
step Lab 2: dig pypi.org A, twice
dig pypi.org A
sleep 3
dig pypi.org A
step Lab 2: curl -sv https://pypi.org -o /dev/null
curl -sv https://pypi.org -o /dev/null 2>&1 | grep -E '^[*<>] ' | head -60
step Lab 2: openssl s_client ... openssl x509
openssl s_client -connect pypi.org:443 -servername pypi.org </dev/null 2>/dev/null | openssl x509 -noout -subject -issuer -dates
step done
"""


def ubuntu(work: Path, out: Path) -> None:
    r = Recorder(out, "ubuntu")
    r.guard()
    r.run(["docker", "pull", UBUNTU], "pull-ubuntu", timeout=900)
    r.guard()
    r.run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}} {{.Size}}", UBUNTU], "ubuntu-inspect")
    r.run(["docker", "run", "-d", "--name", "labs34-ubuntu", UBUNTU, "sleep", "infinity"], "run-ubuntu")
    r.run(["docker", "exec", "labs34-ubuntu", "mkdir", "-p", "/root/isoko"], "mkdir")
    for src in (PROJECT / "app.py", COURSE_DATA / "isoko_kit.py", COURSE_DATA / "prices.csv"):
        r.run(["docker", "cp", str(src), f"labs34-ubuntu:/root/isoko/{src.name}"], f"cp-{src.name}")
    r.run(["docker", "exec", "-i", "labs34-ubuntu", "bash", "-s"], "lab1-lab2-commands", timeout=900,
          input_bytes=UBUNTU_SCRIPT.encode())                 # over standard input: ps must not show the script itself
    r.run(["docker", "exec", "labs34-ubuntu", "du", "-sh", "/var/lib/apt/lists", "/usr", "/root/isoko/.venv"], "du")
    r.run(["docker", "rm", "-f", "labs34-ubuntu"], "rm-ubuntu")
    print("ubuntu done; free on C:", round(free_gb(), 2), "GB")


# ----------------------------------------------------------------------------------------------- cleanup

def cleanup(work: Path, out: Path) -> None:
    r = Recorder(out, "cleanup")
    before = json.loads((work / "before.json").read_text(encoding="utf-8"))
    lab4dir = work / "ctx" / "lab4"
    if (lab4dir / "compose.yaml").exists():
        r.run(["docker", "compose", "-f", "compose.yaml", "down", "-v", "--remove-orphans"], "compose-down", cwd=lab4dir)
    for name in ("isoko", "isoko-colleague", "labs34-ubuntu", "labs34-venv", "labs34-orphan"):
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    now_containers = subprocess.run(["docker", "ps", "-aq", "--no-trunc"], capture_output=True, text=True).stdout.split()
    new = [c for c in now_containers if c not in before["containers"]]
    if new:
        r.run(["docker", "rm", "-f", *new], "rm-new-containers")
    present = json.loads((out / "check" / "facts.json").read_text(encoding="utf-8"))["present_before"]
    images = ["isoko", "isoko-colleague", "isoko-test", "isoko-bridge", f"{PROJECT_NAME}-isoko"]
    images += [img for img in (BASE, DB_IMAGE, UBUNTU) if not present.get(img)]
    for image in images:
        r.run(["docker", "image", "rm", "-f", image], f"rmi-{image.replace(':', '_').replace('/', '_')}")
    now_images = subprocess.run(["docker", "images", "-q", "--no-trunc"], capture_output=True, text=True).stdout.split()
    new = sorted(set(now_images) - set(before["images"]))
    if new:
        r.run(["docker", "image", "rm", "-f", *new], "rmi-new-ids")
    now_volumes = subprocess.run(["docker", "volume", "ls", "-q"], capture_output=True, text=True).stdout.split()
    new = [v for v in now_volumes if v not in before["volumes"]]
    if new:
        r.run(["docker", "volume", "rm", "-f", *new], "rm-new-volumes")
    now_networks = subprocess.run(["docker", "network", "ls", "-q", "--no-trunc"], capture_output=True, text=True).stdout.split()
    new = [n for n in now_networks if n not in before["networks"]]
    if new:
        r.run(["docker", "network", "rm", *new], "rm-new-networks")
    res = subprocess.run(["docker", "buildx", "du", "--verbose"], capture_output=True, text=True)
    new = sorted(set(re.findall(r"^ID:\s+(\S+)", res.stdout, re.M)) - set(before["cache_ids"]))
    r.note("new_cache_records", len(new))
    for cid in new:                                       # one at a time: buildx takes a single id
        subprocess.run(["docker", "buildx", "prune", "-f", "-a", "--filter", f"id={cid}"], capture_output=True)
    res = subprocess.run(["docker", "buildx", "du", "--verbose"], capture_output=True, text=True)
    left = sorted(set(re.findall(r"^ID:\s+(\S+)", res.stdout, re.M)) - set(before["cache_ids"]))
    r.note("cache_records_left", left)
    r.run(["docker", "system", "df"], "system-df-after")
    after = {"containers": subprocess.run(["docker", "ps", "-aq", "--no-trunc"], capture_output=True, text=True).stdout.split(),
             "images": subprocess.run(["docker", "images", "-q", "--no-trunc"], capture_output=True, text=True).stdout.split(),
             "volumes": subprocess.run(["docker", "volume", "ls", "-q"], capture_output=True, text=True).stdout.split()}
    r.note("left_over", {k: sorted(set(after[k]) - set(before[k])) for k in after})
    r.note("gone_that_existed_before", {k: sorted(set(before[k]) - set(after[k])) for k in after})
    print("left over:", r.facts["left_over"])
    print("existed before and now gone (must be empty):", r.facts["gone_that_existed_before"])
    print("free on C:", round(free_gb(), 2), "GB")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    phase, work = sys.argv[1], Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    if phase == "prepare":
        prepare(work)
        return
    out = Path(sys.argv[3])
    if "--timed" in sys.argv:
        {"lab3": lab3, "lab4": lab4}[phase](work, out, timed=True)
        return
    {"check": check, "lab3": lab3, "lab4": lab4, "ubuntu": ubuntu, "cleanup": cleanup}[phase](work, out)


if __name__ == "__main__":
    main()
