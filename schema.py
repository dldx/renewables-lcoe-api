from statistics import NormalDist
from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field, computed_field, model_validator


#: Engine settings that reproduce every result published before the 2026-12-09 audit exactly: a flat real
#: tariff and flat real costs discounted at nominal rates (D-C1), O&M paid to end of life after the contract
#: term (D-C2), pre-tax CFADS and early repayment of capped debt (D-M7), forfeited tax losses, and the solve
#: on equity IRR. Use ``assumptions.model_copy(update=LEGACY_ENGINE_SETTINGS)`` to reproduce an old figure;
#: never use it for a new one.
LEGACY_ENGINE_SETTINGS: dict = {
    "price_basis": "flat",
    "post_term_operation": "run_at_loss",
    "cfads_basis": "pre_tax",
    "resculpt_capped_debt": False,
    "tax_loss_relief": False,
    "solve_on": "equity_irr",
    "loan_tenor_within_contract": False,
    "debt_sizing_case": "p50",
}

# --------------------------------------------------------------------------------------------------
# One-year P90 generation for debt sizing (2026-12-15)
# --------------------------------------------------------------------------------------------------
# Lenders and rating agencies size renewable project debt on one-year P90 generation: Fitch, S&P,
# Moody's and DBRS investment-grade criteria for wind all use "P90 (1-year) generation" with a minimum
# DSCR of 1.30x-1.40x on contracted cash flows (Credit Agricole CIB, *Project Bond Focus - Wind*,
# August 2020, p. 6, table "Rating Criteria for Investment-Grade Wind Offerings").

#: Standard normal quantile for 90% exceedance, so that P90 = P50 x (1 - z x sigma) for an annual energy
#: uncertainty sigma expressed as a share of P50 (Gaussian convention; Dobos, Gilman and Kasberg 2012,
#: Sect. 3, which defines P90 by Phi((x - mu) / sigma) = 0.1).
P90_Z_SCORE = NormalDist().inv_cdf(0.90)

#: One-year total uncertainty of a pre-construction wind energy estimate, as a share of P50. Lee and Fields
#: (2021), *An overview of wind-energy-production prediction bias, losses, and uncertainties*, Wind Energy
#: Science 6, 311-365 (doi:10.5194/wes-6-311-2021), Table B6, compiles the estimated one-year totals:
#: 10.6% (Stoelinga and Hendrickson 2015, "1-year uncertainty"), 11% (Ostridge 2017, post-2011 projects,
#: "1-year standard deviation"), 7.9-9.1% (Perry 2017, "1-year uncertainties"); the one offshore analyst
#: comparison in the table averages 10% (Mortensen and Ejsing Jorgensen 2013). 10% is the round central
#: value of those entries. The same table's *observed* post-2011 one-year spread is 8% (Ostridge 2017), so
#: lenders' estimated P90 is the more conservative of the two, which is the one debt is sized on.
WIND_ONE_YEAR_AEP_UNCERTAINTY = 0.10

#: One-year P90 over P50 annual energy for wind: 1 - 1.2816 x 0.10 = 0.872.
WIND_P90_ONE_YEAR_RATIO = 1.0 - P90_Z_SCORE * WIND_ONE_YEAR_AEP_UNCERTAINTY

#: One-year P90 over P50 annual energy for solar PV: the empirical P90 and P50 of a 20 MW fixed-tilt PV
#: plant simulated over the multi-year NSRDB record, 33,604 / 36,533 MWh = 0.920 (Dobos, Gilman and Kasberg,
#: *P50/P90 Analysis for Solar Energy Systems Using the System Advisor Model*, NREL/CP-6A20-54488, 2012,
#: Table 3, row P90e and P50e, "Fixed"). Caveat: the site is Phoenix, Arizona, and the spread is weather
#: variability only, without model or measurement uncertainty; Great Britain's irradiance varies more from
#: year to year, so the ratio is optimistic for a British plant and is a placeholder until a GB source is
#: added.
SOLAR_P90_ONE_YEAR_RATIO = 33604.0 / 36533.0


