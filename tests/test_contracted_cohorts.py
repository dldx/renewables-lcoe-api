"""Tests for the R2.5 contracted-cohort re-pricing test.

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v

The real-register tests share one assessment pass and one small tariff grid between cases
(:func:`_assessments` and :func:`_grid`); the grid solve, not the pipeline, is the expensive part.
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

import contracted_cohorts as cc  # noqa: E402
import pipeline_screen as ps  # noqa: E402

#: A two-rate, two-dose grid on both terms: enough for every re-pricing property under test, and 24 solves
#: rather than 132.
SMALL_RATES = (0.045, 0.07)
SMALL_DISCOUNTS = (0.0, 250.0)


@lru_cache(maxsize=1)
def _extract() -> ps.RepdExtract:
    return ps.load_repd()


@lru_cache(maxsize=1)
def _assessments() -> tuple[cc.Assessment, ...]:
    return cc.assess_population(_extract(), operators=cc.load_operators(_extract()))


@lru_cache(maxsize=1)
def _grid() -> pl.DataFrame:
    return cc.required_tariff_grid(debt_rates=SMALL_RATES, discounts=SMALL_DISCOUNTS)


@lru_cache(maxsize=1)
def _repriced() -> pl.DataFrame:
    return cc.reprice(_assessments(), grid=_grid())


@lru_cache(maxsize=1)
def _grid_zero() -> pl.DataFrame:
    """No merchant revenue: the basis of every R2.5 result published before 2026-12-13."""
    return cc.required_tariff_grid(debt_rates=SMALL_RATES, discounts=SMALL_DISCOUNTS, merchant_price_per_mwh="zero")


@lru_cache(maxsize=1)
def _repriced_zero() -> pl.DataFrame:
    return cc.reprice(_assessments(), grid=_grid_zero())


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _project(**overrides) -> ps.RepdProject:
    defaults = dict(
        ref_id=1,
        site_name="Test",
        technology_type="Wind Offshore",
        cost_row="Offshore wind",
        capacity_mw=100.0,
        status="Awaiting Construction",
        bucket="consented",
        cfd_round="AR7",
        region="Offshore",
        country="England",
    )
    defaults.update(overrides)
    return ps.RepdProject(**defaults)


def _price(round_id: str, technology: str, price_2012: float, capacity: float | None = None, delivery="2030-31"):
    return cc.StrikePriceRow(
        round_id=round_id,
        technology=technology,
        delivery_year=delivery,
        price_gbp_per_mwh=price_2012,
        price_year=2012,
        capacity_mw=capacity,
        price_basis="2012 prices",
        source=f"notice:{round_id}",
        notes="",
    )


def _slice(round_id="AR7", segment="offshore", weight=100.0, statuses=(), ids=()):
    return cc.ContractSlice(
        round_id=round_id,
        strike_technology=segment,
        weight_mw=weight,
        contract_ids=tuple(ids),
        statuses=tuple(statuses),
        source="test",
    )


def _synthetic_extract(*projects: ps.RepdProject) -> ps.RepdExtract:
    """A synthetic REPD extract, so a name-matching rule can be exercised without the real register."""
    return ps.RepdExtract(
        projects=tuple(projects), source_file=Path("synthetic.parquet"), register_rows=len(projects)
    )


def _contract_record(
    contract_id="AR7-TST-001",
    name="Test Wind Farm",
    round_id="AR7",
    technology_type="Offshore Wind",
    status="Pre-MDD",
    capacity=100.0,
):
    return cc.ContractRecord(
        contract_id=contract_id,
        name=name,
        round_id=round_id,
        technology_type=technology_type,
        status=status,
        capacity_mw=capacity,
    )


def _table_row(
    contract_id="AR7_TEST_A",
    project="Test Wind Farm",
    round_id="AR7",
    technology="Offshore wind",
    capacity=100.0,
    strike_technology="offshore",
    status="published",
    term_years=20,
):
    return cc.ContractTableRow(
        contract_id=contract_id,
        round_id=round_id,
        project=project,
        technology=technology,
        capacity_mw=capacity,
        term_years=term_years,
        strike_technology=strike_technology,
        status=status,
        source="test",
    )


class ContractTableTest(unittest.TestCase):
    def test_the_contract_table_names_berwick_banks_scottish_tranche(self) -> None:
        rows = {row.contract_id: row for row in cc.load_contract_table()}
        berwick = rows["AR7_BERWICK_BANK_B"]
        self.assertEqual(berwick.project, "Berwick Bank Phase B")
        self.assertEqual(berwick.strike_technology, "offshore_scotland")
        self.assertAlmostEqual(berwick.capacity_mw, 1380.0, places=1)
        self.assertEqual(berwick.round_id, "AR7")
        self.assertEqual(berwick.term_years, 20)

    def test_a_non_numeric_capacity_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(
                Path(directory) / "contracts.csv",
                "contract_id,cfd_round,project,technology,capacity_mw,term_years,strike_table_technology\n"
                "X,AR7,One,Offshore wind,lots,20,offshore\n",
            )
            with self.assertRaises(cc.ContractedCohortError):
                cc.load_contract_table(path)

    def test_a_missing_contract_table_is_refused(self) -> None:
        with self.assertRaises(cc.ContractedCohortError):
            cc.load_contract_table(Path(tempfile.gettempdir()) / "no-such-contract-table.csv")


class NameKeyTest(unittest.TestCase):
    def test_parenthetical_qualifiers_and_technology_words_are_removed(self) -> None:
        self.assertEqual(
            cc.site_name_core("Stornoway Wind Farm (second resubmission)"), cc.site_name_core("Stornoway Wind Farm")
        )
        self.assertEqual(cc.site_name_core("TwinHub (previously called Wave Hub Floating Wind)"), "twinhub")
        self.assertEqual(cc.site_name_core("Bilbo Solar Farm"), "bilbo")

    def test_extension_is_retained_so_a_scheme_and_its_extension_stay_distinct(self) -> None:
        self.assertNotEqual(
            cc.site_name_core("Lethans Wind Farm"), cc.site_name_core("Lethans Wind Farm Extension")
        )
        self.assertEqual(
            cc.site_name_core("Lethans Wind Farm Extension"),
            cc.site_name_core("Lethans Extension Wind Farm"),
        )

    def test_a_phase_marker_is_removed(self) -> None:
        self.assertEqual(cc.site_name_core("Berwick Bank Phase B"), cc.site_name_core("Berwick Bank Offshore Wind Farm"))

    def test_a_name_with_no_identifying_word_has_no_key(self) -> None:
        self.assertEqual(cc.site_name_core("Wind Farm"), "")


class NameIdentificationTest(unittest.TestCase):
    def test_an_unambiguous_register_match_carries_status_and_segment(self) -> None:
        extract = _synthetic_extract(
            _project(site_name="Test Wind Farm", technology_type="Wind Onshore", cost_row="Onshore wind")
        )
        register = {"AR4-TST-910": _contract_record(technology_type="Remote Island Wind", capacity=90.0)}
        named, ambiguous = cc.identify_contracts_by_name(extract, register=register, contract_rows=())
        self.assertEqual(ambiguous, {})
        self.assertEqual(named[1][0].strike_technology, "remote_island_wind")
        self.assertEqual(named[1][0].contract_ids, ("AR4-TST-910",))
        self.assertEqual(named[1][0].statuses, ("Pre-MDD",))

    def test_a_name_key_shared_by_two_sites_identifies_neither(self) -> None:
        extract = _synthetic_extract(
            _project(ref_id=1, site_name="Lethans Wind Farm"),
            _project(ref_id=2, site_name="Lethans Wind Farm (phase 2)"),
        )
        register = {"AR6-LEW-610": _contract_record(round_id="AR6", name="Lethans Wind Farm")}
        named, ambiguous = cc.identify_contracts_by_name(extract, register=register, contract_rows=())
        self.assertEqual(named, {})
        self.assertEqual(set(ambiguous), {1, 2})
        self.assertIn("cannot be attributed", ambiguous[1])

    def test_the_ambiguous_bucket_is_reported_rather_than_priced(self) -> None:
        assessment = cc.assess_project(
            _project(ref_id=1, site_name="Lethans Wind Farm"),
            prices={},
            terms={},
            ambiguous_identification="name key shared by two sites",
        )
        self.assertEqual(assessment.quality, cc.AMBIGUOUS_IDENTIFICATION)
        self.assertFalse(assessment.is_priced)

    def test_the_contract_table_sets_the_segment_where_the_register_only_names_the_family(self) -> None:
        extract = _synthetic_extract(_project(site_name="Berwick Bank Offshore Wind Farm", country="Scotland"))
        register = {
            "AR7-BBP-011": _contract_record(contract_id="AR7-BBP-011", name="Berwick Bank Phase B", capacity=460.0),
        }
        table = (
            _table_row(
                contract_id="AR7_BERWICK_BANK_B",
                project="Berwick Bank Phase B",
                capacity=1380.0,
                strike_technology="offshore_scotland",
            ),
        )
        named, ambiguous = cc.identify_contracts_by_name(extract, register=register, contract_rows=table)
        self.assertEqual(ambiguous, {})
        self.assertEqual(named[1][0].strike_technology, "offshore_scotland")
        self.assertAlmostEqual(named[1][0].weight_mw, 1380.0, places=1)
        self.assertEqual(named[1][0].contract_ids, ("AR7-BBP-011",))
        self.assertIn("contract table", named[1][0].source)

    def test_a_crosswalked_site_is_never_re_identified_by_name(self) -> None:
        extract = _synthetic_extract(_project(site_name="Test Wind Farm"))
        register = {"AR7-TST-001": _contract_record()}
        named, _ = cc.identify_contracts_by_name(
            extract, register=register, contract_rows=(), exclude_ref_ids={1}
        )
        self.assertEqual(named, {})


class GeographyTest(unittest.TestCase):
    def test_scottish_country_alone_does_not_assign_the_scottish_tranche(self) -> None:
        prices = {
            ("AR7", "offshore"): cc.SegmentPrice("AR7", "offshore", (_price("AR7", "offshore", 65.45, 6865.0),)),
            ("AR7", "offshore_scotland"): cc.SegmentPrice(
                "AR7", "offshore_scotland", (_price("AR7", "offshore_scotland", 64.23, 1380.0),)
            ),
        }
        assessment = cc.assess_project(
            _project(cfd_round="AR7", country="Scotland"), prices=prices, terms={"AR7": 20}
        )
        self.assertEqual(assessment.segments, ("offshore",))
        self.assertAlmostEqual(assessment.strike_2024 or 0.0, 91.20, delta=0.01)
        self.assertTrue(any("geography alone" in note for note in assessment.notes))


class LoadStrikeRowsTest(unittest.TestCase):
    def test_reads_every_published_row_with_its_notice(self) -> None:
        rows = cc.load_strike_rows()
        self.assertGreater(len(rows), 60)
        for row in rows:
            with self.subTest(row=(row.round_id, row.technology, row.delivery_year)):
                self.assertEqual(row.price_year, 2012)
                self.assertTrue(row.source)
                self.assertGreater(row.price_gbp_per_mwh, 0.0)

    def test_converts_the_published_pairs_to_2024_prices(self) -> None:
        """The four pairs DESNZ publishes in both bases fix the 1.39343 factor; each must reproduce."""
        prices = cc.segment_prices(cc.load_strike_rows())
        for round_id, technology, published_2024 in (
            ("AR7", "offshore", 91.20),
            ("AR7", "offshore_scotland", 89.49),
            ("AR7", "floating_offshore", 216.49),
            ("AR7a", "solar", 65.23),
            ("AR7a", "onshore", 72.24),
        ):
            with self.subTest(segment=(round_id, technology)):
                self.assertAlmostEqual(prices[(round_id, technology)].price_2024, published_2024, delta=0.05)

    def test_a_published_2024_pair_is_preferred_to_the_conversion(self) -> None:
        """DESNZ's own 2024 figures are used verbatim, so a table cannot print 65.24 beside a 65.23 notice."""
        prices = cc.segment_prices(cc.load_strike_rows())
        self.assertEqual(prices[("AR7a", "solar")].price_2024, 65.23)
        self.assertEqual(prices[("AR7a", "onshore")].price_2024, 72.24)
        self.assertEqual(prices[("AR7", "offshore_scotland")].price_2024, 89.49)
        self.assertEqual(prices[("AR7", "offshore_scotland")].price_2024_origins, "published")
        self.assertEqual(prices[("AR7", "offshore")].price_2024, 91.20)
        self.assertEqual(prices[("AR7", "offshore")].price_2024_origins, "published")
        self.assertEqual(prices[("AR4", "offshore")].price_2024_origins, "converted")

    def test_a_documented_2024_value_that_disagrees_with_the_factor_is_refused(self) -> None:
        row = cc.StrikePriceRow(
            round_id="AR9",
            technology="solar",
            delivery_year="2030-31",
            price_gbp_per_mwh=50.0,
            price_year=2012,
            capacity_mw=100.0,
            price_basis="2012 prices",
            source="notice:AR9",
            notes="GBP100.00 in 2024 prices",
        )
        with self.assertRaises(cc.ContractedCohortError):
            _ = row.price_2024

    def test_modelled_rounds_are_not_published_outcomes(self) -> None:
        rows = cc.load_strike_rows()
        modelled = [row for row in rows if row.round_id == "AR8_modelled"]
        self.assertTrue(modelled)
        self.assertTrue(all(row.is_modelled for row in modelled))
        published = cc.published_rows(rows)
        self.assertTrue(all(not row.round_id.endswith("_modelled") for row in published))
        self.assertEqual(len(published), len(rows) - len(modelled))

    def test_a_basis_without_a_sourced_deflator_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(
                Path(directory) / "strikes.csv",
                "cfd_round,technology,delivery_year,strike_price_gbp_per_mwh_2012,capacity_mw,price_basis,source\n"
                "AR9,offshore,2031-32,70.00,100.00,2020 prices,notice\n",
            )
            with self.assertRaises(cc.ContractedCohortError):
                cc.load_strike_rows(path)

    def test_a_non_positive_price_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(
                Path(directory) / "strikes.csv",
                "cfd_round,technology,delivery_year,strike_price_gbp_per_mwh_2012,capacity_mw,price_basis,source\n"
                "AR9,offshore,2031-32,0.00,100.00,2012 prices,notice\n",
            )
            with self.assertRaises(cc.ContractedCohortError):
                cc.load_strike_rows(path)

    def test_a_missing_table_is_refused(self) -> None:
        with self.assertRaises(cc.ContractedCohortError):
            cc.load_strike_rows(Path(tempfile.gettempdir()) / "no-such-strike-table.csv")


