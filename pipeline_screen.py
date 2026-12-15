"""R2: the pipeline bankability screen.

R1 swept a representative project per technology. R2 asks the question the campaign actually needs: **how
much of the real development pipeline can be financed at a given cost of money, and how much of it does a
Green Term Funding discount restore?**

Three inputs decide the answer, and each is read from an audited table rather than assumed:

* **Capacity and status** -- the DESNZ Renewable Energy Planning Database (REPD) quarterly extract, which
  registers every GB renewable scheme with its technology, capacity and development status.
* **Cost** -- the audited ``technology_costs.csv`` through :mod:`cost_basis`, so the screen and the
  structural model share one cost provenance chain.
* **The revenue the project can actually earn** -- the administrative strike price (ASP) from
  :mod:`admin_strikes`, normalised to 2024 real prices.

**Why the hurdle is an ASP and not a clearing price.** A project whose required revenue exceeds the ASP
cannot recover its costs at any price the auction may legally pay, so it does not bid: that is the AR5
mechanism, where the offshore cap was £44.00/MWh (2012 prices) and no offshore developer entered. A
clearing price is the opposite kind of object -- it is what competition produced among projects whose costs
were already low enough to bid -- so it cannot be used to count the projects that stayed out. Section 5 of
the R1.5 record makes the same distinction from the price side.

**What this screen cannot do.** The engine prices a representative project per (technology, contract term).
REPD supplies the capacity weight and the status, not project-specific cost dispersion, so every project in
a cohort shares one required tariff: within a cohort, the GW either clears or does not. That is stated
rather than smoothed over, and it is why the headline output is a *threshold* debt rate per cohort rather
than a smooth GW-versus-rate curve.

**Correction (2026-12-09 audit).** The engine now prices a CPI-indexed strike under nominal rates (D-C1),
closes a plant whose post-term merchant margin is negative instead of forcing losses (D-C2), sizes debt on
post-tax CFADS with capped debt re-sculpted over the tenor (D-M7), and the screen adds DESNZ's insurance
cost (D-M3). The population is corrected too (D-M6): floating offshore is identified explicitly and left
unpriced, REPD "Revised" records superseded by another record of the same scheme are dropped, and REPD
projects whose CfD the LCCC register records as Terminated are screened as uncontracted capacity in a
separate contract class. :func:`specification_band` publishes the threshold under the main alternative
specifications, because no single specification is robust (D-M3, D-M4).

**Merchant tail (2026-12-13).** After the contract term the plant sells into the wholesale market until the
end of its economic life. Every price function takes ``merchant_price_per_mwh`` as a flat GBP/MWh value or as
a case name from :mod:`merchant_prices`. A case is priced per technology over the plant's own post-contract
window: the DESNZ EEP 2024-2050 baseload price times the observed capture ratio. The default is
:data:`MERCHANT_CASE`, the EEP Reference case. ``"zero"`` reproduces every result published before
2026-12-13, which valued the post-contract years at nothing; it is kept as the conservative bound.

Usage::

    .venv/bin/python pipeline_screen.py --markdown
    .venv/bin/python pipeline_screen.py --backtest
    .venv/bin/python pipeline_screen.py --band
    .venv/bin/python pipeline_screen.py --write-results --merchant-case zero
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

import polars as pl

import admin_strikes
import cfd_inputs
import cost_basis
import merchant_prices
from cost_basis import CostBasisError
from merchant_prices import MerchantInput
from model import calculate_lcoe
from rate_sweep import (
    DEFAULT_CREDIT_SPREAD,
    SUPPORTED_TECHNOLOGIES,
    assumption_for,
    cost_of_debt_from_bank_rate,
)

#: The REPD extract, relative to a checkout root. It is a partitioned parquet tree in green-rates.
REPD_RELATIVE_PATH = Path("data") / "processed" / "repd_extract"

#: Environment variable naming the extract (a file or a partitioned directory) directly.
REPD_ENV_VAR = "GREEN_RATES_REPD_EXTRACT"

#: The commissioning year the screen prices. ``technology_costs.csv`` rows are DESNZ central 2030 costs,
#: so the screen is "a 2030 project at DESNZ's central 2030 costs, in 2024 real prices".
MODEL_YEAR = 2030

#: The post-contract merchant case every R-series function defaults to: DESNZ EEP 2024-2050 Reference
#: baseload times the observed 2025 capture ratio (:mod:`merchant_prices`). ``"zero"`` was the basis of every
#: result published before 2026-12-13.
MERCHANT_CASE = merchant_prices.CENTRAL_CASE


def economic_lives(cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None) -> dict[str, int]:
    """Economic life by technology from the audited cost table, for the merchant-tail window."""
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    return {technology: int(rows[technology].life_years) for technology in merchant_prices.TECHNOLOGY_PROFILE}

#: Borrowing-cost grid for the screen. The first points match R1 (4.5%-9.0%, a 2.0%-6.5% Bank Rate regime at
#: the stated spread) and include 7.00%, the reference regime (Bank Rate 4.50% plus the 2.50 pp spread); the
#: points from 10% upward are stress points that exist to locate a threshold the policy range cannot see,
#: not to describe a plausible regime. The 13%-16% points were added on 2026-12-09: on the corrected engine
#: the offshore threshold lies above the previous 12% edge. At those rates senior debt costs more than the
#: fixed cost of equity, which is not a coherent financing structure; see :func:`specification_band` for
#: the threshold with the cost of equity linked to rates (audit finding D-M4).
DEFAULT_DEBT_RATES = (0.045, 0.0525, 0.06, 0.0675, 0.07, 0.075, 0.0825, 0.09, 0.10, 0.11, 0.12, 0.13, 0.14, 0.15, 0.16)

#: Policy doses, matching R1.
DEFAULT_GREEN_DISCOUNTS_BPS = (0.0, 100.0, 200.0, 250.0)

#: The borrowing cost used as the reference column. It is the AR7-era regime -- Bank Rate 4.50% plus the
#: stated 2.50 pp spread -- not a live market quote, and it is labelled as such wherever it is reported.
REFERENCE_BANK_RATE = 0.0450

#: Countries in the REPD that fall inside Great Britain. Northern Ireland is in the all-island Single
#: Electricity Market and is not part of the GB CfD delivery area.
GB_COUNTRIES = ("england", "scotland", "wales")

#: REPD technology type -> the audited cost table's row. Only technologies the engine and the cost table
#: both price are screenable; everything else is reported as unpriced, with its reason.
TECHNOLOGY_ROWS: Mapping[str, str] = {
    "Wind Offshore": "Offshore wind",
    "Wind Onshore": "Onshore wind",
    "Solar Photovoltaics": "Solar PV",
}

#: Cost row -> the label the strike tables use.
STRIKE_LABELS: Mapping[str, str] = {
    "Offshore wind": "offshore",
    "Onshore wind": "onshore",
    "Solar PV": "solar",
}

#: Technologies with pipeline GW but no screenable cost/hurdle pair, and why. Recorded rather than dropped
#: silently, so the excluded capacity is visible in the audit.
UNPRICED_TECHNOLOGIES: Mapping[str, str] = {
    "Battery": "no CfD pot or administrative strike price; a battery is paid an arbitrage spread, not a "
               "strike, so a tariff hurdle would be the wrong object",
    "Pumped Storage Hydroelectricity": "the audited table carries no energy CAPEX for the storage rows, so a "
                                       "duration-specific cost cannot be built",
    "Liquid Air Energy Storage": "same missing energy CAPEX as the other storage rows",
    "Tidal Stream": "the cost table prices it but the engine has no tidal assumption class",
    "Floating offshore wind (registered as Wind Offshore)": "the REPD does not separate floating from fixed "
                                                            "offshore and the cost table has no floating row",
}

#: The label a floating scheme is re-registered under. REPD records every offshore scheme as "Wind Offshore";
#: a scheme is re-labelled floating only on explicit evidence (audit finding D-M6): its REPD site name says
#: "floating", or the campaign's LCCC contract crosswalk records its contract technology as
#: ``floating_offshore``. Neither the REPD nor any table in the provenance chain records the foundation type
#: of an uncontracted ScotWind or Celtic Sea lease whose name does not say so; those remain priced as
#: fixed-bottom and the record states it.
FLOATING_LABEL = "Floating offshore wind (registered as Wind Offshore)"

#: The LCCC contract crosswalk (PyPSA-GB), relative to a checkout root, and its environment override.
CROSSWALK_RELATIVE_PATH = Path("data") / "market" / "lccc" / "checked_cfd_contracts.csv"
CROSSWALK_ENV_VAR = "GREEN_RATES_CFD_CROSSWALK"

#: Contract classes for a REPD project. A project whose REPD round label is set but whose every identified
#: contract the LCCC register records as Terminated holds no CfD: it must bid again, so it is screened as
#: uncontracted capacity, reported in its own class (audit finding D-M6; e.g. Hornsea 4, 2.40 GW).
CONTRACT_LIVE = "contracted"
CONTRACT_NONE = "uncontracted"
CONTRACT_TERMINATED = "terminated_cfd"

#: Development status -> screen bucket. ``committed`` has passed financial close, so its financing is no
#: longer a counterfactual; ``consented`` has permission but no FID and is the population the screen is
#: about; ``planning`` is pre-consent and reported separately.
STATUS_BUCKETS: Mapping[str, str] = {
    "Under Construction": "committed",
    "Awaiting Construction": "consented",
    "Application Submitted": "planning",
    "Revised": "planning",
    "Appeal Lodged": "planning",
    "Operational": "delivered",
    "Decommissioned": "delivered",
    # Not a REPD status: assigned to a "Revised" record superseded by another record of the same scheme.
    "Superseded Revision": "superseded",
    "Application Refused": "withdrawn",
    "Application Withdrawn": "withdrawn",
    "Abandoned": "withdrawn",
    "Planning Permission Expired": "withdrawn",
    "Appeal Refused": "withdrawn",
    "Appeal Withdrawn": "withdrawn",
    "No Application Required": "withdrawn",
    "No Application Made": "withdrawn",
}

#: The buckets that make up the live pipeline, i.e. capacity that has not yet been financed.
PIPELINE_BUCKETS = ("consented", "planning")


class PipelineScreenError(CostBasisError):
    """The pipeline could not be read, or a cohort could not be priced."""


# --------------------------------------------------------------------------------------------------
# REPD ingestion
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RepdProject:
    """One REPD row, mapped onto the audited cost table where that is possible."""

    ref_id: int
    site_name: str
    technology_type: str
    cost_row: Optional[str]
    capacity_mw: float
    status: str
    bucket: str
    cfd_round: Optional[str]
    region: Optional[str]
    country: Optional[str]
    contract_status: str = ""
    register_technology_type: str = ""

    @property
    def is_contracted(self) -> bool:
        """Whether the scheme holds a live CfD, so its price is fixed rather than biddable.

        A REPD round label whose contract the LCCC register records as Terminated is not a live contract.
        """
        return bool(self.cfd_round) and self.contract_status != CONTRACT_TERMINATED

    @property
    def contract_class(self) -> str:
        """``contracted``, ``uncontracted`` or ``terminated_cfd``."""
        if self.contract_status == CONTRACT_TERMINATED:
            return CONTRACT_TERMINATED
        return CONTRACT_LIVE if self.is_contracted else CONTRACT_NONE

    @property
    def is_screenable(self) -> bool:
        """Whether the scheme is priced, live and uncontracted, i.e. inside the counterfactual."""
        return self.cost_row is not None and self.bucket in PIPELINE_BUCKETS and not self.is_contracted


@dataclass(frozen=True)
class RepdExtract:
    """A GB-filtered REPD extract, with the file it was read from."""

    projects: tuple[RepdProject, ...]
    source_file: Path
    register_rows: int
    zero_capacity_rows: int = 0
    floating_evidence: str = ""
    superseded_revision_rows: int = 0
    superseded_revision_mw: float = 0.0
    terminated_contract_rows: int = 0

    def filter(
        self,
        *,
        buckets: Optional[Iterable[str]] = None,
        technologies: Optional[Iterable[str]] = None,
        uncontracted_only: bool = False,
    ) -> tuple[RepdProject, ...]:
        """Select projects by bucket, cost row and contract status."""
        wanted_buckets = set(buckets) if buckets is not None else None
        wanted_tech = set(technologies) if technologies is not None else None
        return tuple(
            project
            for project in self.projects
            if (wanted_buckets is None or project.bucket in wanted_buckets)
            and (wanted_tech is None or project.cost_row in wanted_tech)
            and (not uncontracted_only or not project.is_contracted)
        )


def default_repd_path() -> Path:
    """The REPD extract, resolved against the environment override or the green-rates checkout."""
    explicit = os.environ.get(REPD_ENV_VAR)
    if explicit:
        return Path(explicit).expanduser()
    return Path.home() / "Git" / "green-rates" / REPD_RELATIVE_PATH


def _latest_partition(root: Path) -> Path:
    """The most recent dated parquet partition under ``root``, ordered by the ``date=`` segment.

    Lexicographic ordering is wrong across month boundaries (``month=10`` sorts before ``month=9``), so
    the partition date is parsed rather than compared as text.
    """
    dated: list[tuple[date, Path]] = []
    for path in root.rglob("*.parquet"):
        # The date lives either in a `date=` directory segment or in the file stem. Directory segments
        # precede the file, so the stem is checked first: the file name itself starts with `date=`.
        candidates = [path.stem] + list(path.parts[:-1])
        stamp = next(
            (part.split("=", 1)[1] for part in candidates if part.startswith("date=")),
            None,
        )
        if stamp is None:
            continue
        try:
            dated.append((date.fromisoformat(stamp), path))
        except ValueError:
            continue
    if not dated:
        raise PipelineScreenError(f"no dated parquet partition under {root}")
    return max(dated, key=lambda pair: pair[0])[1]


def floating_ref_ids_from_crosswalk(path: Optional[Path] = None) -> Optional[frozenset[int]]:
    """REPD ``ref_id`` values whose contract the LCCC crosswalk records as ``floating_offshore``.

    Returns ``None`` when the crosswalk cannot be found, so the caller can record that only name evidence
    was used rather than silently treating the set as empty.
    """
    import csv

    explicit = os.environ.get(CROSSWALK_ENV_VAR)
    try:
        table = Path(path) if path is not None else (
            Path(explicit).expanduser() if explicit else cost_basis.find_in_checkouts(CROSSWALK_RELATIVE_PATH)
        )
    except CostBasisError:
        return None
    if not table.is_file():
        return None
    found: set[int] = set()
    with table.open(newline="", encoding="utf-8") as handle:
        for record in csv.DictReader(handle):
            if (record.get("cfd_technology") or "").strip() == "floating_offshore":
                try:
                    found.add(int(float(record["repd_ref_id"])))
                except (KeyError, TypeError, ValueError):
                    continue
    return frozenset(found)


def _name_key(name: Optional[str]) -> str:
    """Case- and punctuation-insensitive site-name key used to find a superseded REPD revision."""
    import re

    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())).strip()


def _superseded_revisions(frame: pl.DataFrame) -> set[int]:
    """REPD "Revised" rows superseded by another record of the same scheme (audit finding D-M6).

    REPD keeps a "Revised" record when an application is revised, and the revised scheme then appears
    under its own record. A Revised row is treated as superseded when another record has the same
    technology, the same site-name key and the same county: either a record with any other status, or a
    later (higher ``ref_id``) Revised record. Name alone is not enough, because common farm names recur
    across counties.
    """
    keyed = frame.select(
        pl.col("ref_id").cast(pl.Int64),
        pl.col("technology_type").fill_null("").str.strip_chars(),
        pl.col("site_name").map_elements(_name_key, return_dtype=pl.Utf8).alias("name_key"),
        pl.col("county").fill_null("").str.strip_chars().str.to_lowercase().alias("county_key"),
        pl.col("development_status_short").fill_null("").str.strip_chars().alias("status"),
    ).filter(pl.col("name_key") != "")
    revised = keyed.filter(pl.col("status") == "Revised")
    if revised.is_empty():
        return set()
    joined = revised.join(
        keyed.rename({"ref_id": "other_ref_id", "status": "other_status"}),
        on=["technology_type", "name_key", "county_key"],
        how="inner",
    ).filter(pl.col("other_ref_id") != pl.col("ref_id"))
    superseding = joined.filter(
        (pl.col("other_status") != "Revised") | (pl.col("other_ref_id") > pl.col("ref_id"))
    )
    return set(int(value) for value in superseding["ref_id"].unique().to_list())


def load_repd(
    path: Optional[Path] = None, *, floating_ref_ids: Optional[Iterable[int]] = None
) -> RepdExtract:
    """Read the REPD extract and classify every GB row.

    Floating offshore schemes are identified explicitly (site name, or the LCCC crosswalk's contract
    technology) and left unpriced; REPD "Revised" rows superseded by another record of the same scheme are
    moved to the ``superseded`` bucket (audit finding D-M6).

    Args:
        path: the extract (file or partitioned directory); the green-rates checkout when omitted.
        floating_ref_ids: REPD ids known to be floating; read from the crosswalk when omitted.

    Raises:
        PipelineScreenError: if the extract is missing, lacks the columns the classification needs, or
            records a GB capacity that is not a positive number.
    """
    source = Path(path) if path is not None else default_repd_path()
    if source.is_dir():
        source = _latest_partition(source)
    if not source.is_file():
        raise PipelineScreenError(f"REPD extract not found at {source}")

    required = (
        "ref_id",
        "site_name",
        "technology_type",
        "installed_capacity_mw",
        "development_status_short",
        "cfd_allocation_round",
        "region",
        "country",
    )
    frame = pl.read_parquet(source)
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise PipelineScreenError(f"{source} is missing columns {missing}")

    frame = frame.filter(
        pl.col("country").is_not_null()
        & pl.col("country").str.strip_chars().str.to_lowercase().is_in(list(GB_COUNTRIES))
    )
    if "county" not in frame.columns:
        frame = frame.with_columns(pl.lit(None, dtype=pl.Utf8).alias("county"))
    superseded = _superseded_revisions(frame)
    if floating_ref_ids is None:
        crosswalk_ids = floating_ref_ids_from_crosswalk()
        floating_evidence = (
            "REPD site name or LCCC crosswalk contract technology"
            if crosswalk_ids is not None
            else "REPD site name only (LCCC crosswalk not found)"
        )
        floating_ids = crosswalk_ids or frozenset()
    else:
        floating_ids = frozenset(int(value) for value in floating_ref_ids)
        floating_evidence = "REPD site name or caller-supplied ids"
    register_rows = frame.height
    # A handful of registered schemes carry no capacity. They are counted and skipped rather than
    # assigned a default, because a zero-capacity project has no bankability question to answer.
    priced = frame.filter(pl.col("installed_capacity_mw").is_not_null() & (pl.col("installed_capacity_mw") > 0))
    zero_capacity_rows = register_rows - priced.height
    projects: list[RepdProject] = []
    superseded_rows = 0
    superseded_mw = 0.0
    for row in priced.iter_rows(named=True):
        capacity = float(row["installed_capacity_mw"])
        register_technology = (row["technology_type"] or "").strip()
        technology_type = register_technology
        ref_id = int(row["ref_id"])
        site_name = (row["site_name"] or "").strip()
        if register_technology == "Wind Offshore" and (
            "floating" in site_name.lower() or ref_id in floating_ids
        ):
            technology_type = FLOATING_LABEL
        status = (row["development_status_short"] or "").strip()
        if status == "Revised" and ref_id in superseded:
            status = "Superseded Revision"
            superseded_rows += 1
            superseded_mw += capacity
        cfd_round = (row["cfd_allocation_round"] or "").strip() or None
        projects.append(
            RepdProject(
                ref_id=ref_id,
                site_name=site_name,
                technology_type=technology_type,
                cost_row=TECHNOLOGY_ROWS.get(technology_type),
                capacity_mw=float(capacity),
                status=status,
                bucket=STATUS_BUCKETS.get(status, "other"),
                cfd_round=cfd_round,
                region=(row["region"] or "").strip() or None,
                country=(row["country"] or "").strip() or None,
                register_technology_type=register_technology,
            )
        )
    if not projects:
        raise PipelineScreenError(f"{source} contains no GB rows")
    return RepdExtract(
        projects=tuple(projects),
        source_file=source,
        register_rows=register_rows,
        zero_capacity_rows=zero_capacity_rows,
        floating_evidence=floating_evidence,
        superseded_revision_rows=superseded_rows,
        superseded_revision_mw=round(superseded_mw, 3),
    )


def apply_contract_status(extract: RepdExtract, terminated_ref_ids: Iterable[int]) -> RepdExtract:
    """Mark projects whose every identified CfD the LCCC register records as Terminated.

    Such a project holds no contract: it must bid again, so the screen treats it as uncontracted capacity in
    its own contract class rather than dropping it from both R2 and R2.5 (audit finding D-M6).
    """
    from dataclasses import replace

    terminated = {int(value) for value in terminated_ref_ids}
    projects = tuple(
        replace(project, contract_status=CONTRACT_TERMINATED)
        if project.ref_id in terminated and project.cfd_round
        else project
        for project in extract.projects
    )
    rows = sum(1 for project in projects if project.contract_status == CONTRACT_TERMINATED)
    return replace(extract, projects=projects, terminated_contract_rows=rows)


def terminated_contract_ref_ids(extract: RepdExtract) -> frozenset[int]:
    """REPD ids whose every identified contract the LCCC register records as Terminated.

    Identification is :mod:`contracted_cohorts`' (crosswalk, then unambiguous name match against the LCCC
    register and the contract table), so R2 and R2.5 agree on which contracts are dead.
    """
    import contracted_cohorts

    assessments = contracted_cohorts.assess_population(extract)
    return frozenset(
        assessment.project.ref_id
        for assessment in assessments
        if assessment.quality == contracted_cohorts.TERMINATED
    )


def load_screen_population(path: Optional[Path] = None) -> RepdExtract:
    """The REPD extract with floating, superseded-revision and terminated-contract classes applied."""
    extract = load_repd(path)
    return apply_contract_status(extract, terminated_contract_ref_ids(extract))


# --------------------------------------------------------------------------------------------------
# Cohorts and pricing
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Cohort:
    """A set of projects that share a technology, a bucket and therefore one required tariff."""

    cost_row: str
    bucket: str
    capacity_mw: float
    projects: int

    @property
    def technology(self) -> str:
        """The strike-table label for the cohort's cost row."""
        return STRIKE_LABELS[self.cost_row]


