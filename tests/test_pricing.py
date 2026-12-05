from decimal import Decimal as D

from helpers import at, ok, record


def test_par_bond_on_coupon_date_is_exactly_par():
    price = ok(record())["price"]
    assert price == {"dirty": "100.00000000", "clean": "100.00000000",
                     "accrued_interest": "0.00000000"}


def test_accrued_interest_between_coupons():
    result = ok(record(at("2025-04-15", y="0.08")))
    assert result["price"]["accrued_interest"] == "2.00000000"     # 90/360 x 8%


def test_settlement_on_coupon_date_excludes_that_coupon():
    rows = ok(record(at("2025-07-15", y="0.08")))["cashflows"]
    assert [r["status"] for r in rows[:2]] == ["PAST", "FUTURE"]


def test_zero_coupon_closed_form():
    result = ok(record(at(y="0.07"), bond_type="ZERO", coupon_rate=None, coupon_frequency=1))
    expected = D(100) / D("1.07") ** 5
    assert abs(D(result["price"]["dirty"]) - expected) < D("1e-7")


def test_continuous_compounding_zero():
    result = ok(record(at(y="0.07", compounding_frequency=0), bond_type="ZERO", coupon_rate=None))
    assert abs(D(result["price"]["dirty"]) - D(100) * D("-0.35").exp()) < D("1e-7")


def test_zero_yield_price_is_sum_of_flows():
    assert ok(record(at(y="0")))["price"]["dirty"] == "140.00000000"


def test_amortising_principal_and_price_unit():
    result = ok(record(at("2027-01-15", y="0.08"), amortization=[
        {"date": "2026-01-15", "amount": "250"}, {"date": "2028-01-15", "amount": "250"}]))
    assert result["outstanding_principal"] == "750.00"
    assert result["price"]["dirty"] == "100.00000000"      # par yield, per 100 outstanding
    assert sum(D(r["principal"]) for r in result["cashflows"]) == D("1000.00")


def test_floater_without_spread_prices_at_par_on_reset():
    curve = {"as_of": "2025-01-15", "points": [{"tenor_years": "1", "zero_rate": "0.05"},
                                               {"tenor_years": "5", "zero_rate": "0.07"}]}
    # The first fixing equals the curve's own simple forward for that period.
    import math
    t = (__import__("datetime").date(2025, 7, 15) - __import__("datetime").date(2025, 1, 15)).days
    fixing = (math.exp(0.05 * t / 365) - 1) / (t / 360)
    result = ok(record(at(curve=curve), bond_type="FLOATING", coupon_rate=None,
                       day_count="ACT_360", fixings=[{"date": "2025-01-15",
                                                      "rate": repr(fixing)}]))
    assert abs(D(result["price"]["dirty"]) - 100) < D("1e-6")


def test_floater_floor_and_cap():
    common = dict(bond_type="FLOATING", coupon_rate=None,
                  fixings=[{"date": "2025-01-15", "rate": "0.20"}])
    curve = {"as_of": "2025-01-15", "points": [{"tenor_years": "1", "zero_rate": "-0.02"}]}
    rows = ok(record(at(curve=curve), floor="0.01", cap="0.09", **common))["cashflows"]
    assert rows[0]["rate"] == "0.0900000000"
    assert rows[1]["rate"] == "0.0100000000"


def test_ex_coupon_gives_negative_accrued_and_drops_the_coupon():
    result = ok(record(at("2025-07-10", y="0.08"), ex_coupon_days=7))
    assert result["cashflows"][0]["status"] == "EX_COUPON"
    assert D(result["price"]["accrued_interest"]) < 0


def test_callable_premium_bond_yield_to_worst_is_first_call():
    result = ok(record(at(target_clean_price="108"),
                       call_schedule=[{"date": "2027-01-15", "price": "100"}]))
    analysis = result["redemption_analysis"]
    assert analysis["yield_to_worst"]["type"] == "CALL"
    assert D(analysis["yield_to_worst"]["yield"]) < D(result["solve"]["value"])


def test_call_analysis_uses_traded_price_and_reports_price_to_worst():
    calls = [{"date": "2027-01-15", "price": "100"}]
    result = ok(record(at(y="0.05", target_clean_price="100"), call_schedule=calls))
    assert result["redemption_analysis"]["yield_basis_dirty_price"] == "100.00000000"
    worst = result["redemption_analysis"]["price_to_worst"]
    assert worst["type"] == "CALL" and D(worst["dirty_price"]) < D(result["price"]["dirty"])


def test_z_spread_round_trip():
    curve = {"as_of": "2025-01-15", "compounding_frequency": 2,
             "points": [{"tenor_years": "1", "zero_rate": "0.06"},
                        {"tenor_years": "10", "zero_rate": "0.07"}]}
    priced = ok(record(at(curve=curve, z_spread="0.0125")))
    solved = ok(record(at(curve=curve, target_clean_price=priced["price"]["clean"])))
    assert abs(D(solved["solve"]["value"]) - D("0.0125")) < D("1e-8")


def test_duration_and_convexity_match_finite_differences():
    def dirty(y):
        return D(ok(record(at("2025-03-03", y=y)))["price"]["dirty"])
    up, mid, down, h = dirty("0.0901"), dirty("0.09"), dirty("0.0899"), D("0.0001")
    risk = ok(record(at("2025-03-03", y="0.09")))["risk"]
    assert abs((down - up) / (2 * h * mid) - D(risk["modified_duration"])) < D("1e-5")
    assert abs((up + down - 2 * mid) / (h * h * mid) - D(risk["convexity"])) < D("1e-1")


def test_30_360_settlement_on_31st_uses_period_minus_elapsed():
    """Regression: counting settlement->coupon directly gave 15/360 instead of 14/360."""
    result = ok(record(at("2037-12-31", y="0.01656"), coupon_rate="0.13505", coupon_frequency=12,
                       issue_date="2021-02-15", maturity_date="2039-02-15"))
    first_future = next(r for r in result["cashflows"] if r["status"] == "FUTURE")
    assert first_future["time_years"] == "0.0388888889"          # 14/360
    assert abs(D(result["price"]["clean"]) - D("113.16522422")) < D("1e-7")