class SegmentPriceTest(unittest.TestCase):
    def test_a_round_with_several_delivery_years_is_a_weighted_range_not_a_pick(self) -> None:
        prices = cc.segment_prices(cc.load_strike_rows())
        ar1 = prices[("AR1", "offshore")]
        self.assertFalse(ar1.is_single_row)
        self.assertEqual(len(ar1.rows), 2)
        expected = (119.89 * 714.0 + 114.39 * 448.0) / (714.0 + 448.0) * cc.admin_strikes.CPI_2012_TO_2024
        self.assertAlmostEqual(ar1.price_2024, expected, places=4)
        self.assertAlmostEqual(ar1.minimum_2024, 114.39 * cc.admin_strikes.CPI_2012_TO_2024, places=4)
        self.assertAlmostEqual(ar1.maximum_2024, 119.89 * cc.admin_strikes.CPI_2012_TO_2024, places=4)
        self.assertEqual(ar1.delivery_years, "2017-18|2018-19")

    def test_a_single_row_segment_is_exact(self) -> None:
        prices = cc.segment_prices(cc.load_strike_rows())
        self.assertTrue(prices[("AR6", "offshore")].is_single_row)

    def test_scottish_and_permitted_reduction_tranches_are_not_pooled_into_generic_offshore(self) -> None:
        prices = cc.segment_prices(cc.load_strike_rows())
        self.assertEqual([row.price_gbp_per_mwh for row in prices[("AR7", "offshore")].rows], [65.45])
        self.assertEqual(len(prices[("AR7", "offshore_scotland")].rows), 1)
        self.assertEqual(len(prices[("AR6", "offshore_permitted_reduction")].rows), 1)
        self.assertNotIn("offshore_scotland", {row.technology for row in prices[("AR7", "offshore")].rows})

    def test_an_unweighted_mean_is_used_when_a_row_carries_no_capacity(self) -> None:
        segment = cc.SegmentPrice(
            round_id="AR9",
            technology="offshore",
            rows=(_price("AR9", "offshore", 60.0, None), _price("AR9", "offshore", 70.0, None)),
        )
        self.assertAlmostEqual(segment.price_2024, 65.0 * cc.admin_strikes.CPI_2012_TO_2024, places=6)


