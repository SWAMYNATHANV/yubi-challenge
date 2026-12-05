"""Orchestrates one valuation: record -> validated model -> auditable result."""
import hashlib
import json
from decimal import Decimal, localcontext

from . import __version__
from .cashflows import build_cashflows
from .curve import flat_discount_factors
from .errors import BondError
from .numeric import CONTEXT, HUNDRED, MONEY_PLACES, PRICE_PLACES, ZERO, fmt
from .pricing import (Leg, accrued_interest, curve_pv, future_legs, outstanding_at, per_100,
                      pv_at_yield, solve_yield, solve_z_spread,
                      yield_risk)
from .schedule import build_schedule
from .validation import parse_record

ONE_BP = Decimal("0.0001")


def input_hash(record) -> str:
    canonical = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def price_record(record: dict) -> dict:
    """Value one record. Never raises: failures become an ERROR result."""
    bond_id = record.get("bond_id") if isinstance(record, dict) else None
    envelope = {"bond_id": bond_id if isinstance(bond_id, str) else None,
                "engine_version": __version__}
    try:
        envelope["input_sha256"] = input_hash(record)
        with localcontext(CONTEXT):
            bond, market = parse_record(record)
            return {**envelope, "status": "OK", **_value(bond, market)}
    except BondError as exc:
        return {**envelope, "status": "ERROR", "error": exc.to_dict()}
    except (ArithmeticError, ValueError, OverflowError, RecursionError, TypeError) as exc:
        return {**envelope, "status": "ERROR",
                "error": {"code": "NUMERIC_FAILURE", "field": None,
                          "message": f"{type(exc).__name__}: {exc}"}}
    except Exception as exc:          # isolation boundary: report, never take down a batch
        return {**envelope, "status": "ERROR",
                "error": {"code": "INTERNAL_ERROR", "field": None,
                          "message": f"{type(exc).__name__}: {exc}"}}


def _value(bond, market) -> dict:
    settle = market.settlement_date
    schedule = build_schedule(bond)
    projection = market.projection_curve or market.curve
    flows = build_cashflows(bond, schedule, settle, projection)
    legs = future_legs(bond, schedule, flows, settle, market.discount_date_basis)
    outstanding = outstanding_at(flows, settle)
    if outstanding <= 0:
        raise BondError("NO_FUTURE_CASHFLOWS", "no principal outstanding at settlement")
    accrued = per_100(accrued_interest(bond, schedule, flows, settle), outstanding)
    m = market.compounding
    warnings = []

    # Discount factors under the supplied market input (curve or flat yield).
    factors = None
    settlement_df = None
    if market.curve is not None:
        settlement_df = market.curve.discount_factor(settle)
        factors = curve_pv(legs, market.curve, settlement_df, market.z_spread,
                           market.discount_date_basis)
        if any(market.curve.extrapolates(leg.cashflow.period.end) for leg in legs):
            warnings.append("curve is flat-extrapolated for at least one cash flow")

    solved = None
    if market.target_clean_price is not None:
        dirty_target = market.target_clean_price + accrued
        if dirty_target <= 0:
            raise BondError("INVALID_PRICE", "target clean price implies a non-positive dirty price",
                            "market.target_clean_price")
        scaled = _scaled(legs, outstanding)
        if market.curve is None:
            solved = ("yield", solve_yield(scaled, dirty_target, m))
        else:
            solved = ("z_spread", solve_z_spread(scaled, market.curve, dirty_target,
                                                 market.discount_date_basis))

    # Choose the rate used for valuation.
    rate = market.yield_rate
    if rate is None and market.curve is None:
        rate = solved[1].value
        if rate is None:
            raise BondError("SOLVER_" + solved[1].status, solved[1].message,
                            "market.target_clean_price")
    if market.curve is None:
        factors = flat_discount_factors([leg.time for leg in legs], rate, m)

    pvs = [leg.amount * df for leg, df in zip(legs, factors)]
    dirty = per_100(sum(pvs, ZERO), outstanding)
    dirty_s, accrued_s = fmt(dirty, PRICE_PLACES), fmt(accrued, PRICE_PLACES)

    result = {
        "currency": bond.currency,
        "bond_type": bond.bond_type,
        "settlement_date": settle.isoformat(),
        "conventions": {
            "day_count": bond.day_count,
            "coupon_frequency": bond.frequency,
            "business_day_convention": bond.business_day_convention,
            "compounding_frequency": m if market.curve is None else market.curve.compounding,
            "discount_date_basis": market.discount_date_basis,
            "discounting": "CURVE" if market.curve is not None else "FLAT_YIELD",
            "price_unit": "per 100 of outstanding principal",
        },
        "outstanding_principal": fmt(outstanding, MONEY_PLACES),
        "price": {
            "dirty": dirty_s,
            "accrued_interest": accrued_s,
            # Derived from the rounded values so clean + accrued == dirty exactly.
            "clean": fmt(Decimal(dirty_s) - Decimal(accrued_s), PRICE_PLACES),
        },
        "present_value": fmt(sum(pvs, ZERO), MONEY_PLACES),
        "cashflows": _breakdown(flows, legs, factors, pvs),
    }

    if solved:
        name, res = solved
        result["solve"] = {
            "solved_for": name,
            "target_clean_price": str(market.target_clean_price),
            "status": res.status,
            "value": None if res.value is None else fmt(res.value, 12),
            "iterations": res.iterations,
            "price_residual": None if res.residual is None else f"{res.residual:.3E}",
        }
        if res.message:
            result["solve"]["message"] = res.message

    traded = dirty if market.target_clean_price is None else market.target_clean_price + accrued
    result["risk"] = _risk(bond, market, schedule, legs, outstanding, rate, dirty, warnings)
    if bond.calls or bond.puts:
        if market.curve is None:
            result["redemption_analysis"] = _redemptions(bond, schedule, legs, flows, settle,
                                                         market, outstanding, traded)
        else:
            warnings.append("call/put analysis needs flat-yield or price input; skipped")
        warnings.append("embedded options are not option-adjusted (no rate-volatility model)")
    if bond.bond_type == "FLOATING":
        warnings.append("floating coupons after the fixed period are single-curve forwards")
    result["warnings"] = warnings
    return result


