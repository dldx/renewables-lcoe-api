"""Project-finance DCF engine: breakeven tariff (LCOE / required strike) for a debt-financed clean power asset.

**Conventions (audit 2026-12-09, findings D-C1, D-C2 and D-M7; see ``schema.LEGACY_ENGINE_SETTINGS``).**

* **Price basis.** With ``price_basis="indexed"`` (the default) the model is fully nominal: the tariff, the
  merchant price and every operating cost are stated in t=0 real prices and indexed at ``cpi_inflation``,
  debt and equity rates are nominal, and tax is charged on nominal profit with historic-cost allowances.
  The solved tariff is a CPI-indexed strike in t=0 prices and is directly comparable with a CfD strike or an
  administrative strike price. ``price_basis="flat"`` is the legacy basis, which discounted a flat real
  tariff at nominal rates and overstated the required strike by 8-12% at 2% CPI.
* **After the contract term.** With ``post_term_operation="close_when_unprofitable"`` (the default) the
  plant closes permanently from the first post-term year whose merchant margin is negative, so the
  post-term cash flow is ``max(0, margin)``. The legacy ``"run_at_loss"`` kept paying O&M and use of system
  for the rest of the economic life with no revenue.
* **Debt.** Debt is sculpted to ``CFADS / DSCR`` over the loan tenor and sized at the lower of that NPV and
  the gearing cap. CFADS is post-tax by default (fixed-point iteration, because tax depends on interest),
  and capped debt is re-sculpted so it amortises across the full tenor. By default the sizing CFADS is
  taken at one-year P90 generation (``debt_sizing_case``) and the tenor is capped at the contract term
  (``loan_tenor_within_contract``), or set to the term less ``contract_debt_tail_years`` where that is given
  (offshore: 0, so 15 years for AR1-AR6 and 20 from AR7); the sized debt service is paid from P50 cash flow. There is no
  construction period: all capex is spent, and the debt drawn, at financial close (period 0).
* **Tax.** Losses are carried forward; when the plant closes the unrelieved allowance pool is deducted as a
  balancing allowance and the terminal loss is carried back three years (``tax_loss_relief``).
* **Solve.** The breakeven tariff sets post-tax equity NPV at the cost of equity to zero, solved by a
  bracketed root search (``solve_on="equity_npv"``); equity NPV is monotone in the tariff, so the root is
  unique even when the equity cash flows change sign more than once and IRR is not.

All money columns suffixed ``_mn`` are in thousands of the currency unit (``capital_cost / 1000``), as
before; the suffix is historical.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import Annotated, Iterable, List, Literal, Optional, Tuple

import numpy as np
import polars as pl
import pyxirr
from pyxirr import irr
from scipy.optimize import brentq, fsolve

from schema import (  # noqa: F401  (re-exported for callers that import assumption classes from here)
    LEGACY_ENGINE_SETTINGS,
    BESS2HourAssumptions,
    BESS4HourAssumptions,
    BESSAssumptions,
    FloatingOffshoreWindAssumptions,
    OffshoreWindAssumptions,
    OnshoreWindAssumptions,
    RenewableProjectAssumptions,
    SolarPVAssumptions,
    UKLargeScaleSolarAssumptions,
)

#: Fixed-point iteration limits for post-tax CFADS sculpting. Tax moves debt capacity by roughly
#: tax_rate x debt_rate x annuity / DSCR per unit of tax (about 0.1), so the iteration contracts quickly;
#: the limits are numerical safeguards, not calibration.
_POST_TAX_MAX_ITERATIONS = 200
_POST_TAX_TOLERANCE = 1e-9

#: Years over which a terminal trading loss may be carried back (Corporation Tax Act 2010 s.39).
_TERMINAL_LOSS_CARRY_BACK_YEARS = 3

#: The model's column order. New columns are appended so that positional readers keep working.
MODEL_COLUMNS = (
    "Period",
    "Capacity_MW",
    "Capacity_Factor",
    "Tariff_per_MWh",
    "Total_Generation_MWh",
    "Total_Revenues_mn",
    "O_M_Costs_mn",
    "Use_Of_System_Costs_mn",
    "Charging_Costs_mn",
    "Total_Operating_Costs_mn",
    "EBITDA_mn",
    "CFADS_mn",
    "Debt_Outstanding_BoP_mn",
    "Interest_Expense_mn",
    "Amortization_mn",
    "Target_Debt_Service_mn",
    "Debt_Outstanding_EoP_mn",
    "DSCR",
    "Depreciation_mn",
    "Taxable_Income_mn",
    "Tax_Liability_mn",
    "Post_Tax_Net_Equity_Cashflow_mn",
    "Insurance_Costs_mn",
    "Price_Index",
    "Operating",
    "Debt_Rate",
    "Sizing_CFADS_mn",
)


@dataclass
class _Cashflows:
    """The engine's period-by-period arrays for one tariff (index 0 is financial close)."""

    period: np.ndarray
    capacity_mw: np.ndarray
    capacity_factor: np.ndarray
    tariff_nominal: np.ndarray
    generation_mwh: np.ndarray
    revenue: np.ndarray
    om: np.ndarray
    use_of_system: np.ndarray
    insurance: np.ndarray
    charging: np.ndarray
    operating_costs: np.ndarray
    ebitda: np.ndarray
    cfads: np.ndarray
    debt_bop: np.ndarray
    interest: np.ndarray
    amortisation: np.ndarray
    debt_service: np.ndarray
    debt_eop: np.ndarray
    dscr: np.ndarray
    allowances: np.ndarray
    taxable_income: np.ndarray
    tax: np.ndarray
    equity_cashflow: np.ndarray
    price_index: np.ndarray
    operating: np.ndarray
    debt_rate: np.ndarray
    sizing_cfads: np.ndarray
    debt_pct: float
    min_dscr: Optional[float]
    cost_of_equity: float
    tenor: int
    cessation_period: int


