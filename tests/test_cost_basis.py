"""Tests for the audited cost basis that pins the DCF engine to the campaign's cost table.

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
from schema import BESS2HourAssumptions, BESS4HourAssumptions, OffshoreWindAssumptions  # noqa: E402


def _rows() -> dict:
    return cost_basis.load_cost_rows()


class LoadCostRowsTest(unittest.TestCase):
    def test_offshore_row_matches_the_audited_table(self) -> None:
        row = _rows()["Offshore wind"]
        # green-rates data/public_ownership/financing/technology_costs.csv, read 2026-12-09:
        # DESNZ Electricity Generation Costs 2025 central 2030 fixed offshore wind.
        self.assertAlmostEqual(row.capex_power_gbp_per_kw, 2670.0)
        self.assertAlmostEqual(row.fixed_om_gbp_per_kw_year, 46.0)
        self.assertEqual(row.life_years, 30)
        self.assertEqual(row.price_year, 2024)
        self.assertEqual(row.real_or_nominal, "real")
        self.assertIn("DESNZ", row.source)

    def test_every_row_carries_a_source_and_a_status(self) -> None:
        for name, row in _rows().items():
            with self.subTest(row=name):
                self.assertTrue(row.source, f"{name} has no source")
                self.assertIn(row.status, {"reviewed", "provisional"})

    def test_missing_table_is_an_error_not_a_fallback(self) -> None:
        with self.assertRaises(cost_basis.CostBasisError):
            cost_basis.load_cost_rows(Path("/nonexistent/technology_costs.csv"))


class ApplyCostBasisTest(unittest.TestCase):
    def test_offshore_is_repriced_from_the_table(self) -> None:
        applied = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), cost_rows=_rows())
        # The engine's own default was 1,630 GBP/kW; the audited row is 2,670.
        self.assertAlmostEqual(applied.assumptions.capital_expenditure_per_kw, 2670.0)
        self.assertEqual(applied.assumptions.project_lifetime_years, 30)
        self.assertAlmostEqual(applied.assumptions.variable_om_per_mwh, 0.0)

    def test_fixed_om_round_trips_in_gbp_per_kw_year(self) -> None:
        applied = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), cost_rows=_rows())
        recovered = applied.capex_per_kw_total * applied.fixed_om_pct_of_capex
        self.assertAlmostEqual(recovered, 46.0, places=9)

    def test_financing_fields_are_untouched(self) -> None:
        base = OffshoreWindAssumptions()
        applied = cost_basis.apply_cost_basis(base, cost_rows=_rows())
        self.assertEqual(applied.assumptions.cost_of_debt, base.cost_of_debt)
        self.assertEqual(applied.assumptions.cost_of_equity, base.cost_of_equity)
        self.assertEqual(applied.assumptions.dscr, base.dscr)
        self.assertEqual(applied.assumptions.tax_rate, base.tax_rate)
        self.assertEqual(applied.assumptions.green_discount_bps, base.green_discount_bps)

    def test_provenance_reports_the_source_column(self) -> None:
        record = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), cost_rows=_rows()).provenance()
        self.assertEqual(record["technology"], "Offshore wind")
        self.assertEqual(record["life_years"], 30)
        self.assertIn("DESNZ", record["source"])
        self.assertEqual(record["status"], "reviewed")

    def test_four_hour_battery_matches_the_four_hour_row(self) -> None:
        applied = cost_basis.apply_cost_basis(BESS4HourAssumptions(), cost_rows=_rows())
        self.assertAlmostEqual(applied.assumptions.duration_hours, 4.0)
        self.assertAlmostEqual(applied.assumptions.capital_expenditure_per_kw, 732.67)
        self.assertEqual(applied.assumptions.project_lifetime_years, 15)
        self.assertTrue(any("energy CAPEX is zero" in note for note in applied.notes))

    def test_two_hour_battery_is_refused(self) -> None:
        # The audited table prices a four-hour battery only; the review records that a two-hour bin needs
        # sourced energy-cost data first. Re-pricing a 2 h asset as 4 h is not permitted.
        with self.assertRaises(cost_basis.CostBasisError):
            cost_basis.apply_cost_basis(BESS2HourAssumptions(), cost_rows=_rows())

    def test_duration_on_a_non_storage_row_is_refused(self) -> None:
        with self.assertRaises(cost_basis.CostBasisError):
            cost_basis.apply_cost_basis(
                OffshoreWindAssumptions(duration_hours=4.0), technology="Offshore wind", cost_rows=_rows()
            )

    def test_unknown_technology_is_refused_with_the_available_rows(self) -> None:
        with self.assertRaises(cost_basis.CostBasisError):
            cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Floating offshore", cost_rows=_rows())

    def test_loan_tenor_is_capped_at_the_audited_life(self) -> None:
        # Pydantic refuses tenor > lifetime at construction, so build the invalid pair by copying and let
        # the repricing step re-assert the constraint on the audited life.
        base = OffshoreWindAssumptions().model_copy(update={"loan_tenor_years": 40})
        applied = cost_basis.apply_cost_basis(base, cost_rows=_rows())
        self.assertEqual(applied.assumptions.loan_tenor_years, applied.assumptions.project_lifetime_years)
        self.assertTrue(any("loan tenor capped" in note for note in applied.notes))


class RepricingChangesTheAnswerTest(unittest.TestCase):
    def test_repricing_moves_the_breakeven_tariff(self) -> None:
        """The engine default and the audited row must not give the same answer; that is the point."""
        from model import calculate_lcoe

        default_lcoe = calculate_lcoe(OffshoreWindAssumptions())
        audited = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), cost_rows=_rows()).assumptions
        audited_lcoe = calculate_lcoe(audited)
        self.assertGreater(audited_lcoe, default_lcoe * 1.2)


if __name__ == "__main__":
    unittest.main()
