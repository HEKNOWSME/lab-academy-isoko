"""
Several farmers at exactly the same moment (Lab 9 of the course).

    python crowd.py 6                six questions at once to the function on port 8350, and how long each one waited
"""
import sys
import threading
import time
from http.client import HTTPConnection

many = int(sys.argv[1]) if len(sys.argv) > 1 else 6
ready, lines = threading.Barrier(many), []


def farmer():
    host = HTTPConnection("127.0.0.1", 8350, timeout=30)
    ready.wait()                                        # everybody waits here, then all start together
    begin = time.perf_counter()
    host.request("GET", "/prices?market=Kabuga&item=Beans%20(dry)")
    answer = host.getresponse()
    answer.read()
    lines.append(((time.perf_counter() - begin) * 1000, int(answer.headers["x-instance"])))


farmers = [threading.Thread(target=farmer) for _ in range(many)]
for f in farmers:
    f.start()
for f in farmers:
    f.join()
for ms, instance in sorted(lines):
    print(f"{ms:>7.1f} ms  instance {instance}")
