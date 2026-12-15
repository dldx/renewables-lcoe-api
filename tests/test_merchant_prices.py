"""Tests for the post-contract merchant price cases (merchant_prices.py) and their use in the R-series.

The reference values are the DESNZ EEP 2024-2050 Annex M cells (Reference, Electricity (baseload), p/kWh in
2024 prices: 2045 9.71560226298538, 2050 10.9723405168496) and the 2025 IMRP capture inputs recorded in the
module docstring. They are read from the source, not derived from the code under test.
"""

from __future__ import annotations

import sys
import unittest
from functools import lru_cache
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import contracted_cohorts as cc  # noqa: E402
import merchant_prices as mp  # noqa: E402
import pipeline_screen as ps  # noqa: E402
from model import calculate_lcoe  # noqa: E402

TECHNOLOGIES = ("Offshore wind", "Onshore wind", "Solar PV")


@lru_cache(maxsize=1)
def _cohorts() -> tuple[ps.Cohort, ...]:
    return tuple(ps.Cohort(cost_row=t, bucket="consented", capacity_mw=1.0, projects=1) for t in TECHNOLOGIES)


class SourceValueTest(unittest.TestCase):
    def test_the_tabulated_prices_are_the_annex_m_cells(self) -> None:
        self.assertAlmostEqual(mp.baseload_price("Reference", 2050), 109.723405168496, places=3)
        self.assertAlmostEqual(mp.baseload_price("Reference", 2045), 97.1560226298538, places=3)
        self.assertAlmostEqual(mp.baseload_price("FFP_Low", 2050), 97.4656362494471, places=3)

    def test_years_after_2050_hold_the_2050_value(self) -> None:
        self.assertEqual(mp.baseload_price("Reference", 2067), mp.baseload_price("Reference", 2050))

    def test_years_before_the_table_are_refused(self) -> None:
        with self.assertRaises(mp.MerchantPriceError):
            mp.baseload_price("Reference", 2029)

    def test_capture_ratios_are_output_over_time_weighted_imrp(self) -> None:
        self.assertAlmostEqual(mp.CAPTURE_RATIO["wind"], 73.8211 / 80.6560, places=9)
        self.assertAlmostEqual(mp.CAPTURE_RATIO["solar"], 66.6455 / 80.6560, places=9)
        self.assertLess(mp.CAPTURE_RATIO["solar"], mp.CAPTURE_RATIO["wind"])


class ResolveTest(unittest.TestCase):
    def test_a_twenty_year_contract_from_2030_sells_at_the_2050_price(self) -> None:
        price = mp.resolve("eep_reference", technology="Offshore wind", model_year=2030, term_years=20, life_years=30)
        self.assertAlmostEqual(price, 109.7234 * mp.CAPTURE_RATIO["wind"], places=6)

    def test_a_fifteen_year_window_averages_the_rising_years(self) -> None:
        price = mp.resolve("eep_reference", technology="Offshore wind", model_year=2030, term_years=15, life_years=30)
        years = [mp.baseload_price("Reference", 2045 + offset) for offset in range(15)]
        self.assertAlmostEqual(price, sum(years) / 15 * mp.CAPTURE_RATIO["wind"], places=9)
        self.assertLess(price, mp.resolve("eep_reference", technology="Offshore wind", model_year=2030,
                                          term_years=20, life_years=30))

    def test_solar_takes_the_solar_ratio(self) -> None:
        price = mp.resolve("eep_reference", technology="Solar PV", model_year=2030, term_years=20, life_years=38)
        self.assertAlmostEqual(price, 109.7234 * mp.CAPTURE_RATIO["solar"], places=6)

    def test_a_number_passes_through_and_zero_is_zero(self) -> None:
        self.assertEqual(mp.resolve(42.5, technology="Offshore wind", model_year=2030, term_years=20, life_years=30), 42.5)
        self.assertEqual(mp.resolve("zero", technology="Solar PV", model_year=2030, term_years=20, life_years=38), 0.0)

    def test_no_window_means_no_merchant_price(self) -> None:
        self.assertEqual(
            mp.resolve("eep_reference", technology="Offshore wind", model_year=2030, term_years=30, life_years=30), 0.0
        )

    def test_unknown_cases_and_technologies_are_refused(self) -> None:
        with self.assertRaises(mp.MerchantPriceError):
            mp.resolve("eep_central", technology="Offshore wind", model_year=2030, term_years=20, life_years=30)
        with self.assertRaises(mp.MerchantPriceError):
            mp.resolve("eep_reference", technology="Lithium batteries", model_year=2030, term_years=10, life_years=15)

    def test_the_central_case_is_the_eep_reference_case(self) -> None:
        self.assertEqual(mp.CENTRAL_CASE, "eep_reference")
        self.assertEqual(ps.MERCHANT_CASE, mp.CENTRAL_CASE)


