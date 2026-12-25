"""
Isoko ("market" in Kinyarwanda): the price board of a union of farmers' cooperatives.

Market agents report what food costs in each market; farmers and traders ask before they sell. This is the core of the
service, without a web framework: the same code answers in the browser (Pyodide, the course labs) and behind FastAPI
on a server (app.py). It needs only the standard library: csv, sqlite3, json and difflib.

    isoko = Isoko.from_csv("prices.csv")
    answer = isoko.handle("GET", "/prices?market=Kabuga&item=Beans (dry)")
    answer.status, answer.body

Every request writes one JSON line to the log (a list here, standard output on a server), so the questions an
engineer asks later ("how slow was /compare at 07:00?") have a one-line answer.

    python isoko_core.py check prices.csv        exit code 0 and a summary, or 1 and the reason

1.0.1: one lock around the database. A server answers several requests at once, in several threads, and version 1.0.0
let them share one SQLite connection without it: under load, a few answers came back as 500 and 503 ("bad parameter or
other API misuse"). Its own log showed it (logs/1.0.0, Lab 1 of the course).

1.1.0: the same core. The server can now keep agents' reports in PostgreSQL (reports.py, Lab 4 of the course).
"""
from __future__ import annotations

import csv
import difflib
import json
import re
import sqlite3
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

VERSION = "1.1.0"
COLUMNS = ["month", "province", "district", "market", "item", "unit", "price_rwf"]
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
EXAMPLE = "/prices?market=Kabuga&item=Beans (dry)"


@dataclass
class Response:
    status: int
    body: dict | list
    headers: dict = field(default_factory=dict)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log_record(method, path, query, status, ms, request_id, client="-", error=None, when=None) -> str:
    """One request as one JSON line. The FastAPI app and the browser write exactly the same fields."""
    level = "error" if status >= 500 else "warning" if status >= 400 else "info"
    record = {"time": when or now_utc(), "level": level, "event": "request", "id": request_id, "method": method,
              "path": path, "query": query, "status": status, "ms": round(ms, 2), "client": client}
    if error:
        record["error"] = error
    return json.dumps(record, ensure_ascii=False)


