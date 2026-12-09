"""Tests for the gap-attribution diagnostics.

`implied_use_of_system_per_kw_year` and `implied_capex_per_kw` measure how large a missing cost would have
to be to reproduce an observed clearing price. They exist so a residual calibration gap is attributed or
shown to be implausible, rather than tuned away by editing inputs until the number matches.

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cost_basis  # noqa: E402
import rate_sweep  # noqa: E402
from model import calculate_lcoe  # noqa: E402
from schema import OffshoreWindAssumptions  # noqa: E402


def _contracted() -> OffshoreWindAssumptions:
    base = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
    return base.model_copy(
        update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 0.0, "cost_of_debt": 0.075}
    )


class ImpliedUseOfSystemTest(unittest.TestCase):
    def test_zero_when_the_model_already_meets_the_target(self) -> None:
        assumptions = _contracted()
        below_model = calculate_lcoe(assumptions) - 10.0
        self.assertEqual(rate_sweep.implied_use_of_system_per_kw_year(assumptions, below_model), 0.0)

    def test_the_implied_charge_reproduces_the_target(self) -> None:
        assumptions = _contracted()
        target = 91.20
        charge = rate_sweep.implied_use_of_system_per_kw_year(assumptions, target)
        self.assertIsNotNone(charge)
        priced = assumptions.model_copy(update={"use_of_system_per_kw_year": charge})
        self.assertAlmostEqual(calculate_lcoe(priced), target, places=2)

    def test_none_when_the_target_is_out_of_reach_within_the_bound(self) -> None:
        self.assertIsNone(
            rate_sweep.implied_use_of_system_per_kw_year(_contracted(), 10_000.0, upper_bound=100.0)
        )

    def test_the_charge_is_positive_and_plausible_for_ar6_conditions(self) -> None:
        """AR6 at 7.5% debt on a 15-year term should need a charge of the right order, not an absurd one."""
        charge = rate_sweep.implied_use_of_system_per_kw_year(_contracted(), 91.20)
        self.assertGreater(charge, 0.0)
        self.assertLess(charge, 150.0)


class ImpliedCapexTest(unittest.TestCase):
    def test_returns_the_current_capex_when_already_at_or_above_target(self) -> None:
        assumptions = _contracted()
        at_or_above = calculate_lcoe(assumptions) - 1.0
        self.assertAlmostEqual(
            rate_sweep.implied_capex_per_kw(assumptions, at_or_above),
            assumptions.capital_expenditure_per_kw,
            places=6,
        )

    def test_the_implied_capex_reproduces_the_target(self) -> None:
        assumptions = _contracted()
        target = 91.20
        capex = rate_sweep.implied_capex_per_kw(assumptions, target)
        self.assertIsNotNone(capex)
        priced = assumptions.model_copy(update={"capital_expenditure_per_kw": capex})
        self.assertAlmostEqual(calculate_lcoe(priced), target, places=2)

    def test_none_when_the_target_needs_more_than_the_bound(self) -> None:
        self.assertIsNone(
            rate_sweep.implied_capex_per_kw(_contracted(), 10_000.0, upper_bound=5_000.0)
        )


class ExplainGapTest(unittest.TestCase):
    def test_reports_both_the_life_and_contract_term_tariffs(self) -> None:
        assumptions = cost_basis.apply_cost_basis(
            OffshoreWindAssumptions(), technology="Offshore wind"
        ).assumptions
        frame = rate_sweep.explain_gap(
            assumptions,
            [("AR6", 91.20, 15), ("AR7", 91.20, 20)],
            debt_rate=0.075,
        )
        self.assertEqual(frame.height, 2)
        row15 = frame.filter(frame["reference"] == "AR6").row(0, named=True)
        row20 = frame.filter(frame["reference"] == "AR7").row(0, named=True)
        self.assertLess(row20["tariff_with_contract_term"], row15["tariff_with_contract_term"])
        # A gap is expressed as (model - target) / target, so both are negative here: modelling the
        # contract term must leave a *smaller* absolute gap than life amortisation did.
        self.assertGreater(
            abs(row15["gap_life_amortised_pct"]), abs(row15["gap_with_contract_term_pct"])
        )

    def test_delta_requirement_rejects_a_rate_outside_the_sweep(self) -> None:
        applied = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind")
        frame = rate_sweep.sweep_technology(applied, rate_sweep.SweepSpec(debt_rates=(0.06,)))
        with self.assertRaises(ValueError):
            rate_sweep.delta_requirement(frame, 0.075, target_tariff=90.0)


if __name__ == "__main__":
    unittest.main()
