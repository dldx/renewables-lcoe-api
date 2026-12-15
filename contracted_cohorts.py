"""R2.5: the contracted-cohort re-pricing test.

R2 established how much of the *uncontracted* development pipeline clears the AR8 administrative strike
price at each cost of money. It deliberately set aside the **27.62 GW of consented capacity that already
holds a CfD**, because a contracted scheme cannot be re-priced by an incoming auction and the screen had no
observation of the cost basis the winning bidder used.

This module prices that population against **each contract's own published strike and contract term**, at
the current audited cost basis, and reports the gap as an observation of cost-basis pressure on projects
that have not yet passed final investment decision. Three things it is not:

* **It is not a refinancing proposal.** A CfD contract carries no refinancing gain-share clause; re-pricing
  an operational asset hands the windfall to its shareholders and nothing to billpayers. Refinancing, and
  any "refinance-and-rebase" deed of variation, is an HM Treasury / National Wealth Fund instrument, not a
  Bank of England one. No operational asset is priced here.
* **It is not new-build enablement.** Nothing in this test adds a megawatt. It prices pre-FID capacity that
  already holds a price.
* **It is not evidence that any project has failed FID.** The output is required revenue against a fixed
  strike at a declared financing cost. Whether a board proceeded is a fact about that board, not about
  this model.

**Where the price comes from, and when it is only approximate.** The published source is
``<PyPSA-GB>/data/market/lccc/cfd_strike_prices_by_round.csv``: one row per (allocation round, technology,
delivery year) with the clearing price in 2012 prices, the capacity it covered, and the notice URL. A round
that cleared several delivery years therefore publishes several prices, and REPD records a round but not a
delivery year. The module therefore never picks one of those rows: it reports the capacity-weighted mean of
the rows the round published, with the minimum and maximum, and labels that assignment ``round_average``.
An assignment is ``exact`` only when a single published row settles the price for the project's round and
strike segment.

**Segment identification.** A CfD payment is attached to a contract, not to a site, and DESNZ publishes
several contracts per round that are not interchangeable: ``offshore_scotland`` (the AR7 Scottish tranche),
``offshore_permitted_reduction`` (AR6 permitted-reduction contracts), ``floating_offshore`` and
``remote_island_wind``. REPD records only "Wind Offshore" and a country, so it cannot justify any of these
segments on its own -- Scottish offshore is *not* the same set as the Scottish tranche, which is defined on
transmission zones. Segments therefore come only from contract-level evidence, never from geography, from
three tables read in this order of precedence:

1. ``<PyPSA-GB>/data/market/lccc/checked_cfd_contracts.csv`` -- the curated crosswalk that keys each LCCC
   contract to its REPD ``ref_id`` and names the strike-table technology of the contract where that is not
   the generic one.
2. ``<PyPSA-GB>/data/market/support/cfd_contracts.csv`` -- the contract table, whose
   ``strike_table_technology`` column names the segment per contract (it is what identifies Berwick Bank
   Phase B as ``offshore_scotland``). It is matched to REPD by project name, not by country.
3. ``<PyPSA-GB>/data/market/lccc/cfd_contract_portfolio_status.csv`` -- the LCCC register, whose
   ``Technology_Type`` names the segment per contract and whose ``Status`` marks terminated contracts. It is
   matched to REPD by contract-unit name.

The register is also what carries status. A slice whose contract the register records as **Terminated** is
dropped from the priced result and reported instead. REPD lags contract terminations; pricing a terminated
contract at its old strike would assert a fixed revenue the project no longer has.

**Name matching, and its limit.** Register contract units and contract-table projects are matched to a REPD
site by a normalised name key: case, punctuation, parenthetical qualifiers and technology words are removed,
while "extension" is retained (it distinguishes a scheme from its extension). A key identifies a site only
when it matches **exactly one** in-scope REPD site and at least one contract of a compatible technology
family; a key that matches several sites identifies none of them, and those projects are reported in an
``ambiguous_identification`` bucket rather than priced on a guess. Where no contract-level source reaches a
site, the project is priced at its REPD round label and the generic technology segment, and the row says so.
That remaining assumption is the main unresolved ambiguity in the output.

**Vintage.** The cost basis is the current one -- DESNZ *Electricity Generation Costs 2025* central 2030,
2024 real prices, through :mod:`cost_basis`. It is **not** the vintage bidders priced on. A round that
cleared in 2022 was bid against 2021-22 capital costs and a much higher offshore load factor; pricing it on
today's basis is a *current-cost pressure* observation, never a claim about the bid. The record states that
for every round it reports.

**Correction (2026-12-09 audit).** Required tariffs now come from the corrected engine (CPI-indexed strike
under nominal rates, closure at the end of the term when there is no merchant revenue, post-tax CFADS
sculpting, tax-loss relief) with DESNZ-basis insurance (findings D-C1, D-C2, D-M3, D-M7). Three scope
corrections follow finding D-M6: a contract the LCCC register records as **Live** (an operating asset) is
excluded like a terminated one; floating offshore is identified explicitly and reported as unpriced; and
**no green discount is applied to committed (post-financial-close) capacity**. For consented contracted
capacity a discount on a fixed-strike contract is a transfer to shareholders unless the strike is rebased
(the AGENTS.md scope rule), so the δ columns are a counterfactual for a refinance-and-rebase design, not a
bill saving. Headline capacity is the contracted capacity, not the REPD site capacity.

**Merchant tail (2026-12-13).** After its contract term each project sells into the wholesale market until
the end of its economic life, at the DESNZ EEP 2024-2050 Reference baseload price times the observed capture
ratio (:mod:`merchant_prices`). The window depends on the term: a 15-year AR1-AR6 contract from 2030 sells
merchant from 2045, a 20-year AR7 contract from 2050. ``--merchant-case zero`` reproduces the results
published before 2026-12-13.

Usage::

    .venv/bin/python contracted_cohorts.py --write
    .venv/bin/python contracted_cohorts.py --markdown
    .venv/bin/python contracted_cohorts.py --write --merchant-case zero --directory /tmp/cc_zero
"""

from __future__ import annotations

import dataclasses

import argparse
import csv
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterable, Mapping, Optional, Sequence

import polars as pl

import admin_strikes
import cfd_inputs
import cost_basis
import merchant_prices
import pipeline_screen
from cost_basis import CostBasisError
from merchant_prices import MerchantInput
from model import calculate_lcoe
from pipeline_screen import RepdProject

#: The published clearing-price table, relative to a checkout root.
STRIKE_TABLE_RELATIVE_PATH = Path("data") / "market" / "lccc" / "cfd_strike_prices_by_round.csv"

#: The REPD-to-contract identification table, relative to a checkout root.
CROSSWALK_RELATIVE_PATH = Path("data") / "market" / "lccc" / "checked_cfd_contracts.csv"

#: The LCCC contract status register, relative to a checkout root.
REGISTER_RELATIVE_PATH = Path("data") / "market" / "lccc" / "cfd_contract_portfolio_status.csv"

#: The contract table that carries each round's contract term, relative to a checkout root.
CONTRACTS_RELATIVE_PATH = Path("data") / "market" / "support" / "cfd_contracts.csv"

#: Environment variables naming each table directly, for tests and one-off runs.
STRIKE_TABLE_ENV_VAR = "GREEN_RATES_CFD_STRIKE_PRICES"
CROSSWALK_ENV_VAR = "GREEN_RATES_CFD_CROSSWALK"
REGISTER_ENV_VAR = "GREEN_RATES_CFD_REGISTER"
CONTRACTS_ENV_VAR = "GREEN_RATES_CFD_CONTRACTS"

#: Where the rerunnable CSV outputs are written, relative to this checkout.
RESULTS_RELATIVE_PATH = Path("data") / "results" / "contracted_cohorts"

#: Cost row -> the strike-table technology that prices it. Rows absent from this map have a published
#: price but no audited cost basis here, so they are refused rather than priced by analogy.
COST_ROW_BY_STRIKE_TECHNOLOGY: Mapping[str, str] = {
    "offshore": "Offshore wind",
    "offshore_scotland": "Offshore wind",
    "offshore_permitted_reduction": "Offshore wind",
    "onshore": "Onshore wind",
    "remote_island_wind": "Onshore wind",
    "solar": "Solar PV",
}

#: The default strike-table technology for a cost row, used when no contract-level identification exists.
STRIKE_TECHNOLOGY_BY_COST_ROW: Mapping[str, str] = {
    "Offshore wind": "offshore",
    "Onshore wind": "onshore",
    "Solar PV": "solar",
}

#: Strike-table technologies with a published price but no audited cost row, and why they are not priced.
#: ``technology_costs.csv`` carries no floating-offshore row, and the engine's
#: ``FloatingOffshoreWindAssumptions`` defaults are the calibration :mod:`cost_basis` exists to replace, so
#: a floating project cannot be priced on this chain.
UNPRICED_STRIKE_TECHNOLOGIES: Mapping[str, str] = {
    "floating_offshore": "no audited cost row for floating offshore wind; REPD registers floating projects "
                         "as 'Wind Offshore' and the cost table prices fixed-bottom only",
}

#: Buckets whose contracted capacity is inside the test: consented (permission, no FID) and committed
#: (financial close passed, construction under way).
IN_SCOPE_BUCKETS = ("committed", "consented")

#: Quality labels for a strike assignment, ordered from most to least identified.
EXACT = "exact"
ROUND_AVERAGE = "round_average"
BLENDED = "blended_contracts"
AMBIGUOUS_ROUND = "ambiguous_round_label"
AMBIGUOUS_IDENTIFICATION = "ambiguous_identification"
TERMINATED = "terminated_contract"
LIVE_CONTRACT = "live_contract"
UNPRICED_SEGMENT = "unpriced_segment"
NO_PUBLISHED_PRICE = "no_published_price"
OUT_OF_SCOPE = "out_of_scope_status"

#: The reference borrowing cost: Bank Rate 4.50% plus the engine's 2.50 pp credit spread (7.00% debt),
#: matching R1, R1.5 and R2 so the tables are directly comparable. It is an assumption about a regime,
#: not a market quote.
REFERENCE_DEBT_RATE = pipeline_screen.cost_of_debt_from_bank_rate(pipeline_screen.REFERENCE_BANK_RATE)

#: The borrowing-cost grid and policy doses: identical to R2's, so a cohort's threshold can be compared
#: across the two records without re-basing.
DEBT_RATES = pipeline_screen.DEFAULT_DEBT_RATES
GREEN_DISCOUNTS_BPS = (0.0, 250.0)

#: The credit spread used to express a debt rate as a Bank Rate, from the engine's own calibration.
CREDIT_SPREAD = pipeline_screen.DEFAULT_CREDIT_SPREAD

#: The commissioning year and cost vintage the test prices: DESNZ central 2030 costs in 2024 real prices.
MODEL_YEAR = pipeline_screen.MODEL_YEAR

#: The technologies the test prices, in report order.
TECHNOLOGIES = ("Offshore wind", "Onshore wind", "Solar PV")

#: The post-contract merchant case the test prices by default (``pipeline_screen.MERCHANT_CASE``).
MERCHANT_CASE = pipeline_screen.MERCHANT_CASE


class ContractedCohortError(CostBasisError):
    """A strike table, contract term or cohort could not be established from its source."""


# --------------------------------------------------------------------------------------------------
# Source resolution
# --------------------------------------------------------------------------------------------------


def _resolve(relative_path: Path, env_var: str) -> Path:
    """A table path, honouring an environment override before the checkout search."""
    explicit = os.environ.get(env_var)
    if explicit:
        return Path(explicit).expanduser()
    return cost_basis.find_in_checkouts(relative_path)


def default_strike_table_path() -> Path:
    """The published clearing-price table."""
    return _resolve(STRIKE_TABLE_RELATIVE_PATH, STRIKE_TABLE_ENV_VAR)


def default_crosswalk_path() -> Path:
    """The REPD-to-contract identification table."""
    return _resolve(CROSSWALK_RELATIVE_PATH, CROSSWALK_ENV_VAR)


def default_register_path() -> Path:
    """The LCCC contract status register."""
    return _resolve(REGISTER_RELATIVE_PATH, REGISTER_ENV_VAR)