class RoundTermsTest(unittest.TestCase):
    def test_each_round_carries_its_own_term(self) -> None:
        terms = cc.load_round_terms()
        self.assertEqual(terms["AR1"], 15)
        self.assertEqual(terms["AR6"], 15)
        self.assertEqual(terms["AR7"], 20)
        self.assertEqual(terms["AR7a"], 20)
        self.assertEqual(terms["Investment Contract"], 15)

    def test_conflicting_terms_in_one_round_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = _write(
                Path(directory) / "contracts.csv",
                "contract_id,cfd_round,project,technology,term_years\n"
                "A,AR6,One,Offshore wind,15\n"
                "B,AR6,Two,Offshore wind,20\n",
            )
            with self.assertRaises(cc.ContractedCohortError):
                cc.load_round_terms(path)

    def test_a_round_absent_from_the_table_is_absent_from_the_map(self) -> None:
        terms = cc.load_round_terms()
        self.assertNotIn("AR8", terms)


class ContractSliceTest(unittest.TestCase):
    def test_multi_contract_projects_keep_one_slice_per_round_and_segment(self) -> None:
        slices = cc.load_contract_slices()
        hornsea3 = slices[2472]
        by_round = {(item.round_id, item.strike_technology): item for item in hornsea3}
        self.assertEqual(set(by_round), {("AR4", "offshore"), ("AR6", "offshore_permitted_reduction")})
        self.assertAlmostEqual(by_round[("AR4", "offshore")].weight_mw, 2146.1)
        self.assertAlmostEqual(by_round[("AR6", "offshore_permitted_reduction")].weight_mw, 1080.0)
        self.assertTrue(all(item.contract_ids for item in hornsea3))

    def test_the_register_marks_a_terminated_contract(self) -> None:
        slices = cc.load_contract_slices()
        hornsea4 = slices[2473]
        self.assertTrue(hornsea4)
        self.assertTrue(all(item.is_terminated for item in hornsea4))

    def test_a_segment_is_taken_from_the_register_when_the_crosswalk_is_blank(self) -> None:
        """A blank ``cfd_technology`` is filled from the register's per-contract technology label."""
        with tempfile.TemporaryDirectory() as directory:
            register = _write(
                Path(directory) / "register.csv",
                "CFD_ID,Name_of_CFD_Unit,Allocation_Round,Technology_Type,Status,Maximum_Contract_Capacity_MW\n"
                "AR3-RIW-001,Test Remote Island Wind,Allocation Round 3,Remote Island Wind,Pre-MDD,10.0\n",
            )
            crosswalk = _write(
                Path(directory) / "crosswalk.csv",
                "repd_ref_id,site_name,carrier,site_capacity_mw,cfd_round,contracted_mw,cfd_ids,cfd_technology,action,source\n"
                "1,Test,wind_onshore,10.0,AR3,10.0,AR3-RIW-001,,apply_contract,test\n",
            )
            slices = cc.load_contract_slices(
                crosswalk, register=cc.load_contract_register(register)
            )
        self.assertEqual(slices[1][0].strike_technology, "remote_island_wind")
        self.assertEqual(slices[1][0].statuses, ("Pre-MDD",))

    def test_a_missing_crosswalk_is_refused(self) -> None:
        with self.assertRaises(cc.ContractedCohortError):
            cc.load_contract_slices(Path(tempfile.gettempdir()) / "no-such-crosswalk.csv")