class RenewableProjectAssumptions(BaseModel):
    """Base project-finance assumptions for utility-scale clean power assets."""

    technology_name: Annotated[
        str, Field(title="Technology Name", description="Name of the generation/storage technology")
    ] = "Renewable Project"

    currency: Annotated[
        Literal["USD", "GBP", "EUR"], Field(title="Currency", description="Currency unit")
    ] = "USD"

    capacity_mw: Annotated[
        float, Field(gt=0, le=10000, title="Capacity (MW)", description="Nameplate capacity in MW")
    ] = 30.0

    capacity_factor: Annotated[
        float,
        Field(
            ge=0,
            le=1,
            title="Capacity Factor (%)",
            description="Net capacity/load factor as a decimal, e.g. 0.50 for 50%",
        ),
    ] = 0.20

    capital_expenditure_per_kw: Annotated[
        float, Field(gt=0, title="Capital Expenditure (/kW)", description="Total CAPEX per kW installed")
    ] = 1000.0

    o_m_cost_pct_of_capital_cost: Annotated[
        float,
        Field(
            ge=0,
            le=0.5,
            title="O&M Cost (% of CAPEX)",
            description="Annual fixed O&M cost as a fraction of initial capital expenditure",
        ),
    ] = 0.02

    variable_om_per_mwh: Annotated[
        float,
        Field(
            ge=0,
            title="Variable O&M (/MWh)",
            description="Variable operating cost per MWh generated",
        ),
    ] = 0.0

    use_of_system_per_kw_year: Annotated[
        float,
        Field(
            ge=0,
            title="Use of System (/kW/year)",
            description=(
                "Annual transmission and connection charge the generator pays out of its revenue "
                "(TNUoS and connection). DESNZ strike prices are built on this cost being inside the "
                "strike; a model that omits it understates the required tariff. Defaults to zero so "
                "existing behaviour is unchanged, and a caller must supply a sourced figure."
            ),
        ),
    ] = 0.0

    revenue_horizon_years: Annotated[
        Optional[int],
        Field(
            ge=1,
            le=50,
            title="Revenue Horizon (years)",
            description=(
                "Years for which the tariff is actually paid, i.e. the contract term. A CfD pays the "
                "strike for 15 years (AR4-AR6) or 20 years (AR7) rather than for the asset's life, so "
                "capital must be recovered inside the term. None means the tariff applies for the whole "
                "economic life (the previous behaviour)."
            ),
        ),
    ] = None

    merchant_price_per_mwh: Annotated[
        float,
        Field(
            ge=0,
            title="Merchant Price after the Term (/MWh)",
            description=(
                "Revenue per MWh after the revenue horizon, in the same t=0 real prices as the tariff (it is "
                "CPI-indexed like the tariff when price_basis='indexed'). Zero means the merchant tail is "
                "assumed worthless. With post_term_operation='close_when_unprofitable' (the default) a "
                "worthless tail closes the plant at the end of the term; it no longer forces a loss."
            ),
        ),
    ] = 0.0

    # ----------------------------------------------------------------------------------------------
    # Price basis, post-term operation, debt sizing and tax treatment (audit 2026-12-09, D-C1/D-C2/
    # D-M7). The defaults are the corrected behaviour; LEGACY_ENGINE_SETTINGS (top of module) reproduces every
    # result published before 2026-12-09 exactly.
    # ----------------------------------------------------------------------------------------------

    price_basis: Annotated[
        Literal["indexed", "flat"],
        Field(
            title="Price Basis",
            description=(
                "'indexed' (default): a fully nominal model. The tariff, merchant price, O&M, use of system, "
                "insurance and charging cost are stated in t=0 real prices and indexed at cpi_inflation, as "
                "CfD strike prices are; debt and equity rates are nominal; tax is computed on nominal "
                "profits with historic-cost allowances. The solved tariff is therefore a CPI-indexed strike "
                "in t=0 prices, comparable with a CfD strike or administrative strike price. 'flat' is the "
                "legacy basis: a flat real tariff and flat real costs discounted at nominal rates, which "
                "overstates the required strike (audit finding D-C1). Kept only to reproduce old results."
            ),
        ),
    ] = "indexed"

    cpi_inflation: Annotated[
        float,
        Field(
            ge=-0.05,
            le=0.20,
            title="CPI Inflation (%)",
            description=(
                "Annual CPI inflation used to index revenue and operating costs when price_basis='indexed'. "
                "The default 2.0% is the Bank of England's CPI inflation target, set by HM Treasury under "
                "Bank of England Act 1998 s.12 and restated in the annual Remit for the Monetary Policy "
                "Committee. CfD strike prices are indexed annually to CPI (LCCC CfD register, CPI indexation "
                "series; bib key lccc2026cfdregister), so a nominal model must index the tariff the same way."
            ),
        ),
    ] = 0.02

    post_term_operation: Annotated[
        Literal["close_when_unprofitable", "run_at_loss"],
        Field(
            title="Post-Term Operation",
            description=(
                "What happens after the revenue horizon. 'close_when_unprofitable' (default): the plant "
                "closes permanently from the first post-term year in which merchant revenue does not cover "
                "operating cost, so the post-term cash flow is max(0, merchant margin) (margins only fall "
                "over time, through degradation). 'run_at_loss' is the legacy behaviour, which pays O&M and "
                "use of system to the end of the economic life with no revenue (audit finding D-C2)."
            ),
        ),
    ] = "close_when_unprofitable"

    cfads_basis: Annotated[
        Literal["post_tax", "pre_tax"],
        Field(
            title="CFADS Basis",
            description=(
                "Cash flow available for debt service used to sculpt debt. 'post_tax' (default) is EBITDA "
                "less corporation tax, solved by fixed-point iteration because tax depends on interest; "
                "this is the project-finance convention, under which the DSCR covenant is met after tax. "
                "'pre_tax' is the legacy EBITDA basis, under which the post-tax DSCR falls to about 1.10 "
                "(audit finding D-M7)."
            ),
        ),
    ] = "post_tax"

    resculpt_capped_debt: Annotated[
        bool,
        Field(
            title="Re-sculpt Debt at the Gearing Cap",
            description=(
                "When the gearing cap binds, scale the sculpted debt-service profile so the capped debt "
                "amortises across the full loan tenor (the DSCR then exceeds its target). False is the "
                "legacy behaviour, which kept debt service at CFADS/DSCR and repaid capped debt years early "
                "(audit finding D-M7)."
            ),
        ),
    ] = True

    loan_tenor_within_contract: Annotated[
        bool,
        Field(
            title="Repay Debt Within the Contract Term",
            description=(
                "True (default): the loan tenor is capped at revenue_horizon_years, so senior debt is repaid "
                "from contracted revenue and none is sized on the merchant tail. UK offshore wind CfD "
                "financings repay by CfD expiry: Dogger Bank A and B debt runs for the construction period "
                "plus the 15-year CfD, about 19 years in total (Proximo Weekly, 'Offshore wind on steroids', citing a "
                "source familiar with the deal); "
                "Walney Extension's GBP 1,289m fully-amortising notes have a 15-year maturity 'which matches "
                "the length of the long term purchase price agreement' (Credit Agricole CIB, Project Bond "
                "Focus - Wind, August 2020, p. 5). Rating criteria require a DSCR of 1.70x-2.00x on merchant "
                "cash flow (same source, p. 6), so debt sized at the contracted DSCR on merchant years "
                "overstates capacity. False is the legacy behaviour, which sculpted debt beyond the term."
            ),
        ),
    ] = True

    contract_debt_tail_years: Annotated[
        Optional[int],
        Field(
            ge=0,
            le=10,
            title="Contract Tail Left After Debt Maturity (years)",
            description=(
                "When set, and loan_tenor_within_contract applies with a revenue_horizon_years, the loan "
                "tenor is the contract term minus this tail, replacing loan_tenor_years; so the tenor "
                "follows the round's CfD term (15 years for AR1-AR6, 20 from AR7). None (the base default) "
                "keeps loan_tenor_years, capped at the term. Passing loan_tenor_years to the constructor without "
                "this field sets it to None, so an explicit tenor is used; with model_copy, which skips "
                "validation, set both. Offshore wind uses 0: UK offshore CfD debt "
                "has run to CfD expiry, e.g. Dogger Bank A and B (construction plus the 15-year CfD; "
                "Proximo Weekly, 'Offshore wind on steroids') and Walney Extension (15-year notes 'which "
                "matches the length of the long term purchase price agreement'; Credit Agricole CIB, "
                "Project Bond Focus - Wind, August 2020, p. 5). No AR7 tenor is public (Vanguard East and "
                "West, financial close 11 November 2026), so the 20-year AR7 tenor extends that precedent. "
                "Onshore wind and large-scale solar also use 0 (2026-12-16), so that all three technologies "
                "are financed on the same rule: AR7 moved all three from 15 to 20-year contracts (DESNZ, Further "
                "reforms to the CfD scheme for AR7: government response, 15 July 2025, proposal 2.3). No UK "
                "onshore or solar CfD debt tenor was found, so for them this is an assumption carried over "
                "from offshore, not an observed tenor."
            ),
        ),
    ] = None

    debt_sizing_case: Annotated[
        Literal["p90_one_year", "p50"],
        Field(
            title="Debt Sizing Generation Case",
            description=(
                "'p90_one_year' (default): the target DSCR is applied to CFADS at one-year P90 generation "
                "(p90_one_year_generation_ratio x P50 output), the rating-agency and lender convention "
                "(Credit Agricole CIB, Project Bond Focus - Wind, August 2020, p. 6). The sized debt service "
                "is then paid from P50 cash flow, so the realised P50 DSCR exceeds the target. 'p50' is the "
                "legacy behaviour, which applied the target DSCR to P50 cash flow and overstated debt."
            ),
        ),
    ] = "p90_one_year"

    p90_one_year_generation_ratio: Annotated[
        float,
        Field(
            gt=0,
            le=1,
            title="One-Year P90 / P50 Generation",
            description=(
                "Ratio of one-year P90 to P50 annual output, used only for debt sizing when "
                "debt_sizing_case='p90_one_year'. 1.0 (the base default) means no resource uncertainty, as "
                "for storage; wind and solar classes set WIND_P90_ONE_YEAR_RATIO and "
                "SOLAR_P90_ONE_YEAR_RATIO, whose sources are documented in this module."
            ),
        ),
    ] = 1.0

    tax_loss_relief: Annotated[
        bool,
        Field(
            title="Tax Loss Relief",
            description=(
                "True (default): trading losses are carried forward against later profits (Corporation Tax "
                "Act 2010 ss.45-45A; the s.269ZB 50% restriction above the GBP 5m deductions allowance is not "
                "modelled); when the plant closes, the unrelieved tax written-down value is deducted as a "
                "balancing allowance in the final period (Capital Allowances Act 2001 ss.55 and 65) and the "
                "terminal loss is carried back three years (Corporation Tax Act 2010 s.39). False is the "
                "legacy treatment: losses are forfeited and allowances run to the end of the economic life."
            ),
        ),
    ] = True

    tax_depreciation: Annotated[
        Literal["straight_line", "reducing_balance"],
        Field(
            title="Tax Depreciation",
            description=(
                "'straight_line' (default, unchanged): capital cost written off evenly over the economic "
                "life, an approximation. 'reducing_balance': UK writing-down allowances at "
                "capital_allowance_rate on the pool balance (audit finding D-M3)."
            ),
        ),
    ] = "straight_line"

    capital_allowance_rate: Annotated[
        float,
        Field(
            ge=0,
            le=1,
            title="Writing-Down Allowance Rate",
            description=(
                "Reducing-balance allowance rate used when tax_depreciation='reducing_balance'. Default 6%: "
                "the special-rate pool (Capital Allowances Act 2001 s.104D), which applies to long-life assets "
                "with an expected economic life of 25 years or more (s.91 and s.104A) and so to the 25-38-year "
                "wind and solar rows of the audited cost table. The main-pool rate is 14% from 1 April 2026 (s.56(1) as substituted by Finance Act 2026 s.28; 18% before)."
            ),
        ),
    ] = 0.06

    insurance_per_kw_year: Annotated[
        float,
        Field(
            ge=0,
            title="Insurance (/kW/year)",
            description=(
                "Annual operational insurance premium in t=0 real prices. DESNZ carries insurance as an "
                "LCOE input separate from fixed O&M (Electricity Generation Costs 2025, Section 1), so the "
                "audited technology_costs.csv omits it. Defaults to zero; a caller must supply a sourced "
                "figure (audit finding D-M3)."
            ),
        ),
    ] = 0.0

    green_discount_years: Annotated[
        Optional[int],
        Field(
            ge=1,
            le=50,
            title="Green Facility Tenor (years)",
            description=(
                "Years for which the green discount applies to the debt rate. None (default) applies it for "
                "the whole loan tenor, the campaign's modelling assumption. The Bank of England's Term "
                "Funding Schemes (TFS, 2016; TFSME, 2020) lent at terms of about four years, so a value of 4 "
                "models a facility of that design (audit 2026-12-09, finding D-M4)."
            ),
        ),
    ] = None

    green_discount_pass_through: Annotated[
        float,
        Field(
            ge=0,
            le=1,
            title="Green Discount Pass-Through",
            description=(
                "Share of the green discount that lenders pass through to the project's debt rate. 1.0 "
                "(default) is full pass-through; a lower value models lenders retaining part of the "
                "subsidy (audit finding D-M4)."
            ),
        ),
    ] = 1.0

    cost_of_equity_rate_beta: Annotated[
        float,
        Field(
            ge=0,
            le=2,
            title="Cost of Equity Sensitivity to the Debt Rate",
            description=(
                "Change in the cost of equity per unit change in the commercial cost of debt, measured from "
                "cost_of_equity_reference_debt_rate. 0.0 (default) holds equity fixed, the legacy behaviour; "
                "1.0 moves the hurdle one-for-one with market rates (audit finding D-M4). The green discount "
                "does not move the cost of equity."
            ),
        ),
    ] = 0.0

    cost_of_equity_reference_debt_rate: Annotated[
        Optional[float],
        Field(
            ge=0,
            le=0.5,
            title="Reference Debt Rate for the Cost of Equity",
            description=(
                "The commercial cost of debt at which cost_of_equity is calibrated. Required when "
                "cost_of_equity_rate_beta is non-zero."
            ),
        ),
    ] = None

    solve_on: Annotated[
        Literal["equity_npv", "equity_irr"],
        Field(
            title="Breakeven Solve",
            description=(
                "'equity_npv' (default): the breakeven tariff sets the post-tax equity NPV at the cost of "
                "equity to zero, solved by bracketing. Equity NPV is monotone in the tariff, so the root is "
                "unique even where the equity cash flows change sign more than once. 'equity_irr' is the "
                "legacy solve on IRR = cost of equity, which can meet multiple IRRs (audit finding D-C2)."
            ),
        ),
    ] = "equity_npv"

    debt_pct_of_capital_cost: Annotated[
        Optional[float],
        Field(
            ge=0,
            le=1,
            title="Debt Gearing (%)",
            description="Senior debt as a percentage of capital expenditure (if not targeting DSCR)",
        ),
    ] = None

    cost_of_debt: Annotated[
        Optional[float],
        Field(
            ge=0,
            le=0.5,
            title="Cost of Debt (%)",
            description="Base commercial borrowing cost (as decimal, e.g. 0.06 for 6%)",
        ),
    ] = 0.05

    green_discount_bps: Annotated[
        float,
        Field(
            ge=0,
            le=1000,
            title="Green Financing Discount (bps)",
            description="Central bank term funding or policy discount in basis points (e.g. 200 for 2.0% discount)",
        ),
    ] = 0.0

    cost_of_equity: Annotated[
        Optional[float],
        Field(
            ge=0,
            le=0.5,
            title="Cost of Equity (%)",
            description="Post-tax nominal cost of equity / hurdle rate (e.g. 0.09 for 9%)",
        ),
    ] = 0.10

    tax_rate: Annotated[
        float,
        Field(
            ge=0,
            le=0.5,
            title="Corporate Tax Rate (%)",
            description="Corporate profit tax rate (e.g. 0.25 for UK 25%)",
        ),
    ] = 0.25

    project_lifetime_years: Annotated[
        int,
        Field(
            ge=5,
            le=50,
            title="Project Lifetime (years)",
            description="Technical and operational plant lifetime in years",
        ),
    ] = 25

    loan_tenor_years: Annotated[
        Optional[int],
        Field(
            ge=5,
            le=50,
            title="Loan Tenor (years)",
            description="Amortization period for senior debt in years (e.g. 15 for CfD horizon)",
        ),
    ] = None

    duration_hours: Annotated[
        Optional[float],
        Field(
            gt=0,
            title="Storage Duration (hours)",
            description="Storage duration at rated power in hours (e.g. 2.0 or 4.0 for BESS)",
        ),
    ] = None

    round_trip_efficiency: Annotated[
        Optional[float],
        Field(
            ge=0,
            le=1,
            title="Round-Trip Efficiency (%)",
            description="AC-to-AC round-trip efficiency as a decimal (e.g. 0.86 for 86%)",
        ),
    ] = None

    cycles_per_day: Annotated[
        Optional[float],
        Field(
            ge=0,
            title="Cycles per Day",
            description="Equivalent full cycles per day",
        ),
    ] = None

    charging_cost_per_mwh: Annotated[
        float,
        Field(
            ge=0,
            title="Charging Cost (/MWh)",
            description="Average wholesale electricity price for charging in currency/MWh",
        ),
    ] = 0.0

    degradation_rate: Annotated[
        float,
        Field(
            ge=0,
            le=0.05,
            title="Annual Degradation Rate (%)",
            description="Annual output degradation rate as a decimal (e.g. 0.005 for 0.5%/yr)",
        ),
    ] = 0.005

    dscr: Annotated[
        Optional[float],
        Field(
            ge=1,
            le=10,
            title="Debt Service Coverage Ratio (DSCR)",
            description="Target minimum DSCR for debt sculpting",
        ),
    ] = 1.30

    targetting_dscr: Annotated[
        bool,
        Field(
            title="Target DSCR?",
            description="If True, debt sizing is sculpted dynamically via CFADS and target DSCR.",
        ),
    ] = True

    max_debt_pct: Annotated[
        float,
        Field(
            ge=0.10,
            le=0.95,
            title="Maximum Debt Gearing Cap",
            description=(
                "Maximum senior debt gearing. The 0.80 default is a declared assumption, not a sourced market "
                "statistic (audit 2026-12-09, D-M7): the threshold results are sensitive to it (a 0.75 cap "
                "moves the offshore threshold by roughly a percentage point) and should be reported with it."
            ),
        ),
    ] = 0.80

    @property
    def effective_loan_tenor_years(self) -> int:
        """Loan tenor the engine sculpts debt over, after the contract-term rules.

        With a contract term and ``loan_tenor_within_contract``: the term less ``contract_debt_tail_years``
        where that is set, otherwise ``loan_tenor_years`` capped at the term. Without one: ``loan_tenor_years``.
        """
        tenor = int(self.loan_tenor_years or self.project_lifetime_years)
        if self.loan_tenor_within_contract and self.revenue_horizon_years is not None:
            if self.contract_debt_tail_years is not None:
                return max(1, int(self.revenue_horizon_years) - int(self.contract_debt_tail_years))
            return min(tenor, int(self.revenue_horizon_years))
        return tenor

    @computed_field
    @property
    def effective_cost_of_debt(self) -> float:
        """Net cost of debt while the green facility runs: the commercial rate less the passed-through discount.

        With ``green_discount_years`` set, the engine charges this rate only for the facility tenor and the
        commercial rate afterwards; this field reports the discounted rate.
        """
        base_rate = self.cost_of_debt if self.cost_of_debt is not None else 0.05
        discount_decimal = self.green_discount_bps / 10000.0 * self.green_discount_pass_through
        return max(0.0001, base_rate - discount_decimal)

    @computed_field
    @property
    def effective_cost_of_equity(self) -> float:
        """Cost of equity after any link to the commercial debt rate (``cost_of_equity_rate_beta``)."""
        base = self.cost_of_equity if self.cost_of_equity is not None else 0.10
        if self.cost_of_equity_rate_beta == 0.0:
            return base
        if self.cost_of_equity_reference_debt_rate is None:
            raise ValueError("cost_of_equity_reference_debt_rate is required when cost_of_equity_rate_beta != 0")
        commercial = self.cost_of_debt if self.cost_of_debt is not None else 0.05
        return max(0.0001, base + self.cost_of_equity_rate_beta * (commercial - self.cost_of_equity_reference_debt_rate))

    @computed_field
    @property
    def capital_cost(self) -> float:
        """Total capital cost in millions / raw units ($ or £)."""
        return self.capacity_mw * self.capital_expenditure_per_kw * 1000

    @computed_field
    @property
    def tax_adjusted_WACC(self) -> Optional[float]:
        """Post-tax weighted average cost of capital."""
        if self.debt_pct_of_capital_cost is not None and self.equity_pct_of_capital_cost is not None:
            return (
                self.debt_pct_of_capital_cost * self.effective_cost_of_debt * (1 - self.tax_rate)
                + self.equity_pct_of_capital_cost * self.effective_cost_of_equity
            )
        return None

    @computed_field
    @property
    def wacc(self) -> Optional[float]:
        """Pre-tax / nominal weighted average cost of capital."""
        if self.debt_pct_of_capital_cost is not None and self.equity_pct_of_capital_cost is not None:
            return (
                self.debt_pct_of_capital_cost * self.effective_cost_of_debt
                + self.equity_pct_of_capital_cost * self.effective_cost_of_equity
            )
        return None

    @computed_field
    @property
    def equity_pct_of_capital_cost(self) -> Optional[float]:
        """Equity share of capital structure."""
        if self.debt_pct_of_capital_cost is not None:
            return 1.0 - self.debt_pct_of_capital_cost
        return None

    @computed_field
    @property
    def storage_capacity_mwh(self) -> Optional[float]:
        """Total storage energy capacity in MWh (capacity_mw * duration_hours)."""
        if self.duration_hours is not None:
            return self.capacity_mw * self.duration_hours
        return None

    @model_validator(mode="before")
    @classmethod
    def empty_str_to_none(cls, values):
        if isinstance(values, dict):
            return {k: (None if v == "" or v == "None" else v) for k, v in values.items()}
        return values

    @model_validator(mode="before")
    @classmethod
    def loan_tenor_less_than_lifetime(cls, values):
        if isinstance(values, dict):
            lifetime = values.get("project_lifetime_years")
            tenor = values.get("loan_tenor_years")
            if lifetime is not None and tenor is not None and tenor != "None":
                if tenor > lifetime:
                    raise ValueError(f"Loan tenor ({tenor} yrs) must be less than or equal to project lifetime ({lifetime} yrs)")
        return values

    @model_validator(mode="after")
    def check_sum_of_parts(self):
        if "loan_tenor_years" in self.model_fields_set and "contract_debt_tail_years" not in self.model_fields_set:
            # A tenor given by the caller wins over the class rule "debt runs to contract expiry"; the engine
            # still caps it at the contract term. model_copy(update=...) is not validated, so it does not do this.
            self.contract_debt_tail_years = None
        if self.loan_tenor_years is None:
            self.loan_tenor_years = self.project_lifetime_years
        elif self.loan_tenor_years > self.project_lifetime_years:
            raise ValueError(
                f"Loan tenor ({self.loan_tenor_years} yrs) must be less than or equal to project lifetime ({self.project_lifetime_years} yrs)"
            )
        if self.duration_hours is not None and self.cycles_per_day is not None:
            self.capacity_factor = (self.duration_hours * self.cycles_per_day * 365.0) / 8760.0
        if (
            self.revenue_horizon_years is not None
            and self.revenue_horizon_years > self.project_lifetime_years
        ):
            raise ValueError(
                f"Revenue horizon ({self.revenue_horizon_years} yrs) must be less than or equal to "
                f"project lifetime ({self.project_lifetime_years} yrs)"
            )
        if not self.targetting_dscr:
            assert self.debt_pct_of_capital_cost is not None, "Debt percentage must be provided when not targeting DSCR"
            if abs((self.debt_pct_of_capital_cost + (self.equity_pct_of_capital_cost or 0)) - 1.0) > 0.001:
                raise ValueError("Debt and equity percentages must sum to 100%")
        return self


