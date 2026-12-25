"""Tests of Isoko: the core on the real price file, and the FastAPI app giving the same answers over HTTP."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import isoko_core

HERE = Path(__file__).resolve().parent
PRICES = HERE / "prices.csv"


@pytest.fixture(scope="module")
def isoko():
    return isoko_core.Isoko.from_csv(str(PRICES))


def test_the_price_file_loads_completely(isoko):
    assert isoko.summary() == {"prices": 26627, "markets": 37, "items": 22, "first": "2020-01", "last": "2026-08"}


def test_latest_price_with_change_and_other_markets(isoko):
    answer = isoko.handle("GET", "/prices?market=Kabuga&item=Beans (dry)")
    assert answer.status == 200
    body = answer.body
    assert (body["month"], body["price_rwf"], body["unit"]) == ("2026-08", 800.0, "KG")
    assert body["before"] == {"month": "2026-06", "price_rwf": 650.0} and body["change_pct"] == 23.1
    assert body["same_month"]["markets"] == 17
    assert body["same_month"]["cheapest"] == {"market": "Kiyanzi", "price_rwf": 700.0}
    assert body["same_month"]["dearest"] == {"market": "Kivuruga", "price_rwf": 1200.0}


def test_names_ignore_case_and_typos_get_suggestions(isoko):
    assert isoko.handle("GET", "/prices?market=kabuga&item=BEANS (DRY)").body["market"] == "Kabuga"
    typo = isoko.handle("GET", "/prices?market=Kabuuga&item=Beans (dry)")
    assert typo.status == 404 and typo.body["did_you_mean"][0] == "Kabuga"


def test_bad_requests_are_explained(isoko):
    assert isoko.handle("GET", "/prices?market=Kabuga").status == 400
    assert isoko.handle("GET", "/compare").status == 400
    assert isoko.handle("GET", "/compare?item=Beans (dry)&month=2026-13").status == 400
    assert isoko.handle("GET", "/compare?item=Beans (dry)&month=2019-01").status == 404
    unknown = isoko.handle("GET", "/wp-login.php")
    assert unknown.status == 404 and "/prices" in unknown.body["try"]
    wrong = isoko.handle("POST", "/prices")
    assert wrong.status == 405 and wrong.headers["allow"] == "GET"


def test_compare_lists_cheapest_first(isoko):
    body = isoko.handle("GET", "/compare?item=Beans (dry)").body
    prices = [m["price_rwf"] for m in body["markets"]]
    assert body["month"] == "2026-08" and len(prices) == 17 and prices == sorted(prices)
    assert (prices[0], prices[-1]) == (700.0, 1200.0)


def test_every_request_writes_one_json_line():
    log = []
    board = isoko_core.Isoko.from_csv(str(PRICES), log=log)
    ok = board.handle("GET", "/healthz", client="10.0.0.7")
    board.handle("GET", "/nothing")
    first, second = (json.loads(line) for line in log)
    assert len(log) == 2
    assert first["status"] == 200 and first["level"] == "info" and first["client"] == "10.0.0.7"
    assert first["id"] == ok.headers["x-request-id"] and first["ms"] >= 0
    assert second["status"] == 404 and second["level"] == "warning"


def test_a_lost_database_gives_503_and_the_process_lives_on():
    log = []
    board = isoko_core.Isoko.from_csv(str(PRICES), log=log)
    board.db.close()
    answer = board.handle("GET", "/healthz")
    assert answer.status == 503
    assert json.loads(log[-1])["level"] == "error" and "closed" in json.loads(log[-1])["error"]


def test_a_bug_gives_500_with_the_request_id(monkeypatch, isoko):
    monkeypatch.setattr(isoko, "items", lambda **_: 1 / 0)
    answer = isoko.handle("GET", "/items", request_id="abc123")
    assert answer.status == 500 and answer.body == {"error": "internal error", "id": "abc123"}
    assert "ZeroDivisionError" in json.loads(isoko.log[-1])["error"]


def test_check_command_exit_codes(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, str(HERE / "isoko_core.py"), *args], capture_output=True, text=True)

    good = run("check", str(PRICES))
    assert good.returncode == 0 and json.loads(good.stdout)["prices"] == 26627
    assert run("check", str(tmp_path / "missing.csv")).returncode == 1
    broken = tmp_path / "broken.csv"
    broken.write_text("month,market,price\n2026-08,Kabuga,800\n", encoding="utf-8")
    result = run("check", str(broken))
    assert result.returncode == 1 and "missing the columns" in result.stderr
    assert run().returncode == 2


@pytest.fixture(scope="module")
def client():
    import os
    os.environ["ISOKO_DATA"] = str(PRICES)
    from fastapi.testclient import TestClient
    import app
    with TestClient(app.app) as c:
        yield c


TARGETS = ["/healthz", "/markets", "/items", "/prices?market=Kabuga&item=Beans (dry)", "/prices?market=Kabuuga&item=Beans (dry)",
           "/prices?market=Kabuga", "/compare?item=Maize", "/compare?item=Maize&month=2026-13", "/.env", "/wp-login.php"]


@pytest.mark.parametrize("target", TARGETS)
def test_http_answers_are_the_core_answers(client, isoko, target):
    over_http = client.get(target)
    direct = isoko.handle("GET", target)
    assert over_http.status_code == direct.status
    assert over_http.json() == json.loads(json.dumps(direct.body))
    assert over_http.headers["x-isoko-version"] == isoko_core.VERSION


def test_http_wrong_method_and_log_lines(client, capsys):
    capsys.readouterr()
    answer = client.post("/prices")
    assert answer.status_code == 405 and answer.headers["allow"] == "GET"
    client.get("/healthz", headers={"x-request-id": "from-the-proxy-1"})
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [line["status"] for line in lines] == [405, 200]
    assert lines[1]["id"] == "from-the-proxy-1"


def test_http_docs_are_served(client):
    assert client.get("/docs").status_code == 200
    assert "/prices" in client.get("/openapi.json").json()["paths"]


def test_sqlite_errors_are_the_ones_we_catch():
    assert issubclass(sqlite3.ProgrammingError, sqlite3.Error)


MIX = ["/prices?market=Kabuga&item=Beans (dry)", "/compare?item=Maize", "/markets", "/items", "/healthz",
       "/prices?market=Kabugaa&item=Maize", "/.env"]


def test_many_threads_share_one_board():
    """1.0.0 shared one SQLite connection between threads without a lock: some answers were 500 and 503."""
    board = isoko_core.Isoko.from_csv(str(PRICES))
    statuses = []

    def ask(k: int) -> None:
        for n in range(120):
            statuses.append(board.handle("GET", MIX[(k + n) % len(MIX)]).status)

    threads = [threading.Thread(target=ask, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(statuses) == 960 and max(statuses) < 500
    assert len(board.log) == 960 and all(json.loads(line)["event"] == "request" for line in board.log)


def test_log_lines_from_threads_stay_whole(capsys):
    """1.0.0 used print(): two threads could glue two records into one line."""
    import app

    capsys.readouterr()
    record = isoko_core.log_record("GET", "/healthz", "", 200, 0.2, "x" * 12)
    threads = [threading.Thread(target=lambda: [app.LOG.append(record) for _ in range(300)]) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2400 and all(json.loads(line)["status"] == 200 for line in lines)
