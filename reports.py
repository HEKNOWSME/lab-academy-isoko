"""
Isoko 1.1: agents report prices, and the reports are kept in PostgreSQL (Lab 4 of the course).

    ISOKO_DATABASE_URL=postgresql://isoko:<password>@db:5432/isoko uvicorn reports:app --host 0.0.0.0 --port 8000

Everything of app.py stays: the answers come from the prices in memory, read from ISOKO_DATA at start. New:

* POST /reports keeps one price in the table `reports` (PostgreSQL commits it first), then puts it into memory, so the
  next answer already uses it. The answer is 201 with the id of the report.
* At start, every kept report goes back into memory: a restart gives the same answers as before it.
* Isoko connects when it starts. When the database is not ready yet, it waits and tries again, twice as long each time
  (0.5, 1, 2, 4 and 8 seconds), then gives up and stops with an error (ISOKO_DB_ATTEMPTS, 6 by default).
* Reading never waits for the database: when it is down, the prices still answer, and a report gets 503.
* ISOKO_UNTIL=2026-07 forgets the prices after that month at start. Lab 4 uses it to replay August 2026 as reports.
"""
from __future__ import annotations

import difflib
import json
import os
import threading
import time
import uuid

import psycopg
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app import ISOKO, LOG, app, isoko_core

URL = os.environ.get("ISOKO_DATABASE_URL", "postgresql://isoko@127.0.0.1:5432/isoko")
TABLE = ("create table if not exists reports (id bigserial primary key, received timestamptz not null default now(), "
         "agent text not null, market text not null, item text not null, month text not null, "
         "price_rwf double precision not null)")


def note(level: str, event: str, **fields) -> None:
    LOG.append(json.dumps({"time": isoko_core.now_utc(), "level": level, "event": event, **fields}))


def connect(attempts: int = int(os.environ.get("ISOKO_DB_ATTEMPTS", "6")), first_wait: float = 0.5):
    """Open a connection to PostgreSQL. After a failure, wait and try again, twice as long each time."""
    for attempt in range(1, attempts + 1):
        try:
            return psycopg.connect(URL, autocommit=True, connect_timeout=3)
        except psycopg.OperationalError as error:
            reason = str(error).strip().splitlines()[-1][:200]
            if attempt == attempts:
                note("error", "database not reachable, giving up", attempt=attempt, error=reason)
                raise
            wait = first_wait * 2 ** (attempt - 1)
            note("warning", "database not ready", attempt=attempt, wait_s=wait, error=reason)
            time.sleep(wait)


class Reports:
    """The table of reports. One connection, used by one thread at a time (Lab 1: never share one without a lock)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.db = connect()
        self.db.execute(TABLE)

    def _open(self):
        if self.db.closed or self.db.broken:              # the database went away and came back: connect again, once
            self.db = psycopg.connect(URL, autocommit=True, connect_timeout=2)
        return self.db

    def add(self, agent: str, market: str, item: str, month: str, price: float) -> int:
        with self.lock:
            return self._open().execute(
                "insert into reports (agent, market, item, month, price_rwf) values (%s, %s, %s, %s, %s) returning id",
                (agent, market, item, month, price)).fetchone()[0]

    def all(self) -> list[tuple]:
        with self.lock:
            return self._open().execute("select market, item, month, price_rwf from reports order by id").fetchall()


with ISOKO.lock:                                          # the names that Isoko knows, with their place and unit
    MARKETS = {m["market"].lower(): m for m in ISOKO.markets().body}
    ITEMS = {i["item"].lower(): i for i in ISOKO.items().body}
    if os.environ.get("ISOKO_UNTIL"):
        ISOKO.db.execute("delete from prices where month > ?", (os.environ["ISOKO_UNTIL"],))


def remember(market: str, item: str, month: str, price: float) -> None:
    """Put one report into the prices in memory, with the province, district and unit that Isoko knows."""
    place, unit = MARKETS[market.lower()], ITEMS[item.lower()]["unit"]
    with ISOKO.lock:
        ISOKO.db.execute("insert or replace into prices values (?, ?, ?, ?, ?, ?, ?)",
                         (month, place["province"], place["district"], place["market"], ITEMS[item.lower()]["item"],
                          unit, price))


REPORTS = Reports()
KEPT = REPORTS.all()
for kept in KEPT:
    remember(*kept)
note("info", "reports loaded", reports=len(KEPT), **ISOKO.summary())


def check(data) -> tuple[int, dict]:
    """A report must name a known market and food, a month like 2026-08, and a price above 0."""
    if not isinstance(data, dict):
        return 400, {"error": "send JSON with agent, market, item, month and price_rwf"}
    missing = [k for k in ("agent", "market", "item", "month", "price_rwf") if data.get(k) in (None, "")]
    if missing:
        return 400, {"error": f"missing: {', '.join(missing)}"}
    for kind, known in (("market", MARKETS), ("item", ITEMS)):
        if str(data[kind]).strip().lower() not in known:
            close = difflib.get_close_matches(str(data[kind]), [v[kind] for v in known.values()], n=3, cutoff=0.6)
            return 404, {"error": f"no {kind} called {data[kind]!r}", "did_you_mean": close}
    if not isoko_core.MONTH.match(str(data["month"])):
        return 400, {"error": f"month must look like 2026-08, not {data['month']!r}"}
    try:
        price = float(data["price_rwf"])
    except (TypeError, ValueError):
        price = 0.0
    if not 0 < price < 1_000_000:
        return 400, {"error": "price_rwf must be a number above 0"}
    return 0, {"agent": str(data["agent"])[:40], "market": MARKETS[str(data["market"]).strip().lower()]["market"],
               "item": ITEMS[str(data["item"]).strip().lower()]["item"], "month": data["month"], "price_rwf": price}


def keep(data) -> tuple[int, dict, str | None]:
    status, report = check(data)
    if status:
        return status, report, None
    try:
        report_id = REPORTS.add(report["agent"], report["market"], report["item"], report["month"], report["price_rwf"])
    except psycopg.Error as error:                        # the database is down: say so, and keep answering prices
        return 503, {"error": "the report could not be kept, try again soon"}, f"{type(error).__name__}: {error}"[:300]
    remember(report["market"], report["item"], report["month"], report["price_rwf"])
    return 201, {"id": report_id, **report}, None


@app.post("/reports", status_code=201, summary="An agent reports one price; it is kept in PostgreSQL")
async def report(request: Request):
    started = time.perf_counter()
    request_id = uuid.uuid4().hex[:12]
    try:
        data = await request.json()
    except ValueError:
        data = None
    status, body, error = await run_in_threadpool(keep, data)
    client = request.client.host if request.client else "-"
    LOG.append(isoko_core.log_record("POST", "/reports", "", status, (time.perf_counter() - started) * 1000,
                                     request_id, client, error))
    return JSONResponse(body, status_code=status,
                        headers={"x-request-id": request_id, "x-isoko-version": isoko_core.VERSION})
