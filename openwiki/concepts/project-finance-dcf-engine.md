---
type: Concept
title: Renewable Project Finance DCF Engine
description: Core mathematical architecture of the period-by-period project finance DCF engine, DSCR debt sculpting, and breakeven tariff root solver.
tags: [dcf, project-finance, lcoe, dscr, debt-sculpting, root-solver, polars]
timestamp: 2026-12-16T12:00:00Z
---

# Project Finance DCF Engine Architecture

## Correction (2026-12-09): Price Basis, Post-Term Closure, Debt Sizing and Tax

The engine described below was corrected after the full-project audit of 2026-12-09 (green-rates
`openwiki/reviews/project-audit-2026-12-09.md`, findings D-C1, D-C2, D-M3, D-M4, D-M7). Every change is a new
`RenewableProjectAssumptions` field whose **default is the corrected behaviour**; `schema.LEGACY_ENGINE_SETTINGS`
restores the old behaviour for reproduction.

| Field | Default | Meaning |
| :--- | :--- | :--- |
| `price_basis` | `"indexed"` | Tariff, fixed O&M, use of system, insurance and merchant price grow at `cpi_inflation` (CfD strikes are CPI-indexed); rates are nominal. `"flat"` is the legacy basis. |
| `cpi_inflation` | `0.02` | The 2% CPI target (Bank of England Act 1998 s.12, annual MPC remit). |
| `post_term_operation` | `"close_when_unprofitable"` | After `revenue_horizon_years` the plant closes when the merchant margin is negative, or at the term end where that gives a higher post-tax equity NPV. `"run_at_loss"` is legacy. |
| `cfads_basis` | `"post_tax"` | Debt is sculpted on EBITDA less tax (fixed-point iteration). `"pre_tax"` is legacy. |
| `resculpt_capped_debt` | `True` | When `max_debt_pct` binds, the debt-service profile is rescaled so the capped debt amortises over the full tenor. |
| `tax_loss_relief` | `True` | Losses carried forward (CTA 2010 ss.45, 45A); balancing allowance at cessation (CAA 2001); terminal loss carried back three years (CTA 2010 s.39). `False` floors tax at zero (legacy). |
| `tax_depreciation`, `capital_allowance_rate` | `"straight_line"`, `0.06` | Reducing-balance allowances at 6% (special rate, CAA 2001 s.104D) or 14% (main rate from 1 April 2026, s.56(1) as substituted by Finance Act 2026 s.28; 18% before) are options. |
| `insurance_per_kw_year` | `0.0` | Indexed fixed cost; `cost_basis.insurance_for` reads the DESNZ-basis value from PyPSA-GB `public_ownership.yaml`. |
| `green_discount_years` | `None` | δ applies for this many years, then the commercial rate (facility tenor). |
| `green_discount_pass_through` | `1.0` | Share of δ the lender passes to the project. |
| `cost_of_equity_rate_beta`, `cost_of_equity_reference_debt_rate` | `0.0`, `None` | `effective_cost_of_equity = ke + beta x (kd - reference)`. |
| `solve_on` | `"equity_npv"` | Breakeven tariff solved by bracketing post-tax equity NPV at the hurdle (`brentq`); `"equity_irr"` is the legacy IRR root. |

The realised minimum DSCR is now taken only over periods with debt service (it was `-inf` when the tenor
outran the revenue horizon). `model.fisher_real_rate` and `model.equity_npv` are exported. Regression references
are hand-computed (capital recovery factors, annuities, the Fisher identity) in `tests/test_engine_basis.py`.
The sections below describe the pre-correction formulation and are kept as the record of it.

## Merchant Price Cases (2026-12-13)

`merchant_price_per_mwh` (constant real price at t = 0, CPI-indexed under `price_basis="indexed"`) is now
set by the screens from `merchant_prices.py` rather than left at 0. `merchant_prices.resolve(value, *,
technology, model_year, term_years, life_years)` returns a number unchanged and resolves a case name:

| Case | Source | Offshore / onshore / solar, 20-year term, model year 2030 (£/MWh, 2024 prices) |
| :--- | :--- | :--- |
| `eep_reference` (central, `CENTRAL_CASE`) | DESNZ *Energy and emissions projections: 2024 to 2050* (3 Feb 2026), Annex M wholesale baseload, Reference | 100.43 / 100.43 / 90.66 |
| `eep_low` | Annex M, FFP_Low | 89.21 / 89.21 / 80.54 |
| `eep_high` | Annex M, FFP_High | 97.88 / 97.88 / 88.37 |
| `zero` | none (the bound; all results before 2026-12-13) | 0 / 0 / 0 |