def default_contracts_path() -> Path:
    """The contract table that carries each round's contract term."""
    return _resolve(CONTRACTS_RELATIVE_PATH, CONTRACTS_ENV_VAR)


# --------------------------------------------------------------------------------------------------
# Published strike rows
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StrikePriceRow:
    """One published clearing price, with the notice that sets it and the prices it was published in."""

    round_id: str
    technology: str
    delivery_year: str
    price_gbp_per_mwh: float
    price_year: int
    capacity_mw: Optional[float]
    price_basis: str
    source: str
    notes: str

    @property
    def is_modelled(self) -> bool:
        """Whether this is a model output rather than a published auction result."""
        return self.round_id.endswith("_modelled")

    @property
    def published_2024(self) -> Optional[float]:
        """The 2024-price value the row's notes state, when they state one.

        DESNZ publishes four AR7 pairs in both bases. Where a row's notes quote the 2024 figure directly
        (``GBP65.23 in 2024 prices``), that published number is the one used: converting 46.82 at the
        campaign's 1.39343 factor gives 65.24, and a record that printed 65.24 beside DESNZ's 65.23 would
        disagree with the notice it cites by a rounding, not by a finding.
        """
        match = _PUBLISHED_2024_IN_NOTES.search(self.notes or "")
        return float(match.group(1)) if match else None

    @property
    def price_2024(self) -> float:
        """The clearing price in 2024 real prices, the base of the audited cost table.

        A documented 2024 value is preferred; otherwise the published 2012 price is converted at the
        campaign factor. The factor itself is never adjusted to make a pair agree.

        Raises:
            ContractedCohortError: if the notes state a 2024 value that disagrees with the conversion by
                more than a rounding, which would mean one of the two sources is wrong.
        """
        converted = admin_strikes.to_2024_prices(self.price_gbp_per_mwh, self.price_year)
        documented = self.published_2024
        if documented is None:
            return converted
        if abs(documented - converted) > 0.05:
            raise ContractedCohortError(
                f"{self.round_id}/{self.technology}: notes state {documented} in 2024 prices but "
                f"{self.price_gbp_per_mwh} at price year {self.price_year} converts to {converted:.4f}"
            )
        return documented

    @property
    def price_2024_origin(self) -> str:
        """Whether the 2024 price is ``published`` in the notice or ``converted`` at the campaign factor."""
        return "published" if self.published_2024 is not None else "converted"


#: The 2024 figure a strike row's notes quote, when DESNZ publishes one beside the 2012 price.
_PUBLISHED_2024_IN_NOTES = re.compile(r"GBP\s*(\d+(?:\.\d+)?)\s*in 2024 prices", re.IGNORECASE)


def _price_year_from_basis(price_basis: str) -> int:
    """The price year a ``price_basis`` label declares, refusing a basis with no sourced deflator."""
    text = (price_basis or "").strip().lower()
    for year in admin_strikes.SUPPORTED_PRICE_YEARS:
        if text.startswith(str(year)):
            return year
    raise ContractedCohortError(
        f"price basis {price_basis!r} has no sourced deflator to 2024; the table may carry "
        f"{admin_strikes.SUPPORTED_PRICE_YEARS}"
    )


def load_strike_rows(path: Optional[Path] = None) -> tuple[StrikePriceRow, ...]:
    """Read every published clearing-price row, preserving its notice and capacity.

    Args:
        path: the strike table; resolved against the checkout search when omitted.

    Raises:
        ContractedCohortError: if the table is missing, lacks a required column, carries a non-numeric or
            non-positive price, or declares a price basis with no sourced deflator.
    """
    table_path = Path(path) if path is not None else default_strike_table_path()
    if not table_path.is_file():
        raise ContractedCohortError(f"strike price table not found at {table_path}")

    required = (
        "cfd_round",
        "technology",
        "delivery_year",
        "strike_price_gbp_per_mwh_2012",
        "capacity_mw",
        "price_basis",
        "source",
    )
    rows: list[StrikePriceRow] = []
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in required if column not in (reader.fieldnames or [])]
        if missing:
            raise ContractedCohortError(f"{table_path} is missing columns {missing}")
        for record in reader:
            round_id = (record.get("cfd_round") or "").strip()
            technology = (record.get("technology") or "").strip()
            if not round_id or not technology:
                raise ContractedCohortError(f"{table_path} has a row with no round or no technology")
            try:
                price = float(record["strike_price_gbp_per_mwh_2012"])
            except (TypeError, ValueError) as exc:
                raise ContractedCohortError(
                    f"row {round_id!r}/{technology!r} has a non-numeric price: {exc}"
                ) from exc
            if price <= 0:
                raise ContractedCohortError(f"row {round_id!r}/{technology!r} has a non-positive price {price}")
            capacity_text = (record.get("capacity_mw") or "").strip()
            capacity = float(capacity_text) if capacity_text else None
            if capacity is not None and capacity < 0:
                raise ContractedCohortError(
                    f"row {round_id!r}/{technology!r} has a negative capacity {capacity}"
                )
            rows.append(
                StrikePriceRow(
                    round_id=round_id,
                    technology=technology,
                    delivery_year=(record.get("delivery_year") or "").strip(),
                    price_gbp_per_mwh=price,
                    price_year=_price_year_from_basis(record.get("price_basis") or ""),
                    capacity_mw=capacity,
                    price_basis=(record.get("price_basis") or "").strip(),
                    source=(record.get("source") or "").strip(),
                    notes=(record.get("notes") or "").strip(),
                )
            )
    if not rows:
        raise ContractedCohortError(f"{table_path} contains no rows")
    return tuple(rows)


def published_rows(rows: Iterable[StrikePriceRow]) -> tuple[StrikePriceRow, ...]:
    """The rows that are published auction outcomes, excluding modelled (``*_modelled``) rounds."""
    return tuple(row for row in rows if not row.is_modelled)


@dataclass(frozen=True)
class SegmentPrice:
    """Every published price for one (round, strike segment), never collapsed to a single pick."""

    round_id: str
    technology: str
    rows: tuple[StrikePriceRow, ...]

    @property
    def is_single_row(self) -> bool:
        """Whether one published row settles this segment, so the assignment can be called exact."""
        return len(self.rows) == 1

    def _mean(self, attribute: str) -> float:
        """The capacity-weighted mean of a price attribute, falling back to an unweighted mean."""
        values = [getattr(row, attribute) for row in self.rows]
        weights = [row.capacity_mw for row in self.rows]
        if all(weight is not None and weight > 0 for weight in weights):
            total = sum(float(weight) for weight in weights if weight is not None)
            return sum(float(value) * float(weight) for value, weight in zip(values, weights)) / total
        return sum(values) / len(values)

    @property
    def price_2024(self) -> float:
        """The capacity-weighted mean clearing price in 2024 real prices."""
        return self._mean("price_2024")

    @property
    def price_2024_origins(self) -> str:
        """The price bases behind the segment's 2024 values, de-duplicated in publication order."""
        seen: list[str] = []
        for row in self.rows:
            origin = row.price_2024_origin
            if origin not in seen:
                seen.append(origin)
        return "|".join(seen)

    @property
    def minimum_2024(self) -> float:
        """The lowest published price in the segment, 2024 real prices."""
        return min(row.price_2024 for row in self.rows)

    @property
    def maximum_2024(self) -> float:
        """The highest published price in the segment, 2024 real prices."""
        return max(row.price_2024 for row in self.rows)

    @property
    def delivery_years(self) -> str:
        """The delivery years the segment's rows cover."""
        return "|".join(row.delivery_year for row in self.rows)

    @property
    def source(self) -> str:
        """The notices the segment's rows come from, de-duplicated in publication order."""
        seen: list[str] = []
        for row in self.rows:
            if row.source and row.source not in seen:
                seen.append(row.source)
        return "|".join(seen)

    def describe(self) -> str:
        """A one-line description that states whether the price is a single row or a range."""
        if self.is_single_row:
            return f"{self.round_id}/{self.technology} single published row"
        return (
            f"{self.round_id}/{self.technology} capacity-weighted mean of {len(self.rows)} rows "
            f"({self.minimum_2024:.2f}-{self.maximum_2024:.2f})"
        )


def segment_prices(rows: Iterable[StrikePriceRow]) -> dict[tuple[str, str], SegmentPrice]:
    """Index published rows by (round, strike segment), keeping every row.

    Rows are grouped rather than collapsed, so a caller can see whether a price is a single published
    value or a delivery-year range before it uses it.
    """
    grouped: dict[tuple[str, str], list[StrikePriceRow]] = {}
    for row in published_rows(rows):
        grouped.setdefault((row.round_id, row.technology), []).append(row)
    return {
        key: SegmentPrice(round_id=key[0], technology=key[1], rows=tuple(values))
        for key, values in grouped.items()
    }


# --------------------------------------------------------------------------------------------------
# Contract terms
# --------------------------------------------------------------------------------------------------


def load_round_terms(path: Optional[Path] = None) -> dict[str, int]:
    """Each allocation round's contract term, read from the contract table rather than assumed.

    A CfD's term is a property of the round that let it: 15 years through AR6, 20 years from AR7. The
    engine's strike-input table carries only the current 20-year term, which applies to AR8 build years
    and would overstate how long an AR4 contract pays. The term used here is therefore the round's own,
    taken from ``cfd_contracts.csv`` and required to be unanimous within a round for the three priceable
    technologies.

    Args:
        path: the contract table; resolved against the checkout search when omitted.

    Raises:
        ContractedCohortError: if the table is missing, or a round carries conflicting terms for one of
            the three technologies. A conflicting term is refused rather than resolved by majority.
    """
    table_path = Path(path) if path is not None else default_contracts_path()
    if not table_path.is_file():
        raise ContractedCohortError(f"contract table not found at {table_path}")

    terms: dict[str, set[int]] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in ("cfd_round", "technology", "term_years") if column not in (reader.fieldnames or [])]
        if missing:
            raise ContractedCohortError(f"{table_path} is missing columns {missing}")
        for record in reader:
            technology = (record.get("technology") or "").strip()
            if technology not in TECHNOLOGIES:
                continue
            round_id = (record.get("cfd_round") or "").strip()
            if not round_id:
                continue
            try:
                term = int(float(record["term_years"]))
            except (TypeError, ValueError) as exc:
                raise ContractedCohortError(
                    f"row {round_id!r}/{technology!r} has a non-numeric term: {exc}"
                ) from exc
            if term <= 0:
                raise ContractedCohortError(f"row {round_id!r}/{technology!r} has a non-positive term")
            terms.setdefault(round_id, set()).add(term)

    conflicted = {round_id: sorted(values) for round_id, values in terms.items() if len(values) > 1}
    if conflicted:
        raise ContractedCohortError(f"{table_path} carries conflicting contract terms by round: {conflicted}")
    if not terms:
        raise ContractedCohortError(f"{table_path} carries no rows for {TECHNOLOGIES}")
    return {round_id: values.pop() for round_id, values in terms.items()}


# --------------------------------------------------------------------------------------------------
# Contract slices and status
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ContractSlice:
    """One contract held by a project: its round, strike segment, weight and LCCC identity."""

    round_id: str
    strike_technology: str
    weight_mw: float
    contract_ids: tuple[str, ...]
    statuses: tuple[str, ...]
    source: str

    @property
    def is_terminated(self) -> bool:
        """Whether every LCCC contract in the slice is recorded as Terminated."""
        return bool(self.statuses) and all(status.strip().lower() == "terminated" for status in self.statuses)

    @property
    def is_live(self) -> bool:
        """Whether every LCCC contract in the slice is recorded as Live, i.e. the asset is generating.

        The register's ``Live (Pre-FIC)`` and ``Live (Post-FIC)`` statuses both mean the contract has started
        paying; such an asset is operational, so re-pricing it would be a refinancing question, which is
        out of scope here (audit finding D-M6; e.g. Sneddon Law).
        """
        return bool(self.statuses) and all(status.strip().lower().startswith("live") for status in self.statuses)


@dataclass(frozen=True)
class ContractRecord:
    """One LCCC contract, as the register states it."""

    contract_id: str
    name: str
    round_id: str
    technology_type: str
    status: str
    capacity_mw: Optional[float]