def _is_bess(assumptions: RenewableProjectAssumptions) -> bool:
    return assumptions.duration_hours is not None and assumptions.cycles_per_day is not None


def _tariff_by_period(assumptions: RenewableProjectAssumptions, tariff, period: np.ndarray) -> np.ndarray:
    """Real (t=0 price) tariff per period: the contract tariff inside the revenue horizon, merchant after.

    A CfD pays its strike for a contract term (15 years in AR4-AR6, 20 in AR7), not for the asset's whole
    life. With ``revenue_horizon_years`` set, the tail earns ``merchant_price_per_mwh``; unset, the tariff
    applies for the full life. A per-period sequence of length ``project_lifetime_years + 1`` is used as is.
    """
    if np.ndim(tariff) == 0:
        contract = np.full(period.shape, float(tariff))
    else:
        contract = np.asarray(list(tariff), dtype=float)
        if contract.shape != period.shape:
            raise ValueError(f"a per-period tariff needs {period.size} values, got {contract.size}")
    horizon = assumptions.revenue_horizon_years
    price = contract.copy()
    if horizon is not None:
        price = np.where(period <= horizon, contract, float(assumptions.merchant_price_per_mwh))
    price[0] = 0.0
    return price


def _debt_rates(assumptions: RenewableProjectAssumptions, period: np.ndarray) -> np.ndarray:
    """Debt rate charged in each period: discounted while the green facility runs, commercial afterwards."""
    discounted = float(assumptions.effective_cost_of_debt)
    rates = np.full(period.shape, discounted)
    if assumptions.green_discount_years is not None:
        commercial = max(0.0001, float(assumptions.cost_of_debt if assumptions.cost_of_debt is not None else 0.05))
        rates = np.where(period > assumptions.green_discount_years, commercial, rates)
    rates[0] = 0.0
    return rates


def _allowances(
    assumptions: RenewableProjectAssumptions, capex: float, lifetime: int, last_period: int, balancing: bool
) -> np.ndarray:
    """Tax allowances per period, ending at ``last_period``; with ``balancing`` the pool is cleared there."""
    out = np.zeros(lifetime + 1)
    if assumptions.tax_depreciation == "straight_line":
        annual = capex / lifetime
        out[1 : last_period + 1] = annual
        if balancing and last_period < lifetime:
            out[last_period] += capex - annual * last_period
        return out
    rate = float(assumptions.capital_allowance_rate)
    pool = capex
    for p in range(1, last_period + 1):
        if balancing and p == last_period:
            out[p] = pool
            pool = 0.0
        else:
            out[p] = rate * pool
            pool -= out[p]
    return out


