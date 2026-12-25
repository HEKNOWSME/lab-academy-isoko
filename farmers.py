"""
Many farmers at once (Lab 6 of the course): real questions, at random moments.

    python farmers.py 40 60          about 40 questions a second for 60 seconds, to the proxy on port 8250
"""
import collections
import csv
import http.client
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

per_second, seconds = float(sys.argv[1]), float(sys.argv[2])
with open("prices.csv", encoding="utf-8") as f:
    pairs = sorted({(row["market"], row["item"]) for row in csv.DictReader(f) if row["month"] >= "2026-05"})


def ask(path):
    try:
        conn = http.client.HTTPConnection("127.0.0.1", 8250, timeout=10)
        conn.request("GET", path)
        answer = conn.getresponse()
        answer.read()
        return answer.status
    except OSError:
        return "no answer"


began, jobs = time.time(), []
with ThreadPoolExecutor(64) as crowd:                   # up to 64 farmers wait for an answer at the same time
    while time.time() - began < seconds:
        market, item = random.choice(pairs)
        jobs.append(crowd.submit(ask, f"/prices?market={quote(market)}&item={quote(item)}"))
        time.sleep(random.expovariate(per_second))      # the next farmer asks at a random moment
print(f"{len(jobs)} questions in {seconds:g} s:", dict(collections.Counter(j.result() for j in jobs)))
