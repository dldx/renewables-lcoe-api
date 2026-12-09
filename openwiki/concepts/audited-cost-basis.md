---
type: Concept
title: Audited Cost Basis and Rate-Sweep Harness
description: How the DCF engine's physical costs are pinned to the Green Rates audited technology-cost table, how DESNZ load factors, connection charges and contract terms are applied from the campaign's strike-input table, how the borrowing-cost and green-discount sweep works, and how the engine reproduces DESNZ's published 2030 LCOE.
tags: [cost-basis, rate-sweep, bankability, green-term-funding, provenance, calibration, desnz]
timestamp: 2026-12-09T21:10:00Z
---

# Why a Separate Cost Basis Exists

The engine's technology schemas are calibrated defaults from DESNZ *Electricity Generation Costs* and related
sources. The Green Rates campaign designated one row-level audited table as its single cost provenance chain:

```
<PyPSA-GB checkout>/data/public_ownership/financing/technology_costs.csv
```

Every row carries its own `source`, `source_page`, `price_year`, `real_or_nominal` and `status`, so a
published figure traces to the document that sets it. :mod:`cost_basis` reads that table and translates it
into the engine's assumption fields.

**The two calibrations disagreed materially**, which is why the module exists rather than relying on
defaults: offshore wind is 1,630 GBP/kW in `OffshoreWindAssumptions` but 2,670 GBP/kW in the audited table.
A project that clears its debt covenants at one CAPEX can fail at the other.

# Field and Unit Conversions

| Table column | Engine field | Conversion |
| :--- | :--- | :--- |
| `capex_power_gbp_per_kw` | `capital_expenditure_per_kw` | direct |
| `fixed_om_gbp_per_kw_year` | `o_m_cost_pct_of_capital_cost` | fraction = fixed O&M / total CAPEX; the engine multiplies it by `capital_cost`, recovering GBP/kW/year exactly |
| `variable_om_gbp_per_mwh` | `variable_om_per_mwh` | direct |
| `economic_life_years` | `project_lifetime_years` | direct; a longer loan tenor is capped at the life |
| `duration_hours` | `duration_hours` | storage rows only; a mismatch is refused |
| `capex_energy_gbp_per_kwh` | folded into CAPEX | `capex_power + capex_energy x duration_hours` |

Financing fields (debt cost, equity, gearing, DSCR, discount) are never touched: the table prices assets,
not money.

# Refusals, Stated Rather Than Papered Over

* **A two-hour battery is refused.** The table prices a four-hour lithium battery; its energy-CAPEX column
  is zero for every row as read on 2026-12-09, so a duration bin cannot be priced from distinct power and
  energy costs. Re-pricing a two-hour asset as four-hour would silently understate its cost.
* **A missing table is an error, not a fallback.** Falling back to the engine defaults is exactly how the
  two models diverged.
* **An unpriced technology is named.** The error lists the rows that do exist.

# The Rate Sweep

:mod:`rate_sweep` sweeps `cost_of_debt` against `green_discount_bps` for each technology, pricing it from
the audited table first, and reports the breakeven tariff, solved gearing and tax-adjusted WACC at every
grid point. :func:`implied_use_of_system_per_kw_year` and :func:`implied_capex_per_kw` measure how large a
missing cost would have to be to reproduce an observed price - attribution, not tuning - and
:func:`explain_gap` reports a reference case with and without its contract term.

**The discount is a debt-rate discount, and it passes through gearing and tax.** This is the key economics:
a 250 bps discount to debt moves WACC by roughly `gearing x discount x (1 - tax)`, which at 70-80% gearing
is 1.31-2.00 percentage points, not 2.50. Treating it as a direct WACC subtraction overstates the effect by
1.4x pre-tax to 1.9x post-tax.

Observed at audited costs, 6.25% debt, 250 bps:

| Technology | WACC without | WACC with | Gearing | Tariff without | Tariff with |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Offshore wind | 5.73% | 4.06% | 75.7% to 79.8% | 56.43 | 50.19 |
| Onshore wind | 5.77% | 4.21% | 71.6% to 75.4% | 39.69 | 35.89 |

# Repricing Changes the Answer

Breakeven tariff at a 6% debt rate, engine default versus audited table, in GBP/MWh. These figures isolate
the **cost-table** effect only; the sourced load factor and use-of-system charge are applied separately by
:mod:`cfd_inputs` and raise the tariff further.

| Technology | Engine default CAPEX | Audited CAPEX | Default tariff | Audited tariff | Change |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Offshore wind | 1,630 | 2,670 | 38.41 | 56.43 | +46.9% |
| Onshore wind | 940 | 1,380 | 36.14 | 39.31 | +8.8% |
| Solar PV | 310 | 530 | 37.42 | 59.01 | +57.7% |
| Lithium batteries (4 h) | 1,050 | 732.67 | 155.18 | 116.16 | −25.1% |

# Revenue Horizon and Use of System

Two features make the tariff object comparable to a CfD rather than to a pure life-amortised LCOE.

