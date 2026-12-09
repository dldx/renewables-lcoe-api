---
type: Concept
title: Renewable Project Finance DCF Engine
description: Core mathematical architecture of the period-by-period project finance DCF engine, DSCR debt sculpting, and breakeven tariff root solver.
tags: [dcf, project-finance, lcoe, dscr, debt-sculpting, root-solver, polars]
timestamp: 2026-12-06T19:55:00Z
---

# Project Finance DCF Engine Architecture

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

- **Senior Debt Tenor ($T_{\text{loan}}$):** Typically 15–18 years (aligned with statutory 15-year CfD contracts).
- **Target DSCR:** 1.25x – 1.35x.
- **UK Tax Rate:** 25.0%.
