"""
Builds the data files of Labs 9 and 10 of the course:

    python tools/compute_data.py <analytics/cloud/labs910> <course data folder>

    app_days.csv, isoko_day.csv   one day of web services (tools/read_trace.py; Azure Functions Trace 2019, CC BY 4.0)
    cloud_prices.json             AWS's prices for Cape Town (tools/read_prices.py)
    cold_starts.json              cold and warm starts on our laptop (tools/time_cold_start.py)
    bill_2026-11.csv              Isoko's first bill: real prices, invented usage (this file)
    bill_plan.json                what the union planned, and the questions of each day (this file)

The bill has one line for each resource and day. Its column names are from FOCUS, the open format for cloud bills (version 1.5).
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

HOURS, DAYS = 24, 30                                     # November has 30 days, so 720 hours
QUESTIONS = 26_901                                       # the day of the service that plays Isoko (isoko_day.csv)
WEEK = (1.15, 1.0, 1.05, 1.0, 1.25, 1.1, 0.45)           # Monday to Sunday: invented, with an average of 1
ANSWER_KB = 0.5                                          # one answer of /prices (0.32 kB on average) with its headers
PHOTOS_FROM, PHOTO_SHARE, PHOTO_MB = 12, 5, 2.1          # from 12 November, one question in five also loads a photo, in full size
NAT_GB = 20                                              # updates and other traffic of the private servers in a month (Lab 8)
OURS, TEST = {"project": "isoko", "env": "production"}, {"project": "isoko", "env": "staging"}


def bill(price: dict, free: dict) -> tuple[list, list]:
    """All lines, and the questions of each day."""
    lines, questions, sent = [], [], 0.0

    def line(day, service, resource, quantity, unit, dollars, tags=None):
        lines.append({"ChargePeriodStart": f"2026-11-{day:02}", "ServiceName": service, "ResourceId": resource, "PricingQuantity": round(quantity, 6),
                      "PricingUnit": unit, "ListUnitPrice": dollars, "BilledCost": round(quantity * dollars, 6), "Tags": json.dumps(tags or {})})

    for day in range(1, DAYS + 1):
        asked = round(QUESTIONS * WEEK[date(2026, 11, day).weekday()])
        questions.append(asked)
        line(day, "Machines", "front", HOURS, "hours", price["machine_hour t4g.micro"], OURS)
        line(day, "Machines", "isoko", HOURS, "hours", price["machine_hour t4g.small"], OURS)
        line(day, "Database", "database", HOURS, "hours", price["database_hour db.t4g.micro"], OURS)
        line(day, "Database", "database-disk", 20 / DAYS, "GB-months", price["database_gb_month"], OURS)
        line(day, "Disks", "front-disk", 20 / DAYS, "GB-months", price["disk_gb_month"], OURS)
        line(day, "Disks", "isoko-disk", 20 / DAYS, "GB-months", price["disk_gb_month"], OURS)
        line(day, "Storage", "photos-and-backups", 10 / DAYS, "GB-months", price["file_gb_month"], OURS)
        line(day, "Network", "nat-gateway", HOURS, "hours", price["nat_hour"])
        line(day, "Network", "nat-gateway-traffic", NAT_GB / DAYS, "GB", price["nat_gb"])
        line(day, "Network", "public-address-front", HOURS, "hours", price["address_hour"])
        line(day, "Network", "public-address-nat", HOURS, "hours", price["address_hour"])
        if day >= 3:                                     # a colleague tried an import on a big disk, and removed only the machine
            line(day, "Disks", "import-try-disk", 100 / DAYS, "GB-months", price["disk_gb_month"])
        if day >= 10:                                    # a second Isoko for a test; it never stopped
            line(day, "Machines", "isoko-staging", HOURS, "hours", price["machine_hour t4g.small"], TEST)
            line(day, "Disks", "isoko-staging-disk", 20 / DAYS, "GB-months", price["disk_gb_month"], TEST)
        out = asked * ANSWER_KB / 1e6 + (asked / PHOTO_SHARE * PHOTO_MB / 1e3 if day >= PHOTOS_FROM else 0)
        paid = max(0.0, sent + out - free["out_gb"]) - max(0.0, sent - free["out_gb"])       # the first 100 GB of a month are free
        sent += out
        for gb, dollars, name in ((out - paid, 0.0, "traffic-out-free"), (paid, price["out_gb"], "traffic-out")):
            if gb > 0:
                line(day, "Traffic to the internet", name, gb, "GB", dollars)
        line(day, "Logs", "isoko-log", asked * 0.22 / 1e6, "GB", 0.0, OURS)                   # 0.22 kB a line; 5 GB are free
    return lines, questions


def plan(price: dict) -> dict:
    """What the union wrote on paper before it started: only the things that everybody thinks of."""
    month = HOURS * DAYS
    return {"front": month * price["machine_hour t4g.micro"], "isoko": month * price["machine_hour t4g.small"],
            "database": month * price["database_hour db.t4g.micro"], "database-disk": 20 * price["database_gb_month"],
            "front-disk": 20 * price["disk_gb_month"], "isoko-disk": 20 * price["disk_gb_month"], "photos-and-backups": 10 * price["file_gb_month"]}


def main() -> None:
    source, data = Path(sys.argv[1]), Path(sys.argv[2])
    for name, target in (("app_days.csv",) * 2, ("isoko_day.csv",) * 2, ("prices.json", "cloud_prices.json"), ("cold_starts.json",) * 2):
        shutil.copyfile(source / name, data / target)
    made = json.loads((source / "prices.json").read_text(encoding="utf-8"))
    lines, questions = bill(made["prices"], made["free_each_month"])
    with open(data / "bill_2026-11.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, list(lines[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)
    first = date(2026, 11, 1)
    out = {"note": "Invented for the lab: the usage, the plan and the questions of each day. The prices are real (cloud_prices.json).",
           "plan": {k: round(v, 2) for k, v in plan(made["prices"]).items()},
           "questions": {str(first + timedelta(i)): n for i, n in enumerate(questions)}}
    (data / "bill_plan.json").write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in out.items()) + "\n}\n", encoding="utf-8", newline="\n")
    print(f"plan {sum(out['plan'].values()):.2f}, bill {sum(x['BilledCost'] for x in lines):.2f} dollars, {len(lines)} lines, {sum(questions):,} questions")


if __name__ == "__main__":
    main()
