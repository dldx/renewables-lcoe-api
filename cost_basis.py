"""Audited cost basis: pin the DCF engine's capital and operating costs to the campaign's cost table.

The engine's built-in technology schemas (`schema.py`) are calibrated defaults taken from DESNZ
*Electricity Generation Costs* and related sources. The Green Rates campaign designated a single,
row-level audited table as the one cost provenance chain:

    <green-rates>/data/public_ownership/financing/technology_costs.csv

Every row of that table carries its own `source`, `source_page`, `price_year`, `real_or_nominal` and
`status` columns, so a published number can be traced to the document that sets it. This module reads
that table and translates its columns into the engine's assumption fields, so both the project-finance
bankability work and the PyPSA-GB structural work share one set of costs.

**Why this exists.** Before this module, the two models disagreed materially on the same technology:
offshore wind was 1,630 GBP/kW in the engine's `OffshoreWindAssumptions` and 2,670 GBP/kW in the audited
table, and onshore wind 940 against 1,380. A project that clears its debt covenants at one CAPEX can fail
at the other, so the two would have produced incompatible answers. See
`green-rates/openwiki/modelling/capacity-expansion-sequencing-decision.md` section 4.2.

**Unit and field conversions.** The table and the engine do not express O&M or storage cost the same way:

* `capex_power_gbp_per_kw` (GBP per kW of power) maps directly to `capital_expenditure_per_kw`.
* `fixed_om_gbp_per_kw_year` (GBP per kW per year) has no direct field: the engine takes fixed O&M as a
  fraction of CAPEX (`o_m_cost_pct_of_capital_cost`) and multiplies it by `capital_cost`. The fraction is
  therefore `fixed_om_gbp_per_kw_year / capex_per_kw_total`, which recovers GBP/kW/year exactly.
* `variable_om_gbp_per_mwh` maps directly to `variable_om_per_mwh`.
* `economic_life_years` maps to `project_lifetime_years`.
* `duration_hours` (storage only) maps to `duration_hours`.
* Storage energy CAPEX (`capex_energy_gbp_per_kwh`) is folded into the per-kW total as
  `capex_power + capex_energy * duration_hours`, because the engine sizes `capital_cost` from power.

**Known data gap, stated rather than papered over.** As read on 2026-12-09, `capex_energy_gbp_per_kwh` is
zero for every row of the table, including the storage rows. A duration bin therefore cannot be priced
from distinct power and energy costs; the per-kW total for storage is power cost only. Any claim about a
two-hour or a long-duration candidate needs new sourced energy-cost data first. The two-hour battery
schema is consequently refused, not silently re-priced as a four-hour asset.

**Sourceless numbers are refused.** Nothing here invents a cost. Every applied basis returns the row it
came from, including that row's `source` column, so the caller can report provenance verbatim.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from schema import RenewableProjectAssumptions

#: The campaign's audited technology-cost table, relative to a checkout that carries it.
COST_TABLE_RELATIVE_PATH = Path("data") / "public_ownership" / "financing" / "technology_costs.csv"

#: Environment variable naming the cost table directly. Takes precedence over every checkout guess.
COST_TABLE_ENV_VAR = "GREEN_RATES_COST_TABLE"

#: Checkouts that may carry the table, in search order, with the environment variable that overrides each.
#: The table lives in the PyPSA-GB checkout, which owns the audited cost configuration; green-rates is
#: searched as a fallback in case the table is vendored there instead.
CHECKOUT_ENV_VARS = (
    ("PYPSA_GB_ROOT", Path.home() / "Git" / "PyPSA-GB"),
    ("GREEN_RATES_ROOT", Path.home() / "Git" / "green-rates"),
)

#: Table row to assumption class. Every entry names a row that exists in the audited table; a technology
#: with no row is absent deliberately, and `apply_cost_basis` refuses it rather than guessing.
TECHNOLOGY_ROWS: Mapping[str, str] = {
    "OffshoreWindAssumptions": "Offshore wind",
    "OnshoreWindAssumptions": "Onshore wind",
    "SolarPVAssumptions": "Solar PV",
    "UKLargeScaleSolarAssumptions": "Solar PV",
    "BESSAssumptions": "Lithium batteries",
    "BESS4HourAssumptions": "Lithium batteries",
}

#: The storage rows that carry a duration, so a caller can check the bin it asked for against the table.
STORAGE_ROWS = frozenset({"Lithium batteries", "Novel long duration energy storage (LDES)",
                          "Pumped hydro energy storage (PHES) - 20h", "Liquid air energy storage - 6h"})

_REQUIRED_COLUMNS = (
    "technology",
    "capex_power_gbp_per_kw",
    "capex_energy_gbp_per_kwh",
    "fixed_om_gbp_per_kw_year",
    "variable_om_gbp_per_mwh",
    "economic_life_years",
    "price_year",
    "real_or_nominal",
    "source",
    "status",
)


class CostBasisError(ValueError):
    """A cost basis could not be established from the audited table."""


@dataclass(frozen=True)
class CostRow:
    """One row of the audited technology-cost table, with its provenance intact."""

    technology: str
    capex_power_gbp_per_kw: float
    capex_energy_gbp_per_kwh: float
    duration_hours: Optional[float]
    fixed_om_gbp_per_kw_year: float
    variable_om_gbp_per_mwh: float
    life_years: int
    price_year: int
    real_or_nominal: str
    source: str
    source_page: str
    status: str

    @property
    def is_storage(self) -> bool:
        """Whether this row is a storage technology carrying a duration."""
        return self.duration_hours is not None

    def capex_per_kw_total(self, duration_hours: Optional[float] = None) -> float:
        """Total CAPEX per kW of power, folding energy capacity at ``duration_hours``.

        The energy term is zero for every row in the table as of 2026-12-09 (see the module docstring),
        so in practice this returns the table's power CAPEX. It is implemented rather than assumed so
        that a future table with a populated energy column is priced correctly without a code change.
        """
        if self.capex_energy_gbp_per_kwh == 0.0:
            return self.capex_power_gbp_per_kw
        hours = duration_hours if duration_hours is not None else self.duration_hours
        if hours is None:
            raise CostBasisError(
                f"{self.technology!r} carries an energy CAPEX but no duration; pass duration_hours explicitly"
            )
        return self.capex_power_gbp_per_kw + self.capex_energy_gbp_per_kwh * float(hours)


@dataclass(frozen=True)
class AppliedCostBasis:
    """The result of pinning an assumption set to a table row, with the provenance needed to report it."""

    assumptions: RenewableProjectAssumptions
    row: CostRow
    capex_per_kw_total: float
    fixed_om_pct_of_capex: float
    duration_hours: Optional[float]
    notes: tuple[str, ...]

    def provenance(self) -> dict:
        """The applied basis as a flat, reportable record."""
        return {
            "technology": self.row.technology,
            "capex_per_kw_total": self.capex_per_kw_total,
            "capex_power_gbp_per_kw": self.row.capex_power_gbp_per_kw,
            "capex_energy_gbp_per_kwh": self.row.capex_energy_gbp_per_kwh,
            "fixed_om_gbp_per_kw_year": self.row.fixed_om_gbp_per_kw_year,
            "fixed_om_pct_of_capex": self.fixed_om_pct_of_capex,
            "variable_om_gbp_per_mwh": self.row.variable_om_gbp_per_mwh,
            "life_years": self.row.life_years,
            "duration_hours": self.duration_hours,
            "price_year": self.row.price_year,
            "real_or_nominal": self.row.real_or_nominal,
            "source": self.row.source,
            "source_page": self.row.source_page,
            "status": self.row.status,
            "notes": list(self.notes),
        }


def candidate_cost_table_paths() -> list[Path]:
    """Every place the audited table may live, in search order.

    An explicit ``GREEN_RATES_COST_TABLE`` wins. Otherwise each known checkout is tried in turn, honouring
    its environment override.
    """
    explicit = os.environ.get(COST_TABLE_ENV_VAR)
    if explicit:
        return [Path(explicit).expanduser()]
    return [
        Path(os.environ.get(variable, default)).expanduser() / COST_TABLE_RELATIVE_PATH
        for variable, default in CHECKOUT_ENV_VARS
    ]


def find_in_checkouts(relative_path: Path) -> Path:
    """Resolve a file that lives in one of the known checkouts, in search order.

    Args:
        relative_path: path relative to a checkout root.

    Returns:
        The first existing candidate.

    Raises:
        CostBasisError: if no candidate exists, naming every path searched.
    """
    candidates = [root / relative_path for root in _checkout_roots()]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = "\n  ".join(str(path) for path in candidates)
    raise CostBasisError(
        f"file not found in any known checkout: {relative_path}\nSearched:\n  {searched}\n"
        f"Set {CHECKOUT_ENV_VARS[0][0]} or {CHECKOUT_ENV_VARS[1][0]} to a checkout that carries it."
    )


def _checkout_roots() -> list[Path]:
    return [Path(os.environ.get(variable, default)).expanduser() for variable, default in CHECKOUT_ENV_VARS]


def default_cost_table_path() -> Path:
    """The audited cost table, resolved against the known checkouts.

    Raises:
        CostBasisError: if no candidate exists. Callers must not fall back to the engine's built-in
            defaults, because those defaults are the calibration this module exists to replace.
    """
    candidates = candidate_cost_table_paths()
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = "\n  ".join(str(path) for path in candidates)
    raise CostBasisError(
        f"audited cost table not found. Searched:\n  {searched}\n"
        f"Set {COST_TABLE_ENV_VAR} to the table, or {CHECKOUT_ENV_VARS[0][0]} / "
        f"{CHECKOUT_ENV_VARS[1][0]} to a checkout that carries it."
    )


def _as_float(value: str, column: str, technology: str) -> float:
    text = (value or "").strip()
    if not text:
        raise CostBasisError(f"row {technology!r} has no {column}")
    try:
        return float(text)
    except ValueError as exc:
        raise CostBasisError(f"row {technology!r} has a non-numeric {column}: {value!r}") from exc


def load_cost_rows(path: Optional[Path] = None) -> dict[str, CostRow]:
    """Read the audited cost table into ``{technology: CostRow}``.

    Args:
        path: cost-table path; defaults to :func:`default_cost_table_path`.

    Returns:
        The table keyed by its ``technology`` label.

    Raises:
        CostBasisError: if the table is missing, lacks a required column, or has a blank or duplicate
            technology label. A missing table is an error rather than a fallback to the engine's built-in
            defaults, because falling back silently is exactly how the two models diverged.
    """
    table_path = Path(path) if path is not None else default_cost_table_path()
    if not table_path.is_file():
        raise CostBasisError(
            f"audited cost table not found at {table_path}. Set {COST_TABLE_ENV_VAR} or one of the "
            "checkout root variables to point at the table."
        )

    rows: dict[str, CostRow] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing = [column for column in _REQUIRED_COLUMNS if column not in fieldnames]
        if missing:
            raise CostBasisError(f"{table_path} is missing columns {missing}")

        for record in reader:
            technology = (record.get("technology") or "").strip()
            if not technology:
                raise CostBasisError(f"{table_path} has a row with no technology label")
            if technology in rows:
                raise CostBasisError(f"{table_path} has a duplicate row for {technology!r}")
            duration_text = (record.get("duration_hours") or "").strip()
            rows[technology] = CostRow(
                technology=technology,
                capex_power_gbp_per_kw=_as_float(record["capex_power_gbp_per_kw"], "capex_power_gbp_per_kw", technology),
                capex_energy_gbp_per_kwh=_as_float(
                    record.get("capex_energy_gbp_per_kwh", "0"), "capex_energy_gbp_per_kwh", technology
                ),
                duration_hours=float(duration_text) if duration_text else None,
                fixed_om_gbp_per_kw_year=_as_float(
                    record["fixed_om_gbp_per_kw_year"], "fixed_om_gbp_per_kw_year", technology
                ),
                variable_om_gbp_per_mwh=_as_float(
                    record.get("variable_om_gbp_per_mwh", "0"), "variable_om_gbp_per_mwh", technology
                ),
                life_years=int(round(_as_float(record["economic_life_years"], "economic_life_years", technology))),
                price_year=int(round(_as_float(record["price_year"], "price_year", technology))),
                real_or_nominal=(record.get("real_or_nominal") or "").strip(),
                source=(record.get("source") or "").strip(),
                source_page=(record.get("source_page") or "").strip(),
                status=(record.get("status") or "").strip(),
            )

    if not rows:
        raise CostBasisError(f"{table_path} contains no technology rows")
    return rows


def table_row_name(assumptions: RenewableProjectAssumptions, technology: Optional[str] = None) -> str:
    """The table row that governs ``assumptions``.

    Args:
        assumptions: the assumption set being priced.
        technology: an explicit table row label; recommended when the caller knows the row.

    Returns:
        The row label in the audited table.

    Raises:
        CostBasisError: if the technology has no row. The engine's built-in default is not a substitute,
            because its calibration is exactly what this module is replacing.
    """
    if technology is not None:
        return technology
    row = TECHNOLOGY_ROWS.get(type(assumptions).__name__)
    if row is None:
        raise CostBasisError(
            f"{type(assumptions).__name__} has no audited-table row; pass technology= with one of "
            f"{sorted(set(TECHNOLOGY_ROWS.values()))}"
        )
    return row


def apply_cost_basis(
    assumptions: RenewableProjectAssumptions,
    *,
    technology: Optional[str] = None,
    cost_rows: Optional[Mapping[str, CostRow]] = None,
) -> AppliedCostBasis:
    """Return a copy of ``assumptions`` with CAPEX, O&M, life and duration pinned to the audited table.

    Financing fields (cost of debt, equity, gearing, DSCR, discount) are left untouched: the table prices
    assets, not money.

    Args:
        assumptions: the assumption set to re-price.
        technology: explicit table row; defaults to the row implied by the assumption class.
        cost_rows: a pre-loaded table; loaded from disk when omitted.

    Returns:
        The re-priced assumptions plus the row, conversions and notes needed to report provenance.

    Raises:
        CostBasisError: if the row is absent, the storage duration disagrees with the table, or the row's
            cost fields are unusable.
    """
    rows = cost_rows if cost_rows is not None else load_cost_rows()
    name = table_row_name(assumptions, technology)
    if name not in rows:
        raise CostBasisError(
            f"no audited row for {name!r}; available rows: {sorted(rows)}"
        )
    row = rows[name]

    notes: list[str] = []

    duration = assumptions.duration_hours
    if row.is_storage:
        table_hours = row.duration_hours
        if duration is None:
            duration = table_hours
            notes.append(f"duration hours taken from the table ({table_hours:g} h)")
        elif abs(float(duration) - float(table_hours)) > 1e-9:
            raise CostBasisError(
                f"{name!r} is a {table_hours:g}-hour row in the audited table but the assumptions ask for "
                f"{duration:g} h. Binning a technology the table does not price needs sourced energy-cost "
                "data first; re-pricing a two-hour asset as a four-hour one is not permitted."
            )
    elif duration is not None:
        raise CostBasisError(f"{name!r} is not a storage row, so it cannot carry duration_hours={duration!r}")

    capex_total = row.capex_per_kw_total(duration)
    if row.capex_energy_gbp_per_kwh == 0.0 and row.is_storage:
        notes.append("energy CAPEX is zero in this table row; storage cost is power-only")

    fixed_om_pct = row.fixed_om_gbp_per_kw_year / capex_total
    if row.capex_power_gbp_per_kw <= 0:
        raise CostBasisError(f"row {name!r} has a non-positive power CAPEX")
    if row.life_years <= 0:
        raise CostBasisError(f"row {name!r} has a non-positive economic life")

    updated = assumptions.model_copy(
        update={
            "capital_expenditure_per_kw": capex_total,
            "o_m_cost_pct_of_capital_cost": fixed_om_pct,
            "variable_om_per_mwh": row.variable_om_gbp_per_mwh,
            "project_lifetime_years": row.life_years,
            "duration_hours": duration,
        }
    )
    # The loan tenor is validated against the lifetime; re-assert the constraint after re-pricing.
    if updated.loan_tenor_years is not None and updated.loan_tenor_years > updated.project_lifetime_years:
        updated.loan_tenor_years = updated.project_lifetime_years
        notes.append(
            f"loan tenor capped at the {row.life_years}-year economic life of the audited row"
        )

    return AppliedCostBasis(
        assumptions=updated,
        row=row,
        capex_per_kw_total=capex_total,
        fixed_om_pct_of_capex=fixed_om_pct,
        duration_hours=duration,
        notes=tuple(notes),
    )


# --------------------------------------------------------------------------------------------------
# Operational insurance (audit 2026-12-09, finding D-M3)
# --------------------------------------------------------------------------------------------------

#: The PyPSA-GB configuration that transcribes the campaign's sourced insurance assumption, relative to a
#: checkout root. Its ``generator_costs.insurance`` block cites CEPA and GHD for DESNZ, *Electricity
#: Generation Cost Study* (2025; published as "Unabated gas: electricity generation cost study"; bib key
#: cepaghd2025unabatedgas), Table 3.5 (insurance 0.4% of capex a year, medium, 2024 prices, the basis DESNZ uses across
#: technologies) and, for offshore wind, BVG Associates, *Guide to an Offshore Wind Farm* (1 GW, FID 2027),
#: insurance GBP 11,220/MW/yr. Reading it keeps one provenance chain instead of retyping the figures.
INSURANCE_CONFIG_RELATIVE_PATH = Path("config") / "defaults" / "base" / "public_ownership.yaml"


@dataclass(frozen=True)
class InsuranceBasis:
    """The insurance premium applied to one technology row, with where it came from."""

    technology: str
    gbp_per_kw_year: float
    basis: str
    source_file: str


def insurance_for(technology: str, capex_per_kw: float, path: Optional[Path] = None) -> InsuranceBasis:
    """Annual operational insurance in GBP/kW/year (2024 prices) for an audited table row.

    DESNZ carries insurance as an LCOE input separate from fixed O&M (Electricity Generation Costs 2025,
    Section 1), so ``technology_costs.csv`` has none and an engine priced only on that table understates
    the required tariff by roughly 3-4% (audit finding D-M3).

    Args:
        technology: the audited table row, e.g. ``Offshore wind``.
        capex_per_kw: the row's total capex per kW, for the share-of-capex basis.
        path: the PyPSA-GB ``public_ownership.yaml``; resolved against the known checkouts when omitted.

    Raises:
        CostBasisError: if the configuration is missing or carries no insurance block, or the technology is
            listed as excluded (its cost source does not separate insurance from fixed O&M).
    """
    import yaml

    config_path = Path(path) if path is not None else find_in_checkouts(INSURANCE_CONFIG_RELATIVE_PATH)
    with config_path.open(encoding="utf-8") as handle:
        config = yaml.safe_load(handle) or {}
    block = ((config.get("generator_costs") or {}).get("insurance")) or {}
    if not block or not block.get("enabled", False):
        raise CostBasisError(f"{config_path} carries no enabled generator_costs.insurance block")
    if technology in (block.get("excluded_technologies") or []):
        raise CostBasisError(
            f"{technology!r} is excluded from the insurance block: its cost source does not separate "
            "insurance from fixed O&M"
        )
    explicit = (block.get("gbp_per_kw_year_by_technology") or {}).get(technology)
    if explicit is not None:
        return InsuranceBasis(technology, float(explicit), "technology-specific GBP/kW/yr", str(config_path))
    share = block.get("share_of_capex_per_year")
    if share is None:
        raise CostBasisError(f"{config_path} insurance block has no share_of_capex_per_year")
    return InsuranceBasis(
        technology, float(share) * float(capex_per_kw), f"{float(share):.2%} of capex a year", str(config_path)
    )
