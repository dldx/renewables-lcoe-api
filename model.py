from typing import Annotated, Dict, Iterable, List, Literal, Optional, Tuple, Union
import numpy as np
import polars as pl
from pyxirr import irr, npv
from functools import partial
import pyxirr
from scipy.optimize import fsolve

from schema import (
    RenewableProjectAssumptions,
    SolarPVAssumptions,
    UKLargeScaleSolarAssumptions,
    OffshoreWindAssumptions,
    FloatingOffshoreWindAssumptions,
    OnshoreWindAssumptions,
    BESSAssumptions,
    BESS2HourAssumptions,
    BESS4HourAssumptions,
)


def _tariff_expression(assumptions: RenewableProjectAssumptions, tariff: float | Iterable):
    """Tariff paid in each period: the contract tariff inside the revenue horizon, merchant price after.

    A CfD pays its strike for a contract term (15 years in AR4-AR6, 20 in AR7), not for the asset's whole
    life. With ``revenue_horizon_years`` set, capital must be recovered inside that term and the tail earns
    ``merchant_price_per_mwh``; with it unset, the tariff applies for the full life, which is the previous
    behaviour and keeps existing callers unchanged.
    """
    horizon = assumptions.revenue_horizon_years
    if horizon is None:
        return pl.when(pl.col("Period") > 0).then(tariff).otherwise(0)
    return (
        pl.when(pl.col("Period") == 0)
        .then(0)
        .when(pl.col("Period") <= horizon)
        .then(tariff)
        .otherwise(assumptions.merchant_price_per_mwh)
    )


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
    """Calculate the cashflow for a renewable energy project using detailed project-finance DCF mechanics.

    Args:
        assumptions (RenewableProjectAssumptions): Project parameters (CAPEX, O&M, financing, taxes, lifetime).
        tariff (float): The electricity tariff/strike price per MWh.
        return_model (bool, optional): Whether to return the full period-by-period model. Defaults to False.
        errors (Literal["raise", "ignore"], optional): Handling of non-convergent IRR. Defaults to "raise".

    Returns:
        float: Post-tax equity IRR - target cost of equity (if return_model is False).
        Tuple: (model_df, post_tax_equity_irr, tariff, assumptions) (if return_model is True).
    """

    assert tariff is not None, "Tariff must be provided"

    assumptions = assumptions.model_copy(deep=True)
    debt_rate = assumptions.effective_cost_of_debt

    is_bess = (
        assumptions.duration_hours is not None
        and assumptions.cycles_per_day is not None
    )

    if is_bess:
        base_capacity_factor = (assumptions.duration_hours * assumptions.cycles_per_day * 365.0) / 8760.0
    else:
        base_capacity_factor = assumptions.capacity_factor

    rte = assumptions.round_trip_efficiency or 1.0
    charging_cost = assumptions.charging_cost_per_mwh or 0.0

    # Create a dataframe, starting with the period
    model = pl.DataFrame(
        {
            "Period": [i for i in range(assumptions.project_lifetime_years + 1)],
        }
    )

    model = (
        model.with_columns(
            Capacity_MW=pl.when(pl.col("Period") > 0)
            .then(assumptions.capacity_mw)
            .otherwise(0),
            Capacity_Factor=pl.when(pl.col("Period") > 0)
            .then(base_capacity_factor)
            .otherwise(0),
            Tariff_per_MWh=_tariff_expression(assumptions, tariff),
        )
        # Take into account degradation
        .with_columns(
            Capacity_Factor=pl.when(pl.col("Period") > 0)
            .then(
                pl.col("Capacity_Factor")
                * (1 - assumptions.degradation_rate) ** (pl.col("Period") - 1)
            )
            .otherwise(0),
        )
        .with_columns(
            Total_Generation_MWh=pl.when(pl.col("Period") > 0)
            .then(
                assumptions.capacity_mw
                * assumptions.duration_hours
                * assumptions.cycles_per_day
                * 365.0
                * (1.0 - assumptions.degradation_rate) ** (pl.col("Period") - 1)
                if is_bess
                else pl.col("Capacity_MW") * pl.col("Capacity_Factor") * 8760.0
            )
            .otherwise(0.0),
        )
        .with_columns(
            Total_Revenues_mn=pl.col("Total_Generation_MWh")
            * pl.col("Tariff_per_MWh")
            / 1000,
            Fixed_O_M_Costs_mn=pl.when(pl.col("Period") > 0)
            .then(
                assumptions.capital_cost
                / 1000
                * assumptions.o_m_cost_pct_of_capital_cost
            )
            .otherwise(0),
            Variable_O_M_Costs_mn=pl.when(pl.col("Period") > 0)
            .then(
                pl.col("Total_Generation_MWh")
                * assumptions.variable_om_per_mwh
                / 1000
            )
            .otherwise(0),
            Use_Of_System_Costs_mn=pl.when(pl.col("Period") > 0)
            .then(
                # capacity_mw x 1000 kW/MW x GBP/kW/year, in the model's 'mn' units (as capital_cost/1000).
                assumptions.capacity_mw * assumptions.use_of_system_per_kw_year
            )
            .otherwise(0.0),
            Charging_Costs_mn=pl.when(pl.col("Period") > 0)
            .then(
                (pl.col("Total_Generation_MWh") / rte)
                * charging_cost
                / 1000
            )
            .otherwise(0.0)
            if charging_cost > 0
            else pl.lit(0.0),
        )
        .with_columns(
            O_M_Costs_mn=pl.col("Fixed_O_M_Costs_mn") + pl.col("Variable_O_M_Costs_mn"),
        )
        .with_columns(
            Total_Operating_Costs_mn=pl.col("O_M_Costs_mn")
            + pl.col("Charging_Costs_mn")
            + pl.col("Use_Of_System_Costs_mn"),
        )
        .with_columns(
            EBITDA_mn=pl.col("Total_Revenues_mn") - pl.col("Total_Operating_Costs_mn"),
        )
        .with_columns(
            CFADS_mn=pl.col("EBITDA_mn"),
        )
    )

    # Cap sculpted debt capacity at typical project finance covenants (max 85% debt gearing)
    # to ensure realistic equity participation and avoid infinite equity IRR singularities
    max_gearing = getattr(assumptions, "max_debt_pct", 0.85)

    # Calculate DSCR-sculpted debt % of capital cost if debt % is not provided
    if (assumptions.debt_pct_of_capital_cost is None) or assumptions.targetting_dscr:
        model = model.with_columns(
            Target_Debt_Service_mn=pl.when(
                (pl.col("Period") == 0) | (pl.col("Period") > assumptions.loan_tenor_years)
            )
            .then(0)
            .otherwise(pl.max_horizontal(0.0, pl.col("CFADS_mn") / (assumptions.dscr or 1.30))),
        )
        # Calculate debt % of capital cost by calculating NPV of debt service, and dividing by capital cost
        raw_debt_pct = pyxirr.npv(
            debt_rate,
            model.select("Target_Debt_Service_mn").__array__()[0 : assumptions.loan_tenor_years + 1, 0],
        ) / (assumptions.capital_cost / 1000)

        assumptions.debt_pct_of_capital_cost = max(0.0, min(max_gearing, float(raw_debt_pct)))

        assert (
            abs(assumptions.debt_pct_of_capital_cost + (assumptions.equity_pct_of_capital_cost or 0) - 1.0) < 0.001
        ), f"Debt and equity percentages do not add up to 100%. Debt: {assumptions.debt_pct_of_capital_cost:.1%}, Equity: {assumptions.equity_pct_of_capital_cost:.1%}"

    model = (
        model.with_columns(
            Debt_Outstanding_EoP_mn=pl.when(pl.col("Period") == 0)
            .then((assumptions.debt_pct_of_capital_cost or 0.0) * assumptions.capital_cost / 1000)
            .otherwise(0),
        )
        .with_columns(
            Interest_Expense_mn=pl.when(pl.col("Period") == 0)
            .then(0)
            .otherwise(pl.col("Debt_Outstanding_EoP_mn").shift(1) * debt_rate),
        )
    )

    # Calculate amortization, assuming a target DSCR
    if assumptions.targetting_dscr:
        model = model.with_columns(
            Amortization_mn=pl.when(pl.col("Period") == 0)
            .then(0)
            .otherwise(
                pl.min_horizontal(
                    pl.col("Target_Debt_Service_mn") - pl.col("Interest_Expense_mn"),
                    pl.col("Debt_Outstanding_EoP_mn").shift(1),
                )
            ),
        )
    else:
        # Equal amortization over the loan tenor
        tenor = assumptions.loan_tenor_years or assumptions.project_lifetime_years
        model = model.with_columns(
            Amortization_mn=pl.when((pl.col("Period") == 0) | (pl.col("Period") > tenor))
            .then(0)
            .otherwise(
                (assumptions.debt_pct_of_capital_cost or 0.0)
                * assumptions.capital_cost
                / 1000
                / tenor
            ),
        )

    model = (
        model.with_columns(
            Debt_Outstanding_EoP_mn=pl.when(pl.col("Period") == 0)
            .then(pl.col("Debt_Outstanding_EoP_mn"))
            .otherwise(pl.col("Debt_Outstanding_EoP_mn").shift(1) - pl.col("Amortization_mn")),
        )
        .with_columns(
            Debt_Outstanding_BoP_mn=pl.col("Debt_Outstanding_EoP_mn").shift(1),
        )
    )

    model_pd = model.to_pandas()
    tenor = assumptions.loan_tenor_years or assumptions.project_lifetime_years

    for period in model_pd["Period"]:
        if 1 < period <= tenor:
            model_pd.loc[period, "Interest_Expense_mn"] = (
                model_pd.loc[period, "Debt_Outstanding_BoP_mn"] * debt_rate
            )
            if assumptions.targetting_dscr:
                model_pd.loc[period, "Amortization_mn"] = min(
                    model_pd.loc[period, "Target_Debt_Service_mn"] - model_pd.loc[period, "Interest_Expense_mn"],
                    model_pd.loc[period, "Debt_Outstanding_BoP_mn"],
                )
            model_pd.loc[period, "Debt_Outstanding_EoP_mn"] = (
                model_pd.loc[period, "Debt_Outstanding_BoP_mn"] - model_pd.loc[period, "Amortization_mn"]
            )
            if period < tenor:
                model_pd.loc[period + 1, "Debt_Outstanding_BoP_mn"] = model_pd.loc[
                    period, "Debt_Outstanding_EoP_mn"
                ]

    model = pl.DataFrame(model_pd)

    # Recalculate Target Debt Service on the basis that loan may have been repaid early
    model = model.with_columns(
        Target_Debt_Service_mn=pl.col("Interest_Expense_mn") + pl.col("Amortization_mn")
    )
    if not assumptions.targetting_dscr:
        model = model.with_columns(
            Target_Debt_Service_mn=pl.when(pl.col("Period") == 0)
            .then(0)
            .otherwise(pl.col("Amortization_mn") + pl.col("Interest_Expense_mn")),
        )

    model = model.with_columns(
        DSCR=pl.when((pl.col("Period") == 0) | (pl.col("Period") > tenor))
        .then(None)
        .otherwise(pl.col("CFADS_mn") / pl.col("Target_Debt_Service_mn")),
    )

    assumptions.dscr = float(model["DSCR"].slice(1, tenor).min())

    model = (
        model.with_columns(
            # Straight-line depreciation
            Depreciation_mn=pl.when(pl.col("Period") > 0)
            .then(assumptions.capital_cost / 1000 / assumptions.project_lifetime_years)
            .otherwise(0),
        )
        .with_columns(
            Taxable_Income_mn=pl.col("EBITDA_mn") - pl.col("Depreciation_mn") - pl.col("Interest_Expense_mn"),
        )
        .with_columns(
            Tax_Liability_mn=pl.max_horizontal(0, assumptions.tax_rate * pl.col("Taxable_Income_mn"))
        )
        .with_columns(
            Post_Tax_Net_Equity_Cashflow_mn=pl.when(pl.col("Period") == 0)
            .then(-assumptions.capital_cost / 1000 * (assumptions.equity_pct_of_capital_cost or 0.0))
            .otherwise(
                pl.col("EBITDA_mn") - pl.col("Target_Debt_Service_mn") - pl.col("Tax_Liability_mn")
            )
        )
    )

    # Rearrange columns
    model = model[
        [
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
        ]
    ]

    # Sanity check: debt repaid at loan tenor
    assert (
        (model["Debt_Outstanding_EoP_mn"].slice(tenor,) < 0.001).all()
    ), f"Debt outstanding at end of loan period is not zero: {model['Debt_Outstanding_EoP_mn'].slice(tenor,)}"

    # Calculate Post-Tax Equity IRR
    try:
        post_tax_equity_irr = irr(model["Post_Tax_Net_Equity_Cashflow_mn"].to_numpy())
    except pyxirr.InvalidPaymentsError:
        if errors == "ignore":
            post_tax_equity_irr = None
        else:
            if assumptions.debt_pct_of_capital_cost == 1:
                raise AssertionError("The project is fully financed by debt so equity IRR is infinite.")
            else:
                raise AssertionError(
                    f"The power tariff is too low so the project never breaks even. Please increase from {tariff}."
                )

    if return_model:
        return model, post_tax_equity_irr, tariff, assumptions

    assert post_tax_equity_irr is not None, "Post-tax equity IRR could not be calculated"
    return post_tax_equity_irr - (assumptions.cost_of_equity or 0.10)


