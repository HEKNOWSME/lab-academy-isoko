"""
Isoko's server gives links to the agents (Lab 8 of the course). boto3 makes them; no key ever leaves the server.

    python photos.py put 2026/12-23-board-1.jpg 900           a link to upload this photo, good for 900 seconds
    python photos.py put 2026/12-23-board-1.jpg 900 48211     the same, but only for a file of exactly 48,211 bytes
    python photos.py get 2026/12-23-board-1.jpg 60            a link to look at it for one minute
    python photos.py list                                     what is in the bucket

moto_server must run on port 8300, and gate.py on port 8301.
"""
import sys

from cloud import bucket, client                       # first: it switches off real settings of this computer
from gate import HOST, KEYS

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

BUCKET = "isoko-photos"
(KEY_ID, SECRET), = KEYS.items()


def link(what, name, seconds, size=None):
    s3 = boto3.client("s3", endpoint_url=f"http://{HOST}", aws_access_key_id=KEY_ID, aws_secret_access_key=SECRET,
                      config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
    params = {"Bucket": BUCKET, "Key": name, **({"ContentLength": size} if size else {})}
    return s3.generate_presigned_url(f"{what}_object", Params=params, ExpiresIn=seconds)        # no request: only a sum


if __name__ == "__main__":
    what, *rest = sys.argv[1:] or ["list"]
    try:
        bucket(client("s3"), BUCKET)
    except ClientError:                                 # it is there already
        pass
    if what == "list":
        for photo in client("s3").list_objects_v2(Bucket=BUCKET).get("Contents", []):
            print(f"{photo['Size']:>8} bytes  {photo['Key']}")
    else:
        print(link(what, rest[0], int(rest[1]), *map(int, rest[2:])))
