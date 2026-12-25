"""
A small home for functions on your own laptop (Lab 9 of the course), with the standard library only.

    python function_host.py                     Isoko as a function on http://127.0.0.1:8350, instances stay for 60 seconds
    python function_host.py 10                  the same, but an instance without work is stopped after 10 seconds

It does what a provider does: no question, no process. A question goes to a free instance. When no instance is free, it starts
a new one, and the question waits for it: a cold start. One instance answers one question at a time.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, HIGHEST = 8350, 8399                              # the front door; each instance gets the next port for its own API
lock = threading.Lock()
free, started = [], 0
ThreadingHTTPServer.request_queue_size = 64             # so many callers may knock at the same moment


class Instance:
    def __init__(self, number):
        self.number, self.questions, self.answers = number, queue.Queue(), queue.Queue()
        instance = self

        class Api(BaseHTTPRequestHandler):              # what runtime.py talks to
            protocol_version = "HTTP/1.1"

            def do_GET(self):                           # .../invocation/next
                self.reply(instance.questions.get(), {"Lambda-Runtime-Aws-Request-Id": f"{instance.number}-{time.time_ns()}"})

            def do_POST(self):                          # .../invocation/<id>/response or /error
                body = self.rfile.read(int(self.headers["content-length"]))
                instance.answers.put((self.path.endswith("/response"), body))
                self.reply(b"{}")

            def reply(self, body, headers={}):  # noqa: B006
                self.send_response(200)
                for name, value in {**headers, "content-length": str(len(body))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.api = ThreadingHTTPServer(("127.0.0.1", PORT + number), Api)
        self.api.daemon_threads = True
        threading.Thread(target=self.api.serve_forever, daemon=True).start()
        self.process = subprocess.Popen([sys.executable, "runtime.py"], env={
            **os.environ, "AWS_LAMBDA_RUNTIME_API": f"127.0.0.1:{PORT + number}", "_HANDLER": "function.handler"})

    def ask(self, event):
        self.questions.put(json.dumps(event).encode())
        return self.answers.get(timeout=30)

    def stop(self):
        self.process.kill()
        self.process.wait()
        self.api.shutdown()
        self.api.server_close()


class FrontDoor(BaseHTTPRequestHandler):
    def do_GET(self):
        global started
        begin = time.perf_counter()
        path, _, query = self.path.partition("?")
        with lock:
            cold = not free
            if cold:
                started += 1
                instance = Instance((started - 1) % (HIGHEST - PORT) + 1)
            else:
                instance = free.pop()[0]                # the one that worked last: the others may end
        good, body = instance.ask({"version": "2.0", "rawPath": path, "rawQueryString": query, "headers": dict(self.headers.items()),
                                   "requestContext": {"http": {"method": "GET", "path": path, "sourceIp": self.client_address[0]}}})
        with lock:
            free.append((instance, time.monotonic()))
        answer = json.loads(body) if good else {"statusCode": 502, "headers": {}, "body": body.decode()}
        text = answer["body"].encode()
        self.send_response(answer["statusCode"])
        for name, value in {**answer["headers"], "x-instance": instance.number, "content-length": len(text)}.items():
            self.send_header(name, str(value))
        self.end_headers()
        self.wfile.write(text)
        ms = (time.perf_counter() - begin) * 1000
        print(f"{'COLD' if cold else 'warm'}  instance {instance.number}  {ms:7.1f} ms  {self.path}", file=sys.stderr, flush=True)

    def log_message(self, *_):
        pass


def clean_up(keep):
    """Stop every instance that had no work for `keep` seconds."""
    while True:
        time.sleep(0.2)
        with lock:
            old = [f for f in free if time.monotonic() - f[1] > keep]
            for f in old:
                free.remove(f)
        for instance, _ in old:
            instance.stop()
            print(f"stop  instance {instance.number}: no work for {keep:g} s", file=sys.stderr, flush=True)


if __name__ == "__main__":
    keep = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    threading.Thread(target=clean_up, args=(keep,), daemon=True).start()
    print(f"the function waits on http://127.0.0.1:{PORT}. No instance is running.", file=sys.stderr, flush=True)
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), FrontDoor).serve_forever()
    except KeyboardInterrupt:
        for instance, _ in free:
            instance.process.kill()
