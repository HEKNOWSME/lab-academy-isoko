"""
Kubernetes in small (Lab 12 of the course): simulations with the rules and default numbers of the official documentation.

    outage(times, copies, dead, rng) which questions get no answer when machines die
    live(liveness, readiness)        one container, second by second, with its health checks

They are simulations, not Kubernetes. Left out: priorities, rolling updates, many small delays.
All numbers come from k8s_facts.json, which says on which page each one stands.
"""
import json

with open("k8s_facts.json", encoding="utf-8") as f:
    RULE = {name: fact["value"] for name, fact in json.load(f)["defaults"].items()}


# ------------------------------------------------------------------ a machine dies

def outage(times, copies, dead, rng, back=None, wait=RULE["toleration_seconds"], start=10):
    """The machines `dead` fall silent in second 0 (and return in second `back`). `copies` is a list of node names.

    Return (questions without an answer, the second when every copy answers again, whether copies moved).
    `start` is our assumption: seconds until a new copy is placed, started and ready."""
    noticed = RULE["node_monitor_grace_seconds"]
    stuck = len(set(dead)) / 3 >= RULE["unhealthy_zone_threshold"]                   # too many are gone: nothing moves
    moves = not stuck and (back is None or back > noticed + wait) and any(c in dead for c in copies)
    whole = noticed + wait + start if moves else back if back is not None else float("inf")
    lost = 0
    for t in times:
        if 0 <= t < whole:
            listed = [c for c in copies if t < noticed or c not in dead]              # the Service sends questions to these
            lost += not listed or rng.choice(listed) in dead
    return lost, whole, moves


# ------------------------------------------------------------------ one container and its checks

def live(liveness=(), readiness=(), hang_at=None, db_down=(0, 0), start=2, needs_db=False, startup=None, seconds=3600):
    """Play one container second by second. Return (seconds without an answer, restarts, a log of (second, event)).

    `liveness` and `readiness` say what each check asks: ("program",) or ("program", "database"). Empty: there is no check.
    `hang_at`: in this second the program hangs until somebody restarts it. `db_down`: from and until.
    `start`: seconds until the program answers. `needs_db`: it cannot start without the database, and gives up after 16 seconds.
    `startup`: a startup check that may fail so many times; the liveness check waits for it."""
    period, limit = RULE["probe_period_seconds"], RULE["probe_failure_threshold"]
    begun, wake, delay, restarts, lost, log = None, 0, 0, 0, 0, []
    for t in range(seconds):
        if begun is None:
            if t < wake:
                lost += 1
                continue
            begun, up, ready, bad_live, bad_ready = t, False, False, 0, 0
            if t:
                restarts += 1
                log.append((t, "starts again"))
        age, db, stop = t - begun, not db_down[0] <= t < db_down[1], None
        hangs = hang_at is not None and begun <= hang_at <= t
        if not up and age >= start and (db or not needs_db):
            up = True
        elif not up and needs_db and not db and age >= 16:
            stop = "gives up: no database"

        def good(asks):
            return up and not hangs and (db or "database" not in asks)

        if not ready and good(readiness):               # a container that is not ready is asked again soon
            ready, bad_ready = True, 0
            log.append((t, "answers"))
        if age and age % period == 0:
            bad_live = 0 if not liveness or good(liveness) or (startup and not up) else bad_live + 1
            bad_ready = 0 if not readiness or good(readiness) else bad_ready + 1
            if ready and bad_ready >= limit:
                ready = False
                log.append((t, "gets no questions"))
            if bad_live >= limit or (startup and not up and age >= startup * period):
                stop = "is stopped by its check"
        if stop:
            log.append((t, stop))
            delay = 0 if not restarts or age >= RULE["backoff_reset_seconds"] else min(max(RULE["backoff_first_seconds"], 2 * delay), RULE["backoff_cap_seconds"])
            begun, wake = None, t + delay + (RULE["termination_grace_seconds"] if hangs else 1)    # a program that hangs does not hear "please stop"
        lost += not (ready and good(()) and not stop)
    return lost, restarts, log