class SolarPVAssumptions(RenewableProjectAssumptions):
    """Solar Photovoltaic project assumptions (preserves backward compatibility)."""

    technology_name: str = "Solar PV"
    capacity_mw: float = 30.0
    capacity_factor: float = 0.10
    capital_expenditure_per_kw: float = 670.0
    o_m_cost_pct_of_capital_cost: float = 0.02
    cost_of_debt: Optional[float] = 0.05
    cost_of_equity: Optional[float] = 0.10
    tax_rate: float = 0.30
    project_lifetime_years: int = 25
    loan_tenor_years: Optional[int] = 25
    degradation_rate: float = 0.005
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True
    max_debt_pct: float = 0.90
    p90_one_year_generation_ratio: float = SOLAR_P90_ONE_YEAR_RATIO


class UKLargeScaleSolarAssumptions(RenewableProjectAssumptions):
    """UK Large-scale ground-mounted Solar PV calibrated to DESNZ 2023/2024 Generation Costs."""

    technology_name: str = "UK Large-Scale Solar PV"
    currency: Literal["USD", "GBP", "EUR"] = "GBP"
    capacity_mw: float = 20.0
    capacity_factor: float = 0.11
    # DESNZ Medium: Construction £300/kW + Pre-dev £10/kW = £310/kW
    capital_expenditure_per_kw: float = 310.0
    # Fixed O&M £6,000/MW/yr -> ~1.93% of capital cost
    o_m_cost_pct_of_capital_cost: float = 0.0194
    variable_om_per_mwh: float = 0.0
    cost_of_debt: Optional[float] = 0.060
    cost_of_equity: Optional[float] = 0.085
    tax_rate: float = 0.25  # UK Corporation Tax rate
    project_lifetime_years: int = 35  # DESNZ assumption
    loan_tenor_years: Optional[int] = 15  # used only without a contract term (life-amortised cases)
    contract_debt_tail_years: Optional[int] = 0  # debt runs to CfD expiry; see the field's description
    degradation_rate: float = 0.005
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True
    p90_one_year_generation_ratio: float = SOLAR_P90_ONE_YEAR_RATIO