def build_cohorts(projects: Iterable[RepdProject], buckets: Sequence[str] = PIPELINE_BUCKETS) -> list[Cohort]:
    """Aggregate screenable projects into capacity-weighted cohorts.

    Contracted schemes are excluded by construction: their price is fixed by the round they won, so they
    cannot be re-priced by an incoming auction, and this screen has no observation of the cost basis they
    bid on. They are reported separately by :func:`contracted_capacity` instead.
    """
    wanted = set(buckets)
    totals: dict[tuple[str, str], list[float]] = {}
    for project in projects:
        if project.cost_row is None or project.bucket not in wanted or project.is_contracted:
            continue
        key = (project.cost_row, project.bucket)
        entry = totals.setdefault(key, [0.0, 0.0])
        entry[0] += project.capacity_mw
        entry[1] += 1
    return [
        Cohort(cost_row=row, bucket=bucket, capacity_mw=round(mw, 1), projects=int(count))
        for (row, bucket), (mw, count) in sorted(totals.items(), key=lambda item: (item[0][1], -item[1][0]))
    ]


@dataclass(frozen=True)
class PricedCohort:
    """A cohort's assumption set, with the inputs' provenance retained."""

    cohort: Cohort
    assumptions: object
    cost_row: cost_basis.CostRow
    inputs: cfd_inputs.CfdInputs

    @property
    def term_years(self) -> int:
        """The contract term the cohort is priced on."""
        return int(self.inputs.term_years)