#: LCCC register technology label -> the strike-table segment. The register names the segment per
#: contract, which is how a remote-island or floating contract is identified without inferring it from
#: geography.
SEGMENT_BY_REGISTER_TECHNOLOGY: Mapping[str, str] = {
    "Offshore Wind": "offshore",
    "Floating Offshore Wind": "floating_offshore",
    "Onshore Wind": "onshore",
    "Remote Island Wind": "remote_island_wind",
    "Solar PV": "solar",
    "Tidal Stream": "tidal",
}

#: Register technology labels a cost row can legitimately carry. A contract is never matched to a site of
#: another family, so a solar contract cannot be attached to a wind site on a shared name fragment.
REGISTER_TECHNOLOGIES_BY_COST_ROW: Mapping[str, frozenset[str]] = {
    "Offshore wind": frozenset({"Offshore Wind", "Floating Offshore Wind"}),
    "Onshore wind": frozenset({"Onshore Wind", "Remote Island Wind"}),
    "Solar PV": frozenset({"Solar PV"}),
}

#: Words that carry no identifying content when a REPD site name and a contract name are compared.
#: ``extension`` is deliberately absent: it distinguishes Lethans Wind Farm from Lethans Wind Farm
#: Extension, and removing it would merge two live sites into one ambiguous key.
_NON_IDENTIFYING_NAME_WORDS: frozenset[str] = frozenset(
    {
        "wind",
        "windfarm",
        "offshore",
        "onshore",
        "farm",
        "project",
        "solar",
        "pv",
        "photovoltaic",
        "photovoltaics",
        "floating",
        "demonstration",
        "demo",
        "array",
        "the",
        "of",
        "and",
        "phase",
        "called",
        "previously",
        "wave",
        "hub",
        "energy",
        "park",
        "power",
        "stage",
        "unit",
        "scheme",
        "site",
    }
)


def site_name_core(name: str, *, drop_extension: bool = False) -> str:
    """The identifying words of a site or contract name, for a conservative name match.

    Case, punctuation, a trailing parenthetical qualifier and technology words are removed, so
    "Stornoway Wind Farm (second resubmission)" and "Stornoway Wind Farm" share a key. A trailing
    single letter (a phase marker such as "Awel y Mor ... A") is removed too. ``drop_extension`` exists
    for a second, relaxed pass only: it strips "extension", which is otherwise a distinguishing word.

    Args:
        name: a REPD site name or a contract-table project name.
        drop_extension: whether to strip the word "extension" as well.

    Returns:
        The normalised key, which is the empty string when a name carries no identifying word at all.
    """
    text = (name or "").lower()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = text.replace("&", " and ")
    text = re.sub(r"\bphase\s+[a-z0-9]+\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    words = [word for word in text.split() if word and word not in _NON_IDENTIFYING_NAME_WORDS]
    words = [word for word in words if not (len(word) == 1 and word.isalpha())]
    if drop_extension:
        words = [word for word in words if word != "extension"]
    return " ".join(words)


@dataclass(frozen=True)
class ContractTableRow:
    """One row of the contract table: a contract's project name, segment, capacity and term."""

    contract_id: str
    round_id: str
    project: str
    technology: str
    capacity_mw: float
    term_years: Optional[int]
    strike_technology: str
    status: str
    source: str

    @property
    def is_priceable(self) -> bool:
        """Whether the row's technology is one of the three the test prices."""
        return self.technology in ("Offshore wind", "Onshore wind", "Solar PV")


def load_contract_table(path: Optional[Path] = None) -> tuple[ContractTableRow, ...]:
    """Read the contract table, which is the source that names a segment per contract.

    The table carries ``strike_table_technology``, the column that identifies Berwick Bank Phase B as the
    AR7 ``offshore_scotland`` tranche. It is the second contract-level source, used where the curated
    REPD-to-contract crosswalk has no row.

    Args:
        path: the contract table; resolved against the checkout search when omitted.

    Raises:
        ContractedCohortError: if the table is missing, lacks a required column, or carries a non-numeric or
            non-positive capacity.
    """
    table_path = Path(path) if path is not None else default_contracts_path()
    if not table_path.is_file():
        raise ContractedCohortError(f"contract table not found at {table_path}")
    required = ("contract_id", "cfd_round", "project", "technology", "capacity_mw", "strike_table_technology")
    rows: list[ContractTableRow] = []
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in required if column not in (reader.fieldnames or [])]
        if missing:
            raise ContractedCohortError(f"{table_path} is missing columns {missing}")
        for record in reader:
            round_id = (record.get("cfd_round") or "").strip()
            project = (record.get("project") or "").strip()
            if not round_id or not project:
                continue
            capacity_text = (record.get("capacity_mw") or "").strip()
            try:
                capacity = float(capacity_text)
            except ValueError as exc:
                raise ContractedCohortError(
                    f"contract table row {project!r} has a non-numeric capacity {capacity_text!r}"
                ) from exc
            if capacity <= 0:
                continue
            term_text = (record.get("term_years") or "").strip()
            rows.append(
                ContractTableRow(
                    contract_id=(record.get("contract_id") or "").strip(),
                    round_id=round_id,
                    project=project,
                    technology=(record.get("technology") or "").strip(),
                    capacity_mw=capacity,
                    term_years=int(float(term_text)) if term_text else None,
                    strike_technology=(record.get("strike_table_technology") or "").strip(),
                    status=(record.get("status") or "").strip(),
                    source=(record.get("source") or "").strip(),
                )
            )
    if not rows:
        raise ContractedCohortError(f"{table_path} contains no contract rows")
    return tuple(rows)


def _core_index(names: Iterable[tuple[int, str]], *, drop_extension: bool) -> dict[str, list[int]]:
    """Index identifiers by their normalised name key, dropping names with no identifying word."""
    index: dict[str, list[int]] = {}
    for identifier, name in names:
        core = site_name_core(name, drop_extension=drop_extension)
        if core:
            index.setdefault(core, []).append(identifier)
    return index


def _unique_matches(
    site_names: Mapping[int, str],
    candidate_names: Mapping[int, str],
    *,
    fits: Callable[[int, int], bool],
    drop_extension: bool,
) -> tuple[dict[int, list[int]], dict[int, str]]:
    """Match sites to candidates by name key, refusing any key that names several sites.

    A key that appears for more than one site cannot attribute a contract to a project, so every site on
    that key is returned as ambiguous rather than guessed. A key that names one site may carry several
    contracts -- a phased or multi-round project -- which is a legitimate multi-slice site.

    Args:
        site_names: ``{ref_id: site_name}`` for the sites still to be identified.
        candidate_names: ``{candidate_key: contract_or_project_name}``.
        fits: whether a candidate's technology family fits a given site.
        drop_extension: whether this is the relaxed ("extension" removed) pass.

    Returns:
        ``({ref_id: [candidate_key, ...]}, {ref_id: reason})``.
    """
    sites = _core_index(site_names.items(), drop_extension=drop_extension)
    candidates = _core_index(candidate_names.items(), drop_extension=drop_extension)
    matched: dict[int, list[int]] = {}
    ambiguous: dict[int, str] = {}
    for core in sorted(set(sites) & set(candidates)):
        site_group = sites[core]
        if len(site_group) > 1:
            names = ", ".join(sorted(site_names[ref_id] for ref_id in site_group))
            for ref_id in site_group:
                ambiguous.setdefault(
                    ref_id,
                    f"contract-level name key {core!r} also matches other in-scope sites ({names}); "
                    "the contract cannot be attributed to this site",
                )
            continue
        ref_id = site_group[0]
        compatible = [key for key in candidates[core] if fits(ref_id, key)]
        if compatible:
            matched[ref_id] = compatible
    return matched, ambiguous


def identify_contracts_by_name(
    extract: "pipeline_screen.RepdExtract",
    *,
    register: Mapping[str, ContractRecord],
    contract_rows: Sequence[ContractTableRow],
    exclude_ref_ids: Optional[Iterable[int]] = None,
) -> tuple[dict[int, tuple[ContractSlice, ...]], dict[int, str]]:
    """Identify a REPD site's contracts by unambiguous name match against contract-level sources.

    This closes the gap the curated crosswalk leaves. The register names every LCCC contract unit and its
    status, and the contract table names every contract's strike-table segment, but neither carries a REPD
    ``ref_id``. A site is identified only where a normalised name key matches exactly one in-scope site and
    at least one contract of a compatible technology family. A first pass keeps "extension" as a
    distinguishing word; a second pass removes it for sites the first pass did not reach, and only where the
    relaxed key is still unique.

    The contract table takes precedence for the segment (that is how Berwick Bank Phase B is priced at the
    AR7 ``offshore_scotland`` tranche); the register supplies contract identity and status. Where only the
    register matches, its ``Technology_Type`` supplies the segment.

    Args:
        extract: the REPD extract, for the in-scope sites still to identify.
        register: ``{contract_id: ContractRecord}`` from the LCCC register.
        contract_rows: the contract table's rows.
        exclude_ref_ids: sites the crosswalk already reaches; they are never re-identified here.

    Returns:
        ``({ref_id: (ContractSlice, ...)}, {ref_id: ambiguity_reason})``. The second mapping carries sites a
        contract-level source reaches but cannot attribute unambiguously.
    """
    excluded = set(exclude_ref_ids or ())
    # A floating scheme is unpriced (no audited cost row) but REPD registers it as Wind Offshore, and its
    # contract -- e.g. a Terminated one -- must still be found, so it is matched in the offshore family.
    sites = {
        project.ref_id: (
            dataclasses.replace(project, cost_row="Offshore wind")
            if project.technology_type == pipeline_screen.FLOATING_LABEL
            else project
        )
        for project in extract.projects
        if (project.cost_row in TECHNOLOGIES or project.technology_type == pipeline_screen.FLOATING_LABEL)
        and project.is_contracted
        and project.bucket in IN_SCOPE_BUCKETS
        and project.ref_id not in excluded
    }
    if not sites:
        return {}, {}

    register_records = [
        (contract_id, record)
        for contract_id, record in register.items()
        if _register_technology_is_in_scope(record.technology_type)
    ]
    table_records = [row for row in contract_rows if row.is_priceable]

    resolved: dict[int, tuple[ContractSlice, ...]] = {}
    ambiguous: dict[int, str] = {}
    remaining = dict(sites)
    for drop_extension in (False, True):
        if not remaining:
            break
        table_matched, table_ambiguous = _unique_matches(
            {ref_id: project.site_name for ref_id, project in remaining.items()},
            {index: row.project for index, row in enumerate(table_records)},
            fits=lambda ref_id, index: table_records[index].technology == sites[ref_id].cost_row,
            drop_extension=drop_extension,
        )
        register_matched, register_ambiguous = _unique_matches(
            {ref_id: project.site_name for ref_id, project in remaining.items()},
            {index: record.name for index, (_, record) in enumerate(register_records)},
            fits=lambda ref_id, index: (
                register_records[index][1].technology_type
                in REGISTER_TECHNOLOGIES_BY_COST_ROW[sites[ref_id].cost_row]
            ),
            drop_extension=drop_extension,
        )
        for ref_id in sorted(set(table_matched) | set(register_matched)):
            project = sites[ref_id]
            slices = _slices_from_identification(
                project,
                [table_records[index] for index in table_matched.get(ref_id, [])],
                [register_records[index] for index in register_matched.get(ref_id, [])],
            )
            if slices:
                resolved[ref_id] = slices
            remaining.pop(ref_id, None)
        for ref_id, reason in {**table_ambiguous, **register_ambiguous}.items():
            if ref_id in resolved:
                continue
            ambiguous.setdefault(ref_id, reason)
    return resolved, {ref_id: reason for ref_id, reason in ambiguous.items() if ref_id not in resolved}


def _register_technology_is_in_scope(technology_type: str) -> bool:
    """Whether a register technology label belongs to one of the test's cost rows or its unpriced family.

    A floating contract is in scope even though it has no audited cost row: identifying it is how the test
    refuses to price it as fixed-bottom, and how a terminated floating contract is caught.
    """
    segment = SEGMENT_BY_REGISTER_TECHNOLOGY.get(technology_type)
    return segment in COST_ROW_BY_STRIKE_TECHNOLOGY or segment in UNPRICED_STRIKE_TECHNOLOGIES


