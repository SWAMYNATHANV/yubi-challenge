"""Day-count conventions as a registry of exact (rational) year fractions."""
from bisect import bisect_right
from datetime import date
from fractions import Fraction

from .errors import BondError


def _act_360(d1, d2, grid, freq):
    return Fraction((d2 - d1).days, 360)


def _act_365f(d1, d2, grid, freq):
    return Fraction((d2 - d1).days, 365)


def _thirty(d1: date, d2: date, day1: int, day2: int) -> Fraction:
    return Fraction(360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + day2 - day1, 360)


def _thirty_360_bond(d1, d2, grid, freq):      # ISDA 2006 4.16(f), "Bond Basis"
    day1 = min(d1.day, 30)
    day2 = 30 if d2.day == 31 and day1 == 30 else d2.day
    return _thirty(d1, d2, day1, day2)


def _thirty_e_360(d1, d2, grid, freq):         # ISDA 2006 4.16(g), "Eurobond"
    return _thirty(d1, d2, min(d1.day, 30), min(d2.day, 30))


def _act_act_isda(d1, d2, grid, freq):
    total = Fraction(0)
    while d1 < d2:
        end = min(d2, date(d1.year + 1, 1, 1))
        year_days = (date(d1.year + 1, 1, 1) - date(d1.year, 1, 1)).days
        total += Fraction((end - d1).days, year_days)
        d1 = end
    return total


def _act_act_icma(d1, d2, grid, freq):
    """ICMA rule 251: days over (quasi-coupon-period days x frequency), summed per period."""
    if not grid or d1 < grid[0] or d2 > grid[-1]:
        raise BondError("DAYCOUNT_RANGE", f"ACT/ACT ICMA has no reference period for {d1}..{d2}")
    total = Fraction(0)
    i = bisect_right(grid, d1) - 1
    while d1 < d2:
        end = min(d2, grid[i + 1])
        total += Fraction((end - d1).days, (grid[i + 1] - grid[i]).days * freq)
        d1, i = end, i + 1
    return total


DAY_COUNTS = {
    "ACT_360": _act_360,
    "ACT_365F": _act_365f,
    "30_360_BOND": _thirty_360_bond,
    "30E_360": _thirty_e_360,
    "ACT_ACT_ISDA": _act_act_isda,
    "ACT_ACT_ICMA": _act_act_icma,
}


def year_fraction(convention: str, d1: date, d2: date, grid=(), freq: int = 1) -> Fraction:
    """Signed year fraction. `grid` and `freq` are only used by ACT_ACT_ICMA."""
    try:
        rule = DAY_COUNTS[convention]
    except KeyError:
        raise BondError("UNSUPPORTED_CONVENTION", f"unknown day count {convention!r}",
                        "day_count") from None
    if d2 < d1:
        return -rule(d2, d1, grid, freq)
    return rule(d1, d2, grid, freq)