class OffshoreWindAssumptions(RenewableProjectAssumptions):
    """Fixed-bottom Offshore Wind calibrated to DESNZ Generation Costs (Annex A) and UK CfD project finance benchmarks."""

    technology_name: str = "Offshore Wind (Fixed-Bottom)"
    currency: Literal["USD", "GBP", "EUR"] = "GBP"
    capacity_mw: float = 1000.0  # DESNZ reference size
    capacity_factor: float = 0.61  # DESNZ 2025 net load factor
    # DESNZ Medium: Construction £1,500/kW + Pre-dev £130/kW = £1,630/kW
    capital_expenditure_per_kw: float = 1630.0
    # DESNZ: Fixed O&M £43,300/MW/yr -> £43.3/kW/yr -> ~2.66% of CAPEX
    o_m_cost_pct_of_capital_cost: float = 0.0266
    variable_om_per_mwh: float = 1.0  # DESNZ Variable O&M £1.00/MWh
    cost_of_debt: Optional[float] = 0.0625  # Commercial debt rate (Bank Rate + credit spread)
    cost_of_equity: Optional[float] = 0.090  # Typical developer post-tax hurdle rate
    tax_rate: float = 0.25  # UK Corporation Tax
    project_lifetime_years: int = 30  # DESNZ operational lifetime
    loan_tenor_years: Optional[int] = 18  # used only without a contract term (life-amortised cases)
    contract_debt_tail_years: Optional[int] = 0  # debt runs to CfD expiry; see the field's description
    degradation_rate: float = 0.004  # 0.4% annual offshore wind degradation
    dscr: Optional[float] = 1.30  # Target debt service coverage
    targetting_dscr: bool = True
    p90_one_year_generation_ratio: float = WIND_P90_ONE_YEAR_RATIO


