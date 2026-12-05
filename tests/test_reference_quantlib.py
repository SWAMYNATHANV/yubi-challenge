"""Differential tests against QuantLib, an independent implementation (test-only)."""
import random
from datetime import date, timedelta

import pytest

from bond_engine.daycount import year_fraction
from bond_engine.elasticity import estimate

from helpers import at, ok, record

ql = pytest.importorskip("QuantLib")
scipy_stats = pytest.importorskip("scipy.stats")


def qd(d):
    return ql.Date(d.day, d.month, d.year)


@pytest.mark.parametrize("name,counter", [
    ("ACT_360", lambda: ql.Actual360()),
    ("ACT_365F", lambda: ql.Actual365Fixed()),
    ("30_360_BOND", lambda: ql.Thirty360(ql.Thirty360.BondBasis)),
    ("30E_360", lambda: ql.Thirty360(ql.Thirty360.EurobondBasis)),
    ("ACT_ACT_ISDA", lambda: ql.ActualActual(ql.ActualActual.ISDA)),
])
def test_day_counts_match(name, counter):
    rng, dc = random.Random(3), counter()
    for _ in range(5000):
        d1 = date(1990, 1, 1) + timedelta(days=rng.randrange(30000))
        d2 = d1 + timedelta(days=rng.randrange(4000))
        assert float(year_fraction(name, d1, d2)) == pytest.approx(
            dc.yearFraction(qd(d1), qd(d2)), abs=1e-12), (d1, d2)


