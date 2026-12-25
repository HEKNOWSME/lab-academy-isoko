"""
Tests of Lab 9: Isoko as a function. The first two call the handler like a provider does; the last one starts the small host,
which needs the free ports 8350 to 8352, and takes about two seconds.
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture
def function(monkeypatch):
    monkeypatch.chdir(HERE)                             # function.py reads prices.csv from its own folder
    import function
    return function


def event(path, query="", method="GET"):
    http = {"method": method, "path": path, "sourceIp": "198.51.100.7"}
    return {"version": "2.0", "rawPath": path, "rawQueryString": query, "requestContext": {"http": http}}


def test_the_function_gives_the_same_answer_as_isoko(function):
    answer = function.handler(event("/prices", "market=Kabuga&item=Beans%20(dry)"), None)
    assert answer["statusCode"] == 200 and answer["headers"]["content-type"] == "application/json"
    assert json.loads(answer["body"]) == function.ISOKO.handle("GET", "/prices?market=Kabuga&item=Beans (dry)").body


def test_errors_are_answers_too(function):
    assert function.handler(event("/nothing"), None)["statusCode"] == 404
    assert function.handler(event("/items", method="POST"), None)["statusCode"] == 405


def test_the_host_starts_an_instance_only_when_no_other_is_free():
    host = subprocess.Popen([sys.executable, "function_host.py", "30"], cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        assert "No instance is running" in host.stderr.readline()

        def ask(_):
            with urlopen("http://127.0.0.1:8350/healthz", timeout=30) as answer:
                return answer.status, answer.headers["x-instance"]
        assert ask(0) == ask(0) == (200, "1")           # one after the other: the same instance
        with ThreadPoolExecutor(2) as two:
            assert {status for status, _ in two.map(ask, range(2))} == {200}
    finally:
        host.kill()
        host.communicate()