def _slices_from_identification(
    project: "pipeline_screen.RepdProject",
    table_rows: Sequence[ContractTableRow],
    register_records: Sequence[tuple[str, ContractRecord]],
) -> tuple[ContractSlice, ...]:
    """Build a site's contract slices from the contract table where it reaches the site, else the register.

    A contract-table row fixes the segment and the contracted capacity; the register supplies the contract
    ids and statuses on the same round, so a terminated contract is visible. Where only the register
    matches, its records are merged by (round, segment).

    Args:
        project: the REPD site being identified.
        table_rows: the contract-table rows matched to the site.
        register_records: ``(contract_id, ContractRecord)`` matched to the site.

    Returns:
        The site's slices, merged by (round, strike segment).
    """
    default_segment = STRIKE_TECHNOLOGY_BY_COST_ROW[project.cost_row]
    weights: dict[tuple[str, str], float] = {}
    ids: dict[tuple[str, str], list[str]] = {}
    statuses: dict[tuple[str, str], list[str]] = {}
    sources: dict[tuple[str, str], str] = {}
    if table_rows:
        for row in table_rows:
            segment = row.strike_technology or next(
                (
                    SEGMENT_BY_REGISTER_TECHNOLOGY[record.technology_type]
                    for _, record in register_records
                    if record.round_id == row.round_id
                    and record.technology_type in SEGMENT_BY_REGISTER_TECHNOLOGY
                ),
                default_segment,
            )
            key = (row.round_id, segment)
            weights[key] = weights.get(key, 0.0) + row.capacity_mw
            for contract_id, record in register_records:
                if record.round_id != row.round_id:
                    continue
                ids.setdefault(key, []).append(contract_id)
                statuses.setdefault(key, []).append(record.status)
            sources.setdefault(key, f"contract table {row.contract_id} {row.project!r} ({segment})")
    else:
        for contract_id, record in register_records:
            key = (record.round_id, SEGMENT_BY_REGISTER_TECHNOLOGY[record.technology_type])
            weights[key] = weights.get(key, 0.0) + float(record.capacity_mw or 0.0)
            ids.setdefault(key, []).append(contract_id)
            statuses.setdefault(key, []).append(record.status)
        for key, contract_ids in ids.items():
            sources[key] = "LCCC register name match: " + ", ".join(contract_ids)
    return tuple(
        ContractSlice(
            round_id=round_id,
            strike_technology=segment,
            weight_mw=round(weights[(round_id, segment)], 4),
            contract_ids=tuple(ids.get((round_id, segment), ())),
            statuses=tuple(statuses.get((round_id, segment), ())),
            source=sources[(round_id, segment)],
        )
        for (round_id, segment) in sorted(weights)
        if weights[(round_id, segment)] > 0
    )


#: Register round labels are spelled out; the strike table uses short ids.
ROUND_BY_REGISTER_LABEL: Mapping[str, str] = {
    "Allocation Round 1": "AR1",
    "Allocation Round 2": "AR2",
    "Allocation Round 3": "AR3",
    "Allocation Round 4": "AR4",
    "Allocation Round 5": "AR5",
    "Allocation Round 6": "AR6",
    "Allocation Round 7": "AR7",
    "Investment Contract": "Investment Contract",
}


def load_contract_register(path: Optional[Path] = None) -> dict[str, ContractRecord]:
    """Read the LCCC contract register into ``{contract_id: ContractRecord}``.

    The register is what makes a per-contract segment and status available: a ``Remote Island Wind`` or
    ``Floating Offshore Wind`` label is a property of the contract, not of the site, and REPD does not
    carry it.

    Raises:
        ContractedCohortError: if the register is missing or lacks a required column.
    """
    table_path = Path(path) if path is not None else default_register_path()
    if not table_path.is_file():
        raise ContractedCohortError(f"contract register not found at {table_path}")
    required = ("CFD_ID", "Name_of_CFD_Unit", "Allocation_Round", "Technology_Type", "Status")
    records: dict[str, ContractRecord] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in required if column not in (reader.fieldnames or [])]
        if missing:
            raise ContractedCohortError(f"{table_path} is missing columns {missing}")
        for record in reader:
            contract_id = (record.get("CFD_ID") or "").strip()
            if not contract_id:
                continue
            capacity_text = (record.get("Maximum_Contract_Capacity_MW") or "").strip()
            records[contract_id] = ContractRecord(
                contract_id=contract_id,
                name=(record.get("Name_of_CFD_Unit") or "").strip(),
                round_id=ROUND_BY_REGISTER_LABEL.get((record.get("Allocation_Round") or "").strip(), ""),
                technology_type=(record.get("Technology_Type") or "").strip(),
                status=(record.get("Status") or "").strip(),
                capacity_mw=float(capacity_text) if capacity_text else None,
            )
    if not records:
        raise ContractedCohortError(f"{table_path} contains no contract ids")
    return records


def load_contract_slices(
    path: Optional[Path] = None, *, register: Optional[Mapping[str, ContractRecord]] = None
) -> dict[int, tuple[ContractSlice, ...]]:
    """Read the REPD-to-contract crosswalk into ``{repd_ref_id: (ContractSlice, ...)}``.

    Rows are merged by (round, strike segment) with their contracted MW summed. The segment comes from the
    crosswalk's own ``cfd_technology`` column where it is filled in, and otherwise from the register's
    technology label for the row's contract ids; only if neither names a segment does the row take the
    generic segment for its carrier, which is the same assumption used for projects the crosswalk misses.
    Statuses come from the register, so a terminated contract is visible before anything is priced.

    Raises:
        ContractedCohortError: if the crosswalk is missing, lacks a required column, or carries a
            non-numeric contracted capacity.
    """
    table_path = Path(path) if path is not None else default_crosswalk_path()
    if not table_path.is_file():
        raise ContractedCohortError(f"contract crosswalk not found at {table_path}")
    contracts = register if register is not None else load_contract_register()

    carrier_to_cost_row = {"wind_offshore": "Offshore wind", "wind_onshore": "Onshore wind", "solar_pv": "Solar PV"}
    merged: dict[int, dict[tuple[str, str], list]] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = ("repd_ref_id", "cfd_round", "carrier", "contracted_mw")
        missing = [column for column in required if column not in (reader.fieldnames or [])]
        if missing:
            raise ContractedCohortError(f"{table_path} is missing columns {missing}")
        for record in reader:
            ref_text = (record.get("repd_ref_id") or "").strip()
            round_id = (record.get("cfd_round") or "").strip()
            if not ref_text or not round_id:
                continue
            cost_row = carrier_to_cost_row.get((record.get("carrier") or "").strip())
            if cost_row is None:
                continue
            try:
                weight = float(record.get("contracted_mw") or 0.0)
            except ValueError as exc:
                raise ContractedCohortError(
                    f"crosswalk row {ref_text}/{round_id} has a non-numeric contracted_mw"
                ) from exc
            if weight <= 0:
                continue
            ids = tuple(
                part.strip() for part in (record.get("cfd_ids") or "").replace(";", ",").split(",") if part.strip()
            )
            known = [contracts[contract_id] for contract_id in ids if contract_id in contracts]
            segment = (record.get("cfd_technology") or "").strip()
            if not segment:
                segment = next(
                    (SEGMENT_BY_REGISTER_TECHNOLOGY[item.technology_type] for item in known
                     if item.technology_type in SEGMENT_BY_REGISTER_TECHNOLOGY),
                    STRIKE_TECHNOLOGY_BY_COST_ROW[cost_row],
                )
            entry = merged.setdefault(int(ref_text), {})
            key = (round_id, segment)
            if key not in entry:
                entry[key] = [0.0, [], [], (record.get("source") or "").strip()]
            entry[key][0] += weight
            entry[key][1].extend(ids)
            entry[key][2].extend(item.status for item in known)
    return {
        ref_id: tuple(
            ContractSlice(
                round_id=round_id,
                strike_technology=segment,
                weight_mw=round(float(payload[0]), 4),
                contract_ids=tuple(payload[1]),
                statuses=tuple(payload[2]),
                source=payload[3],
            )
            for (round_id, segment), payload in sorted(entry.items())
        )
        for ref_id, entry in merged.items()
    }


def apply_statuses(
    slices: Iterable[ContractSlice], statuses: Mapping[str, str]
) -> tuple[ContractSlice, ...]:
    """Re-stamp each slice with a ``{contract_id: status}`` mapping, overriding what it carried."""
    stamped = []
    for item in slices:
        known = tuple(statuses[contract_id] for contract_id in item.contract_ids if contract_id in statuses)
        stamped.append(
            ContractSlice(
                round_id=item.round_id,
                strike_technology=item.strike_technology,
                weight_mw=item.weight_mw,
                contract_ids=item.contract_ids,
                statuses=known if known else item.statuses,
                source=item.source,
            )
        )
    return tuple(stamped)


# --------------------------------------------------------------------------------------------------
# Project assessment
# --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PricedSlice:
    """A contract slice with the published price that settles it and its round's contract term."""

    slice: ContractSlice
    segment: SegmentPrice
    term_years: int
    note: str = ""


@dataclass(frozen=True)
class Assessment:
    """How one REPD project's fixed revenue was identified, and whether it can be priced."""

    project: RepdProject
    operator: Optional[str]
    quality: str
    reason: str
    cost_row: Optional[str]
    slices: tuple[PricedSlice, ...] = ()
    dropped_slices: tuple[ContractSlice, ...] = ()
    strike_2024: Optional[float] = None
    strike_min_2024: Optional[float] = None
    strike_max_2024: Optional[float] = None
    terms: tuple[int, ...] = ()
    segments: tuple[str, ...] = ()
    rounds: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def is_priced(self) -> bool:
        """Whether the project carries an identified fixed strike and can be re-priced."""
        return self.quality in (EXACT, ROUND_AVERAGE, BLENDED) and self.strike_2024 is not None

    @property
    def price_rows_used(self) -> int:
        """The number of published price rows behind the assignment."""
        return sum(len(item.segment.rows) for item in self.slices)

    @property
    def strike_sources(self) -> str:
        """The notices behind every slice, de-duplicated."""
        seen: list[str] = []
        for item in self.slices:
            for source in item.segment.source.split("|"):
                if source and source not in seen:
                    seen.append(source)
        return "|".join(seen)

    @property
    def terms_label(self) -> str:
        """The contract terms behind the assignment, ascending."""
        return "|".join(str(term) for term in self.terms)


def _ambiguous_round_label(round_label: str) -> bool:
    """Whether a REPD round label names more than one allocation round."""
    return "&" in round_label or "+" in round_label or "," in round_label


def _merge_prices(items: Sequence[PricedSlice]) -> tuple[float, float, float]:
    """Capacity-weighted mean, minimum and maximum of the slices' prices, 2024 real prices."""
    total = sum(item.slice.weight_mw for item in items)
    weights = [item.slice.weight_mw / total for item in items]
    mean = sum(weight * item.segment.price_2024 for weight, item in zip(weights, items))
    minimum = sum(weight * item.segment.minimum_2024 for weight, item in zip(weights, items))
    maximum = sum(weight * item.segment.maximum_2024 for weight, item in zip(weights, items))
    return mean, minimum, maximum


def _resolve_price_key(
    round_id: str,
    segment: str,
    repd_round: str,
    prices: Mapping[tuple[str, str], SegmentPrice],
) -> Optional[tuple[tuple[str, str], str]]:
    """The published (round, segment) row set that prices one slice, with two documented fallbacks.

    The contract-level tables do not use the strike table's round vocabulary exactly, so two reconciliations
    are needed and both are recorded rather than silent:

    * **Round label.** The LCCC register files AR7a solar and onshore awards as "Allocation Round 7", and
      AR7 published no onshore or solar prices at all (it was an offshore-only round; the strike table and
      the contract table both carry onshore and solar only under AR7a). A slice whose register round has no
      price for its segment is therefore priced on AR7a; any other mismatch is priced on the round REPD
      records for the site.
    * **Segment.** AR3 published no generic ``onshore`` price: its onshore-family pot was
      ``remote_island_wind``, and the register labels those contracts ``Remote Island Wind``. Where the
      generic segment has no row, the remote-island row is used and the fallback is stated.

    Neither fallback invents a price: each either matches an existing published row or returns ``None`` so
    the project is reported unpriced.
    """
    if (round_id, segment) in prices:
        return (round_id, segment), ""
    if round_id == "AR7" and segment in ("onshore", "solar") and ("AR7a", segment) in prices:
        return ("AR7a", segment), (
            f"register round AR7 published no {segment} award; the AR7a {segment} price applies"
        )
    if round_id != repd_round and (repd_round, segment) in prices:
        return (repd_round, segment), (
            f"contract round {round_id} publishes no {segment} price; priced on the REPD round {repd_round}"
        )
    if segment == "onshore":
        for candidate in dict.fromkeys((round_id, repd_round)):
            if (candidate, "remote_island_wind") in prices:
                return (candidate, "remote_island_wind"), (
                    f"no generic {segment} price for {candidate}; the round published only the remote-island segment"
                )
    return None


