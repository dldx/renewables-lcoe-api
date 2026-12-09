"""Tests for the administrative strike price table and its price-base normalisation.

Run from the repository root:

    .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import admin_strikes  # noqa: E402


class LoadAdminStrikesTest(unittest.TestCase):
    def test_reads_the_published_ar8_and_ar5_values(self) -> None:
        table = admin_strikes.load_admin_strikes()
        # DESNZ, Price and Pot Notice, Allocation Round 8, 6 July 2026, Table 2 (2024 prices).
        self.assertAlmostEqual(table[("AR8", "offshore")].asp_gbp_per_mwh, 113.0)
        self.assertAlmostEqual(table[("AR8", "onshore")].asp_gbp_per_mwh, 92.0)
        self.assertAlmostEqual(table[("AR8", "solar")].asp_gbp_per_mwh, 75.0)
        self.assertEqual(table[("AR8", "offshore")].price_year, 2024)
        # DESNZ (formerly BEIS), AR5 Budget Notice, 16 March 2023, Table 3 (2012 prices).
        self.assertAlmostEqual(table[("AR5", "offshore")].asp_gbp_per_mwh, 44.0)
        self.assertEqual(table[("AR5", "offshore")].price_year, 2012)

    def test_every_row_names_a_source_and_a_page(self) -> None:
        for key, row in admin_strikes.load_admin_strikes().items():
            with self.subTest(row=key):
                self.assertTrue(row.source)
                self.assertTrue(row.source_page)
                self.assertTrue(row.url)
                self.assertEqual(row.status, "sourced")

    def test_the_2012_base_converts_to_2024_prices(self) -> None:
        # 44.00 in 2012 prices at the canonical 1.39343 factor is 61.31, the figure the campaign reports.
        self.assertAlmostEqual(admin_strikes.asp_2024("AR5", "offshore"), 61.31, places=2)
        self.assertAlmostEqual(admin_strikes.asp_2024("AR8", "offshore"), 113.0, places=2)

    def test_the_factor_reproduces_desnz_published_pairs(self) -> None:
        """The 1.39343 factor is fixed by four pairs DESNZ publishes in both bases (AR7 results, Jan 2026)."""
        pairs = {
            "AR7 offshore": (65.45, 91.20),
            "AR7 floating": (155.37, 216.49),
            "AR7a solar": (46.82, 65.23),
            "AR7a onshore": (51.85, 72.24),
        }
        for label, (published_2012, published_2024) in pairs.items():
            with self.subTest(pair=label):
                converted = admin_strikes.to_2024_prices(published_2012, 2012)
                self.assertAlmostEqual(converted, published_2024, delta=0.05)

    def test_a_price_year_without_a_sourced_deflator_is_refused(self) -> None:
        with self.assertRaises(admin_strikes.AdminStrikeError):
            admin_strikes.to_2024_prices(100.0, 2020)

    def test_a_missing_table_is_refused(self) -> None:
        with self.assertRaises(admin_strikes.AdminStrikeError):
            admin_strikes.load_admin_strikes(Path(tempfile.gettempdir()) / "no-such-asp-table.csv")

    def test_a_repeated_key_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "asp.csv"
            path.write_text(
                "cfd_round,technology,asp_gbp_per_mwh,price_year,source,source_page,status\n"
                "AR8,offshore,113,2024,notice,Table 2,sourced\n"
                "AR8,offshore,113,2024,notice,Table 2,sourced\n",
                encoding="utf-8",
            )
            with self.assertRaises(admin_strikes.AdminStrikeError):
                admin_strikes.load_admin_strikes(path)

    def test_an_unknown_round_or_technology_is_refused(self) -> None:
        with self.assertRaises(admin_strikes.AdminStrikeError):
            admin_strikes.asp_2024("AR8", "wave")
        with self.assertRaises(admin_strikes.AdminStrikeError):
            admin_strikes.asp_2024("AR99", "offshore")

    def test_by_technology_covers_the_three_screened_technologies(self) -> None:
        prices = admin_strikes.asp_2024_by_technology("AR8")
        for technology in ("offshore", "onshore", "solar"):
            with self.subTest(technology=technology):
                self.assertIn(technology, prices)
                self.assertGreater(prices[technology], 0.0)

    def test_the_provenance_record_carries_both_price_bases(self) -> None:
        record = admin_strikes.load_admin_strikes()[("AR5", "offshore")].provenance()
        self.assertEqual(record["price_year"], 2012)
        self.assertAlmostEqual(record["asp_gbp_per_mwh"], 44.0)
        self.assertAlmostEqual(record["asp_gbp_per_mwh_2024"], 61.31, places=2)


if __name__ == "__main__":
    unittest.main()
