"""
Runs Isoko's cloud programs against a pretend cloud (moto) on this laptop and writes down every call they make (Lab 7).

    python tools/record_cloud.py <moto_server> <output folder>       starts the server on 127.0.0.1:8300 and stops it

    calls.jsonl     144 invented days (3 August to 24 December 2026) of five programs. The calendar is invented: which day
                    a program runs. The calls are real: boto3 sent them, and moto answered them.
    replay.json     the last 54 days again, with the rights that policy.least() makes from the first 90, and with moto's
                    check of rights switched on: which calls does the pretend cloud refuse?
    lost.json       six ways to lose a backup, tried one by one on a new bucket: is the backup still there?

It needs moto[server] and boto3. No real account, no real key; cloud.py keeps every request on 127.0.0.1.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from botocore.exceptions import ClientError  # noqa: E402

import policy  # noqa: E402
from cloud import CLOUD, bucket, client  # noqa: E402

ACCOUNT, REGION = "123456789012", "af-south-1"          # moto's invented account number
FIRST, SPLIT, LAST = date(2026, 8, 3), date(2026, 10, 31), date(2026, 12, 24)
BUCKETS = ("isoko-prices", "isoko-photos", "isoko-logs", "isoko-backups", "isoko-releases")
STAGING, PRODUCTION, SECRET = "/isoko/staging/image", "/isoko/production/image", "isoko/production/database"
PROGRAMS = ("isoko-server", "isoko-backup", "isoko-prices", "isoko-rotation", "isoko-pipeline")


def arn(service, params, name="Key"):
    if service == "s3":
        return f"arn:aws:s3:::{params['Bucket']}" + (f"/{params[name]}" if name in params else "")
    if service == "ssm":
        return f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter{params['Name']}"
    return f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{params['SecretId']}-a1b2c3"


class Cloud:
    """The clients of one program. Every call goes into `log`, with the time of the invented calendar."""

    def __init__(self, who, log, keys=()):
        self.who, self.log, self.now, self.clients = who, log, "", {}
        for service in ("s3", "ssm", "secretsmanager"):
            c = self.clients[service] = client(service, *keys)
            c.meta.events.register("before-parameter-build", self.write)

    def write(self, params, model, **_):
        service = model.service_model.service_name
        row = {"time": self.now, "who": self.who, "service": service, "call": model.name, "on": arn(service, params)}
        if "CopySource" in params:
            row["from"] = f"arn:aws:s3:::{unquote(params['CopySource'])}"      # boto3 has already joined bucket and name
        self.log.append(row)

    def __call__(self, service, call, **params):
        """One call. A refusal is written into the log too, and the program goes on."""
        try:
            answer = getattr(self.clients[service], call)(**params)
            self.log[-1]["answer"] = "ok"
            return answer
        except ClientError as e:
            self.log[-1]["answer"] = "AccessDenied" if e.response["ResponseMetadata"]["HTTPStatusCode"] == 403 else e.response["Error"]["Code"]


# ---------------------------------------------------------------- the five programs of Isoko

def server_starts(c):
    c("ssm", "get_parameter", Name=PRODUCTION)
    c("secretsmanager", "get_secret_value", SecretId=SECRET)
    c("s3", "get_object", Bucket="isoko-prices", Key="prices.csv")


def server_keeps_photos(c, day):
    for n in range(1, 5):
        c("s3", "put_object", Bucket="isoko-photos", Key=f"{day:%Y}/{day:%m-%d}-board-{n}.jpg", Body=b"photo")


def server_keeps_log(c, day):
    c("s3", "put_object", Bucket="isoko-logs", Key=f"server/{day}.jsonl", Body=b"{}")


def nightly_backup(c, day):
    c("s3", "put_object", Bucket="isoko-backups", Key=f"daily/{day}.dump", Body=b"dump")
    listed = c("s3", "list_objects_v2", Bucket="isoko-backups", Prefix="daily/") or {}
    for old in (o["Key"] for o in listed.get("Contents", []) if o["Key"] < f"daily/{day - timedelta(14)}"):
        c("s3", "delete_object", Bucket="isoko-backups", Key=old)


def monthly_backup(c, day):
    c("s3", "copy_object", Bucket="isoko-backups", Key=f"monthly/{day:%Y-%m}.dump",
      CopySource={"Bucket": "isoko-backups", "Key": f"daily/{day}.dump"})


def restore(c, key):
    c("s3", "list_objects_v2", Bucket="isoko-backups", Prefix=key.split("/")[0] + "/")
    c("s3", "get_object", Bucket="isoko-backups", Key=key)


def new_prices(c, day):
    c("s3", "get_object", Bucket="isoko-prices", Key="prices.csv")
    c("s3", "put_object", Bucket="isoko-prices", Key=f"archive/{day:%Y-%m}.csv", Body=b"old")
    c("s3", "put_object", Bucket="isoko-prices", Key="prices.csv", Body=b"new")


def rotate_password(c):
    c("secretsmanager", "get_secret_value", SecretId=SECRET)
    c("secretsmanager", "put_secret_value", SecretId=SECRET, SecretString="another made-up password")


def deploy(c, day):
    c("s3", "put_object", Bucket="isoko-releases", Key=f"images/{day}.json", Body=b"{}")
    c("ssm", "put_parameter", Name=STAGING, Value=str(day), Type="String", Overwrite=True)
    c("ssm", "get_parameter", Name=PRODUCTION)
    c("ssm", "put_parameter", Name=PRODUCTION, Value=str(day), Type="String", Overwrite=True)


def roll_back(c, day):
    c("s3", "list_objects_v2", Bucket="isoko-releases", Prefix="images/")
    c("s3", "get_object", Bucket="isoko-releases", Key=f"images/{day}.json")
    c("ssm", "put_parameter", Name=PRODUCTION, Value=str(day), Type="String", Overwrite=True)


def one_day(clouds, day):
    """The invented calendar: what happens on this day, in the order of the clock."""
    def at(clock, who):
        clouds[who].now = f"{day}T{clock}:00Z"
        return clouds[who]
    nightly_backup(at("02:00", "isoko-backup"), day)
    if day.day == 1:
        monthly_backup(at("03:00", "isoko-backup"), day)
    if day == date(2026, 10, 5):                         # the drill: can we really bring a backup back?
        restore(at("09:00", "isoko-backup"), f"daily/{day}.dump")
    if day.day == 15:
        new_prices(at("09:30", "isoko-prices"), day)
    if day in (date(2026, 8, 4), date(2026, 11, 2)):     # every 90 days, a new password
        rotate_password(at("10:00", "isoko-rotation"))
    if day.weekday() in (0, 2, 5):                       # market days: Monday, Wednesday, Saturday
        server_keeps_photos(at("11:00", "isoko-server"), day)
    if day.weekday() in (1, 4):                          # releases: Tuesday, Friday
        deploy(at("14:00", "isoko-pipeline"), day)
        server_starts(at("14:05", "isoko-server"))
    if day == date(2026, 11, 10):                        # a bad release: back to the one before
        roll_back(at("18:20", "isoko-pipeline"), date(2026, 11, 6))
        server_starts(at("18:25", "isoko-server"))
    if day == date(2026, 11, 19):                        # wrong reports since the 2nd: only a monthly backup is old enough
        restore(at("20:40", "isoko-backup"), "monthly/2026-11.dump")
    server_keeps_log(at("23:55", "isoko-server"), day)


# ---------------------------------------------------------------- the pretend cloud

def moto(path, body=b""):
    request = urllib.request.Request(CLOUD + path, data=body, method="POST", headers={"Content-Type": "text/plain"})
    return urllib.request.urlopen(request, timeout=10).read()


def furnish(first):
    """An empty account with Isoko's things in it, and the backups of the two weeks before `first`."""
    moto("/moto-api/reset")
    s3 = client("s3")
    for name in BUCKETS:
        bucket(s3, name)
    for n in range(1, 15):
        s3.put_object(Bucket="isoko-backups", Key=f"daily/{first - timedelta(n)}.dump", Body=b"dump")
    s3.put_object(Bucket="isoko-prices", Key="prices.csv", Body=b"prices")
    s3.put_object(Bucket="isoko-releases", Key="images/2026-10-30.json", Body=b"{}")
    for name in (STAGING, PRODUCTION):
        client("ssm").put_parameter(Name=name, Value="first", Type="String")
    client("secretsmanager").create_secret(Name=SECRET, SecretString="a made-up password")


