"""
Isoko as a function (Lab 9 of the course). The provider calls handler() once for each question.

Everything above the handler runs once, when a new instance starts: that is the cold start. Everything inside it runs for every
question. With a ready database file beside it, the start is shorter:

    python -c "import isoko_core; isoko_core.Isoko.from_csv('prices.csv', 'prices.db')"
"""
import json
import os
import sqlite3

import isoko_core


class Out:
    """A function writes its log to standard output, like every other program. The provider collects the lines."""

    def append(self, line):
        print(line, flush=True)


if os.path.exists("prices.db"):
    ISOKO = isoko_core.Isoko(sqlite3.connect("prices.db", check_same_thread=False), log=Out())
else:
    ISOKO = isoko_core.Isoko.from_csv("prices.csv", log=Out())


def handler(event, context):
    """`event` is the question in the format of a Lambda function URL (version 2.0), and so is the answer."""
    asked = event["requestContext"]["http"]
    target = event["rawPath"] + ("?" + event["rawQueryString"] if event["rawQueryString"] else "")
    answer = ISOKO.handle(asked["method"], target, client=asked["sourceIp"])
    return {"statusCode": answer.status, "headers": {**answer.headers, "content-type": "application/json"}, "body": json.dumps(answer.body)}
