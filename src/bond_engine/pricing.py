"""Discounting, accrued interest, yields and rate risk."""
import math
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from .cashflows import accrual_fraction
from .curve import discount_factor, flat_discount_factors
from .errors import BondError
from .numeric import HUNDRED, ONE, ZERO
from .solver import solve


@dataclass(frozen=True)
class Leg:
    """One future payment as seen from settlement."""
    cashflow: object
    amount: Decimal          # in currency units
    time: Decimal            # years from settlement under the bond's day count


def accrued_interest(bond, schedule, flows, settlement) -> Decimal:
    for cf in flows:
        p = cf.period
        if p.start <= settlement < p.end:
            if bond.ex_coupon_days and _is_ex(bond, p, settlement):
                # Seller keeps the coupon: the buyer is rebated the remaining days.
                return -cf.outstanding * cf.rate * remaining_fraction(bond, schedule, p, p.end, settlement)
            return cf.outstanding * cf.rate * accrual_fraction(bond, schedule, p.start, settlement)
    return ZERO


def remaining_fraction(bond, schedule, period, until, settlement):
    """Time from settlement to `until` as full period minus elapsed part.

    30/360 counts are not additive, so counting settlement->until directly gives a
    different (wrong) answer when settlement falls on a 31st or at February end.
    """
    if settlement < period.start:
        return accrual_fraction(bond, schedule, settlement, until)
    return (accrual_fraction(bond, schedule, period.start, until)
            - accrual_fraction(bond, schedule, period.start, settlement))


def _is_ex(bond, period, settlement) -> bool:
    return settlement >= period.payment_date - timedelta(days=bond.ex_coupon_days)


def future_legs(bond, schedule, flows, settlement, date_basis: str) -> tuple:
    """Payments the buyer receives: strictly after settlement."""
    legs = []
    time, previous = ZERO, None
    for cf in flows:
        p = cf.period
        if p.payment_date <= settlement or p.end <= settlement:
            # An adjusted payment can fall after settlement while accrual has ended;
            # it belongs to the holder of record, i.e. the seller.
            continue
        coupon = ZERO if bond.ex_coupon_days and _is_ex(bond, p, settlement) else cf.coupon
        when = p.payment_date if date_basis == "PAYMENT" else p.end
        # Chain period by period: stub to the first payment, then whole periods.
        if previous is None:
            time = remaining_fraction(bond, schedule, p, when, settlement)
        else:
            time += accrual_fraction(bond, schedule, previous, when)
        previous = when
        legs.append(Leg(cf, coupon + cf.principal, time))
    if not legs:
        raise BondError("NO_FUTURE_CASHFLOWS", "settlement leaves no payment to value",
                        "market.settlement_date")
    return tuple(legs)


def outstanding_at(flows, settlement) -> Decimal:
    for cf in flows:
        if settlement < cf.period.end:
            return cf.outstanding
    return ZERO


def pv_at_yield(amounts_times, rate: Decimal, m: int) -> tuple:
    """Return (PV, dPV/dy)."""
    factors = flat_discount_factors([t for _, t in amounts_times], rate, m)
    price = slope = ZERO
    for (amount, t), df in zip(amounts_times, factors):
        pv = amount * df
        price += pv
        slope -= t * pv
    return price, slope if m == 0 else slope / (ONE + rate / m)


def _float_pv_at_yield(pairs, m):
    def f(y):
        base = 1.0 if m == 0 else 1.0 + y / m
        log_base = y if m == 0 else math.log(base) * m
        price = slope = 0.0
        for amount, t in pairs:
            pv = amount * math.exp(-t * log_base)
            price += pv
            slope -= t * pv
        return price, slope / base
    return f


def solve_yield(legs, dirty_target: Decimal, m: int):
    """Yield that reprices `dirty_target`; amounts and target share one unit."""
    pairs = [(leg.amount, leg.time) for leg in legs]
    floats = [(float(a), float(t)) for a, t in pairs]
    return solve(_float_pv_at_yield(floats, m), lambda y: pv_at_yield(pairs, y, m),
                 dirty_target, float(-m) if m else -math.inf)


def curve_pv(legs, curve, settlement_df, spread: Decimal, date_basis: str) -> list:
    out = []
    for leg in legs:
        p = leg.cashflow.period
        when = p.payment_date if date_basis == "PAYMENT" else p.end
        out.append(curve.discount_factor(when, spread) / settlement_df)
    return out


def solve_z_spread(legs, curve, dirty_target: Decimal, date_basis: str):
    data = []
    for leg in legs:
        p = leg.cashflow.period
        t = curve.time(p.payment_date if date_basis == "PAYMENT" else p.end)
        data.append((leg.amount, t, curve.zero_rate(t)))
    m = curve.compounding
    floats = [(float(a), float(t), float(r)) for a, t, r in data]

    def float_f(s):
        price = slope = 0.0
        for a, t, r in floats:
            if m == 0:
                pv, d = a * math.exp(-(r + s) * t), -t
            else:
                base = 1.0 + (r + s) / m
                pv, d = a * math.exp(-t * m * math.log(base)), -t / base
            price += pv
            slope += pv * d
        return price, slope

    def exact_f(s):
        price = slope = ZERO
        for a, t, r in data:
            pv = a * discount_factor(r + s, t, m)
            price += pv
            slope += pv * (-t if m == 0 else -t / (ONE + (r + s) / m))
        return price, slope

    floor = float(-m - min(r for _, _, r in data)) if m else -math.inf
    return solve(float_f, exact_f, dirty_target, floor)


def yield_risk(legs, rate: Decimal, m: int) -> dict:
    """Analytic Macaulay/modified duration, convexity and DV01 (flows held fixed)."""
    base = ONE if m == 0 else ONE + rate / m
    price = weighted = second = ZERO
    for leg, df in zip(legs, flat_discount_factors([x.time for x in legs], rate, m)):
        pv = leg.amount * df
        price += pv
        weighted += leg.time * pv
        second += leg.time * (leg.time if m == 0 else leg.time + ONE / m) * pv
    if not price:
        return {}
    macaulay = weighted / price
    modified = macaulay / base
    convexity = second / price / (base * base)
    return {
        "macaulay_duration": macaulay,
        "modified_duration": modified,
        "convexity": convexity,
        "dv01_per_100": None,      # filled by caller, which knows the price unit
        "price_yield_elasticity": -modified * rate,
    }


def per_100(amount: Decimal, outstanding: Decimal) -> Decimal:
    return amount * HUNDRED / outstanding
