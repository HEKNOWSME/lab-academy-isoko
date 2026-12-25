"""Lab 6: can a wrong price have the status 200? Eight threads ask Isoko without its lock, as fast as they can, for 25 seconds,
and every answer is compared with the right one. The questions come at random moments, so each run finds other examples.

    python tools/wrong_answers.py

On 25 December 2026: 69,258 questions, 1,537 answers with status 200 and a wrong price or month.
"""
import csv
import random
import sys
import threading
from contextlib import nullcontext
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import isoko_core  # noqa: E402

PRICES = HERE / "prices.csv"


def ask(isoko, pair):
    answer = isoko.prices(*pair)
    return answer.status, (answer.body.get("month"), answer.body.get("price_rwf"))


def main() -> None:
    sys.setswitchinterval(1e-5)                                   # change between threads often: the bug shows sooner
    good, bad = (isoko_core.Isoko.from_csv(str(PRICES)) for _ in range(2))
    bad.lock = nullcontext()
    with open(PRICES, encoding="utf-8", newline="") as f:
        pairs = sorted({(r["market"], r["item"]) for r in csv.DictReader(f)})
    right = {p: ask(good, p) for p in pairs}
    asked, wrong, stop = [0] * 8, [], threading.Event()

    def work(n):
        rng = random.Random(n)
        while not stop.is_set():
            pair = rng.choice(pairs)
            asked[n] += 1
            try:
                status, got = ask(bad, pair)
            except Exception:                                     # these become server errors: every rule sees them
                continue
            if status == 200 and got != right[pair][1]:
                wrong.append((pair, got, right[pair][1]))
    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    stop.wait(25)
    stop.set()
    for t in threads:
        t.join()
    print(f"{sum(asked):,} questions, {len(wrong):,} answers with status 200 and a wrong price or month")
    for pair, got, want in wrong[:5]:
        print(f"  {pair[1]} in {pair[0]}: got {got}, right {want}")


if __name__ == "__main__":
    main()
