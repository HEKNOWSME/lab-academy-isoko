"""
Isoko's pipeline on your own laptop (Lab 5 of the course).

    python pipeline.py                      every job
    python pipeline.py check syntax tests   only these jobs

A job starts when every job that it needs is green. When a job is red, the jobs that need it are skipped, and the
exit code is 1: a Git hook or a server can then stop the change.
"""
import subprocess
import sys
import threading
import time

PY = sys.executable
JOBS = {                                    # name: (the jobs it needs, its command)
    "check": ([], [PY, "isoko_core.py", "check", "prices.csv"]),
    "syntax": ([], [PY, "-m", "compileall", "-q", "app.py", "isoko_core.py"]),
    "tests": (["check", "syntax"], [PY, "-m", "pytest", "-q"]),
    "image": (["tests"], ["docker", "build", "-t", "isoko", "."]),
}


def run(wanted):
    began, results = time.perf_counter(), {}
    done = {name: threading.Event() for name in wanted}

    def job(name):
        needs, command = JOBS[name]
        needs = [n for n in needs if n in wanted]
        for n in needs:
            done[n].wait()                  # every needed job must have finished
        start = time.perf_counter() - began
        if any(results[n] != "green" for n in needs):
            results[name], output = "skipped", ""
        else:
            ran = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            results[name], output = ("green" if ran.returncode == 0 else "red"), ran.stdout + ran.stderr
        end = time.perf_counter() - began
        last = [line for line in output.splitlines() if line.strip()][-1:] or [""]
        print(f"{start:5.1f} s to {end:5.1f} s  {results[name]:<8} {name:<7} {last[0][:90]}", flush=True)
        done[name].set()

    threads = [threading.Thread(target=job, args=(name,)) for name in wanted]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return 0 if all(r == "green" for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:] or list(JOBS)))
