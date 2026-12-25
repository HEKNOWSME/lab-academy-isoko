"""
What the pretend cloud (moto) does with links and with a public bucket (Lab 8).

    python tools/record_storage.py <moto_server> <folder of make_photos.py> <output folder>

    links.json      links that boto3 made for the real address format, with made-up keys. Nothing was sent: signing is a sum.
    pretend.json    broken, old and changed links sent to moto: its answers
    public.json     our own pretend bucket with a public policy: what a stranger gets without any key

It starts the server on 127.0.0.1:8300 and stops it. No real account, no real key.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud import CLOUD, bucket, client  # noqa: E402  (first: it switches off real settings)
import boto3  # noqa: E402
from botocore.config import Config  # noqa: E402

KEY_ID, SECRET = "MADEUPKEYOFTHESERVER", "a-made-up-secret-that-opens-nothing"


def send(method, address, body=None):
    request = urllib.request.Request(address, data=body, method=method, headers={"Content-Type": "image/jpeg"} if body is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def links():
    """Links for the real address of the storage. generate_presigned_url() sends nothing."""
    s3 = boto3.client("s3", region_name="af-south-1", endpoint_url="https://s3.af-south-1.amazonaws.com", aws_access_key_id=KEY_ID,
                      aws_secret_access_key=SECRET, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    photo = {"Bucket": "isoko-photos", "Key": "2026/12-23-kabuga-1.jpg"}
    return {"made_by": f"boto3 {boto3.__version__}", "key_id": KEY_ID, "secret": SECRET,
            "upload": s3.generate_presigned_url("put_object", Params=photo, ExpiresIn=900),
            "upload_of_48211_bytes": s3.generate_presigned_url("put_object", Params=dict(photo, ContentLength=48211), ExpiresIn=900),
            "name_with_spaces": s3.generate_presigned_url("get_object", Params=dict(photo, Key="2026/board of Kabuga (1).jpg"), ExpiresIn=60)}


def pretend():
    s3 = client("s3")
    bucket(s3, "isoko-photos")
    make = lambda seconds: s3.generate_presigned_url("put_object", Params={"Bucket": "isoko-photos", "Key": "a.jpg"}, ExpiresIn=seconds)  # noqa: E731
    good, short = make(900), make(1)
    time.sleep(2.5)
    asks = [("a good link", "PUT", good), ("the last sign changed", "PUT", good[:-1] + ("0" if good[-1] != "0" else "1")),
            ("another name in the link", "PUT", good.replace("a.jpg", "b.jpg")), ("after its end", "PUT", short),
            ("no signature at all", "PUT", good.split("?")[0])]
    return [{"what": what, "status": send(method, address, b"photo")[0]} for what, method, address in asks]


def public(photos: Path):
    s3 = client("s3")
    bucket(s3, "isoko-board-photos")
    for path in sorted(p for p in photos.rglob("*") if p.is_file()):
        s3.put_object(Bucket="isoko-board-photos", Key=path.relative_to(photos).as_posix(), Body=path.read_bytes())
    s3.put_object(Bucket="isoko-board-photos", Key="tmp/agents-with-phone-numbers.csv", Body=b"name,phone\n" + b"invented,none\n" * 37)
    everybody = {"Version": "2012-10-17", "Statement": [{"Sid": "Everybody", "Effect": "Allow", "Principal": "*",
                 "Action": ["s3:GetObject", "s3:ListBucket"], "Resource": ["arn:aws:s3:::isoko-board-photos", "arn:aws:s3:::isoko-board-photos/*"]}]}
    first = f"{CLOUD}/isoko-board-photos/2026/12-21-kabuga-1.jpg"
    before = send("GET", first)[0]
    s3.put_bucket_policy(Bucket="isoko-board-photos", Policy=json.dumps(everybody))
    status, listing = send("GET", f"{CLOUD}/isoko-board-photos?list-type=2")
    names = [p.relative_to(photos).as_posix() for p in sorted(p for p in photos.rglob("*") if p.is_file())]
    got = {name: send("GET", f"{CLOUD}/isoko-board-photos/{name}") for name in names}
    s3.put_public_access_block(Bucket="isoko-board-photos", PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    return {"policy": everybody, "photo_before_the_policy": before, "listing_status": status, "listing": listing.decode(),
            "photo_after_block_public_access": send("GET", first)[0],
            "photos": {name: base64.b64encode(body).decode() for name, (code, body) in got.items() if code == 200}}


def main():
    server, photos, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "server-storage.log", "w", encoding="utf-8") as log:
        p = subprocess.Popen([server, "-H", "127.0.0.1", "-p", "8300"], stdout=log, stderr=log, env=dict(os.environ))
        try:
            for _ in range(120):
                try:
                    send("GET", CLOUD + "/moto-api/")
                    break
                except OSError:
                    time.sleep(0.5)
            for name, made in (("links", links()), ("pretend", pretend()), ("public", public(photos))):
                (out / f"{name}.json").write_text(json.dumps(made, indent=1), encoding="utf-8", newline="\n")
                print(name, "ready")
        finally:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True) if os.name == "nt" else p.terminate()
            p.wait()


if __name__ == "__main__":
    main()
