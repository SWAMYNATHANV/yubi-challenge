from datetime import date
from fractions import Fraction

import pytest

from bond_engine.dates import Calendar, add_months
from bond_engine.daycount import year_fraction
from bond_engine.errors import BondError

from helpers import at, ok, record


@pytest.mark.parametrize("convention,d1,d2,expected", [
    ("ACT_360", date(2025, 1, 1), date(2025, 7, 1), Fraction(181, 360)),
    ("ACT_365F", date(2024, 2, 28), date(2024, 3, 1), Fraction(2, 365)),
    ("30_360_BOND", date(2025, 1, 31), date(2025, 3, 31), Fraction(60, 360)),
    ("30_360_BOND", date(2025, 2, 28), date(2025, 3, 31), Fraction(33, 360)),
    ("30E_360", date(2025, 2, 28), date(2025, 3, 31), Fraction(32, 360)),
    # ISDA's published ACT/ACT example period
    ("ACT_ACT_ISDA", date(2003, 11, 1), date(2004, 5, 1), Fraction(61, 365) + Fraction(121, 366)),
])
def test_reference_year_fractions(convention, d1, d2, expected):
    assert year_fraction(convention, d1, d2) == expected


def test_icma_regular_period_is_exactly_one_over_frequency():
    grid = (date(2003, 11, 1), date(2004, 5, 1))
    assert year_fraction("ACT_ACT_ICMA", *grid, grid, 2) == Fraction(1, 2)


def test_unknown_convention_is_not_silently_mapped():
    with pytest.raises(BondError) as exc:
        year_fraction("30/360", date(2025, 1, 1), date(2025, 2, 1))
    assert exc.value.code == "UNSUPPORTED_CONVENTION"


def test_month_arithmetic_does_not_drift():
    anchor = date(2025, 1, 31)
    assert [add_months(anchor, k).day for k in (1, 2, 3)] == [28, 31, 30]
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert add_months(date(2025, 4, 30), 1, True) == date(2025, 5, 31)


@pytest.mark.parametrize("convention,expected", [
    ("UNADJUSTED", date(2025, 5, 31)), ("FOLLOWING", date(2025, 6, 2)),
    ("MODIFIED_FOLLOWING", date(2025, 5, 30)), ("PRECEDING", date(2025, 5, 30)),
    ("MODIFIED_PRECEDING", date(2025, 5, 30)),
])
def test_business_day_conventions(convention, expected):
    assert Calendar().adjust(date(2025, 5, 31), convention) == expected


def test_holidays_roll_payment_but_not_accrual():
    rows = ok(record(business_day_convention="FOLLOWING", calendar="CUSTOM",
                     holidays=["2025-07-15"]))["cashflows"]
    assert rows[0]["accrual_end"] == "2025-07-15"
    assert rows[0]["payment_date"] == "2025-07-16"
    assert rows[0]["coupon"] == "40.00"


@pytest.mark.parametrize("extra,first_end,count", [
    ({"issue_date": "2025-03-01"}, "2025-07-15", 10),                       # short first
    ({"issue_date": "2025-03-01", "first_coupon_date": "2026-01-15"}, "2026-01-15", 9),  # long first
])
def test_first_stubs(extra, first_end, count):
    rows = ok(record(at("2025-03-01", y="0.08"), **extra))["cashflows"]
    assert (rows[0]["accrual_end"], len(rows)) == (first_end, count)


@pytest.mark.parametrize("penultimate,maturity", [("2029-07-15", "2029-09-15"),   # short last
                                                  ("2029-07-15", "2030-04-15")])  # long last
def test_last_stubs(penultimate, maturity):
    rows = ok(record(penultimate_coupon_date=penultimate, maturity_date=maturity))["cashflows"]
    assert (rows[-1]["accrual_start"], rows[-1]["accrual_end"]) == (penultimate, maturity)