class FloatingOffshoreWindAssumptions(RenewableProjectAssumptions):
    """Floating Offshore Wind calibrated to DESNZ 2023 update (FOAK/NOAK 2025-2030)."""

    technology_name: str = "Floating Offshore Wind"
    currency: Literal["USD", "GBP", "EUR"] = "GBP"
    capacity_mw: float = 400.0  # Green Volt reference scale
    capacity_factor: float = 0.58
    # Construction £2,500/kW + Pre-dev £90/kW = £2,590/kW
    capital_expenditure_per_kw: float = 2590.0
    # Fixed O&M £110,000/MW/yr -> ~4.25% of CAPEX
    o_m_cost_pct_of_capital_cost: float = 0.0425
    variable_om_per_mwh: float = 0.0
    cost_of_debt: Optional[float] = 0.0675  # Slightly higher risk premium
    cost_of_equity: Optional[float] = 0.105
    tax_rate: float = 0.25
    project_lifetime_years: int = 25
    loan_tenor_years: Optional[int] = 15
    degradation_rate: float = 0.005
    dscr: Optional[float] = 1.35
    targetting_dscr: bool = True
    p90_one_year_generation_ratio: float = WIND_P90_ONE_YEAR_RATIO


class OnshoreWindAssumptions(RenewableProjectAssumptions):
    """Onshore Wind calibrated to DESNZ 2023 Generation Costs."""

    technology_name: str = "Onshore Wind"
    currency: Literal["USD", "GBP", "EUR"] = "GBP"
    capacity_mw: float = 50.0  # DESNZ reference size 51.3 MW
    capacity_factor: float = 0.45  # DESNZ 2025 net load factor
    # Construction £900/kW + Pre-dev £40/kW = £940/kW
    capital_expenditure_per_kw: float = 940.0
    # Fixed O&M £25,400/MW/yr -> ~2.70% of CAPEX
    o_m_cost_pct_of_capital_cost: float = 0.0270
    variable_om_per_mwh: float = 6.0  # DESNZ Variable O&M £6.00/MWh
    cost_of_debt: Optional[float] = 0.060
    cost_of_equity: Optional[float] = 0.085
    tax_rate: float = 0.25
    project_lifetime_years: int = 25
    loan_tenor_years: Optional[int] = 15  # used only without a contract term (life-amortised cases)
    contract_debt_tail_years: Optional[int] = 0  # debt runs to CfD expiry; see the field's description
    degradation_rate: float = 0.004
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True
    p90_one_year_generation_ratio: float = WIND_P90_ONE_YEAR_RATIO


