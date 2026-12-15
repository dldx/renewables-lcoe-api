"""Tests for R3: the delta-requirement table and the GW enabled per 100 bps.

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v

The real-data helpers are cached once per process: the R2 screen prices 264 grid points, and the project
table is 55,000 rows, so re-deriving either per test would make the suite slow without testing anything new.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from functools import lru_cache
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import delta_requirements as dr  # noqa: E402
import pipeline_screen as ps  # noqa: E402


@lru_cache(maxsize=1)
def _extract() -> ps.RepdExtract:
    return ps.load_screen_population()


@lru_cache(maxsize=1)
def _cohorts():
    return ps.build_cohorts(_extract().projects)


@lru_cache(maxsize=1)
def _grid() -> pl.DataFrame:
    return ps.screen(_cohorts())


@lru_cache(maxsize=1)
def _projects() -> pl.DataFrame:
    return dr.project_delta_table(grid=_grid(), extract=_extract())


@lru_cache(maxsize=1)
def _aggregates() -> pl.DataFrame:
    return dr.gw_enabled_table(_projects())


@lru_cache(maxsize=1)
def _summary() -> pl.DataFrame:
    return dr.cohort_delta_summary(_projects())


def _cohort_rows(technology: str, bucket: str = "consented", rate: float = 0.09) -> pl.DataFrame:
    return _projects().filter(
        (pl.col("technology") == technology)
        & (pl.col("bucket") == bucket)
        & (pl.col("debt_rate") == rate)
    )


class RequiredDeltaFormulaTest(unittest.TestCase):
    """Small synthetic crossing cases, so the arithmetic is pinned without the real pipeline."""

    def test_an_interior_threshold_requires_the_distance_to_it(self) -> None:
        threshold = ps.Threshold(debt_rate=0.08, lower=0.045, upper=0.12, interior=True)
        value, status = dr.required_delta_bps(threshold, 0.09, clears_without_policy=False)
        self.assertAlmostEqual(value, 100.0)
        self.assertEqual(status, dr.DELTA_STATUS_INTERPOLATED)

    def test_a_cohort_that_already_clears_requires_nothing(self) -> None:
        threshold = ps.Threshold(debt_rate=0.08, lower=0.045, upper=0.12, interior=True)
        value, status = dr.required_delta_bps(threshold, 0.07, clears_without_policy=True)
        self.assertEqual(value, 0.0)
        self.assertEqual(status, dr.DELTA_STATUS_CLEARS)

    def test_a_threshold_below_the_grid_returns_a_lower_bound_not_an_exact_value(self) -> None:
        threshold = ps.Threshold(debt_rate=0.045, lower=0.045, upper=0.12, interior=False)
        value, status = dr.required_delta_bps(threshold, 0.09, clears_without_policy=False)
        self.assertAlmostEqual(value, 450.0)
        self.assertEqual(status, dr.DELTA_STATUS_LOWER_BOUND)

    def test_a_cohort_pinned_above_the_grid_that_still_fails_is_reported_unknown(self) -> None:
        threshold = ps.Threshold(debt_rate=0.12, lower=0.045, upper=0.12, interior=False)
        value, status = dr.required_delta_bps(threshold, 0.09, clears_without_policy=False)
        self.assertIsNone(value)
        self.assertEqual(status, dr.DELTA_STATUS_UNKNOWN)

    def test_threshold_edges_are_labelled_from_the_threshold_not_the_requirement(self) -> None:
        interior = ps.Threshold(debt_rate=0.08, lower=0.045, upper=0.12, interior=True)
        lower = ps.Threshold(debt_rate=0.045, lower=0.045, upper=0.12, interior=False)
        upper = ps.Threshold(debt_rate=0.12, lower=0.045, upper=0.12, interior=False)
        self.assertEqual(dr.threshold_status(interior), "interior")
        self.assertEqual(dr.threshold_status(lower), "below_grid")
        self.assertEqual(dr.threshold_status(upper), "above_grid")

    def test_cohort_thresholds_bracket_and_pin_a_synthetic_crossing(self) -> None:
        rates = [0.04, 0.06, 0.08, 0.10]
        frame = pl.DataFrame(
            {
                "technology": ["Offshore wind"] * 4,
                "bucket": ["consented"] * 4,
                "green_discount_bps": [0.0] * 4,
                "debt_rate": rates,
                "hurdle_gbp_per_mwh": [105.0] * 4,
                "clears": [True, True, False, False],
                "required_tariff_gbp_per_mwh": [90.0, 100.0, 110.0, 120.0],
            }
        )
        table = dr.cohort_thresholds(frame)
        row = table.row(0, named=True)
        self.assertEqual(row["threshold_status"], "interior")
        self.assertAlmostEqual(row["threshold_debt_rate"], 0.07, places=6)
        self.assertAlmostEqual(row["grid_lower_debt_rate"], 0.04)
        self.assertAlmostEqual(row["grid_upper_debt_rate"], 0.10)


class ProjectTableTest(unittest.TestCase):
    def test_every_screenable_project_is_present_at_every_debt_rate(self) -> None:
        expected = {project.ref_id for project in _extract().projects if project.is_screenable}
        self.assertEqual(set(_projects()["ref_id"].to_list()), expected)
        self.assertEqual(_projects().height, len(expected) * _grid()["debt_rate"].n_unique())

    def test_rows_carry_the_required_provenance_and_the_cohort_level_caveat(self) -> None:
        for column in (
            "ref_id",
            "site_name",
            "technology_type",
            "technology",
            "status",
            "bucket",
            "capacity_mw",
            "region",
            "contract_term_years",
            "hurdle_round",
            "hurdle_gbp_per_mwh",
            "price_year",
            "model_year",
            "debt_rate",
            "bank_rate",
            "threshold_debt_rate",
            "threshold_bank_rate",
            "threshold_status",
            "required_delta_bps",
            "delta_status",
            "clears_without_policy",
            "clears_at_0_bps",
            "clears_at_100_bps",
            "clears_at_200_bps",
            "clears_at_250_bps",
            "cost_scope",
            "cost_source",
            "hurdle_source",
            "repd_source_file",
        ):
            with self.subTest(column=column):
                self.assertIn(column, _projects().columns)
        self.assertEqual(set(_projects()["price_year"].unique().to_list()), {2024})
        self.assertEqual(set(_projects()["model_year"].unique().to_list()), {2030})
        self.assertTrue(_projects()["cost_scope"].str.starts_with("cohort-level").all())
        self.assertTrue((_projects()["cost_source"].str.len_chars() > 0).all())
        self.assertTrue((_projects()["hurdle_source"].str.len_chars() > 0).all())

    def test_the_duplicate_register_row_is_collapsed_rather_than_double_counted(self) -> None:
        # The Q3 2026 extract repeats ref_id 7679 (4.2 MW onshore) exactly once.
        self.assertEqual(dr.duplicate_register_rows(_extract()), 1)
        unique = _projects().select("ref_id", "capacity_mw").unique(subset=["ref_id"])
        self.assertEqual(unique.height, _projects()["ref_id"].n_unique())
        # Reconciliation with the 90.6273 GW published before the 2026-12-09 audit (finding D-M6): remove
        # the superseded 'Revised' duplicates and the floating offshore schemes (now unpriced), and add the
        # pipeline schemes whose CfD the LCCC register records as Terminated (no longer a live contract).
        projects = _extract().projects
        superseded = sum(
            p.capacity_mw for p in projects if p.bucket == "superseded" and p.cost_row is not None and not p.cfd_round
        )
        floating = sum(
            p.capacity_mw
            for p in projects
            # Only floating schemes the legacy screen counted, i.e. without a CfD round label.
            if p.technology_type == ps.FLOATING_LABEL and p.bucket in ps.PIPELINE_BUCKETS and not p.cfd_round
        )
        terminated = sum(
            p.capacity_mw for p in dr.screenable_projects(_extract()) if p.contract_class == ps.CONTRACT_TERMINATED
        )
        self.assertGreater(superseded, 0.0)
        self.assertGreater(floating, 0.0)
        self.assertGreater(terminated, 0.0)
        expected = 90.6273 - (superseded + floating - terminated) / 1000.0
        self.assertAlmostEqual(dr.screenable_capacity_gw(_projects()), expected, places=3)

    def test_already_clearing_rows_require_exactly_zero(self) -> None:
        clear = _projects().filter(pl.col("clears_without_policy"))
        self.assertGreater(clear.height, 0)
        self.assertTrue((clear["required_delta_bps"] == 0.0).all())
        self.assertTrue((clear["delta_status"] == dr.DELTA_STATUS_CLEARS).all())

    def test_clearing_flags_agree_with_the_tariff_and_the_hurdle(self) -> None:
        checked = _projects().with_columns(
            *[
                (
                    pl.col(f"tariff_gbp_per_mwh_{dose}") <= pl.col("hurdle_gbp_per_mwh")
                ).alias(f"_expected_{dose}")
                for dose in (0, 100, 200, 250)
            ]
        )
        for dose in (0, 100, 200, 250):
            with self.subTest(dose=dose):
                self.assertTrue((checked[f"clears_at_{dose}_bps"] == checked[f"_expected_{dose}"]).all())
        # The bank rate is the stated spread below the commercial debt rate, with no regime claim.
        rates = _projects()
        self.assertTrue(
            ((rates["bank_rate"] - (rates["debt_rate"] - 0.025)).abs() < 1e-9).all()
        )
        self.assertTrue(
            ((rates["threshold_bank_rate"] - (rates["threshold_debt_rate"] - 0.025)).abs() < 1e-9).all()
        )

    def test_the_discount_identity_holds_in_the_engine(self) -> None:
        """tariff(i, δ) = tariff(i − δ, 0): a debt-facility discount shifts the debt rate and nothing else."""
        import model

        checked = 0
        for cost_row in ("Offshore wind", "Solar PV", "Onshore wind"):
            cohort = ps.Cohort(cost_row=cost_row, bucket="consented", capacity_mw=1000.0, projects=1)
            priced = ps.price_cohort(cohort)
            for rate in (0.0825, 0.09, 0.10, 0.11):
                for dose in (100.0, 200.0, 250.0):
                    with_discount = model.calculate_lcoe(
                        priced.assumptions.model_copy(
                            update={"cost_of_debt": rate, "green_discount_bps": dose}
                        )
                    )
                    without = model.calculate_lcoe(
                        priced.assumptions.model_copy(
                            update={"cost_of_debt": rate - dose / 10_000.0, "green_discount_bps": 0.0}
                        )
                    )
                    with self.subTest(technology=cost_row, rate=rate, dose=dose):
                        self.assertAlmostEqual(with_discount, without, places=5)
                    checked += 1
        self.assertEqual(checked, 36)

    def test_the_requirement_is_the_distance_to_the_r2_threshold(self) -> None:
        """required_delta = (i - threshold) x 10,000 at every failing interior row, with the threshold read
        independently from the R2 grid; and a dose clears exactly when it covers the requirement."""
        thresholds = {
            (row["technology"], row["bucket"]): row
            for row in dr.cohort_thresholds(_grid()).iter_rows(named=True)
        }
        for row in _projects().unique(subset=["technology", "bucket", "debt_rate"]).iter_rows(named=True):
            cohort = thresholds[(row["technology"], row["bucket"])]
            with self.subTest(technology=row["technology"], bucket=row["bucket"], rate=row["debt_rate"]):
                if row["clears_at_0_bps"]:
                    self.assertEqual(row["required_delta_bps"], 0.0)
                    continue
                if cohort["threshold_status"] != "interior":
                    continue
                expected = (row["debt_rate"] - cohort["threshold_debt_rate"]) * 10_000.0
                self.assertAlmostEqual(row["required_delta_bps"], expected, delta=0.06)
                for dose in (100, 200, 250):
                    # Interpolation error on the grid is a few bps; only test doses clear of the boundary.
                    if abs(dose - expected) > 5.0:
                        self.assertEqual(row[f"clears_at_{dose}_bps"], dose >= expected)

    def test_the_legacy_engine_reproduces_the_published_r3_requirements(self) -> None:
        """Not a hand reference: the legacy switch must reproduce R3 as published (offshore threshold 7.94%,
        106.4 bps at 9.00%; solar 91.3 bps at 11.00%, 191.3 bps at 12.00%)."""
        from schema import LEGACY_ENGINE_SETTINGS

        cohorts = [
            ps.Cohort(cost_row="Offshore wind", bucket="consented", capacity_mw=1.0, projects=1),
            ps.Cohort(cost_row="Solar PV", bucket="consented", capacity_mw=1.0, projects=1),
        ]
        grid = ps.screen(
            cohorts,
            debt_rates=(0.045, 0.0525, 0.06, 0.0675, 0.07, 0.075, 0.0825, 0.09, 0.10, 0.11, 0.12),
            green_discounts_bps=(0.0,),
            engine_overrides=LEGACY_ENGINE_SETTINGS,
            include_insurance=False,
            merchant_price_per_mwh="zero",
        )
        offshore = ps.crossing_from_grid(grid, hurdle=113.0, technology="Offshore wind", bucket="consented")
        solar = ps.crossing_from_grid(grid, hurdle=75.0, technology="Solar PV", bucket="consented")
        self.assertAlmostEqual(offshore.debt_rate, 0.0794, delta=0.0001)
        self.assertAlmostEqual((0.09 - offshore.debt_rate) * 10_000.0, 106.4, delta=1.0)
        self.assertAlmostEqual((0.11 - solar.debt_rate) * 10_000.0, 91.3, delta=1.0)
        self.assertAlmostEqual((0.12 - solar.debt_rate) * 10_000.0, 191.3, delta=1.0)

    def test_onshore_never_needs_a_discount_and_its_threshold_is_above_the_grid(self) -> None:
        rows = _projects().filter(pl.col("technology") == "Onshore wind")
        self.assertTrue((rows["required_delta_bps"] == 0.0).all())
        self.assertTrue((rows["threshold_status"] == "above_grid").all())
        self.assertTrue((rows["cost_scope"].str.starts_with("cohort-level")).all())

    def test_clearing_is_monotone_in_the_offered_dose(self) -> None:
        rows = _projects()
        for lower, upper in ((0, 100), (100, 200), (200, 250)):
            with self.subTest(lower=lower, upper=upper):
                self.assertFalse((rows[f"clears_at_{lower}_bps"] & ~rows[f"clears_at_{upper}_bps"]).any())


class AggregateTest(unittest.TestCase):
    def test_the_three_increments_sum_to_the_total(self) -> None:
        aggregates = _aggregates()
        total = aggregates.filter((pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 250.0))
        parts = aggregates.filter(
            ((pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 100.0))
            | ((pl.col("from_bps") == 100.0) & (pl.col("to_bps") == 200.0))
            | ((pl.col("from_bps") == 200.0) & (pl.col("to_bps") == 250.0))
        )
        summed = parts.group_by(["level", "technology", "bucket", "debt_rate"]).agg(
            pl.col("gw_enabled").sum().alias("gw_parts")
        )
        joined = total.join(summed, on=["level", "technology", "bucket", "debt_rate"], how="inner")
        self.assertEqual(joined.height, total.height)
        self.assertTrue((joined["gw_enabled"] - joined["gw_parts"]).abs().max() < 0.005)

    def test_every_aggregate_gw_recomputes_from_the_project_rows(self) -> None:
        """Traceability: each aggregate increment must be the sum of the enabled project rows."""
        rows = _projects()
        aggregates = _aggregates().filter(pl.col("level") == "technology_bucket")
        recomputed = []
        for lower, upper in dr.GW_INCREMENTS_BPS:
            frame = (
                rows.with_columns(
                    (pl.col("capacity_mw") / 1000.0).alias("gw"),
                    (
                        pl.col(f"clears_at_{int(upper)}_bps") & ~pl.col(f"clears_at_{int(lower)}_bps")
                    ).alias("enabled"),
                )
                .filter(pl.col("enabled"))
                .group_by(["technology", "bucket", "debt_rate"])
                .agg(
                    pl.col("gw").sum().alias("recomputed_gw"),
                    pl.len().alias("recomputed_projects"),
                )
                .with_columns(pl.lit(f"{int(lower)}->{int(upper)}").alias("increment"))
            )
            recomputed.append(frame)
        joined = aggregates.join(
            pl.concat(recomputed), on=["technology", "bucket", "debt_rate", "increment"], how="left"
        ).with_columns(
            pl.col("recomputed_gw").fill_null(0.0),
            pl.col("recomputed_projects").fill_null(0),
        )
        self.assertEqual(joined.height, aggregates.height)
        self.assertLess(float((joined["gw_enabled"] - joined["recomputed_gw"]).abs().max()), 0.005)
        self.assertTrue((joined["projects_enabled"] == joined["recomputed_projects"]).all())

    def test_the_total_equals_the_change_in_clearing_capacity(self) -> None:
        aggregates = _aggregates()
        total = aggregates.filter((pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 250.0))
        difference = (total["gw_clearing_to"] - total["gw_clearing_from"] - total["gw_enabled"]).abs()
        self.assertLess(float(difference.max()), 0.005)

    def test_no_level_double_counts_capacity(self) -> None:
        aggregates = _aggregates()
        detailed = aggregates.filter(pl.col("level") == "technology_bucket")
        for rate in _grid()["debt_rate"].unique().to_list():
            with self.subTest(rate=rate):
                overall = aggregates.filter((pl.col("level") == "overall") & (pl.col("debt_rate") == rate))
                # gw_total_in_group is constant within a cohort, so read it from one increment only.
                one_increment = detailed.filter(
                    (pl.col("debt_rate") == rate)
                    & (pl.col("from_bps") == 0.0)
                    & (pl.col("to_bps") == 250.0)
                )
                self.assertAlmostEqual(
                    float(one_increment["gw_total_in_group"].sum()),
                    float(overall["gw_total_in_group"].max()),
                    places=3,
                )
                overall_subset = overall.filter(
                    (pl.col("from_bps") == 0.0) & (pl.col("to_bps") == 250.0)
                )
                self.assertAlmostEqual(
                    float(one_increment["gw_enabled"].sum()),
                    float(overall_subset["gw_enabled"].max()),
                    places=3,
                )

    def test_every_aggregate_carries_price_rate_technology_and_status_provenance(self) -> None:
        aggregates = _aggregates()
        self.assertTrue((aggregates["price_year"] == 2024).all())
        self.assertTrue((aggregates["model_year"] == 2030).all())
        self.assertTrue(aggregates["debt_rate"].is_not_null().all())
        self.assertTrue(aggregates["technology"].is_not_null().all())
        self.assertTrue(aggregates["bucket"].is_not_null().all())
        self.assertTrue((aggregates["technology"].str.len_chars() > 0).all())
        self.assertTrue((aggregates["bucket"].str.len_chars() > 0).all())
        self.assertTrue((aggregates["hurdle_round"].str.len_chars() > 0).all())
        self.assertTrue((aggregates["threshold_status"].str.len_chars() > 0).all())
        self.assertTrue((aggregates["contract_term_years"] == 20).all())
        self.assertTrue(
            ((aggregates["bank_rate"] - (aggregates["debt_rate"] - 0.025)).abs() < 1e-9).all()
        )

    def test_the_conditional_gw_answer_follows_from_the_thresholds(self) -> None:
        """GW enabled by lo -> hi at rate i is the capacity of cohorts whose threshold lies in
        [i - hi, i - lo): the identity tariff(i, δ) = tariff(i - δ, 0), applied to thresholds read from the
        grid rather than to the clearing flags the aggregate is built from."""
        thresholds = {
            (row["technology"], row["bucket"]): row
            for row in dr.cohort_thresholds(_grid()).iter_rows(named=True)
        }
        capacity = {
            (row["technology"], row["bucket"]): row["capacity_mw"]
            for row in _projects()
            .unique(subset=["ref_id"])
            .group_by(["technology", "bucket"])
            .agg(pl.col("capacity_mw").sum())
            .iter_rows(named=True)
        }
        overall = _aggregates().filter(pl.col("level") == "overall")
        for row in overall.iter_rows(named=True):
            rate, lower, upper = row["debt_rate"], row["from_bps"], row["to_bps"]
            expected_mw = 0.0
            ambiguous = False
            for key, cohort in thresholds.items():
                if cohort["threshold_status"] != "interior":
                    continue
                theta = cohort["threshold_debt_rate"]
                lo_edge, hi_edge = rate - upper / 10_000.0, rate - lower / 10_000.0
                if min(abs(theta - lo_edge), abs(theta - hi_edge)) < 0.0005:
                    ambiguous = True  # within interpolation error of an increment boundary
                if lo_edge <= theta < hi_edge:
                    expected_mw += capacity[key]
            if ambiguous:
                continue
            with self.subTest(rate=rate, increment=row["increment"]):
                self.assertAlmostEqual(row["gw_enabled"], expected_mw / 1000.0, places=3)


class CohortSummaryTest(unittest.TestCase):
    def test_each_cohort_has_one_row_per_debt_rate_and_the_expected_dose_status(self) -> None:
        summary = _summary()
        self.assertEqual(summary.height, len(_cohorts()) * _grid()["debt_rate"].n_unique())
        for row in summary.iter_rows(named=True):
            with self.subTest(technology=row["technology"], bucket=row["bucket"], rate=row["debt_rate"]):
                if row["clears_at_0_bps"]:
                    expected = "clears_without_policy"
                elif row["clears_at_100_bps"]:
                    expected = "restored_at_100bps"
                elif row["clears_at_200_bps"]:
                    expected = "restored_at_200bps"
                elif row["clears_at_250_bps"]:
                    expected = "restored_at_250bps"
                else:
                    expected = "not_restored_at_250bps"
                self.assertEqual(row["maximum_offered_dose_status"], expected)
                if expected == "not_restored_at_250bps":
                    self.assertIsNone(row["smallest_clearing_offered_dose_bps"])
                    self.assertGreater(row["required_delta_bps"], 250.0)

    def test_the_cohort_capacity_matches_the_de_duplicated_projects(self) -> None:
        summary = _summary().filter(pl.col("debt_rate") == 0.07)
        expected = (
            pl.DataFrame(
                [
                    {"technology": project.cost_row, "bucket": project.bucket, "capacity_mw": project.capacity_mw}
                    for project in dr.screenable_projects(_extract())
                ]
            )
            .group_by(["technology", "bucket"])
            .agg(pl.col("capacity_mw").sum().alias("expected_mw"))
        )
        joined = summary.join(expected, on=["technology", "bucket"], how="inner")
        self.assertEqual(joined.height, expected.height)
        self.assertTrue((joined["capacity_mw"] - joined["expected_mw"]).abs().max() < 0.01)


class OutputTest(unittest.TestCase):
    def test_markdown_report_carries_the_conditional_caveat(self) -> None:
        report = dr.markdown_report(
            projects=_projects(), aggregates=_aggregates(), summary=_summary(), extract=_extract()
        )
        self.assertIn("Cohort delta requirement", report)
        self.assertIn("single unconditional", report)
        self.assertIn("cohort-level", report)
        self.assertIn("2024 real GBP", report)

    def test_write_results_produces_reloadable_machine_readable_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = dr.write_results(out_dir=Path(directory), extract=_extract(), grid=_grid())
            for name in (
                "project_table_parquet",
                "project_table_csv_gzip",
                "aggregate_table_csv",
                "cohort_summary_csv",
                "report_markdown",
                "metadata_json",
            ):
                with self.subTest(name=name):
                    self.assertTrue(paths[name].is_file())
                    self.assertGreater(paths[name].stat().st_size, 0)
            reloaded = pl.read_parquet(paths["project_table_parquet"])
            self.assertEqual(reloaded.height, _projects().height)
            self.assertEqual(reloaded.columns, _projects().columns)
            self.assertEqual(
                pl.read_csv(paths["aggregate_table_csv"]).height, _aggregates().height
            )


if __name__ == "__main__":
    unittest.main()
