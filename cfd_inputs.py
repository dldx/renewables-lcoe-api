"""DESNZ load factors, connection-and-use-of-system charges and contract terms, read from the audited chain.

The cost table in :mod:`cost_basis` prices an asset's capital and operating cost. It does not carry the
three inputs that decide whether a tariff is comparable to a published estimate or an observed clearing
price:

* the **expected net load factor** a bidder prices at award,
* the **connection and use of system** charge paid out of revenue, and
* the **contract term** over which a CfD pays its strike.

All three are in DESNZ *Electricity Generation Costs 2025* Annex A, and all three are already transcribed,
with their source cells, into the campaign's strike-input table:

    <PyPSA-GB checkout>/data/market/support/cfd_strike_inputs_2050.csv

Reading that table rather than retyping it keeps one provenance chain. Each row names its `source`,
`source_page` and whether the value is `sourced` or `declared`, so a figure can be traced to a cell.

**Verified against the primary publication.** The values below were re-checked on 2026-12-09 against
`annex-a-additional-estimates-and-key-assumptions-2025.xlsx`, sheet *Technical and Cost Assumptions*:

* row 37 `Connection and use of system charges` (GBP/MW/year): Fixed Offshore Wind 86,700; Onshore Wind
  17,700; Large Scale Solar PV 1,600; Tidal Stream 20,000. Floating offshore is `N/A` in the sheet and is
  declared equal to fixed offshore by footnote 11.
* row 4 `Average load factor`: offshore 0.48 (2030) rising to 0.50 (2040-2050); onshore 0.36 to 0.37;
  solar 0.12; tidal 0.37 to 0.33.
* rows 38-40 `Hurdle Rate`: offshore 7.3 / 8.9 / 10.6 per cent (low / medium / high); onshore and solar
  6.5 / 7.6 / 8.9.

The load factors matter as much as the capital cost. The engine's `OffshoreWindAssumptions` default is
0.61; DESNZ's published 2030 net load factor is 0.48. Using 0.61 understates the required tariff by
roughly a fifth before any other correction.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from cost_basis import CostBasisError, find_in_checkouts
from schema import RenewableProjectAssumptions

#: The campaign's strike-input table, relative to a checkout root.
INPUTS_RELATIVE_PATH = Path("data") / "market" / "support" / "cfd_strike_inputs_2050.csv"

#: Environment variable naming the table directly.
INPUTS_ENV_VAR = "GREEN_RATES_CFD_INPUTS"

#: Assumption class to the table's technology label. The table names technologies as DESNZ does.
TECHNOLOGY_LABELS: Mapping[str, str] = {
    "OffshoreWindAssumptions": "Offshore wind",
    "OnshoreWindAssumptions": "Onshore wind",
    "SolarPVAssumptions": "Solar PV",
    "UKLargeScaleSolarAssumptions": "Solar PV",
}

_REQUIRED_COLUMNS = (
    "technology",
    "from_build_year",
    "expected_load_factor",
    "use_of_system_gbp_per_kw_year",
    "term_years",
    "source",
    "source_page",
    "status",
)


class CfdInputError(CostBasisError):
    """A load factor, use-of-system charge or contract term could not be established."""


@dataclass(frozen=True)
class CfdInputs:
    """One row of the strike-input table: the non-capital inputs that make a tariff comparable."""

    technology: str
    from_build_year: int
    expected_load_factor: float
    use_of_system_gbp_per_kw_year: float
    term_years: int
    source: str
    source_page: str
    status: str

    @property
    def is_sourced(self) -> bool:
        """Whether the row's values are sourced rather than declared by analogy."""
        return self.status.strip().lower() == "sourced"


@dataclass(frozen=True)
class AppliedCfdInputs:
    """The assumption set with the table's load factor, charge and term applied, plus its provenance."""

    assumptions: RenewableProjectAssumptions
    inputs: CfdInputs
    notes: tuple[str, ...]

    def provenance(self) -> dict:
        """The applied inputs as a flat, reportable record."""
        return {
            "technology": self.inputs.technology,
            "from_build_year": self.inputs.from_build_year,
            "expected_load_factor": self.inputs.expected_load_factor,
            "use_of_system_gbp_per_kw_year": self.inputs.use_of_system_gbp_per_kw_year,
            "term_years": self.inputs.term_years,
            "source": self.inputs.source,
            "source_page": self.inputs.source_page,
            "status": self.inputs.status,
            "notes": list(self.notes),
        }


def default_inputs_path() -> Path:
    """The strike-input table, resolved against the known checkouts."""
    import os

    explicit = os.environ.get(INPUTS_ENV_VAR)
    if explicit:
        return Path(explicit).expanduser()
    return find_in_checkouts(INPUTS_RELATIVE_PATH)


