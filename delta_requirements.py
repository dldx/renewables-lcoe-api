"""R3: the delta-requirement table and the GW a discount enables per 100 bps.

R2 established *which* pipeline cohorts fail the AR8 administrative strike price, and at what borrowing
cost. R3 turns that threshold into the two numbers a policy reader needs:

* **How much discount does a cohort need to be restored?** One row per screenable REPD project and
  debt-rate grid point, carrying project identity, technology, status, capacity, the interpolated
  threshold, the required discount in basis points, and whether the project clears without policy and at
  each offered dose.
* **How many GW does 100 bps buy, given where the borrowing cost already sits?** Increments 0 -> 100,
  100 -> 200, 200 -> 250 and the total 0 -> 250, by technology and bucket and overall, every row
  conditional on a stated debt rate.

**The identity R3 rests on.** In the engine (``schema.RenewableProjectAssumptions.effective_cost_of_debt``)
the discount enters the debt rate and nothing else::

    effective_cost_of_debt = max(0.0001, cost_of_debt - green_discount_bps / 10000)

so for every grid point ``i`` and dose ``δ``::

    tariff(i, δ) = tariff(i - δ, 0)

Because the required tariff is increasing in the debt rate, a cohort that fails at ``i`` is restored when
``i - δ`` falls at or below its no-discount threshold ``θ``. Therefore::

    required_delta_bps = max(0, (i - θ) * 10_000)

This is a **debt-facility discount**, not a WACC pass-through. At 70%-80% gearing the WACC effect of 250
bps is 1.75-2.00 pp before tax and 1.31-1.50 pp after it (sequencing decision section 4.1), so the two
quantities must never be substituted. The identity also means the GW a dose "enables" is **not a property
of the dose**: it depends on where the borrowing cost already is relative to the threshold. That is why the
aggregate table is conditional on the debt rate and why a single unconditional "GW enabled by green rates"
headline would be invalid.

**Thresholds are interpolated, requirements are not solved roots.** :func:`pipeline_screen.crossing_from_grid`
reads the crossing off the 75 bps debt-rate grid by linear interpolation. The required delta inherits that
interpolation, so it is reported to 0.1 bp and should be read as "about N bps", not as a solved value.

**Grid edges are not fabricated.** If a cohort clears at every grid point, its requirement at every grid
point is exactly zero because it already clears (read directly from the grid, not from the threshold). If a
cohort fails at the bottom of the grid, the no-discount threshold lies *below* the grid; the requirement is
then a lower bound ``(i - grid_lower) * 10_000`` and is labelled ``lower_bound_threshold_below_grid``. No
exact requirement is invented beyond the observed range.

**What this is not.** It is not a forecast of build volumes, not a system dispatch result, and not a
statement about existing operational assets or contracted CfDs. REPD records a development pipeline;
whether a registered application is ever built is outside this screen.

**Correction (2026-12-09 audit).** The screen now runs on the corrected engine (CPI-indexed strike under
nominal rates, closure when the post-term merchant margin is negative, post-tax CFADS sculpting, tax-loss
relief) with DESNZ-basis insurance, on the corrected population (floating offshore unpriced, superseded
REPD revisions dropped, terminated CfDs screened as uncontracted in their own class); see
:mod:`pipeline_screen`. The identity above still holds because the central case applies δ for the whole
loan tenor with full pass-through; the facility-tenor and pass-through sensitivities in
``pipeline_screen.specification_band`` break it deliberately (audit finding D-M4).

**Merchant tail (2026-12-13).** After the 20-year term the plant sells into the wholesale market until the
end of its economic life, at the DESNZ EEP 2024-2050 Reference baseload price times the observed capture
ratio (:mod:`merchant_prices`, ``pipeline_screen.MERCHANT_CASE``). ``--merchant-case zero`` reproduces the
results published before 2026-12-13, which valued those years at nothing.

Usage::

    .venv/bin/python delta_requirements.py --markdown
    .venv/bin/python delta_requirements.py --write-results
    .venv/bin/python delta_requirements.py --write-results --merchant-case zero --out-dir /tmp/r3_zero
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from typing import Iterable, Optional, Sequence

import polars as pl

import cost_basis
import merchant_prices
import pipeline_screen as ps
from rate_sweep import DEFAULT_CREDIT_SPREAD

#: Price base of the audited cost table (``technology_costs.csv``, ``price_year = 2024``) and of the AR8
#: administrative strike prices. Read from the cost table where possible; this constant is the fallback
#: assertion that the screen has not silently changed base.
PRICE_YEAR = 2024

#: The offered policy doses, matching R1/R2. ``DEFAULT_GREEN_DISCOUNTS_BPS`` is the single source.
OFFERED_DOSES_BPS: tuple[float, ...] = tuple(float(bps) for bps in ps.DEFAULT_GREEN_DISCOUNTS_BPS)

#: The GW increments the aggregate table reports. The first three partition the total exactly because the
#: clearing set is nested: a project that clears at 100 bps also clears at 200 and 250.
GW_INCREMENTS_BPS: tuple[tuple[float, float], ...] = ((0.0, 100.0), (100.0, 200.0), (200.0, 250.0), (0.0, 250.0))

#: Root of the machine-readable outputs, relative to this module.
RESULTS_RELATIVE_DIR = Path("data") / "results" / "r3"

#: The status values a project row's ``delta_status`` can take, and their meaning.
DELTA_STATUS_CLEARS = "clears_without_policy"
DELTA_STATUS_INTERPOLATED = "interpolated_exact_identity"
DELTA_STATUS_LOWER_BOUND = "lower_bound_threshold_below_grid"
DELTA_STATUS_UNKNOWN = "unknown_threshold_above_grid"

#: The cohort-level cost/tariff statement repeated on every project row. REPD supplies capacity and
#: status, not project-specific cost dispersion; smoothing that over would invent data.
COST_SCOPE = "cohort-level (technology,bucket); not project-specific"


class DeltaRequirementError(ps.PipelineScreenError):
    """The delta-requirement table could not be built consistently from the R2 frame."""


# --------------------------------------------------------------------------------------------------
# Thresholds and the required discount
# --------------------------------------------------------------------------------------------------


def grid_bounds(grid: pl.DataFrame) -> tuple[float, float]:
    """The lowest and highest debt rates the screen priced."""
    rates = grid["debt_rate"].unique().to_list()
    if not rates:
        raise DeltaRequirementError("the screen frame carries no debt rates")
    return float(min(rates)), float(max(rates))


def threshold_status(threshold: ps.Threshold, *, epsilon: float = 1e-12) -> str:
    """Label whether an interpolated threshold is inside the grid or pinned to an edge.

    ``pipeline_screen.Threshold`` reports an edge when the cohort never crosses the hurdle within the
    grid. A lower edge means the cohort already fails at the cheapest grid point (the true threshold is
    below the grid); an upper edge means it still clears at the most expensive one (the true threshold is
    above the grid).
    """
    if threshold.interior:
        return "interior"
    if abs(threshold.debt_rate - threshold.lower) <= epsilon:
        return "below_grid"
    return "above_grid"


def required_delta_bps(
    threshold: ps.Threshold,
    debt_rate: float,
    *,
    clears_without_policy: bool,
) -> tuple[Optional[float], str]:
    """The discount required for a cohort to clear its hurdle at ``debt_rate``.

    Args:
        threshold: the no-discount crossing for the cohort, from
            :func:`pipeline_screen.crossing_from_grid`.
        debt_rate: the undiscounted commercial borrowing cost being tested.
        clears_without_policy: whether the project already clears at ``debt_rate`` with no discount. This is
            read from the grid row itself, so a cleared project is exactly zero rather than an
             interpolation of a threshold it sits below.

    Returns:
        ``(required_delta_bps, status)``. The value is ``None`` only for the defensive case of a grid-edge
        inconsistency, which :func:`project_delta_table` refuses to publish silently.
    """
    if clears_without_policy:
        return 0.0, DELTA_STATUS_CLEARS
    status = threshold_status(threshold)
    if status == "interior":
        return max(0.0, (float(debt_rate) - threshold.debt_rate) * 10_000.0), DELTA_STATUS_INTERPOLATED
    if status == "below_grid":
        # The true threshold is below the grid, so (i - grid_lower) is a lower bound on the requirement.
        return max(0.0, (float(debt_rate) - threshold.lower) * 10_000.0), DELTA_STATUS_LOWER_BOUND
    # A cohort pinned above the grid clears at every grid point; failure here would mean the grid row and
    # the threshold disagree, which is a defect in the caller rather than a quantity to estimate.
    return None, DELTA_STATUS_UNKNOWN


def cohort_thresholds(grid: pl.DataFrame, *, discount_bps: float = 0.0) -> pl.DataFrame:
    """One row per (technology, bucket) with its no-discount threshold and edge status.

    Raises:
        DeltaRequirementError: if a cohort has fewer than two grid points, or an edge-pinned threshold
            disagrees with the grid's own clearing flags.
    """
    lower, upper = grid_bounds(grid)
    records = []
    keys = grid.select("technology", "bucket").unique(maintain_order=True).iter_rows(named=True)
    for key in keys:
        technology, bucket = key["technology"], key["bucket"]
        cohort_rows = grid.filter((pl.col("technology") == technology) & (pl.col("bucket") == bucket))
        hurdle = float(cohort_rows["hurdle_gbp_per_mwh"][0])
        threshold = ps.crossing_from_grid(
            grid, hurdle=hurdle, technology=technology, bucket=bucket, discount_bps=discount_bps
        )
        status = threshold_status(threshold)
        without = cohort_rows.filter(pl.col("green_discount_bps") == float(discount_bps)).sort("debt_rate")
        at_lower = bool(without.filter(pl.col("debt_rate") == lower)["clears"][0])
        at_upper = bool(without.filter(pl.col("debt_rate") == upper)["clears"][0])
        if status == "below_grid" and at_lower:
            raise DeltaRequirementError(
                f"{technology}/{bucket} is pinned below {lower:.4f} but its grid row clears there"
            )
        if status == "above_grid" and not at_upper:
            raise DeltaRequirementError(
                f"{technology}/{bucket} is pinned above {upper:.4f} but its grid row fails there"
            )
        records.append(
            {
                "technology": technology,
                "bucket": bucket,
                "hurdle_gbp_per_mwh": hurdle,
                "threshold_debt_rate": threshold.debt_rate,
                "threshold_status": status,
                "threshold_interpolated": bool(threshold.interior),
                "grid_lower_debt_rate": lower,
                "grid_upper_debt_rate": upper,
            }
        )
    return pl.DataFrame(records)


# --------------------------------------------------------------------------------------------------
# The project-level table
# --------------------------------------------------------------------------------------------------


def screenable_projects(extract: Optional[ps.RepdExtract] = None) -> tuple[ps.RepdProject, ...]:
    """Every REPD project inside the R2 counterfactual: priced, live and uncontracted.

    The Q3 2026 extract carries one exact duplicate register row (``ref_id`` 7679, a 4.2 MW onshore
    scheme). Identical rows are collapsed so the project table cannot double-count capacity; if a
    ``ref_id`` repeats with *different* attributes the screen refuses it, because that is a data question,
    not something to de-duplicate silently.
    """
    source = extract if extract is not None else ps.load_screen_population()
    selected = tuple(project for project in source.projects if project.is_screenable)
    unique = tuple(dict.fromkeys(selected))
    seen: dict[int, ps.RepdProject] = {}
    for project in unique:
        previous = seen.get(project.ref_id)
        if previous is not None and previous != project:
            raise DeltaRequirementError(
                f"REPD ref_id {project.ref_id} repeats with different attributes; resolve the register first"
            )
        seen[project.ref_id] = project
    return unique


def duplicate_register_rows(extract: Optional[ps.RepdExtract] = None) -> int:
    """How many screenable register rows were exact duplicates and therefore collapsed."""
    source = extract if extract is not None else ps.load_screen_population()
    selected = [project for project in source.projects if project.is_screenable]
    return len(selected) - len(screenable_projects(source))


def project_attributes(projects: Iterable[ps.RepdProject]) -> pl.DataFrame:
    """The project identity columns, one row per screenable project."""
    records = [
        {
            "ref_id": int(project.ref_id),
            "site_name": project.site_name,
            "technology_type": project.technology_type,
            "technology": project.cost_row,
            "status": project.status,
            "bucket": project.bucket,
            "contract_class": project.contract_class,
            "capacity_mw": float(project.capacity_mw),
            "region": project.region,
            "country": project.country,
        }
        for project in projects
    ]
    if not records:
        raise DeltaRequirementError("no screenable REPD projects; the extract or filter is wrong")
    frame = pl.DataFrame(records)
    duplicates = frame.group_by("ref_id").len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise DeltaRequirementError(f"duplicate REPD ref_ids: {duplicates['ref_id'].to_list()[:5]}")
    return frame


def _cohort_metadata(grid: pl.DataFrame) -> pl.DataFrame:
    """One row per cohort with the cost/tariff provenance the project rows must carry."""
    cost_rows = cost_basis.load_cost_rows()
    records = []
    for row in cohort_thresholds(grid).iter_rows(named=True):
        technology = row["technology"]
        cohort_rows = grid.filter((pl.col("technology") == technology) & (pl.col("bucket") == row["bucket"]))
        records.append(
            {
                **row,
                "contract_term_years": int(cohort_rows["contract_term_years"][0]),
                "merchant_price_gbp_per_mwh": float(cohort_rows["merchant_price_gbp_per_mwh"][0]),
                "hurdle_round": str(cohort_rows["hurdle_round"][0]),
                "hurdle_source": str(cohort_rows["hurdle_source"][0]),
                "cost_source": str(cohort_rows["cost_source"][0]),
                "price_year": int(cost_rows[technology].price_year),
                "model_year": int(ps.MODEL_YEAR),
            }
        )
    return pl.DataFrame(records)


def project_delta_table(
    *,
    grid: Optional[pl.DataFrame] = None,
    extract: Optional[ps.RepdExtract] = None,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    check_consistency: bool = True,
) -> pl.DataFrame:
    """One row per screenable REPD project and debt-rate grid point.

    Args:
        grid: output of :func:`pipeline_screen.screen`; built from the REPD extract when omitted.
        extract: the REPD extract, used for project identity and the source partition.
        credit_spread: the spread that converts a debt rate to a Bank Rate, stated as an assumption.
        check_consistency: verify that the threshold-derived requirement agrees with the grid's own
            clearing flags at every grid point (raises if not).

    Returns:
        The long project table. Cost, load factor, tariff and therefore the delta requirement are
        cohort-level: REPD supplies capacity and status, not project-specific cost dispersion.

    Raises:
        DeltaRequirementError: if the extract and the grid disagree on which cohorts are screenable, if a
            required delta cannot be established, or if the threshold and grid clearing flags disagree.
    """
    source = extract if extract is not None else ps.load_screen_population()
    projects = screenable_projects(source)
    if grid is None:
        grid = ps.screen(ps.build_cohorts(source.projects))
    cohorts = _cohort_metadata(grid)

    if set((project.cost_row, project.bucket) for project in projects) - set(
        (row["technology"], row["bucket"]) for row in cohorts.iter_rows(named=True)
    ):
        raise DeltaRequirementError("a screenable project's cohort is absent from the grid")

    rates = sorted(float(rate) for rate in grid["debt_rate"].unique().to_list())
    base = project_attributes(projects).join(cohorts, on=["technology", "bucket"], how="inner")
    base = base.join(pl.DataFrame({"debt_rate": rates}), how="cross")

    wide = grid.select("technology", "bucket", "debt_rate").unique()
    for dose in OFFERED_DOSES_BPS:
        chunk = (
            grid.filter(pl.col("green_discount_bps") == float(dose))
            .select(
                "technology",
                "bucket",
                "debt_rate",
                pl.col("required_tariff_gbp_per_mwh").alias(f"tariff_gbp_per_mwh_{int(dose)}"),
                pl.col("clears").alias(f"clears_at_{int(dose)}_bps"),
            )
        )
        wide = wide.join(chunk, on=["technology", "bucket", "debt_rate"], how="left")
    base = base.join(wide, on=["technology", "bucket", "debt_rate"], how="left")
    missing = base.filter(pl.col("clears_at_0_bps").is_null())
    if missing.height:
        raise DeltaRequirementError(f"{missing.height} project rows have no tariff at the first dose")

    base = base.with_columns(pl.col("debt_rate").sub(credit_spread).alias("bank_rate"))

    clears_0 = pl.col("clears_at_0_bps")
    required = (
        pl.when(clears_0)
        .then(pl.lit(0.0))
        .when(pl.col("threshold_status") == "interior")
        .then((pl.col("debt_rate") - pl.col("threshold_debt_rate")) * 10_000.0)
        .when(pl.col("threshold_status") == "below_grid")
        .then((pl.col("debt_rate") - pl.col("grid_lower_debt_rate")) * 10_000.0)
        .otherwise(None)
    )
    delta_status = (
        pl.when(clears_0)
        .then(pl.lit(DELTA_STATUS_CLEARS))
        .when(pl.col("threshold_status") == "interior")
        .then(pl.lit(DELTA_STATUS_INTERPOLATED))
        .when(pl.col("threshold_status") == "below_grid")
        .then(pl.lit(DELTA_STATUS_LOWER_BOUND))
        .otherwise(pl.lit(DELTA_STATUS_UNKNOWN))
    )
    base = base.with_columns(required.alias("required_delta_bps_raw"), delta_status.alias("delta_status"))

    if check_consistency:
        inconsistent = base.filter(
            (pl.col("required_delta_bps_raw").is_null() & (~clears_0))
            | (pl.col("required_delta_bps_raw").is_not_null() & (pl.col("required_delta_bps_raw") < 0))
        )
        if inconsistent.height:
            raise DeltaRequirementError(
                f"{inconsistent.height} rows have an inconsistent threshold/clearing combination"
            )
        # The identity check: at (i, δ) the cohort must clear iff it clears at (i - δ, 0). Where
        # (i - δ) is itself a grid point the exact equality is checked in the tests; here the weaker
        # monotonicity check is enough to catch a join defect.
        for lower, upper in GW_INCREMENTS_BPS[:3]:
            worsening = base.filter(pl.col(f"clears_at_{int(lower)}_bps") & ~pl.col(f"clears_at_{int(upper)}_bps"))
            if worsening.height:
                raise DeltaRequirementError(
                    f"clearing is not monotone between {lower:.0f} and {upper:.0f} bps"
                )

    for dose in OFFERED_DOSES_BPS:
        base = base.with_columns(
            # schema.effective_cost_of_debt floors the rate at 0.0001; mirror it so a reported effective
            # rate can never disagree with the rate the engine priced.
            pl.col("debt_rate")
            .sub(float(dose) / 10_000.0)
            .clip(lower_bound=0.0001)
            .alias(f"effective_debt_rate_at_{int(dose)}_bps")
        )

    base = base.with_columns(
        pl.col("required_delta_bps_raw").round(1).alias("required_delta_bps"),
        pl.col("threshold_debt_rate").round(5),
        (pl.col("threshold_debt_rate") - credit_spread).round(5).alias("threshold_bank_rate"),
        pl.col("bank_rate").round(5),
        pl.lit(COST_SCOPE).alias("cost_scope"),
        pl.lit(PRICE_YEAR).alias("price_year"),
        pl.lit(int(ps.MODEL_YEAR)).alias("model_year"),
        pl.lit(str(source.source_file)).alias("repd_source_file"),
    ).drop("required_delta_bps_raw")

    columns = [
        "ref_id",
        "site_name",
        "technology_type",
        "technology",
        "status",
        "bucket",
        "contract_class",
        "capacity_mw",
        "region",
        "country",
        "contract_term_years",
        "hurdle_round",
        "hurdle_gbp_per_mwh",
        "price_year",
        "model_year",
        "debt_rate",
        "bank_rate",
        "threshold_debt_rate",
        "threshold_bank_rate",
        "threshold_status",
        "threshold_interpolated",
        "required_delta_bps",
        "delta_status",
        "clears_without_policy",
        "clears_at_0_bps",
        "clears_at_100_bps",
        "clears_at_200_bps",
        "clears_at_250_bps",
        "effective_debt_rate_at_0_bps",
        "effective_debt_rate_at_100_bps",
        "effective_debt_rate_at_200_bps",
        "effective_debt_rate_at_250_bps",
        "tariff_gbp_per_mwh_0",
        "tariff_gbp_per_mwh_100",
        "tariff_gbp_per_mwh_200",
        "tariff_gbp_per_mwh_250",
        "cost_scope",
        "cost_source",
        "hurdle_source",
        "repd_source_file",
    ]
    base = base.with_columns(clears_0.alias("clears_without_policy"))
    return base.select(columns).sort(["technology", "bucket", "ref_id", "debt_rate"])


# --------------------------------------------------------------------------------------------------
# Aggregates: GW enabled per 100 bps, and the cohort summary
# --------------------------------------------------------------------------------------------------


def _increment_frame(projects: pl.DataFrame) -> pl.DataFrame:
    """The project table exploded into one row per GW increment."""
    records = []
    for order, (lower, upper) in enumerate(GW_INCREMENTS_BPS):
        frame = projects.select(
            "technology",
            "bucket",
            "debt_rate",
            "capacity_mw",
            pl.col(f"clears_at_{int(lower)}_bps").alias("clears_from"),
            pl.col(f"clears_at_{int(upper)}_bps").alias("clears_to"),
        ).with_columns(
            pl.lit(lower).alias("from_bps"),
            pl.lit(upper).alias("to_bps"),
            pl.lit(f"{int(lower)}->{int(upper)}").alias("increment"),
            pl.lit(order).alias("increment_order"),
        )
        records.append(frame)
    return pl.concat(records)


def gw_enabled_table(
    projects: pl.DataFrame,
    *,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    price_year: int = PRICE_YEAR,
    model_year: int = int(ps.MODEL_YEAR),
) -> pl.DataFrame:
    """GW that each offered increment enables, by technology and bucket and overall, per debt rate.

    A project counts as enabled by ``from -> to`` when it clears at ``to`` and does not clear at ``from``.
    Because the clearing set is nested in the dose, the first three increments partition the 0 -> 250
    total exactly; the tests assert it.

    Args:
        projects: output of :func:`project_delta_table`.
        credit_spread: the stated spread, documented on every row.
        price_year: price base of the tariffs and hurdles, carried on every row.
        model_year: commissioning year the costs represent, carried on every row.

    Returns:
        Rows at three levels -- ``technology``, ``technology_bucket`` and ``overall`` -- with the increment,
        the GW enabled, the projects enabled, the clearing GW at each end, the group's total GW and the
        provenance (technology, bucket, debt rate, Bank Rate, hurdle round, term, price base).
    """
    increments = _increment_frame(projects).with_columns(
        (pl.col("capacity_mw") / 1000.0).alias("capacity_gw"),
        (pl.col("clears_to") & ~pl.col("clears_from")).alias("enabled"),
    )

    def _aggregate(group_columns: Sequence[str], level: str) -> pl.DataFrame:
        grouped = increments.group_by(
            [*group_columns, "debt_rate", "increment", "from_bps", "to_bps", "increment_order"]
        ).agg(
            pl.col("capacity_gw").filter(pl.col("enabled")).sum().alias("gw_enabled"),
            pl.col("enabled").sum().alias("projects_enabled"),
            pl.col("capacity_gw").filter(pl.col("clears_from")).sum().alias("gw_clearing_from"),
            pl.col("capacity_gw").filter(pl.col("clears_to")).sum().alias("gw_clearing_to"),
            pl.col("capacity_gw").sum().alias("gw_total_in_group"),
            pl.col("clears_to").count().alias("project_rows_in_group"),
        )
        grouped = grouped.with_columns(
            pl.lit(level).alias("level"),
            (pl.col("debt_rate") - credit_spread).round(5).alias("bank_rate"),
            pl.lit(price_year).alias("price_year"),
            pl.lit(model_year).alias("model_year"),
        )
        if "technology" not in group_columns:
            grouped = grouped.with_columns(pl.lit("all").alias("technology"))
        if "bucket" not in group_columns:
            grouped = grouped.with_columns(pl.lit("all").alias("bucket"))
        return grouped

    detailed = _aggregate(["technology", "bucket"], "technology_bucket")
    by_technology = _aggregate(["technology"], "technology")
    overall = _aggregate([], "overall")

    # Cohort-level provenance is constant within a technology; hazard it explicitly for "all" rows.
    provenance = (
        projects.group_by("technology")
        .agg(
            pl.col("hurdle_round").first().alias("hurdle_round"),
            pl.col("contract_term_years").first().alias("contract_term_years"),
            pl.col("hurdle_gbp_per_mwh").first().alias("hurdle_gbp_per_mwh"),
            pl.col("threshold_status").first().alias("threshold_status"),
            pl.col("cost_source").first().alias("cost_source"),
            pl.col("hurdle_source").first().alias("hurdle_source"),
            pl.col("price_year").first().alias("price_year_from_projects"),
            pl.col("model_year").first().alias("model_year_from_projects"),
        )
    )
    # Global constants for the "all" roll-up, computed from the same project rows rather than typed.
    rounds = sorted({str(value) for value in projects["hurdle_round"].unique().to_list()})
    terms = sorted({int(value) for value in projects["contract_term_years"].unique().to_list()})
    global_round = rounds[0] if len(rounds) == 1 else "multiple rounds; see project table"
    global_term = terms[0] if len(terms) == 1 else None

    combined = pl.concat(
        [detailed, by_technology, overall],
        how="diagonal_relaxed",
    ).join(provenance, on="technology", how="left")
    is_overall = pl.col("technology") == "all"
    combined = combined.with_columns(
        pl.col("gw_enabled").round(4),
        pl.col("gw_clearing_from").round(4),
        pl.col("gw_clearing_to").round(4),
        pl.col("gw_total_in_group").round(4),
        pl.when(is_overall)
        .then(pl.lit("multiple cohort-level sources; see project table"))
        .otherwise(pl.col("cost_source"))
        .alias("cost_source"),
        pl.when(is_overall)
        .then(pl.lit("multiple cohort-level sources; see project table"))
        .otherwise(pl.col("hurdle_source"))
        .alias("hurdle_source"),
        pl.when(is_overall)
        .then(pl.lit(global_round))
        .otherwise(pl.col("hurdle_round"))
        .alias("hurdle_round"),
        pl.when(is_overall)
        .then(pl.lit(global_term, dtype=pl.Int64))
        .otherwise(pl.col("contract_term_years"))
        .alias("contract_term_years"),
        pl.when(is_overall)
        .then(pl.lit("multiple cohort-level thresholds; see project table"))
        .otherwise(pl.col("threshold_status"))
        .alias("threshold_status"),
    )
    ordered = combined.select(
        "level",
        "technology",
        "bucket",
        "debt_rate",
        "bank_rate",
        "increment",
        "from_bps",
        "to_bps",
        "increment_order",
        "gw_enabled",
        "projects_enabled",
        "gw_clearing_from",
        "gw_clearing_to",
        "gw_total_in_group",
        "project_rows_in_group",
        "hurdle_round",
        "hurdle_gbp_per_mwh",
        "threshold_status",
        "contract_term_years",
        "price_year",
        "model_year",
        "cost_source",
        "hurdle_source",
    ).sort(["level", "technology", "bucket", "debt_rate", "increment_order"])
    return ordered.drop("increment_order")


def cohort_delta_summary(
    projects: pl.DataFrame, *, credit_spread: float = DEFAULT_CREDIT_SPREAD
) -> pl.DataFrame:
    """Minimum delta needed at each debt rate, and the maximum offered dose status, per cohort.

    Args:
        projects: output of :func:`project_delta_table`.
        credit_spread: the stated spread used to express the threshold debt rate as a Bank Rate.

    Returns:
        One row per (technology, bucket, debt rate) with capacity, project count, threshold, required
        delta, clearing status at every offered dose, and whether the strongest offered dose restores it.
    """
    grouped = projects.group_by(["technology", "bucket", "debt_rate"]).agg(
        pl.col("capacity_mw").sum().alias("capacity_mw"),
        pl.col("ref_id").n_unique().alias("projects"),
        pl.col("threshold_debt_rate").first(),
        pl.col("threshold_status").first(),
        pl.col("required_delta_bps").max().alias("required_delta_bps"),
        pl.col("delta_status").first().alias("delta_status"),
        pl.col("clears_without_policy").all().alias("clears_without_policy"),
        pl.col("clears_at_0_bps").all().alias("clears_at_0_bps"),
        pl.col("clears_at_100_bps").all().alias("clears_at_100_bps"),
        pl.col("clears_at_200_bps").all().alias("clears_at_200_bps"),
        pl.col("clears_at_250_bps").all().alias("clears_at_250_bps"),
        pl.col("contract_term_years").first(),
        pl.col("hurdle_round").first(),
        pl.col("hurdle_gbp_per_mwh").first(),
        pl.col("price_year").first(),
        pl.col("model_year").first(),
        pl.col("bank_rate").first(),
    )
    grouped = grouped.with_columns(
        (pl.col("capacity_mw") / 1000.0).round(2).alias("capacity_gw"),
        (pl.col("threshold_debt_rate") - credit_spread).round(5).alias("threshold_bank_rate"),
        pl.when(pl.col("clears_at_0_bps"))
        .then(pl.lit(0.0))
        .when(pl.col("clears_at_100_bps"))
        .then(pl.lit(100.0))
        .when(pl.col("clears_at_200_bps"))
        .then(pl.lit(200.0))
        .when(pl.col("clears_at_250_bps"))
        .then(pl.lit(250.0))
        .otherwise(None)
        .alias("smallest_clearing_offered_dose_bps"),
        pl.when(pl.col("clears_at_0_bps"))
        .then(pl.lit("clears_without_policy"))
        .when(pl.col("clears_at_100_bps"))
        .then(pl.lit("restored_at_100bps"))
        .when(pl.col("clears_at_200_bps"))
        .then(pl.lit("restored_at_200bps"))
        .when(pl.col("clears_at_250_bps"))
        .then(pl.lit("restored_at_250bps"))
        .otherwise(pl.lit("not_restored_at_250bps"))
        .alias("maximum_offered_dose_status"),
    )
    return grouped.select(
        "technology",
        "bucket",
        "debt_rate",
        "bank_rate",
        "capacity_mw",
        "capacity_gw",
        "projects",
        "threshold_debt_rate",
        "threshold_bank_rate",
        "threshold_status",
        "required_delta_bps",
        "delta_status",
        "clears_without_policy",
        "clears_at_0_bps",
        "clears_at_100_bps",
        "clears_at_200_bps",
        "clears_at_250_bps",
        "smallest_clearing_offered_dose_bps",
        "maximum_offered_dose_status",
        "hurdle_round",
        "hurdle_gbp_per_mwh",
        "contract_term_years",
        "price_year",
        "model_year",
    ).sort(["technology", "bucket", "debt_rate"])


# --------------------------------------------------------------------------------------------------
# Reporting and outputs
# --------------------------------------------------------------------------------------------------


def _fmt(value: object, column: str) -> str:
    if value is None:
        return ""
    if column in ("debt_rate", "bank_rate", "threshold_debt_rate"):
        return f"{float(value) * 100:.2f}%"
    if column in ("required_delta_bps", "from_bps", "to_bps", "smallest_clearing_offered_dose_bps"):
        return f"{float(value):.1f}"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:,.3f}"
    return str(value)


def _table(frame: pl.DataFrame, columns: Sequence[str], headers: Sequence[str]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---:" for _ in headers) + " |"]
    for row in frame.iter_rows(named=True):
        lines.append("| " + " | ".join(_fmt(row[column], column) for column in columns) + " |")
    return "\n".join(lines)


def markdown_report(
    *,
    projects: pl.DataFrame,
    aggregates: pl.DataFrame,
    summary: pl.DataFrame,
    extract: Optional[ps.RepdExtract] = None,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    merchant_price_per_mwh: merchant_prices.MerchantInput = ps.MERCHANT_CASE,
) -> str:
    """Render the R3 tables as markdown, so a written record cannot drift from the model.

    The full project table is 55,000 rows and belongs in the CSV, not in prose. This report carries the
    cohort summary for every grid point and the aggregate GW table, plus a sampled project excerpt that
    shows one row per technology at the reference rate.
    """
    source = extract if extract is not None else ps.load_screen_population()
    lower, upper = grid_bounds_from_projects(projects)
    rates = sorted(projects["debt_rate"].unique().to_list())

    excerpt_rate = 0.09 if 0.09 in rates else rates[0]
    excerpt = projects.filter(pl.col("debt_rate") == excerpt_rate).group_by("technology").first()
    overall = aggregates.filter(
        (pl.col("level") == "overall") & (pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 250.0)
    )

    dropped = duplicate_register_rows(source)
    duplicate_note = (
        f" {dropped} exact duplicate register row(s) were collapsed to avoid double-counting capacity."
        if dropped
        else ""
    )
    blocks = [
        f"REPD extract: `{source.source_file}` ({source.register_rows:,} GB rows; "
        f"{projects['ref_id'].n_unique():,} screenable projects, {screenable_capacity_gw(projects):.2f} GW)."
        f"{duplicate_note}",
        "",
        (
            "Price base: 2024 real GBP (audited cost table `price_year = 2024`); required tariffs are "
            "CPI-indexed strikes (2.0% CPI) under nominal rates; model year "
            f"{int(ps.MODEL_YEAR)}; contract term 20 years; "
            f"{merchant_prices.describe(merchant_price_per_mwh, model_year=int(ps.MODEL_YEAR), lives=ps.economic_lives())}; "
            "DESNZ-basis insurance included; AR8 administrative strike "
            "prices as the hurdle. Debt-rate grid "
            f"{lower * 100:.2f}%-{upper * 100:.2f}%; Bank Rate = debt rate - {credit_spread * 100:.2f} pp "
            "(a stated assumption, not a market quote)."
        ),
        "",
        "**Cohort delta requirement by debt rate** (one homogeneous tariff per technology/bucket cohort; "
        "the requirement is `(i - threshold) x 10,000`, linear interpolation on the grid)",
        "",
        _table(
            summary,
            (
                "technology",
                "bucket",
                "debt_rate",
                "required_delta_bps",
                "delta_status",
                "clears_at_100_bps",
                "clears_at_250_bps",
                "maximum_offered_dose_status",
            ),
            (
                "Technology",
                "Bucket",
                "Debt rate",
                "Required δ (bps)",
                "Status",
                "δ=100 clears",
                "δ=250 clears",
                "Max offered dose",
            ),
        ),
        "",
        "**GW enabled per offered increment, overall (conditional on the debt rate)**",
        "",
        _table(
            aggregates.filter(pl.col("level") == "overall"),
            ("debt_rate", "increment", "gw_enabled", "gw_clearing_from", "gw_clearing_to", "gw_total_in_group"),
            ("Debt rate", "Increment (bps)", "GW enabled", "GW clearing at from", "GW clearing at to", "Group GW"),
        ),
        "",
        "**GW enabled per offered increment at δ = 0 -> 250, by technology and bucket**",
        "",
        _table(
            aggregates.filter(
                (pl.col("level") == "technology_bucket") & (pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 250.0)
            ),
            ("technology", "bucket", "debt_rate", "gw_enabled", "gw_total_in_group"),
            ("Technology", "Bucket", "Debt rate", "GW enabled (0->250)", "Cohort GW"),
        ),
        "",
        "**Project rows: one example per technology at the reference rate** (the full long table is the "
        "parquet / gzipped CSV; every row states that costs and tariffs are cohort-level, not project-specific)",
        "",
        _table(
            excerpt.sort("technology"),
            (
                "ref_id",
                "site_name",
                "technology",
                "status",
                "capacity_mw",
                "region",
                "debt_rate",
                "threshold_debt_rate",
                "required_delta_bps",
                "delta_status",
            ),
            (
                "REPD ref",
                "Site",
                "Technology",
                "Status",
                "MW",
                "Region",
                "Debt rate",
                "Threshold",
                "Required δ (bps)",
                "Status",
            ),
        ),
        "",
        (
            "**A single unconditional 'GW enabled by green rates' number does not exist.** The GW a dose "
            "enables is the difference between clearing sets at two debt rates, so it is zero while the "
            "whole pipeline already clears and zero again once the requirement exceeds the dose. The "
            "0 -> 250 column above is the conditional answer; the overall GW enabled at 0 -> 250 across "
            f"the grid ranges from {overall['gw_enabled'].min():.2f} GW to {overall['gw_enabled'].max():.2f} GW."
        ),
    ]
    return "\n".join(blocks)


def screenable_capacity_gw(projects: pl.DataFrame) -> float:
    """Total capacity of the distinct projects in the long table, in GW.

    The long table repeats each project once per debt rate, so a plain column sum would multiply the
    pipeline by the size of the grid. This takes each ``ref_id`` once.
    """
    unique = projects.select("ref_id", "capacity_mw").unique(subset=["ref_id"], maintain_order=True)
    return float(unique["capacity_mw"].sum()) / 1000.0


def grid_bounds_from_projects(projects: pl.DataFrame) -> tuple[float, float]:
    """The debt-rate bounds of a project table."""
    rates = projects["debt_rate"].unique().to_list()
    if not rates:
        raise DeltaRequirementError("the project table carries no debt rates")
    return float(min(rates)), float(max(rates))


def write_results(
    *,
    out_dir: Optional[Path] = None,
    extract: Optional[ps.RepdExtract] = None,
    grid: Optional[pl.DataFrame] = None,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    merchant_price_per_mwh: merchant_prices.MerchantInput = ps.MERCHANT_CASE,
) -> dict[str, Path]:
    """Write the R3 project, aggregate, cohort and provenance outputs.

    Args:
        out_dir: output directory; defaults to ``data/results/r3`` under this module.
        extract: REPD extract; loaded when omitted.
        grid: R2 screen frame; built when omitted. Passed in only to avoid re-pricing in tests. It must
            have been priced with ``merchant_price_per_mwh``; the metadata reads the prices from it.
        credit_spread: the stated spread.
        merchant_price_per_mwh: the post-contract merchant case or flat price (:mod:`merchant_prices`).

    Returns:
        The paths written, keyed by content.
    """
    source = extract if extract is not None else ps.load_screen_population()
    frame = (
        grid if grid is not None
        else ps.screen(ps.build_cohorts(source.projects), merchant_price_per_mwh=merchant_price_per_mwh)
    )
    projects = project_delta_table(grid=frame, extract=source, credit_spread=credit_spread)
    aggregates = gw_enabled_table(projects, credit_spread=credit_spread)
    summary = cohort_delta_summary(projects, credit_spread=credit_spread)
    report = markdown_report(
        projects=projects, aggregates=aggregates, summary=summary, extract=source, credit_spread=credit_spread,
        merchant_price_per_mwh=merchant_price_per_mwh,
    )
    merchant_by_technology = {
        str(row["technology"]): float(row["merchant_price_gbp_per_mwh"])
        for row in frame.select("technology", "merchant_price_gbp_per_mwh").unique().sort("technology").iter_rows(named=True)
    }

    destination = Path(out_dir) if out_dir is not None else Path(__file__).resolve().parent / RESULTS_RELATIVE_DIR
    destination.mkdir(parents=True, exist_ok=True)
    paths = {
        "project_table_parquet": destination / "r3_project_delta_requirements.parquet",
        "project_table_csv_gzip": destination / "r3_project_delta_requirements.csv.gz",
        "aggregate_table_csv": destination / "r3_gw_enabled_per_100bps.csv",
        "cohort_summary_csv": destination / "r3_cohort_delta_summary.csv",
        "report_markdown": destination / "r3_report.md",
        "metadata_json": destination / "r3_metadata.json",
    }
    # The long table repeats the project identity once per debt rate, so the plain CSV is ~34 MB. Parquet
    # is the primary machine-readable form; the gzipped CSV keeps it portable without bloating the repo.
    projects.write_parquet(paths["project_table_parquet"])
    # mtime=0 keeps the gzip byte stream reproducible across runs, so a diff shows data changes only.
    paths["project_table_csv_gzip"].write_bytes(
        gzip.compress(projects.write_csv().encode("utf-8"), mtime=0)
    )
    aggregates.write_csv(paths["aggregate_table_csv"])
    summary.write_csv(paths["cohort_summary_csv"])
    paths["report_markdown"].write_text(report + "\n", encoding="utf-8")
    meta = {
        "programme": "R3 delta requirements",
        "price_year": PRICE_YEAR,
        "model_year": int(ps.MODEL_YEAR),
        "debt_rate_grid": sorted(frame["debt_rate"].unique().to_list()),
        "offered_doses_bps": list(OFFERED_DOSES_BPS),
        "gw_increments_bps": [list(pair) for pair in GW_INCREMENTS_BPS],
        "credit_spread_pp": credit_spread,
        "contract_term_years": sorted(frame["contract_term_years"].unique().to_list()),
        "hurdle_round": sorted(frame["hurdle_round"].unique().to_list()),
        "merchant_case": (
            merchant_price_per_mwh if isinstance(merchant_price_per_mwh, str) else "flat"
        ),
        "merchant_price_gbp_per_mwh": merchant_by_technology,
        "merchant_basis": merchant_prices.describe(
            merchant_price_per_mwh, model_year=int(ps.MODEL_YEAR), lives=ps.economic_lives()
        ),
        "merchant_source": (
            "DESNZ Energy and emissions projections: 2024 to 2050 (3 February 2026), Annex M, wholesale "
            "electricity baseload price, real 2024 prices; capture ratio from the 2025 output-weighted LCCC IMRP "
            "(Elexon FUELHH WIND; Sheffield Solar PV_Live)"
        ),
        "engine": {
            "price_basis": "indexed",
            "cpi_inflation": 0.02,
            "post_term_operation": "close_when_unprofitable",
            "cfads_basis": "post_tax",
            "resculpt_capped_debt": True,
            "tax_loss_relief": True,
            "insurance": "DESNZ basis via PyPSA-GB public_ownership.yaml generator_costs.insurance",
            "correction": "audit 2026-12-09, findings D-C1, D-C2, D-M3 (insurance), D-M6, D-M7",
        },
        "population": {
            "floating_offshore": source.floating_evidence + "; unpriced",
            "superseded_revision_rows": source.superseded_revision_rows,
            "superseded_revision_mw": source.superseded_revision_mw,
            "terminated_contract_rows": source.terminated_contract_rows,
            "terminated_contract_class": ps.CONTRACT_TERMINATED,
        },
        "repd_source_file": str(source.source_file),
        "repd_register_rows": source.register_rows,
        "screenable_register_rows": sum(1 for project in source.projects if project.is_screenable),
        "duplicate_identical_rows_dropped": duplicate_register_rows(source),
        "screenable_projects": int(projects["ref_id"].n_unique()),
        "screenable_capacity_gw": round(screenable_capacity_gw(projects), 4),
        "project_table_rows": projects.height,
        "project_table_formats": ["parquet", "csv.gz"],
        "delta_semantics": (
            "debt-facility discount to the commercial debt rate, not a WACC pass-through; "
            "tariff(i, delta) = tariff(i - delta, 0)"
        ),
        "cost_scope": COST_SCOPE,
        "threshold_interpolation": (
            f"linear on the {min(frame['debt_rate'].to_list()) * 100:.2f}%-"
            f"{max(frame['debt_rate'].to_list()) * 100:.2f}% debt-rate grid; not a solved root"
        ),
        "cost_source": "audited technology_costs.csv via cost_basis.py (DESNZ EGC 2025 central 2030)",
        "hurdle_source": "AR8 Price and Pot Notice administrative strike prices, 2024 real GBP",
    }
    paths["metadata_json"].write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return paths


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "delta requirements")
    parser.add_argument("--round", default="AR8", help="administrative strike price round to screen against")
    parser.add_argument("--markdown", action="store_true", help="print the markdown report (default)")
    parser.add_argument("--write-results", action="store_true", help="write CSV/JSON/markdown under data/results/r3")
    parser.add_argument("--out-dir", default=None, help="override the results directory")
    parser.add_argument(
        "--merchant-case", choices=sorted(merchant_prices.CASES), default=ps.MERCHANT_CASE,
        help="post-contract merchant case (merchant_prices.py); 'zero' reproduces results before 2026-12-13",
    )
    args = parser.parse_args(argv)

    extract = ps.load_screen_population()
    grid = ps.screen(ps.build_cohorts(extract.projects), round_id=args.round, merchant_price_per_mwh=args.merchant_case)
    projects = project_delta_table(grid=grid, extract=extract)
    aggregates = gw_enabled_table(projects)
    summary = cohort_delta_summary(projects)

    if args.write_results:
        paths = write_results(
            out_dir=args.out_dir, extract=extract, grid=grid, merchant_price_per_mwh=args.merchant_case
        )
        for key, path in paths.items():
            print(f"{key}: {path}")
        return 0
    print(
        markdown_report(
            projects=projects, aggregates=aggregates, summary=summary, extract=extract,
            merchant_price_per_mwh=args.merchant_case,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