def _equity_gap(assumptions: RenewableProjectAssumptions, tariff: float) -> float:
    """Post-tax equity IRR minus the cost of equity at one tariff, or a large negative if undefined.

    A negative-equity-cash-flow project has no IRR, which is a legitimate answer for a tariff that is too
    low, not an error. The engine's assertion is caught here so the root solver can search across it.
    """
    try:
        _, post_tax_equity_irr, _, _ = calculate_cashflow_for_renewable_project(
            assumptions, float(tariff), return_model=True, errors="ignore"
        )
    except (AssertionError, ValueError, ZeroDivisionError):
        return -1.0
    if post_tax_equity_irr is None or not np.isfinite(post_tax_equity_irr):
        return -1.0
    return float(post_tax_equity_irr) - float(assumptions.cost_of_equity or 0.10)


def _solve_tariff_by_bracket(assumptions: RenewableProjectAssumptions, guess: float) -> float:
    """Bracketed solve for the breakeven tariff, used when the fast solve cannot converge.

    ``fsolve`` from a poor initial guess can fail outright, and the previous fallback (retry with a guess
    ten currency units higher) recursed until Python raised ``RecursionError``. That happened in practice:
    an offshore project at a 7.75% debt rate on a 15-year term with GBP 1,500/kW of CAPEX could not be
    priced at all, which blocked the AR5 back-test in ``pipeline_screen``. The residual is monotone in the
    tariff, so a bracket is the correct tool.
    """
    from scipy.optimize import brentq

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