def price_cohort(
    cohort: Cohort,
    *,
    model_year: int = MODEL_YEAR,
    term_years: Optional[int] = None,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    include_insurance: bool = True,
    engine_overrides: Optional[Mapping[str, object]] = None,
) -> PricedCohort:
    """Apply the audited cost row, the DESNZ load factor, use-of-system charge and insurance, and the term.

    Args:
        cohort: the cohort to price.
        model_year: the commissioning year whose strike-input row applies.
        term_years: override the term in the strike-input table. Used only for the AR5 back-test, whose
            contracts ran 15 years rather than the 20 years that apply from AR7.
        merchant_price_per_mwh: post-contract merchant price, either a flat GBP/MWh value (t=0 prices) or a
            case name from :data:`merchant_prices.CASES`, which is priced for this technology over its own
            window from ``model_year + term`` to the end of its economic life. Zero (or ``"zero"``) means no
            merchant revenue; under the engine's default ``post_term_operation`` the plant then closes at
            the end of the term rather than running at a loss (audit finding D-C2).
        cost_rows: pre-loaded audited cost table.
        input_table: pre-loaded strike-input table.
        include_insurance: add DESNZ-basis operational insurance from :func:`cost_basis.insurance_for`
            (audit finding D-M3). False reproduces the pre-2026-12-09 cost basis.
        engine_overrides: assumption fields to override after pricing, e.g.
            ``schema.LEGACY_ENGINE_SETTINGS`` to reproduce a pre-audit figure, or a sensitivity setting.

    Raises:
        PipelineScreenError: if the technology has no assumption class, audited cost row or strike input.
    """
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    if cohort.cost_row not in SUPPORTED_TECHNOLOGIES:
        raise PipelineScreenError(f"no assumption class for {cohort.cost_row!r}")
    try:
        applied = assumption_for(cohort.cost_row, rows)
        strike_inputs = cfd_inputs.apply_cfd_inputs(
            applied.assumptions, technology=cohort.cost_row, from_build_year=model_year, table=table
        )
    except cost_basis.CostBasisError as exc:
        raise PipelineScreenError(f"cannot price {cohort.cost_row!r}: {exc}") from exc

    term = int(term_years if term_years is not None else strike_inputs.inputs.term_years)
    try:
        merchant = merchant_prices.resolve(
            merchant_price_per_mwh,
            technology=cohort.cost_row,
            model_year=model_year,
            term_years=term,
            life_years=int(strike_inputs.assumptions.project_lifetime_years),
        )
    except merchant_prices.MerchantPriceError as exc:
        raise PipelineScreenError(f"cannot price the merchant tail for {cohort.cost_row!r}: {exc}") from exc
    update: dict = {"merchant_price_per_mwh": merchant, "revenue_horizon_years": term}
    if include_insurance:
        try:
            insurance = cost_basis.insurance_for(cohort.cost_row, applied.capex_per_kw_total)
        except cost_basis.CostBasisError as exc:
            raise PipelineScreenError(f"cannot price insurance for {cohort.cost_row!r}: {exc}") from exc
        update["insurance_per_kw_year"] = insurance.gbp_per_kw_year
    if engine_overrides:
        update.update(dict(engine_overrides))
    assumptions = strike_inputs.assumptions.model_copy(update=update)
    return PricedCohort(
        cohort=cohort, assumptions=assumptions, cost_row=applied.row, inputs=strike_inputs.inputs
    )