The price is the mean of the Annex M baseload series over the post-contract window (`model_year + term` to
`model_year + life`, held at the 2050 value after 2050). It is multiplied by the 2025 output-weighted LCCC
IMRP capture ratio: wind 73.8211 / 80.6560 = 0.915 (Elexon FUELHH), solar 66.6455 / 80.6560 = 0.826
(Sheffield Solar PV_Live). Economic lives come from the audited cost table (offshore 30, onshore 25, solar
38 years). The basis follows DESNZ's ASP method, which counts wholesale revenue "after the end of the CfD"
(AR7 ASP methodology note, July 2025, p. 8). `pipeline_screen.py`, `delta_requirements.py` and
`contracted_cohorts.py` take `--merchant-case`. Their defaults are central, and every output carries the
resolved price (`merchant_price_gbp_per_mwh`). Caveats: the 2025 capture ratio is held constant, which
probably overstates late-life capture. Annex M uses the GDP deflator, the engine CPI. The specification
band's legacy row is always priced at zero. Tests: `tests/test_merchant_prices.py`.

## Debt Tenor and P90 Sizing (2026-12-15)

Two more `RenewableProjectAssumptions` fields; `schema.LEGACY_ENGINE_SETTINGS` switches both off.

| Field | Default | Meaning |
| :--- | :--- | :--- |
| `loan_tenor_within_contract` | `True` | Tenor = min(`loan_tenor_years`, `revenue_horizon_years`). No senior debt is sized on the merchant tail. |
| `contract_debt_tail_years` | `None`; offshore, onshore and large-scale solar `0` | When set, tenor = contract term minus this tail, replacing the class-default `loan_tenor_years`. Passing `loan_tenor_years` to the constructor without this field overrides the rule: the explicit tenor is used, capped at the contract term. `model_copy(update=...)` skips validation, so it does not trigger the override; set both fields there. `effective_loan_tenor_years` returns the tenor the model uses. Debt therefore runs to CfD expiry: 15 years for AR1-AR6, 20 from AR7. The class tenors (offshore 18, onshore and solar 15) apply only where there is no contract term (life-amortised R1). Onshore and solar were added on 2026-12-16; see below. |
| `debt_sizing_case` | `"p90_one_year"` | The target DSCR is applied to CFADS at one-year P90 output (`Sizing_CFADS_mn`). The sized debt service is paid from P50 cash flow, so the realised P50 DSCR is about 1.55 for offshore. `"p50"` is legacy. |
| `p90_one_year_generation_ratio` | wind 0.872, solar 0.920, other 1.0 | One-year P90 / P50 annual output. Revenue, variable O&M and charging scale with it; fixed costs do not. |

Evidence. UK offshore CfD debt is repaid by CfD expiry. For Dogger Bank A/B, the debt runs for construction
plus the 15-year CfD, about 19 years (Proximo Weekly, "Offshore wind on steroids", unnamed deal source).
Walney Extension's GBP 1,289m notes have a 15-year maturity matching the CfD (CA-CIB, *Project Bond Focus -
Wind*, August 2020, p. 5). Rating criteria size wind debt on P90 (1-year) generation, at a minimum DSCR of
1.30-1.40x on contracted cash flow and 1.70-2.00x on merchant cash flow (same source, p. 6). Wind ratio:
1 - 1.2816 x 10%. The 10% one-year total uncertainty is the central value of the one-year entries compiled in
Lee and Fields (2021), *Wind Energy Science* 6, 311-365, doi:10.5194/wes-6-311-2021, Table B6: 10.6%, 11%,
7.9-9.1%, and an offshore analyst average of 10%. Solar ratio: 33,604 / 36,533 MWh, the fixed-tilt PV P90e /
P50e (Dobos, Gilman and Kasberg 2012, NREL/CP-6A20-54488, Table 3). That figure covers weather variability
only, at Phoenix, so it is optimistic for Great Britain and is a placeholder.

**Construction period.** Not modelled. All capex is spent and the debt drawn at financial close (period 0),
and operation starts in period 1. There is no construction loan, no interest during construction and no
drawdown profile. The specification band's `capex_plus_10` row (`pipeline_screen.CONSTRUCTION_CAPEX_PROXY`)
stands in for it.

**Effect** (merchant central / zero, offshore, 7% debt):

| Case | Before | After |
| :--- | :--- | :--- |
| 15-year term | £84.42 / £104.07 | £89.80 / £106.48 |
| 20-year term (18-year tenor) | £86.21 / £94.18 | £88.35 / £96.53 |
| 20-year term, 20-year tenor (`contract_debt_tail_years=0`) | | £87.04 / £94.65 |
| Gearing, 20-year term | 66% / 75% | 57.7% / 67.3% (20-year tenor) |

