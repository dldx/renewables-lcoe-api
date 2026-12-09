---
type: Concept
title: Technology Schemas & UK Benchmarks
description: Canonical cost benchmarks, capital structure parameters, and technology schemas calibrated against UK DESNZ 2023 Generation Costs and CfD Allocation Rounds.
tags: [schemas, desnz, cfd, offshore-wind, onshore-wind, solar-pv, bess]
timestamp: 2026-12-06T19:55:00Z
---

# Technology Schemas & UK Cost Benchmarks

## Overview

`renewable_lcoe.schema` defines strongly-typed Pydantic V2 models for utility-scale clean power technologies.

### Canonical UK Technology Classes

| Class | Technology | Reference Scale | Net Load Factor | Total CAPEX (DESNZ Med) | Loan Tenor | Baseline LCOE |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `OffshoreWindAssumptions` | Fixed-bottom Offshore Wind | 1,000 MW | 61% | £1,630 / kW | 18 yrs | ~£36.5 / MWh |
| `FloatingOffshoreWindAssumptions` | Floating Offshore Wind | 400 MW | 58% | £2,590 / kW | 15 yrs | ~£73.2 / MWh |
| `OnshoreWindAssumptions` | Onshore Wind | 50 MW | 45% | £940 / kW | 15 yrs | ~£34.0 / MWh |
| `UKLargeScaleSolarAssumptions` | Ground-mounted Solar PV | 20 MW | 11% | £310 / kW | 15 yrs | ~£33.8 / MWh |
| `SolarPVAssumptions` | Generic / Global Solar PV | 30 MW | 10% | $670 / kW | 25 yrs | ~$79.1 / MWh |

### Green Rates / Policy Discount Parameters

Every technology model inherits:
- `green_discount_bps`: Central bank or policy refinancing discount in basis points (e.g. `200.0` for a 2.0% discount).
- `effective_cost_of_debt`: Dynamically computes $\max(0.01\%, i_{\text{debt}} - \delta)$.
- `max_debt_pct`: Imposes standard infrastructure debt covenants (80%–85% debt gearing cap).

# Citations

[1] [DESNZ Electricity Generation Costs 2023](https://www.gov.uk/government/publications/electricity-generation-costs-2023)
[2] [Contracts for Difference (CfD) Allocation Round 6 Results (2024)](https://www.gov.uk/government/publications/contracts-for-difference-cfd-allocation-round-6-results)
