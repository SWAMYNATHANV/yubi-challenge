import json
import random
from decimal import Decimal as D, getcontext, localcontext

import pytest

from bond_engine.batch import price_batch
from bond_engine.engine import price_record

from helpers import at, err, ok, random_bonds, record


def test_dirty_equals_clean_plus_accrued_exactly():
    for rec in random_bonds(500, seed=1):
        p = ok(rec)["price"]
        assert D(p["clean"]) + D(p["accrued_interest"]) == D(p["dirty"])


def test_price_never_rises_with_yield():
    for rec in random_bonds(150, seed=2):
        prices = []
        for y in ("-0.02", "0", "0.03", "0.10", "0.40"):
            rec["market"]["yield"] = y
            prices.append(D(ok(rec)["price"]["dirty"]))
        assert prices == sorted(prices, reverse=True)


def test_principal_repaid_exactly_once_and_nothing_after_maturity():
    for rec in random_bonds(300, seed=3):
        rows = ok(rec)["cashflows"]
        assert [D(r["principal"]) for r in rows].count(D("1000.00")) == 1
        assert D(rows[-1]["principal"]) == D("1000.00")
        assert rows[-1]["accrual_end"] == rec["maturity_date"]
        assert all(D(r["coupon"]) >= 0 and r["accrual_end"] <= rec["maturity_date"] for r in rows)
        assert all(a["accrual_end"] == b["accrual_start"] for a, b in zip(rows, rows[1:]))


def test_yield_round_trip_recovers_input():
    converged = 0
    for rec in random_bonds(400, seed=4):
        first = ok(rec)
        clean = first["price"]["clean"]
        if not D("1") < D(clean) < D("100000"):
            continue
        y = rec["market"].pop("yield")
        rec["market"]["target_clean_price"] = clean
        solved = ok(rec)["solve"]
        assert solved["status"] == "CONVERGED"
        # Price is rounded to 8 dp, so the tolerance scales with 1/duration.
        duration = D(first["risk"]["modified_duration"])
        tolerance = D("2e-8") / max(duration * D(clean), D("1e-3"))
        assert abs(D(solved["value"]) - D(y)) <= tolerance
        converged += 1
    assert converged > 300


def test_unattainable_price_never_returns_a_yield():
    result = price_record(record(at(y="0.08", target_clean_price="0.000001"),
                                 maturity_date="2025-02-15"))
    assert result["solve"]["status"] == "NO_SOLUTION" and result["solve"]["value"] is None
    assert err(record(at(target_clean_price="0.000001"),
                      maturity_date="2025-02-15")) == "SOLVER_NO_SOLUTION"


def test_determinism_regardless_of_caller_decimal_context():
    rec = record(at("2025-05-05", y="0.0912"), day_count="ACT_365F")
    baseline = price_record(rec)
    with localcontext() as ctx:
        ctx.prec = 4
        assert price_record(rec) == baseline
        assert getcontext().prec == 4


def test_batch_is_isolated_order_independent_and_worker_independent():
    records = list(random_bonds(120, seed=5))
    records.insert(7, record(bond_id="BROKEN", day_count="NOPE"))
    serial = price_batch(records, workers=1)
    assert price_batch(records, workers=4) == serial
    shuffled = records[:]
    random.Random(9).shuffle(shuffled)
    by_id = {r["bond_id"]: r for r in price_batch(shuffled, workers=1)}
    assert by_id == {r["bond_id"]: r for r in serial}
    assert [price_record(r) for r in records] == serial


def test_duplicate_ids_reject_every_copy():
    out = price_batch([record(), record(coupon_rate="0.09"), record(bond_id="U")])
    assert [r["status"] for r in out] == ["ERROR", "ERROR", "OK"]


def test_fuzzed_records_never_raise():
    rng = random.Random(11)
    junk = [None, True, -1, 0, 3, 1e308, "", "x" * 200, "NaN", "Infinity", "1e999999",
            "-5", "2025-02-30", "9999-12-31", [], {}, [{}], ["x"], {"date": 1}]
    template = next(iter(random_bonds(1, seed=6)))
    keys = list(template) + ["amortization", "call_schedule", "holidays", "calendar",
                             "ex_coupon_days", "first_coupon_date", "surprise"]
    for _ in range(3000):
        rec = json.loads(json.dumps(template))
        for _ in range(rng.randint(1, 3)):
            target = rec["market"] if rng.random() < 0.3 and isinstance(rec.get("market"), dict) else rec
            key = rng.choice(list(target) + keys[-3:])
            target[key] = rng.choice(junk)
        out = price_record(rec)
        assert out["status"] == "OK" or out["error"]["code"] != "INTERNAL_ERROR", (rec, out)
    for bad in junk:
        assert price_record(bad)["status"] == "ERROR"
    assert err(record(bond_id="\ud800")) == "INVALID_FIELD"


@pytest.mark.parametrize("change,code", [
    ({"face_value": None}, "MISSING_FIELD"),
    ({"coupon_rate": "NaN"}, "INVALID_FIELD"),
    ({"maturity_date": "2025-01-15"}, "INVALID_FIELD"),
    ({"coupon_frequency": 3}, "UNSUPPORTED_CONVENTION"),
    ({"coupon_freq": 2}, "UNKNOWN_FIELD"),
    ({"currency": "rupee"}, "INVALID_FIELD"),
    ({"first_coupon_date": "2025-08-01"}, "INCONSISTENT_SCHEDULE"),
    ({"amortization": [{"date": "2026-02-01", "amount": "1"}]}, "INCONSISTENT_SCHEDULE"),
    ({"amortization": [{"date": "2026-01-15", "amount": "1000"}]}, "INCONSISTENT_SCHEDULE"),
    ({"market": {"settlement_date": "2030-01-15", "yield": "0.1"}}, "INVALID_FIELD"),
    ({"market": {"settlement_date": "2025-01-15"}}, "MISSING_FIELD"),
    ({"market": {"settlement_date": "2025-01-15", "yield": "-3"}}, "INVALID_FIELD"),
])
def test_invalid_terms_fail_with_a_code(change, code):
    rec = record()
    rec.update(change)
    assert err({k: v for k, v in rec.items() if v is not None}) == code