def hurdle_for(
    cohort: Cohort,
    round_id: str = "AR8",
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
) -> admin_strikes.AdminStrike:
    """The administrative strike price that caps what ``cohort`` can be paid, in 2024 prices."""
    table = strikes if strikes is not None else admin_strikes.load_admin_strikes()
    try:
        return table[(round_id, cohort.technology)]
    except KeyError:
        raise PipelineScreenError(
            f"{round_id} publishes no administrative strike price for {cohort.cost_row!r}"
        ) from None


# --------------------------------------------------------------------------------------------------
# The screen
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Threshold:
    """The debt rate at which a cohort's required tariff reaches its hurdle.

    The value is **interpolated on the sweep grid**, not solved exactly. The required tariff is monotone
    and near-linear in the debt rate, so linear interpolation between two adjacent grid points is accurate
    to a few basis points; the interpolation is stated wherever the figure is reported so that no one reads
    it as model precision it does not have.
    """

    debt_rate: float
    lower: float
    upper: float
    interior: bool

    def describe(self) -> str:
        """A short label that is honest about a grid edge."""
        if self.interior:
            return f"{self.debt_rate * 100:.2f}%"
        return f"{'above' if self.debt_rate == self.upper else 'below'} {self.debt_rate * 100:.1f}%"

    def bank_rate(self, credit_spread: float = DEFAULT_CREDIT_SPREAD) -> float:
        """The Bank Rate implied by the threshold at the stated credit spread."""
        return self.debt_rate - credit_spread


def crossing_from_grid(
    frame: pl.DataFrame,
    *,
    hurdle: float,
    technology: str,
    bucket: str,
    discount_bps: float = 0.0,
) -> Threshold:
    """Interpolate the debt rate at which the required tariff crosses ``hurdle``.

    Args:
        frame: the output of :func:`screen`, or any frame with ``technology``, ``bucket``,
            ``green_discount_bps``, ``debt_rate`` and ``required_tariff_gbp_per_mwh``.
        hurdle: the price the cohort must clear, in GBP/MWh.
        technology: the audited cost row.
        bucket: the REPD status bucket.
        discount_bps: the green discount column to read.

    Raises:
        PipelineScreenError: if the selection is empty or holds fewer than two debt rates.
    """
    selection = (
        frame.filter(
            (pl.col("technology") == technology)
            & (pl.col("bucket") == bucket)
            & (pl.col("green_discount_bps") == float(discount_bps))
        )
        .sort("debt_rate")
        .select("debt_rate", "required_tariff_gbp_per_mwh")
    )
    if selection.height < 2:
        raise PipelineScreenError(
            f"cannot interpolate a threshold for {technology}/{bucket} at δ={discount_bps}: "
            f"{selection.height} grid point(s)"
        )
    rates = selection["debt_rate"].to_list()
    tariffs = selection["required_tariff_gbp_per_mwh"].to_list()
    lower, upper = float(min(rates)), float(max(rates))

    if tariffs[0] > hurdle:
        return Threshold(debt_rate=lower, lower=lower, upper=upper, interior=False)
    if tariffs[-1] <= hurdle:
        return Threshold(debt_rate=upper, lower=lower, upper=upper, interior=False)

    # The last rate that clears and the first that does not bracket the crossing.
    last_clearing = max(
        index for index, tariff in enumerate(tariffs) if tariff <= hurdle
    )
    previous_rate, previous_tariff = float(rates[last_clearing]), float(tariffs[last_clearing])
    current_rate, current_tariff = float(rates[last_clearing + 1]), float(tariffs[last_clearing + 1])
    span = previous_tariff - current_tariff
    share = (previous_tariff - hurdle) / span
    return Threshold(
        debt_rate=previous_rate + share * (current_rate - previous_rate),
        lower=lower,
        upper=upper,
        interior=True,
    )


def screen(
    cohorts: Sequence[Cohort],
    *,
    round_id: str = "AR8",
    debt_rates: Sequence[float] = DEFAULT_DEBT_RATES,
    green_discounts_bps: Sequence[float] = DEFAULT_GREEN_DISCOUNTS_BPS,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    model_year: int = MODEL_YEAR,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
    include_insurance: bool = True,
    engine_overrides: Optional[Mapping[str, object]] = None,
) -> pl.DataFrame:
    """Price every cohort across the borrowing-cost and green-discount grid against its hurdle.

    ``include_insurance`` and ``engine_overrides`` pass through to :func:`price_cohort`;
    ``engine_overrides=schema.LEGACY_ENGINE_SETTINGS, include_insurance=False`` reproduces the grid published
    before the 2026-12-09 audit.

    Returns:
        One row per (cohort, debt rate, discount): the required tariff, the hurdle, the headroom as a
        percentage of the hurdle, and whether the cohort clears.
    """
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    strike_table = strikes if strikes is not None else admin_strikes.load_admin_strikes()

    records = []
    for cohort in cohorts:
        priced = price_cohort(
            cohort,
            model_year=model_year,
            merchant_price_per_mwh=merchant_price_per_mwh,
            cost_rows=rows,
            input_table=table,
            include_insurance=include_insurance,
            engine_overrides=engine_overrides,
        )
        hurdle = hurdle_for(cohort, round_id=round_id, strikes=strike_table)
        for discount in green_discounts_bps:
            # Chains the tariff guess along the debt-rate axis: each solve starts near the previous
            # answer, which keeps the fast path fast and avoids the ill-conditioned region entirely.
            guess = 40.0
            for debt_rate in debt_rates:
                assumptions = priced.assumptions.model_copy(
                    update={"cost_of_debt": float(debt_rate), "green_discount_bps": float(discount)}
                )
                tariff = calculate_lcoe(assumptions, LCOE_guess=guess)
                guess = tariff
                records.append(
                    {
                        "technology": cohort.cost_row,
                        "bucket": cohort.bucket,
                        "projects": cohort.projects,
                        "capacity_mw": cohort.capacity_mw,
                        "contract_term_years": priced.term_years,
                        "merchant_price_gbp_per_mwh": round(float(priced.assumptions.merchant_price_per_mwh), 2),
                        "capex_gbp_per_kw": round(priced.cost_row.capex_power_gbp_per_kw, 2),
                        "debt_rate": float(debt_rate),
                        "bank_rate": round(debt_rate - credit_spread, 6),
                        "green_discount_bps": float(discount),
                        "required_tariff_gbp_per_mwh": round(tariff, 2),
                        "hurdle_gbp_per_mwh": round(hurdle.asp_2024, 2),
                        "headroom_pct": round((hurdle.asp_2024 - tariff) / hurdle.asp_2024 * 100.0, 1),
                        "clears": bool(tariff <= hurdle.asp_2024),
                        "hurdle_round": round_id,
                        "hurdle_source": f"{hurdle.source} -- {hurdle.source_page}",
                        "cost_source": priced.cost_row.source,
                    }
                )
    return pl.DataFrame(records)


