"""
The program inside one instance (Lab 9 of the course): it loads the function once, and then it asks for work again and again.

It speaks a small part of the public Lambda runtime API, version 2018-06-01: GET .../invocation/next waits for the next question,
POST .../invocation/<id>/response gives the answer back. function_host.py starts this program; you never start it yourself.
"""
import json
import os
from http.client import HTTPConnection
from importlib import import_module

module, name = os.environ["_HANDLER"].split(".")
handler = getattr(import_module(module), name)          # the cold start: Python, the libraries, and the code above the handler
host = HTTPConnection(os.environ["AWS_LAMBDA_RUNTIME_API"])


def call(method, path, body=None):
    host.request(method, "/2018-06-01/runtime/invocation/" + path, body)
    reply = host.getresponse()
    return reply.headers, reply.read()


while True:
    headers, event = call("GET", "next")                # wait here until there is a question
    number = headers["Lambda-Runtime-Aws-Request-Id"]
    try:
        call("POST", f"{number}/response", json.dumps(handler(json.loads(event), None)))
    except Exception as e:  # noqa: BLE001              # a bug in the function: say so, and stay alive for the next question
        call("POST", f"{number}/error", json.dumps({"errorType": type(e).__name__, "errorMessage": str(e)}))