**`revenue_horizon_years`** is the contract term: the years for which the tariff is actually paid. A CfD pays
the strike for 15 years (AR4-AR6) or 20 years (AR7 and AR8), so capital must be recovered inside that term.
**`merchant_price_per_mwh`** is what the tail earns after the term; zero means the merchant tail is assumed
worthless, the conservative upper bound.

**`use_of_system_per_kw_year`** is the annual transmission and connection charge paid out of revenue.

Neither is assumed: [:mod:`cfd_inputs`](cfd_inputs.py) reads them, with the load factor and term, from the
campaign's transcribed DESNZ strike-input table (see the section below).

With `revenue_horizon_years` unset the tariff applies for the whole life, which is the previous behaviour and
keeps every existing caller unchanged.

With the sourced DESNZ inputs applied, offshore wind (2,670 GBP/kW, 30-year life):

| Borrowing cost | Life amortised | 15-year CfD | 20-year CfD |
| ---: | ---: | ---: | ---: |
| 4.50% | 87.54 | 125.75 | 105.46 |
| 6.25% | 93.08 | 129.24 | 108.99 |
| 7.50% | 97.00 | 132.00 | 111.89 |

Modelling the contract term raises the required tariff by 15% (20 years) to 36% (15 years) at a 7.5% debt
cost. A CfD strike is structurally above the published LCOE for the same asset.

# Sourced Inputs: Load Factor, Charge and Term

The cost table prices capital and operating cost. It does not carry the three inputs that decide whether a
tariff is comparable, all of which are in DESNZ *Electricity Generation Costs 2025* Annex A and in the
campaign's strike-input table (`data/market/support/cfd_strike_inputs_2050.csv`):

| Input | Annex A cell | Offshore | Onshore | Solar |
| :--- | :--- | ---: | ---: | ---: |
| Connection and use of system (row 37, GBP/MW/yr) | 86,700 / 17,700 / 1,600 | **86.7** | 17.7 | 1.6 |
| Net load factor, 2030 (row 4) | 48% / 36% / 12% | **0.48** | 0.36 | 0.12 |
| Contract term | AR8 20 years | 20 | 20 | 20 |
| Hurdle rate, medium (rows 38-40) | 8.9% / 7.6% / 7.6% | 8.9% | 7.6% | 7.6% |

Verified on 2026-12-09 against `annex-a-additional-estimates-and-key-assumptions-2025.xlsx`. The engine's own
defaults were materially out of line: 0.61 offshore load factor against DESNZ's 0.48, and no charge at all.

# Calibration: Reproducing the Published LCOE

DESNZ's 2030 estimates are life-amortised at its stated hurdle rate with no contract term, so that is the
comparison to make. At a 7.5% debt cost, DESNZ inputs applied:

| Technology | DESNZ LCOE (2024 real) | Model, life amortised | Gap |
| :--- | ---: | ---: | ---: |
| Fixed offshore wind | 103 | 97.00 | **-5.8%** |
| Onshore wind | 58 | 57.74 | **-0.4%** |
| Large scale solar PV | 60 | 58.61 | **-2.3%** |

The residual sits in the hurdle rate: the engine's sculpted project has a tax-adjusted WACC of 6.2-6.3%
against DESNZ's 7.6-8.9% medium hurdle, because DESNZ levelises at one hurdle rate while this engine solves a
debt schedule against an equity hurdle. Those are different objects and must be labelled as such.