def _scaled(legs, outstanding):
    return tuple(Leg(leg.cashflow, per_100(leg.amount, outstanding), leg.time) for leg in legs)


def _breakdown(flows, legs, factors, pvs):
    by_end = {leg.cashflow.period.end: (leg, df, pv) for leg, df, pv in zip(legs, factors, pvs)}
    rows = []
    for cf in flows:
        entry = by_end.get(cf.period.end)
        paid = cf.coupon if entry is None else entry[0].amount - cf.principal
        row = {
            "accrual_start": cf.period.start.isoformat(),
            "accrual_end": cf.period.end.isoformat(),
            "payment_date": cf.period.payment_date.isoformat(),
            "accrual_fraction": fmt(cf.accrual_fraction, 10),
            "rate": None if cf.rate_source == "NONE" else fmt(cf.rate, 10),
            "rate_source": cf.rate_source,
            "coupon": fmt(cf.coupon, MONEY_PLACES),
            "principal": fmt(cf.principal, MONEY_PLACES),
            "status": "FUTURE" if entry else "PAST",
        }
        if entry:
            leg, df, pv = entry
            if paid != cf.coupon:
                row["status"] = "EX_COUPON"
            row.update(time_years=fmt(leg.time, 10), discount_factor=fmt(df, 12),
                       present_value=fmt(pv, MONEY_PLACES))
        rows.append(row)
    return rows