class EngineTest(unittest.TestCase):
    def test_price_cohort_passes_the_resolved_price_to_the_engine(self) -> None:
        for cohort in _cohorts():
            with self.subTest(technology=cohort.cost_row):
                priced = ps.price_cohort(cohort)
                expected = mp.resolve(
                    "eep_reference", technology=cohort.cost_row, model_year=ps.MODEL_YEAR, term_years=20,
                    life_years=int(priced.assumptions.project_lifetime_years),
                )
                self.assertAlmostEqual(priced.assumptions.merchant_price_per_mwh, expected, places=9)
                zero = ps.price_cohort(cohort, merchant_price_per_mwh="zero")
                self.assertEqual(zero.assumptions.merchant_price_per_mwh, 0.0)

    def test_the_zero_case_matches_a_flat_zero(self) -> None:
        a = ps.screen(list(_cohorts()), debt_rates=(0.07,), green_discounts_bps=(0.0,), merchant_price_per_mwh="zero")
        b = ps.screen(list(_cohorts()), debt_rates=(0.07,), green_discounts_bps=(0.0,), merchant_price_per_mwh=0.0)
        self.assertEqual(a["required_tariff_gbp_per_mwh"].to_list(), b["required_tariff_gbp_per_mwh"].to_list())

    def test_the_merchant_tail_lowers_the_required_strike(self) -> None:
        zero = ps.screen(list(_cohorts()), debt_rates=(0.07,), green_discounts_bps=(0.0,), merchant_price_per_mwh="zero")
        low = ps.screen(list(_cohorts()), debt_rates=(0.07,), green_discounts_bps=(0.0,), merchant_price_per_mwh="eep_low")
        central = ps.screen(list(_cohorts()), debt_rates=(0.07,), green_discounts_bps=(0.0,))
        for a, b, c in zip(zero.iter_rows(named=True), low.iter_rows(named=True), central.iter_rows(named=True)):
            with self.subTest(technology=a["technology"]):
                self.assertGreater(a["required_tariff_gbp_per_mwh"], b["required_tariff_gbp_per_mwh"])
                self.assertGreater(b["required_tariff_gbp_per_mwh"], c["required_tariff_gbp_per_mwh"])
                self.assertEqual(a["merchant_price_gbp_per_mwh"], 0.0)
                self.assertGreater(c["merchant_price_gbp_per_mwh"], 0.0)

    def test_the_tail_runs_while_it_covers_operating_costs(self) -> None:
        """The engine keeps the plant open after the term only while the merchant margin is positive, so a
        merchant price below the offshore operating cost leaves the required strike unchanged."""
        cohort = _cohorts()[0]
        base = ps.price_cohort(cohort, merchant_price_per_mwh=0.0).assumptions.model_copy(update={"cost_of_debt": 0.07})
        at_zero = calculate_lcoe(base)
        at_ten = calculate_lcoe(base.model_copy(update={"merchant_price_per_mwh": 10.0}))
        self.assertAlmostEqual(at_zero, at_ten, places=6)


class CentralCaseResultTest(unittest.TestCase):
    """What the central case changes, stated so a future change to the inputs is visible in a diff."""

    def test_the_offshore_ar8_threshold_moves_above_the_grid(self) -> None:
        cohort = [_cohorts()[0]]
        zero = ps.threshold_table(ps.screen(cohort, merchant_price_per_mwh="zero"))
        central = ps.threshold_table(ps.screen(cohort))
        self.assertNotIn("above", zero["threshold_no_discount_label"][0])
        self.assertIn("above", central["threshold_no_discount_label"][0])

    def test_the_ar7_offshore_cohort_clears_its_strike_at_seven_per_cent(self) -> None:
        grid = cc.required_tariff_grid(debt_rates=(0.07,), discounts=(0.0,))
        assessments = cc.assess_population(ps.load_repd(), operators=cc.load_operators(ps.load_repd()))
        table = cc.cohort_summary(cc.reprice(assessments, grid=grid), debt_rate=0.07)
        row = table.filter((pl.col("cfd_round") == "AR7") & (pl.col("technology") == "Offshore wind")).row(0, named=True)
        self.assertGreater(row["headroom_gbp_per_mwh"], 0.0)
        self.assertEqual(row["clearing_share_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