class AssessProjectTest(unittest.TestCase):
    def setUp(self) -> None:
        self.prices = {
            ("AR7", "offshore"): cc.SegmentPrice("AR7", "offshore", (_price("AR7", "offshore", 65.45, 6865.0),)),
            ("AR4", "offshore"): cc.SegmentPrice(
                "AR4", "offshore", (_price("AR4", "offshore", 37.35, 6994.34),)
            ),
            ("AR4", "solar"): cc.SegmentPrice(
                "AR4",
                "solar",
                (_price("AR4", "solar", 45.99, 251.38, "2023-24"), _price("AR4", "solar", 45.99, 1958.03, "2024-25")),
            ),
            ("AR1", "offshore"): cc.SegmentPrice(
                "AR1",
                "offshore",
                (_price("AR1", "offshore", 119.89, 714.0, "2017-18"), _price("AR1", "offshore", 114.39, 448.0, "2018-19")),
            ),
            ("AR7a", "onshore"): cc.SegmentPrice("AR7a", "onshore", (_price("AR7a", "onshore", 51.85, 1306.18),)),
            ("AR3", "remote_island_wind"): cc.SegmentPrice(
                "AR3", "remote_island_wind", (_price("AR3", "remote_island_wind", 39.65, 225.72, "2023-24"),)
            ),
            ("AR7", "floating_offshore"): cc.SegmentPrice(
                "AR7", "floating_offshore", (_price("AR7", "floating_offshore", 155.37, 192.5),)
            ),
        }
        self.terms = {"AR1": 15, "AR3": 15, "AR4": 15, "AR7": 20, "AR7a": 20}

    def test_a_single_slice_with_a_single_row_is_exact(self) -> None:
        assessment = cc.assess_project(_project(), prices=self.prices, terms=self.terms)
        self.assertEqual(assessment.quality, cc.EXACT)
        self.assertTrue(assessment.is_priced)
        self.assertAlmostEqual(assessment.strike_2024, 65.45 * cc.admin_strikes.CPI_2012_TO_2024, places=4)
        self.assertEqual(assessment.price_rows_used, 1)

    def test_a_single_slice_with_several_rows_is_a_round_average_with_a_range(self) -> None:
        assessment = cc.assess_project(
            _project(cfd_round="AR1"), prices=self.prices, terms=self.terms
        )
        self.assertEqual(assessment.quality, cc.ROUND_AVERAGE)
        self.assertLess(assessment.strike_min_2024, assessment.strike_2024)
        self.assertGreater(assessment.strike_max_2024, assessment.strike_2024)

    def test_two_contract_slices_are_blended_by_contracted_capacity(self) -> None:
        slices = {
            1: (_slice("AR4", "offshore", 300.0), _slice("AR7", "offshore", 100.0)),
        }
        assessment = cc.assess_project(
            _project(cfd_round="AR7"), prices=self.prices, terms=self.terms, slices_by_ref=slices
        )
        self.assertEqual(assessment.quality, cc.BLENDED)
        expected = (300.0 * 37.35 + 100.0 * 65.45) / 400.0 * cc.admin_strikes.CPI_2012_TO_2024
        self.assertAlmostEqual(assessment.strike_2024, expected, places=4)
        self.assertEqual(assessment.terms, (15, 20))

    def test_a_terminated_contract_leaves_the_project_unpriced(self) -> None:
        slices = {1: (_slice("AR7", "offshore", 100.0, statuses=("Terminated",)),)}
        assessment = cc.assess_project(
            _project(), prices=self.prices, terms=self.terms, slices_by_ref=slices
        )
        self.assertEqual(assessment.quality, cc.TERMINATED)
        self.assertFalse(assessment.is_priced)

    def test_a_terminated_slice_is_dropped_and_the_live_slice_priced(self) -> None:
        slices = {
            1: (
                _slice("AR4", "offshore", 100.0, statuses=("Terminated",)),
                _slice("AR7", "offshore", 50.0, statuses=("Pre-MDD",)),
            ),
        }
        assessment = cc.assess_project(
            _project(), prices=self.prices, terms=self.terms, slices_by_ref=slices
        )
        self.assertEqual(assessment.quality, cc.EXACT)
        self.assertEqual(len(assessment.dropped_slices), 1)
        self.assertTrue(any("Terminated" in note for note in assessment.notes))

    def test_a_floating_contract_has_no_audited_cost_row(self) -> None:
        slices = {1: (_slice("AR7", "floating_offshore", 100.0),)}
        assessment = cc.assess_project(
            _project(), prices=self.prices, terms=self.terms, slices_by_ref=slices
        )
        self.assertEqual(assessment.quality, cc.UNPRICED_SEGMENT)
        self.assertIn("floating offshore", assessment.reason)
        self.assertFalse(assessment.is_priced)

    def test_a_round_with_no_published_price_is_unpriced(self) -> None:
        assessment = cc.assess_project(
            _project(cfd_round="AR6"), prices=self.prices, terms=self.terms
        )
        self.assertEqual(assessment.quality, cc.NO_PUBLISHED_PRICE)
        self.assertIn("AR6/offshore", assessment.reason)

    def test_an_ambiguous_round_label_is_refused_rather_than_guessed(self) -> None:
        assessment = cc.assess_project(
            _project(cfd_round="AR6 & AR7a", technology_type="Solar Photovoltaics", cost_row="Solar PV"),
            prices=self.prices,
            terms=self.terms,
        )
        self.assertEqual(assessment.quality, cc.AMBIGUOUS_ROUND)
        self.assertFalse(assessment.is_priced)
        self.assertEqual(assessment.project.capacity_mw, 100.0)

    def test_delivered_and_planning_schemes_are_out_of_scope(self) -> None:
        for bucket in ("delivered", "planning", "withdrawn"):
            with self.subTest(bucket=bucket):
                assessment = cc.assess_project(
                    _project(bucket=bucket), prices=self.prices, terms=self.terms
                )
                self.assertEqual(assessment.quality, cc.OUT_OF_SCOPE)
                self.assertFalse(assessment.is_priced)

    def test_the_register_round_seven_onshore_label_resolves_to_ar7a(self) -> None:
        slices = {1: (_slice("AR7", "onshore", 100.0),)}
        assessment = cc.assess_project(
            _project(technology_type="Wind Onshore", cost_row="Onshore wind", cfd_round="AR7a"),
            prices=self.prices,
            terms=self.terms,
            slices_by_ref=slices,
        )
        self.assertEqual(assessment.quality, cc.EXACT)
        self.assertEqual(assessment.rounds, ("AR7a",))
        self.assertAlmostEqual(assessment.strike_2024, 51.85 * cc.admin_strikes.CPI_2012_TO_2024, places=4)
        self.assertTrue(any("AR7a" in note for note in assessment.notes))

    def test_a_generic_onshore_contract_in_ar3_takes_the_remote_island_row(self) -> None:
        assessment = cc.assess_project(
            _project(technology_type="Wind Onshore", cost_row="Onshore wind", cfd_round="AR3"),
            prices=self.prices,
            terms=self.terms,
        )
        self.assertEqual(assessment.segments, ("remote_island_wind",))
        self.assertTrue(any("remote-island" in note for note in assessment.notes))