class BESSAssumptions(RenewableProjectAssumptions):
    """Base class for Battery Energy Storage Systems (BESS)."""

    technology_name: str = "Battery Energy Storage (BESS)"
    currency: Literal["USD", "GBP", "EUR"] = "GBP"
    duration_hours: Optional[float] = 2.0
    round_trip_efficiency: Optional[float] = 0.86
    cycles_per_day: Optional[float] = 1.0
    charging_cost_per_mwh: float = 35.0
    cost_of_debt: Optional[float] = 0.0625
    cost_of_equity: Optional[float] = 0.095
    tax_rate: float = 0.25
    project_lifetime_years: int = 15
    loan_tenor_years: Optional[int] = 10
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True


class BESS2HourAssumptions(BESSAssumptions):
    """2-hour duration utility-scale battery (e.g. 100 MW / 200 MWh) calibrated to DESNZ 2023 electricity generation costs (Annex A) and UK grid storage benchmarks."""

    technology_name: str = "Battery Energy Storage (2-Hour BESS)"
    capacity_mw: float = 100.0
    duration_hours: Optional[float] = 2.0
    capital_expenditure_per_kw: float = 620.0
    o_m_cost_pct_of_capital_cost: float = 0.025  # ~£15.5/kW/yr fixed O&M
    variable_om_per_mwh: float = 1.5
    round_trip_efficiency: Optional[float] = 0.86
    cycles_per_day: Optional[float] = 1.25
    degradation_rate: float = 0.015
    project_lifetime_years: int = 15
    loan_tenor_years: Optional[int] = 10
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True
    charging_cost_per_mwh: float = 35.0


