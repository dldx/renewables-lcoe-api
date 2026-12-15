"""Tests for the DESNZ load-factor, use-of-system and contract-term inputs.

The values asserted here were verified on 2026-12-09 against the primary publication,
`annex-a-additional-estimates-and-key-assumptions-2025.xlsx`, sheet *Technical and Cost Assumptions*
(row 37 connection and use of system charges, GBP/MW/year; row 4 average net load factor).

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest

import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cfd_inputs  # noqa: E402
import cost_basis  # noqa: E402
from model import calculate_lcoe  # noqa: E402
from schema import (  # noqa: E402
    OffshoreWindAssumptions,
    OnshoreWindAssumptions,
    UKLargeScaleSolarAssumptions,
)


def _table():
    return cfd_inputs.load_cfd_inputs()


class LoadTest(unittest.TestCase):
    def test_values_match_annex_a_row_37_and_row_4(self) -> None:
        table = _table()
        expected = {
            "Offshore wind": (86.7, 0.48),
            "Onshore wind": (17.7, 0.36),
            "Solar PV": (1.6, 0.12),
        }
        for technology, (charge, load_factor) in expected.items():
            row = cfd_inputs.inputs_for(technology, 2025, table)
            with self.subTest(technology=technology):
                self.assertAlmostEqual(row.use_of_system_gbp_per_kw_year, charge)
                self.assertAlmostEqual(row.expected_load_factor, load_factor)
                self.assertEqual(row.term_years, 20)
                self.assertEqual(row.status, "sourced")
                self.assertIn("Annex A", row.source_page)

    def test_load_factor_rises_for_offshore_by_2035(self) -> None:
        row = cfd_inputs.inputs_for("Offshore wind", 2035, _table())
        self.assertAlmostEqual(row.expected_load_factor, 0.49)

    def test_a_later_year_selects_the_latest_earlier_row(self) -> None:
        table = _table()
        self.assertEqual(cfd_inputs.inputs_for("Offshore wind", 2044, table).from_build_year, 2040)
        self.assertEqual(cfd_inputs.inputs_for("Offshore wind", 2029, table).from_build_year, 2025)

    def test_unknown_technology_is_refused(self) -> None:
        with self.assertRaises(cfd_inputs.CfdInputError):
            cfd_inputs.inputs_for("Tidal lagoon", 2025, _table())

    def test_missing_table_is_refused(self) -> None:
        with self.assertRaises(cfd_inputs.CfdInputError):
            cfd_inputs.load_cfd_inputs(Path("/nonexistent/cfd_strike_inputs_2050.csv"))


class ApplyTest(unittest.TestCase):
    def test_inputs_are_applied_to_the_assumption_set(self) -> None:
        base = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
        applied = cfd_inputs.apply_cfd_inputs(base, technology="Offshore wind")
        self.assertAlmostEqual(applied.assumptions.capacity_factor, 0.48)
        self.assertAlmostEqual(applied.assumptions.use_of_system_per_kw_year, 86.7)
        self.assertEqual(applied.assumptions.revenue_horizon_years, 20)

    def test_provenance_names_the_sheet_and_status(self) -> None:
        base = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
        record = cfd_inputs.apply_cfd_inputs(base, technology="Offshore wind").provenance()
        self.assertEqual(record["status"], "sourced")
        self.assertAlmostEqual(record["use_of_system_gbp_per_kw_year"], 86.7)
        self.assertIn("Annex A", record["source_page"])

    def test_financing_is_not_touched(self) -> None:
        base = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
        applied = cfd_inputs.apply_cfd_inputs(base, technology="Offshore wind").assumptions
        self.assertEqual(applied.cost_of_debt, base.cost_of_debt)
        self.assertEqual(applied.cost_of_equity, base.cost_of_equity)
        self.assertEqual(applied.dscr, base.dscr)


class DsenzCalibrationTest(unittest.TestCase):
    """Compare with DESNZ's published 2030 LCOE on DESNZ's own basis, not on the campaign's financing basis.

    DESNZ Electricity Generation Costs 2025, 'Additional Estimates 2030' sheet (2024 real GBP): Large Scale
    Solar 60, Onshore Wind 58, Fixed Offshore Wind 103 GBP/MWh, levelised over the economic life at a real,
    pre-tax hurdle rate (Annex A rows 38-40, medium: offshore 8.9%, onshore and solar 7.6%).

    The test this replaces pinned the engine's life-amortised tariff at a nominal 7.5% debt rate within 10%
    of those figures. That near-match came from offsetting price-basis errors (a flat real tariff discounted
    at nominal rates against a nominal post-tax WACC compared with a real pre-tax hurdle; audit 2026-12-09,
    D-C1) and is withdrawn. The like-for-like comparison is: real (flat) basis, no tax, all equity at the
    DESNZ hurdle, which the engine must reproduce as a textbook levelised cost.
    """

    DESNZ_LCOE = {"Offshore wind": 103.0, "Onshore wind": 58.0, "Solar PV": 60.0}
    DESNZ_HURDLE = {"Offshore wind": 0.089, "Onshore wind": 0.076, "Solar PV": 0.076}
    CLASSES = {
        "Offshore wind": OffshoreWindAssumptions,
        "Onshore wind": OnshoreWindAssumptions,
        "Solar PV": UKLargeScaleSolarAssumptions,
    }

    def _desnz_basis(self, technology: str):
        applied = cost_basis.apply_cost_basis(self.CLASSES[technology](), technology=technology)
        priced = cfd_inputs.apply_cfd_inputs(applied.assumptions, technology=technology).assumptions
        insurance = cost_basis.insurance_for(technology, applied.capex_per_kw_total).gbp_per_kw_year
        return priced.model_copy(
            update={
                "revenue_horizon_years": None,
                "price_basis": "flat",
                "tax_rate": 0.0,
                "targetting_dscr": False,
                "debt_pct_of_capital_cost": 0.0,
                "cost_of_equity": self.DESNZ_HURDLE[technology],
                "insurance_per_kw_year": insurance,
            }
        )

    def test_on_desnz_basis_the_engine_is_the_textbook_levelised_cost(self) -> None:
        """PV(capex + fixed costs + variable O&M) / PV(generation), computed directly."""
        for technology in self.CLASSES:
            a = self._desnz_basis(technology)
            rate = float(a.cost_of_equity)
            years = np.arange(1, a.project_lifetime_years + 1)
            discount = (1.0 + rate) ** -years
            generation = a.capacity_mw * a.capacity_factor * 8760.0 * (1.0 - a.degradation_rate) ** (years - 1)
            fixed = (
                a.capital_cost * a.o_m_cost_pct_of_capital_cost
                + a.capacity_mw * 1000.0 * (a.use_of_system_per_kw_year + a.insurance_per_kw_year)
            )
            costs = a.capital_cost + np.sum((fixed + generation * a.variable_om_per_mwh) * discount)
            expected = costs / np.sum(generation * discount)
            with self.subTest(technology=technology):
                self.assertAlmostEqual(calculate_lcoe(a), expected, places=4)

    def test_on_desnz_basis_the_engine_is_below_the_published_lcoe(self) -> None:
        """The engine omits the construction period and decommissioning, both of which DESNZ includes, so
        on a like-for-like basis it must price below DESNZ. A result above DESNZ would signal an error."""
        for technology, target in self.DESNZ_LCOE.items():
            with self.subTest(technology=technology):
                self.assertLess(calculate_lcoe(self._desnz_basis(technology)), target)

    def test_the_contract_term_lifts_the_tariff_above_the_life_amortised_tariff(self) -> None:
        """A CfD must recover capital inside its term, so it must price above the life-amortised tariff."""
        cost = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
        priced = cfd_inputs.apply_cfd_inputs(cost, technology="Offshore wind").assumptions
        life = priced.model_copy(update={"revenue_horizon_years": None, "cost_of_debt": 0.075})
        self.assertGreater(calculate_lcoe(priced.model_copy(update={"cost_of_debt": 0.075})), calculate_lcoe(life))


if __name__ == "__main__":
    unittest.main()