def threshold_table(
    grid: pl.DataFrame,
    *,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    reference_debt_rate: Optional[float] = None,
    discounts: Sequence[float] = (0.0, 250.0),
) -> pl.DataFrame:
    """The threshold debt rate per cohort, with and without the green discount, and the GW it governs.

    Derived entirely from the :func:`screen` frame, so a published threshold cannot disagree with the
    tariff grid it was read from.

    Args:
        grid: the output of :func:`screen`.
        credit_spread: the spread used to express a debt rate as a Bank Rate.
        reference_debt_rate: the borrowing cost at which headroom is reported. Defaults to the AR7-era
            regime of Bank Rate 4.50% plus the stated spread.
        discounts: the policy doses to report, in basis points. Two are expected.

    Raises:
        PipelineScreenError: if ``discounts`` does not hold exactly two doses.
    """
    if len(discounts) != 2:
        raise PipelineScreenError(f"threshold_table expects two discount doses, got {discounts}")
    without_bps, with_bps = (float(discounts[0]), float(discounts[1]))
    reference = (
        reference_debt_rate
        if reference_debt_rate is not None
        else cost_of_debt_from_bank_rate(REFERENCE_BANK_RATE, credit_spread)
    )

    keys = (
        grid.select("technology", "bucket")
        .unique(maintain_order=True)
        .iter_rows(named=True)
    )
    records = []
    for key in keys:
        technology, bucket = key["technology"], key["bucket"]
        cohort_rows = grid.filter((pl.col("technology") == technology) & (pl.col("bucket") == bucket))
        hurdle = float(cohort_rows["hurdle_gbp_per_mwh"][0])
        representative = cohort_rows.sort("debt_rate")
        nearest = min(representative["debt_rate"].to_list(), key=lambda rate: abs(rate - reference))
        at_reference = representative.filter(pl.col("debt_rate") == nearest).filter(
            pl.col("green_discount_bps") == without_bps
        )
        reference_tariff = float(at_reference["required_tariff_gbp_per_mwh"][0])
        headroom = hurdle - reference_tariff

        without = crossing_from_grid(
            grid, hurdle=hurdle, technology=technology, bucket=bucket, discount_bps=without_bps
        )
        with_discount = crossing_from_grid(
            grid, hurdle=hurdle, technology=technology, bucket=bucket, discount_bps=with_bps
        )
        records.append(
            {
                "technology": technology,
                "bucket": bucket,
                "projects": int(cohort_rows["projects"][0]),
                "capacity_mw": float(cohort_rows["capacity_mw"][0]),
                "contract_term_years": int(cohort_rows["contract_term_years"][0]),
                "hurdle_gbp_per_mwh": round(hurdle, 2),
                "reference_debt_rate": round(float(nearest), 4),
                "reference_bank_rate": round(float(nearest) - credit_spread, 4),
                "headroom_at_reference_gbp_per_mwh": round(headroom, 2),
                "headroom_at_reference_pct": round(headroom / hurdle * 100.0, 1),
                "threshold_debt_rate_no_discount": round(without.debt_rate, 5),
                "threshold_no_discount_label": without.describe(),
                "threshold_bank_rate_no_discount": round(without.bank_rate(credit_spread), 5),
                "threshold_debt_rate_delta": round(with_discount.debt_rate, 5),
                "threshold_delta_label": with_discount.describe(),
                "threshold_bank_rate_delta": round(with_discount.bank_rate(credit_spread), 5),
                "threshold_shift_bps": (
                    None
                    if not (without.interior and with_discount.interior)
                    else round((with_discount.debt_rate - without.debt_rate) * 10_000.0, 0)
                ),
            }
        )
    return pl.DataFrame(records)


def gw_by_bucket(
    projects: Iterable[RepdProject], *, technologies: Optional[Iterable[str]] = None
) -> pl.DataFrame:
    """Capacity in GW by technology, bucket and contract status -- the audit frame for the screen."""
    wanted = set(technologies) if technologies is not None else set(TECHNOLOGY_ROWS.values())
    totals: dict[tuple[str, str, str], list[float]] = {}
    for project in projects:
        if project.cost_row is None or project.cost_row not in wanted:
            continue
        contract = project.contract_class
        entry = totals.setdefault((project.cost_row, project.bucket, contract), [0.0, 0.0])
        entry[0] += project.capacity_mw
        entry[1] += 1
    return pl.DataFrame(
        [
            {
                "technology": technology,
                "bucket": bucket,
                "contract": contract,
                "projects": int(count),
                "capacity_gw": round(mw / 1000.0, 2),
            }
            for (technology, bucket, contract), (mw, count) in sorted(totals.items())
        ]
    )


def unpriced_capacity(extract: RepdExtract, buckets: Sequence[str] = PIPELINE_BUCKETS) -> pl.DataFrame:
    """The pipeline capacity the screen cannot price, by technology and reason."""
    wanted = set(buckets)
    totals: dict[str, float] = {}
    for project in extract.projects:
        if project.cost_row is not None or project.bucket not in wanted:
            continue
        totals[project.technology_type] = totals.get(project.technology_type, 0.0) + project.capacity_mw
    return pl.DataFrame(
        [
            {
                "technology": technology,
                "capacity_gw": round(mw / 1000.0, 2),
                "reason": UNPRICED_TECHNOLOGIES.get(technology, "no audited cost row"),
            }
            for technology, mw in sorted(totals.items(), key=lambda item: -item[1])
        ]
    )


def merchant_tail_sensitivity(
    cohorts: Sequence[Cohort],
    *,
    debt_rate: float,
    round_id: str = "AR8",
    merchant_prices: Sequence[MerchantInput] = ("zero", 30.0, 40.0, 50.0, "eep_low", "eep_reference"),
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
) -> pl.DataFrame:
    """How the merchant-tail assumption moves the required tariff at one debt rate.

    ``merchant_prices`` mixes flat GBP/MWh values and :mod:`merchant_prices` case names; each row reports
    the case label and the GBP/MWh the engine was given.
    """
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    strike_table = strikes if strikes is not None else admin_strikes.load_admin_strikes()
    records = []
    for cohort in cohorts:
        hurdle = hurdle_for(cohort, round_id=round_id, strikes=strike_table)
        for price in merchant_prices:
            priced = price_cohort(
                cohort, merchant_price_per_mwh=price, cost_rows=rows, input_table=table
            )
            tariff = calculate_lcoe(
                priced.assumptions.model_copy(update={"cost_of_debt": float(debt_rate)})
            )
            records.append(
                {
                    "technology": cohort.cost_row,
                    "bucket": cohort.bucket,
                    "debt_rate": float(debt_rate),
                    "merchant_case": price if isinstance(price, str) else "flat",
                    "merchant_price_gbp_per_mwh": round(float(priced.assumptions.merchant_price_per_mwh), 2),
                    "required_tariff_gbp_per_mwh": round(tariff, 2),
                    "hurdle_gbp_per_mwh": round(hurdle.asp_2024, 2),
                    "headroom_pct": round((hurdle.asp_2024 - tariff) / hurdle.asp_2024 * 100.0, 1),
                }
            )
    return pl.DataFrame(records)


