"""Command-line interface."""
import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from .batch import price_batch
from .elasticity import estimate_from_csv
from .errors import BondError

MAX_INPUT_BYTES = 200 * 1024 * 1024


def load_records(path) -> list:
    """Accept {"bonds": [...]} or a bare list. Decimals are never routed through float."""
    path = Path(path)
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise BondError("INPUT_TOO_LARGE", f"{path} exceeds {MAX_INPUT_BYTES} bytes")

    def unique_keys(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            raise BondError("INVALID_JSON", "duplicate key in a JSON object")
        return dict(pairs)

    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal,
                          object_pairs_hook=unique_keys)
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, BondError):
            raise
        raise BondError("INVALID_JSON", f"{path}: {exc}") from None
    if isinstance(data, dict):
        data = data.get("bonds")
    if not isinstance(data, list):
        raise BondError("INVALID_JSON", 'expected a list or {"bonds": [...]}')
    return data


def summary_table(results) -> str:
    head = (f"{'BOND':<22}{'STATUS':<8}{'CLEAN':>14}{'ACCRUED':>12}{'DIRTY':>14}"
            f"{'SOLVED':>12}{'DURATION':>10}")
    lines = [head, "-" * len(head)]
    for r in results:
        name = str(r.get("bond_id"))[:21]
        if r["status"] != "OK":
            lines.append(f"{name:<22}ERROR   {r['error']['code']}: {r['error']['message']}")
            continue
        p, solve, risk = r["price"], r.get("solve"), r.get("risk") or {}
        solved = f"{float(solve['value']):.6%}" if solve and solve["value"] else "-"
        duration = risk.get("modified_duration") or risk.get("effective_duration")
        lines.append(f"{name:<22}{'OK':<8}{float(p['clean']):>14.6f}"
                     f"{float(p['accrued_interest']):>12.6f}{float(p['dirty']):>14.6f}"
                     f"{solved:>12}{(f'{float(duration):.4f}' if duration else '-'):>10}")
    return "\n".join(lines)


def elasticity_table(results) -> str:
    lines = [f"{'SERIES':<22}{'N':>5}{'ELASTICITY':>13}{'95% CI':>24}{'R^2':>8}"]
    lines.append("-" * len(lines[0]))
    for name, r in results.items():
        if r["status"] != "OK" or not r["log_log"]:
            reason = r["error"]["message"] if r["status"] != "OK" else "log-log fit unavailable"
            lines.append(f"{name:<22}{reason}")
            continue
        fit = r["log_log"]
        lo, hi = fit["confidence_interval"]
        r2 = "-" if fit["r_squared"] is None else f"{fit['r_squared']:.4f}"
        lines.append(f"{name:<22}{fit['sample_size']:>5}{fit['elasticity']:>13.4f}"
                     f"{f'[{lo:.4f}, {hi:.4f}]':>24}{r2:>8}")
    return "\n".join(lines)


def _write(path, payload):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="bond-engine",
                                     description="Deterministic bond pricing engine")
    sub = parser.add_subparsers(dest="command", required=True)
    price = sub.add_parser("price", help="value bonds from a JSON file")
    price.add_argument("--input", required=True)
    price.add_argument("--output", help="write full JSON results here")
    price.add_argument("--workers", type=int, default=1, help="0 = all CPUs")
    price.add_argument("--json", action="store_true", help="print JSON instead of a table")
    price.add_argument("--strict", action="store_true", help="exit 1 if any record fails")
    elast = sub.add_parser("elasticity", help="estimate demand elasticity from CSV")
    elast.add_argument("--input", required=True)
    elast.add_argument("--output")
    elast.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.command == "price":
            if args.workers < 0:
                parser.error("--workers must be >= 0")
            results = price_batch(load_records(args.input), args.workers)
            payload = {"results": results}
            table = summary_table
        else:
            results = estimate_from_csv(args.input)
            payload = {"elasticity": results}
            table = elasticity_table
        if args.output:
            _write(args.output, payload)
        print(json.dumps(payload, indent=2) if args.json else table(results))
    except (BondError, OSError, UnicodeDecodeError) as exc:
        print(json.dumps({"status": "ERROR", "error": getattr(
            exc, "to_dict", lambda: {"code": "IO_ERROR", "message": str(exc)})()}),
            file=sys.stderr)
        return 2
    if args.command == "price" and args.strict and any(r["status"] != "OK" for r in results):
        return 1
    return 0
