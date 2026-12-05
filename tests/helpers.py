import random
from datetime import date, timedelta

from bond_engine.engine import price_record


def record(market=None, **terms):
    base = {"bond_id": "T", "currency": "INR", "face_value": "1000", "coupon_rate": "0.08",
            "issue_date": "2025-01-15", "maturity_date": "2030-01-15", "coupon_frequency": 2,
            "day_count": "30_360_BOND", "business_day_convention": "UNADJUSTED",
            "market": market or {"settlement_date": "2025-01-15", "yield": "0.08"}}
    base.update(terms)
    return {k: v for k, v in base.items() if v is not None}


def at(settlement="2025-01-15", **kw):
    if "y" in kw:
        kw["yield"] = kw.pop("y")
    return {"settlement_date": settlement, **kw}


def ok(rec):
    result = price_record(rec)
    assert result["status"] == "OK", result.get("error")
    return result


def err(rec):
    result = price_record(rec)
    assert result["status"] == "ERROR", result
    return result["error"]["code"]


def random_bonds(count, seed, **fixed):
    """Seeded generator of valid fixed-rate bonds (reproducible stress input)."""
    rng = random.Random(seed)
    for i in range(count):
        issue = date(rng.randint(2015, 2025), rng.randint(1, 12), rng.randint(1, 28))
        maturity = issue + timedelta(days=rng.randint(200, 30 * 365))
        settle = issue + timedelta(days=rng.randint(0, (maturity - issue).days - 1))
        terms = {"bond_id": f"R{i}", "coupon_rate": f"{rng.uniform(0, 0.2):.6f}",
                 "issue_date": issue.isoformat(), "maturity_date": maturity.isoformat(),
                 "coupon_frequency": rng.choice([1, 2, 4, 12]),
                 "day_count": rng.choice(["ACT_360", "ACT_365F", "30_360_BOND", "30E_360",
                                          "ACT_ACT_ISDA", "ACT_ACT_ICMA"])}
        terms.update(fixed)
        yield record(at(settle.isoformat(), y=f"{rng.uniform(-0.01, 0.25):.6f}"), **terms)