def calculate_lcoe(
    assumptions: RenewableProjectAssumptions, LCOE_guess: float = 40.0, iter_count: int = 0
) -> Annotated[float, "LCOE"]:
    """Calculate the Levelised Cost of Electricity (LCOE) or Levelised Cost of Storage (LCOS) as the breakeven tariff matching target equity IRR.

    The fast path is a single ``fsolve`` from ``LCOE_guess``. Its answer is checked against the equity
    residual and, if it is not a root (which is what a bad guess produces), the solver falls back to a
    bracketed search. Passing a guess close to the expected answer therefore still saves time, but can no
    longer make the call fail.

    Args:
        assumptions (RenewableProjectAssumptions): Project parameters.
        LCOE_guess (float, optional): Initial tariff guess in currency/MWh. Defaults to 40.0.
        iter_count (int, optional): Retained for callers that pass it; the solver no longer recurses.

    Returns:
        float: Breakeven LCOE / LCOS tariff in currency/MWh.
    """
    if LCOE_guess == 40.0:
        charging_cost = getattr(assumptions, "charging_cost_per_mwh", 0.0) or 0.0
        rte = getattr(assumptions, "round_trip_efficiency", None) or 0.85
        if charging_cost > 0:
            LCOE_guess = (charging_cost / rte) + 50.0
        elif getattr(assumptions, "duration_hours", None) is not None:
            LCOE_guess = 60.0

    objective_function = partial(calculate_cashflow_for_renewable_project, assumptions)
    try:
        candidate = float(fsolve(objective_function, float(LCOE_guess))[0] + 0.0001)
    except (ValueError, AssertionError, FloatingPointError, RecursionError):
        candidate = None
    if candidate is not None and candidate > 0.0 and abs(_equity_gap(assumptions, candidate)) < 1e-4:
        return candidate
    return _solve_tariff_by_bracket(assumptions, float(LCOE_guess))


