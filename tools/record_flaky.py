"""
Records a test that fails only sometimes (Lab 5 of the course): Isoko with and without the lock of version 1.0.1.

    python -I tools/record_flaky.py <result.json> [runs] [threads] [questions]

The test asks one board from several threads at once and is green when no answer is 5xx. Without the lock (version 1.0.0,
rebuilt here by taking the lock away) it is red in some runs and green in others: the bug needs two questions at the same
moment. With the lock it must be green every time. Needs only the standard library; nothing goes over the network.
"""
from __future__ import annotations

import json
import platform
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
import isoko_core  # noqa: E402

MIX = ["/prices?market=Kabuga&item=Beans (dry)", "/compare?item=Maize", "/markets", "/items", "/healthz",
       "/prices?market=Kabugaa&item=Maize", "/.env"]


class NoLock:
    """What version 1.0.0 had: nothing that makes a thread wait."""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def one_run(board: isoko_core.Isoko, threads: int, questions: int) -> int:
    """The number of 5xx answers in one run of the test."""
    statuses: list[int] = []

    def ask(k: int) -> None:
        for n in range(questions):
            statuses.append(board.handle("GET", MIX[(k + n) % len(MIX)]).status)

    crowd = [threading.Thread(target=ask, args=(k,)) for k in range(threads)]
    for t in crowd:
        t.start()
    for t in crowd:
        t.join()
    return sum(s >= 500 for s in statuses)


def main() -> None:
    out = Path(sys.argv[1])
    runs, threads, questions = (int(x) for x in (sys.argv[2:] + ["200", "2", "10"][len(sys.argv) - 2:]))
    result = {"when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "python": platform.python_version(),
              "runs": runs, "threads": threads, "questions": questions}
    for name, lock in (("without the lock", NoLock()), ("with the lock", threading.Lock())):
        errors = []
        began = time.perf_counter()
        board = isoko_core.Isoko.from_csv(str(PROJECT / "prices.csv"))
        board.lock = lock
        for _ in range(runs):
            errors.append(one_run(board, threads, questions))
        result[name] = errors
        print(f"{name}: {sum(e > 0 for e in errors)} of {runs} runs red, {sum(errors)} errors in all, "
              f"{time.perf_counter() - began:.1f} s", flush=True)
    out.write_text(json.dumps(result), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