# --------------------------------------------------------------------------------------------------
# Solved thresholds and the specification band (audit 2026-12-09, D-M3/D-M4)
# --------------------------------------------------------------------------------------------------

#: Commercial debt rate at which the engine's fixed cost of equity is taken to be calibrated, used only by the
#: equity-linked band row. It is the screen's reference regime (Bank Rate 4.50% plus the 2.50 pp spread), a
#: stated assumption rather than a market estimate.
EQUITY_REFERENCE_DEBT_RATE = 0.07

#: Capex uplift standing in for the construction period and interest during construction, which the engine
#: does not model (all capex at financial close). 10% is the audit's proxy (finding D-M3), not a sourced
#: construction schedule; DESNZ Annex A's construction profiles are the source a proper schedule would use.
CONSTRUCTION_CAPEX_PROXY = 0.10


def solve_threshold(
    priced: "PricedCohort",
    hurdle: float,
    *,
    green_discount_bps: float = 0.0,
    upper: float = 0.40,
    overrides: Optional[Mapping[str, object]] = None,
) -> Optional[float]:
    """The commercial debt rate at which the required tariff equals ``hurdle``, solved rather than read
    off the grid. ``None`` when the cohort clears even at ``upper``; 0.0 when it fails at a near-zero rate.
    """
    from scipy.optimize import brentq

    base = priced.assumptions.model_copy(update=dict(overrides or {}))

    def gap(rate: float) -> float:
        assumptions = base.model_copy(update={"cost_of_debt": float(rate), "green_discount_bps": float(green_discount_bps)})
        return calculate_lcoe(assumptions) - float(hurdle)

    floor = float(green_discount_bps) / 10_000.0 + 0.0002
    if gap(floor) > 0.0:
        return 0.0
    if gap(upper) <= 0.0:
        return None
    return float(brentq(gap, floor, upper, xtol=1e-6))


def band_specifications() -> list[tuple[str, str, Mapping[str, object], bool, float, Mapping[str, object]]]:
    """The specifications :func:`specification_band` reports: (key, label, engine overrides, insurance,
    capex uplift, green-facility overrides)."""
    from schema import LEGACY_ENGINE_SETTINGS

    corrected: Mapping[str, object] = {}
    return [
        ("legacy", "Pre-audit engine (as published in R2/R3; no merchant tail)", dict(LEGACY_ENGINE_SETTINGS), False, 0.0, {}),
        ("indexed_only", "D-C1 only: CPI-indexed strike under nominal rates", {**LEGACY_ENGINE_SETTINGS, "price_basis": "indexed", "solve_on": "equity_npv"}, False, 0.0, {}),
        ("indexed_closure", "D-C1 + D-C2: plus closure when the merchant margin is negative", {**LEGACY_ENGINE_SETTINGS, "price_basis": "indexed", "post_term_operation": "close_when_unprofitable", "solve_on": "equity_npv"}, False, 0.0, {}),
        ("corrected_engine", "Corrected engine (D-C1, D-C2, D-M7, tax-loss relief), no insurance", corrected, False, 0.0, {}),
        ("central", "Central: corrected engine plus DESNZ-basis insurance (D-M3)", corrected, True, 0.0, {}),
        ("equity_linked", "Central, cost of equity moving 1:1 with the debt rate from 7.00% (D-M4)", {"cost_of_equity_rate_beta": 1.0, "cost_of_equity_reference_debt_rate": EQUITY_REFERENCE_DEBT_RATE}, True, 0.0, {}),
        ("capex_plus_10", "Central, capex +10% (construction period / IDC proxy, D-M3)", corrected, True, CONSTRUCTION_CAPEX_PROXY, {}),
        ("equity_linked_capex_plus_10", "Central, equity linked and capex +10%", {"cost_of_equity_rate_beta": 1.0, "cost_of_equity_reference_debt_rate": EQUITY_REFERENCE_DEBT_RATE}, True, CONSTRUCTION_CAPEX_PROXY, {}),
        ("gearing_cap_075", "Central, gearing cap 0.75 (D-M7)", {"max_debt_pct": 0.75}, True, 0.0, {}),
        ("allowances_special_rate", "Central, UK capital allowances at the 6% special rate (D-M3)", {"tax_depreciation": "reducing_balance", "capital_allowance_rate": 0.06}, True, 0.0, {}),
        # Main pool: 14% from 1 April 2026 (CAA 2001 s.56(1) as substituted by Finance Act 2026 s.28).
        ("allowances_main_rate", "Central, UK capital allowances at the 14% main rate (D-M3)", {"tax_depreciation": "reducing_balance", "capital_allowance_rate": 0.14}, True, 0.0, {}),
    ]


def specification_band(
    *,
    round_id: str = "AR8",
    technologies: Sequence[str] = ("Offshore wind", "Onshore wind", "Solar PV"),
    reference_debt_rate: Optional[float] = None,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
) -> pl.DataFrame:
    """The threshold debt rate, and the required tariff at the reference rate, under each specification.

    No single specification is robust (audit findings D-M3 and D-M4), so the record publishes this band
    instead of one threshold. Each row also reports the tariff saving of 250 bps at the reference rate under
    three facility designs: permanent and fully passed through (the campaign's assumption), four years
    only (the TFS/TFSME term), and 50% pass-through.
    """
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    strike_table = strikes if strikes is not None else admin_strikes.load_admin_strikes()
    reference = (
        reference_debt_rate if reference_debt_rate is not None else cost_of_debt_from_bank_rate(REFERENCE_BANK_RATE)
    )
    records = []
    for technology in technologies:
        cohort = Cohort(cost_row=technology, bucket="band", capacity_mw=0.0, projects=0)
        hurdle = hurdle_for(cohort, round_id=round_id, strikes=strike_table).asp_2024
        for key, label, overrides, insurance, uplift, _facility in band_specifications():
            # The legacy row reproduces the published pre-audit figure, which valued the post-contract years
            # at nothing, so it keeps a zero merchant tail whatever case the band is run on.
            priced = price_cohort(
                cohort, merchant_price_per_mwh="zero" if key == "legacy" else merchant_price_per_mwh,
                cost_rows=rows, input_table=table, include_insurance=insurance, engine_overrides=overrides,
            )
            if uplift:
                capex = priced.assumptions.capital_expenditure_per_kw * (1.0 + uplift)
                # Keep fixed O&M in GBP/kW/yr: the uplift is financing cost, not a bigger asset.
                om_pct = priced.assumptions.o_m_cost_pct_of_capital_cost / (1.0 + uplift)
                priced = PricedCohort(
                    cohort=priced.cohort,
                    assumptions=priced.assumptions.model_copy(
                        update={"capital_expenditure_per_kw": capex, "o_m_cost_pct_of_capital_cost": om_pct}
                    ),
                    cost_row=priced.cost_row,
                    inputs=priced.inputs,
                )
            at_reference = priced.assumptions.model_copy(update={"cost_of_debt": reference, "green_discount_bps": 0.0})
            tariff = calculate_lcoe(at_reference)
            full = calculate_lcoe(at_reference.model_copy(update={"green_discount_bps": 250.0}))
            four_years = calculate_lcoe(
                at_reference.model_copy(update={"green_discount_bps": 250.0, "green_discount_years": 4})
            )
            half = calculate_lcoe(
                at_reference.model_copy(update={"green_discount_bps": 250.0, "green_discount_pass_through": 0.5})
            )
            threshold = solve_threshold(priced, hurdle)
            threshold_250 = solve_threshold(priced, hurdle, green_discount_bps=250.0)
            records.append(
                {
                    "technology": technology,
                    "specification": key,
                    "label": label,
                    "hurdle_round": round_id,
                    "hurdle_gbp_per_mwh": round(hurdle, 2),
                    "reference_debt_rate": reference,
                    "required_tariff_at_reference": round(tariff, 2),
                    "headroom_at_reference_pct": round((hurdle - tariff) / hurdle * 100.0, 1),
                    "threshold_debt_rate": None if threshold is None else round(threshold, 5),
                    "threshold_bank_rate": None if threshold is None else round(threshold - DEFAULT_CREDIT_SPREAD, 5),
                    "threshold_debt_rate_delta_250": None if threshold_250 is None else round(threshold_250, 5),
                    "saving_250bps_permanent_gbp_per_mwh": round(tariff - full, 2),
                    "saving_250bps_four_years_gbp_per_mwh": round(tariff - four_years, 2),
                    "saving_250bps_half_pass_through_gbp_per_mwh": round(tariff - half, 2),
                    "insurance": bool(insurance),
                    "capex_uplift": uplift,
                }
            )
    return pl.DataFrame(records)


