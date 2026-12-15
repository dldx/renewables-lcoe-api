"""Tests for the revenue horizon (contract term plus merchant tail) and use-of-system charges.

These two features exist because a CfD pays its strike for a contract term (15 years in AR4-AR6, 20 in
AR7) rather than for the asset's life, and DESNZ's strike basis includes transmission and connection
charges. Without them the engine's breakeven tariff is not comparable to an observed clearing price.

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
from model import calculate_cashflow_for_renewable_project, calculate_lcoe  # noqa: E402
from schema import LEGACY_ENGINE_SETTINGS, OffshoreWindAssumptions  # noqa: E402


def _audited() -> OffshoreWindAssumptions:
    return cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions


class BackwardCompatibilityTest(unittest.TestCase):
    def test_legacy_settings_reproduce_the_life_amortised_tariff(self) -> None:
        """With no revenue horizon, no use-of-system charge and the legacy engine, R1's 56.43 must reproduce.

        The default engine prices a CPI-indexed strike (audit 2026-12-09, D-C1), so the default answer is
        lower; only the legacy switch reproduces the published figure.
        """
        base = _audited()
        self.assertIsNone(base.revenue_horizon_years)
        self.assertEqual(base.use_of_system_per_kw_year, 0.0)
        self.assertAlmostEqual(calculate_lcoe(base.model_copy(update=LEGACY_ENGINE_SETTINGS)), 56.43, places=2)
        self.assertLess(calculate_lcoe(base), 56.43)


class RevenueHorizonTest(unittest.TestCase):
    def test_contract_term_raises_the_required_tariff(self) -> None:
        base = _audited()
        contracted = base.model_copy(update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 0.0})
        self.assertGreater(calculate_lcoe(contracted), calculate_lcoe(base))

    def test_a_longer_term_lowers_the_required_tariff(self) -> None:
        """AR7's 20-year tenor is the statutory change the campaign cites; it must show as cheaper."""
        base = _audited()
        fifteen = base.model_copy(update={"revenue_horizon_years": 15})
        twenty = base.model_copy(update={"revenue_horizon_years": 20})
        self.assertLess(calculate_lcoe(twenty), calculate_lcoe(fifteen))

    def test_a_merchant_tail_lowers_the_required_tariff(self) -> None:
        base = _audited()
        no_tail = base.model_copy(update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 0.0})
        with_tail = base.model_copy(update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 40.0})
        self.assertLess(calculate_lcoe(with_tail), calculate_lcoe(no_tail))

    def test_the_tariff_switches_off_after_the_horizon(self) -> None:
        """Tariff_per_MWh is nominal: divide by the CPI index to recover the t=0-price tariff.

        The plant is kept running after the term so the merchant price shows in every tail year.
        """
        base = _audited().model_copy(
            update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 25.0, "post_term_operation": "run_at_loss"}
        )
        cashflow, _, tariff, _ = calculate_cashflow_for_renewable_project(
            base, 70.0, return_model=True, errors="ignore"
        )
        frame = cashflow.to_pandas().set_index("Period")
        real = frame["Tariff_per_MWh"] / frame["Price_Index"]
        self.assertAlmostEqual(real[1], tariff)
        self.assertAlmostEqual(real[15], tariff)
        self.assertAlmostEqual(real[16], 25.0)
        self.assertAlmostEqual(real[30], 25.0)

    def test_an_unprofitable_merchant_tail_closes_the_plant(self) -> None:
        """At 25 GBP/MWh offshore cannot cover O&M and use of system, so it closes after the term (D-C2)."""
        base = _audited().model_copy(update={"revenue_horizon_years": 15, "merchant_price_per_mwh": 25.0,
                                             "use_of_system_per_kw_year": 86.7, "capacity_factor": 0.48})
        cashflow, _, _, _ = calculate_cashflow_for_renewable_project(base, 70.0, return_model=True, errors="ignore")
        frame = cashflow.to_pandas().set_index("Period")
        self.assertTrue(frame.loc[15, "Operating"])
        self.assertFalse(frame.loc[16:, "Operating"].any())

    def test_horizon_longer_than_life_is_rejected(self) -> None:
        # Offshore wind's audited economic life is 30 years; a longer revenue horizon is meaningless.
        with self.assertRaises(ValueError):
            OffshoreWindAssumptions(revenue_horizon_years=31)


class UseOfSystemTest(unittest.TestCase):
    def test_use_of_system_raises_the_required_tariff(self) -> None:
        base = _audited()
        charged = base.model_copy(update={"use_of_system_per_kw_year": 20.0})
        self.assertGreater(calculate_lcoe(charged), calculate_lcoe(base))

    def test_use_of_system_appears_as_its_own_annual_cost(self) -> None:
        base = _audited().model_copy(update={"use_of_system_per_kw_year": 20.0, "capacity_mw": 100.0})
        cashflow, _, _, _ = calculate_cashflow_for_renewable_project(base, 70.0, return_model=True, errors="ignore")
        frame = cashflow.to_pandas().set_index("Period")
        # capacity_mw x 1000 kW/MW x GBP/kW/year = 100 x 1000 x 20 = GBP 2,000,000, in the model's 'mn' units,
        # stated in t=0 prices and indexed at CPI in the nominal model.
        self.assertAlmostEqual(frame.loc[1, "Use_Of_System_Costs_mn"] / frame.loc[1, "Price_Index"], 2000.0, places=6)

    def test_zero_charge_leaves_the_answer_unchanged(self) -> None:
        base = _audited()
        self.assertAlmostEqual(
            calculate_lcoe(base.model_copy(update={"use_of_system_per_kw_year": 0.0})),
            calculate_lcoe(base),
            places=9,
        )


class GapDirectionTest(unittest.TestCase):
    """The two features must move the tariff toward, not away from, observed CfD clearing prices."""

    def test_contract_term_moves_offshore_toward_ar6(self) -> None:
        base = _audited()
        life = calculate_lcoe(base)
        fifteen = calculate_lcoe(base.model_copy(update={"revenue_horizon_years": 15}))
        # AR6 cleared 58.87 GBP/MWh in 2012 prices, about 91.20 in 2024 prices.
        ar6_2024 = 91.20
        self.assertGreater(fifteen, life)
        self.assertLess(abs(fifteen - ar6_2024), abs(life - ar6_2024))


if __name__ == "__main__":
    unittest.main()
