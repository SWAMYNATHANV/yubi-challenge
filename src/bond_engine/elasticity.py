"""Price elasticity of demand: arc (midpoint) and log-log OLS with uncertainty."""
import csv
import math
from collections import defaultdict

from .errors import BondError

CONFIDENCE = 0.95


def _betacf(a, b, x):
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 10_000):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 + num * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-15:
            return h
    return h


def _t_two_sided_p(t, df):
    x = df / (df + t * t)
    if x >= 1.0:
        return 1.0
    a, b = df / 2.0, 0.5
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1 - x) / b


def t_critical(df, confidence=CONFIDENCE):
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _t_two_sided_p(mid, df) > 1 - confidence else (lo, mid)
    return (lo + hi) / 2


def estimate(observations) -> dict:
    """observations: iterable of (price, quantity). Order does not matter."""
    data = sorted((float(p), float(q)) for p, q in observations)
    for p, q in data:
        if not (math.isfinite(p) and math.isfinite(q)):
            raise BondError("INVALID_OBSERVATION", "price and quantity must be finite")
        if p <= 0 or q < 0:
            raise BondError("INVALID_OBSERVATION",
                            f"price must be > 0 and quantity >= 0, got ({p}, {q})")
    warnings = ["observational estimate: price and quantity may be jointly determined, "
                "so this is not evidence of a causal demand response"]

    by_price = defaultdict(list)
    for p, q in data:
        by_price[p].append(q)
    levels = [(p, math.fsum(qs) / len(qs)) for p, qs in sorted(by_price.items())]
    if len(levels) < 2:
        raise BondError("INSUFFICIENT_DATA", "need at least two distinct prices")

    arcs = []
    for (p0, q0), (p1, q1) in zip(levels, levels[1:]):
        value = None
        if q0 + q1 > 0:
            value = ((q1 - q0) / ((q0 + q1) / 2)) / ((p1 - p0) / ((p0 + p1) / 2))
        arcs.append({"from_price": p0, "to_price": p1,
                     "elasticity": None if value is None else round(value, 8)})

    positive = [(math.log(p), math.log(q)) for p, q in data if q > 0]
    excluded = len(data) - len(positive)
    if excluded:
        warnings.append(f"{excluded} zero-quantity observation(s) excluded from log-log fit "
                        "(this can bias the slope towards zero)")
    result = {"observations": len(data), "distinct_prices": len(levels),
              "arc_midpoint": arcs, "log_log": None, "warnings": warnings}

    n = len(positive)
    if n < 3 or len({x for x, _ in positive}) < 2:
        warnings.append("log-log fit needs >= 3 positive-quantity observations at >= 2 prices")
        return result
    mx = math.fsum(x for x, _ in positive) / n
    my = math.fsum(y for _, y in positive) / n
    sxx = math.fsum((x - mx) ** 2 for x, _ in positive)
    sxy = math.fsum((x - mx) * (y - my) for x, y in positive)
    syy = math.fsum((y - my) ** 2 for _, y in positive)
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [y - intercept - slope * x for x, y in positive]
    sse = math.fsum(r * r for r in residuals)
    variance = sse / (n - 2)
    se = math.sqrt(variance / sxx)
    margin = t_critical(n - 2) * se

    outliers = []
    for (x, y), r in zip(positive, residuals):
        leverage = 1 / n + (x - mx) ** 2 / sxx
        if n > 3 and 1 - leverage > 1e-12:
            # Externally studentised: the point is left out of its own error estimate.
            loo = (sse - r * r / (1 - leverage)) / (n - 3)
            if loo > 1e-20 and abs(r) / math.sqrt(loo * (1 - leverage)) > 3:
                outliers.append({"price": round(math.exp(x), 8), "quantity": round(math.exp(y), 8)})
    if outliers:
        warnings.append(f"{len(outliers)} possible outlier(s) flagged but not removed")
    if n < 10:
        warnings.append(f"small sample (n={n}); interval is wide and assumption-sensitive")
    if slope - margin <= 0 <= slope + margin:
        warnings.append("confidence interval includes zero")
    if slope > 0:
        warnings.append("positive slope: check for demand shifts or reverse causality")

    result["log_log"] = {
        "elasticity": round(slope, 8), "intercept": round(intercept, 8),
        "standard_error": round(se, 8), "confidence_level": CONFIDENCE,
        "confidence_interval": [round(slope - margin, 8), round(slope + margin, 8)],
        "r_squared": None if syy == 0 else round(1 - sse / syy, 8),
        "sample_size": n, "possible_outliers": outliers,
        "classification": "ELASTIC" if abs(slope) > 1 else "INELASTIC",
    }
    return result


def estimate_from_csv(path) -> dict:
    """CSV columns: series_id,price,quantity. A bad series does not affect the others."""
    series, errors = defaultdict(list), {}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not {"series_id", "price", "quantity"} <= set(reader.fieldnames or ()):
            raise BondError("INVALID_CSV", "header must contain series_id,price,quantity")
        for line, row in enumerate(reader, start=2):
            key = (row["series_id"] or "").strip()
            try:
                series[key].append((float(row["price"]), float(row["quantity"])))
            except (TypeError, ValueError):
                errors.setdefault(key, f"line {line}: price/quantity is not numeric")
    out = {}
    for key in sorted(set(series) | set(errors)):
        try:
            if key in errors:
                raise BondError("INVALID_OBSERVATION", errors[key])
            out[key] = {"status": "OK", **estimate(series[key])}
        except (BondError, OverflowError) as exc:
            error = exc.to_dict() if isinstance(exc, BondError) else {"code": "NUMERIC_FAILURE"}
            out[key] = {"status": "ERROR", "error": error}
    return out
