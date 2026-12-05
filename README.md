# High-Precision Bond Pricing Engine

Yubi Engineering Campus Challenge, Problem 1.

## Run

```bash
make run          # builds the container, prices the sample data (needs Docker and make)
```

Without Docker (Python 3.11+, nothing to install): `make run-local`
Without make: `docker build -t bond-engine . && docker run --rm bond-engine`

The sample batch contains one deliberately invalid record (`BAD-CONVENTION`) to show
that it is rejected without affecting the others.

Tests: `make test-docker`, or locally:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements-dev.lock
make test && make bench
```

## CLI

```bash
export PYTHONPATH=src
python -m bond_engine price --input FILE.json [--output OUT.json] [--workers N|0] [--json] [--strict]
python -m bond_engine elasticity --input FILE.csv [--output OUT.json] [--json]
```

Exit codes: `0` completed (per-record errors are in the output), `1` a record failed
under `--strict`, `2` the input file could not be read.

## Execution flow

```
JSON -> validation -> schedule -> cash flows -> accrued + discounting -> price
                                                        |-> yield / z-spread solver
                                                        |-> duration, convexity, DV01
                                                        |-> call / put analysis
CSV  -> demand elasticity (arc + log-log OLS)
```

| Module (`src/bond_engine/`) | Responsibility |
|---|---|
| `validation.py` | strict parsing; unknown fields and conventions are errors |
| `daycount.py`, `dates.py` | day-count registry, month arithmetic, calendars |
| `schedule.py`, `cashflows.py` | coupon dates and stubs; coupons, amortisation, floating |
| `curve.py` | zero curve and discount factors |
| `pricing.py`, `solver.py` | accrued, PV, risk; safeguarded Newton |
| `elasticity.py` | demand elasticity |
| `engine.py`, `batch.py`, `cli.py` | orchestration, batching, interface |

## Input

`{"bonds": [ {...}, ... ]}`; see `data/sample_bonds.json`. Rates are decimals
(`0.075` = 7.5%). Strings are recommended for numbers.

| Field | Values (default) |
|---|---|
| `bond_id`, `currency`, `face_value`, `issue_date`, `maturity_date` | required |
| `bond_type` | `FIXED` (default), `ZERO`, `FLOATING` |
| `coupon_rate` | required for `FIXED` |
| `coupon_frequency` | 1, 2, 4, 12 (required; for `ZERO` it sets the quasi-coupon grid) |
| `day_count` | `ACT_360`, `ACT_365F`, `30_360_BOND`, `30E_360`, `ACT_ACT_ISDA`, `ACT_ACT_ICMA` |
| `business_day_convention` | `UNADJUSTED`, `FOLLOWING` (default), `MODIFIED_FOLLOWING`, `PRECEDING`, `MODIFIED_PRECEDING` |
| `calendar`, `holidays` | `WEEKEND_ONLY` (default), `CUSTOM` + date list, `NONE` |
| `end_of_month`, `first_coupon_date`, `penultimate_coupon_date` | schedule and stubs |
| `amortization` | `[{date, amount}]` on coupon dates; remainder repaid at maturity |
| `call_schedule`, `put_schedule` | `[{date, price}]`, price per 100, on coupon dates |
| `ex_coupon_days` | 0-25 calendar days before payment |
| `spread`, `floor` (0), `cap`, `fixings` `[{date, rate}]` | floating only; `date` = accrual start |

`market`: `settlement_date` (required), then `yield` **or** `curve`
(`{as_of, compounding_frequency, points:[{tenor_years, zero_rate}]}`), and/or
`target_clean_price`. Optional: `compounding_frequency` (0 = continuous; default
coupon frequency), `z_spread`, `projection_curve`, `discount_date_basis`
(`UNADJUSTED` default, or `PAYMENT`).

With a target price the engine solves yield (no curve) or z-spread (curve). With a
yield or curve, the reported price uses that input; the solve is reported separately.

Demand CSV: `series_id,price,quantity`.

## Conventions and assumptions

- Prices are **per 100 of principal outstanding at settlement**; `present_value` and
  cash flows are in currency units.
- Coupon = outstanding x rate x day-count fraction over the **unadjusted** period.
- `dirty = sum CF_i * (1 + y/m)^(-m * t_i)`; `t_1` is (full first period - elapsed
  part), later periods are added one by one. This matters because 30/360 is not additive.
- Entitlement: a coupon is excluded once its accrual period has ended or it has been
  paid. For a settlement between a weekend accrual end and its rolled payment date,
  the coupon goes to the seller.
- Curve: linear interpolation on zero rates, flat extrapolation (warned), ACT/365F
  curve time. Floating forwards are single-curve unless `projection_curve` is given.
- Arithmetic: `decimal` with 34 digits, half-even; day counts are exact fractions;
  rounding only at output (8 dp prices, 2 dp money). `clean + accrued = dirty` exactly.
- Solver: float Newton/bisection to locate the root, then accepted only if the Decimal
  residual is within `1e-12` relative. Otherwise the status is `NO_SOLUTION` or
  `NOT_CONVERGED` and no value is returned.

## Not supported

Option-adjusted valuation of calls/puts (yields to each date only), inflation-linked
bonds, perpetuals, built-in national holiday calendars, T+n settlement derivation,
live market-data feeds, curve bootstrapping, streaming input. Sample data is synthetic.

## Reproducibility

The runtime has no third-party dependencies. Test dependencies are hash-locked in
`requirements-dev.lock`. The base image is pinned to a patch-level tag; for byte-level
pinning append its digest (`docker buildx imagetools inspect python:3.13.7-slim-bookworm`).
