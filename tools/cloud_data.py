"""
Builds the data files of Labs 7 and 8 of the course:

    python tools/cloud_data.py <analytics/cloud> <course data folder> [file ...]

    cloud_calls.json      1,143 calls of Isoko's five cloud programs in an invented calendar (tools/record_cloud.py)
    cloud_rights.json     three policies for the pipeline, the trust rules and tokens of Lab 7 (all written for the lab), the things
                          in Isoko's invented account, the names of all actions of five AWS services (AWS's Service Reference),
                          and seven tries to lose a backup on a pretend cloud
    isoko_network.json    Isoko's planned network (written for the lab) and AWS's prices for a NAT gateway on 25 December 2026
    photo_links.json      upload links made by boto3 with made-up keys, and what the pretend cloud answered (tools/record_storage.py)
    public_bucket.json    what a stranger got from our own pretend public bucket (tools/record_storage.py)

It reads labs78/recording and labs78/docs in the first folder.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

A = "123456789012"                                       # the invented account number of the pretend cloud
SSM, SECRET = f"arn:aws:ssm:af-south-1:{A}:parameter", f"arn:aws:secretsmanager:af-south-1:{A}:secret:isoko/production/database-a1b2c3"
IMAGES = [f"{SSM}/isoko/staging/image", f"{SSM}/isoko/production/image"]


def s3(*paths):
    return [f"arn:aws:s3:::{p}" for p in paths]


def allow(sid, action, resource, effect="Allow", **more):
    return {"Sid": sid, "Effect": effect, "Action": action, "Resource": resource, **more}


def document(*statements):
    return {"Version": "2012-10-17", "Statement": list(statements)}


POLICIES = {
    "today": document(allow("Everything", "*", "*")),
    "halfway": document(
        allow("AllBuckets", "s3:*", s3("isoko-*")[0]),
        allow("Settings", "ssm:*", "*"),
        allow("KeepBackups", "s3:Delete*", s3("isoko-backups/*")[0], effect="Deny")),
    "small": document(
        allow("Releases", ["s3:PutObject", "s3:GetObject"], s3("isoko-releases/images/*")[0]),
        allow("FindReleases", "s3:ListBucket", s3("isoko-releases")[0]),
        allow("ImageToRun", ["ssm:GetParameter", "ssm:PutParameter"], IMAGES))}

QUESTIONS = [
    ("save a new release", "s3:PutObject", s3("isoko-releases/images/2026-12-22.json")[0]),
    ("find the older releases", "s3:ListBucket", s3("isoko-releases")[0]),
    ("say which image production runs", "ssm:PutParameter", IMAGES[1]),
    ("delete a backup", "s3:DeleteObject", s3("isoko-backups/daily/2026-12-24.dump")[0]),
    ("save an empty file over a backup", "s3:PutObject", s3("isoko-backups/daily/2026-12-24.dump")[0]),
    ("make a bucket public", "s3:PutBucketPolicy", s3("isoko-photos")[0]),
    ("read the password of the database", "secretsmanager:GetSecretValue", SECRET),
    ("make a new key for a new user", "iam:CreateAccessKey", f"arn:aws:iam::{A}:user/somebody")]

THINGS = {                                               # what is in the account, by the kind that AWS's list names
    "bucket": s3("isoko-prices", "isoko-photos", "isoko-logs", "isoko-backups", "isoko-releases"),
    "object": s3("isoko-prices/prices.csv", "isoko-prices/archive/2026-11.csv", "isoko-photos/2026/12-23-board-1.jpg",
                 "isoko-logs/server/2026-12-23.jsonl", "isoko-backups/daily/2026-12-24.dump", "isoko-backups/monthly/2026-12.dump",
                 "isoko-releases/images/2026-12-22.json"),
    "parameter": IMAGES, "Secret": [SECRET],
    "role": [f"arn:aws:iam::{A}:role/{r}" for r in ("isoko-server", "isoko-backup", "isoko-prices", "isoko-rotation")],
    "user": [f"arn:aws:iam::{A}:user/pipeline", f"arn:aws:iam::{A}:user/engineer"]}

ISSUER = "token.actions.githubusercontent.com"
AUD = {f"{ISSUER}:aud": "sts.amazonaws.com"}


def trust(sid, kind, sub):
    condition = {"StringEquals": dict(AUD)}
    condition.setdefault(kind, {})[f"{ISSUER}:sub"] = sub
    return document({"Sid": sid, "Effect": "Allow", "Principal": {"Federated": f"arn:aws:iam::{A}:oidc-provider/{ISSUER}"},
                     "Action": "sts:AssumeRoleWithWebIdentity", "Condition": condition})


OURS = "repo:your-union@123456/isoko@456789"
TRUST = {"copied from an old guide": trust("OldGuide", "StringEquals", "repo:your-union/isoko:environment:production"),
         "everything that starts with us": trust("OurName", "StringLike", "repo:your-union*"),
         "the whole repository": trust("Repository", "StringLike", OURS + ":*"),
         "only the job `production`": trust("Production", "StringEquals", OURS + ":environment:production")}
TOKENS = [["our job `production`", f"{OURS}:environment:production", "sts.amazonaws.com"],
          ["our job, token for another service", f"{OURS}:environment:production", "another-service"],
          ["a pull request in our repository", f"{OURS}:pull_request", "sts.amazonaws.com"],
          ["another branch", f"{OURS}:ref:refs/heads/try-something", "sts.amazonaws.com"],
          ["another repository of the union", "repo:your-union@123456/website@555555:environment:production", "sts.amazonaws.com"],
          ["a stranger who took our old name", "repo:your-union@999999/isoko@888888:environment:production", "sts.amazonaws.com"],
          ["a stranger with a similar name", "repo:your-union-rw@777777/isoko@666666:environment:production", "sts.amazonaws.com"]]


def actions(docs: Path) -> list:
    """Every action: name, level, and the kinds of things it works on, from AWS's own machine-readable list."""
    rows = []
    for service in ("iam", "s3", "secretsmanager", "ssm", "sts"):
        for a in json.loads((docs / f"ref_{service}.json").read_text(encoding="utf-8"))["Actions"]:
            is_ = a["Annotations"]["Properties"]
            level = ("rights" if is_["IsPermissionManagement"] else "change" if is_["IsWrite"] else "read")
            rows.append([f"{service}:{a['Name']}", level, [r["Name"] for r in a.get("Resources", [])]])
    return rows