def _tax(
    assumptions: RenewableProjectAssumptions,
    ebitda: np.ndarray,
    interest: np.ndarray,
    allowances: np.ndarray,
    cessation_period: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Corporation tax per period and the taxable income it is charged on."""
    rate = float(assumptions.tax_rate)
    taxable = ebitda - allowances - interest
    taxable[0] = 0.0
    if not assumptions.tax_loss_relief:
        # Legacy: a loss is forfeited (tax floored at zero each year).
        return np.maximum(0.0, rate * taxable), taxable
    tax = np.zeros_like(taxable)
    taxed_base = np.zeros_like(taxable)
    losses_carried = 0.0
    for p in range(1, taxable.size):
        income = float(taxable[p])
        if income >= 0.0:
            used = min(losses_carried, income)
            losses_carried -= used
            taxed_base[p] = income - used
            tax[p] = rate * taxed_base[p]
        elif p == cessation_period:
            # Terminal loss relief: carry the final period's loss back against taxed profits, latest first.
            remaining = -income
            relieved = 0.0
            for q in range(p - 1, max(0, p - _TERMINAL_LOSS_CARRY_BACK_YEARS - 1), -1):
                take = min(remaining, taxed_base[q])
                taxed_base[q] -= take
                remaining -= take
                relieved += take
                if remaining <= 0.0:
                    break
            tax[p] = -rate * relieved
        else:
            losses_carried += -income
    return tax, taxable


def _debt_schedule(
    assumptions: RenewableProjectAssumptions,
    cfads: np.ndarray,
    capex: float,
    rates: np.ndarray,
    tenor: int,
) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Size and amortise senior debt. Returns (debt %, BoP, interest, amortisation, debt service, EoP)."""
    size = cfads.size
    period = np.arange(size)
    in_tenor = (period >= 1) & (period <= tenor)
    sculpted = assumptions.targetting_dscr or assumptions.debt_pct_of_capital_cost is None
    profile = np.zeros(size)
    if sculpted:
        target_dscr = assumptions.dscr or 1.30
        target_service = np.where(in_tenor, np.maximum(0.0, cfads / target_dscr), 0.0)
        discount = np.cumprod(1.0 / (1.0 + rates))
        capacity = float(np.sum(target_service * discount))
        raw_pct = capacity / capex if capex > 0 else 0.0
        max_gearing = getattr(assumptions, "max_debt_pct", 0.85)
        debt_pct = max(0.0, min(max_gearing, raw_pct))
        profile = target_service
        if assumptions.resculpt_capped_debt and raw_pct > max_gearing and capacity > 0.0:
            # Re-sculpt the capped debt so it amortises over the whole tenor at a DSCR above target.
            profile = target_service * (debt_pct * capex / capacity)
    else:
        debt_pct = float(assumptions.debt_pct_of_capital_cost or 0.0)

    opening = debt_pct * capex
    bop = np.zeros(size)
    interest = np.zeros(size)
    amortisation = np.zeros(size)
    eop = np.zeros(size)
    eop[0] = opening
    for p in range(1, size):
        bop[p] = eop[p - 1]
        if p <= tenor:
            interest[p] = bop[p] * rates[p]
            if sculpted:
                amortisation[p] = min(profile[p] - interest[p], bop[p])
            else:
                amortisation[p] = opening / tenor
        eop[p] = bop[p] - amortisation[p]
    bop[0] = np.nan
    return debt_pct, bop, interest, amortisation, interest + amortisation, eop


def _cashflows(assumptions: RenewableProjectAssumptions, tariff, close_after: Optional[int] = None) -> _Cashflows:
    """Run the engine for one tariff and return every period-by-period array.

    ``close_after`` forces closure after that period in addition to the merchant-margin rule; it is how
    :func:`_operated_cashflows` tests closing at the end of the term against operating the merchant tail.
    """
    a = assumptions
    lifetime = int(a.project_lifetime_years)
    period = np.arange(lifetime + 1)
    years = period.astype(float)
    in_operation = period >= 1
    capex = a.capital_cost / 1000.0

    bess = _is_bess(a)
    if bess:
        base_capacity_factor = (a.duration_hours * a.cycles_per_day * 365.0) / 8760.0
    else:
        base_capacity_factor = a.capacity_factor
    degradation = (1.0 - a.degradation_rate) ** np.maximum(years - 1.0, 0.0)

    if a.price_basis == "indexed":
        price_index = (1.0 + float(a.cpi_inflation)) ** years
    else:
        price_index = np.ones(lifetime + 1)

    # Operating flag: closes permanently from the first post-term year whose merchant margin is negative.
    operating = in_operation.copy()
    rte = a.round_trip_efficiency or 1.0
    charging_cost = a.charging_cost_per_mwh or 0.0
    real_price = _tariff_by_period(a, tariff, period)

    def _components(flag: np.ndarray, output_scale: float = 1.0):
        # ``output_scale`` < 1 gives the debt-sizing case (one-year P90 output); fixed costs do not scale.
        capacity_mw = np.where(flag, a.capacity_mw, 0.0)
        capacity_factor = np.where(flag, base_capacity_factor * degradation, 0.0) * output_scale
        if bess:
            generation = np.where(
                flag, a.capacity_mw * a.duration_hours * a.cycles_per_day * 365.0 * degradation, 0.0
            ) * output_scale
        else:
            generation = capacity_mw * capacity_factor * 8760.0
        tariff_nominal = real_price * price_index
        revenue = generation * tariff_nominal / 1000.0
        fixed_om = np.where(flag, capex * a.o_m_cost_pct_of_capital_cost, 0.0) * price_index
        variable_om = generation * a.variable_om_per_mwh / 1000.0 * price_index
        # capacity_mw x 1000 kW/MW x currency/kW/year, in the model's thousands (as capital_cost / 1000).
        use_of_system = np.where(flag, a.capacity_mw * a.use_of_system_per_kw_year, 0.0) * price_index
        insurance = np.where(flag, a.capacity_mw * a.insurance_per_kw_year, 0.0) * price_index
        charging = (generation / rte) * charging_cost / 1000.0 * price_index if charging_cost > 0 else np.zeros(lifetime + 1)
        om = fixed_om + variable_om
        operating_costs = om + charging + use_of_system + insurance
        return capacity_mw, capacity_factor, generation, tariff_nominal, revenue, om, use_of_system, insurance, charging, operating_costs

    parts = _components(operating)
    horizon = a.revenue_horizon_years
    if horizon is not None and a.post_term_operation == "close_when_unprofitable" and horizon < lifetime:
        margin = parts[4] - parts[9]
        closed = False
        for p in range(horizon + 1, lifetime + 1):
            if closed or margin[p] < 0.0 or (close_after is not None and p > close_after):
                closed = True
                operating[p] = False
        parts = _components(operating)
    (capacity_mw, capacity_factor, generation, tariff_nominal, revenue, om, use_of_system, insurance, charging,
     operating_costs) = parts
    ebitda = revenue - operating_costs
    ebitda[0] = 0.0
    cessation_period = int(period[operating].max()) if operating.any() else 0

    # Debt-sizing case: the same plant and closure decision at one-year P90 output (lender convention).
    sizing_scale = float(a.p90_one_year_generation_ratio) if a.debt_sizing_case == "p90_one_year" else 1.0
    if sizing_scale != 1.0:
        sized = _components(operating, sizing_scale)
        sizing_ebitda = sized[4] - sized[9]
        sizing_ebitda[0] = 0.0
    else:
        sizing_ebitda = ebitda

    tenor = int(a.loan_tenor_years or lifetime)
    if a.loan_tenor_within_contract and horizon is not None:
        # Debt is repaid from contracted revenue: no senior debt is sized on the merchant tail.
        if a.contract_debt_tail_years is not None:
            tenor = max(1, int(horizon) - int(a.contract_debt_tail_years))
        else:
            tenor = min(tenor, int(horizon))
    rates = _debt_rates(a, period)
    balancing = bool(a.tax_loss_relief)
    allowances = _allowances(a, capex, lifetime, cessation_period if balancing else lifetime, balancing)

    post_tax = a.cfads_basis == "post_tax"
    tax = np.zeros(lifetime + 1)
    sizing_tax = np.zeros(lifetime + 1)
    for _ in range(_POST_TAX_MAX_ITERATIONS):
        sizing_cfads = sizing_ebitda - sizing_tax if post_tax else sizing_ebitda.copy()
        debt_pct, bop, interest, amortisation, debt_service, eop = _debt_schedule(
            a, sizing_cfads, capex, rates, tenor
        )
        new_tax, taxable = _tax(a, ebitda, interest, allowances, cessation_period)
        if sizing_ebitda is ebitda:
            new_sizing_tax = new_tax
        else:
            new_sizing_tax, _ = _tax(a, sizing_ebitda, interest, allowances, cessation_period)
        if not post_tax:
            tax, sizing_tax = new_tax, new_sizing_tax
            break
        converged = float(np.max(np.abs(new_sizing_tax - sizing_tax))) <= _POST_TAX_TOLERANCE * max(1.0, capex)
        tax, sizing_tax = new_tax, new_sizing_tax
        if converged:
            break
    cfads = ebitda - tax if post_tax else ebitda.copy()
    cfads[0] = 0.0
    sizing_cfads = sizing_ebitda - sizing_tax if post_tax else sizing_ebitda.copy()
    sizing_cfads[0] = 0.0

    with np.errstate(divide="ignore", invalid="ignore"):
        dscr = np.where((period >= 1) & (period <= tenor) & (debt_service > 1e-12), cfads / debt_service, np.nan)
    covered = dscr[~np.isnan(dscr)]
    min_dscr = float(covered.min()) if covered.size else None

    equity_cashflow = ebitda - debt_service - tax
    equity_cashflow[0] = -capex * (1.0 - debt_pct)

    return _Cashflows(
        period=period,
        capacity_mw=capacity_mw,
        capacity_factor=capacity_factor,
        tariff_nominal=tariff_nominal,
        generation_mwh=generation,
        revenue=revenue,
        om=om,
        use_of_system=use_of_system,
        insurance=insurance,
        charging=charging,
        operating_costs=operating_costs,
        ebitda=ebitda,
        cfads=cfads,
        debt_bop=bop,
        interest=interest,
        amortisation=amortisation,
        debt_service=debt_service,
        debt_eop=eop,
        dscr=dscr,
        allowances=allowances,
        taxable_income=taxable,
        tax=tax,
        equity_cashflow=equity_cashflow,
        price_index=price_index,
        operating=operating,
        debt_rate=rates,
        sizing_cfads=sizing_cfads,
        debt_pct=debt_pct,
        min_dscr=min_dscr,
        cost_of_equity=float(a.effective_cost_of_equity),
        tenor=tenor,
        cessation_period=cessation_period,
    )


def _npv(flows: _Cashflows) -> float:
    discount = (1.0 + flows.cost_of_equity) ** flows.period.astype(float)
    return float(np.sum(flows.equity_cashflow / discount))


def _operated_cashflows(assumptions: RenewableProjectAssumptions, tariff) -> _Cashflows:
    """Cash flows under the owner's better post-term choice: close at the end of the term, or run the
    merchant tail while its margin is positive.

    A positive pre-tax merchant margin does not always add value: under tax-loss relief, closing at the end
    of the term brings the balancing allowance and the terminal-loss carry-back forward against contract-era
    profits. With ``post_term_operation='close_when_unprofitable'`` the owner holds both options, so the engine
    takes whichever gives the higher post-tax equity NPV; the required tariff can then never rise with the
    merchant price.
    """
    flows = _cashflows(assumptions, tariff)
    horizon = assumptions.revenue_horizon_years
    if (
        assumptions.post_term_operation != "close_when_unprofitable"
        or horizon is None
        or flows.cessation_period <= horizon
    ):
        return flows
    at_term = _cashflows(assumptions, tariff, close_after=horizon)
    return at_term if _npv(at_term) > _npv(flows) else flows


def _frame(flows: _Cashflows) -> pl.DataFrame:
    """The period-by-period model as a DataFrame, in the historical column order plus appended columns."""
    dscr = [None if np.isnan(value) else float(value) for value in flows.dscr]
    bop = [None if np.isnan(value) else float(value) for value in flows.debt_bop]
    return pl.DataFrame(
        {
            "Period": flows.period.astype(np.int64),
            "Capacity_MW": flows.capacity_mw,
            "Capacity_Factor": flows.capacity_factor,
            "Tariff_per_MWh": flows.tariff_nominal,
            "Total_Generation_MWh": flows.generation_mwh,
            "Total_Revenues_mn": flows.revenue,
            "O_M_Costs_mn": flows.om,
            "Use_Of_System_Costs_mn": flows.use_of_system,
            "Charging_Costs_mn": flows.charging,
            "Total_Operating_Costs_mn": flows.operating_costs,
            "EBITDA_mn": flows.ebitda,
            "CFADS_mn": flows.cfads,
            "Debt_Outstanding_BoP_mn": pl.Series(bop, dtype=pl.Float64),
            "Interest_Expense_mn": flows.interest,
            "Amortization_mn": flows.amortisation,
            "Target_Debt_Service_mn": flows.debt_service,
            "Debt_Outstanding_EoP_mn": flows.debt_eop,
            "DSCR": pl.Series(dscr, dtype=pl.Float64),
            "Depreciation_mn": flows.allowances,
            "Taxable_Income_mn": flows.taxable_income,
            "Tax_Liability_mn": flows.tax,
            "Post_Tax_Net_Equity_Cashflow_mn": flows.equity_cashflow,
            "Insurance_Costs_mn": flows.insurance,
            "Price_Index": flows.price_index,
            "Operating": flows.operating,
            "Debt_Rate": flows.debt_rate,
            "Sizing_CFADS_mn": flows.sizing_cfads,
        }
    ).select(MODEL_COLUMNS)


def equity_npv(assumptions: RenewableProjectAssumptions, tariff: float) -> float:
    """Post-tax equity NPV at the (effective) cost of equity, in the model's thousands of currency units."""
    return _npv(_operated_cashflows(assumptions, tariff))


def calculate_cashflow_for_renewable_project(
    assumptions: RenewableProjectAssumptions,
    tariff: float | Iterable,
    return_model=False,
    errors: Literal["raise", "ignore"] = "raise",
) -> (
    Annotated[float | None, "Post-tax equity IRR - Cost of equity"]
    | Tuple[
        Annotated[pl.DataFrame, "Cashflow model"],
        Annotated[float | None, "Post-tax equity IRR"],
        Annotated[float, "Breakeven tariff"],
        Annotated[RenewableProjectAssumptions, "Assumptions"],
    ]
):
    """Calculate the cashflow for a renewable energy project using project-finance DCF mechanics.

    Args:
        assumptions: project parameters (CAPEX, O&M, financing, taxes, lifetime, price basis).
        tariff: the tariff / strike price per MWh in t=0 real prices (indexed when price_basis='indexed').
        return_model: whether to return the full period-by-period model.
        errors: handling of a non-convergent IRR ("raise" or "ignore").

    Returns:
        Post-tax equity IRR minus the cost of equity (if ``return_model`` is False), otherwise
        ``(model_df, post_tax_equity_irr, tariff, solved_assumptions)``. The solved assumptions carry the
        sized ``debt_pct_of_capital_cost`` and, in ``dscr``, the realised minimum DSCR over the periods with
        debt service (left unchanged when there is no debt service).
    """
    assert tariff is not None, "Tariff must be provided"
    solved = assumptions.model_copy(deep=True)
    flows = _operated_cashflows(solved, tariff)
    solved.debt_pct_of_capital_cost = flows.debt_pct
    if flows.min_dscr is not None:
        solved.dscr = flows.min_dscr

    # Sanity check: debt repaid at loan tenor.
    residual = flows.debt_eop[flows.tenor:]
    assert (residual < 0.001).all(), f"Debt outstanding at end of loan period is not zero: {residual}"

    try:
        post_tax_equity_irr = irr(flows.equity_cashflow)
    except pyxirr.InvalidPaymentsError:
        if errors == "ignore":
            post_tax_equity_irr = None
        elif solved.debt_pct_of_capital_cost == 1:
            raise AssertionError("The project is fully financed by debt so equity IRR is infinite.")
        else:
            raise AssertionError(
                f"The power tariff is too low so the project never breaks even. Please increase from {tariff}."
            )

    if return_model:
        return _frame(flows), post_tax_equity_irr, tariff, solved

    assert post_tax_equity_irr is not None, "Post-tax equity IRR could not be calculated"
    return post_tax_equity_irr - flows.cost_of_equity


def _equity_gap(assumptions: RenewableProjectAssumptions, tariff: float) -> float:
    """Post-tax equity IRR minus the cost of equity at one tariff, or a large negative if undefined.

    Used only by the legacy IRR solve. A negative-equity-cash-flow project has no IRR, which is a legitimate
    answer for a tariff that is too low, not an error.
    """
    try:
        _, post_tax_equity_irr, _, _ = calculate_cashflow_for_renewable_project(
            assumptions, float(tariff), return_model=True, errors="ignore"
        )
    except (AssertionError, ValueError, ZeroDivisionError):
        return -1.0
    if post_tax_equity_irr is None or not np.isfinite(post_tax_equity_irr):
        return -1.0
    return float(post_tax_equity_irr) - float(assumptions.effective_cost_of_equity)


def _solve_tariff_by_bracket(assumptions: RenewableProjectAssumptions, guess: float) -> float:
    """Legacy bracketed solve on the IRR gap, used when the fast IRR solve cannot converge."""
    low = 1.0
    if _equity_gap(assumptions, low) > 0.0:
        low = 0.01
    high = max(guess * 2.0, 40.0)
    for _ in range(40):
        if _equity_gap(assumptions, high) >= 0.0:
            break
        high *= 1.7
    else:
        raise ValueError(
            f"the breakeven tariff could not be bracketed: equity IRR stays below the cost of equity "
            f"at {high:.0f} per MWh"
        )
    return float(brentq(lambda rate: _equity_gap(assumptions, rate), low, high, xtol=1e-6, maxiter=200))


def _solve_tariff_on_npv(assumptions: RenewableProjectAssumptions, guess: float) -> float:
    """Breakeven tariff at which post-tax equity NPV at the cost of equity is zero.

    Equity NPV rises with the tariff (more revenue, or more debt at a rate below the cost of equity), so a
    bracket expanded outward from the guess contains exactly one root.
    """

    def residual(value: float) -> float:
        try:
            return equity_npv(assumptions, value)
        except AssertionError:
            # Debt not repaid at the tenor (only possible with manual gearing): treat as unfinanceable.
            return -1e18

    start = guess if guess and guess > 0 else 40.0
    value = residual(start)
    if value == 0.0:
        return float(start)
    step = max(1.0, 0.1 * abs(start))
    if value < 0.0:
        low = start
        high = start + step
        for _ in range(60):
            if residual(high) >= 0.0:
                break
            low, step = high, step * 2.0
            high = low + step
        else:
            raise ValueError(f"the breakeven tariff could not be bracketed below {high:.0f} per MWh")
    else:
        high = start
        low = start - step
        for _ in range(60):
            if residual(low) <= 0.0:
                break
            high, step = low, step * 2.0
            low = high - step
        else:
            raise ValueError(f"the breakeven tariff could not be bracketed above {low:.0f} per MWh")
    return float(brentq(residual, low, high, xtol=1e-7, maxiter=200))


def calculate_lcoe(
    assumptions: RenewableProjectAssumptions, LCOE_guess: float = 40.0, iter_count: int = 0
) -> Annotated[float, "LCOE"]:
    """Breakeven tariff (LCOE / LCOS, or the required CfD strike) at which equity earns its cost of equity.

    With ``price_basis="indexed"`` the result is a CPI-indexed tariff in t=0 real prices. The default solve
    (``solve_on="equity_npv"``) brackets the root of post-tax equity NPV; the legacy solve
    (``solve_on="equity_irr"``) is a single ``fsolve`` on IRR minus the cost of equity with a bracketed
    fallback, kept so that legacy results reproduce exactly.

    Args:
        assumptions: project parameters.
        LCOE_guess: initial tariff guess in currency/MWh; a close guess saves time but cannot cause failure.
        iter_count: retained for callers that pass it; unused.

    Returns:
        The breakeven tariff in currency/MWh.
    """
    if LCOE_guess == 40.0:
        charging_cost = getattr(assumptions, "charging_cost_per_mwh", 0.0) or 0.0
        rte = getattr(assumptions, "round_trip_efficiency", None) or 0.85
        if charging_cost > 0:
            LCOE_guess = (charging_cost / rte) + 50.0
        elif getattr(assumptions, "duration_hours", None) is not None:
            LCOE_guess = 60.0

    if assumptions.solve_on == "equity_npv":
        return _solve_tariff_on_npv(assumptions, float(LCOE_guess))

    objective_function = partial(calculate_cashflow_for_renewable_project, assumptions)
    try:
        candidate = float(fsolve(objective_function, float(LCOE_guess))[0] + 0.0001)
    except (ValueError, AssertionError, FloatingPointError, RecursionError):
        candidate = None
    if candidate is not None and candidate > 0.0 and abs(_equity_gap(assumptions, candidate)) < 1e-4:
        return candidate
    return _solve_tariff_by_bracket(assumptions, float(LCOE_guess))


def fisher_real_rate(nominal_rate: float, inflation: float) -> float:
    """The real rate implied by a nominal rate and inflation: (1 + i) / (1 + pi) - 1 (the Fisher identity)."""
    return (1.0 + nominal_rate) / (1.0 + inflation) - 1.0


def calculate_rate_sensitivity(
    assumptions: RenewableProjectAssumptions,
    debt_rates: Optional[List[float]] = None,
    green_discounts_bps: Optional[List[float]] = None,
) -> pl.DataFrame:
    """Evaluate LCOE and WACC sensitivity across borrowing rates and central bank green funding discounts.

    Args:
        assumptions: base technology assumptions.
        debt_rates: base commercial debt rates (e.g. [0.03, 0.04, 0.05, 0.06, 0.07, 0.08]).
        green_discounts_bps: policy rate discounts (e.g. [0, 100, 200, 250]).

    Returns:
        Table with columns [technology, currency, base_cost_of_debt, green_discount_bps,
        effective_cost_of_debt, debt_gearing, tax_adjusted_wacc_pct, lcoe, delta_vs_baseline_pct].
    """
    if debt_rates is None:
        debt_rates = [0.03, 0.04, 0.05, 0.06, 0.07, 0.08]
    if green_discounts_bps is None:
        green_discounts_bps = [0.0, 100.0, 200.0, 250.0]

    records = []
    # Baseline for percentage change calculation: a 6% commercial rate without discount.
    base_proj = assumptions.model_copy(update={"cost_of_debt": 0.06, "green_discount_bps": 0.0})
    baseline_lcoe = calculate_lcoe(base_proj)

    for r in debt_rates:
        for disc in green_discounts_bps:
            proj = assumptions.model_copy(update={"cost_of_debt": r, "green_discount_bps": disc})
            lcoe_val = calculate_lcoe(proj)
            delta_pct = (lcoe_val - baseline_lcoe) / baseline_lcoe * 100.0

            # Solve the cashflow model at the calculated LCOE to extract post-solution gearing and WACC.
            _, _, _, solved_proj = calculate_cashflow_for_renewable_project(
                proj, lcoe_val, return_model=True, errors="ignore"
            )

            records.append(
                {
                    "technology": proj.technology_name,
                    "currency": proj.currency,
                    "base_cost_of_debt": r,
                    "green_discount_bps": disc,
                    "effective_cost_of_debt": proj.effective_cost_of_debt,
                    "debt_gearing": round((solved_proj.debt_pct_of_capital_cost or 0) * 100, 1),
                    "tax_adjusted_wacc_pct": round((solved_proj.tax_adjusted_WACC or 0) * 100, 2),
                    "lcoe": round(lcoe_val, 2),
                    "delta_vs_baseline_pct": round(delta_pct, 2),
                }
            )

    return pl.DataFrame(records)
