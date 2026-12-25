"""
Isoko behind FastAPI: the same answers as isoko_core.Isoko.handle(), over HTTP.

    ISOKO_DATA=prices.csv uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log

Every request writes one JSON line to standard output (the core writes it; uvicorn's own access log is switched off so
that nothing is written twice). A process manager such as systemd keeps those lines in its journal.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

try:
    import isoko_core                       # in the project folder
except ImportError:
    import isoko_kit as isoko_core          # beside a downloaded lesson of the course


class StandardOutput:
    """The log of a server: each line goes to standard output at once, in one piece.

    1.0.1: requests run in several threads. print() writes the text and the line end separately, so in 1.0.0 two
    threads sometimes glued two records into one line and left an empty line after them. One write under a lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()

    def append(self, line: str) -> None:
        with self.lock:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()


LOG = StandardOutput()
ISOKO = isoko_core.Isoko.from_csv(os.environ.get("ISOKO_DATA", "prices.csv"), os.environ.get("ISOKO_DB", ":memory:"),
                                  log=LOG)


@asynccontextmanager
async def lifespan(_: FastAPI):
    LOG.append(json.dumps({"time": isoko_core.now_utc(), "level": "info", "event": "started",
                           "version": isoko_core.VERSION, **ISOKO.summary()}))
    yield
    LOG.append(json.dumps({"time": isoko_core.now_utc(), "level": "info", "event": "stopped"}))


app = FastAPI(title="Isoko", version=isoko_core.VERSION, lifespan=lifespan,
              description="Food prices in the markets of Rwanda (WFP market monitoring, CC BY-IGO).")


def reply(request: Request) -> JSONResponse:
    target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    client = request.client.host if request.client else "-"
    given = request.headers.get("x-request-id", "")             # a proxy in front may have given one already
    request_id = given[:64] if given.replace("-", "").isalnum() else None
    answer = ISOKO.handle(request.method, target, client=client, request_id=request_id)
    return JSONResponse(answer.body, status_code=answer.status, headers=answer.headers)


@app.exception_handler(StarletteHTTPException)
async def same_as_the_core(request: Request, _: StarletteHTTPException) -> JSONResponse:
    """Unknown paths and wrong methods get the core's answer (and log line), not FastAPI's own."""
    return reply(request)


@app.get("/healthz", summary="Is the service up, and can it read its database?")
def healthz(request: Request):
    return reply(request)


@app.get("/markets", summary="All markets with prices")
def markets(request: Request):
    return reply(request)


@app.get("/items", summary="All items with their unit")
def items(request: Request):
    return reply(request)


@app.get("/prices", summary="The latest price of an item in a market")
def prices(request: Request, market: str | None = None, item: str | None = None):
    return reply(request)


@app.get("/compare", summary="One item in all markets, cheapest first")
def compare(request: Request, item: str | None = None, month: str | None = None):
    return reply(request)