class Isoko:
    """The price board. `db` is an open SQLite connection that holds the table `prices`."""

    def __init__(self, db: sqlite3.Connection, log=None):
        self.db = db
        self.log = log if log is not None else []        # a list of JSON lines, or anything with .append()
        self.lock = threading.Lock()                     # one request at a time uses the connection
        self._markets = [r[0] for r in db.execute("select distinct market from prices order by market")]
        self._items = [r[0] for r in db.execute("select distinct item from prices order by item")]

    # ------------------------------------------------------------------ loading

    @classmethod
    def from_csv(cls, path: str, db_path: str = ":memory:", log=None) -> "Isoko":
        """Read the price file into SQLite (a new database each time) and open the board."""
        with open(path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise ValueError(f"{path} is missing the columns: {', '.join(missing)}")
            rows = [tuple(r[c] for c in COLUMNS[:-1]) + (float(r["price_rwf"]),) for r in reader]
        if not rows:
            raise ValueError(f"{path} has no prices")
        db = sqlite3.connect(db_path, check_same_thread=False)
        db.execute("drop table if exists prices")
        db.execute("create table prices (month text, province text, district text, market text, item text, "
                   "unit text, price_rwf real, primary key (market, item, month))")
        db.executemany("insert into prices values (?, ?, ?, ?, ?, ?, ?)", rows)
        db.execute("create index by_item_month on prices (item, month)")
        db.commit()
        return cls(db, log=log)

    def summary(self) -> dict:
        with self.lock:
            rows, first, last = self.db.execute("select count(*), min(month), max(month) from prices").fetchone()
        return {"prices": rows, "markets": len(self._markets), "items": len(self._items), "first": first, "last": last}

    # ------------------------------------------------------------------ the HTTP face

    def handle(self, method: str, target: str, client: str = "-", request_id: str | None = None) -> Response:
        """Answer one request, as the server would, and write its log line."""
        started = time.perf_counter()
        request_id = request_id or uuid.uuid4().hex[:12]
        parts = urlsplit(target)
        query = {k: v[-1] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        error = None
        try:
            with self.lock:
                answer = self.route(method, parts.path, query)
        except sqlite3.Error as e:                         # the database is gone or locked: say so, do not crash
            answer, error = Response(503, {"error": "the price database is not available, try again soon"}), str(e)
        except Exception as e:  # noqa: BLE001 - a bug must give a 500 and a log line, never a dead process
            answer, error = Response(500, {"error": "internal error", "id": request_id}), f"{type(e).__name__}: {e}"
        answer.headers["x-request-id"] = request_id
        answer.headers["x-isoko-version"] = VERSION
        self.log.append(log_record(method, parts.path, parts.query, answer.status,
                                   (time.perf_counter() - started) * 1000, request_id, client, error))
        return answer

    def route(self, method: str, path: str, query: dict) -> Response:
        routes = {"/healthz": self.health, "/markets": self.markets, "/items": self.items,
                  "/prices": self.prices, "/compare": self.compare}
        if path not in routes:
            return Response(404, {"error": "not found", "path": path, "try": sorted(routes)})
        if method != "GET":
            return Response(405, {"error": f"{method} is not allowed here, only GET"}, {"allow": "GET"})
        return routes[path](**{k: v for k, v in query.items() if k in ("market", "item", "month")})

    # ------------------------------------------------------------------ the answers

    def health(self, **_) -> Response:
        self.db.execute("select 1 from prices limit 1").fetchone()
        return Response(200, {"status": "ok", "version": VERSION})

    def markets(self, **_) -> Response:
        rows = self.db.execute("select market, province, district, count(distinct item), min(month), max(month) "
                               "from prices group by market order by market").fetchall()
        return Response(200, [{"market": m, "province": p, "district": d, "items": n, "first": a, "last": b}
                              for m, p, d, n, a, b in rows])

    def items(self, **_) -> Response:
        rows = self.db.execute("select item, unit, count(distinct market), max(month) from prices "
                               "group by item order by item").fetchall()
        return Response(200, [{"item": i, "unit": u, "markets": n, "last": b} for i, u, n, b in rows])

    def _find(self, kind: str, wanted: str | None, known: list) -> tuple[str | None, Response | None]:
        """The exact name for `wanted` (case does not matter), or a 404 that suggests close names."""
        if not wanted:
            return None, Response(400, {"error": "market and item are both needed", "example": EXAMPLE})
        exact = {k.lower(): k for k in known}
        if wanted.strip().lower() in exact:
            return exact[wanted.strip().lower()], None
        close = difflib.get_close_matches(wanted, known, n=3, cutoff=0.6)
        return None, Response(404, {"error": f"no {kind} called {wanted!r}", "did_you_mean": close})

    def prices(self, market: str | None = None, item: str | None = None, **_) -> Response:
        """The latest price of an item in a market, the change since the month before, and the other markets."""
        market, problem = self._find("market", market, self._markets)
        if problem:
            return problem
        item, problem = self._find("item", item, self._items)
        if problem:
            return problem
        rows = self.db.execute("select month, price_rwf, unit from prices where market = ? and item = ? "
                               "order by month desc limit 2", (market, item)).fetchall()
        if not rows:
            return Response(404, {"error": f"{market} has no prices for {item}"})
        (month, price, unit), before = rows[0], (rows[1] if len(rows) > 1 else None)
        others = self.db.execute("select market, price_rwf from prices where item = ? and month = ? "
                                 "order by price_rwf, market", (item, month)).fetchall()
        body = {"market": market, "item": item, "unit": unit, "month": month, "price_rwf": price,
                "before": {"month": before[0], "price_rwf": before[1]} if before else None,
                "change_pct": round((price - before[1]) / before[1] * 100, 1) if before else None,
                "same_month": {"markets": len(others), "cheapest": {"market": others[0][0], "price_rwf": others[0][1]},
                               "dearest": {"market": others[-1][0], "price_rwf": others[-1][1]}}}
        return Response(200, body)

    def compare(self, item: str | None = None, month: str | None = None, **_) -> Response:
        """All markets with a price for an item in one month (the latest month when none is given), cheapest first."""
        item, problem = self._find("item", item, self._items)
        if problem:
            return Response(400, {"error": "item is needed", "example": "/compare?item=Beans (dry)"}) \
                if problem.status == 400 else problem
        if month is not None and not MONTH.match(month):
            return Response(400, {"error": f"month must look like 2026-08, not {month!r}"})
        month = month or self.db.execute("select max(month) from prices where item = ?", (item,)).fetchone()[0]
        rows = self.db.execute("select market, district, price_rwf, unit from prices where item = ? and month = ? "
                               "order by price_rwf, market", (item, month)).fetchall()
        if not rows:
            return Response(404, {"error": f"no prices for {item} in {month}"})
        return Response(200, {"item": item, "month": month, "unit": rows[0][3],
                              "markets": [{"market": m, "district": d, "price_rwf": p} for m, d, p, _ in rows]})


def main(argv: list[str]) -> int:
    """`check <prices.csv>`: load the file as the server would. Exit code 0 when it loads, 1 with the reason."""
    if len(argv) != 2 or argv[0] != "check":
        print("usage: python isoko_core.py check prices.csv", file=sys.stderr)
        return 2
    try:
        isoko = Isoko.from_csv(argv[1])
    except (OSError, ValueError) as e:
        print(f"isoko: cannot load prices: {e}", file=sys.stderr)
        return 1
    print(json.dumps(isoko.summary()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