def calculate_rate_sensitivity(
    assumptions: RenewableProjectAssumptions,
    debt_rates: Optional[List[float]] = None,
    green_discounts_bps: Optional[List[float]] = None,
) -> pl.DataFrame:
    """Evaluate LCOE and WACC sensitivity across borrowing rates and central bank green funding discounts.

    Args:
        assumptions (RenewableProjectAssumptions): Base technology assumptions.
        debt_rates (List[float], optional): List of base commercial debt rates (e.g. [0.03, 0.04, 0.05, 0.06, 0.07, 0.08]).
        green_discounts_bps (List[float], optional): List of policy rate discounts (e.g. [0, 100, 200, 250]).

    Returns:
        pl.DataFrame: Table with columns [Technology, Base_Cost_of_Debt, Green_Discount_bps, Effective_Debt_Rate, Debt_Gearing, WACC, LCOE, Delta_LCOE_pct].
    """
    if debt_rates is None:
        debt_rates = [0.03, 0.04, 0.05, 0.06, 0.07, 0.08]
    if green_discounts_bps is None:
        green_discounts_bps = [0.0, 100.0, 200.0, 250.0]

    records = []
    # Baseline for percentage change calculation: median commercial rate without discount
    base_proj = assumptions.model_copy(update={"cost_of_debt": 0.06, "green_discount_bps": 0.0})
    baseline_lcoe = calculate_lcoe(base_proj)

    for r in debt_rates:
        for disc in green_discounts_bps:
            proj = assumptions.model_copy(update={"cost_of_debt": r, "green_discount_bps": disc})
            lcoe_val = calculate_lcoe(proj)
            delta_pct = (lcoe_val - baseline_lcoe) / baseline_lcoe * 100.0

            # Solve cashflow model at calculated LCOE to extract post-solution gearing and tax-adjusted WACC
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