class RepriceTest(unittest.TestCase):
    def test_required_tariff_is_monotone_in_the_debt_rate_and_falls_with_the_discount(self) -> None:
        grid = _grid().filter(pl.col("technology") == "Offshore wind")
        without = grid.filter(pl.col("green_discount_bps") == 0.0).sort("debt_rate")
        with_250 = grid.filter(
            (pl.col("green_discount_bps") == 250.0) & (pl.col("debt_rate") == 0.07)
        )["required_tariff_gbp_per_mwh"][0]
        at_7 = without.filter(pl.col("debt_rate") == 0.07)["required_tariff_gbp_per_mwh"][0]
        self.assertGreater(float(at_7), float(with_250))

    def test_the_twenty_year_requirement_agrees_with_the_r2_screen(self) -> None:
        """The grid and R2's pipeline screen price the same cell through the same engine and inputs."""
        grid = _grid()
        value = grid.filter(
            (pl.col("technology") == "Offshore wind")
            & (pl.col("contract_term_years") == 20)
            & (pl.col("debt_rate") == 0.07)
            & (pl.col("green_discount_bps") == 0.0)
        )["required_tariff_gbp_per_mwh"][0]
        cohort = ps.Cohort(cost_row="Offshore wind", bucket="consented", capacity_mw=1.0, projects=1)
        screen = ps.screen([cohort], debt_rates=(0.07,), green_discounts_bps=(0.0,))
        self.assertAlmostEqual(float(value), float(screen["required_tariff_gbp_per_mwh"][0]), delta=0.01)

    def test_the_legacy_engine_reproduces_the_published_r2_5_figures(self) -> None:
        """Not hand references: the legacy switch must reproduce R2.5 as published before the audit."""
        from schema import LEGACY_ENGINE_SETTINGS

        def legacy(technology: str, rate: float) -> float:
            return cc.required_tariff_at(
                technology, 20, rate, include_insurance=False, engine_overrides=LEGACY_ENGINE_SETTINGS,
                merchant_price_per_mwh="zero",
            )

        self.assertAlmostEqual(legacy("Offshore wind", 0.07), 110.68, delta=0.02)
        self.assertAlmostEqual(legacy("Offshore wind", 0.0), 98.54, delta=0.02)
        self.assertAlmostEqual(legacy("Solar PV", 0.0), 57.02, delta=0.02)
        self.assertAlmostEqual(legacy("Solar PV", 0.07), 67.21, delta=0.02)
        self.assertAlmostEqual(legacy("Solar PV", 0.045), 62.78, delta=0.02)

    def test_a_15_year_term_requires_more_revenue_than_a_20_year_term(self) -> None:
        """True when the post-contract years earn nothing. Under the central merchant case it reverses:
        the EEP post-2045 merchant price exceeds the 20-year strike, so a shorter contract needs less."""
        grid = _grid_zero().filter(
            (pl.col("technology") == "Offshore wind") & (pl.col("debt_rate") == 0.07)
            & (pl.col("green_discount_bps") == 0.0)
        )
        by_term = {row["contract_term_years"]: row["required_tariff_gbp_per_mwh"] for row in grid.iter_rows(named=True)}
        self.assertGreater(by_term[15], by_term[20])

    def test_headroom_sign_and_bank_rate_agree_with_the_row(self) -> None:
        frame = _repriced()
        self.assertGreater(frame.height, 0)
        for row in frame.sample(50, seed=1).iter_rows(named=True):
            with self.subTest(row=(row["site_name"], row["debt_rate"])):
                self.assertEqual(
                    row["clears_fixed_strike"],
                    row["required_tariff_gbp_per_mwh"] <= row["strike_gbp_per_mwh_2024"],
                )
                self.assertEqual(row["headroom_gbp_per_mwh"] >= 0, row["clears_fixed_strike"])
                self.assertAlmostEqual(row["bank_rate"], row["debt_rate"] - 0.025, places=6)
                self.assertAlmostEqual(
                    row["headroom_gbp_per_mwh"],
                    row["strike_gbp_per_mwh_2024"] - row["required_tariff_gbp_per_mwh"],
                    delta=0.02,
                )

    def test_the_delta_row_prices_exactly_what_the_undiscounted_lower_rate_prices(self) -> None:
        """At the same effective debt rate the tariff is identical, so δ moves the row one grid point."""
        frame = _repriced().filter(
            (pl.col("site_name") == "Berwick Bank Offshore Wind Farm")
            & (pl.col("green_discount_bps") == 250.0)
            & (pl.col("debt_rate") == 0.07)
        )
        self.assertEqual(frame.height, 1)
        undiscounted = _repriced().filter(
            (pl.col("site_name") == "Berwick Bank Offshore Wind Farm")
            & (pl.col("green_discount_bps") == 0.0)
            & (pl.col("debt_rate") == 0.045)
        )["required_tariff_gbp_per_mwh"][0]
        self.assertAlmostEqual(frame["required_tariff_gbp_per_mwh"][0], undiscounted, places=2)

    def test_a_grid_without_the_populations_cells_is_refused(self) -> None:
        grid = cc.required_tariff_grid(
            technologies=("Solar PV",), terms=(20,), debt_rates=(0.07,), discounts=(0.0,)
        )
        with self.assertRaises(cc.ContractedCohortError):
            cc.reprice(_assessments(), grid=grid)

    def test_the_offshore_ar7_gap_is_a_financing_gap_not_a_non_debt_gap(self) -> None:
        """Corrected engine (audit 2026-12-09): at a zero commercial debt rate offshore 20-year revenue is
        below the 91.20 AR7 strike, so the cohort's shortfall at 7.00% is in the cost of money. The legacy
        engine put the zero-debt floor above the strike (98.54), which the earlier record reported."""
        floor = cc.non_debt_floor(terms=(20,), merchant_price_per_mwh="zero")
        offshore = floor.filter(pl.col("technology") == "Offshore wind").row(0, named=True)
        self.assertLess(offshore["required_at_zero_debt"], 91.20)
        self.assertGreater(offshore["required_at_reference_debt"], 91.20)
        self.assertLess(offshore["required_at_zero_debt"], offshore["required_at_two_pct_debt"])
        self.assertLess(offshore["required_at_two_pct_debt"], offshore["required_at_reference_debt"])
        solar = floor.filter(pl.col("technology") == "Solar PV").row(0, named=True)
        self.assertLess(solar["required_at_zero_debt"], 65.24)

    def test_the_single_cell_helper_agrees_with_the_grid(self) -> None:
        grid_value = _grid().filter(
            (pl.col("technology") == "Solar PV") & (pl.col("contract_term_years") == 20)
            & (pl.col("debt_rate") == 0.07) & (pl.col("green_discount_bps") == 0.0)
        )["required_tariff_gbp_per_mwh"][0]
        self.assertAlmostEqual(
            cc.required_tariff_at("Solar PV", 20, 0.07), float(grid_value), places=2
        )


