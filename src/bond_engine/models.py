"""Immutable domain objects."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .dates import Calendar


@dataclass(frozen=True)
class Bond:
    bond_id: str
    currency: str
    bond_type: str                 # FIXED | ZERO | FLOATING
    face_value: Decimal
    coupon_rate: Decimal
    issue_date: date
    maturity_date: date
    frequency: int
    day_count: str
    business_day_convention: str
    calendar: Calendar
    end_of_month: bool
    first_coupon_date: date | None
    penultimate_coupon_date: date | None
    amortization: tuple            # ((date, principal amount), ...)
    calls: tuple                   # ((date, price per 100), ...)
    puts: tuple
    ex_coupon_days: int
    spread: Decimal                # floating only
    floor: Decimal
    cap: Decimal | None
    fixings: tuple                 # ((accrual start date, index rate), ...)


@dataclass(frozen=True)
class Period:
    start: date
    end: date                      # unadjusted accrual end
    payment_date: date


@dataclass(frozen=True)
class CashFlow:
    period: Period
    rate: Decimal                  # annual rate applied to the period
    rate_source: str               # FIXED | FIXING | PROJECTED | NONE
    accrual_fraction: Decimal
    outstanding: Decimal           # principal outstanding during the period
    coupon: Decimal
    principal: Decimal

    @property
    def total(self) -> Decimal:
        return self.coupon + self.principal


@dataclass(frozen=True)
class Market:
    settlement_date: date
    yield_rate: Decimal | None
    compounding: int               # periods per year; 0 = continuous
    curve: object | None
    projection_curve: object | None
    z_spread: Decimal
    target_clean_price: Decimal | None
    discount_date_basis: str       # UNADJUSTED | PAYMENT
