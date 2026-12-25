"""
Isoko with the bug of version 1.0.0 (Lab 6 of the course): several threads use the database without waiting for each other.

    uvicorn no_lock:app --host 127.0.0.1 --port 8252 --no-access-log

Never ship it. It plays "the new version with a bug that nobody knows".
"""
from contextlib import nullcontext

import app as server

server.isoko_core.VERSION = "1.2.0"         # so that every answer says which version gave it
server.ISOKO.lock = nullcontext()           # a lock that never makes anybody wait
app = server.app