# --------------------------------------------------------------------------------------------------
# Back-test against AR5, and the vintage question
# --------------------------------------------------------------------------------------------------

#: DESNZ's offshore 2030 net load factor in the two report editions that bracket the auction history.
#: EGC 2023 Annex A, sheet 'Technical and cost assumptions', row 4, offshore 2030 column: 0.65.
#: EGC 2025 Annex A, sheet 'Technical and Cost Assumptions', row 4, 2030 column: 0.48.
#: The 0.55 and 0.60 points are interpolation landmarks, not published values, and carry no claim.
LOAD_FACTOR_POINTS = (0.48, 0.55, 0.60, 0.65)

#: AR7's own clearing price, 2024 prices (DESNZ AR7 results, 14 Jan 2026, section (D): 65.45 in 2012
#: prices). Carried as a price observation for the load-factor reconciliation, never as a hurdle.
AR7_CLEARING_2024 = 91.20


def load_factor_sensitivity(
    *,
    cost_row: str = "Offshore wind",
    debt_rate: Optional[float] = None,
    term_years: int = 20,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    load_factors: Sequence[float] = LOAD_FACTOR_POINTS,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
) -> pl.DataFrame:
    """How the required tariff moves with the net load factor, holding the audited cost row fixed.

    This is the reconciliation the AR5/AR7 comparison needs. DESNZ's own 2030 offshore load factor fell
    from 0.65 (EGC 2023) to 0.48 (EGC 2025); at a fixed capital cost that revision alone raises the required
    tariff by roughly a fifth, and it is larger than the whole interest-rate effect the campaign is
    arguing about. Bidders in AR5-AR7 bid on the earlier figure, so a screen priced at 0.48 overstates the
    revenue those rounds needed -- which is why the screen's GW counts use the current basis and the
    historical back-test is reported as a direction, not a magnitude.

    Args:
        cost_row: the audited cost row to re-price; offshore by default.
        debt_rate: borrowing cost; defaults to the AR7-era reference (Bank Rate 4.50% plus the spread).
        term_years: contract term, 20 years from AR7 onward.
        merchant_price_per_mwh: merchant-tail value, a flat GBP/MWh or a :mod:`merchant_prices` case.
        load_factors: the net load factors to price.
        cost_rows: pre-loaded audited cost table.
        input_table: pre-loaded strike-input table.

    Returns:
        One row per load factor with the required tariff and its distance from AR7's clearing price.
    """
    rate = debt_rate if debt_rate is not None else cost_of_debt_from_bank_rate(REFERENCE_BANK_RATE)
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    cohort = Cohort(cost_row=cost_row, bucket="sensitivity", capacity_mw=0.0, projects=0)
    priced = price_cohort(
        cohort, term_years=term_years, merchant_price_per_mwh=merchant_price_per_mwh,
        cost_rows=rows, input_table=table,
    )
    records = []
    for load_factor in load_factors:
        assumptions = priced.assumptions.model_copy(
            update={
                "capacity_factor": float(load_factor),
                "cost_of_debt": float(rate),
                "revenue_horizon_years": int(term_years),
            }
        )
        tariff = calculate_lcoe(assumptions)
        records.append(
            {
                "technology": cost_row,
                "load_factor": float(load_factor),
                "debt_rate": round(rate, 4),
                "contract_term_years": term_years,
                "required_tariff_gbp_per_mwh": round(tariff, 2),
                "ar7_clearing_gbp_per_mwh_2024": AR7_CLEARING_2024,
                "vs_ar7_pct": round((tariff - AR7_CLEARING_2024) / AR7_CLEARING_2024 * 100.0, 1),
            }
        )
    return pl.DataFrame(records)


def ar5_backtest(
    *,
    bank_rate: float = 0.0525,
    term_years: int = 15,
    credit_spread: float = DEFAULT_CREDIT_SPREAD,
    model_year: int = MODEL_YEAR,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
) -> pl.DataFrame:
    """Re-run the AR5 cap against the audited cost basis.

    AR5 is the campaign's one observed failure: at Bank Rate 5.25% the offshore cap was £44.00/MWh in 2012
    prices, and no offshore developer bid. This function shows the *direction* is right -- the required
    tariff exceeds the cap by a wide margin -- and deliberately does not claim to reproduce the magnitude.
    The audited cost basis is DESNZ's central 2030 estimate from the 2025 report, several years and one
    methodology revision later than the vintage bidders priced on; :func:`load_factor_sensitivity` is what
    quantifies that gap, with the load factor as its largest single component.

    Returns:
        One row per technology with the required tariff, the cap and the margin between them.
    """
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    strike_table = strikes if strikes is not None else admin_strikes.load_admin_strikes()
    debt_rate = cost_of_debt_from_bank_rate(bank_rate, credit_spread)

    records = []
    for cost_row, label in STRIKE_LABELS.items():
        cohort = Cohort(cost_row=cost_row, bucket="backtest", capacity_mw=0.0, projects=0)
        priced = price_cohort(
            cohort, model_year=model_year, term_years=term_years, merchant_price_per_mwh=merchant_price_per_mwh,
            cost_rows=rows, input_table=table,
        )
        cap = strike_table[("AR5", label)].asp_2024
        required = calculate_lcoe(
            priced.assumptions.model_copy(update={"cost_of_debt": debt_rate})
        )
        records.append(
            {
                "technology": cost_row,
                "bank_rate": bank_rate,
                "credit_spread": credit_spread,
                "debt_rate": round(debt_rate, 4),
                "contract_term_years": term_years,
                "required_tariff_gbp_per_mwh": round(required, 2),
                "ar5_cap_gbp_per_mwh_2024": round(cap, 2),
                "required_over_cap_pct": round((required - cap) / cap * 100.0, 1),
                "clears_ar5_cap": bool(required <= cap),
                "audited_capex_gbp_per_kw": round(priced.cost_row.capex_power_gbp_per_kw, 0),
                "audited_load_factor": round(priced.inputs.expected_load_factor, 2),
            }
        )
    return pl.DataFrame(records)


# --------------------------------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------------------------------


