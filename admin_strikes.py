"""Administrative strike prices: the ceiling a CfD auction is legally allowed to pay.

An administrative strike price (ASP) is the cap the Secretary of State sets for a technology before an
allocation round. It is the right hurdle for a bankability screen, and a clearing price is not: a project
whose required revenue exceeds the ASP cannot recover its costs from any price the auction may pay, so it
does not bid (this is the AR5 failure mechanism). A clearing price, by contrast, is the outcome of
competition among projects that already clear their own costs -- it says nothing about the projects that
stayed out.

The values are read from the campaign's audited table:

    <PyPSA-GB checkout>/data/market/lccc/cfd_administrative_strike_prices.csv

Each row names the notice it comes from, the table within it, and the URL. The ASPs are published in
whichever price base the round used, so this module also normalises them to **2024 real prices**, the base
of the audited cost table (`technology_costs.csv`, ``price_year = 2024``). A comparison across price bases
would otherwise be meaningless.

**Price base.** ASPs are statutory values in a constant price base: AR5 is published in 2012 prices, AR8 in
2024 prices. The 2012-to-2024 factor is **1.39343**, fixed by four pairs DESNZ publishes in both bases in
the AR7 results (offshore 65.45 -> 91.20; floating 155.37 -> 216.49; AR7a solar 46.82 -> 65.23; AR7a
onshore 51.85 -> 72.24). It agrees with ONS CPI D7BT (1.3886) to within 0.35 per cent. The same constant is
carried by the green-rates auction model (``models/cfd_auction.py``) and the API
(``LCCC_CPI_MULTIPLIER_2024``); a divergence between them is a defect, not a modelling choice.

Usage::

    strikes = load_admin_strikes()
    asp_2024("AR8", "offshore", strikes)   # 113.00
    asp_2024("AR5", "offshore", strikes)   # 61.31 (44.00 in 2012 prices)
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from cost_basis import CostBasisError, find_in_checkouts

#: The campaign's administrative strike price table, relative to a checkout root.
ASP_RELATIVE_PATH = Path("data") / "market" / "lccc" / "cfd_administrative_strike_prices.csv"

#: Environment variable naming the table directly.
ASP_ENV_VAR = "GREEN_RATES_ADMIN_STRIKES"

#: 2012-to-2024 CPI factor, fixed by DESNZ's published pairs (see the module docstring).
CPI_2012_TO_2024 = 1.39343

#: Price bases the table is allowed to carry, and how each is moved to 2024 prices.
SUPPORTED_PRICE_YEARS = (2012, 2024)

_REQUIRED_COLUMNS = (
    "cfd_round",
    "technology",
    "asp_gbp_per_mwh",
    "price_year",
    "source",
    "source_page",
    "status",
)


class AdminStrikeError(CostBasisError):
    """An administrative strike price could not be established from the audited table."""


@dataclass(frozen=True)
class AdminStrike:
    """One published ASP, with the notice that fixes it."""

    round_id: str
    technology: str
    asp_gbp_per_mwh: float
    price_year: int
    source: str
    source_page: str
    url: str
    status: str
    note: str

    @property
    def asp_2024(self) -> float:
        """The cap in 2024 real prices, the base of the audited cost table."""
        return to_2024_prices(self.asp_gbp_per_mwh, self.price_year)

    def provenance(self) -> dict:
        """The strike as a flat, reportable record."""
        return {
            "cfd_round": self.round_id,
            "technology": self.technology,
            "asp_gbp_per_mwh": self.asp_gbp_per_mwh,
            "price_year": self.price_year,
            "asp_gbp_per_mwh_2024": round(self.asp_2024, 2),
            "source": self.source,
            "source_page": self.source_page,
            "url": self.url,
            "status": self.status,
        }


def to_2024_prices(value: float, price_year: int) -> float:
    """Convert a published price to 2024 real terms.

    Raises:
        AdminStrikeError: if ``price_year`` has no sourced deflator here. Defaulting would silently
            misplace a cap by one or more years, which is the error the campaign has already had to correct
            once.
    """
    if price_year == 2024:
        return float(value)
    if price_year == 2012:
        return float(value) * CPI_2012_TO_2024
    raise AdminStrikeError(
        f"no sourced deflator from {price_year} to 2024; the table carries "
        f"{SUPPORTED_PRICE_YEARS}. Add the factor with its primary source first."
    )


def default_strikes_path() -> Path:
    """The ASP table, resolved against the known checkouts or the environment override."""
    explicit = os.environ.get(ASP_ENV_VAR)
    if explicit:
        return Path(explicit).expanduser()
    return find_in_checkouts(ASP_RELATIVE_PATH)


def load_admin_strikes(path: Optional[Path] = None) -> dict[tuple[str, str], AdminStrike]:
    """Read the ASP table into ``{(round_id, technology): AdminStrike}``.

    Raises:
        AdminStrikeError: if the table is missing, lacks a required column, carries a non-numeric or
            non-positive price, or repeats a key.
    """
    table_path = Path(path) if path is not None else default_strikes_path()
    if not table_path.is_file():
        raise AdminStrikeError(f"administrative strike price table not found at {table_path}")

    table: dict[tuple[str, str], AdminStrike] = {}
    with table_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in _REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise AdminStrikeError(f"{table_path} is missing columns {missing}")
        for record in reader:
            round_id = (record.get("cfd_round") or "").strip()
            technology = (record.get("technology") or "").strip()
            if not round_id or not technology:
                raise AdminStrikeError(f"{table_path} has a row with no round or no technology")
            try:
                value = float(record["asp_gbp_per_mwh"])
                price_year = int(float(record["price_year"]))
            except (TypeError, ValueError) as exc:
                raise AdminStrikeError(
                    f"row {round_id!r}/{technology!r} has a non-numeric value: {exc}"
                ) from exc
            if value <= 0:
                raise AdminStrikeError(f"row {round_id!r}/{technology!r} has a non-positive ASP {value}")
            key = (round_id, technology)
            if key in table:
                raise AdminStrikeError(f"{table_path} repeats {key}")
            table[key] = AdminStrike(
                round_id=round_id,
                technology=technology,
                asp_gbp_per_mwh=value,
                price_year=price_year,
                source=(record.get("source") or "").strip(),
                source_page=(record.get("source_page") or "").strip(),
                url=(record.get("url") or "").strip(),
                status=(record.get("status") or "").strip(),
                note=(record.get("note") or "").strip(),
            )

    if not table:
        raise AdminStrikeError(f"{table_path} contains no rows")
    return table


def asp_2024(
    round_id: str, technology: str, table: Optional[Mapping[tuple[str, str], AdminStrike]] = None
) -> float:
    """The administrative strike price for one round and technology, in 2024 real prices."""
    loaded = table if table is not None else load_admin_strikes()
    try:
        return loaded[(round_id, technology)].asp_2024
    except KeyError:
        available = sorted({f"{r}/{t}" for r, t in loaded})
        raise AdminStrikeError(
            f"no administrative strike price for {round_id}/{technology}; available: {available}"
        ) from None


def asp_2024_by_technology(
    round_id: str, table: Optional[Mapping[tuple[str, str], AdminStrike]] = None
) -> dict[str, float]:
    """Every ASP a round publishes, as ``{technology: price in 2024 GBP/MWh}``."""
    loaded = table if table is not None else load_admin_strikes()
    selected = {tech: row.asp_2024 for (rnd, tech), row in loaded.items() if rnd == round_id}
    if not selected:
        rounds = sorted({rnd for rnd, _ in loaded})
        raise AdminStrikeError(f"no administrative strike prices for round {round_id!r}; rounds: {rounds}")
    return selected