def lines(path: Path) -> list:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def cloud_calls(cloud: Path) -> dict:
    keep = ("time", "who", "service", "call", "on", "from")
    return {"recorded": "25 December 2026, boto3 1.45.8 against moto 5.2.7 on 127.0.0.1",
            "invented": "the calendar, the account number and all names; the calls are what the programs really sent",
            "calls": [{k: c[k] for k in keep if k in c} for c in lines(cloud / "labs78/recording/calls.jsonl")]}


def cloud_rights(cloud: Path) -> dict:
    again = json.loads((cloud / "labs78/recording/replay.json").read_text(encoding="utf-8"))
    return {"written": "25 December 2026. Policies, trust rules, tokens and the account are invented for the lab.",
            "policies": POLICIES, "questions": QUESTIONS, "things": THINGS, "trust": TRUST, "tokens": TOKENS,
            "actions_from": "AWS Service Reference, servicereference.us-east-1.amazonaws.com, read on 25 December 2026",
            "actions": actions(cloud / "labs78/docs"),
            "replay": {"calls": len(again), "refused": [[c["time"], c["who"], c["call"], c["on"]] for c in again if c["answer"] == "AccessDenied"]},
            "lost": json.loads((cloud / "labs78/recording/lost.json").read_text(encoding="utf-8"))}