def _table(frame: pl.DataFrame, columns: Sequence[str], headers: Sequence[str]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in frame.iter_rows(named=True):
        cells = []
        for column in columns:
            value = row[column]
            if value is None:
                cells.append("")
            elif column in ("debt_rate", "bank_rate"):
                cells.append(f"{value * 100:.2f}%")
            elif isinstance(value, float):
                cells.append(f"{value:,.2f}")
            else:
                cells.append(str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def markdown_report(
    *,
    extract: Optional[RepdExtract] = None,
    round_id: str = "AR8",
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
    cost_rows: Optional[Mapping[str, cost_basis.CostRow]] = None,
    input_table: Optional[Mapping[str, dict[int, cfd_inputs.CfdInputs]]] = None,
    strikes: Optional[Mapping[tuple[str, str], admin_strikes.AdminStrike]] = None,
) -> str:
    """Render the screen as markdown, so a published table cannot drift from the model."""
    source = extract if extract is not None else load_screen_population()
    rows = cost_rows if cost_rows is not None else cost_basis.load_cost_rows()
    table = input_table if input_table is not None else cfd_inputs.load_cfd_inputs()
    strike_table = strikes if strikes is not None else admin_strikes.load_admin_strikes()

    cohorts = build_cohorts(source.projects)
    grid = screen(
        cohorts,
        round_id=round_id,
        merchant_price_per_mwh=merchant_price_per_mwh,
        cost_rows=rows,
        input_table=table,
        strikes=strike_table,
    )
    thresholds = threshold_table(grid)
    backtest = ar5_backtest(
        merchant_price_per_mwh=merchant_price_per_mwh, cost_rows=rows, input_table=table, strikes=strike_table
    )
    sensitivity = load_factor_sensitivity(merchant_price_per_mwh=merchant_price_per_mwh, cost_rows=rows, input_table=table)
    merchant_text = merchant_prices.describe(
        merchant_price_per_mwh, model_year=MODEL_YEAR, lives=economic_lives(rows)
    )

    floating_gw = sum(
        project.capacity_mw for project in source.projects
        if project.technology_type == FLOATING_LABEL and project.bucket in PIPELINE_BUCKETS
    ) / 1000.0
    terminated_gw = sum(
        project.capacity_mw for project in source.projects
        if project.contract_class == CONTRACT_TERMINATED and project.bucket in PIPELINE_BUCKETS
        and project.cost_row is not None
    ) / 1000.0
    blocks = [
        f"REPD extract: `{source.source_file}` ({source.register_rows:,} GB rows)",
        "",
        (
            "Engine: CPI-indexed strike under nominal rates at 2.0% CPI, closure when the post-term merchant "
            "margin is negative, post-tax CFADS sculpting, tax-loss relief, DESNZ-basis "
            "insurance; 2024 prices (audit 2026-12-09, D-C1/D-C2/D-M3/D-M7)."
        ),
        "",
        f"Merchant tail (2026-12-13): {merchant_text}.",
        "",
        (
            f"Population (audit D-M6): floating offshore identified by {source.floating_evidence} and left "
            f"unpriced ({floating_gw:.2f} GW in the live pipeline); {source.superseded_revision_rows} REPD "
            f"'Revised' rows ({source.superseded_revision_mw / 1000.0:.2f} GW, all technologies) superseded by "
            f"another record of the same scheme and dropped; {source.terminated_contract_rows} rows whose "
            f"CfD the LCCC register records as Terminated screened as uncontracted capacity in the "
            f"'{CONTRACT_TERMINATED}' class ({terminated_gw:.2f} GW in the live pipeline)."
        ),
        "",
        "**Capacity by technology, bucket and contract status (GW)**",
        _table(
            gw_by_bucket(source.projects),
            ("technology", "bucket", "contract", "projects", "capacity_gw"),
            ("Technology", "Bucket", "Contract", "Projects", "GW"),
        ),
        "",
        "**Pipeline capacity the screen cannot price**",
        _table(
            unpriced_capacity(source),
            ("technology", "capacity_gw", "reason"),
            ("Technology", "GW", "Reason"),
        ),
        "",
        f"**Thresholds against the {round_id} administrative strike price**",
        _table(
            thresholds,
            (
                "technology",
                "bucket",
                "contract_term_years",
                "capacity_mw",
                "hurdle_gbp_per_mwh",
                "headroom_at_reference_pct",
                "threshold_no_discount_label",
                "threshold_delta_label",
                "threshold_shift_bps",
            ),
            (
                "Technology",
                "Bucket",
                "Term",
                "MW",
                f"{round_id} cap",
                "Headroom at reference",
                "Fails above (δ=0)",
                "Fails above (δ=250)",
                "Shift (bps)",
            ),
        ),
        "",
        "**AR5 back-test (direction only: the audited basis is the 2025 report, not the bid vintage)**",
        _table(
            backtest,
            (
                "technology",
                "debt_rate",
                "required_tariff_gbp_per_mwh",
                "ar5_cap_gbp_per_mwh_2024",
                "required_over_cap_pct",
                "audited_capex_gbp_per_kw",
                "audited_load_factor",
            ),
            (
                "Technology",
                "Debt rate",
                "Required",
                "AR5 cap",
                "Over cap",
                "Audited CAPEX",
                "Audited load factor",
            ),
        ),
        "",
        "**Vintage reconciliation: offshore required tariff against the net load factor**",
        _table(
            sensitivity,
            (
                "load_factor",
                "debt_rate",
                "required_tariff_gbp_per_mwh",
                "ar7_clearing_gbp_per_mwh_2024",
                "vs_ar7_pct",
            ),
            (
                "Net load factor",
                "Debt rate",
                "Required",
                "AR7 clearing",
                "vs AR7",
            ),
        ),
    ]
    for discount in (0.0, 250.0):
        subset = grid.filter(pl.col("green_discount_bps") == discount)
        summary = (
            subset.group_by("debt_rate")
            .agg(
                pl.col("capacity_mw").filter(pl.col("clears")).sum().alias("clearing_mw"),
                pl.col("capacity_mw").sum().alias("total_mw"),
            )
            .sort("debt_rate")
        )
        blocks.extend(
            [
                "",
                f"**GW clearing the {round_id} cap across the grid, δ = {discount:.0f} bps**",
                _table(
                    summary.with_columns(
                        (pl.col("clearing_mw") / 1000.0).round(2).alias("clearing_gw"),
                        (pl.col("total_mw") / 1000.0).round(2).alias("total_gw"),
                        (pl.col("clearing_mw") / pl.col("total_mw") * 100.0).round(1).alias("share_pct"),
                    ),
                    ("debt_rate", "clearing_gw", "total_gw", "share_pct"),
                    ("Debt rate", "Clearing GW", "Pipeline GW", "Share"),
                ),
            ]
        )
    return "\n".join(blocks)


#: Where :func:`write_results` writes the R2 artefacts, relative to this module.
RESULTS_RELATIVE_DIR = Path("data") / "results" / "r2"


def write_results(
    *, out_dir: Optional[Path] = None, round_id: str = "AR8", merchant_price_per_mwh: MerchantInput = MERCHANT_CASE
) -> dict[str, Path]:
    """Write the R2 grid, thresholds, specification band and markdown report under ``data/results/r2``."""
    source = load_screen_population()
    rows = cost_basis.load_cost_rows()
    table = cfd_inputs.load_cfd_inputs()
    strike_table = admin_strikes.load_admin_strikes()
    grid = screen(
        build_cohorts(source.projects), round_id=round_id, merchant_price_per_mwh=merchant_price_per_mwh,
        cost_rows=rows, input_table=table, strikes=strike_table,
    )
    destination = Path(out_dir) if out_dir is not None else Path(__file__).resolve().parent / RESULTS_RELATIVE_DIR
    destination.mkdir(parents=True, exist_ok=True)
    paths = {
        "grid_csv": destination / "r2_screen_grid.csv",
        "thresholds_csv": destination / "r2_thresholds.csv",
        "band_csv": destination / "r2_specification_band.csv",
        "gw_by_bucket_csv": destination / "r2_gw_by_bucket.csv",
        "report_markdown": destination / "r2_report.md",
    }
    grid.write_csv(paths["grid_csv"])
    threshold_table(grid).write_csv(paths["thresholds_csv"])
    specification_band(
        round_id=round_id, merchant_price_per_mwh=merchant_price_per_mwh, cost_rows=rows, input_table=table,
        strikes=strike_table,
    ).write_csv(paths["band_csv"])
    gw_by_bucket(source.projects).write_csv(paths["gw_by_bucket_csv"])
    report = markdown_report(
        extract=source, round_id=round_id, merchant_price_per_mwh=merchant_price_per_mwh, cost_rows=rows,
        input_table=table, strikes=strike_table,
    )
    paths["report_markdown"].write_text(report + "\n", encoding="utf-8")
    return paths


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "pipeline screen")
    parser.add_argument("--round", default="AR8", help="administrative strike price round to screen against")
    parser.add_argument("--markdown", action="store_true", help="print the full markdown report (default)")
    parser.add_argument("--backtest", action="store_true", help="print only the AR5 back-test")
    parser.add_argument("--band", action="store_true", help="print the specification band as CSV")
    parser.add_argument("--write-results", action="store_true", help="write the R2 artefacts under data/results/r2")
    parser.add_argument("--out-dir", type=Path, default=None, help="override the results directory for --write-results")
    parser.add_argument(
        "--merchant-case", choices=sorted(merchant_prices.CASES), default=MERCHANT_CASE,
        help="post-contract merchant case (merchant_prices.py); 'zero' reproduces results before 2026-12-13",
    )
    args = parser.parse_args(argv)

    if args.backtest:
        print(ar5_backtest(merchant_price_per_mwh=args.merchant_case).write_csv())
        return 0
    if args.band:
        print(specification_band(round_id=args.round, merchant_price_per_mwh=args.merchant_case).write_csv())
        return 0
    if args.write_results:
        paths = write_results(out_dir=args.out_dir, round_id=args.round, merchant_price_per_mwh=args.merchant_case)
        for key, path in paths.items():
            print(f"{key}: {path}")
        return 0
    print(markdown_report(round_id=args.round, merchant_price_per_mwh=args.merchant_case))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
