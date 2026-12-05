"""Zero curve: linear interpolation on zero rates, flat extrapolation."""
from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from .errors import BondError
from .numeric import ONE, ZERO


@dataclass(frozen=True)
class ZeroCurve:
    as_of: date
    times: tuple          # years from as_of (ACT/365F), strictly increasing
    rates: tuple
    compounding: int      # 0 = continuous

    def time(self, d: date) -> Decimal:
        return Decimal((d - self.as_of).days) / Decimal(365)

    def zero_rate(self, t: Decimal) -> Decimal:
        i = bisect_left(self.times, t)
        if i == 0:
            return self.rates[0]
        if i == len(self.times):
            return self.rates[-1]
        t0, t1, r0, r1 = self.times[i - 1], self.times[i], self.rates[i - 1], self.rates[i]
        return r0 + (r1 - r0) * (t - t0) / (t1 - t0)

    def extrapolates(self, d: date) -> bool:
        t = self.time(d)
        return t > self.times[-1] or (ZERO < t < self.times[0])

    def discount_factor(self, d: date, spread: Decimal = ZERO) -> Decimal:
        t = self.time(d)
        return discount_factor(self.zero_rate(t) + spread, t, self.compounding)

    def bumped(self, shift: Decimal) -> "ZeroCurve":
        return replace(self, rates=tuple(r + shift for r in self.rates))


def log_growth(rate: Decimal, compounding: int) -> Decimal:
    """Continuously compounded equivalent: DF(t) = exp(-t * log_growth)."""
    if compounding == 0:
        return rate
    base = ONE + rate / compounding
    if base <= 0:
        raise BondError("RATE_OUT_OF_DOMAIN", f"rate {rate} is at or below -{compounding}")
    return base.ln() * compounding


def discount_factor(rate: Decimal, t: Decimal, compounding: int) -> Decimal:
    return (-t * log_growth(rate, compounding)).exp()


def flat_discount_factors(times, rate: Decimal, compounding: int) -> list:
    """Factors for increasing times at one flat rate.

    One `ln` per bond, and one `exp` per *distinct* gap between payments: regular
    coupon periods share a handful of gaps, so most factors are a single multiply.
    """
    growth = log_growth(rate, compounding)
    steps, factors, previous, running = {}, [], ZERO, ONE
    for t in times:
        gap = t - previous
        step = steps.get(gap)
        if step is None:
            step = steps[gap] = (-gap * growth).exp()
        running *= step
        factors.append(running)
        previous = t
    return factors