NETWORK = {
    "network": "10.30.0.0/16",                           # not the office's 10.20.0.0/22 of Lab 2: two networks that meet must not overlap
    "subnets": {"public-a": {"network": "10.30.0.0/24", "table": "public"}, "public-b": {"network": "10.30.1.0/24", "table": "public"},
                "app-a": {"network": "10.30.10.0/24", "table": "app"}, "app-b": {"network": "10.30.11.0/24", "table": "app"},
                "data-a": {"network": "10.30.20.0/24", "table": "data"}, "data-b": {"network": "10.30.21.0/24", "table": "data"}},
    "tables": {"public": [["10.30.0.0/16", "local"], ["0.0.0.0/0", "internet"]],
               "app": [["10.30.0.0/16", "local"], ["0.0.0.0/0", "nat"], ["192.0.2.0/24", "storage door"]],
               "data": [["10.30.0.0/16", "local"]]},
    "groups": {"front": [{"port": 443, "from": "0.0.0.0/0"}], "app": [{"port": 8000, "from": "group front"}],
               "data": [{"port": 5432, "from": "group app"}]},
    "machines": {"front": {"address": "10.30.0.10", "public": "203.0.113.10", "group": "front"},
                 "isoko": {"address": "10.30.10.10", "group": "app"}, "database": {"address": "10.30.20.10", "group": "data"}},
    "outside": {"phone": "198.51.100.7", "library site": "198.51.100.200", "storage": "192.0.2.20"}}


def isoko_network(cloud: Path) -> dict:
    """The prices that AWS's pricing page loads, for four regions, in dollars."""
    def load(name):
        raw = (cloud / f"labs78/docs/{name}.json").read_bytes()
        return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)["regions"]
    nat, vpc = load("nat"), load("vpcunits")
    prices = {region: {"nat_hour": float(nat[region]["Hourly charge for NAT Gateways"]["price"]),
                       "nat_gb": float(nat[region]["Charge for per GB data processed by NatGateways"]["price"]),
                       "address_hour": float(vpc[region]["Hourly charge for In use Public IPv4 Addresses per Hrs"]["price"])}
              for region in ("Africa (Cape Town)", "EU (Frankfurt)", "US East (Ohio)")}
    return {"written": "25 December 2026, for the lab. The public addresses are from the ranges that RFC 5737 keeps for examples.",
            **NETWORK, "prices_from": "the price data of https://aws.amazon.com/vpc/pricing/, read on 25 December 2026, US dollars", "prices": prices}


def photo_links(cloud: Path) -> dict:
    made = json.loads((cloud / "labs78/recording/links.json").read_text(encoding="utf-8"))
    return {"note": "All keys are made up. `example` is the test case that AWS prints in its own documentation (S3, query string authentication).",
            "example": {"address": "https://examplebucket.s3.amazonaws.com/test.txt", "key_id": "AKIAIOSFODNN7EXAMPLE",
                        "secret": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "region": "us-east-1", "time": "20130524T000000Z", "seconds": 86400,
                        "signature": "aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"},
            **made, "pretend_cloud": json.loads((cloud / "labs78/recording/pretend.json").read_text(encoding="utf-8"))}


def public_bucket(cloud: Path) -> dict:
    return {"recorded": "25 December 2026, our own pretend bucket on 127.0.0.1. Photos, times, phone and agent are invented.",
            **json.loads((cloud / "labs78/recording/public.json").read_text(encoding="utf-8"))}


FILES = {"cloud_calls.json": cloud_calls, "cloud_rights.json": cloud_rights, "isoko_network.json": isoko_network,
         "photo_links.json": photo_links, "public_bucket.json": public_bucket}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    cloud, data = Path(sys.argv[1]), Path(sys.argv[2])
    for name in sys.argv[3:] or FILES:
        made = FILES[name](cloud)
        text = "{\n" + ",\n".join(f" {json.dumps(k)}: " + (json.dumps(v, ensure_ascii=False) if name != "cloud_calls.json" or k != "calls"
                                  else "[\n  " + ",\n  ".join(json.dumps(c) for c in v) + "\n ]") for k, v in made.items()) + "\n}\n"
        (data / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"{name}: {len(text.encode()) / 1000:.1f} kB")


if __name__ == "__main__":
    main()