def assess_project(
    project: RepdProject,
    *,
    prices: Mapping[tuple[str, str], SegmentPrice],
    terms: Mapping[str, int],
    slices_by_ref: Optional[Mapping[int, Sequence[ContractSlice]]] = None,
    operator: Optional[str] = None,
    ambiguous_identification: Optional[str] = None,
) -> Assessment:
    """Identify the fixed strike a project's contracts pay, and say how well identified it is.

    Rules, in order:

    1. A bucket outside ``committed``/``consented`` is out of scope and never priced.
    2. A project whose contracts a contract-level source reaches but cannot attribute to it (a name key
       shared by several sites) is reported as ``ambiguous_identification`` rather than priced on a guess.
    3. A project the contract crosswalk or the name matcher reaches is priced on its own contract slices; a
       slice whose segment has no audited cost row (floating) or no published price makes the project
       unpriced. Contract-level identification also settles a REPD round label that names two rounds.
    4. Otherwise a REPD round label naming more than one round (``AR6 & AR7a``) is refused as ambiguous.
    5. Otherwise the project is priced on its REPD round and the generic segment for its technology.
    6. More than one slice, or more than one published row, is an approximation and is labelled so. A
       single slice settled by a single published row is ``exact``.

    Args:
        project: the REPD row.
        prices: published prices indexed by (round, segment).
        terms: each round's contract term.
        slices_by_ref: contract slices by REPD ``ref_id``; empty when the crosswalk is not loaded.
        operator: the REPD operator name, when the extract carries one.
        ambiguous_identification: the reason a contract-level source reached this site but cannot attribute
            a contract to it, when one exists.

    Returns:
        The assessment, including the reason a project could not be priced.
    """
    base = dict(project=project, operator=operator, cost_row=project.cost_row, reason="", quality=UNPRICED_SEGMENT)
    if project.cost_row is None:
        identified = tuple(slices_by_ref.get(project.ref_id, ())) if slices_by_ref else ()
        if identified and all(item.is_terminated for item in identified):
            return Assessment(
                **{
                    **base,
                    "quality": TERMINATED,
                    "reason": "every identified contract on the site is recorded as Terminated by the LCCC register",
                    "dropped_slices": identified,
                }
            )
        reason = (
            "floating offshore wind: no audited cost row"
            if project.technology_type == pipeline_screen.FLOATING_LABEL
            else "no audited cost row"
        )
        return Assessment(**{**base, "quality": UNPRICED_SEGMENT, "reason": reason, "dropped_slices": identified})
    if project.bucket not in IN_SCOPE_BUCKETS:
        return Assessment(**{**base, "quality": OUT_OF_SCOPE, "reason": f"REPD status bucket {project.bucket!r}"})
    if not project.cfd_round:
        return Assessment(**{**base, "quality": UNPRICED_SEGMENT, "reason": "no CfD round recorded"})
    if ambiguous_identification:
        return Assessment(
            **{**base, "quality": AMBIGUOUS_IDENTIFICATION, "reason": ambiguous_identification}
        )

    candidate_slices = tuple(slices_by_ref.get(project.ref_id, ())) if slices_by_ref else ()
    if not candidate_slices and _ambiguous_round_label(project.cfd_round):
        return Assessment(
            **{
                **base,
                "quality": AMBIGUOUS_ROUND,
                "reason": f"REPD round label {project.cfd_round!r} names more than one allocation round and "
                "no contract-level source settles it",
            }
        )

    dropped = tuple(item for item in candidate_slices if item.is_terminated)
    candidate_slices = tuple(item for item in candidate_slices if not item.is_terminated)
    if dropped and not candidate_slices:
        return Assessment(
            **{
                **base,
                "quality": TERMINATED,
                "reason": "every identified contract on the site is recorded as Terminated by the LCCC register",
                "dropped_slices": dropped,
            }
        )
    live = tuple(item for item in candidate_slices if item.is_live)
    if live and len(live) == len(candidate_slices):
        return Assessment(
            **{
                **base,
                "quality": LIVE_CONTRACT,
                "reason": "every identified contract on the site is recorded as Live by the LCCC register: an "
                "operating asset, which this pre-FID test does not price",
                "dropped_slices": dropped + live,
            }
        )
    if live:
        dropped = dropped + live
        candidate_slices = tuple(item for item in candidate_slices if not item.is_live)
    if candidate_slices:
        slices = candidate_slices
        identified = "crosswalk"
    else:
        slices = (
            ContractSlice(
                round_id=project.cfd_round,
                strike_technology=STRIKE_TECHNOLOGY_BY_COST_ROW[project.cost_row],
                weight_mw=project.capacity_mw,
                contract_ids=(),
                statuses=(),
                source="REPD round label; no contract-level identification",
            ),
        )
        identified = "repd_round"

    notes: list[str] = []
    if dropped:
        notes.append(
            "some contract slices dropped as Terminated or Live (LCCC register): "
            + ", ".join(f"{item.round_id}/{item.strike_technology} {item.weight_mw:.1f} MW" for item in dropped)
        )
    if identified == "repd_round":
        notes.append("strike taken from the REPD round label; no contract-level identification for this site")
    if (
        project.cost_row == "Offshore wind"
        and (project.country or "").strip().lower() == "scotland"
        and "offshore_scotland" not in {item.strike_technology for item in slices}
    ):
        notes.append(
            "Scottish offshore: AR7 published a separate Scottish tranche price, and no contract-level "
            "source identifies this site as a tranche holder; geography alone does not assign the segment"
        )

    unpriced = [item.strike_technology for item in slices if item.strike_technology not in COST_ROW_BY_STRIKE_TECHNOLOGY]
    if unpriced:
        reasons = [UNPRICED_STRIKE_TECHNOLOGIES.get(segment, "no audited cost row") for segment in unpriced]
        return Assessment(
            **{
                **base,
                "quality": UNPRICED_SEGMENT,
                "reason": f"{', '.join(unpriced)}: {reasons[0]}",
                "dropped_slices": dropped,
                "segments": tuple(item.strike_technology for item in slices),
                "notes": tuple(notes),
            }
        )

    priced: list[PricedSlice] = []
    missing: list[str] = []
    missing_terms: list[str] = []
    for item in slices:
        resolved = _resolve_price_key(item.round_id, item.strike_technology, project.cfd_round, prices)
        if resolved is None:
            missing.append(f"{item.round_id}/{item.strike_technology}")
            continue
        key, note = resolved
        if key[0] not in terms:
            missing_terms.append(key[0])
            continue
        if note:
            notes.append(note)
        priced.append(
            PricedSlice(
                slice=item,
                segment=prices[key],
                term_years=int(terms[key[0]]),
                note=note,
            )
        )
    if missing or missing_terms:
        reason = []
        if missing:
            reason.append(f"no published clearing price for {', '.join(missing)}")
        if missing_terms:
            reason.append(f"no contract term recorded for round(s) {sorted(set(missing_terms))}")
        return Assessment(
            **{
                **base,
                "quality": NO_PUBLISHED_PRICE,
                "reason": "; ".join(reason),
                "dropped_slices": dropped,
                "segments": tuple(item.strike_technology for item in slices),
                "notes": tuple(notes),
            }
        )

    mean, minimum, maximum = _merge_prices(priced)
    if len(priced) > 1:
        quality = BLENDED
    elif priced[0].segment.is_single_row:
        quality = EXACT
    else:
        quality = ROUND_AVERAGE

    return Assessment(
        project=project,
        operator=operator,
        cost_row=project.cost_row,
        quality=quality,
        reason="",
        slices=tuple(priced),
        dropped_slices=dropped,
        strike_2024=round(mean, 4),
        strike_min_2024=round(minimum, 4),
        strike_max_2024=round(maximum, 4),
        terms=tuple(sorted({item.term_years for item in priced})),
        segments=tuple(sorted({item.segment.technology for item in priced})),
        rounds=tuple(sorted({item.segment.round_id for item in priced})),
        notes=tuple(notes),
    )


def assess_population(
    extract: pipeline_screen.RepdExtract,
    *,
    strike_rows: Optional[Sequence[StrikePriceRow]] = None,
    terms: Optional[Mapping[str, int]] = None,
    slices_by_ref: Optional[Mapping[int, Sequence[ContractSlice]]] = None,
    operators: Optional[Mapping[int, str]] = None,
    contract_rows: Optional[Sequence[ContractTableRow]] = None,
    identify_by_name: bool = True,
) -> tuple[Assessment, ...]:
    """Assess every REPD project in the three priceable technologies that holds a CfD round.

    Delivered, withdrawn and planning schemes are assessed too -- with ``OUT_OF_SCOPE`` -- so that the
    exclusions table carries their capacity rather than dropping them silently.

    Unless ``slices_by_ref`` is supplied, the population is identified from the curated crosswalk and then
    from an unambiguous name match against the LCCC register and the contract table, so a terminated
    contract and a tranche-held contract are both visible even where the crosswalk has no row.

    Args:
        extract: the REPD extract to assess.
        strike_rows: the published strike rows; loaded when omitted.
        terms: each round's contract term; loaded when omitted.
        slices_by_ref: contract slices by ``ref_id``; the full identification is run when omitted.
        operators: the REPD operator name by ``ref_id``.
        contract_rows: the contract table's rows; loaded when the name matcher runs.
        identify_by_name: whether to run the name matcher when ``slices_by_ref`` is omitted.
    """
    rows = strike_rows if strike_rows is not None else load_strike_rows()
    prices = segment_prices(rows)
    round_terms = terms if terms is not None else load_round_terms()
    ambiguity: Mapping[int, str] = {}
    if slices_by_ref is None:
        register = load_contract_register()
        crosswalk_slices = load_contract_slices(register=register)
        identified: dict[int, Sequence[ContractSlice]] = dict(crosswalk_slices)
        if identify_by_name:
            table_rows = contract_rows if contract_rows is not None else load_contract_table()
            named, ambiguity = identify_contracts_by_name(
                extract,
                register=register,
                contract_rows=table_rows,
                exclude_ref_ids=crosswalk_slices.keys(),
            )
            for ref_id, items in named.items():
                identified.setdefault(ref_id, items)
        raw_slices: Mapping[int, Sequence[ContractSlice]] = identified
    else:
        raw_slices = slices_by_ref
    names = operators if operators is not None else {}
    return tuple(
        assess_project(
            project,
            prices=prices,
            terms=round_terms,
            slices_by_ref=raw_slices,
            operator=names.get(project.ref_id),
            ambiguous_identification=ambiguity.get(project.ref_id),
        )
        for project in extract.projects
        if (project.cost_row in TECHNOLOGIES or project.technology_type == pipeline_screen.FLOATING_LABEL)
        and project.is_contracted
    )


def load_operators(extract: pipeline_screen.RepdExtract) -> dict[int, str]:
    """The REPD operator name for each reference id, read from the extract ``load_repd`` was built from.

    ``REPD`` does not expose the operator on :class:`pipeline_screen.RepdProject`, and a project-level
    attribution is worth one extra column read rather than a second copy of the register.
    """
    try:
        frame = pl.read_parquet(extract.source_file, columns=["ref_id", "operator"])
    except (pl.exceptions.ColumnNotFoundError, FileNotFoundError):
        return {}
    return {
        int(row["ref_id"]): str(row["operator"]).strip()
        for row in frame.iter_rows(named=True)
        if row.get("operator")
    }


# --------------------------------------------------------------------------------------------------
# Required revenue
# --------------------------------------------------------------------------------------------------