def days(first, last):
    return [first + timedelta(n) for n in range((last - first).days + 1)]


def record_calls():
    furnish(FIRST)
    log = []
    clouds = {who: Cloud(who, log) for who in PROGRAMS}
    for day in days(FIRST, LAST):
        one_day(clouds, day)
    return log


def replay(log):
    """November and December once more: each program is a role with only the rights that its first 90 days used."""
    start = SPLIT + timedelta(1)
    furnish(start)
    before = [r for r in log if r["time"][:10] <= str(SPLIT)]
    iam, sts, again, clouds = client("iam"), client("sts"), [], {}
    trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": "sts:AssumeRole"}]}
    for who in PROGRAMS:
        role = iam.create_role(RoleName=who, AssumeRolePolicyDocument=json.dumps(trust))["Role"]["Arn"]
        mine = policy.least([r for r in before if r["who"] == who])
        for s in mine["Statement"]:                      # moto 5.2.7 compares the resource only for S3; the other
            if not s["Action"].startswith("s3:"):        # services ask for "*", so a narrow resource would always be refused
                s["Resource"] = "*"
        iam.put_role_policy(RoleName=who, PolicyName="least", PolicyDocument=json.dumps(mine))
        k = sts.assume_role(RoleArn=role, RoleSessionName=who)["Credentials"]
        clouds[who] = Cloud(who, again, (k["AccessKeyId"], k["SecretAccessKey"], k["SessionToken"]))
    moto("/moto-api/reset-auth", b"0")                   # from now on, moto checks the rights of every call
    for day in days(start, LAST):
        one_day(clouds, day)
    moto("/moto-api/reset-auth", b"inf")
    return again