class RealPopulationTest(unittest.TestCase):
    def test_the_contracted_population_reconciles_with_r2(self) -> None:
        frame = cc.reconcile_repd_contract_capacity(_extract())
        consented = frame.filter((pl.col("bucket") == "consented") & (pl.col("technology") == "All three"))
        committed = frame.filter((pl.col("bucket") == "committed") & (pl.col("technology") == "All three"))
        # R2 published 27.62 GW; the floating schemes (now relabelled and unpriced, audit D-M6) leave it.
        floating = sum(
            p.capacity_mw
            for p in _extract().projects
            if p.technology_type == ps.FLOATING_LABEL and p.bucket == "consented" and p.is_contracted
        )
        self.assertGreater(floating, 0.0)
        self.assertAlmostEqual(float(consented["capacity_gw"][0]), 27.62 - floating / 1000.0, places=2)
        # R2 prints committed contracted capacity only as per-technology rows (11.84 + 2.01 + 1.70); this
        # publishes their 15.55 GW total, which is what every record built on this module must use.
        self.assertAlmostEqual(float(committed["capacity_gw"][0]), 15.55, places=2)

    def test_only_the_three_priceable_technologies_and_two_buckets_are_assessed(self) -> None:
        assessments = _assessments()
        self.assertEqual({item.cost_row for item in assessments}, set(cc.TECHNOLOGIES) | {None})
        self.assertEqual({item.project.technology_type for item in assessments},
                         {"Wind Offshore", "Wind Onshore", "Solar Photovoltaics", ps.FLOATING_LABEL})
        for item in assessments:
            if item.cost_row is None:
                with self.subTest(site=item.project.site_name):
                    self.assertEqual(item.project.technology_type, ps.FLOATING_LABEL)
                    self.assertFalse(item.is_priced)
        in_scope = {item.project.bucket for item in assessments if item.is_priced}
        self.assertEqual(in_scope, {"consented", "committed"})

    def test_every_priced_project_carries_a_strike_and_every_exclusion_a_reason(self) -> None:
        for item in _assessments():
            with self.subTest(ref_id=item.project.ref_id):
                if item.is_priced:
                    self.assertIsNotNone(item.strike_2024)
                    self.assertGreater(item.strike_2024 or 0.0, 0.0)
                    self.assertTrue(item.slices)
                    self.assertTrue(item.terms)
                else:
                    self.assertTrue(item.reason)

    def test_priced_and_excluded_capacity_account_for_the_whole_population(self) -> None:
        assessments = _assessments()
        in_scope = [item for item in assessments if item.project.bucket in cc.IN_SCOPE_BUCKETS]
        total = sum(item.project.capacity_mw for item in in_scope)
        priced = sum(item.project.capacity_mw for item in in_scope if item.is_priced)
        excluded = cc.exclusions_table(assessments).filter(
            pl.col("bucket").is_in(list(cc.IN_SCOPE_BUCKETS))
        )["capacity_mw"].sum()
        self.assertAlmostEqual(total, 43164.21, delta=0.5)
        self.assertAlmostEqual(priced + float(excluded), total, delta=0.5)

    def test_the_floating_projects_are_reported_unpriced_with_their_reason(self) -> None:
        unpriced = {item.project.site_name: item for item in _assessments() if item.quality == cc.UNPRICED_SEGMENT}
        for site in ("Green Volt - Offshore Wind Farm", "Pentland Floating Offshore Wind Farm",
                     "Erebus - Floating Offshore Wind Demonstration Project"):
            with self.subTest(site=site):
                self.assertIn(site, unpriced)
                self.assertIn("floating", unpriced[site].reason)

    def test_a_terminated_contract_is_not_priced_at_its_old_strike(self) -> None:
        by_site = {item.project.site_name: item for item in _assessments()}
        for site in ("Hornsea 4", "The East Anglia Array - Norfolk Boreas"):
            with self.subTest(site=site):
                self.assertEqual(by_site[site].quality, cc.TERMINATED)
                self.assertFalse(by_site[site].is_priced)

    def test_terminated_contracts_outside_the_crosswalk_are_caught_by_name(self) -> None:
        """Stornoway and TwinHub have no crosswalk row; the register still excludes them."""
        by_site = {item.project.site_name: item for item in _assessments()}
        stornoway = by_site["Stornoway Wind Farm (second resubmission)"]
        twinhub = by_site["TwinHub (previously called Wave Hub Floating Wind)"]
        for site, assessment in (("Stornoway", stornoway), ("TwinHub", twinhub)):
            with self.subTest(site=site):
                self.assertEqual(assessment.quality, cc.TERMINATED)
                self.assertFalse(assessment.is_priced)
                self.assertTrue(assessment.dropped_slices)
                self.assertTrue(all(item.is_terminated for item in assessment.dropped_slices))
        priced_refs = set(_repriced()["ref_id"].to_list())
        self.assertNotIn(stornoway.project.ref_id, priced_refs)
        self.assertNotIn(twinhub.project.ref_id, priced_refs)

    def test_twinhub_is_never_priced_as_fixed_bottom_offshore(self) -> None:
        twinhub = next(
            item for item in _assessments()
            if item.project.site_name == "TwinHub (previously called Wave Hub Floating Wind)"
        )
        self.assertEqual(twinhub.dropped_slices[0].strike_technology, "floating_offshore")
        self.assertNotIn("offshore", [item.slice.strike_technology for item in twinhub.slices])
        frame = _repriced().filter(pl.col("ref_id") == twinhub.project.ref_id)
        self.assertTrue(frame.is_empty())

    def test_no_site_with_an_all_terminated_identified_contract_is_priced(self) -> None:
        """The invariant behind the two regressions above, applied to every named identification."""
        register = cc.load_contract_register()
        crosswalk = cc.load_contract_slices(register=register)
        named, _ = cc.identify_contracts_by_name(
            _extract(),
            register=register,
            contract_rows=cc.load_contract_table(),
            exclude_ref_ids=crosswalk.keys(),
        )
        by_ref = {item.project.ref_id: item for item in _assessments()}
        checked = 0
        for ref_id, slices in named.items():
            if slices and all(item.is_terminated for item in slices):
                checked += 1
                with self.subTest(ref_id=ref_id, site=by_ref[ref_id].project.site_name):
                    self.assertFalse(by_ref[ref_id].is_priced)
        self.assertGreaterEqual(checked, 2)
        terminated_ids = {
            record.contract_id
            for record in register.values()
            if record.status.strip().lower() == "terminated"
        }
        self.assertGreaterEqual(len(terminated_ids), checked)

    def test_the_ambiguous_round_label_is_settled_by_contract_level_evidence(self) -> None:
        """Carlton's REPD label names two rounds, but its register contract is a single AR6 award."""
        carlton = [item for item in _assessments() if item.project.site_name == "Carlton Solar Farm"]
        self.assertEqual(len(carlton), 1)
        self.assertEqual(carlton[0].quality, cc.EXACT)
        self.assertTrue(carlton[0].is_priced)
        self.assertAlmostEqual(carlton[0].project.capacity_mw, 49.99, places=2)
        self.assertEqual(carlton[0].rounds, ("AR6",))
        self.assertEqual(carlton[0].slices[0].slice.contract_ids, ("AR6-CAS-700",))
        self.assertAlmostEqual(carlton[0].strike_2024 or 0.0, 69.77, delta=0.02)

    def test_the_ar7_offshore_cohort_is_priced_from_contract_evidence(self) -> None:
        ar7 = [
            item for item in _assessments() if item.project.cfd_round == "AR7" and item.is_priced
        ]
        self.assertTrue(ar7)
        by_site = {item.project.site_name: item for item in ar7}
        berwick = by_site["Berwick Bank Offshore Wind Farm"]
        self.assertEqual(berwick.quality, cc.EXACT)
        self.assertAlmostEqual(berwick.strike_2024 or 0.0, 89.49, delta=0.01)
        for name, item in by_site.items():
            if name == "Berwick Bank Offshore Wind Farm":
                continue
            with self.subTest(site=name):
                self.assertEqual(item.quality, cc.EXACT)
                self.assertAlmostEqual(item.strike_2024 or 0.0, 91.20, delta=0.05)

    def test_berwick_bank_takes_the_scottish_tranche_from_the_contract_table(self) -> None:
        """The segment comes from the contract table's Berwick Bank Phase B row, not from Scotland."""
        by_site = {item.project.site_name: item for item in _assessments()}
        berwick = by_site["Berwick Bank Offshore Wind Farm"]
        self.assertEqual(berwick.segments, ("offshore_scotland",))
        self.assertAlmostEqual(berwick.strike_2024 or 0.0, 89.49, delta=0.01)
        self.assertEqual(len(berwick.slices), 1)
        source = berwick.slices[0].slice.source
        self.assertIn("contract table", source)
        self.assertIn("Berwick Bank Phase B", source)
        self.assertIn("offshore_scotland", source)
        self.assertIn("AR7-BBP-011", berwick.slices[0].slice.contract_ids)
        self.assertAlmostEqual(berwick.slices[0].slice.weight_mw, 1380.0, places=1)

    def test_a_multi_contract_project_is_blended_rather_than_single_priced(self) -> None:
        by_site = {item.project.site_name: item for item in _assessments()}
        hornsea3 = by_site["Hornsea 3"]
        self.assertEqual(hornsea3.quality, cc.BLENDED)
        self.assertEqual(hornsea3.segments, ("offshore", "offshore_permitted_reduction"))
        self.assertTrue(52.04 < (hornsea3.strike_2024 or 0.0) < 82.04)

    def test_assignment_summary_counts_every_contracted_project_once(self) -> None:
        summary = cc.assignment_summary(_assessments())
        contracted = sum(1 for item in _assessments() if item.project.bucket in cc.IN_SCOPE_BUCKETS)
        self.assertEqual(int(summary["projects"].sum()), contracted)
        self.assertAlmostEqual(float(summary["capacity_gw"].sum()), 43.16, delta=0.02)