@lru_cache(maxsize=None)
def _grid_rows(
    technologies: tuple[str, ...],
    terms: tuple[int, ...],
    debt_rates: tuple[float, ...],
    discounts: tuple[float, ...],
    model_year: int,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> tuple[tuple, ...]:
    """The required tariff at every (technology, term, rate, discount), solved once per process.

    The cost of a solve is the engine's, not the pipeline's: within a (technology, term, rate, discount)
    cell every project shares one required tariff, so the grid is the expensive object and a project row is
    a lookup. Caching it keeps the CLI, the tests and any notebook from paying for the same 132 solves.
    """
    cost_rows = cost_basis.load_cost_rows()
    input_table = cfd_inputs.load_cfd_inputs()
    records: list[tuple] = []
    for technology in technologies:
        for term in terms:
            cohort = pipeline_screen.Cohort(cost_row=technology, bucket="reprice", capacity_mw=0.0, projects=0)
            priced = pipeline_screen.price_cohort(
                cohort, model_year=model_year, term_years=term, merchant_price_per_mwh=merchant_price_per_mwh,
                cost_rows=cost_rows, input_table=input_table,
            )
            merchant = round(float(priced.assumptions.merchant_price_per_mwh), 2)
            for discount in discounts:
                guess = 40.0
                for rate in debt_rates:
                    assumptions = priced.assumptions.model_copy(
                        update={"cost_of_debt": float(rate), "green_discount_bps": float(discount)}
                    )
                    tariff = calculate_lcoe(assumptions, LCOE_guess=guess)
                    guess = tariff
                    records.append(
                        (
                            technology,
                            int(term),
                            float(rate),
                            float(discount),
                            round(float(tariff), 4),
                            merchant,
                            round(priced.cost_row.capex_power_gbp_per_kw, 2),
                            round(priced.inputs.expected_load_factor, 4),
                            round(priced.inputs.use_of_system_gbp_per_kw_year, 2),
                            priced.cost_row.source,
                            priced.cost_row.source_page,
                        )
                    )
    return tuple(records)


def required_tariff_grid(
    *,
    technologies: Sequence[str] = TECHNOLOGIES,
    terms: Sequence[int] = (15, 20),
    debt_rates: Sequence[float] = DEBT_RATES,
    discounts: Sequence[float] = GREEN_DISCOUNTS_BPS,
    model_year: int = MODEL_YEAR,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> pl.DataFrame:
    """The audited-basis required tariff for every technology, contract term and financing point."""
    records = _grid_rows(
        tuple(technologies), tuple(int(term) for term in terms), tuple(float(rate) for rate in debt_rates),
        tuple(float(discount) for discount in discounts), int(model_year), merchant_price_per_mwh,
    )
    return pl.DataFrame(
        records,
        schema={
            "technology": pl.Utf8,
            "contract_term_years": pl.Int64,
            "debt_rate": pl.Float64,
            "green_discount_bps": pl.Float64,
            "required_tariff_gbp_per_mwh": pl.Float64,
            "merchant_price_gbp_per_mwh": pl.Float64,
            "capex_gbp_per_kw": pl.Float64,
            "load_factor": pl.Float64,
            "use_of_system_gbp_per_kw_year": pl.Float64,
            "cost_source": pl.Utf8,
            "cost_source_page": pl.Utf8,
        },
        orient="row",
    )


def reprice(
    assessments: Sequence[Assessment],
    *,
    grid: Optional[pl.DataFrame] = None,
    debt_rates: Optional[Sequence[float]] = None,
    discounts: Optional[Sequence[float]] = None,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> pl.DataFrame:
    """Price every identified project against its own fixed strike at each financing point.

    A project whose contracts were let in more than one round has more than one term, and the required
    tariff is taken as the contract-weighted mean across them; the terms are reported per project so that
    blend is visible.

    Args:
        assessments: the assessed population; unpriced projects are skipped.
        grid: a pre-solved tariff grid. When omitted the full R2 grid is solved with
            ``merchant_price_per_mwh``; a grid passed in carries its own merchant prices.
        debt_rates: the borrowing costs to report; defaults to the grid's own axis, so a caller cannot ask
            for a rate the grid has not priced.
        discounts: the policy doses to report; defaults to the grid's own axis.

    Returns:
        One row per (project, debt rate, green discount) with the required tariff, the fixed strike, the
        headroom in GBP/MWh and per cent, and whether the required revenue clears the fixed strike.

    Raises:
        ContractedCohortError: if the grid has no cell for a (technology, term, rate, discount) the
            population needs. Silently skipping the project would understate the priced capacity.
    """
    table = grid if grid is not None else required_tariff_grid(merchant_price_per_mwh=merchant_price_per_mwh)
    rates = tuple(float(rate) for rate in (debt_rates if debt_rates is not None else sorted(set(table["debt_rate"].to_list()))))
    doses = tuple(
        float(dose) for dose in (discounts if discounts is not None else sorted(set(table["green_discount_bps"].to_list())))
    )
    if not rates or not doses:
        raise ContractedCohortError("reprice needs at least one debt rate and one discount")
    lookups = {
        (row["technology"], int(row["contract_term_years"]), float(row["debt_rate"]), float(row["green_discount_bps"])): row
        for row in table.iter_rows(named=True)
    }
    records = []
    for assessment in assessments:
        if not assessment.is_priced or assessment.cost_row is None:
            continue
        weights = [item.slice.weight_mw for item in assessment.slices]
        total = sum(weights)
        strike = float(assessment.strike_2024)  # type: ignore[arg-type]
        try:
            cost_source = lookups[
                (assessment.cost_row, assessment.slices[0].term_years, rates[0], doses[0])
            ]["cost_source"]
        except KeyError:
            raise ContractedCohortError(
                f"the tariff grid has no {assessment.cost_row!r} cell at {rates[0]} and δ={doses[0]}"
            ) from None
        post_fid = assessment.project.bucket == "committed"
        for rate in rates:
            for discount in doses:
                if post_fid and discount > 0.0:
                    # No green discount on post-financial-close capacity (audit finding D-M6): its financing is
                    # done, so a discount is a transfer to shareholders, not a bankability effect.
                    continue
                required = 0.0
                merchant = 0.0
                for weight, item in zip(weights, assessment.slices):
                    key = (assessment.cost_row, item.term_years, float(rate), float(discount))
                    try:
                        entry = lookups[key]
                    except KeyError:
                        raise ContractedCohortError(
                            f"the tariff grid has no {key} cell; pass a grid that covers the population"
                        ) from None
                    required += (weight / total) * float(entry["required_tariff_gbp_per_mwh"])
                    merchant += (weight / total) * float(entry.get("merchant_price_gbp_per_mwh") or 0.0)
                headroom = strike - required
                records.append(
                    {
                        "ref_id": assessment.project.ref_id,
                        "site_name": assessment.project.site_name,
                        "operator": assessment.operator,
                        "country": assessment.project.country,
                        "region": assessment.project.region,
                        "technology": assessment.cost_row,
                        "repd_status": assessment.project.status,
                        "bucket": assessment.project.bucket,
                        "cfd_round": assessment.project.cfd_round,
                        "strike_segments": "|".join(assessment.segments),
                        "contract_terms": assessment.terms_label,
                        "strike_assignment": assessment.quality,
                        "capacity_mw": round(assessment.project.capacity_mw, 2),
                        "contracted_capacity_mw": round(total, 2),
                        "capacity_basis": (
                            "contract_slices"
                            if any(item.slice.contract_ids for item in assessment.slices)
                            else "repd_site"
                        ),
                        "strike_gbp_per_mwh_2024": round(strike, 2),
                        "strike_min_2024": round(float(assessment.strike_min_2024 or strike), 2),
                        "strike_max_2024": round(float(assessment.strike_max_2024 or strike), 2),
                        "price_rows_used": assessment.price_rows_used,
                        "debt_rate": float(rate),
                        "bank_rate": round(float(rate) - CREDIT_SPREAD, 6),
                        "green_discount_bps": float(discount),
                        "required_tariff_gbp_per_mwh": round(required, 2),
                        "merchant_price_gbp_per_mwh": round(merchant, 2),
                        "headroom_gbp_per_mwh": round(headroom, 2),
                        "headroom_pct": round(headroom / strike * 100.0, 2),
                        "clears_fixed_strike": bool(required <= strike),
                        "strike_source": assessment.strike_sources,
                        "cost_source": cost_source,
                        "notes": "; ".join(assessment.notes),
                    }
                )
    return pl.DataFrame(records)


# --------------------------------------------------------------------------------------------------
# Aggregation and reporting
# --------------------------------------------------------------------------------------------------


def reconcile_repd_contract_capacity(extract: pipeline_screen.RepdExtract) -> pl.DataFrame:
    """R2's contracted population, recomputed from the register rather than restated.

    R2 publishes consented contracted capacity by technology (12 offshore, 260 solar, 53 onshore, 27.62 GW)
    and committed contracted capacity by technology (7 offshore, 52 solar, 19 onshore) without printing a
    committed total. Those rows sum to 11.84 + 2.01 + 1.70 = 15.55 GW, which is the figure this module
    publishes and the figure any record built on it must use. The consented rows reproduce R2's 27.62 GW
    exactly.
    """
    frame = pipeline_screen.gw_by_bucket(extract.projects)
    contracted = frame.filter(pl.col("contract") == "contracted")
    records = []
    for bucket in IN_SCOPE_BUCKETS:
        subset = contracted.filter(pl.col("bucket") == bucket)
        by_technology = {row["technology"]: row["capacity_gw"] for row in subset.iter_rows(named=True)}
        projects = {row["technology"]: row["projects"] for row in subset.iter_rows(named=True)}
        for technology in TECHNOLOGIES:
            records.append(
                {
                    "bucket": bucket,
                    "technology": technology,
                    "projects": int(projects.get(technology, 0)),
                    "capacity_gw": float(by_technology.get(technology, 0.0)),
                }
            )
        records.append(
            {
                "bucket": bucket,
                "technology": "All three",
                "projects": int(sum(projects.values())),
                "capacity_gw": round(sum(by_technology.values()), 2),
            }
        )
    return pl.DataFrame(records)


def round_capacity_check(
    assessments: Sequence[Assessment], *, strike_rows: Optional[Sequence[StrikePriceRow]] = None
) -> pl.DataFrame:
    """Each round's published capacity against the REPD site capacity that carries its label.

    The two are not the same object and the difference is the weight attached to every per-cohort figure.
    A published row states the **contracted** capacity its clearing price covered. REPD states a site's
    **nameplate** capacity and one round label per site, so a partly-contracted scheme (Berwick Bank's
    1,380 MW tranche against a 4,100 MW site) or a site with contracts in two rounds (Hornsea 3) widens the
    gap. The check is published so that a cohort GW is read as REPD capacity, not as contracted capacity.
    """
    rows = strike_rows if strike_rows is not None else load_strike_rows()
    published: dict[tuple[str, str], float] = {}
    for row in published_rows(rows):
        cost_row = COST_ROW_BY_STRIKE_TECHNOLOGY.get(row.technology)
        if cost_row is None or row.capacity_mw is None:
            continue
        key = (row.round_id, cost_row)
        published[key] = published.get(key, 0.0) + float(row.capacity_mw)

    repd: dict[tuple[str, str], float] = {}
    projects: dict[tuple[str, str], int] = {}
    for item in assessments:
        if not item.is_priced:
            continue
        key = (str(item.project.cfd_round), str(item.cost_row))
        repd[key] = repd.get(key, 0.0) + item.project.capacity_mw
        projects[key] = projects.get(key, 0) + 1

    records = []
    for key in sorted(set(published) | set(repd)):
        covered = published.get(key)
        named = repd.get(key)
        records.append(
            {
                "cfd_round": key[0],
                "technology": key[1],
                "projects": int(projects.get(key, 0)),
                "repd_site_gw": round((named or 0.0) / 1000.0, 3),
                "published_round_gw": None if covered is None else round(covered / 1000.0, 3),
                "difference_gw": None if covered is None or named is None else round((named - covered) / 1000.0, 3),
                "difference_pct": None if not covered or named is None else round((named - covered) / covered * 100.0, 1),
            }
        )
    return pl.DataFrame(records)


def exclusions_table(assessments: Sequence[Assessment]) -> pl.DataFrame:
    """Capacity outside the priced result, by reason, with the projects it holds."""
    records = []
    for assessment in assessments:
        if assessment.is_priced:
            continue
        records.append(
            {
                "category": assessment.quality,
                "technology": assessment.cost_row or assessment.project.technology_type,
                "bucket": assessment.project.bucket,
                "repd_status": assessment.project.status,
                "cfd_round": assessment.project.cfd_round,
                "ref_id": assessment.project.ref_id,
                "site_name": assessment.project.site_name,
                "capacity_mw": round(assessment.project.capacity_mw, 2),
                "reason": assessment.reason,
            }
        )
    if not records:
        return pl.DataFrame(
            schema={
                "category": pl.Utf8, "technology": pl.Utf8, "bucket": pl.Utf8, "repd_status": pl.Utf8,
                "cfd_round": pl.Utf8, "ref_id": pl.Int64, "site_name": pl.Utf8, "capacity_mw": pl.Float64,
                "reason": pl.Utf8,
            }
        )
    return pl.DataFrame(records)


def exclusions_summary(frame: pl.DataFrame) -> pl.DataFrame:
    """The exclusions aggregated to GW by category, technology and bucket."""
    if frame.is_empty():
        return frame
    return (
        frame.group_by("category", "technology", "bucket")
        .agg(pl.len().alias("projects"), (pl.col("capacity_mw").sum() / 1000.0).round(3).alias("capacity_gw"))
        .sort("category", "technology", "bucket")
    )


def assignment_summary(assessments: Sequence[Assessment]) -> pl.DataFrame:
    """Contracted capacity by how well its strike was identified -- the coverage the record must state."""
    records = []
    for cost_row in (*TECHNOLOGIES, pipeline_screen.FLOATING_LABEL):
        for bucket in IN_SCOPE_BUCKETS:
            subset = [
                a
                for a in assessments
                if (a.cost_row or a.project.technology_type) == cost_row
                and a.project.bucket == bucket
                and a.project.is_contracted
            ]
            if not subset:
                continue
            for quality in (
                EXACT,
                ROUND_AVERAGE,
                BLENDED,
                AMBIGUOUS_ROUND,
                AMBIGUOUS_IDENTIFICATION,
                TERMINATED,
                LIVE_CONTRACT,
                UNPRICED_SEGMENT,
                NO_PUBLISHED_PRICE,
            ):
                chosen = [a for a in subset if a.quality == quality]
                if not chosen:
                    continue
                records.append(
                    {
                        "technology": cost_row,
                        "bucket": bucket,
                        "strike_assignment": quality,
                        "projects": len(chosen),
                        "capacity_gw": round(sum(a.project.capacity_mw for a in chosen) / 1000.0, 3),
                        "contracted_gw": round(
                            sum(
                                (sum(item.slice.weight_mw for item in a.slices) if a.slices else 0.0)
                                for a in chosen
                            )
                            / 1000.0,
                            3,
                        ),
                    }
                )
    return pl.DataFrame(records)


def priced_contracted_gw(assessments: Sequence[Assessment]) -> float:
    """Contracted capacity of the priced population, summed over contract slices (the headline figure).

    REPD site capacity overstates it where a site's capacity exceeds its contracts (audit finding D-M6).
    """
    return sum(sum(item.slice.weight_mw for item in a.slices) for a in assessments if a.is_priced) / 1000.0


def priced_site_gw(assessments: Sequence[Assessment]) -> float:
    """REPD site capacity of the priced population, reported beside the contracted capacity."""
    return sum(a.project.capacity_mw for a in assessments if a.is_priced) / 1000.0


def cohort_summary(frame: pl.DataFrame, *, debt_rate: float = REFERENCE_DEBT_RATE, discount_bps: float = 0.0) -> pl.DataFrame:
    """Contracted capacity by round, technology and status at one financing point.

    The required tariff is a property of (technology, term), not of the project, so the capacity-weighted
    mean is the same for every project in a cohort; the table reports it per cohort alongside the
    capacity-weighted fixed strike and the share of contracted GW that clears.
    """
    selection = frame.filter((pl.col("debt_rate") == float(debt_rate)) & (pl.col("green_discount_bps") == float(discount_bps)))
    if selection.is_empty():
        raise ContractedCohortError(f"no rows at debt rate {debt_rate} and δ={discount_bps}")
    records = []
    keys = (
        selection.select("cfd_round", "technology", "bucket")
        .unique(maintain_order=True)
        .sort("cfd_round", "technology", "bucket")
        .iter_rows(named=True)
    )
    for key in keys:
        subset = selection.filter(
            (pl.col("cfd_round") == key["cfd_round"])
            & (pl.col("technology") == key["technology"])
            & (pl.col("bucket") == key["bucket"])
        )
        weight = subset["capacity_mw"].sum()
        if weight <= 0:
            continue
        records.append(
            {
                "cfd_round": key["cfd_round"],
                "technology": key["technology"],
                "bucket": key["bucket"],
                "projects": subset.height,
                "capacity_mw": round(float(weight), 1),
                "contracted_capacity_mw": round(float(subset["contracted_capacity_mw"].sum()), 1),
                "contract_terms": "|".join(sorted({str(term) for term in subset["contract_terms"].to_list()})),
                "strike_assignment": "|".join(sorted(set(subset["strike_assignment"].to_list()))),
                "strike_weighted_2024": round(float((subset["strike_gbp_per_mwh_2024"] * subset["capacity_mw"]).sum() / weight), 2),
                "strike_min_2024": round(float(subset["strike_min_2024"].min()), 2),
                "strike_max_2024": round(float(subset["strike_max_2024"].max()), 2),
                "required_tariff_weighted": round(float((subset["required_tariff_gbp_per_mwh"] * subset["capacity_mw"]).sum() / weight), 2),
                "headroom_gbp_per_mwh": round(float((subset["headroom_gbp_per_mwh"] * subset["capacity_mw"]).sum() / weight), 2),
                "headroom_pct": round(float((subset["headroom_pct"] * subset["capacity_mw"]).sum() / weight), 2),
                "clearing_mw": round(float(subset.filter(pl.col("clears_fixed_strike"))["capacity_mw"].sum()), 1),
                "clearing_share_pct": round(float(subset.filter(pl.col("clears_fixed_strike"))["capacity_mw"].sum() / weight * 100.0), 1),
                "debt_rate": float(debt_rate),
                "bank_rate": round(float(debt_rate) - CREDIT_SPREAD, 5),
                "green_discount_bps": float(discount_bps),
            }
        )
    return pl.DataFrame(records)


def clearing_by_rate(
    frame: pl.DataFrame, *, discount_bps: float = 0.0, buckets: Optional[Sequence[str]] = None
) -> pl.DataFrame:
    """Contracted GW whose required revenue clears its fixed strike, at each borrowing cost.

    Capacity is the contracted capacity (contract slices), the headline basis; the REPD site capacity of the
    same projects is reported beside it (audit finding D-M6). ``buckets`` restricts the population, e.g. to
    ``("consented",)`` when comparing with a green-discount column, which committed capacity does not carry.
    """
    selection = frame.filter(pl.col("green_discount_bps") == float(discount_bps))
    if buckets is not None:
        selection = selection.filter(pl.col("bucket").is_in(list(buckets)))
    records = []
    for rate in sorted(set(selection["debt_rate"].to_list())):
        subset = selection.filter(pl.col("debt_rate") == rate)
        total = float(subset["contracted_capacity_mw"].sum())
        clearing = float(subset.filter(pl.col("clears_fixed_strike"))["contracted_capacity_mw"].sum())
        records.append(
            {
                "debt_rate": float(rate),
                "bank_rate": round(float(rate) - CREDIT_SPREAD, 5),
                "green_discount_bps": float(discount_bps),
                "total_gw": round(total / 1000.0, 2),
                "clearing_gw": round(clearing / 1000.0, 2),
                "clearing_share_pct": round(clearing / total * 100.0, 1) if total else None,
                "site_total_gw": round(float(subset["capacity_mw"].sum()) / 1000.0, 2),
            }
        )
    return pl.DataFrame(records)


def required_tariff_at(
    technology: str,
    term_years: int,
    debt_rate: float,
    *,
    model_year: int = MODEL_YEAR,
    include_insurance: bool = True,
    engine_overrides: Optional[Mapping[str, object]] = None,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> float:
    """The audited-basis required tariff for one (technology, term, debt rate) cell.

    A convenience for one-off points outside the R2 grid (the zero-debt floor, for instance). It solves the
    same pipeline the grid does, so it cannot disagree with it. ``include_insurance=False,
    engine_overrides=schema.LEGACY_ENGINE_SETTINGS`` reproduces the figures published before the
    2026-12-09 audit.
    """
    cohort = pipeline_screen.Cohort(cost_row=technology, bucket="reprice", capacity_mw=0.0, projects=0)
    priced = pipeline_screen.price_cohort(
        cohort,
        model_year=model_year,
        term_years=term_years,
        merchant_price_per_mwh=merchant_price_per_mwh,
        include_insurance=include_insurance,
        engine_overrides=engine_overrides,
    )
    return float(
        calculate_lcoe(priced.assumptions.model_copy(update={"cost_of_debt": float(debt_rate), "green_discount_bps": 0.0}))
    )


def non_debt_floor(
    *, terms: Sequence[int] = (15, 20), model_year: int = MODEL_YEAR,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> pl.DataFrame:
    """The required tariff at a zero and a low commercial debt rate, which isolates the non-debt inputs.

    This decomposition matters for reading the gap correctly. A contracted cohort whose required tariff
    exceeds its strike even at a zero debt rate is not failing because money is expensive: it is failing on
    capital cost, load factor or use of system. A zero debt rate is an abstraction, not a policy regime --
    the cost of equity and the geared structure are still in the model -- and it is reported only to locate
    which input is binding.
    """
    records = []
    for technology in TECHNOLOGIES:
        for term in terms:
            records.append(
                {
                    "technology": technology,
                    "contract_term_years": int(term),
                    "required_at_zero_debt": round(required_tariff_at(technology, int(term), 0.0, model_year=model_year, merchant_price_per_mwh=merchant_price_per_mwh), 2),
                    "required_at_two_pct_debt": round(required_tariff_at(technology, int(term), 0.02, model_year=model_year, merchant_price_per_mwh=merchant_price_per_mwh), 2),
                    "required_at_reference_debt": round(
                        required_tariff_at(
                            technology, int(term), REFERENCE_DEBT_RATE, model_year=model_year,
                            merchant_price_per_mwh=merchant_price_per_mwh,
                        ),
                        2,
                    ),
                }
            )
    return pl.DataFrame(records)


def largest_projects(
    frame: pl.DataFrame,
    *,
    limit: int = 15,
    debt_rate: float = REFERENCE_DEBT_RATE,
    discount_bps: float = 0.0,
) -> pl.DataFrame:
    """The largest priced projects at one financing point, with the quality of their strike assignment.

    Only projects with an identified price are eligible: a project priced on a round average still carries
    the range columns, so a reader can see how wide the approximation is before quoting its gap.
    """
    selection = (
        frame.filter((pl.col("debt_rate") == float(debt_rate)) & (pl.col("green_discount_bps") == float(discount_bps)))
        .sort("capacity_mw", descending=True)
        .head(limit)
    )
    return selection.select(
        "site_name", "operator", "country", "technology", "bucket", "cfd_round", "strike_segments",
        "strike_assignment", "capacity_mw", "contract_terms", "strike_gbp_per_mwh_2024", "strike_min_2024",
        "strike_max_2024", "required_tariff_gbp_per_mwh", "headroom_gbp_per_mwh", "headroom_pct",
        "clears_fixed_strike",
    )


def rate_profile(
    frame: pl.DataFrame, *, round_id: str, technology: str, discount_bps: float = 0.0
) -> pl.DataFrame:
    """One cohort's clearing share at every borrowing cost on the grid.

    The required tariff is a property of (technology, term) rather than of the project, so a cohort's share
    moves in steps as its constituent assignments cross. The table shows the steps rather than a fitted
    curve, which is the same convention as R2.
    """
    selection = frame.filter(
        (pl.col("cfd_round") == round_id)
        & (pl.col("technology") == technology)
        & (pl.col("green_discount_bps") == float(discount_bps))
    )
    if selection.is_empty():
        raise ContractedCohortError(f"no rows for {round_id}/{technology} at δ={discount_bps}")
    records = []
    for rate in sorted(set(selection["debt_rate"].to_list())):
        subset = selection.filter(pl.col("debt_rate") == rate)
        total = float(subset["capacity_mw"].sum())
        clearing = float(subset.filter(pl.col("clears_fixed_strike"))["capacity_mw"].sum())
        records.append(
            {
                "debt_rate": float(rate),
                "bank_rate": round(float(rate) - CREDIT_SPREAD, 5),
                "capacity_mw": round(total, 1),
                "clearing_mw": round(clearing, 1),
                "clearing_share_pct": round(clearing / total * 100.0, 1) if total else None,
                "required_tariff_gbp_per_mwh": round(
                    float((subset["required_tariff_gbp_per_mwh"] * subset["capacity_mw"]).sum() / total), 2
                )
                if total
                else None,
                "strike_gbp_per_mwh_2024": round(
                    float((subset["strike_gbp_per_mwh_2024"] * subset["capacity_mw"]).sum() / total), 2
                )
                if total
                else None,
            }
        )
    return pl.DataFrame(records)


def write_outputs(
    directory: Optional[Path] = None,
    *,
    assessments: Optional[Sequence[Assessment]] = None,
    grid: Optional[pl.DataFrame] = None,
    merchant_price_per_mwh: MerchantInput = MERCHANT_CASE,
) -> list[Path]:
    """Write the rerunnable CSV set and return the paths written."""
    root = Path(directory) if directory is not None else Path(__file__).resolve().parent / RESULTS_RELATIVE_PATH
    root.mkdir(parents=True, exist_ok=True)
    extract = pipeline_screen.load_repd()
    assessments = tuple(assessments) if assessments is not None else assess_population(
        extract, operators=load_operators(extract)
    )
    frame = reprice(assessments, grid=grid, merchant_price_per_mwh=merchant_price_per_mwh)
    assignments = pl.DataFrame(
        [
            {
                "ref_id": a.project.ref_id,
                "site_name": a.project.site_name,
                "technology": a.cost_row,
                "bucket": a.project.bucket,
                "repd_round": a.project.cfd_round,
                "strike_assignment": a.quality,
                "capacity_mw": round(a.project.capacity_mw, 2),
                "slice_round": item.slice.round_id,
                "slice_segment": item.slice.strike_technology,
                "slice_weight_mw": round(item.slice.weight_mw, 2),
                "slice_contract_ids": ";".join(item.slice.contract_ids),
                "slice_contract_status": ";".join(item.slice.statuses),
                "slice_source": item.slice.source,
                "price_2024": round(item.segment.price_2024, 2),
                "price_2024_origin": item.segment.price_2024_origins,
                "price_min_2024": round(item.segment.minimum_2024, 2),
                "price_max_2024": round(item.segment.maximum_2024, 2),
                "price_rows": len(item.segment.rows),
                "delivery_years": item.segment.delivery_years,
                "price_source": item.segment.source,
            }
            for a in assessments
            if a.is_priced
            for item in a.slices
        ]
    )
    exclusions = exclusions_table(assessments)
    paths = {
        "project_repricing": root / "project_repricing.csv",
        "strike_assignments": root / "strike_assignments.csv",
        "cohort_summary": root / "cohort_summary.csv",
        "assignment_coverage": root / "assignment_coverage.csv",
        "exclusions": root / "exclusions.csv",
        "reconciliation": root / "reconciliation.csv",
        "clearing_by_rate": root / "clearing_by_rate.csv",
        "round_capacity_check": root / "round_capacity_check.csv",
    }
    frame.write_csv(paths["project_repricing"])
    assignments.write_csv(paths["strike_assignments"])
    cohort_summary(frame).write_csv(paths["cohort_summary"])
    assignment_summary(assessments).write_csv(paths["assignment_coverage"])
    exclusions.write_csv(paths["exclusions"])
    reconcile_repd_contract_capacity(extract).write_csv(paths["reconciliation"])
    pl.concat(
        [
            clearing_by_rate(frame).with_columns(pl.lit("all_in_scope").alias("scope")),
            clearing_by_rate(frame, buckets=("consented",)).with_columns(pl.lit("consented").alias("scope")),
            clearing_by_rate(frame, discount_bps=250.0, buckets=("consented",)).with_columns(
                pl.lit("consented").alias("scope")
            ),
        ]
    ).write_csv(paths["clearing_by_rate"])
    round_capacity_check(assessments).write_csv(paths["round_capacity_check"])
    return list(paths.values())


def _merchant_text(merchant_price_per_mwh: MerchantInput) -> str:
    """The merchant basis for both contract terms the test prices (15 years for AR1-AR6, 20 for AR7)."""
    lives = pipeline_screen.economic_lives()
    if not isinstance(merchant_price_per_mwh, str) or merchant_prices.CASES.get(merchant_price_per_mwh) is None:
        return merchant_prices.describe(merchant_price_per_mwh, model_year=MODEL_YEAR, lives=lives)
    rows = merchant_prices.case_table(merchant_price_per_mwh, model_year=MODEL_YEAR, lives=lives)
    prices = "; ".join(
        f"{row['technology']} {row['contract_term_years']}-year term {row['merchant_price_gbp_per_mwh']:.2f} "
        f"from {row['first_merchant_year']}"
        for row in rows
    )
    return (
        merchant_prices.describe(merchant_price_per_mwh, model_year=MODEL_YEAR, lives=lives, term_years=20)
        + f". By term: {prices} GBP/MWh"
    )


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
    *, assessments: Optional[Sequence[Assessment]] = None, merchant_price_per_mwh: MerchantInput = MERCHANT_CASE
) -> str:
    """Render the re-pricing test as markdown tables, so a published table cannot drift from the model."""
    extract = pipeline_screen.load_repd()
    pool = tuple(assessments) if assessments is not None else assess_population(extract, operators=load_operators(extract))
    frame = reprice(pool, merchant_price_per_mwh=merchant_price_per_mwh)
    blocks = [
        f"REPD extract: `{extract.source_file}` ({extract.register_rows:,} GB rows)",
        "",
        "**Reconciliation of R2's contracted population (GW)**",
        _table(
            reconcile_repd_contract_capacity(extract),
            ("bucket", "technology", "projects", "capacity_gw"),
            ("Bucket", "Technology", "Projects", "GW"),
        ),
        "",
        "**Strike-assignment coverage of contracted capacity (GW)**",
        _table(
            assignment_summary(pool),
            ("technology", "bucket", "strike_assignment", "projects", "capacity_gw", "contracted_gw"),
            ("Technology", "Bucket", "Assignment", "Projects", "REPD GW", "Contracted GW"),
        ),
        "",
        "**Excluded capacity by reason**",
        _table(
            exclusions_summary(exclusions_table(pool)),
            ("category", "technology", "bucket", "projects", "capacity_gw"),
            ("Category", "Technology", "Bucket", "Projects", "GW"),
        ),
        "",
        (
            "Engine: CPI-indexed strike at 2.0% CPI under nominal rates; closure when the post-term merchant "
            "margin is negative; post-tax CFADS; DESNZ-basis insurance (audit 2026-12-09). Merchant tail "
            f"(2026-12-13): {_merchant_text(merchant_price_per_mwh)}. Committed "
            "(post-financial-close) capacity carries no green-discount rows. Priced contracted capacity "
            f"(contract slices): {priced_contracted_gw(pool):.2f} GW; REPD site capacity of the same projects: "
            f"{priced_site_gw(pool):.2f} GW."
        ),
        "",
        "**Re-pricing at the reference borrowing cost (7.00% debt, 2024 real GBP/MWh)**",
        _table(
            cohort_summary(frame),
            (
                "cfd_round", "technology", "bucket", "projects", "capacity_mw", "contract_terms",
                "strike_assignment", "strike_weighted_2024", "required_tariff_weighted",
                "headroom_gbp_per_mwh", "headroom_pct", "clearing_share_pct",
            ),
            (
                "Round", "Technology", "Bucket", "Projects", "MW", "Term", "Assignment", "Strike",
                "Required", "Headroom", "Headroom %", "Clears %",
            ),
        ),
        "",
        "**Published round capacity against the REPD site capacity that carries the round label (GW)**",
        _table(
            round_capacity_check(pool),
            ("cfd_round", "technology", "projects", "repd_site_gw", "published_round_gw", "difference_gw", "difference_pct"),
            ("Round", "Technology", "Projects", "REPD site GW", "Published round GW", "Difference GW", "Difference %"),
        ),
        "",
        "**Contracted GW clearing its own strike across the borrowing-cost grid, all in-scope capacity, δ = 0**",
        _table(
            clearing_by_rate(frame),
            ("debt_rate", "bank_rate", "total_gw", "clearing_gw", "clearing_share_pct", "site_total_gw"),
            ("Debt rate", "Bank Rate", "Contracted GW", "Clearing GW", "Share", "REPD site GW"),
        ),
        "",
        "**Consented (pre-FID) contracted GW clearing its own strike, δ = 0 and δ = 250** (a discount on a "
        "fixed strike is a transfer to shareholders unless the strike is rebased; committed capacity carries "
        "no δ)",
        _table(
            clearing_by_rate(frame, buckets=("consented",)).join(
                clearing_by_rate(frame, discount_bps=250.0, buckets=("consented",)),
                on="debt_rate",
                suffix="_delta250",
            ),
            (
                "debt_rate", "bank_rate", "total_gw", "clearing_gw", "clearing_share_pct",
                "clearing_gw_delta250", "clearing_share_pct_delta250",
            ),
            ("Debt rate", "Bank Rate", "Contracted GW", "Clearing GW (δ=0)", "Share (δ=0)", "Clearing GW (δ=250)", "Share (δ=250)"),
        ),
        "",
        "**The AR7 offshore cohort against its own fixed strike, by borrowing cost**",
        _table(
            rate_profile(frame, round_id="AR7", technology="Offshore wind"),
            (
                "debt_rate", "bank_rate", "capacity_mw", "strike_gbp_per_mwh_2024",
                "required_tariff_gbp_per_mwh", "clearing_share_pct",
            ),
            ("Debt rate", "Bank Rate", "MW", "Strike", "Required", "Clears %"),
        ),
        "",
        "**The non-debt floor: required tariff at a zero commercial debt rate, δ = 0**",
        _table(
            non_debt_floor(merchant_price_per_mwh=merchant_price_per_mwh),
            ("technology", "contract_term_years", "required_at_zero_debt", "required_at_two_pct_debt", "required_at_reference_debt"),
            ("Technology", "Term", "At 0.00% debt", "At 2.00% debt", "At 7.00% debt"),
        ),
        "",
        "**The largest priced projects at the reference borrowing cost (7.00% debt, δ = 0)**",
        _table(
            largest_projects(frame),
            (
                "site_name", "operator", "country", "technology", "bucket", "cfd_round",
                "strike_segments", "strike_assignment", "capacity_mw", "contract_terms",
                "strike_gbp_per_mwh_2024", "strike_min_2024", "strike_max_2024",
                "required_tariff_gbp_per_mwh", "headroom_gbp_per_mwh", "headroom_pct",
            ),
            (
                "Project", "Operator", "Country", "Technology", "Status", "Round", "Segment",
                "Assignment", "MW", "Term", "Strike", "Strike min", "Strike max", "Required",
                "Headroom", "Headroom %",
            ),
        ),
    ]
    return "\n".join(blocks)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "contracted cohorts")
    parser.add_argument("--write", action="store_true", help="write the CSV set under data/results/contracted_cohorts/")
    parser.add_argument("--markdown", action="store_true", help="print the markdown report")
    parser.add_argument("--directory", type=Path, default=None, help="output directory for --write")
    parser.add_argument(
        "--merchant-case", choices=sorted(merchant_prices.CASES), default=MERCHANT_CASE,
        help="post-contract merchant case (merchant_prices.py); 'zero' reproduces results before 2026-12-13",
    )
    args = parser.parse_args(argv)
    if args.write:
        for path in write_outputs(args.directory, merchant_price_per_mwh=args.merchant_case):
            print(path)
    if args.markdown or not args.write:
        print(markdown_report(merchant_price_per_mwh=args.merchant_case))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
