"""
The prices of Labs 9 and 10, from AWS's public price lists for Cape Town. No account and no login:

    python tools/read_prices.py <prices.json>                   about 11 MB of lists, reduced to one small file
    python tools/read_prices.py <prices.json> --keep <folder>   keep the lists there, and use the ones that are there already

Each price is found by its usage type (the name that also stands on the bill), and the first tier is taken unless the program
says something else. When a name fits no price, or two different prices, the program stops.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

REGION, PLACE = "af-south-1", "Africa (Cape Town)"
LISTS = f"https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{{}}/current/{REGION}/index.{{}}"
MACHINES = "https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ec2-ondemand-without-sec-sel/Africa%20(Cape%20Town)/Linux/index.json"
DISKS = "https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/ebs.json"      # EC2's own price list has 184 MB
NAT = "https://b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/ec2/USD/current/natgateway.json"
SOURCES = {name: LISTS.format(name, "json") for name in ("AWSLambda", "AmazonECS", "AmazonCloudWatch", "AmazonS3", "AWSELB", "AmazonVPC", "AWSDataTransfer")}
SOURCES |= {"AmazonRDS": LISTS.format("AmazonRDS", "csv"), "machines": MACHINES, "disks": DISKS, "nat": NAT}

# our name: (list, usage type, operation or None, start of the tier)
WANTED = {
    "function_gb_second": ("AWSLambda", "AFS1-Lambda-GB-Second-ARM", None, "0"),
    "function_request": ("AWSLambda", "AFS1-Request-ARM", None, "0"),
    "function_kept_ready_gb_second": ("AWSLambda", "AFS1-Lambda-Provisioned-Concurrency-ARM", None, "0"),
    "function_ready_work_gb_second": ("AWSLambda", "AFS1-Lambda-Provisioned-GB-Second-ARM", None, "0"),
    "container_cpu_hour": ("AmazonECS", "AFS1-Fargate-ARM-vCPU-Hours:perCPU", None, "0"),
    "container_gb_hour": ("AmazonECS", "AFS1-Fargate-ARM-GB-Hours", None, "0"),
    "balancer_hour": ("AWSELB", "AFS1-LoadBalancerUsage", "LoadBalancing:Application", "0"),
    "balancer_unit_hour": ("AWSELB", "AFS1-LCUUsage", "LoadBalancing:Application", "0"),
    "address_hour": ("AmazonVPC", "AFS1-PublicIPv4:InUseAddress", None, "0"),
    "idle_address_hour": ("AmazonVPC", "AFS1-PublicIPv4:IdleAddress", None, "0"),
    "private_door_hour": ("AmazonVPC", "AFS1-VpcEndpoint-Hours", "VpcEndpoint", "0"),
    "log_gb": ("AmazonCloudWatch", "AFS1-DataProcessing-Bytes", "PutLogEvents", "0"),
    "log_kept_gb_month": ("AmazonCloudWatch", "AFS1-TimedStorage-ByteHrs", None, "0"),
    "file_gb_month": ("AmazonS3", "AFS1-TimedStorage-ByteHrs", None, "0"),
    "file_save": ("AmazonS3", "AFS1-Requests-Tier1", None, "0"),
    "file_read": ("AmazonS3", "AFS1-Requests-Tier2", None, "0"),
    "out_gb": ("AWSDataTransfer", "AFS1-DataTransfer-Out-Bytes", None, "0"),
}
FREE = {                                                 # what costs nothing each month, from the same lists (group "Global")
    "function_gb_seconds": ("AWSLambda", "Global-Lambda-GB-Second"), "function_requests": ("AWSLambda", "Global-Request"),
    "log_gb": ("AmazonCloudWatch", "Global-DataProcessing-Bytes"), "log_kept_gb_month": ("AmazonCloudWatch", "Global-TimedStorage-ByteHrs"),
    "out_gb": ("AWSDataTransfer", "Global-DataTransfer-Out-Bytes")}


def one(name, values):
    if len(set(values)) != 1:
        raise SystemExit(f"{name}: expected one price, found {sorted(set(values))}")
    return values[0]


def main() -> None:
    keep = Path(sys.argv[sys.argv.index("--keep") + 1]) if "--keep" in sys.argv else None

    def text(name):
        path = keep / f"{name}.txt" if keep else None
        if path and path.exists():
            return path.read_text(encoding="utf-8")
        request = urllib.request.Request(SOURCES[name], headers={"User-Agent": "course-data-builder"})
        with urllib.request.urlopen(request, timeout=120) as reply:
            body = reply.read()
        body = (gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body).decode("utf-8")     # some lists come packed, asked or not
        if path:
            path.write_text(body, encoding="utf-8")
        return body

    lists = {name: json.loads(text(name)) for name in SOURCES if name not in ("AmazonRDS",)}

    def tiers(source, usage, operation=None):
        """Every tier of one usage type: (from, to, unit, dollars)."""
        found = set()
        for sku, product in lists[source]["products"].items():
            about = product["attributes"]
            if about.get("usagetype") == usage and (operation is None or about.get("operation") == operation):
                for term in lists[source]["terms"]["OnDemand"].get(sku, {}).values():
                    for p in term["priceDimensions"].values():
                        found.add((p["beginRange"], p["endRange"], p["unit"], float(p["pricePerUnit"]["USD"])))
        return found

    prices, units = {}, {}
    for name, (source, usage, operation, start) in WANTED.items():
        prices[name], units[name] = one(name, [(t[3], t[2]) for t in tiers(source, usage, operation) if t[0] == start])
    prices["out_gb_tiers"] = sorted([float(a), None if b == "Inf" else float(b), p] for a, b, _, p in tiers("AWSDataTransfer", "AFS1-DataTransfer-Out-Bytes"))
    free = {name: one(name, [float(t[1]) for t in tiers(*where) if t[3] == 0]) for name, where in FREE.items()}
    for row in lists["machines"]["regions"][PLACE].values():
        if row["Instance Type"] in ("t4g.nano", "t4g.micro", "t4g.small", "t4g.medium"):
            prices[f"machine_hour {row['Instance Type']}"] = float(row["price"])
    prices["disk_gb_month"] = float(lists["disks"]["regions"][PLACE]["Storage General Purpose gp3 GB Mo"]["price"])
    prices["snapshot_gb_month"] = float(lists["disks"]["regions"][PLACE]["Storage Snapshot Amazon S3 GB Mo"]["price"])
    nat = lists["nat"]["regions"][PLACE]
    prices["nat_hour"] = float(nat["Hourly charge for NAT Gateways"]["price"])
    prices["nat_gb"] = float(nat["Charge for per GB data processed by NatGateways"]["price"])
    rows = csv.reader(text("AmazonRDS").splitlines())
    about = [next(rows) for _ in range(5)]
    database = [dict(zip(head, row)) for head in [next(rows)] for row in rows]
    prices["database_hour db.t4g.micro"] = float(one("database", [r["PricePerUnit"] for r in database if r["Instance Type"] == "db.t4g.micro"
        and r["Database Engine"] == "PostgreSQL" and r["Deployment Option"] == "Single-AZ" and r["TermType"] == "OnDemand"]))
    prices["database_gb_month"] = float(one("database disk", [r["PricePerUnit"] for r in database if r["Volume Type"] == "General Purpose-GP3"
        and r["Product Family"] == "Database Storage" and r["Database Engine"] == "PostgreSQL" and r["Deployment Option"] == "Single-AZ"]))
    published = {name: made["publicationDate"][:10] for name, made in lists.items() if "publicationDate" in made}
    published |= {"AmazonRDS": about[2][1][:10], "machines and disks": lists["machines"]["manifest"]["hawkFilePublicationDate"][:10]}
    lines = ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in prices.items())
    Path(sys.argv[1]).write_text(
        f'{{\n "read": "{date.today()}", "region": "{PLACE}", "currency": "USD, without tax",\n "published": {json.dumps(published)},\n'
        f' "free_each_month": {json.dumps(free)},\n "prices": {{\n{lines}\n }}\n}}\n', encoding="utf-8", newline="\n")
    print(Path(sys.argv[1]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
