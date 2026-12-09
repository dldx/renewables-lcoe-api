"""Rate-sweep harness: breakeven tariff, gearing and WACC across borrowing cost and green discount.

This is the Green Rates deliverable recorded as R1 in
`green-rates/openwiki/modelling/capacity-expansion-sequencing-decision.md`: the campaign's interest-rate
claim is established at project level first, because a financing mechanism is better evidenced by a
financing model than by a least-cost system planner.

**Two levers, kept distinct.**

* ``cost_of_debt`` is the commercial borrowing cost. It is moved directly, or derived from a policy rate
  with :func:`cost_of_debt_from_bank_rate` using an explicit, documented credit spread.
* ``green_discount_bps`` is the Green Term Funding Scheme discount. It is a **discount to the debt rate**,
  applied in :func:`schema.RenewableProjectAssumptions.effective_cost_of_debt` and then passed through
  gearing and the tax shield. It is *not* a direct subtraction from WACC. At 250 bps with 70-80% gearing
  the WACC effect is 1.31-2.00 percentage points, not 2.50; the campaign's architecture document's own
  "1.8 to 2.2 percentage points" is a pass-through, and the PyPSA-GB overlay's direct subtraction is the
  outlier. See the sequencing decision, section 4.1.

**Costs come from the audited table, never from the engine's built-in defaults.** Every row is re-priced
through :mod:`cost_basis` first, and each output row carries the table's ``source`` column so a published
number can be traced to the document that sets it.

**This is not a forecast.** The output is the breakeven tariff at which post-tax equity IRR equals the
hurdle rate for a given financing structure. It answers "what revenue does this asset need to be
financeable at this cost of money", not "what will the auction clear".

Usage::

    .venv/bin/python rate_sweep.py --markdown
    .venv/bin/python rate_sweep.py --technology "Offshore wind" --markdown
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

import polars as pl

import cost_basis
from cost_basis import AppliedCostBasis, CostRow
from model import calculate_cashflow_for_renewable_project, calculate_lcoe
from schema import (
    BESS4HourAssumptions,
    OffshoreWindAssumptions,
    OnshoreWindAssumptions,
    RenewableProjectAssumptions,
    UKLargeScaleSolarAssumptions,
)

#: Credit spread over the policy rate implied by the engine's own UK calibration: offshore wind carries
#: ``cost_of_debt = 0.0625`` at a Bank Rate regime of 4.5%-5.25%, i.e. roughly 1.0-1.75 points, while the
#: PyPSA-GB overlay's derivation uses senior debt near 7.5% at the same policy rate. 2.5 points is the
#: upper end of that band and is stated as an assumption, not a measurement: override it explicitly when
#: the campaign adopts a specific spread.
#: Sources: schema.py OffshoreWindAssumptions; green-rates openwiki/modelling/pypsa-gb-campaign-bridge.md
#: section 3.3.
DEFAULT_CREDIT_SPREAD = 0.025

#: Borrowing-cost grid in decimal form: 4.5% to 9.0% covers a 2.0%-6.5% policy-rate regime at the
#: default spread above. The grid is over borrowing cost, not over Bank Rate, so no regime label is
#: implied by a row.
DEFAULT_DEBT_RATES = (0.045, 0.0525, 0.06, 0.0675, 0.075, 0.0825, 0.09)

#: The campaign's policy doses: 0 is the control, 200-250 bps are the architecture document's range,
#: 100 bps is included as an intermediate dose.
DEFAULT_GREEN_DISCOUNTS_BPS = (0.0, 100.0, 200.0, 250.0)

#: The technology set the audited table and the engine both price, mapped to the assumption class whose
#: non-cost behaviour (efficiency, cycles, charging cost) it should inherit.
SUPPORTED_TECHNOLOGIES: Mapping[str, type[RenewableProjectAssumptions]] = {
    "Offshore wind": OffshoreWindAssumptions,
    "Onshore wind": OnshoreWindAssumptions,
    "Solar PV": UKLargeScaleSolarAssumptions,
    "Lithium batteries": BESS4HourAssumptions,
}


def assumption_for(row_name: str, cost_rows: Mapping[str, CostRow]) -> AppliedCostBasis:
    """Build the re-priced assumption set for an audited table row.

    The financing fields come from the assumption class's UK calibration; only the physical costs are
    replaced. Storage rows must match the table's duration, which :mod:`cost_basis` enforces.
    """
    cls = SUPPORTED_TECHNOLOGIES.get(row_name)
    if cls is None:
        raise cost_basis.CostBasisError(f"no assumption class for {row_name!r}")
    return cost_basis.apply_cost_basis(cls(), technology=row_name, cost_rows=cost_rows)


def cost_of_debt_from_bank_rate(
    bank_rate: float, credit_spread: float = DEFAULT_CREDIT_SPREAD
) -> float:
    """Commercial borrowing cost implied by a policy rate and an explicit credit spread."""
    if credit_spread < 0:
        raise ValueError(f"credit_spread must be non-negative, got {credit_spread}")
    return bank_rate + credit_spread


@dataclass(frozen=True)
class SweepSpec:
    """The grid to sweep and the reference point used for percentage changes."""

    debt_rates: Sequence[float] = DEFAULT_DEBT_RATES
    green_discounts_bps: Sequence[float] = DEFAULT_GREEN_DISCOUNTS_BPS
    reference_debt_rate: float = 0.06

    def validate(self) -> "SweepSpec":
        if not self.debt_rates:
            raise ValueError("debt_rates must not be empty")
        if any(rate <= 0 for rate in self.debt_rates):
            raise ValueError(f"debt_rates must be positive, got {self.debt_rates}")
        if any(bps < 0 for bps in self.green_discounts_bps):
            raise ValueError(f"green_discounts_bps must be non-negative, got {self.green_discounts_bps}")
        if self.reference_debt_rate <= 0:
            raise ValueError("reference_debt_rate must be positive")
        return self


def sweep_technology(
    applied: AppliedCostBasis, spec: SweepSpec = SweepSpec()
) -> pl.DataFrame:
    """Sweep one technology across the borrowing-cost and green-discount grid.

    Args:
        applied: the re-priced assumption set, with its audited row and provenance.
        spec: the grid and the reference point for percentage changes.

    Returns:
        One row per (borrowing cost, green discount), carrying the breakeven tariff, the solved gearing,
        the tax-adjusted WACC and the change against the same technology's undiscounted reference case.

    Raises:
        ValueError: if the reference case cannot be priced, which would make every change meaningless.
    """
    spec.validate()
    base = applied.assumptions
    reference = base.model_copy(
        update={"cost_of_debt": spec.reference_debt_rate, "green_discount_bps": 0.0}
    )
    try:
        reference_tariff = calculate_lcoe(reference)
    except (AssertionError, ValueError) as exc:
        raise ValueError(
            f"reference case for {applied.row.technology!r} at a {spec.reference_debt_rate:.4f} debt rate "
            f"cannot be priced: {exc}"
        ) from exc

    records = []
    for debt_rate in spec.debt_rates:
        for discount in spec.green_discounts_bps:
            project = base.model_copy(
                update={"cost_of_debt": float(debt_rate), "green_discount_bps": float(discount)}
            )
            tariff = calculate_lcoe(project)
            _, _, _, solved = calculate_cashflow_for_renewable_project(
                project, tariff, return_model=True, errors="ignore"
            )
            records.append(
                {
                    "technology": applied.row.technology,
                    "capex_gbp_per_kw": round(applied.capex_per_kw_total, 2),
                    "economic_life_years": applied.row.life_years,
                    "debt_rate": float(debt_rate),
                    "green_discount_bps": float(discount),
                    "effective_debt_rate": round(project.effective_cost_of_debt, 6),
                    "gearing_pct": round((solved.debt_pct_of_capital_cost or 0.0) * 100.0, 1),
                    "wacc_pct": round((solved.tax_adjusted_WACC or 0.0) * 100.0, 2),
                    "breakeven_tariff_gbp_per_mwh": round(tariff, 2),
                    "delta_vs_reference_pct": round((tariff - reference_tariff) / reference_tariff * 100.0, 2),
                    "source": applied.row.source,
                }
            )
    return pl.DataFrame(records)


def sweep_all(
    spec: SweepSpec = SweepSpec(), technologies: Optional[Iterable[str]] = None
) -> pl.DataFrame:
    """Sweep every supported technology the audited table prices.

    Args:
        spec: the grid to sweep.
        technologies: optional subset of audited table row names.

    Returns:
        The concatenated sweep, one row per technology and grid point.

    Raises:
        cost_basis.CostBasisError: if no requested technology has both a table row and an assumption class.
    """
    rows = cost_basis.load_cost_rows()
    wanted = list(technologies) if technologies is not None else [
        name for name in SUPPORTED_TECHNOLOGIES if name in rows
    ]
    frames = []
    rejected: list[str] = []
    for name in wanted:
        try:
            applied = assumption_for(name, rows)
        except cost_basis.CostBasisError:
            rejected.append(name)
            continue
        frames.append(sweep_technology(applied, spec))
    if not frames:
        raise cost_basis.CostBasisError(
            f"no requested technology could be priced; rejected {rejected}. "
            f"Available rows: {sorted(rows)}"
        )
    return pl.concat(frames)


def delta_requirement(
    sweep: pl.DataFrame, debt_rate: float, target_tariff: float
) -> pl.DataFrame:
    """The smallest green discount that brings a technology under a tariff cap at a borrowing cost.

    This is the shape of the campaign's headline claim: how much policy discount a cohort needs to be
    financeable at an observed or administered strike price.

    Args:
        sweep: output of :func:`sweep_technology` or :func:`sweep_all`.
        debt_rate: the borrowing cost to evaluate.
        target_tariff: the reference price the cohort must clear, in the sweep's currency per MWh.

    Returns:
        Per technology: the tariff without the discount, the tariff at the largest discount, and the
        smallest offered discount that clears the target (null if none does).
    """
    at_rate = sweep.filter(pl.col("debt_rate") == debt_rate)
    if at_rate.is_empty():
        raise ValueError(f"debt_rate {debt_rate} is not in the sweep")
    records = []
    for technology in at_rate["technology"].unique(maintain_order=True):
        group = at_rate.filter(pl.col("technology") == technology).sort("green_discount_bps")
        undiscounted = group.filter(pl.col("green_discount_bps") == 0.0)
        clears = group.filter(pl.col("breakeven_tariff_gbp_per_mwh") <= target_tariff)
        records.append(
            {
                "technology": technology,
                "debt_rate": debt_rate,
                "target_tariff": target_tariff,
                "tariff_without_discount": (
                    float(undiscounted["breakeven_tariff_gbp_per_mwh"][0]) if not undiscounted.is_empty() else None
                ),
                "smallest_sufficient_discount_bps": (
                    float(clears["green_discount_bps"].min()) if not clears.is_empty() else None
                ),
                "bankable_without_policy": (
                    bool(
                        not undiscounted.is_empty()
                        and float(undiscounted["breakeven_tariff_gbp_per_mwh"][0]) <= target_tariff
                    )
                ),
            }
        )
    return pl.DataFrame(records)


def implied_use_of_system_per_kw_year(
    assumptions: RenewableProjectAssumptions,
    target_tariff: float,
    *,
    upper_bound: float = 1000.0,
) -> Optional[float]:
    """The use-of-system charge that would make the breakeven tariff hit ``target_tariff``.

    This is a **measurement, not a calibration**. It answers "if the only missing cost were use of system,
    how large would it have to be to reproduce this observed clearing price?" -- so a residual gap can be
    attributed or shown to be implausible, instead of being tuned away by editing CAPEX or the load factor.

    Args:
        assumptions: the priced assumption set, including its revenue horizon.
        target_tariff: the observed or administered price to reproduce, in GBP/MWh.
        upper_bound: the largest charge to consider, GBP/kW/year.

    Returns:
        The implied charge in GBP/kW/year, or ``None`` if the target cannot be reached within the bound
        (which means model inputs other than use of system must explain the gap).
    """
    from scipy.optimize import brentq

    def residual(charge: float) -> float:
        priced = assumptions.model_copy(update={"use_of_system_per_kw_year": float(charge)})
        return calculate_lcoe(priced) - float(target_tariff)

    if residual(0.0) >= 0.0:
        # The model already meets or exceeds the target before any use-of-system charge.
        return 0.0
    if residual(upper_bound) < 0.0:
        return None
    return float(brentq(residual, 0.0, upper_bound, xtol=1e-6))


def explain_gap(
    assumptions: RenewableProjectAssumptions,
    references: Sequence[tuple[str, float, Optional[int]]],
    *,
    debt_rate: float,
) -> pl.DataFrame:
    """Attribute a calibration gap to the contract term, and measure what remains.

    Args:
        assumptions: base assumption set (financing included); its revenue horizon is overridden per row.
        references: ``(label, target_tariff, horizon_years)`` triples -- for example observed CfD rounds,
            with the contract term each was let on.
        debt_rate: the borrowing cost at which to price, so a comparison is never made across regimes.

    Returns:
        One row per reference: the tariff with and without the contract term, the life-amortised gap, the
        gap remaining once the term is modelled, and the use-of-system charge that would close it.
    """
    life_tariff = calculate_lcoe(assumptions.model_copy(update={"cost_of_debt": debt_rate}))
    records = []
    for label, target, horizon in references:
        contracted = assumptions.model_copy(
            update={"cost_of_debt": debt_rate, "revenue_horizon_years": horizon, "merchant_price_per_mwh": 0.0}
        )
        tariff = calculate_lcoe(contracted)
        records.append(
            {
                "reference": label,
                "target_tariff": float(target),
                "contract_term_years": horizon,
                "tariff_life_amortised": round(life_tariff, 2),
                "tariff_with_contract_term": round(tariff, 2),
                "gap_life_amortised_pct": round((life_tariff - target) / target * 100.0, 1),
                "gap_with_contract_term_pct": round((tariff - target) / target * 100.0, 1),
                "implied_use_of_system_gbp_per_kw_year": (
                    None
                    if (implied := implied_use_of_system_per_kw_year(contracted, target)) is None
                    else round(implied, 1)
                ),
            }
        )
    return pl.DataFrame(records)


def implied_capex_per_kw(
    assumptions: RenewableProjectAssumptions, target_tariff: float, *, upper_bound: float = 20_000.0
) -> Optional[float]:
    """The CAPEX that would make the breakeven tariff hit ``target_tariff``.

    The companion measurement to :func:`implied_use_of_system_per_kw_year`: together they show whether a
    residual gap is attributable to a plausible cost omission or implies an implausible CAPEX vintage.
    """
    from scipy.optimize import brentq

    def residual(capex: float) -> float:
        priced = assumptions.model_copy(update={"capital_expenditure_per_kw": float(capex)})
        return calculate_lcoe(priced) - float(target_tariff)

    current = float(assumptions.capital_expenditure_per_kw)
    if residual(current) >= 0.0:
        return current
    if residual(upper_bound) < 0.0:
        return None
    return float(brentq(residual, current, upper_bound, xtol=1e-6))


def _markdown(frame: pl.DataFrame) -> str:
    """Render a sweep as a compact markdown table with grouped columns."""
    lines = ["| Technology | Debt rate | Green discount (bps) | WACC | Gearing | Breakeven tariff | vs reference |",
             "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in frame.iter_rows(named=True):
        lines.append(
            f"| {row['technology']} | {row['debt_rate']:.2%} | {row['green_discount_bps']:.0f} | "
            f"{row['wacc_pct']:.2f}% | {row['gearing_pct']:.1f}% | "
            f"£{row['breakeven_tariff_gbp_per_mwh']:.2f}/MWh | {row['delta_vs_reference_pct']:+.2f}% |"
        )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__ and __doc__.splitlines()[0])
    parser.add_argument("--technology", action="append", help="audited table row name; repeatable")
    parser.add_argument("--reference-debt-rate", type=float, default=0.06)
    parser.add_argument("--csv", action="store_true", help="write CSV instead of markdown")
    parser.add_argument("--markdown", action="store_true", help="write a markdown table")
    args = parser.parse_args(argv)

    spec = SweepSpec(reference_debt_rate=args.reference_debt_rate).validate()
    frame = sweep_all(spec, technologies=args.technology)
    if args.csv:
        print(frame.write_csv())
    else:
        print(_markdown(frame))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