@pytest.mark.parametrize("name", ["ACT_365F", "ACT_360", "30_360_BOND", "ACT_ACT_ICMA"])
def test_prices_accrued_and_duration_match(name):
    rng = random.Random(21)
    for _ in range(300):
        freq = rng.choice([1, 2, 4, 12])
        issue = date(rng.randint(2018, 2024), rng.randint(1, 12), 15)
        maturity = date(issue.year + rng.randint(2, 20), issue.month, 15)
        settle = issue + timedelta(days=rng.randrange((maturity - issue).days - 40))
        coupon, y = round(rng.uniform(0, 0.15), 5), round(rng.uniform(0.001, 0.18), 5)

        schedule = ql.Schedule(qd(issue), qd(maturity), ql.Period(12 // freq, ql.Months),
                               ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
                               ql.DateGeneration.Backward, False)
        dc = {"ACT_365F": ql.Actual365Fixed(), "ACT_360": ql.Actual360(),
              "30_360_BOND": ql.Thirty360(ql.Thirty360.BondBasis),
              "ACT_ACT_ICMA": ql.ActualActual(ql.ActualActual.ISMA, schedule)}[name]
        bond = ql.FixedRateBond(0, 100.0, schedule, [coupon], dc)
        ql.Settings.instance().evaluationDate = qd(settle)
        rate = ql.InterestRate(y, dc, ql.Compounded, freq)

        result = ok(record(at(settle.isoformat(), y=str(y)), coupon_rate=str(coupon),
                           issue_date=issue.isoformat(), maturity_date=maturity.isoformat(),
                           coupon_frequency=freq, day_count=name))
        context = (issue, maturity, settle, freq, coupon, y)
        assert float(result["price"]["clean"]) == pytest.approx(
            ql.BondFunctions.cleanPrice(bond, rate, qd(settle)), abs=1e-7), context
        assert float(result["price"]["accrued_interest"]) == pytest.approx(
            bond.accruedAmount(qd(settle)), abs=1e-7), context
        assert float(result["risk"]["modified_duration"]) == pytest.approx(
            ql.BondFunctions.duration(bond, rate, ql.Duration.Modified, qd(settle)),
            abs=1e-6), context
        assert float(result["risk"]["convexity"]) == pytest.approx(
            ql.BondFunctions.convexity(bond, rate, qd(settle)), rel=1e-6), context


def test_regression_matches_scipy():
    rng = random.Random(8)
    rows = [(p, 3000 * p ** -1.3 * rng.uniform(0.9, 1.1)) for p in range(80, 121, 2)]
    fit = estimate(rows)["log_log"]
    import math
    ref = scipy_stats.linregress([math.log(p) for p, _ in rows], [math.log(q) for _, q in rows])
    half = scipy_stats.t.ppf(0.975, len(rows) - 2) * ref.stderr
    assert fit["elasticity"] == pytest.approx(ref.slope, abs=1e-8)
    assert fit["standard_error"] == pytest.approx(ref.stderr, abs=1e-8)
    assert fit["confidence_interval"][0] == pytest.approx(ref.slope - half, abs=1e-7)


@pytest.mark.parametrize("name", ["30_360_BOND", "30E_360", "ACT_365F"])
def test_month_end_settlements_match(name):
    """Adversarial dates for non-additive conventions: month-end settlement and coupons."""
    rng = random.Random(77)
    counter = {"30_360_BOND": ql.Thirty360(ql.Thirty360.BondBasis),
               "30E_360": ql.Thirty360(ql.Thirty360.EurobondBasis),
               "ACT_365F": ql.Actual365Fixed()}[name]
    for _ in range(600):
        freq = rng.choice([1, 2, 4, 12])
        day = rng.choice([15, 28, 30, 31])
        month = rng.choice([1, 3, 5, 7, 8, 10, 12])
        issue = date(rng.randint(2018, 2024), month, day if day <= 31 else 28)
        maturity = date(issue.year + rng.randint(2, 15), month, day)
        year, m = rng.randint(issue.year + 1, maturity.year - 1), rng.randint(1, 12)
        settle = date(year, m, 28) + timedelta(days=rng.randrange(5))
        schedule = ql.Schedule(qd(issue), qd(maturity), ql.Period(12 // freq, ql.Months),
                               ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
                               ql.DateGeneration.Backward, False)
        bond = ql.FixedRateBond(0, 100.0, schedule, [0.09], counter)
        ql.Settings.instance().evaluationDate = qd(settle)
        rate = ql.InterestRate(0.07, counter, ql.Compounded, freq)
        result = ok(record(at(settle.isoformat(), y="0.07"), coupon_rate="0.09",
                           issue_date=issue.isoformat(), maturity_date=maturity.isoformat(),
                           coupon_frequency=freq, day_count=name))
        assert float(result["price"]["dirty"]) == pytest.approx(
            ql.BondFunctions.cleanPrice(bond, rate, qd(settle)) + bond.accruedAmount(qd(settle)),
            abs=1e-7), (issue, maturity,
                                                                            settle, freq)


@pytest.mark.parametrize("name", ["ACT_365F", "30_360_BOND", "ACT_ACT_ICMA"])
@pytest.mark.parametrize("basis", ["UNADJUSTED", "PAYMENT"])
def test_stubs_and_rolled_payment_dates_match(name, basis):
    rng = random.Random(5)
    for _ in range(200):
        freq = rng.choice([1, 2, 4])
        step = 12 // freq
        maturity = date(rng.randint(2032, 2040), rng.randint(1, 12), 15)
        issue = date(2024, rng.randint(1, 12), rng.randint(1, 27))        # irregular first period
        settle = issue + timedelta(days=rng.randrange(1500))
        schedule = ql.Schedule(qd(issue), qd(maturity), ql.Period(step, ql.Months),
                               ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
                               ql.DateGeneration.Backward, False)
        dc = {"ACT_365F": ql.Actual365Fixed(),
              "30_360_BOND": ql.Thirty360(ql.Thirty360.BondBasis),
              "ACT_ACT_ICMA": ql.ActualActual(ql.ActualActual.ISMA, schedule)}[name]
        calendar = ql.WeekendsOnly() if basis == "PAYMENT" else ql.NullCalendar()
        bond = ql.FixedRateBond(0, 100.0, schedule, [0.085], dc, ql.Following, 100.0,
                                ql.Date(), calendar)
        ql.Settings.instance().evaluationDate = qd(settle)
        rate = ql.InterestRate(0.09, dc, ql.Compounded, freq)
        result = ok(record(at(settle.isoformat(), y="0.09", discount_date_basis=basis),
                           coupon_rate="0.085", issue_date=issue.isoformat(),
                           maturity_date=maturity.isoformat(), coupon_frequency=freq,
                           day_count=name, business_day_convention="FOLLOWING"
                           if basis == "PAYMENT" else "UNADJUSTED"))
        # Skip the weekend gap where accrual has ended but payment is still pending
        # (documented difference in cash-flow entitlement).
        if any(r["accrual_end"] <= settle.isoformat() < r["payment_date"]
               for r in result["cashflows"]):
            continue
        if name == "ACT_ACT_ICMA" and result["cashflows"][-1]["payment_date"] > maturity.isoformat():
            continue          # QuantLib cannot evaluate ICMA past its schedule end
        context = (issue, maturity, settle, freq)
        assert float(result["price"]["accrued_interest"]) == pytest.approx(
            bond.accruedAmount(qd(settle)), abs=1e-7), context
        assert float(result["price"]["clean"]) == pytest.approx(
            ql.BondFunctions.cleanPrice(bond, rate, qd(settle)), abs=1e-7), context


def test_amortising_bonds_match():
    rng = random.Random(13)
    for _ in range(300):
        freq = rng.choice([1, 2, 4])
        years = rng.randint(3, 10)
        issue = date(2022, rng.randint(1, 12), 15)
        maturity = date(issue.year + years, issue.month, 15)
        settle = issue + timedelta(days=rng.randrange((maturity - issue).days - 40))
        schedule = ql.Schedule(qd(issue), qd(maturity), ql.Period(12 // freq, ql.Months),
                               ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
                               ql.DateGeneration.Backward, False)
        dates = [date(d.year(), d.month(), d.dayOfMonth()) for d in list(schedule)][1:]
        cuts = sorted(rng.sample(dates[:-1], 2))
        notionals, outstanding = [], 1000.0
        for end in dates:
            notionals.append(outstanding)
            outstanding -= 250.0 if end in cuts else 0.0
        dc = ql.Thirty360(ql.Thirty360.BondBasis)
        bond = ql.AmortizingFixedRateBond(0, notionals, schedule, [0.09], dc)
        ql.Settings.instance().evaluationDate = qd(settle)
        rate = ql.InterestRate(0.1, dc, ql.Compounded, freq)
        result = ok(record(at(settle.isoformat(), y="0.1"), coupon_rate="0.09",
                           issue_date=issue.isoformat(), maturity_date=maturity.isoformat(),
                           coupon_frequency=freq,
                           amortization=[{"date": d.isoformat(), "amount": "250"} for d in cuts]))
        assert float(result["price"]["clean"]) == pytest.approx(
            ql.BondFunctions.cleanPrice(bond, rate, qd(settle)), abs=1e-7), (issue, settle, cuts)