def _risk(bond, market, schedule, legs, outstanding, rate, dirty, warnings):
    if bond.bond_type == "FLOATING":
        if market.curve is None:
            warnings.append("rate risk for floating bonds needs a curve (flows must reproject)")
            return None
        up, down = (_curve_dirty(bond, market, schedule, shift, outstanding)
                    for shift in (ONE_BP, -ONE_BP))
        return {"method": "effective, 1bp parallel curve bump with reprojection",
                "effective_duration": fmt((down - up) / (2 * dirty * ONE_BP), PRICE_PLACES),
                "dv01_per_100": fmt((down - up) / 2, PRICE_PLACES)}
    if market.curve is not None:
        up, down = (_curve_dirty(bond, market, schedule, shift, outstanding)
                    for shift in (ONE_BP, -ONE_BP))
        return {"method": "effective, 1bp parallel curve bump",
                "effective_duration": fmt((down - up) / (2 * dirty * ONE_BP), PRICE_PLACES),
                "dv01_per_100": fmt((down - up) / 2, PRICE_PLACES)}
    risk = yield_risk(legs, rate, market.compounding)
    risk["dv01_per_100"] = risk["modified_duration"] * dirty * ONE_BP
    return {"method": "analytic, to maturity",
            **{k: fmt(v, PRICE_PLACES) for k, v in risk.items()}}


def _curve_dirty(bond, market, schedule, shift, outstanding):
    curve = market.curve.bumped(shift)
    projection = (market.projection_curve or market.curve).bumped(shift)
    flows = build_cashflows(bond, schedule, market.settlement_date, projection)
    legs = future_legs(bond, schedule, flows, market.settlement_date, market.discount_date_basis)
    factors = curve_pv(legs, curve, curve.discount_factor(market.settlement_date),
                       market.z_spread, market.discount_date_basis)
    return per_100(sum((leg.amount * df for leg, df in zip(legs, factors)), ZERO), outstanding)


def _redemptions(bond, schedule, legs, flows, settle, market, outstanding, dirty):
    """Yield to each call/put date at the current dirty price; yield-to-worst over calls."""
    scenarios = []
    ends = {cf.period.end for cf in flows}
    for kind, options in (("CALL", bond.calls), ("PUT", bond.puts)):
        for when, price in options:
            if when not in ends:
                raise BondError("INCONSISTENT_SCHEDULE", f"{kind.lower()} date {when} is not a "
                                "coupon date", kind.lower() + "_schedule")
            if when <= settle:
                continue
            truncated = []
            for leg in legs:
                cf = leg.cashflow
                if cf.period.end < when:
                    truncated.append(leg)
                elif cf.period.end == when:
                    redemption = (cf.outstanding * price / HUNDRED)
                    truncated.append(Leg(cf, leg.amount - cf.principal + redemption, leg.time))
            if truncated:
                scenarios.append((kind, when, price, truncated))
    out = []
    maturity = solve_yield(_scaled(legs, outstanding), dirty, market.compounding)
    out.append({"type": "MATURITY", "date": bond.maturity_date.isoformat(),
                "redemption_price": "100", "result": maturity})
    price_to_worst = None
    if market.yield_rate is not None:
        priced = [(pv_at_yield([(l.amount, l.time) for l in _scaled(t, outstanding)],
                               market.yield_rate, market.compounding)[0], kind, when)
                  for kind, when, t in [("MATURITY", bond.maturity_date, legs)]
                  + [(k, w, t) for k, w, _, t in scenarios if k == "CALL"]]
        value, kind, when = min(priced, key=lambda x: (x[0], x[2]))
        price_to_worst = {"type": kind, "date": when.isoformat(),
                          "dirty_price": fmt(value, PRICE_PLACES)}
    for kind, when, price, truncated in scenarios:
        out.append({"type": kind, "date": when.isoformat(), "redemption_price": str(price),
                    "result": solve_yield(_scaled(truncated, outstanding), dirty,
                                          market.compounding)})
    candidates = [s for s in out if s["type"] != "PUT"]
    worst = None
    if all(s["result"].value is not None for s in candidates):
        worst = min(candidates, key=lambda s: (s["result"].value, s["date"]))
    for s in out:
        res = s.pop("result")
        s["status"] = res.status
        s["yield"] = None if res.value is None else fmt(res.value, 12)
    return {"yield_basis_dirty_price": fmt(dirty, PRICE_PLACES),
            "price_to_worst": price_to_worst,
            "scenarios": out,
            "yield_to_worst": None if worst is None else
            {k: worst[k] for k in ("type", "date", "yield")}}
