"""Reproducible benchmarks. Usage: python benchmarks/run_benchmarks.py [--out FILE]"""
import argparse
import json
import os
import platform
import random
import resource
import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bond_engine.batch import price_batch          # noqa: E402
from bond_engine.engine import price_record        # noqa: E402

SEED = 2026


def bond(i, years, freq, market_kind="yield", issue=date(2025, 1, 15), day_count="ACT_365F"):
    maturity = issue.replace(year=issue.year + years)
    market = {"settlement_date": "2026-03-10"}
    market.update({"yield": "0.081"} if market_kind == "yield" else {"target_clean_price": "98.4"})
    return {"bond_id": f"B{i}", "currency": "INR", "face_value": "1000", "coupon_rate": "0.075",
            "issue_date": issue.isoformat(), "maturity_date": maturity.isoformat(),
            "coupon_frequency": freq, "day_count": day_count, "market": market}


def mixed_batch(size):
    rng = random.Random(SEED)
    records = []
    for i in range(size):
        issue = date(2020, 1, 1) + timedelta(days=rng.randrange(1800))
        if issue.day > 28:
            issue = issue.replace(day=28)
        records.append(bond(i, rng.randint(7, 30), rng.choice([1, 2, 4]),
                            "price" if rng.random() < 0.25 else "yield", issue,
                            rng.choice(["ACT_365F", "30_360_BOND", "ACT_ACT_ICMA"])))
    return records


def latency(record, runs):
    for _ in range(50):
        price_record(record)
    samples = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        result = price_record(record)
        samples.append((time.perf_counter_ns() - start) / 1e6)
    assert result["status"] == "OK", result
    q = statistics.quantiles(samples, n=100)
    return {"runs": runs, "p50_ms": round(q[49], 3), "p95_ms": round(q[94], 3),
            "p99_ms": round(q[98], 3)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out")
    parser.add_argument("--batch", type=int, default=5000)
    args = parser.parse_args()
    cpu = platform.processor()
    try:
        cpu = next(line.split(":", 1)[1].strip() for line in open("/proc/cpuinfo")
                   if line.startswith("model name"))
    except (OSError, StopIteration):
        pass
    report = {"environment": {"python": platform.python_version(), "platform": platform.platform(),
                              "cpu": cpu, "logical_cpus": os.cpu_count()},
              "seed": SEED, "latency": {}, "batch": {}}
    for name, record in (("5y_semiannual_from_yield", bond(0, 5, 2)),
                         ("5y_semiannual_solve_ytm", bond(0, 5, 2, "price")),
                         ("30y_monthly_from_yield", bond(0, 30, 12)),
                         ("30y_monthly_solve_ytm", bond(0, 30, 12, "price"))):
        report["latency"][name] = latency(record, 2000 if "5y" in name else 400)
    records = mixed_batch(args.batch)
    baseline = None
    for workers in sorted({1, 2, os.cpu_count() or 1}):
        times = []
        for _ in range(3):
            start = time.perf_counter()
            results = price_batch(records, workers)
            times.append(time.perf_counter() - start)
        assert all(r["status"] == "OK" for r in results)
        baseline = baseline or results
        assert results == baseline, "parallel results differ from serial"
        seconds = statistics.median(times)
        report["batch"][f"workers_{workers}"] = {"bonds": len(records), "median_seconds": round(seconds, 3),
                                                 "bonds_per_second": round(len(records) / seconds)}
    report["peak_rss_mb_parent"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n")


if __name__ == "__main__":
    main()
