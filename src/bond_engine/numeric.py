"""Numerical policy: one explicit Decimal context for the whole engine."""
from decimal import (Context, Decimal, DivisionByZero, InvalidOperation, Overflow,
                     ROUND_HALF_EVEN)
from fractions import Fraction

CONTEXT = Context(prec=34, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999,
                  traps=[InvalidOperation, DivisionByZero, Overflow])
ZERO, ONE, HUNDRED = Decimal(0), Decimal(1), Decimal(100)
PRICE_PLACES = 8   # prices per 100, yields and risk measures
MONEY_PLACES = 2   # currency amounts
_QUANTA = tuple(Decimal(1).scaleb(-p) for p in range(20))


def to_decimal(value: Fraction) -> Decimal:
    return CONTEXT.divide(Decimal(value.numerator), Decimal(value.denominator))


def fmt(value: Decimal, places: int) -> str:
    """Round only at the output boundary; never emit '-0'."""
    q = value.quantize(_QUANTA[places], rounding=ROUND_HALF_EVEN, context=CONTEXT)
    return format(q if q else abs(q), "f")
