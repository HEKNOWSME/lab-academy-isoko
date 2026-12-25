"""
A front door for the pretend storage (Lab 8 of the course): only signed links get in.

    moto_server -H 127.0.0.1 -p 8300            the pretend cloud, in its own terminal
    python gate.py                              this door, on 127.0.0.1:8301

The pretend cloud lets every link in, also a broken or an old one. The real storage does not. This program does the check of
signed.py first, and passes only good requests on. It knows one made-up key: the one that photos.py signs with.
"""
import http.client
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from signed import check

KEYS = {"MADEUPKEYOFTHESERVER": "a-made-up-secret-that-opens-nothing"}
HOST = "127.0.0.1:8301"


class Door(BaseHTTPRequestHandler):
    def answer(self, status, body=b""):
        self.send_response(status)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_request(self):
        size = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(size)
        headers = {name.lower(): value for name, value in self.headers.items()}
        verdict = check(self.command, f"http://{HOST}{self.path}", headers, KEYS, datetime.now(timezone.utc))
        print(f"{verdict:<30} {self.command} {self.path.split('?')[0]} ({size} bytes)", flush=True)
        if verdict != "ok":
            return self.answer(403, (verdict + "\n").encode())
        storage = http.client.HTTPConnection("127.0.0.1", 8300, timeout=10)
        storage.request(self.command, self.path.split("?")[0], body if self.command == "PUT" else None,
                        {"content-type": "image/jpeg", "authorization": "the door has checked it"})
        reply = storage.getresponse()
        self.answer(reply.status, reply.read())

    do_GET = do_PUT = do_HEAD = do_DELETE = handle_request

    def log_message(self, *_):                          # our own line above is enough
        pass


if __name__ == "__main__":
    print(f"the door is open on http://{HOST}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8301), Door).serve_forever()
