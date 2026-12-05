"""Root finding for yield / z-spread: fast float search, Decimal certification.

The price function is strictly decreasing in the rate because every cash flow is
non-negative, so a bracketed root is unique.
"""
import math
from dataclasses import dataclass
from decimal import Decimal

TOLERANCE = Decimal("1e-12")      # relative price residual
MAX_ITERATIONS = 200


@dataclass(frozen=True)
class SolveResult:
    status: str                   # CONVERGED | NO_SOLUTION | NOT_CONVERGED
    value: Decimal | None
    iterations: int
    residual: Decimal | None
    message: str = ""


def solve(float_f, exact_f, target: Decimal, floor: float, ceiling: float = 1000.0) -> SolveResult:
    """Find x with price(x) == target.

    float_f(x) and exact_f(x) return (price, d price / dx). `floor` is the open
    lower bound of the rate domain.
    """
    goal = float(target)

    def f(x):
        try:
            price, slope = float_f(x)
            return price - goal, slope
        except OverflowError:
            return math.inf, -math.inf

    lo = max(-0.5, floor / 2) if math.isfinite(floor) else -0.5
    hi, iterations = 1.0, 0
    while f(lo)[0] < 0:                       # expand downwards towards the domain floor
        nxt = (lo + floor) / 2 if math.isfinite(floor) else lo * 2
        iterations += 1
        if iterations > 60 or nxt == lo or nxt < -1000:
            return SolveResult("NO_SOLUTION", None, iterations, None,
                               "price is above the attainable range")
        lo = nxt
    while f(hi)[0] > 0:                       # expand upwards
        iterations += 1
        if hi >= ceiling:
            return SolveResult("NO_SOLUTION", None, iterations, None,
                               "price is below the attainable range")
        hi = min(hi * 2, ceiling)

    # Newton step, replaced by bisection whenever it would leave the bracket.
    x = min(max(0.05, lo), hi)
    while iterations < MAX_ITERATIONS:
        iterations += 1
        value, slope = f(x)
        if value > 0:
            lo = x
        elif value < 0:
            hi = x
        else:
            break
        step = x - value / slope if slope and math.isfinite(value) else math.nan
        nxt = step if lo < step < hi else (lo + hi) / 2
        if abs(nxt - x) <= 1e-13 * max(1.0, abs(x)):
            x = nxt
            break
        x = nxt

    # Certify in Decimal: the result is accepted only on the exact residual.
    # Quantise the float estimate so that tiny libm differences between platforms
    # do not change the Decimal iterates that follow.
    exact = Decimal(f"{x:.8f}")
    if math.isfinite(floor) and exact <= Decimal(repr(floor)):
        exact = Decimal(repr(x))
    allowed = TOLERANCE * max(Decimal(1), target)
    residual = None
    for _ in range(12):
        iterations += 1
        price, slope = exact_f(exact)
        residual = price - target
        if abs(residual) <= allowed:
            return SolveResult("CONVERGED", exact, iterations, residual)
        if not slope:
            break
        exact -= residual / slope
        if math.isfinite(floor) and exact <= Decimal(repr(floor)):
            break
    return SolveResult("NOT_CONVERGED", None, iterations, residual,
                       "exact residual did not meet tolerance")
