"""
Records Isoko's own log on this machine, with the real server and real HTTP.

It starts Isoko (uvicorn, 127.0.0.1:8217), sends it a busy morning of requests from 4 client threads and checks /healthz
every 2 seconds from outside, kills the process by force in the middle, starts it again 5 seconds later, and stops it
politely at the end. It writes, for the version in isoko_core.py:

  logs/<version>/isoko_log.txt     everything the server wrote (Isoko's JSON lines and uvicorn's own lines), as a journal would
  logs/<version>/client_log.txt    what each client saw: one JSON line per request, also the ones that never reached the server

    cd projects/cloud-devops
    python tools/replay.py            # about a minute and a half

logs/1.0.0 is the recording of Lab 1. It found two bugs: some answers were 500 and 503 when requests overlapped (one
SQLite connection shared by threads), and some log lines held two records (print() from several threads).
"""
from __future__ import annotations

import csv
import http.client
import json
import os
import queue
import random
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from isoko_core import VERSION  # noqa: E402

HOST, PORT = "127.0.0.1", 8217
LOGS = PROJECT / "logs" / VERSION
REQUESTS, CLIENTS, PAUSE = 2400, 4, 0.09
KILL_AT, DOWN_SECONDS = 0.45, 5.0
ROBOTS = ["/.env", "/wp-login.php", "/.git/HEAD", "/x.php", "/xmlrpc.php", "/.env.bak", "/config.json", "/admin.php",
          "/phpmyadmin/", "/backup.zip"]                     # paths seen in SecRepo's log of November 2026


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def plan(rng: random.Random) -> list[str]:
    """A morning: mostly price questions about recent months, some comparisons, mistakes and robots."""
    with open(PROJECT / "prices.csv", encoding="utf-8", newline="") as f:
        recent = [(r["market"], r["item"]) for r in csv.DictReader(f) if r["month"] >= "2026-05"]
    popular = {"Beans (dry)": 6, "Maize": 4, "Maize flour": 4, "Potatoes (Irish)": 4, "Rice (local)": 3}
    weights = [popular.get(item, 1) for _, item in recent]
    items = sorted({item for _, item in recent})
    targets = []
    for _ in range(REQUESTS):
        x = rng.random()
        if x < 0.60:
            market, item = rng.choices(recent, weights)[0]
            targets.append(f"/prices?market={quote(market)}&item={quote(item)}")
        elif x < 0.72:
            targets.append(f"/compare?item={quote(rng.choice(items))}")
        elif x < 0.77:
            targets.append("/markets")
        elif x < 0.80:
            targets.append("/items")
        elif x < 0.84:
            market, item = rng.choice(recent)
            typo = market[:-1] + market[-1] * 2                 # "Kabuga" -> "Kabugaa"
            targets.append(f"/prices?market={quote(typo)}&item={quote(item)}")
        elif x < 0.86:
            targets.append(f"/prices?market={quote(rng.choice(recent)[0])}")
        elif x < 0.88:
            targets.append(f"/compare?item={quote(rng.choice(items))}&month=2026-{rng.choice(['13', '8', '00'])}")
        else:
            targets.append(rng.choice(ROBOTS))
    return targets


def get(path: str, timeout: float = 5.0) -> tuple[int | None, str | None, float]:
    started = time.perf_counter()
    try:
        conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
        conn.request("GET", path)
        response = conn.getresponse()
        response.read()
        conn.close()
        return response.status, None, (time.perf_counter() - started) * 1000
    except OSError as error:
        return None, type(error).__name__, (time.perf_counter() - started) * 1000


def start(log_file) -> tuple[subprocess.Popen, float]:
    env = dict(os.environ, ISOKO_DATA=str(PROJECT / "prices.csv"), PYTHONUNBUFFERED="1")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    began = time.perf_counter()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", HOST, "--port", str(PORT),
                             "--no-access-log"], cwd=PROJECT, env=env, stdout=log_file, stderr=subprocess.STDOUT,
                            creationflags=flags)
    while get("/healthz", timeout=0.5)[0] != 200:
        if proc.poll() is not None:
            raise SystemExit(f"Isoko exited with code {proc.returncode} before it answered")
        time.sleep(0.05)
    return proc, time.perf_counter() - began


def main() -> None:
    LOGS.mkdir(exist_ok=True)
    targets = plan(random.Random(24))
    work: queue.Queue = queue.Queue()
    for i, t in enumerate(targets):
        work.put((i, t))
    seen, lock, done = [], threading.Lock(), threading.Event()

    def client(name: str) -> None:
        while True:
            try:
                i, target = work.get_nowait()
            except queue.Empty:
                return
            status, error, ms = get(target)
            with lock:
                seen.append({"time": now(), "client": name, "n": i, "target": target, "status": status,
                             "error": error, "ms": round(ms, 2)})
            time.sleep(PAUSE)

    def monitor() -> None:
        while not done.is_set():
            status, error, ms = get("/healthz", timeout=1.0)
            with lock:
                seen.append({"time": now(), "client": "monitor", "n": None, "target": "/healthz", "status": status,
                             "error": error, "ms": round(ms, 2)})
            done.wait(2.0)

    with open(LOGS / "isoko_log.txt", "w", encoding="utf-8") as server_log:
        proc, first_start = start(server_log)
        events = [f"started in {first_start:.2f} s"]
        threads = [threading.Thread(target=client, args=(f"c{k + 1}",)) for k in range(CLIENTS)]
        watcher = threading.Thread(target=monitor)
        for t in threads + [watcher]:
            t.start()
        while work.qsize() > REQUESTS * (1 - KILL_AT):
            time.sleep(0.05)
        proc.kill()                                         # by force: no chance to write a last line
        proc.wait()
        events.append(f"killed by force at {now()}, exit code {proc.returncode}")
        time.sleep(DOWN_SECONDS)
        proc, second_start = start(server_log)
        events.append(f"started again at {now()} in {second_start:.2f} s")
        for t in threads:
            t.join()
        done.set()
        watcher.join()
        if sys.platform == "win32":
            proc.send_signal(signal.CTRL_BREAK_EVENT)        # Windows' polite stop; uvicorn handles it like SIGTERM
        else:
            proc.terminate()                                 # SIGTERM
        proc.wait(timeout=30)
        events.append(f"stopped politely at {now()}, exit code {proc.returncode}")
    seen.sort(key=lambda r: r["time"])
    with open(LOGS / "client_log.txt", "w", encoding="utf-8") as f:
        for row in seen:
            f.write(json.dumps(row) + "\n")
    print(f"Isoko {VERSION}")
    print("\n".join(events))
    print(f"{len(seen)} client lines, {sum(r['status'] is None for r in seen)} without an answer, "
          f"{sum((r['status'] or 0) >= 500 for r in seen)} with a server error (5xx)")
    lines = (LOGS / "isoko_log.txt").read_text(encoding="utf-8").splitlines()
    records, broken = 0, 0
    for line in lines:
        if line.startswith("{"):
            try:
                json.loads(line)
                records += 1
            except json.JSONDecodeError:
                broken += 1
    print(f"server log: {len(lines)} lines, {records} JSON records, {broken} broken, "
          f"{sum(not line.strip() for line in lines)} empty")


if __name__ == "__main__":
    main()
