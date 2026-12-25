"""Tests of Isoko 1.1 (reports.py) against a real PostgreSQL, with the real server in its own process.

They run only when ISOKO_TEST_DATABASE_URL names a database that may be emptied, for example the one of compose.yaml with
its port published for the test:

    ISOKO_TEST_DATABASE_URL=postgresql://isoko:<password>@127.0.0.1:5432/isoko pytest -q test_reports.py

Never point it at a database with real reports: every test starts by emptying the table `reports`.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
URL = os.environ.get("ISOKO_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="needs ISOKO_TEST_DATABASE_URL (a database that may be emptied)")
HERE = Path(__file__).resolve().parent


def free_port() -> int:
    """A free port between 8240 and 8249 on 127.0.0.1 (the range this project's tests may use)."""
    for port in range(8240, 8250):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("no free port between 8240 and 8249")


class Server:
    """reports:app under uvicorn, on 127.0.0.1, with Isoko's prices until July 2026."""

    def __init__(self, url: str = URL, attempts: str = "6") -> None:
        self.port = free_port()
        env = dict(os.environ, ISOKO_DATA=str(HERE / "prices.csv"), ISOKO_DATABASE_URL=url, ISOKO_UNTIL="2026-07",
                   ISOKO_DB_ATTEMPTS=attempts)
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "reports:app", "--host", "127.0.0.1",
                                         "--port", str(self.port), "--no-access-log"], cwd=HERE, env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")

    def ready(self, seconds: float = 30) -> "Server":
        end = time.time() + seconds
        while time.time() < end:
            if self.process.poll() is not None:
                raise RuntimeError(f"the server stopped:\n{self.process.stdout.read()}")
            try:
                if self.get("/healthz")[0] == 200:
                    return self
            except OSError:
                time.sleep(0.2)
        raise TimeoutError("the server did not answer")

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
                                         headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def get(self, path: str) -> tuple[int, dict]:
        return self.call("GET", path)

    def stop(self) -> str:
        self.process.terminate()
        out, _ = self.process.communicate(timeout=30)
        return out


@pytest.fixture(autouse=True)
def empty_table():
    with psycopg.connect(URL, autocommit=True) as db:
        db.execute("drop table if exists reports")
    yield


BEANS = "/prices?market=Kabuga&item=Beans%20(dry)"
AUGUST = {"agent": "a-07", "market": "kabuga", "item": "Beans (dry)", "month": "2026-08", "price_rwf": 800}


def test_a_report_is_answered_at_once_and_after_a_restart():
    server = Server().ready()
    try:
        assert server.get(BEANS)[1]["price_rwf"] == 650.0                 # June: Isoko knows the prices until July
        status, body = server.call("POST", "/reports", AUGUST)
        assert status == 201 and body["market"] == "Kabuga" and body["id"] >= 1
        answer = server.get(BEANS)[1]
        assert (answer["month"], answer["price_rwf"], answer["before"]["price_rwf"]) == ("2026-08", 800.0, 650.0)
    finally:
        log = server.stop()
    assert '"event": "reports loaded", "reports": 0' in log
    again = Server().ready()
    try:
        assert again.get(BEANS)[1]["price_rwf"] == 800.0                  # the report came back from PostgreSQL
    finally:
        assert '"event": "reports loaded", "reports": 1' in again.stop()


def test_bad_reports_are_explained():
    server = Server().ready()
    try:
        typo = server.call("POST", "/reports", dict(AUGUST, market="Kabuuga"))
        assert typo[0] == 404 and typo[1]["did_you_mean"][0] == "Kabuga"
        assert server.call("POST", "/reports", dict(AUGUST, month="2026-13"))[0] == 400
        assert server.call("POST", "/reports", dict(AUGUST, price_rwf=0))[0] == 400
        assert server.call("POST", "/reports", {"market": "Kabuga"})[0] == 400
    finally:
        server.stop()
    with psycopg.connect(URL) as db:
        assert db.execute("select count(*) from reports").fetchone()[0] == 0


def test_without_a_database_isoko_stops_with_a_reason():
    nobody = f"postgresql://isoko:x@127.0.0.1:{free_port()}/isoko"         # a port where nothing listens
    server = Server(url=nobody, attempts="2")
    log, _ = server.process.communicate(timeout=60)         # read while waiting: a full pipe would stop the server
    assert server.process.returncode != 0
    assert '"event": "database not ready"' in log and '"event": "database not reachable, giving up"' in log