**Auction clearing prices are not a calibration target.** In 2024 real terms (2012-to-2024 factor 1.39343,
fixed by DESNZ's published pairs) AR6 cleared at 82.03 and AR7 at 91.20 GBP/MWh against DESNZ's 103, i.e.
20.4% and 11.5% below; AR4, at its own financing, cleared 57% below a cost-consistent threshold. Those are
price observations, not cost benchmarks.

# Why the Use-of-System Charge Is Measured, Not Fitted

Inventing a charge to close a gap would be exactly the tuning the design review warned against. So the charge
is a sourced input, reported as its own line, and accompanied by two diagnostics -
:func:`implied_use_of_system_per_kw_year` and :func:`implied_capex_per_kw` - which state how large a missing
cost or how high a CAPEX would have to be to reproduce a given price. That converts a gap into an attribution
rather than a fit.

# Usage

```bash
# Sweep every supported technology against the audited table
.venv/bin/python rate_sweep.py --markdown

# One technology, CSV for downstream analysis
.venv/bin/python rate_sweep.py --technology "Offshore wind" --csv

# Tests
.venv/bin/python -m unittest discover -s tests -v
```

Python, applying the full sourced basis:

```python
import cost_basis, cfd_inputs

cost = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
priced = cfd_inputs.apply_cfd_inputs(cost, technology="Offshore wind").assumptions
# priced.capacity_factor == 0.48, priced.use_of_system_per_kw_year == 86.7,
# priced.revenue_horizon_years == 20, with the Annex A source cells in .provenance()
```

Environment overrides: `GREEN_RATES_COST_TABLE` names the table directly; `PYPSA_GB_ROOT` and
`GREEN_RATES_ROOT` name checkouts that may carry it.

# From One Project to the Pipeline: `pipeline_screen.py`

R1's sweep prices a representative project. R2's screen (`pipeline_screen.py`) prices the **actual
development pipeline** and asks what the auction is allowed to pay for it.

* **Capacity and status** come from the DESNZ REPD extract (`GREEN_RATES_REPD_EXTRACT`, or the partitioned
  tree under the green-rates checkout). The latest dated partition is resolved by parsing the `date=`
  segment, not by string order, because `month=10` sorts before `month=9`.
* **The hurdle is an administrative strike price, not a clearing price.** `admin_strikes.py` reads
  `data/market/lccc/cfd_administrative_strike_prices.csv` and normalises every published base to 2024
  prices at 1.39343; a price year without a sourced deflator is refused. A project whose required revenue
  exceeds the cap cannot bid at any price the auction may pay — that is the AR5 mechanism (offshore cap
  £44.00/MWh in 2012 prices, zero bids). A clearing price is the outcome for projects that were already
  cheap enough to bid, so it cannot count the ones that stayed out.
* **Cohorts, not projects.** The engine prices one tariff per (technology, contract term), so every scheme
  in a cohort shares it and the cohort either clears or does not. The output is therefore a *threshold*
  borrowing cost per cohort, and "GW clearing" moves in steps. This is stated as a limitation, not smoothed
  over.
* **Contracted capacity is excluded.** A scheme holding a CfD has a fixed price and cannot be re-priced by
  an incoming auction; the screen has no observation of the cost basis it bid on.
* **Unpriced capacity is reported, not dropped.** Batteries (no CfD pot and no cap; a battery is paid an
  arbitrage spread) and the storage rows (the audited table's energy CAPEX is zero) are listed with their
  reason and their GW.

The δ result generalises cleanly. A debt-facility discount changes only the effective debt rate, so the
borrowing cost at which the required tariff equals the cap rises by **exactly δ**. At the screen's binding
80% gearing cap that is 1.50 pp of WACC for a 250 bps dose, i.e. `gearing x δ x (1 - tax)`. Stating the
mechanism as "δ of borrowing-cost relief" is exact and holds whatever the calibration; stating it as a
WACC effect requires the gearing and tax assumptions to be named alongside.

R3 (`delta_requirements.py`) turns that identity into the policy table. For every screenable REPD project
and grid rate it reports `max(0, (i - threshold) * 10000)` bps, zero where the project already clears, and
a labelled bound where the threshold is outside the grid. It then aggregates the *change in clearing sets*
for 0 -> 100, 100 -> 200 and 200 -> 250 bps. This is the correct meaning of "GW enabled": it is zero where
capacity already clears, zero where the requirement exceeds the dose, and conditional on the debt rate
everywhere else. Exact duplicate REPD rows are collapsed; a repeated `ref_id` with conflicting attributes
is refused rather than silently de-duplicated.

`model.calculate_lcoe` was also hardened in this pass. Its old fallback retried a failed `fsolve` with a
guess ten units higher, which recursed to `RecursionError` for some perfectly ordinary parameter
combinations (an offshore project at 7.75% debt, 15-year term and £1,500/kW could not be priced at all).
The fast solve is now checked against the equity residual and a bracketed root solve is used when it is not
a root, so a poor initial guess costs time rather than correctness.

# Citations

[1] Green Rates, `data/public_ownership/financing/technology_costs.csv` in the PyPSA-GB checkout - the audited
cost table; each row names DESNZ *Electricity Generation Costs* 2023/2025 Annex A, BEIS *Electricity
Generation Costs 2020*, BEIS *Storage Cost and Technical Assumptions 2018*, IRENA, or the NESO FES 2025
economics workbook.

[2] Green Rates, `openwiki/modelling/capacity-expansion-sequencing-decision.md` in the green-rates repository -
the decision that this work is the campaign's first deliverable, and the delta-semantics and CAPEX
reconciliation it requires.

[3] Low Carbon Contracts Company (LCCC), *Contracts for Difference Allocation Rounds 1 to 7 Results and
Historical Register*, 2026 - the observed clearing prices used as the calibration reference.

[4] Department for Energy Security and Net Zero (DESNZ), *Electricity Generation Costs 2023*, Annex A:
Capital Cost Benchmarks and Hurdle Rates, November 2023.

[5] DESNZ, *The Contracts for Difference (Allocation) Regulations 2014: Price and Pot Notice, Allocation Round
8*, 6 July 2026, Table 2 - the AR8 administrative strike prices in 2024 prices (offshore £113/MWh, onshore £92,
solar £75), read from `data/market/lccc/cfd_administrative_strike_prices.csv`.

[6] DESNZ, *Contracts for Difference (CfD): Budget Notice for the Fifth Allocation Round, 2023*, 16 March 2023,
Table 3 - the AR5 administrative strike prices in 2012 prices (offshore £44/MWh, onshore £53, solar £47), in the
same table.

[7] DESNZ, *Renewable Energy Planning Database: Quarterly Extract*, Q3 2026 (retrieved 2026-12-07) - technology,
capacity, development status and CfD allocation round for every registered GB scheme.
