# Problem 1: High-Precision Bond Pricing Engine

**Candidate Name:** Swamynathan Vijayakumar
**Institution & Roll Identifier:** VIT-AP University | 23BCB7041
**GitHub Repository Link:** [https://github.com/SWAMYNATHANV/yubi-challenge]  
**Target Commit Hash:** [42fea60ec90e54b5253fd7af4965277ed349caf4]

## 1. Problem Definition
Turn a bond term sheet and market input into an auditable valuation: dated cash flows, accrued interest, clean and dirty price, yield and risk. Small convention errors (day count, stubs, holidays) silently misprice, so identical inputs must give identical results and anything unsupported must be rejected. Demand elasticity is estimated from price and quantity observations.

## 2. Solution Approach with Use Case
Use case: a credit desk revalues a book of bonds.
1. Describe each bond and its market input in JSON.
2. Run one command.
3. Review the summary table; open JSON output for each cash flow, discount factor and applied convention.
4. Failed records carry an error code; others are unaffected.
5. Supply a traded price to get yield or z-spread, and a CSV for elasticity.

Decisions: Python for clarity and `decimal`, accepting lower speed than C++. Yields to call and worst instead of an option model I could not validate. File-based market data for reproducibility.

## 3. User Interface Design
Command line: readable table by default, `--json` for machines, documented exit codes. No GUI, since consumers are scripts and analysts.

## 4. System Architecture & Technical Approach
Pipeline: validation, schedule, cash flows, discounting, solver/risk; elasticity is separate.

- Price: `Σ CF_i (1+y/m)^(-m t_i)`, or curve discount factors with z-spread. `t_1` is the full period minus the elapsed part.
- Instruments: fixed, zero, floating (cap/floor), amortising, stubs, ex-coupon, call/put schedules.
- Day counts: six, computed as exact fractions.
- Arithmetic: 34-digit Decimal; rounding only at output.
- Solver: bracketed Newton with bisection fallback in float, accepted only on a Decimal residual below 1e-12 (relative).
- Elasticity: midpoint arc and log-log OLS with 95% t-interval, R², outlier flags.
- Data: immutable dataclasses; no runtime dependencies.
- Speed: one logarithm per bond; discount factors chain through cached period gaps.

## 5. Invariants, Concurrency & Edge Conditions
Tested invariants: clean + accrued = dirty exactly; price never rises with yield; principal repaid exactly in full; no flow after maturity; non-converged solves return no value; results independent of batch order and worker count; caller's Decimal settings have no effect.

Concurrency: a process pool over pure per-record functions, no shared mutable state, input order preserved.

Adversarial tests: month-end and leap dates, long/short stubs, negative yields, unattainable prices, duplicate IDs (all rejected), 3,000 mutated records, malformed files, oversized integers, zero quantities, outliers. Differential tests compare day counts, price, accrued, duration, convexity and amortising prices with QuantLib, and regression with SciPy. Floating, call and z-spread paths have no external reference.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Intel Xeon 2.10 GHz, 2 logical CPUs, Linux, CPython 3.13.18, not containerised. Synthetic data, seed 2026; `make bench`.

| Single bond (ms) | p50 | p95 | p99 |
|---|---|---|---|
| 5y semi-annual | 0.31 | 0.38 | 0.48 |
| 5y, solve yield | 0.73 | 0.88 | 1.00 |
| 30y monthly | 5.80 | 9.19 | 12.31 |
| 30y monthly, solve | 7.75 | 14.18 | 14.85 |

Mixed batch of 5,000 (7–30 years, 25% solves): 850 bonds/s on one worker, 1,401 on two. Peak parent memory 672 MB (benchmark holds two result sets).

Optimisation: removing repeated logarithms raised throughput from 309 to 748 bonds/s on a separate 3,000-bond set, with identical output.

## 7. Trade-Off Analysis & Scalability Limits
- Decimal gives platform-stable arithmetic but is far slower than vectorised floats.
- Full cash-flow audit trails cost memory and serialisation time.
- Processes avoid the GIL but pickle every record and result.

At 10× (50,000 bonds) memory breaks first, since all inputs and results are held at once. Remedy: JSON Lines streaming in bounded chunks and optional breakdowns. Then CPU: shard by bond across machines, as records are independent; cache schedules for repeated terms; move discounting to a compiled kernel if profiling justifies it.

## 8. AI Assistance Audit Log
Tools: Claude (Anthropic; configured model `claude-sonnet-5-5`) generated the code, documentation draft. Gemini for automation and testing.

Flaw: the AI computed discount time by applying the day count directly from settlement to each payment. Hand-written tests passed. Differential testing against QuantLib failed for a 30/360 monthly bond settling 31 December: clean price 113.15999 versus 113.16522.

Diagnosis: 30/360 is not additive; the direct count gave 15/360 where full period minus elapsed gives 14/360.

Fix: chain from `period − elapsed`, apply the same to ex-coupon accrual, and add a regression test plus month-end differential tests.


