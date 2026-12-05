"""Contractual cash flows: coupons, amortisation, floating-rate projection."""
from decimal import Decimal

from .daycount import year_fraction
from .errors import BondError
from .models import Bond, CashFlow
from .numeric import ONE, ZERO, to_decimal
from .schedule import Schedule


def accrual_fraction(bond: Bond, schedule: Schedule, d1, d2) -> Decimal:
    return to_decimal(year_fraction(bond.day_count, d1, d2, schedule.grid, bond.frequency))


def build_cashflows(bond: Bond, schedule: Schedule, settlement, projection=None) -> tuple:
    """Periods that ended on or before settlement are history and need no floating rate."""
    amort = dict(bond.amortization)
    unknown = set(amort) - {p.end for p in schedule.periods}
    if unknown:
        raise BondError("INCONSISTENT_SCHEDULE",
                        f"amortization dates are not coupon dates: {sorted(map(str, unknown))}",
                        "amortization")
    fixings = dict(bond.fixings)
    outstanding, flows = bond.face_value, []
    for i, period in enumerate(schedule.periods):
        last = i == len(schedule.periods) - 1
        principal = outstanding if last else amort.get(period.end, ZERO)
        if last and period.end in amort and amort[period.end] != principal:
            raise BondError("INCONSISTENT_SCHEDULE",
                            "final amortization amount differs from remaining principal",
                            "amortization")
        if principal > outstanding or (principal == outstanding and not last):
            raise BondError("INCONSISTENT_SCHEDULE", "amortization repays all principal before maturity",
                            "amortization")
        fraction = accrual_fraction(bond, schedule, period.start, period.end)
        rate, source = _period_rate(bond, schedule, period, settlement, fixings, projection)
        flows.append(CashFlow(period, rate, source, fraction, outstanding,
                              outstanding * rate * fraction, principal))
        outstanding -= principal
    return tuple(flows)


def _period_rate(bond, schedule, period, settlement, fixings, projection):
    if bond.bond_type == "ZERO":
        return ZERO, "NONE"
    if bond.bond_type == "FIXED":
        return bond.coupon_rate, "FIXED"
    if period.payment_date <= settlement and period.end <= settlement:
        return ZERO, "NONE"        # already paid; never discounted
    if period.start in fixings:
        index, source = fixings[period.start], "FIXING"
    elif period.start <= settlement:
        raise BondError("MISSING_FIXING",
                        f"a fixing is required for the period starting {period.start}", "fixings")
    elif projection is None:
        raise BondError("MISSING_CURVE", "floating coupons need a projection or discount curve",
                        "market.curve")
    else:
        fraction = accrual_fraction(bond, schedule, period.start, period.end)
        ratio = projection.discount_factor(period.start) / projection.discount_factor(period.end)
        index, source = (ratio - ONE) / fraction, "PROJECTED"
    rate = max(index + bond.spread, bond.floor)
    if bond.cap is not None:
        rate = min(rate, bond.cap)
    return rate, source
