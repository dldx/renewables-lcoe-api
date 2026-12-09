"""Tests for the rate-sweep harness.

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
from schema import OffshoreWindAssumptions  # noqa: E402


def _applied():
    return cost_basis.apply_cost_basis(OffshoreWindAssumptions())


class SweepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = rate_sweep.SweepSpec(
            debt_rates=(0.05, 0.07), green_discounts_bps=(0.0, 250.0), reference_debt_rate=0.06
        )
        cls.frame = rate_sweep.sweep_technology(_applied(), cls.spec)

    def test_one_row_per_grid_point(self) -> None:
        self.assertEqual(self.frame.height, 2 * 2)
        self.assertEqual(set(self.frame["technology"]), {"Offshore wind"})

    def test_discount_reduces_the_breakeven_tariff_at_each_rate(self) -> None:
        for rate in (0.05, 0.07):
            at_rate = self.frame.filter((self.frame["debt_rate"] == rate))
            undiscounted = at_rate.filter(at_rate["green_discount_bps"] == 0.0)["breakeven_tariff_gbp_per_mwh"][0]
            discounted = at_rate.filter(at_rate["green_discount_bps"] == 250.0)["breakeven_tariff_gbp_per_mwh"][0]
            with self.subTest(debt_rate=rate):
                self.assertLess(discounted, undiscounted)

    def test_a_higher_debt_rate_raises_the_tariff(self) -> None:
        undiscounted = self.frame.filter(self.frame["green_discount_bps"] == 0.0).sort("debt_rate")
        self.assertLess(
            undiscounted["breakeven_tariff_gbp_per_mwh"][0],
            undiscounted["breakeven_tariff_gbp_per_mwh"][1],
        )

    def test_reference_row_is_zero_change(self) -> None:
        spec = rate_sweep.SweepSpec(debt_rates=(0.06,), green_discounts_bps=(0.0,), reference_debt_rate=0.06)
        frame = rate_sweep.sweep_technology(_applied(), spec)
        self.assertAlmostEqual(frame["delta_vs_reference_pct"][0], 0.0, places=6)

    def test_discount_is_a_pass_through_not_a_direct_wacc_subtraction(self) -> None:
        """250 bps on debt must not move WACC by a full 2.5 points: gearing and tax intervene."""
        row = self.frame.filter(
            (self.frame["debt_rate"] == 0.07) & (self.frame["green_discount_bps"] == 0.0)
        )
        discounted = self.frame.filter(
            (self.frame["debt_rate"] == 0.07) & (self.frame["green_discount_bps"] == 250.0)
        )
        wacc_drop = float(row["wacc_pct"][0]) - float(discounted["wacc_pct"][0])
        self.assertGreater(wacc_drop, 1.0)
        self.assertLess(wacc_drop, 2.5)

    def test_provenance_is_carried_per_row(self) -> None:
        self.assertTrue(all("DESNZ" in source for source in self.frame["source"]))

    def test_effective_rate_tracks_the_discount(self) -> None:
        row = self.frame.filter(
            (self.frame["debt_rate"] == 0.07) & (self.frame["green_discount_bps"] == 250.0)
        )
        self.assertAlmostEqual(float(row["effective_debt_rate"][0]), 0.07 - 0.025, places=9)


class SweepValidationTest(unittest.TestCase):
    def test_negative_discount_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            rate_sweep.SweepSpec(green_discounts_bps=(-100.0,)).validate()

    def test_zero_debt_rate_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            rate_sweep.SweepSpec(debt_rates=(0.0,)).validate()

    def test_bank_rate_helper_uses_the_stated_spread(self) -> None:
        self.assertAlmostEqual(rate_sweep.cost_of_debt_from_bank_rate(0.04), 0.04 + rate_sweep.DEFAULT_CREDIT_SPREAD)
        self.assertAlmostEqual(rate_sweep.cost_of_debt_from_bank_rate(0.04, 0.01), 0.05)


class DeltaRequirementTest(unittest.TestCase):
    def test_reports_the_smallest_sufficient_discount(self) -> None:
        spec = rate_sweep.SweepSpec(debt_rates=(0.08,), green_discounts_bps=(0.0, 100.0, 250.0))
        frame = rate_sweep.sweep_technology(_applied(), spec)
        # A cap above the undiscounted tariff needs no policy intervention.
        permissive = rate_sweep.delta_requirement(frame, 0.08, target_tariff=200.0)
        self.assertTrue(bool(permissive["bankable_without_policy"][0]))

        # A cap below every discounted tariff cannot be cleared at any offered dose.
        impossible = rate_sweep.delta_requirement(frame, 0.08, target_tariff=1.0)
        self.assertFalse(bool(impossible["bankable_without_policy"][0]))
        self.assertIsNone(impossible["smallest_sufficient_discount_bps"][0])


class MultiTechnologyTest(unittest.TestCase):
    def test_all_supported_technologies_price_from_the_table(self) -> None:
        spec = rate_sweep.SweepSpec(debt_rates=(0.06,), green_discounts_bps=(0.0, 250.0))
        frame = rate_sweep.sweep_all(spec)
        self.assertEqual(set(frame["technology"]), {"Offshore wind", "Onshore wind", "Solar PV", "Lithium batteries"})
        self.assertEqual(frame.height, 4 * 2)


if __name__ == "__main__":
    unittest.main()
