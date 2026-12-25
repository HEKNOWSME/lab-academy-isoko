"""
One day of the Azure Functions Trace 2019, made small for Lab 9 of the course:

    python tools/read_trace.py <folder>                 read the public archive from GitHub (about 62 MB of its 143 MB are enough)
    python tools/read_trace.py <folder> --raw <folder>  the three files of day 1 are here already, as .csv.gz

It writes app_days.csv and isoko_day.csv into the folder and keeps nothing else. No library is needed.

Source: "Azure Functions Trace 2019", Azure Public Dataset, https://github.com/Azure/AzurePublicDataset (data: CC BY 4.0).
Shahrad and others, "Serverless in the Wild", USENIX ATC 2020. All names in the data are hashes; this program drops them.
"""
from __future__ import annotations

import csv
import gzip
import io
import sys
import tarfile
import urllib.request
from collections import defaultdict
from pathlib import Path

ARCHIVE = ("https://github.com/Azure/AzurePublicDataset/releases/download/dataset-functions-2019/"
           "azurefunctions_dataset2019_azurefunctions-dataset2019.tar.xz")
DAY = "d01"
APPS = 1000                                              # services in app_days.csv
LIKE_ISOKO = "cde6e515"                                  # chosen by hand: quiet at night, busy in the day, only web calls


def day_files(raw: Path | None):
    """(kind, text file) for the memory, duration and invocation files of the day, in this order."""
    if raw:
        for path in sorted(raw.glob(f"*{DAY}.csv.gz")):
            yield path.name.split("_")[0], gzip.open(path, "rt", encoding="utf-8", newline="")
        return
    request = urllib.request.Request(ARCHIVE, headers={"User-Agent": "course-data-builder"})
    with urllib.request.urlopen(request, timeout=120) as reply, tarfile.open(fileobj=reply, mode="r|xz") as archive:
        found = 0
        for member in archive:
            if f"{DAY}.csv" in member.name:
                yield member.name.split("_")[0], io.TextIOWrapper(archive.extractfile(member), encoding="utf-8", newline="")
                found += 1
                if found == 3:                           # the rest of the archive is other days
                    return


def main() -> None:
    out = Path(sys.argv[1])
    raw = Path(sys.argv[sys.argv.index("--raw") + 1]) if "--raw" in sys.argv else None
    memory, time, count = {}, defaultdict(float), defaultdict(int)
    calls, other = {}, set()                             # app -> 1,440 counts; apps with another trigger than http
    functions = total = 0
    for kind, text in day_files(raw):
        rows = csv.reader(text)
        head = next(rows)
        for row in rows:
            app = row[1]
            if kind == "app":
                memory[app] = float(row[head.index("AverageAllocatedMb")])
            elif kind == "function":
                n = int(row[head.index("Count")])
                time[app] += float(row[head.index("Average")]) * n
                count[app] += n
            else:
                functions += 1
                minutes = [int(x) for x in row[4:]]
                total += sum(minutes)
                if row[3] != "http":
                    other.add(app)
                    calls.setdefault(app, None)
                elif calls.get(app):
                    calls[app] = [a + b for a, b in zip(calls[app], minutes)]
                else:
                    calls[app] = minutes
    web = sorted(app for app, minutes in calls.items() if app not in other)
    print(f"{functions:,} functions of {len(calls):,} services, {total:,} calls; {len(web):,} services have only web calls")
    with open(out / "app_days.csv", "w", encoding="utf-8", newline="\n") as f:
        f.write("service,minute,calls\n")
        for number, app in enumerate(web[:APPS], 1):     # the order of the hashes: a random choice that stays the same
            f.writelines(f"{number},{m},{n}\n" for m, n in enumerate(calls[app]) if n)
    isoko, = [app for app in web if app.startswith(LIKE_ISOKO)]
    with open(out / "isoko_day.csv", "w", encoding="utf-8", newline="\n") as f:
        f.write("minute,calls\n")
        f.writelines(f"{m},{n}\n" for m, n in enumerate(calls[isoko]))
    print(f"the service that plays Isoko: {sum(calls[isoko]):,} calls, {time[isoko] / count[isoko]:.1f} ms on average, "
          f"{memory.get(isoko, 0):.0f} MB")
    for name in ("app_days.csv", "isoko_day.csv"):
        print(f"{name}: {(out / name).stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
