"""
Times cold and warm starts of Isoko as a function, and of Isoko as a server, on this laptop (Lab 9). About a minute:

    python tools/time_cold_start.py <cold_starts.json>

It works in a temporary folder with copies of the files, on ports 8350 and up, and stops only what it started. These are the
times of this laptop: a new process on a warm disk. A cloud must first find a machine and bring your code there.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.client import HTTPConnection
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent.parent
FILES = ("function.py", "runtime.py", "function_host.py", "isoko_core.py", "app.py", "prices.csv")
QUESTION = "/prices?market=Kabuga&item=Beans%20(dry)"
ROUNDS, WARM = 12, 40


def ask(port, path=QUESTION):
    begin = time.perf_counter()
    host = HTTPConnection("127.0.0.1", port, timeout=20)
    host.request("GET", path)
    host.getresponse().read()
    host.close()
    return (time.perf_counter() - begin) * 1000


def timed(command, folder):
    begin = time.perf_counter()
    subprocess.run(command, cwd=folder, check=True, stdout=subprocess.DEVNULL)
    return (time.perf_counter() - begin) * 1000


def cold_and_warm(folder):
    """A host whose instances end after 0.3 seconds: every round starts a new one."""
    host = subprocess.Popen([sys.executable, "function_host.py", "0.3"], cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    stopped = threading.Semaphore(0)

    def listen():
        for line in host.stderr:
            if line.startswith(("stop", "the function")):
                stopped.release()
    threading.Thread(target=listen, daemon=True).start()
    stopped.acquire(timeout=20)
    cold, warm = [], []
    try:
        for _ in range(ROUNDS):
            cold.append(ask(8350))
            warm += [ask(8350) for _ in range(WARM // ROUNDS + 1)]
            assert stopped.acquire(timeout=10), "the instance did not end"
    finally:
        host.kill()
        host.wait()
    return cold, warm


def server(folder):
    """From the start of uvicorn to the first good answer."""
    times = []
    for _ in range(ROUNDS // 2):
        begin = time.perf_counter()
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8399", "--no-access-log"], cwd=folder,
                                   env={**os.environ, "ISOKO_DATA": "prices.csv"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            while True:
                try:
                    ask(8399, "/healthz")
                    break
                except OSError:
                    assert process.poll() is None and time.perf_counter() - begin < 20
                    time.sleep(0.005)
            times.append((time.perf_counter() - begin) * 1000)
        finally:
            process.kill()
            process.wait()
    return times


def main():
    made = {}
    with tempfile.TemporaryDirectory(prefix="claudios-test-cold-", ignore_cleanup_errors=True) as folder:
        for name in FILES:
            shutil.copyfile(HERE / name, Path(folder) / name)
        steps = {"python alone": "pass", "python and the libraries": "import isoko_core",
                 "and read prices.csv": "import isoko_core; isoko_core.Isoko.from_csv('prices.csv')"}
        for _ in range(ROUNDS):
            for name, code in steps.items():
                made.setdefault(name, []).append(timed([sys.executable, "-c", code], folder))
        made["cold, reads prices.csv"], made["warm, reads prices.csv"] = cold_and_warm(folder)
        subprocess.run([sys.executable, "-c", "import isoko_core; isoko_core.Isoko.from_csv('prices.csv', 'prices.db')"], cwd=folder, check=True)
        sizes = {name: (Path(folder) / name).stat().st_size for name in ("prices.csv", "prices.db")}
        made["cold, opens prices.db"], made["warm, opens prices.db"] = cold_and_warm(folder)
        made["the server, first answer"] = server(folder)
    out = {"recorded": time.strftime("%Y-%m-%d"), "computer": f"our laptop, {platform.system()} {platform.release()}, Python {platform.python_version()}, SQLite {sqlite3.sqlite_version}",
           "bytes": sizes, "ms": {name: [round(t, 1) for t in times] for name, times in made.items()}}
    lines = ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in out["ms"].items())
    head = "".join(f" {json.dumps(k)}: {json.dumps(v)},\n" for k, v in out.items() if k != "ms")
    Path(sys.argv[1]).write_text("{\n" + head + ' "ms": {\n' + lines + "\n }\n}\n", encoding="utf-8", newline="\n")
    for name, times in made.items():
        print(f"{name:<28}{len(times):>4} times   {min(times):>7.1f} {median(times):>7.1f} {max(times):>7.1f} ms (smallest, middle, largest)")


if __name__ == "__main__":
    main()
