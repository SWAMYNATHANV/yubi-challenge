"""Regenerates the synthetic sample inputs. All data here is illustrative."""
import json
from pathlib import Path

HERE = Path(__file__).parent
CURVE = {"as_of": "2026-01-15", "compounding_frequency": 0, "points": [
    {"tenor_years": "0.25", "zero_rate": "0.0640"}, {"tenor_years": "1", "zero_rate": "0.0665"},
    {"tenor_years": "3", "zero_rate": "0.0690"}, {"tenor_years": "5", "zero_rate": "0.0712"},
    {"tenor_years": "10", "zero_rate": "0.0735"}]}


def bond(bond_id, market, **terms):
    base = {"bond_id": bond_id, "currency": "INR", "face_value": "1000", "coupon_rate": "0.075",
            "issue_date": "2025-01-01", "maturity_date": "2030-01-01", "coupon_frequency": 2,
            "day_count": "ACT_365F", "business_day_convention": "FOLLOWING",
            "calendar": "WEEKEND_ONLY", "market": market}
    base.update(terms)
    return {k: v for k, v in base.items() if v is not None}


def m(**kw):
    return {"settlement_date": "2026-01-15", **kw}


BONDS = [
    bond("FIXED-SEMI", m(**{"yield": "0.08"})),
    bond("YTM-FROM-PRICE", m(target_clean_price="98.25"), day_count="30_360_BOND"),
    bond("ICMA-LONG-STUB", m(**{"yield": "0.071"}), day_count="ACT_ACT_ICMA",
         issue_date="2025-02-10", first_coupon_date="2026-01-01"),
    bond("ZERO-5Y", m(**{"yield": "0.072"}), bond_type="ZERO", coupon_rate=None,
         coupon_frequency=1, day_count="ACT_ACT_ISDA"),
    bond("AMORTISING-QTR", m(**{"yield": "0.092"}), coupon_rate="0.095", coupon_frequency=4,
         amortization=[{"date": f"{y}-01-01", "amount": "200"} for y in (2027, 2028, 2029)]),
    bond("FLOATER-CURVE", m(curve=CURVE), bond_type="FLOATING", coupon_rate=None, spread="0.0120",
         coupon_frequency=4, day_count="ACT_360", business_day_convention="MODIFIED_FOLLOWING",
         fixings=[{"date": "2026-01-01", "rate": "0.0650"}]),
    bond("CALLABLE-YTW", m(target_clean_price="103.50"), coupon_rate="0.09",
         day_count="30E_360",
         call_schedule=[{"date": "2028-01-01", "price": "101"},
                        {"date": "2029-01-01", "price": "100.5"}]),
    bond("CURVE-Z-SPREAD", m(curve=CURVE, target_clean_price="99.10"), calendar="CUSTOM",
         holidays=["2026-01-26", "2026-08-15", "2027-01-26"]),
    bond("EX-COUPON-MONTHLY", {"settlement_date": "2026-01-28", "yield": "0.0825"},
         coupon_frequency=12, ex_coupon_days=7, end_of_month=True,
         issue_date="2025-01-31", maturity_date="2028-01-31"),
    bond("BAD-CONVENTION", m(**{"yield": "0.08"}), day_count="ACT_364"),
]


def demand_rows():
    rows = ["series_id,price,quantity"]
    for series, prices, quantities in (
        ("FIXED-SEMI", [97, 98, 99, 100, 101, 102, 103, 104, 97.5, 100.5, 101.5, 103.5],
         [1405, 1330, 1262, 1180, 1121, 1065, 1004, 958, 1371, 1160, 1088, 983]),
        ("ZERO-5Y", [68, 69, 70, 71, 72], [520, 505, 498, 486, 470]),
    ):
        rows += [f"{series},{p},{q}" for p, q in zip(prices, quantities)]
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    (HERE / "sample_bonds.json").write_text(json.dumps({"bonds": BONDS}, indent=2) + "\n")
    (HERE / "sample_demand.csv").write_text(demand_rows())
