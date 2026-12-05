# High-Precision Bond Pricing Engine: Requirements

Yubi Engineering Campus Challenge, Problem Statement 1.
Status: validated against the challenge PDF; reflects what is implemented.

## 0. Validation of the first draft

| # | Finding | Change |
|---|---|---|
| 1 | Formulas were corrupted by format-conversion markup and did not render | Rewritten |
| 2 | Scoring weights were missing | Added (section 2) |
| 3 | Mandate "no hardcoding / lookup tables; out-of-sample and stress inputs" was only partly covered | Added NFR-08, NFR-09 |
| 4 | The challenge names market data, but curves were only an extension | Zero curve and z-spread are core |
| 5 | "Complex term-sheet conventions" were mostly deferred | Zero, floating, amortising, call/put, stubs, holidays, ex-coupon are core |
| 6 | No duration, convexity or DV01 | Added FR-15 |
| 7 | Discount-time rule undefined; matters for non-additive 30/360 | Defined in 5.1 |
| 8 | "Non-negative cash flows" did not cover floaters or ex-coupon accrual | Floor >= 0; accrued may be negative in ex-coupon window |
| 9 | Elasticity had no uncertainty measure | Standard error, 95% interval, R-squared required |
| 10 | No independent correctness oracle | Differential tests against QuantLib and SciPy |
| 11 | A commit cannot contain its own SHA | See section 9 |

## 1. Challenge statement
Deterministic, high-throughput bond pricing engine handling market data, complex
term-sheet conventions, day-count fractions, cash-flow schedules and price elasticity
of demand.

## 2. Mandates and scoring
- Layout: `README.md`, `SUBMISSION.md`, `Dockerfile` or lockfile, `src/`, `tests/`.
- One command builds and runs on sample data within 3 minutes.
- Strictly pinned dependencies.
- Automated invariant verification.
- No hardcoded logic, lookup tables or over-fitting.
- No commits after Sunday 5:00 PM IST.
- Scoring: correctness and invariants 35%; engineering rigour 25%; performance and
  quantitative depth 20%; live technical defence 20%.

## 3. Scope
**In:** fixed, zero and floating bonds; amortisation; call/put yields; stubs; custom
holidays; ex-coupon; flat yield or zero curve; yield and z-spread solving; rate risk;
demand elasticity; batch CLI.

**Out:** option-adjusted pricing, inflation-linked, perpetuals, built-in national
calendars, T+n derivation, live feeds, curve bootstrapping, GUI, streaming input.

## 4. Functional requirements
| ID | Requirement |
|---|---|
| FR-01 | Ingest documented JSON bond terms and market inputs |
| FR-02 | Reject missing, unknown, inconsistent or unsupported terms with error codes |
| FR-03 | Generate coupon schedules, including short/long stubs and end-of-month rule |
| FR-04 | Day counts: ACT/360, ACT/365F, 30/360 Bond Basis, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA |
| FR-05 | Business-day adjustment with supplied calendar (accrual stays unadjusted) |
| FR-06 | Auditable coupon and principal cash flows |
| FR-07 | Accrued interest, including ex-coupon |
| FR-08 | Discount by flat yield (periodic or continuous) or zero curve plus spread |
| FR-09 | Dirty, accrued, clean per 100 outstanding |
| FR-10 | Solve yield or z-spread; report status, iterations, residual |
| FR-11 | Arc and log-log elasticity with uncertainty and caveats |
| FR-12 | Isolated, order-preserving batch processing |
| FR-13 | Input hash, engine version, conventions and cash-flow breakdown in results |
| FR-14 | One-command sample run |
| FR-15 | Macaulay and modified duration, convexity, DV01; effective duration for curves |
| FR-16 | Yield to each call/put date, yield-to-worst and price-to-worst over calls |

## 5. Mathematics

### 5.1 Present value
    dirty = sum_i CF_i * (1 + y/m) ^ (-m * t_i)          (continuous: exp(-y * t_i))
    t_1   = yf(start, first_payment) - yf(start, settlement)
    t_i   = t_(i-1) + yf(payment_(i-1), payment_i)

Curve: `dirty = sum_i CF_i * DF(d_i, z) / DF(settlement, 0)`.

### 5.2 Price decomposition
`clean = dirty - accrued`, exact after rounding.

### 5.3 Elasticity
    arc:      ((Q2 - Q1) / mean(Q)) / ((P2 - P1) / mean(P))
    log-log:  ln Q = a + b ln P + e          (b is the elasticity)

Observational data does not establish causality.

### 5.4 Solving
Bracketed, safeguarded Newton; accept only if the Decimal price residual is below
1e-12 relative; at most 200 search iterations. All flows are non-negative, so price is
monotone and a root is unique.

## 6. Non-functional requirements
| ID | Requirement |
|---|---|
| NFR-01 | Deterministic across runs, input order and worker count |
| NFR-02 | Decimal valuation arithmetic; float only for root search and statistics |
| NFR-03 | Round only at output |
| NFR-04 | Report measured p50/p95/p99, throughput, memory, machine and dataset |
| NFR-05 | A bad record never affects other records |
| NFR-06 | Standard-library runtime; hash-locked test dependencies |
| NFR-07 | Modular separation of conventions, schedule, pricing, analytics, interface |
| NFR-08 | No instrument-specific branches or precomputed results |
| NFR-09 | Seeded randomised, fuzz and stress tests |

## 7. Invariants
1. `clean + accrued = dirty`.
2. Price does not rise when yield rises.
3. Principal is repaid exactly in full, with the final amount at maturity.
4. No accrual period ends after maturity.
5. Cash flows already paid or entitled to the seller are not discounted.
6. A solver either meets tolerance or returns no value.
7. Unsupported conventions are rejected, never substituted.
8. All copies of a duplicated bond ID are rejected.

## 8. Test plan
Unit, reference, invariant, fuzz, differential (QuantLib, SciPy), stored-output
regression and benchmarks. Floating, call/put and z-spread behaviour has
unit and round-trip tests but no external oracle yet.

## 9. Submission checklist
- [ ] Fill name, roll number, repository URL and SHA in `SUBMISSION.md`.
- [ ] Add your own review to the AI audit log; keep it within 800 words.
- [ ] Push and confirm the CI container job passes (`make run`, `make test-docker`).
- [ ] Repository public or reviewer access granted.
- [ ] Send the coordinator name, roll number, problem title, URL and frozen SHA.
- [ ] No pushes after the cutoff.

A commit cannot contain its own hash. Put the SHA of the final code commit in
`SUBMISSION.md` with one last documentation-only commit, send the coordinator the SHA
of that last commit, and say that the two differ only in `SUBMISSION.md`. If the
coordinator has a different rule, follow theirs.