class AggregateTest(unittest.TestCase):
    def test_cohort_summary_covers_the_priced_frame(self) -> None:
        frame = _repriced()
        summary = cc.cohort_summary(frame, debt_rate=0.07, discount_bps=0.0)
        at_reference = frame.filter((pl.col("debt_rate") == 0.07) & (pl.col("green_discount_bps") == 0.0))
        self.assertAlmostEqual(
            float(summary["capacity_mw"].sum()), float(at_reference["capacity_mw"].sum()), delta=0.2
        )
        self.assertAlmostEqual(
            float(summary["clearing_mw"].sum()),
            float(at_reference.filter(pl.col("clears_fixed_strike"))["capacity_mw"].sum()),
            delta=0.2,
        )

    def test_clearing_by_rate_shares_are_between_zero_and_one_hundred(self) -> None:
        table = cc.clearing_by_rate(_repriced())
        for row in table.iter_rows(named=True):
            with self.subTest(rate=row["debt_rate"]):
                self.assertGreaterEqual(row["clearing_share_pct"], 0.0)
                self.assertLessEqual(row["clearing_share_pct"], 100.0)
                self.assertLessEqual(row["clearing_gw"], row["total_gw"])

    def test_the_ar7_offshore_cohort_requires_more_than_its_strike_at_seven_per_cent(self) -> None:
        """With no merchant tail. The central case reverses it (see MerchantTailTest)."""
        table = cc.cohort_summary(_repriced_zero(), debt_rate=0.07)
        ar7 = table.filter((pl.col("cfd_round") == "AR7") & (pl.col("technology") == "Offshore wind"))
        row = ar7.row(0, named=True)
        self.assertAlmostEqual(row["strike_weighted_2024"], 90.54, places=2)
        self.assertAlmostEqual(row["strike_min_2024"], 89.49, places=2)
        self.assertAlmostEqual(row["strike_max_2024"], 91.20, places=2)
        self.assertLess(row["headroom_gbp_per_mwh"], 0.0)
        self.assertEqual(row["clearing_share_pct"], 0.0)

    def test_ar7a_solar_clears_at_a_250_bps_discount_at_the_reference_rate(self) -> None:
        """The cohort is not restored by any discount -- it is restored by 250 bps, and the table says so."""
        frame = _repriced()
        selection = frame.filter(
            (pl.col("cfd_round") == "AR7a")
            & (pl.col("technology") == "Solar PV")
            & (pl.col("debt_rate") == 0.07)
        )
        at_zero = selection.filter(pl.col("green_discount_bps") == 0.0)
        at_250 = selection.filter(pl.col("green_discount_bps") == 250.0)
        self.assertGreater(at_zero.height, 0)
        # Committed (post-FID) capacity carries no green-discount row (audit D-M6): only consented does.
        consented_at_zero = at_zero.filter(pl.col("bucket") == "consented")
        self.assertEqual(at_250.height, consented_at_zero.height)
        self.assertTrue((at_250["bucket"] == "consented").all())
        # The δ = 250 row at 7.00% prices what the undiscounted 4.50% row prices.
        at_450 = frame.filter(
            (pl.col("cfd_round") == "AR7a") & (pl.col("technology") == "Solar PV")
            & (pl.col("debt_rate") == 0.045) & (pl.col("green_discount_bps") == 0.0)
        )
        self.assertAlmostEqual(
            float(at_250["required_tariff_gbp_per_mwh"][0]), float(at_450["required_tariff_gbp_per_mwh"][0]), places=2
        )
        self.assertTrue(at_250["clears_fixed_strike"].all())
        self.assertAlmostEqual(float(at_250["strike_gbp_per_mwh_2024"][0]), 65.23, delta=0.01)
        # Corrected engine: the AR7a solar cohort clears its strike at 7.00% without a discount.
        self.assertTrue(at_zero["clears_fixed_strike"].all())

    def test_the_rate_profile_is_flat_because_the_cohort_is_homogeneous(self) -> None:
        profile = cc.rate_profile(_repriced_zero(), round_id="AR7", technology="Offshore wind").sort("debt_rate")
        self.assertEqual(profile["capacity_mw"].unique().to_list(), [10635.0])
        self.assertEqual(profile["required_tariff_gbp_per_mwh"].to_list(),
                         sorted(profile["required_tariff_gbp_per_mwh"].to_list()))
        shares = profile["clearing_share_pct"].to_list()
        self.assertEqual(shares, sorted(shares, reverse=True))
        self.assertEqual(shares[-1], 0.0)

    def test_the_largest_projects_table_is_capacity_ordered_and_priced(self) -> None:
        largest = cc.largest_projects(_repriced(), limit=5)
        self.assertEqual(largest.height, 5)
        capacities = largest["capacity_mw"].to_list()
        self.assertEqual(capacities, sorted(capacities, reverse=True))
        self.assertTrue(all(value > 0 for value in largest["strike_gbp_per_mwh_2024"].to_list()))

    def test_the_round_capacity_check_states_the_site_versus_contract_gap(self) -> None:
        check = cc.round_capacity_check(_assessments())
        ar7 = check.filter((pl.col("cfd_round") == "AR7") & (pl.col("technology") == "Offshore wind")).row(0, named=True)
        self.assertAlmostEqual(ar7["repd_site_gw"], 10.635, places=3)
        self.assertAlmostEqual(ar7["published_round_gw"], 8.245, places=3)
        self.assertAlmostEqual(ar7["difference_pct"], 29.0, delta=0.1)


