"""Strict parsing: unknown fields, unsupported conventions and bad values are errors."""
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from .curve import ZeroCurve
from .dates import BUSINESS_DAY_CONVENTIONS, Calendar
from .daycount import DAY_COUNTS
from .errors import BondError
from .models import Bond, Market
from .numeric import ZERO

BOND_TYPES = ("FIXED", "ZERO", "FLOATING")
FREQUENCIES = (1, 2, 4, 12)
MIN_DATE, MAX_DATE = date(1900, 1, 1), date(2200, 12, 31)
MAX_AMOUNT = Decimal("1e15")
MAX_LIST = 2000

BOND_FIELDS = {
    "bond_id", "currency", "bond_type", "face_value", "coupon_rate", "issue_date",
    "maturity_date", "coupon_frequency", "day_count", "business_day_convention", "calendar",
    "holidays", "end_of_month", "first_coupon_date", "penultimate_coupon_date",
    "amortization", "call_schedule", "put_schedule", "ex_coupon_days", "spread", "floor",
    "cap", "fixings", "market",
}
MARKET_FIELDS = {"settlement_date", "yield", "compounding_frequency", "curve",
                 "projection_curve", "z_spread", "target_clean_price", "discount_date_basis"}


def _fail(field, message, code="INVALID_FIELD"):
    raise BondError(code, message, field)


def _object(value, field, allowed):
    if not isinstance(value, dict):
        _fail(field, "must be a JSON object")
    unknown = sorted(set(value) - allowed)
    if unknown:
        _fail(field, f"unknown field(s): {', '.join(unknown)}", "UNKNOWN_FIELD")
    return value


def _required(obj, name, prefix=""):
    if obj.get(name) is None:
        _fail(prefix + name, "is required", "MISSING_FIELD")
    return obj[name]


