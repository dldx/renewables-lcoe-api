"""Tests for the R2 pipeline bankability screen.

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from functools import lru_cache
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pipeline_screen as ps  # noqa: E402


# The screen prices 240 grid points, so each helper is cached: the suite reads one screen, not six.
@lru_cache(maxsize=1)
def _extract() -> ps.RepdExtract:
    return ps.load_repd()


@lru_cache(maxsize=1)
def _cohorts():
    return ps.build_cohorts(_extract().projects)


@lru_cache(maxsize=1)
def _grid() -> pl.DataFrame:
    return ps.screen(_cohorts())


@lru_cache(maxsize=1)
def _grid_zero() -> pl.DataFrame:
    """The screen with no merchant revenue: the basis of every result published before 2026-12-13."""
    return ps.screen(_cohorts(), merchant_price_per_mwh="zero")


def _project(**overrides) -> ps.RepdProject:
    defaults = dict(
        ref_id=1,
        site_name="Test",
        technology_type="Wind Offshore",
        cost_row="Offshore wind",
        capacity_mw=100.0,
        status="Awaiting Construction",
        bucket="consented",
        cfd_round=None,
        region="Scotland",
        country="Scotland",
    )
    defaults.update(overrides)
    return ps.RepdProject(**defaults)


class LoadRepdTest(unittest.TestCase):
    def test_reads_the_latest_partition_and_filters_to_great_britain(self) -> None:
        extract = _extract()
        self.assertTrue(extract.source_file.is_file())
        self.assertGreater(extract.register_rows, 1000)
        countries = {project.country for project in extract.projects}
        self.assertEqual(countries, {"England", "Scotland", "Wales"})

    def test_every_project_has_a_positive_capacity(self) -> None:
        for project in _extract().projects:
            with self.subTest(ref_id=project.ref_id):
                self.assertGreater(project.capacity_mw, 0.0)

    def test_statuses_are_bucketed_and_unpriced_technologies_are_flagged(self) -> None:
        extract = _extract()
        unknown = {project.status for project in extract.projects if project.bucket == "other"}
        self.assertEqual(unknown, set())
        self.assertIn("Wind Offshore", ps.TECHNOLOGY_ROWS)
        batteries = [p for p in extract.projects if p.technology_type == "Battery"]
        self.assertTrue(batteries)
        self.assertTrue(all(project.cost_row is None for project in batteries))


class CohortTest(unittest.TestCase):
    def test_contracted_capacity_is_excluded_from_the_counterfactual(self) -> None:
        cohorts = ps.build_cohorts(
            [
                _project(capacity_mw=100.0),
                _project(ref_id=2, capacity_mw=50.0, cfd_round="AR7"),
            ]
        )
        self.assertEqual(len(cohorts), 1)
        self.assertAlmostEqual(cohorts[0].capacity_mw, 100.0)
        self.assertEqual(cohorts[0].projects, 1)

    def test_committed_capacity_is_excluded_by_bucket(self) -> None:
        cohorts = ps.build_cohorts(
            [
                _project(capacity_mw=100.0),
                _project(ref_id=3, capacity_mw=400.0, status="Under Construction", bucket="committed"),
            ]
        )
        self.assertEqual(len(cohorts), 1)
        self.assertAlmostEqual(cohorts[0].capacity_mw, 100.0)

    def test_the_real_pipeline_holds_the_three_screened_technologies(self) -> None:
        cohorts = _cohorts()
        technologies = {cohort.cost_row for cohort in cohorts}
        self.assertEqual(technologies, {"Offshore wind", "Onshore wind", "Solar PV"})
        buckets = {cohort.bucket for cohort in cohorts}
        self.assertEqual(buckets, {"consented", "planning"})


class ScreenTest(unittest.TestCase):
    def test_clears_and_headroom_agree_with_the_hurdle(self) -> None:
        for row in _grid().iter_rows(named=True):
            with self.subTest(technology=row["technology"], rate=row["debt_rate"], bps=row["green_discount_bps"]):
                self.assertEqual(
                    row["clears"], row["required_tariff_gbp_per_mwh"] <= row["hurdle_gbp_per_mwh"]
                )
                # headroom_pct is rounded to 0.1%, so its sign is only informative away from a tie.
                if abs(row["headroom_pct"]) >= 0.1:
                    self.assertEqual(
                        row["headroom_pct"] >= 0,
                        row["required_tariff_gbp_per_mwh"] <= row["hurdle_gbp_per_mwh"],
                    )

    def test_the_hurdle_is_the_published_ar8_cap_in_2024_prices(self) -> None:
        frame = _grid()
        offshore = frame.filter(pl.col("technology") == "Offshore wind")
        self.assertAlmostEqual(float(offshore["hurdle_gbp_per_mwh"][0]), 113.0)
        self.assertTrue(all("Price and Pot Notice" in source for source in offshore["hurdle_source"].to_list()))

    def test_the_green_discount_lowers_the_required_tariff(self) -> None:
        frame = _grid().filter(pl.col("technology") == "Offshore wind")
        for rate in (0.06, 0.075, 0.09):
            with self.subTest(rate=rate):
                without = frame.filter(
                    (pl.col("debt_rate") == rate) & (pl.col("green_discount_bps") == 0.0)
                )["required_tariff_gbp_per_mwh"][0]
                with_250 = frame.filter(
                    (pl.col("debt_rate") == rate) & (pl.col("green_discount_bps") == 250.0)
                )["required_tariff_gbp_per_mwh"][0]
                self.assertLess(with_250, without)

    def test_the_required_tariff_rises_with_the_debt_rate(self) -> None:
        frame = _grid().filter(
            (pl.col("technology") == "Solar PV") & (pl.col("green_discount_bps") == 0.0)
        ).sort("debt_rate")
        tariffs = frame["required_tariff_gbp_per_mwh"].to_list()
        self.assertEqual(tariffs, sorted(tariffs))


class CrossingTest(unittest.TestCase):
    def _frame(self, tariffs: list[float]) -> pl.DataFrame:
        rates = [0.04, 0.06, 0.08, 0.10]
        return pl.DataFrame(
            {
                "technology": ["Offshore wind"] * 4,
                "bucket": ["consented"] * 4,
                "green_discount_bps": [0.0] * 4,
                "debt_rate": rates,
                "required_tariff_gbp_per_mwh": tariffs,
            }
        )

    def test_interpolates_between_the_last_clearing_and_first_failing_point(self) -> None:
        threshold = ps.crossing_from_grid(
            self._frame([90.0, 100.0, 110.0, 120.0]),
            hurdle=105.0,
            technology="Offshore wind",
            bucket="consented",
        )
        self.assertTrue(threshold.interior)
        self.assertAlmostEqual(threshold.debt_rate, 0.07, places=6)

    def test_reports_the_upper_edge_when_the_cohort_never_fails(self) -> None:
        threshold = ps.crossing_from_grid(
            self._frame([10.0, 11.0, 12.0, 13.0]),
            hurdle=105.0,
            technology="Offshore wind",
            bucket="consented",
        )
        self.assertFalse(threshold.interior)
        self.assertAlmostEqual(threshold.debt_rate, 0.10)
        self.assertTrue(threshold.describe().startswith("above"))

    def test_reports_the_lower_edge_when_the_cohort_never_clears(self) -> None:
        threshold = ps.crossing_from_grid(
            self._frame([110.0, 120.0, 130.0, 140.0]),
            hurdle=105.0,
            technology="Offshore wind",
            bucket="consented",
        )
        self.assertFalse(threshold.interior)
        self.assertAlmostEqual(threshold.debt_rate, 0.04)
        self.assertTrue(threshold.describe().startswith("below"))

    def test_converts_a_debt_rate_to_a_bank_rate_at_the_stated_spread(self) -> None:
        threshold = ps.crossing_from_grid(
            self._frame([90.0, 100.0, 110.0, 120.0]),
            hurdle=105.0,
            technology="Offshore wind",
            bucket="consented",
        )
        self.assertAlmostEqual(threshold.bank_rate(0.025), 0.045, places=6)


class ThresholdTableTest(unittest.TestCase):
    def test_the_threshold_shift_equals_the_discount_in_debt_rate_space(self) -> None:
        """At the same effective debt rate the tariff is identical, so the threshold must shift by δ.

        The identity holds at any hurdle. Since debt is sized on one-year P90 output (2026-12-15) the offshore
        threshold at the AR8 cap sits near the grid's 16% edge, so the test reads it at a 103 GBP/MWh hurdle,
        where both thresholds are interior.
        """
        grid = _grid_zero().with_columns(
            pl.when(pl.col("technology") == "Offshore wind")
            .then(pl.lit(103.0))
            .otherwise(pl.col("hurdle_gbp_per_mwh"))
            .alias("hurdle_gbp_per_mwh")
        )
        table = ps.threshold_table(grid)
        offshore = table.filter((pl.col("technology") == "Offshore wind") & (pl.col("bucket") == "consented"))
        row = offshore.row(0, named=True)
        self.assertTrue(row["threshold_shift_bps"] is not None)
        self.assertAlmostEqual(row["threshold_shift_bps"], 250.0, delta=5.0)
        self.assertAlmostEqual(
            row["threshold_bank_rate_no_discount"],
            row["threshold_debt_rate_no_discount"] - 0.025,
            places=6,
        )

    def test_the_offshore_cohort_is_inside_the_grid_and_onshore_is_not(self) -> None:
        """With no merchant tail (the conservative bound)."""
        table = ps.threshold_table(_grid_zero())
        offshore = table.filter((pl.col("technology") == "Offshore wind") & (pl.col("bucket") == "consented"))
        onshore = table.filter((pl.col("technology") == "Onshore wind") & (pl.col("bucket") == "consented"))
        self.assertNotIn("above", offshore["threshold_no_discount_label"][0])
        self.assertIn("above", onshore["threshold_no_discount_label"][0])

    def test_headroom_falls_as_the_reference_rate_rises(self) -> None:
        frame = _grid()
        low = ps.threshold_table(frame, reference_debt_rate=0.05)
        high = ps.threshold_table(frame, reference_debt_rate=0.09)
        self.assertGreater(
            float(low["headroom_at_reference_pct"][0]), float(high["headroom_at_reference_pct"][0])
        )


class BacktestTest(unittest.TestCase):
    def test_ar5_offshore_fails_the_cap_and_on_shore_does_not(self) -> None:
        zero = ps.ar5_backtest(merchant_price_per_mwh="zero")
        offshore = zero.filter(pl.col("technology") == "Offshore wind").row(0, named=True)
        self.assertFalse(offshore["clears_ar5_cap"])
        self.assertGreater(offshore["required_over_cap_pct"], 50.0)
        self.assertAlmostEqual(offshore["ar5_cap_gbp_per_mwh_2024"], 61.31, places=2)
        # The central merchant tail narrows the AR5 offshore miss but does not close it.
        central = ps.ar5_backtest().filter(pl.col("technology") == "Offshore wind").row(0, named=True)
        self.assertFalse(central["clears_ar5_cap"])
        self.assertLess(central["required_over_cap_pct"], offshore["required_over_cap_pct"])

    def test_the_backtest_uses_the_ar5_financing_and_term(self) -> None:
        frame = ps.ar5_backtest(bank_rate=0.0525, credit_spread=0.025)
        row = frame.row(0, named=True)
        self.assertAlmostEqual(row["debt_rate"], 0.0775)
        self.assertEqual(row["contract_term_years"], 15)

    def test_the_load_factor_sensitivity_brackets_the_ar7_clearing_price(self) -> None:
        """With no merchant tail (the conservative bound)."""
        frame = ps.load_factor_sensitivity(merchant_price_per_mwh="zero")
        by_factor = {row["load_factor"]: row["required_tariff_gbp_per_mwh"] for row in frame.iter_rows(named=True)}
        self.assertGreater(by_factor[0.48], by_factor[0.65])
        self.assertGreater(by_factor[0.48], ps.AR7_CLEARING_2024)
        self.assertLess(by_factor[0.65], ps.AR7_CLEARING_2024)
        self.assertLess(by_factor[0.60], ps.AR7_CLEARING_2024)


class ScopeTest(unittest.TestCase):
    def test_storage_capacity_is_reported_as_unpriced_with_a_reason(self) -> None:
        frame = ps.unpriced_capacity(_extract())
        batteries = frame.filter(pl.col("technology") == "Battery")
        self.assertEqual(batteries.height, 1)
        self.assertGreater(float(batteries["capacity_gw"][0]), 1.0)
        self.assertIn("administrative strike price", batteries["reason"][0])

    def test_capacity_by_bucket_separates_contracted_from_uncontracted(self) -> None:
        frame = ps.gw_by_bucket(_extract().projects)
        contracts = set(frame["contract"].to_list())
        self.assertEqual(contracts, {"contracted", "uncontracted"})
        self.assertGreater(float(frame["capacity_gw"].sum()), 1.0)

    def test_the_merchant_tail_reduces_the_required_tariff(self) -> None:
        cohort = ps.Cohort(cost_row="Offshore wind", bucket="consented", capacity_mw=1000.0, projects=1)
        frame = ps.merchant_tail_sensitivity([cohort], debt_rate=0.07)
        by_price = {
            row["merchant_price_gbp_per_mwh"]: row["required_tariff_gbp_per_mwh"]
            for row in frame.iter_rows(named=True)
        }
        # With closure available (audit D-C2) a worthless or marginal tail cannot raise the requirement, and
        # 30 GBP/MWh does not cover offshore O&M, use of system and insurance, so the plant closes at term.
        self.assertGreaterEqual(by_price[0.0], by_price[40.0])
        self.assertAlmostEqual(by_price[0.0], by_price[30.0], places=2)
        self.assertGreater(by_price[40.0], by_price[50.0])


if __name__ == "__main__":
    unittest.main()