def ways_to_lose():
    """A bucket with one backup of 1,000 bytes. One call each. What does somebody find who needs the backup?"""
    s3, key, body, out = client("s3"), "daily/2026-12-24.dump", b"x" * 1000, []
    ways = [
        ("delete it", "s3:DeleteObject", lambda b, v: s3.delete_object(Bucket=b, Key=key)),
        ("save an empty file with the same name", "s3:PutObject", lambda b, v: s3.put_object(Bucket=b, Key=key, Body=b"")),
        ("delete the bucket", "s3:DeleteBucket", lambda b, v: s3.delete_bucket(Bucket=b)),
        ("delete one version by its number", "s3:DeleteObjectVersion", lambda b, v: s3.delete_object(Bucket=b, Key=key, VersionId=v))]
    for versions in (False, True):
        for n, (name, action, act) in enumerate(ways):
            if action.endswith("Version") and not versions:
                continue
            b = f"try-{int(versions)}-{n}"
            bucket(s3, b)
            if versions:
                s3.put_bucket_versioning(Bucket=b, VersioningConfiguration={"Status": "Enabled"})
            version = s3.put_object(Bucket=b, Key=key, Body=body).get("VersionId")
            try:
                act(b, version)
                answer = "ok"
            except ClientError as e:
                answer = e.response["Error"]["Code"]
            try:
                size = s3.get_object(Bucket=b, Key=key)["ContentLength"]
            except ClientError:
                size = None
            kept = [v["Size"] for v in s3.list_object_versions(Bucket=b).get("Versions", [])]
            out.append({"way": name, "action": action, "versions": versions, "answer": answer, "size_after": size,
                        "can_come_back": len(body) in kept})
    return out


def main():
    server, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    began = time.time()
    with open(out / "server.log", "w", encoding="utf-8") as log:
        p = subprocess.Popen([server, "-H", "127.0.0.1", "-p", "8300"], stdout=log, stderr=log, env=dict(os.environ))
        try:
            for _ in range(120):
                try:
                    moto("/moto-api/reset")
                    break
                except OSError:
                    time.sleep(0.5)
            calls = record_calls()
            (out / "calls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in calls), encoding="utf-8", newline="\n")
            (out / "replay.json").write_text(json.dumps(replay(calls)), encoding="utf-8", newline="\n")
            (out / "lost.json").write_text(json.dumps(ways_to_lose(), indent=1), encoding="utf-8", newline="\n")
        finally:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True) if os.name == "nt" else p.terminate()
            p.wait()
    print(f"{len(calls)} calls, {time.time() - began:.0f} s")


if __name__ == "__main__":
    main()
