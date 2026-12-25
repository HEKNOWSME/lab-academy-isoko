"""
Records how often Isoko without its lock (no_lock.py) gives a wrong answer at different loads (Lab 6 of the course).

    python tools/record_load.py <result.json> <seconds> <questions per second> [...]        one line per load, added to the file

It starts the real server on 127.0.0.1:8260 (LAB_PORT changes it) and sends questions at random moments, on average so many
per second, for so many seconds. A question goes out at its moment, also when earlier ones have no answer yet: like many
farmers who do not know each other. The questions are the ones of tools/replay.py (Lab 1). Every answer is compared with the
answer of an Isoko that does one question at a time: `errors` counts the 5xx answers, `wrong` the answers below 500 that
differ from the right one (another status, or another body).
"""
from __future__ import annotations

import http.client
import json
import os
import platform
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "tools"))
import isoko_core  # noqa: E402
from replay import plan  # noqa: E402

HOST, PORT = "127.0.0.1", int(os.environ.get("LAB_PORT", "8260"))


def ask(path: str, port: int = PORT) -> tuple[int | None, bytes]:
    try:
        conn = http.client.HTTPConnection(HOST, port, timeout=10)
        conn.request("GET", path)
        answer = conn.getresponse()
        body = answer.read()
        conn.close()
        return answer.status, body
    except OSError:
        return None, b""


def start(module: str, port: int) -> subprocess.Popen:
    if ask("/healthz", port)[0] is not None:                # an old server here would answer instead of the new one
        raise SystemExit(f"port {port} is taken")
    env = dict(os.environ, ISOKO_DATA=str(PROJECT / "prices.csv"))
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", module, "--host", HOST, "--port", str(port), "--no-access-log"],
                            cwd=PROJECT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    end = time.time() + 40
    while ask("/healthz", port)[0] != 200:
        if proc.poll() is not None or time.time() > end:
            proc.kill()
            raise SystemExit(f"{module} did not start on port {port}")
        time.sleep(0.1)
    return proc


def main() -> None:
    out, seconds, rates = Path(sys.argv[1]), float(sys.argv[2]), [float(r) for r in sys.argv[3:]]
    rng = random.Random(6)
    targets = plan(rng)
    board = isoko_core.Isoko.from_csv(str(PROJECT / "prices.csv"))
    right = {}
    for t in set(targets):
        answer = board.handle("GET", t)
        right[t] = (answer.status, json.loads(json.dumps(answer.body)))
    lines = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    proc = start("no_lock:app", PORT)
    try:
        ask(targets[0])
        for rate in rates:
            t, moments = 0.0, []
            while (t := t + rng.expovariate(rate)) < seconds:
                moments.append(t)
            late, jobs = 0.0, []
            with ThreadPoolExecutor(64) as pool:
                began = time.perf_counter()
                for i, moment in enumerate(moments):
                    wait = moment - (time.perf_counter() - began)
                    if wait > 0:
                        time.sleep(wait)
                    late = max(late, -wait)
                    target = targets[i % len(targets)]
                    jobs.append((target, pool.submit(ask, target)))
                answers = [(target, *j.result()) for target, j in jobs]
            kinds = {"errors": 0, "no_answer": 0, "wrong_status": 0, "wrong_body": 0}
            for target, status, body in answers:
                if status is None:
                    kinds["no_answer"] += 1
                elif status >= 500:
                    kinds["errors"] += 1
                elif status != right[target][0]:
                    kinds["wrong_status"] += 1
                elif json.loads(body) != right[target][1]:
                    kinds["wrong_body"] += 1
            row = {"when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "python": platform.python_version(),
                   "per_second": rate, "seconds": seconds, "requests": len(answers), **kinds, "sent_late_s": round(late, 2)}
            lines.append(row)
            print(f"{rate:6g} per second for {seconds:g} s: {len(answers):>6} questions, {kinds['errors']} errors "
                  f"({kinds['errors'] / max(1, len(answers)):.2%}), wrong status {kinds['wrong_status']}, wrong body "
                  f"{kinds['wrong_body']}, no answer {kinds['no_answer']}, at most {late:.2f} s late", flush=True)
            out.write_text(json.dumps(lines, indent=1), encoding="utf-8", newline="\n")
    finally:
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main()