def _decimal(value, field, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        _fail(field, "must be a number or numeric string")
    if isinstance(value, str) and len(value) > 64:
        _fail(field, "numeric string is too long")
    try:
        out = Decimal(str(value))
    except InvalidOperation:
        _fail(field, f"not a number: {value!r}")
    if not out.is_finite():
        _fail(field, "must be finite")
    if low is not None and out < low or high is not None and out > high:
        _fail(field, f"must be between {low} and {high}")
    return out


def _int(value, field, allowed=None, low=None, high=None):
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(field, "must be an integer")
    if allowed is not None and value not in allowed:
        _fail(field, f"must be one of {list(allowed)}", "UNSUPPORTED_CONVENTION")
    if low is not None and not low <= value <= high:
        _fail(field, f"must be between {low} and {high}")
    return value


def _choice(value, field, allowed):
    if value not in allowed:
        _fail(field, f"{value!r} is not supported; use one of {list(allowed)}",
              "UNSUPPORTED_CONVENTION")
    return value


def _date(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        _fail(field, f"must be an ISO date YYYY-MM-DD, got {value!r}")
    try:
        out = date.fromisoformat(value)
    except ValueError:
        _fail(field, f"not a calendar date: {value}")
    if not MIN_DATE <= out <= MAX_DATE:
        _fail(field, f"outside supported range {MIN_DATE}..{MAX_DATE}")
    return out


def _list(value, field):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_LIST:
        _fail(field, f"must be a list of at most {MAX_LIST} items")
    return value


def _dated_values(value, field, key, low, high):
    out = {}
    for item in _list(value, field):
        _object(item, field, {"date", key})
        d = _date(_required(item, "date", field + "."), field + ".date")
        if d in out:
            _fail(field, f"duplicate date {d}")
        out[d] = _decimal(_required(item, key, field + "."), f"{field}.{key}", low, high)
    return tuple(sorted(out.items()))


def _curve(value, field, settlement):
    _object(value, field, {"as_of", "compounding_frequency", "points"})
    as_of = _date(_required(value, "as_of", field + "."), field + ".as_of")
    if as_of != settlement:
        _fail(field + ".as_of", "curve date must equal settlement_date")
    compounding = _int(value.get("compounding_frequency", 0), field + ".compounding_frequency",
                       allowed=(0, *FREQUENCIES))
    points = []
    for item in _list(_required(value, "points", field + "."), field + ".points"):
        _object(item, field + ".points", {"tenor_years", "zero_rate"})
        points.append((
            _decimal(_required(item, "tenor_years"), field + ".tenor_years", Decimal("0.001"), 200),
            _decimal(_required(item, "zero_rate"), field + ".zero_rate", Decimal("-0.5"), 5)))
    if not points or any(a[0] >= b[0] for a, b in zip(points, points[1:])):
        _fail(field + ".points", "need at least one point with strictly increasing tenors")
    return ZeroCurve(as_of, tuple(t for t, _ in points), tuple(r for _, r in points), compounding)


def parse_record(record) -> tuple:
    _object(record, "record", BOND_FIELDS)
    bond_id = _required(record, "bond_id")
    if not isinstance(bond_id, str) or not bond_id.strip() or len(bond_id) > 128 \
            or not bond_id.isprintable():
        _fail("bond_id", "must be a non-empty printable string of at most 128 characters")
    currency = _required(record, "currency")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        _fail("currency", "must be a 3-letter uppercase code")
    bond_type = _choice(record.get("bond_type", "FIXED"), "bond_type", BOND_TYPES)
    face = _decimal(_required(record, "face_value"), "face_value", Decimal("0.01"), MAX_AMOUNT)
    issue = _date(_required(record, "issue_date"), "issue_date")
    maturity = _date(_required(record, "maturity_date"), "maturity_date")
    if maturity <= issue:
        _fail("maturity_date", "must be after issue_date")
    frequency = _int(_required(record, "coupon_frequency"), "coupon_frequency", FREQUENCIES)
    day_count = _choice(_required(record, "day_count"), "day_count", tuple(DAY_COUNTS))

    coupon = ZERO
    if bond_type == "FIXED":
        coupon = _decimal(_required(record, "coupon_rate"), "coupon_rate", 0, 5)
    elif record.get("coupon_rate") is not None and _decimal(record["coupon_rate"], "coupon_rate"):
        _fail("coupon_rate", f"not applicable to {bond_type} bonds")
    if bond_type != "FLOATING":
        for name in ("spread", "floor", "cap", "fixings"):
            if record.get(name) is not None:
                _fail(name, "only applies to FLOATING bonds")

    calendar_name = _choice(record.get("calendar", "WEEKEND_ONLY"), "calendar",
                            ("WEEKEND_ONLY", "CUSTOM", "NONE"))
    holidays = frozenset(_date(h, "holidays") for h in _list(record.get("holidays"), "holidays"))
    if holidays and calendar_name != "CUSTOM":
        _fail("holidays", "requires calendar CUSTOM")
    calendar = Calendar(holidays, frozenset() if calendar_name == "NONE" else frozenset({5, 6}))

    end_of_month = record.get("end_of_month", False)
    if not isinstance(end_of_month, bool):
        _fail("end_of_month", "must be true or false")

    optional = {}
    for name in ("first_coupon_date", "penultimate_coupon_date"):
        d = None
        if record.get(name) is not None:
            if bond_type == "ZERO":
                _fail(name, "not applicable to ZERO bonds")
            d = _date(record[name], name)
            if not issue < d < maturity:
                _fail(name, "must lie strictly between issue and maturity")
        optional[name] = d
    first, penultimate = optional["first_coupon_date"], optional["penultimate_coupon_date"]
    if first and penultimate and first > penultimate:
        _fail("first_coupon_date", "must not be after penultimate_coupon_date")

    amortization = _dated_values(record.get("amortization"), "amortization", "amount",
                                 Decimal("0.01"), MAX_AMOUNT)
    if amortization and bond_type == "ZERO":
        _fail("amortization", "not supported for ZERO bonds")
    cap = None if record.get("cap") is None else _decimal(record["cap"], "cap", 0, 5)
    floor = _decimal(record.get("floor", 0), "floor", 0, 5)
    if cap is not None and cap < floor:
        _fail("cap", "must not be below floor")

    bond = Bond(
        bond_id=bond_id, currency=currency, bond_type=bond_type, face_value=face,
        coupon_rate=coupon, issue_date=issue, maturity_date=maturity, frequency=frequency,
        day_count=day_count,
        business_day_convention=_choice(record.get("business_day_convention", "FOLLOWING"),
                                        "business_day_convention", BUSINESS_DAY_CONVENTIONS),
        calendar=calendar, end_of_month=end_of_month, first_coupon_date=first,
        penultimate_coupon_date=penultimate, amortization=amortization,
        calls=_dated_values(record.get("call_schedule"), "call_schedule", "price", 1, 1000),
        puts=_dated_values(record.get("put_schedule"), "put_schedule", "price", 1, 1000),
        ex_coupon_days=_int(record.get("ex_coupon_days", 0), "ex_coupon_days", low=0, high=25),
        spread=_decimal(record.get("spread", 0), "spread", -1, 5), floor=floor, cap=cap,
        fixings=_dated_values(record.get("fixings"), "fixings", "rate", -1, 5),
    )
    return bond, _market(_required(record, "market"), bond)


def _market(value, bond) -> Market:
    _object(value, "market", MARKET_FIELDS)
    settlement = _date(_required(value, "settlement_date", "market."), "market.settlement_date")
    if not bond.issue_date <= settlement < bond.maturity_date:
        _fail("market.settlement_date", "must be on/after issue_date and before maturity_date")
    curve = projection = None
    if value.get("curve") is not None:
        curve = _curve(value["curve"], "market.curve", settlement)
    if value.get("projection_curve") is not None:
        projection = _curve(value["projection_curve"], "market.projection_curve", settlement)
    rate = None
    if value.get("yield") is not None:
        rate = _decimal(value["yield"], "market.yield", -1, 100)
    target = None
    if value.get("target_clean_price") is not None:
        target = _decimal(value["target_clean_price"], "market.target_clean_price",
                          Decimal("0.000001"), Decimal("1000000"))
    if rate is not None and curve is not None:
        _fail("market", "supply either yield or curve, not both")
    if rate is None and curve is None and target is None:
        _fail("market", "supply a yield, a curve or a target_clean_price", "MISSING_FIELD")
    if value.get("z_spread") is not None and curve is None:
        _fail("market.z_spread", "requires a curve")
    if curve is not None and value.get("compounding_frequency") is not None:
        _fail("market.compounding_frequency", "set compounding on the curve instead")
    return Market(
        settlement_date=settlement, yield_rate=rate,
        compounding=_int(value.get("compounding_frequency", bond.frequency),
                         "market.compounding_frequency", (0, *FREQUENCIES)),
        curve=curve, projection_curve=projection,
        z_spread=_decimal(value.get("z_spread", 0), "market.z_spread", -1, 5),
        target_clean_price=target,
        discount_date_basis=_choice(value.get("discount_date_basis", "UNADJUSTED"),
                                    "market.discount_date_basis", ("UNADJUSTED", "PAYMENT")),
    )
