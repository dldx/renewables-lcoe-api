from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field, computed_field, model_validator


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
                "Revenue per MWh after the revenue horizon, in real terms. Zero means the merchant tail "
                "is assumed worthless, which is the conservative upper bound on the required tariff; a "
                "positive value lowers it."
            ),
        ),
    ] = 0.0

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
            description="Maximum permissible senior debt gearing (e.g. 0.80-0.85 for UK project finance)",
        ),
    ] = 0.80

    @computed_field
    @property
    def effective_cost_of_debt(self) -> float:
        """Net cost of debt after subtracting any central bank green funding discount."""
        base_rate = self.cost_of_debt if self.cost_of_debt is not None else 0.05
        discount_decimal = self.green_discount_bps / 10000.0
        return max(0.0001, base_rate - discount_decimal)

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
                + self.equity_pct_of_capital_cost * (self.cost_of_equity or 0.10)
            )
        return None

    @computed_field
    @property
    def wacc(self) -> Optional[float]:
        """Pre-tax / nominal weighted average cost of capital."""
        if self.debt_pct_of_capital_cost is not None and self.equity_pct_of_capital_cost is not None:
            return (
                self.debt_pct_of_capital_cost * self.effective_cost_of_debt
                + self.equity_pct_of_capital_cost * (self.cost_of_equity or 0.10)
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
    loan_tenor_years: Optional[int] = 15  # CfD horizon
    degradation_rate: float = 0.005
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True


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
    loan_tenor_years: Optional[int] = 18  # Typical long-term non-recourse project debt
    degradation_rate: float = 0.004  # 0.4% annual offshore wind degradation
    dscr: Optional[float] = 1.30  # Target debt service coverage
    targetting_dscr: bool = True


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
    loan_tenor_years: Optional[int] = 15
    degradation_rate: float = 0.004
    dscr: Optional[float] = 1.30
    targetting_dscr: bool = True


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
