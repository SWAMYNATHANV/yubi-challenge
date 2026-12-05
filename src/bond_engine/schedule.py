"""Coupon schedule generation, including stubs and quasi-coupon grid."""
from dataclasses import dataclass
from datetime import date

from .dates import add_months
from .errors import BondError
from .models import Bond, Period


@dataclass(frozen=True)
class Schedule:
    periods: tuple        # accrual periods in date order
    grid: tuple           # regular (quasi-coupon) dates covering all periods, for ACT/ACT ICMA


def build_schedule(bond: Bond) -> Schedule:
    step = 12 // bond.frequency
    eom = bond.end_of_month
    anchor = bond.penultimate_coupon_date or bond.maturity_date

    def regular(k: int) -> date:
        return add_months(anchor, k * step, eom)

    # Walk back from the anchor until at/before issue, then forward past maturity.
    back = 0
    while regular(-back) > bond.issue_date:
        back += 1
    forward = 0
    while regular(forward) <= bond.maturity_date:
        forward += 1
    # One spare period each side: business-day rolls may land outside issue..maturity.
    grid = tuple(regular(k) for k in range(-back - 1, forward + 2))

    if bond.bond_type == "ZERO":
        pay = bond.calendar.adjust(bond.maturity_date, bond.business_day_convention)
        return Schedule((Period(bond.issue_date, bond.maturity_date, pay),), grid)

    ends = [d for d in grid if bond.issue_date < d <= anchor]
    if bond.first_coupon_date:
        if bond.first_coupon_date not in grid:
            raise BondError("INCONSISTENT_SCHEDULE",
                            "first_coupon_date is not on the regular coupon grid",
                            "first_coupon_date")
        ends = [d for d in ends if d >= bond.first_coupon_date]
    if not ends or ends[-1] != bond.maturity_date:
        ends.append(bond.maturity_date)

    periods, start = [], bond.issue_date
    for end in ends:
        pay = bond.calendar.adjust(end, bond.business_day_convention)
        periods.append(Period(start, end, pay))
        start = end
    return Schedule(tuple(periods), grid)