class BESS4HourAssumptions(BESSAssumptions):
    """4-hour duration utility-scale battery (e.g. 100 MW / 400 MWh) calibrated to DESNZ 2023 electricity generation costs (Annex A) and UK grid storage benchmarks."""

    technology_name: str = "Battery Energy Storage (4-Hour BESS)"
    capacity_mw: float = 100.0
    duration_hours: Optional[float] = 4.0
    capital_expenditure_per_kw: float = 1050.0
    o_m_cost_pct_of_capital_cost: float = 0.023
    variable_om_per_mwh: float = 1.2
    round_trip_efficiency: Optional[float] = 0.85
    cycles_per_day: Optional[float] = 1.0
    degradation_rate: float = 0.012
    project_lifetime_years: int = 15
    loan_tenor_years: Optional[int] = 10
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True
    charging_cost_per_mwh: float = 35.0


class Location(BaseModel):
    longitude: Annotated[Optional[float], Field(ge=-180, le=180, title="Longitude", description="Longitude in decimal degrees")] = None
    latitude: Annotated[Optional[float], Field(ge=-90, le=90, title="Latitude", description="Latitude in decimal degrees")] = None
    address: Annotated[Optional[str], Field(title="Address", description="A location or street address")] = None

    @model_validator(mode="before")
    @classmethod
    def zeroes_to_none(cls, values):
        if isinstance(values, dict):
            if values.get("address") in ("", "None"):
                values["address"] = None
            if values.get("longitude") in (0, "None"):
                values["longitude"] = None
            if values.get("latitude") in (0, "None"):
                values["latitude"] = None
        return values

    @model_validator(mode="before")
    @classmethod
    def check_location(cls, values):
        if isinstance(values, dict):
            if values.get("longitude") is None and values.get("latitude") is None:
                if values.get("address") is None:
                    raise ValueError("Either longitude and latitude or address must be provided")
        return values

    @model_validator(mode="after")
    def get_lat_lon_from_address(self):
        if self.latitude is None and self.longitude is None and self.address:
            try:
                from gis import get_coordinates
                coordinates = get_coordinates(self.address)
                self.latitude = coordinates["latitude"]
                self.longitude = coordinates["longitude"]
                self.address = coordinates["display_name"]
            except Exception:
                pass
        return self


class CapacityFactor(Location):
    capacity_factor: Annotated[
        float, Field(title="Capacity Factor", description="The capacity factor at the given location", ge=0, le=1)
    ]
