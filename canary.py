"""
A canary on your own laptop (Lab 6 of the course): a proxy that gives a share of the questions to the new version.

    python canary.py 5          the proxy on 127.0.0.1:8250, 5 % of the questions to the new version

The old version answers on port 8251, the new one on 8252. After 3 server errors of the new version, the proxy stops the
canary by itself: from then on, every question goes to the old version. Ctrl+C ends it.
"""
import http.client
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OLD, NEW, STOP_AT = 8251, 8252, 3
share = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
count = {OLD: [0, 0], NEW: [0, 0]}                     # port: [answers, server errors]
lock, began = threading.Lock(), time.time()


def say(text):
    print(f"{time.time() - began:6.1f} s  {text}", flush=True)


class Proxy(BaseHTTPRequestHandler):
    def do_GET(self):
        port = NEW if random.random() * 100 < share else OLD
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", self.path)
            answer = conn.getresponse()
            status, body, version = answer.status, answer.read(), answer.getheader("x-isoko-version", "-")
            conn.close()
        except OSError:                                 # no answer at all counts as a server error too
            status, body, version = 502, b'{"error": "no answer"}', "-"
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.send_header("x-isoko-version", version)
        self.end_headers()
        self.wfile.write(body)
        judge(port, status)

    def log_message(self, *_):                          # no line per question: the versions write their own logs
        pass


def judge(port, status):
    """Count the answer. Too many errors of the new version: stop the canary at once."""
    global share
    with lock:                                          # Lab 1: threads that share a counter need a lock
        count[port][0] += 1
        count[port][1] += status >= 500
        answers, errors = count[NEW]
        if share and errors >= STOP_AT:
            share = 0.0
            say(f"STOP: the new version failed {errors} times in {answers} answers. All questions go to the old version.")


def report():
    while True:
        time.sleep(15)
        say(f"share {share:g} %   old: {count[OLD][0]} answers, {count[OLD][1]} errors   "
            f"new: {count[NEW][0]} answers, {count[NEW][1]} errors")


if __name__ == "__main__":
    threading.Thread(target=report, daemon=True).start()
    say(f"canary: {share:g} % of the questions to the new version")
    try:
        ThreadingHTTPServer(("127.0.0.1", 8250), Proxy).serve_forever()
    except KeyboardInterrupt:
        report_line = f"old {count[OLD]}, new {count[NEW]} (answers, errors)"
        say(f"end: {report_line}")