Less debt lowers the required tariff only once debt costs more than equity after tax relief on interest:
above cost of equity / (1 - tax rate), which is 12.0% for offshore (9.0% / 0.75) and 11.3% for onshore and
solar (8.5% / 0.75). Some high-rate thresholds therefore move up. One example is R2 offshore at zero
merchant: 13.28% before, 13.34% after. This is a property of the fixed cost of equity, not of the sizing.
(Corrected 2026-12-16: the text said "above the cost of equity" and gave 13.57%, the figure for the
superseded 18-year tenor.) The modelled gearing (58-67% with the 20-year tenor) is below the ~70% reported at financial close for
East Anglia Three and Dogger Bank C. So either the 10% one-year uncertainty is conservative for offshore, or
those deals sized on a longer-horizon P90.

### Onshore wind and solar on the same rule (2026-12-16)

Until this date onshore wind and large-scale solar kept a 15-year tenor on a 20-year CfD while offshore debt
ran to expiry. Both now use `contract_debt_tail_years=0`. AR7 moved all three technologies from 15 to 20-year
contracts (DESNZ, *Further reforms to the CfD scheme for AR7: government response*, 15 July 2025, proposal
2.3). No UK onshore or solar CfD debt tenor was found, so this is an assumption carried over from offshore,
not an observed tenor. Contracts of 15 years, and all offshore results, are unchanged.

20-year contract, 7% debt, DESNZ-basis insurance included:

| Measure (merchant central / zero) | 15-year tenor | 20-year tenor |
| :--- | :--- | :--- |
| Onshore required tariff | £48.07 / £55.78 | £45.99 / £53.03 |
| Solar required tariff | £42.40 / £59.45 | £40.37 / £56.24 |
| Onshore gearing | 49.3% / 59.3% | 56.1% / 68.7% |
| Solar gearing | 42.5% / 62.5% | 48.7% / 73.1% |
| Onshore saving, permanent 250 bps | £3.14 / £3.79 | £4.31 / £5.25 |
| Solar saving, permanent 250 bps | £3.12 / £4.47 | £4.21 / £6.36 |
| Solar AR8 threshold, fixed cost of equity | above 16% / above 16% | above 16% / 14.68% |
| Solar AR8 threshold, equity-linked | 12.32% / 10.87% | 12.96% / 11.84% |
| Onshore AR8 threshold, equity-linked | 17.24% / 16.81% | 17.97% / 17.63% |

The zero-merchant solar threshold falls under the fixed cost of equity because, above 11.3%, debt costs more
than equity after tax and a longer loan carries it for longer. With the cost of equity moving with the debt
rate, the threshold rises instead. The equity-linked row is the one to quote at high debt rates.

## Overview

Unlike simplified levelised cost approximations, `renewable_lcoe.model` implements institutional project-finance cash flow waterfalls matching non-recourse infrastructure debt conventions:

1. **Revenue & Degradation:**
   $$\text{MWh}_t = \text{Capacity}_{\text{MW}} \times \text{CF}_t \times 8760 \times (1 - d)^{t-1}$$
   $$\text{Revenue}_t = \frac{\text{MWh}_t \times \text{Tariff}}{1000} \quad (\text{million units})$$

2. **Operating Income & CFADS:**
   $$\text{OPEX}_t = \text{Fixed O\&M}_t + \text{Variable O\&M}_t$$
   $$\text{CFADS}_t = \text{EBITDA}_t = \text{Revenue}_t - \text{OPEX}_t$$

3. **DSCR-Sculpted Senior Debt Sizing:**
   Senior debt service is sculpted directly to cash flows available for debt service (CFADS):
   $$\text{Target Debt Service}_t = \frac{\text{CFADS}_t}{\text{DSCR}}$$
   $$\text{Debt Capacity} = \text{NPV}(i_{\text{debt}}, \text{Target Debt Service}_{1 \dots T_{\text{loan}}})$$
   $$\text{Debt Gearing } g = \min\left(g_{\max}, \frac{\text{Debt Capacity}}{\text{CAPEX}}\right)$$

4. **Tax Waterfall:**
   - Straight-line capital depreciation over plant lifetime.
   - Period-by-period interest deduction.
   - Corporate tax liability with loss carry-forward/flooring at zero.

5. **Breakeven Tariff Solver (LCOE):**
   Using `scipy.optimize.fsolve` and `pyxirr.irr`, the engine finds the exact tariff $P^*$ such that:
   $$\text{Post-Tax Equity IRR}(P^*) - r_{\text{equity}} = 0$$

## Key Reference Parameters

- **Senior Debt Tenor ($T_{\text{loan}}$):** Capped at the CfD term since 2026-12-15 (see above).
- **Target DSCR:** 1.25x – 1.35x.
- **UK Tax Rate:** 25.0%.
