"""
Builds the data files of Cloud and DevOps Labs from downloads kept outside the repository.

    python -I projects/cloud-devops/tools/build_data.py "<...>/analytics/cloud" courses/cloud-devops-labs/data

Reads (each in its own folder under analytics/cloud):
  wfp/wfp_food_prices_rwa.csv          WFP, Rwanda - Food Prices (HDX), CC BY-IGO 3.0, downloaded 24 December 2026
  secrepo/access.log.2026-11-DD.gz     SecRepo, www.secrepo.com/self.logs, CC BY 4.0, downloaded 24 December 2026
  google/common-crawlers.json          Google, IP ranges of its common crawlers (created 2026-12-23)
  certs/certificates.json              certificate chains recorded from public servers (record_certs.py)
and from this project: isoko_core.py (copied as the course kit), the recording of version 1.0.0 in logs/1.0.0
(replay.py, 24 December 2026: the log of Lab 1, with the two bugs that 1.0.1 fixed) and the server log of 1.0.1.

Writes prices.csv, access_log.txt, google_crawlers.json, certificates.json, isoko_kit.py, isoko_log.txt, client_log.txt,
isoko_log_fixed.txt.
"""
from __future__ import annotations

import csv
import gzip
import json
import shutil
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
FIRST_MONTH, LAST_DAY = "2020-01", "2026-08"
LOG_DAYS = [f"2026-11-{d}" for d in range(15, 22)]          # one week; the file of the 20th is empty at the source


def prices(src: Path, out: Path) -> None:
    rows = []
    with open(src / "wfp" / "wfp_food_prices_rwa.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            month = r["date"][:7]
            if r["pricetype"] != "Retail" or not FIRST_MONTH <= month <= LAST_DAY:
                continue
            rows.append([month, r["admin1"], r["admin2"], r["market"], r["commodity"], r["unit"], r["price"]])
    rows.sort(key=lambda r: (r[0], r[3], r[4]))
    with open(out / "prices.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["month", "province", "district", "market", "item", "unit", "price_rwf"])
        w.writerows(rows)
    print(f"prices.csv: {len(rows):,} prices, {len({r[3] for r in rows})} markets, {len({r[4] for r in rows})} items")


def access_log(src: Path, out: Path) -> None:
    lines = 0
    with open(out / "access_log.txt", "w", encoding="utf-8", newline="\n") as w:
        for day in LOG_DAYS:
            path = src / "secrepo" / f"access.log.{day}.gz"
            if path.stat().st_size == 0:                     # 2026-11-20: SecRepo published an empty file
                print(f"  {day}: empty at the source")
                continue
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
                for line in f:
                    w.write(line.rstrip("\r\n") + "\n")
                    lines += 1
    print(f"access_log.txt: {lines:,} lines, {(out / 'access_log.txt').stat().st_size / 1e6:.2f} MB")


def certificates(src: Path, out: Path) -> None:
    data = json.loads((src / "certs" / "certificates.json").read_text(encoding="utf-8"))
    keep = {"recorded": data["recorded"],
            "how": "Python ssl module (get_verified_chain): the chain that Python built and checked for each server, "
                   "leaf first, up to a root that the recording computer trusts",
            "servers": [{"host": s["host"], "tls": s["tls"], "chain": s["chain"]} for s in data["servers"]]}
    (out / "certificates.json").write_text(json.dumps(keep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"certificates.json: {len(keep['servers'])} servers, recorded {keep['recorded']}")


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    prices(src, out)
    access_log(src, out)
    shutil.copyfile(src / "google" / "common-crawlers.json", out / "google_crawlers.json")
    print("google_crawlers.json: copied as delivered")
    certificates(src, out)
    shutil.copyfile(PROJECT / "isoko_core.py", out / "isoko_kit.py")
    print("isoko_kit.py: copy of isoko_core.py")
    for version, name, target in (("1.0.0", "isoko_log.txt", "isoko_log.txt"), ("1.0.0", "client_log.txt", "client_log.txt"),
                                  ("1.0.1", "isoko_log.txt", "isoko_log_fixed.txt")):     # Lab 1: before and after the fix
        log = PROJECT / "logs" / version / name
        shutil.copyfile(log, out / target)
        print(f"{target}: {sum(1 for _ in open(log, encoding='utf-8')):,} lines recorded by replay.py with Isoko {version}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
