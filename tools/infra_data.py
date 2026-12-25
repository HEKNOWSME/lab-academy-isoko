"""
Lab 11: writes isoko_infra.json, console_changes.csv and tofu_runs.json.

    python tools/infra_data.py <recording of record_tofu.py> <course data folder>

Isoko's infrastructure, its state and the 16 changes by hand are invented for the lab. The list `fixed` is from AWS's
CloudFormation documentation ("Update requires: Replacement"), read on 25 December 2026. tofu_runs.json is a real recording.
"""
import copy
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infra import translate  # noqa: E402

recording, out = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
TAGS = {"env": "production", "project": "isoko"}
NET = "@network.main"
code = {
    "network.main": {"range": "10.30.0.0/16"},
    "gateway.main": {"network": NET},
    "subnet.public-a": {"network": NET, "range": "10.30.0.0/24"},
    "subnet.app-a": {"network": NET, "range": "10.30.10.0/24"},
    "subnet.data-a": {"network": NET, "range": "10.30.20.0/24"},
    "subnet.data-b": {"network": NET, "range": "10.30.21.0/24"},
    "group.front": {"network": NET, "description": "front", "rules": [{"port": 443, "from": "0.0.0.0/0"}]},
    "group.app": {"network": NET, "description": "app", "rules": [{"port": 8000, "from": "@group.front"}]},
    "group.data": {"network": NET, "description": "data", "rules": [{"port": 5432, "from": "@group.app"}]},
    "password.database": {"length": 24},
    "database.prices": {"size": "db.t4g.micro", "gigabytes": 20, "encrypted": False, "group": "@group.data",
                        "subnets": ["@subnet.data-a", "@subnet.data-b"], "password": "@password.database"},
    "machine.front": {"size": "t4g.nano", "image": "debian-12", "subnet": "@subnet.public-a", "group": "@group.front"},
    "machine.isoko": {"size": "t4g.small", "image": "debian-12", "subnet": "@subnet.app-a", "group": "@group.app"},
    "address.front": {"machine": "@machine.front"},
    "address.nat": {},
    "nat.main": {"subnet": "@subnet.public-a", "address": "@address.nat"},
    "bucket.photos": {"bucket": "isoko-photos", "versions": False},
    "bucket.backups": {"bucket": "isoko-backups", "versions": True},
}
for values in code.values():
    values["tags"] = dict(TAGS)
short = {"network": "net", "gateway": "gw", "subnet": "sub", "group": "sg", "password": "pw", "database": "db", "machine": "vm",
         "address": "ip", "nat": "nat", "bucket": "bkt"}
ids = {name: f"{short[name.split('.')[0]]}-{100 + n}" for n, name in enumerate(code)}
state = {name: {"id": ids[name], "values": copy.deepcopy(values)} for name, values in code.items()}
world = {ids[name]: translate(values, {"@" + n: i for n, i in ids.items()}) for name, values in copy.deepcopy(code).items()}

# What people did by hand since the last run, and what was never in the code
world[ids["group.data"]]["rules"].append({"port": 5432, "from": "0.0.0.0/0"})
world[ids["machine.isoko"]]["size"] = "t4g.medium"
world["disk-201"] = {"gigabytes": 100, "tags": {"Name": "import-try-disk"}}
world["vm-202"] = {"size": "t4g.small", "tags": {"Name": "isoko-staging"}}
world["disk-203"] = {"gigabytes": 20, "tags": {"Name": "isoko-staging-disk"}}

# The proposal: versions for the photos, an encrypted database, a bucket for reports, and no NAT any more (Lab 10)
proposal = copy.deepcopy(code)
del proposal["nat.main"], proposal["address.nat"]
proposal["bucket.photos"]["versions"] = True
proposal["database.prices"]["encrypted"] = True
proposal["bucket.reports"] = {"bucket": "isoko-reports", "versions": False}

fixed = {"network": ["range"], "subnet": ["network", "range"], "group": ["network", "description"], "database": ["encrypted", "subnets"],
         "machine": ["image", "subnet"], "bucket": ["bucket"], "nat": ["subnet", "address"]}
lines = [f' "{name}": {json.dumps(value)}' if name not in ("code", "proposal", "state", "world") else
         f' "{name}": {{\n' + ",\n".join(f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in value.items()) + "\n }"
         for name, value in {"written": "25 December 2026, for the lab. Everything here is invented, except the list `fixed`.",
                             "fixed_from": "AWS CloudFormation template reference, properties with 'Update requires: Replacement', read on 25 December 2026",
                             "fixed": fixed, "code": code, "proposal": proposal, "state": state, "world": world}.items()]
(out / "isoko_infra.json").write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")

# 16 changes that somebody made by hand in 90 days. (day, clock, hours until somebody took it back or None, what)
MADE = [(2, "10:20", 0.5, "group.data: port 5432 open for everybody"), (5, "16:40", 2.0, "machine.isoko: larger, for an import"),
        (9, "09:15", 0.75, "group.app: port 8000 open for one address"), (13, "19:30", 14.0, "group.front: port 22 open for everybody"),
        (17, "11:05", 0.4, "group.data: port 5432 open for everybody"), (22, "14:50", 5.0, "bucket.photos: public, for a demo"),
        (26, "08:30", 1.5, "machine.isoko: larger, a slow morning"), (31, "17:45", 63.0, "group.data: port 5432 open for everybody"),
        (36, "13:10", 0.6, "group.front: port 22 open for one address"), (41, "15:25", 26.0, "database.prices: no backups during an import"),
        (47, "20:10", 1.0, "machine.isoko: another image, then back"), (53, "10:55", 150.0, "group.app: port 8000 open for everybody"),
        (60, "12:35", 3.0, "bucket.photos: public, for a demo"), (68, "21:20", 9.0, "group.front: port 22 open for everybody"),
        (75, "09:40", None, "machine.isoko: larger, it was slow again"), (83, "18:15", None, "group.data: port 5432 open for everybody")]
start = datetime(2026, 9, 27)
with open(out / "console_changes.csv", "w", encoding="utf-8", newline="") as f:
    rows = csv.writer(f, lineterminator="\n")
    rows.writerow(["made", "taken_back", "what"])
    for day, clock, hours, what in MADE:
        made = start + timedelta(days=day - 1, hours=int(clock[:2]), minutes=int(clock[3:]))
        rows.writerow([made.isoformat(sep=" ", timespec="minutes"), (made + timedelta(hours=hours)).isoformat(sep=" ", timespec="minutes") if hours else "", what])

(out / "tofu_runs.json").write_text(json.dumps(recording, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
for file in ("isoko_infra.json", "console_changes.csv", "tofu_runs.json"):
    print(file, (out / file).stat().st_size)