def load_cfd_inputs(path: Optional[Path] = None) -> dict[str, dict[int, CfdInputs]]:
    """Read the strike-input table into ``{technology: {from_build_year: CfdInputs}}``.

    Raises:
        CfdInputError: if the table is missing, lacks a required column, or carries a non-numeric value.
            A blank load factor or charge is refused rather than defaulted: defaulting is what made the
            engine understate the required tariff.
    """
    table_path = Path(path) if path is not None else default_inputs_path()
    if not table_path.is_file():
        raise CfdInputError(f"strike-input table not found at {table_path}")

    table: dict[str, dict[int, CfdInputs]] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in _REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise CfdInputError(f"{table_path} is missing columns {missing}")
        for record in reader:
            technology = (record.get("technology") or "").strip()
            if not technology:
                raise CfdInputError(f"{table_path} has a row with no technology label")
            try:
                year = int(float(record["from_build_year"]))
                load_factor = float(record["expected_load_factor"])
                charge = float(record["use_of_system_gbp_per_kw_year"])
                term = int(float(record["term_years"]))
            except (TypeError, ValueError) as exc:
                raise CfdInputError(
                    f"row {technology!r} ({record.get('from_build_year')}) has a non-numeric value: {exc}"
                ) from exc
            if not 0 < load_factor <= 1:
                raise CfdInputError(f"row {technology!r} has an implausible load factor {load_factor}")
            if charge < 0:
                raise CfdInputError(f"row {technology!r} has a negative use-of-system charge {charge}")
            if term <= 0:
                raise CfdInputError(f"row {technology!r} has a non-positive term {term}")
            table.setdefault(technology, {})[year] = CfdInputs(
                technology=technology,
                from_build_year=year,
                expected_load_factor=load_factor,
                use_of_system_gbp_per_kw_year=charge,
                term_years=term,
                source=(record.get("source") or "").strip(),
                source_page=(record.get("source_page") or "").strip(),
                status=(record.get("status") or "").strip(),
            )

    if not table:
        raise CfdInputError(f"{table_path} contains no rows")
    return table


def inputs_for(
    technology: str, from_build_year: int = 2025, table: Optional[Mapping[str, dict[int, CfdInputs]]] = None
) -> CfdInputs:
    """The row governing ``technology`` at ``from_build_year``, taking the latest row at or before it.

    Args:
        technology: the table's technology label, for example ``Offshore wind``.
        from_build_year: the commissioning year being priced.
        table: a pre-loaded table; loaded from disk when omitted.

    Raises:
        CfdInputError: if the technology has no row, or every row is for a later year.
    """
    loaded = table if table is not None else load_cfd_inputs()
    rows = loaded.get(technology)
    if not rows:
        raise CfdInputError(f"no strike-input row for {technology!r}; available: {sorted(loaded)}")
    eligible = [year for year in rows if year <= from_build_year]
    if not eligible:
        raise CfdInputError(
            f"{technology!r} has no row at or before {from_build_year}; rows start at {min(rows)}"
        )
    return rows[max(eligible)]


def apply_cfd_inputs(
    assumptions: RenewableProjectAssumptions,
    *,
    technology: Optional[str] = None,
    from_build_year: int = 2025,
    table: Optional[Mapping[str, dict[int, CfdInputs]]] = None,
) -> AppliedCfdInputs:
    """Return a copy of ``assumptions`` with the audited load factor, use-of-system charge and term applied.

    The contract term is only applied when it fits inside the assumption set's economic life; otherwise the
    mismatch is raised, because a term longer than the asset's life is not financeable.

    Args:
        assumptions: the priced assumption set, normally already through :func:`cost_basis.apply_cost_basis`.
        technology: explicit table label; defaults to the label implied by the assumption class.
        from_build_year: the commissioning year being priced.
        table: a pre-loaded table.

    Returns:
        The updated assumptions plus the row and notes needed to report provenance.
    """
    label = technology or TECHNOLOGY_LABELS.get(type(assumptions).__name__)
    if label is None:
        raise CfdInputError(
            f"{type(assumptions).__name__} has no strike-input technology label; pass technology= with one of "
            f"{sorted(set(TECHNOLOGY_LABELS.values()))}"
        )
    row = inputs_for(label, from_build_year, table)
    notes: list[str] = []

    if row.term_years > assumptions.project_lifetime_years:
        raise CfdInputError(
            f"{label!r} has a {row.term_years}-year contract term against a "
            f"{assumptions.project_lifetime_years}-year economic life"
        )
    if not row.is_sourced:
        notes.append(f"row status is {row.status!r}: values declared rather than sourced")
    if row.use_of_system_gbp_per_kw_year >= 50:
        notes.append("use-of-system charge is large; verify it against the site's charging zone")

    updated = assumptions.model_copy(
        update={
            "capacity_factor": row.expected_load_factor,
            "use_of_system_per_kw_year": row.use_of_system_gbp_per_kw_year,
            "revenue_horizon_years": row.term_years,
        }
    )
    return AppliedCfdInputs(assumptions=updated, inputs=row, notes=tuple(notes))