class OutputTest(unittest.TestCase):
    def test_the_csv_set_is_written_and_reread(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            paths = cc.write_outputs(
                Path(directory), assessments=_assessments(), grid=_grid()
            )
            names = {path.name for path in paths}
            self.assertEqual(
                names,
                {
                    "project_repricing.csv",
                    "strike_assignments.csv",
                    "cohort_summary.csv",
                    "assignment_coverage.csv",
                    "exclusions.csv",
                    "reconciliation.csv",
                    "clearing_by_rate.csv",
                    "round_capacity_check.csv",
                },
            )
            for path in paths:
                with self.subTest(path=path.name):
                    self.assertTrue(path.is_file())
                    self.assertGreater(path.stat().st_size, 0)
            repricing = pl.read_csv(
                Path(directory) / "project_repricing.csv", schema_overrides={"contract_terms": pl.Utf8}
            )
            priced_projects = len({item.project.ref_id for item in _assessments() if item.is_priced})
            committed = len(
                {item.project.ref_id for item in _assessments() if item.is_priced and item.project.bucket == "committed"}
            )
            # Committed (post-FID) projects carry only the δ = 0 rows (audit D-M6).
            self.assertEqual(
                repricing.height,
                (priced_projects - committed) * len(SMALL_RATES) * len(SMALL_DISCOUNTS) + committed * len(SMALL_RATES),
            )
            for column in (
                "ref_id", "site_name", "operator", "technology", "bucket", "cfd_round", "strike_segments",
                "contract_terms", "strike_assignment", "capacity_mw", "strike_gbp_per_mwh_2024",
                "headroom_pct", "clears_fixed_strike", "strike_source", "cost_source",
            ):
                self.assertIn(column, repricing.columns)
            assignments = pl.read_csv(Path(directory) / "strike_assignments.csv")
            self.assertGreaterEqual(assignments.height, priced_projects)
            self.assertIn("price_source", assignments.columns)
            self.assertIn("slice_source", assignments.columns)

    def test_the_markdown_report_states_the_reference_rate_tables(self) -> None:
        report = cc.markdown_report(assessments=_assessments())
        self.assertIn("Reconciliation of R2's contracted population", report)
        self.assertIn("Strike-assignment coverage", report)
        self.assertIn("AR7", report)

    def test_the_document_tables_agree_with_the_csv_outputs(self) -> None:
        """Every figure a record quotes is rendered from the same frame the CSV set is written from."""
        pool = _assessments()
        full = cc.reprice(pool)
        report = cc.markdown_report(assessments=pool)
        clearing = cc.clearing_by_rate(full).filter(pl.col("debt_rate") == 0.07).row(0, named=True)
        self.assertIn(
            f"| 7.00% | 4.50% | {clearing['total_gw']:.2f} | {clearing['clearing_gw']:.2f} | "
            f"{clearing['clearing_share_pct']:.2f} | {clearing['site_total_gw']:.2f} |",
            report,
        )
        consented = cc.clearing_by_rate(full, buckets=("consented",)).filter(pl.col("debt_rate") == 0.07).row(
            0, named=True
        )
        with_250 = cc.clearing_by_rate(full, discount_bps=250.0, buckets=("consented",)).filter(
            pl.col("debt_rate") == 0.07
        ).row(0, named=True)
        self.assertIn(
            f"| 7.00% | 4.50% | {consented['total_gw']:.2f} | {consented['clearing_gw']:.2f} | "
            f"{consented['clearing_share_pct']:.2f} | {with_250['clearing_gw']:.2f} | "
            f"{with_250['clearing_share_pct']:.2f} |",
            report,
        )
        cohort = cc.cohort_summary(full, debt_rate=0.07)
        ar7 = cohort.filter(
            (pl.col("cfd_round") == "AR7")
            & (pl.col("technology") == "Offshore wind")
            & (pl.col("bucket") == "consented")
        ).row(0, named=True)
        self.assertIn(
            f"| AR7 | Offshore wind | consented | 6 | 10,635.00 | 20 | exact | "
            f"{ar7['strike_weighted_2024']:.2f} | {ar7['required_tariff_weighted']:.2f} |",
            report,
        )
        assignment = cc.assignment_summary(pool)
        self.assertAlmostEqual(float(assignment["capacity_gw"].sum()), 43.16, delta=0.02)
        with tempfile.TemporaryDirectory() as directory:
            paths = cc.write_outputs(Path(directory), assessments=pool, grid=cc.required_tariff_grid())
            written = {path.name: pl.read_csv(path, infer_schema_length=10_000) for path in paths}
            self.assertEqual(written["cohort_summary.csv"].height, cohort.height)
            self.assertAlmostEqual(
                float(written["assignment_coverage.csv"]["capacity_gw"].sum()), 43.16, delta=0.02
            )
            self.assertAlmostEqual(
                float(written["clearing_by_rate.csv"].filter(pl.col("debt_rate") == 0.07)["clearing_gw"][0]),
                clearing["clearing_gw"],
                delta=0.01,
            )



if __name__ == "__main__":
    unittest.main()
