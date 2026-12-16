"""Price-basis, post-term, debt-sizing and tax regression tests for the DCF engine (audit 2026-12-09).

Each test pins the engine against a reference computed by hand from a closed form -- a capital recovery
factor, an annuity, the Fisher identity, or the covenant definition -- rather than against a number the
engine itself produced. The two exceptions are labelled: the legacy-reproduction pins, which check that
``LEGACY_ENGINE_SETTINGS`` still reproduces figures published before the audit.

Run from the repository root:

    .venv/bin/python -m pytest tests/test_engine_basis.py -q
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cfd_inputs  # noqa: E402
import cost_basis  # noqa: E402
from model import (  # noqa: E402
    calculate_cashflow_for_renewable_project,
    calculate_lcoe,
    equity_npv,
    fisher_real_rate,
)
from schema import (  # noqa: E402
    LEGACY_ENGINE_SETTINGS,
    SOLAR_P90_ONE_YEAR_RATIO,
    WIND_P90_ONE_YEAR_RATIO,
    BESS2HourAssumptions,
    FloatingOffshoreWindAssumptions,
    OffshoreWindAssumptions,
    OnshoreWindAssumptions,
    RenewableProjectAssumptions,
    SolarPVAssumptions,
    UKLargeScaleSolarAssumptions,
)


def crf(rate: float, years: int) -> float:
    """Capital recovery factor r / (1 - (1 + r)^-n)."""
    return rate / (1.0 - (1.0 + rate) ** -years)


def annuity(rate: float, years: int) -> float:
    """Present value of 1 a year for ``years`` years at ``rate``."""
    return (1.0 - (1.0 + rate) ** -years) / rate


def _toy(**update) -> RenewableProjectAssumptions:
    """1 MW, 50% load factor (4,380 MWh/yr), GBP 1,000/kW capex (1,000 in the model's thousands), fixed O&M 2%
    of capex (20 a year), 20-year life, no degradation, no tax, all equity at an 8% cost of equity."""
    base = RenewableProjectAssumptions(
        currency="GBP",
        capacity_mw=1.0,
        capacity_factor=0.5,
        capital_expenditure_per_kw=1000.0,
        o_m_cost_pct_of_capital_cost=0.02,
        project_lifetime_years=20,
        loan_tenor_years=20,
        degradation_rate=0.0,
        tax_rate=0.0,
        cost_of_equity=0.08,
        cost_of_debt=0.06,
        targetting_dscr=False,
        debt_pct_of_capital_cost=0.0,
    )
    return base.model_copy(update=update)


GENERATION_THOUSAND_MWH = 4.38  # 1 MW x 0.5 x 8,760 h / 1,000 (revenue column is in thousands)
CAPEX = 1000.0
FIXED_OM = 20.0


def _audited_offshore() -> OffshoreWindAssumptions:
    cost = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
    return cfd_inputs.apply_cfd_inputs(cost, technology="Offshore wind").assumptions


class ClosedFormPriceBasisTest(unittest.TestCase):
    """All-equity, untaxed, undegraded: the breakeven tariff has a closed form."""

    def test_flat_basis_is_the_capital_recovery_factor_tariff(self) -> None:
        expected = (CAPEX * crf(0.08, 20) + FIXED_OM) / GENERATION_THOUSAND_MWH
        self.assertAlmostEqual(calculate_lcoe(_toy(price_basis="flat")), expected, places=5)

    def test_indexed_basis_recovers_capital_at_the_fisher_real_rate(self) -> None:
        """Revenue and O&M both grow at 2%, so the tariff in t=0 prices uses (1.08 / 1.02) - 1."""
        real = 1.08 / 1.02 - 1.0
        expected = (CAPEX * crf(real, 20) + FIXED_OM) / GENERATION_THOUSAND_MWH
        self.assertAlmostEqual(calculate_lcoe(_toy(price_basis="indexed", cpi_inflation=0.02)), expected, places=5)

    def test_indexed_tariff_is_below_the_flat_tariff_at_positive_inflation(self) -> None:
        self.assertLess(calculate_lcoe(_toy(price_basis="indexed")), calculate_lcoe(_toy(price_basis="flat")))

    def test_zero_inflation_makes_the_two_bases_coincide(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075})
        indexed = calculate_lcoe(offshore.model_copy(update={"price_basis": "indexed", "cpi_inflation": 0.0}))
        flat = calculate_lcoe(offshore.model_copy(update={"price_basis": "flat"}))
        self.assertAlmostEqual(indexed, flat, places=5)

    def test_fisher_equivalent_real_rates_give_the_same_tariff_without_tax(self) -> None:
        """A nominal model at (kd, ke) and a real model at Fisher-deflated rates price the same strike."""
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075, "tax_rate": 0.0})
        nominal = calculate_lcoe(offshore.model_copy(update={"price_basis": "indexed", "cpi_inflation": 0.02}))
        real = calculate_lcoe(
            offshore.model_copy(
                update={
                    "price_basis": "flat",
                    "cost_of_debt": fisher_real_rate(0.075, 0.02),
                    "cost_of_equity": fisher_real_rate(float(offshore.cost_of_equity), 0.02),
                }
            )
        )
        self.assertAlmostEqual(nominal, real, places=4)

    def test_the_tariff_column_is_indexed(self) -> None:
        frame, _, _, _ = calculate_cashflow_for_renewable_project(
            _toy(price_basis="indexed"), 50.0, return_model=True, errors="ignore"
        )
        frame = frame.to_pandas().set_index("Period")
        self.assertAlmostEqual(frame.loc[10, "Tariff_per_MWh"], 50.0 * 1.02**10, places=9)
        self.assertAlmostEqual(frame.loc[10, "Price_Index"], 1.02**10, places=12)


class PostTermOperationTest(unittest.TestCase):
    """A 10-year revenue horizon on a 20-year asset with no merchant revenue."""

    REAL = 1.08 / 1.02 - 1.0

    def test_closure_recovers_capital_over_the_term_only(self) -> None:
        toy = _toy(revenue_horizon_years=10, merchant_price_per_mwh=0.0)
        expected = (CAPEX * crf(self.REAL, 10) + FIXED_OM) / GENERATION_THOUSAND_MWH
        self.assertAlmostEqual(calculate_lcoe(toy), expected, places=5)

    def test_running_at_a_loss_adds_the_present_value_of_the_post_term_losses(self) -> None:
        toy = _toy(revenue_horizon_years=10, merchant_price_per_mwh=0.0, post_term_operation="run_at_loss")
        losses = FIXED_OM * (annuity(self.REAL, 20) - annuity(self.REAL, 10))
        expected = ((CAPEX + losses) / annuity(self.REAL, 10) + FIXED_OM) / GENERATION_THOUSAND_MWH
        self.assertAlmostEqual(calculate_lcoe(toy), expected, places=5)

    def test_a_closed_plant_has_no_post_term_cash_flow(self) -> None:
        frame, _, _, _ = calculate_cashflow_for_renewable_project(
            _toy(revenue_horizon_years=10), 40.0, return_model=True, errors="ignore"
        )
        frame = frame.to_pandas().set_index("Period")
        self.assertTrue(frame.loc[10, "Operating"])
        self.assertFalse(frame.loc[11:, "Operating"].any())
        self.assertTrue((frame.loc[11:, "Post_Tax_Net_Equity_Cashflow_mn"] == 0.0).all())

    def test_a_profitable_merchant_tail_keeps_the_plant_open(self) -> None:
        # 20/4.38 = 4.57 GBP/MWh covers O&M; at 10 GBP/MWh the margin is positive in every year.
        frame, _, _, _ = calculate_cashflow_for_renewable_project(
            _toy(revenue_horizon_years=10, merchant_price_per_mwh=10.0), 40.0, return_model=True, errors="ignore"
        )
        self.assertTrue(frame["Operating"].slice(1).all())

    def test_the_offshore_15_year_case_no_longer_has_multiple_irrs(self) -> None:
        """The legacy forced loss produced two sign changes (two IRRs); closure leaves exactly one."""
        offshore = _audited_offshore().model_copy(update={"revenue_horizon_years": 15, "cost_of_debt": 0.0775})

        def sign_changes(assumptions) -> int:
            tariff = calculate_lcoe(assumptions)
            frame, _, _, _ = calculate_cashflow_for_renewable_project(assumptions, tariff, return_model=True, errors="ignore")
            flows = frame["Post_Tax_Net_Equity_Cashflow_mn"].to_numpy()
            signs = np.sign(flows[np.abs(flows) > 1e-9])
            return int(np.sum(signs[1:] != signs[:-1]))

        self.assertGreater(sign_changes(offshore.model_copy(update=LEGACY_ENGINE_SETTINGS)), 1)
        self.assertEqual(sign_changes(offshore), 1)

    def test_the_npv_solve_sets_equity_npv_to_zero_and_irr_to_the_hurdle(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.07})
        tariff = calculate_lcoe(offshore)
        self.assertAlmostEqual(equity_npv(offshore, tariff), 0.0, delta=1e-3)
        _, irr, _, _ = calculate_cashflow_for_renewable_project(offshore, tariff, return_model=True)
        self.assertAlmostEqual(float(irr), float(offshore.cost_of_equity), places=6)


class DebtSizingTest(unittest.TestCase):
    """Constant CFADS (flat basis, no tax, no degradation): sculpted debt service is an annuity."""

    def _sculpted(self, **update):
        toy = _toy(
            price_basis="flat",
            targetting_dscr=True,
            debt_pct_of_capital_cost=None,
            loan_tenor_years=15,
            dscr=1.30,
            max_debt_pct=0.80,
            cost_of_debt=0.06,
            **update,
        )
        frame, _, _, solved = calculate_cashflow_for_renewable_project(toy, 60.0, return_model=True, errors="ignore")
        return frame.to_pandas().set_index("Period"), solved

    def test_capped_debt_is_re_sculpted_across_the_full_tenor(self) -> None:
        # CFADS = 4.38 x 60 - 20 = 242.8; uncapped capacity 242.8 / 1.3 x annuity(6%, 15) = 1,813.9 > 800.
        frame, solved = self._sculpted()
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, 0.80, places=12)
        expected_service = 0.80 * CAPEX * crf(0.06, 15)
        for period in range(1, 16):
            self.assertAlmostEqual(frame.loc[period, "Target_Debt_Service_mn"], expected_service, places=6)
        self.assertGreater(frame.loc[14, "Debt_Outstanding_EoP_mn"], 1.0)
        self.assertAlmostEqual(frame.loc[15, "Debt_Outstanding_EoP_mn"], 0.0, places=6)
        self.assertAlmostEqual(solved.dscr, (4.38 * 60.0 - 20.0) / expected_service, places=6)

    def test_the_legacy_sizing_repays_capped_debt_early(self) -> None:
        frame, _ = self._sculpted(resculpt_capped_debt=False)
        # Debt service stays at CFADS / 1.3 = 186.77, so 800 is repaid long before year 15.
        self.assertAlmostEqual(frame.loc[1, "Target_Debt_Service_mn"], (4.38 * 60.0 - 20.0) / 1.3, places=6)
        self.assertAlmostEqual(frame.loc[10, "Debt_Outstanding_EoP_mn"], 0.0, places=6)

    def test_post_tax_cfads_meets_the_covenant_after_tax(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075})
        tariff = calculate_lcoe(offshore)
        frame, _, _, solved = calculate_cashflow_for_renewable_project(offshore, tariff, return_model=True)
        frame = frame.to_pandas().set_index("Period")
        tenor = offshore.loan_tenor_years
        cfads = frame.loc[1:tenor, "EBITDA_mn"] - frame.loc[1:tenor, "Tax_Liability_mn"]
        np.testing.assert_allclose(frame.loc[1:tenor, "CFADS_mn"], cfads, rtol=1e-12)
        service = frame.loc[1:tenor, "Target_Debt_Service_mn"]
        if solved.debt_pct_of_capital_cost < offshore.max_debt_pct:
            # The covenant binds on the one-year P90 sizing case, after tax ...
            np.testing.assert_allclose(frame.loc[1:tenor, "Sizing_CFADS_mn"] / service, 1.30, rtol=1e-6)
            # ... so the P50 case it is paid from covers the same debt service with room to spare.
            self.assertTrue(bool((cfads / service > 1.30).all()))

    def test_pre_tax_cfads_meets_the_covenant_before_tax(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075, "cfads_basis": "pre_tax"})
        tariff = calculate_lcoe(offshore)
        frame, _, _, _ = calculate_cashflow_for_renewable_project(offshore, tariff, return_model=True)
        frame = frame.to_pandas().set_index("Period")
        tenor = offshore.loan_tenor_years
        ratio = frame.loc[1:tenor, "Sizing_CFADS_mn"] / frame.loc[1:tenor, "Target_Debt_Service_mn"]
        np.testing.assert_allclose(ratio, 1.30, rtol=1e-6)
        # Pre-tax sizing CFADS is EBITDA at P90 output: revenue and variable O&M scale, fixed costs do not.
        shortfall = 1.0 - offshore.p90_one_year_generation_ratio
        variable_om = (
            frame.loc[1:tenor, "Total_Generation_MWh"] * offshore.variable_om_per_mwh / 1000.0
            * frame.loc[1:tenor, "Price_Index"]
        )
        expected = frame.loc[1:tenor, "EBITDA_mn"] - shortfall * (frame.loc[1:tenor, "Total_Revenues_mn"] - variable_om)
        np.testing.assert_allclose(frame.loc[1:tenor, "Sizing_CFADS_mn"], expected, rtol=1e-9)

    def test_dscr_is_null_where_there_is_no_debt_service(self) -> None:
        """Audit D-minor: the realised minimum DSCR was -inf when the tenor outran the revenue horizon."""
        offshore = _audited_offshore().model_copy(update={"revenue_horizon_years": 15, "cost_of_debt": 0.0775})
        tariff = calculate_lcoe(offshore)
        frame, _, _, solved = calculate_cashflow_for_renewable_project(offshore, tariff, return_model=True)
        self.assertTrue(np.isfinite(solved.dscr))
        self.assertGreaterEqual(solved.dscr, 1.30 - 1e-6)
        services = frame["Target_Debt_Service_mn"].to_numpy()
        dscr = frame["DSCR"].to_list()
        for period, service in enumerate(services):
            if service <= 1e-12:
                self.assertIsNone(dscr[period])


class TaxTest(unittest.TestCase):
    def test_the_whole_capital_cost_is_relieved_when_the_plant_closes_early(self) -> None:
        toy = _toy(tax_rate=0.25, revenue_horizon_years=10)
        frame, _, _, _ = calculate_cashflow_for_renewable_project(toy, 40.0, return_model=True, errors="ignore")
        frame = frame.to_pandas().set_index("Period")
        self.assertAlmostEqual(frame["Depreciation_mn"].sum(), CAPEX, places=9)
        # Straight line at 1,000 / 20 = 50 a year, plus the balancing allowance of 500 in the final year.
        self.assertAlmostEqual(frame.loc[10, "Depreciation_mn"], 550.0, places=9)
        self.assertTrue((frame.loc[11:, "Depreciation_mn"] == 0.0).all())

    def test_the_terminal_loss_is_carried_back_three_years(self) -> None:
        toy = _toy(tax_rate=0.25, revenue_horizon_years=10)
        frame, _, _, _ = calculate_cashflow_for_renewable_project(toy, 40.0, return_model=True, errors="ignore")
        frame = frame.to_pandas().set_index("Period")
        # EBITDA = 4.38 x 40 - 20 = 155.2 a year, indexed at 2%; taxable = EBITDA - allowance.
        ebitda = {t: (4.38 * 40.0 - 20.0) * 1.02**t for t in range(1, 11)}
        taxable = {t: ebitda[t] - 50.0 for t in range(1, 10)}
        terminal_loss = -(ebitda[10] - 550.0)
        relieved = min(terminal_loss, taxable[7] + taxable[8] + taxable[9])
        self.assertAlmostEqual(frame.loc[10, "Tax_Liability_mn"], -0.25 * relieved, places=6)
        self.assertAlmostEqual(frame.loc[9, "Tax_Liability_mn"], 0.25 * taxable[9], places=6)

    def test_reducing_balance_allowances(self) -> None:
        toy = _toy(tax_rate=0.25, tax_depreciation="reducing_balance", capital_allowance_rate=0.18)
        frame, _, _, _ = calculate_cashflow_for_renewable_project(toy, 40.0, return_model=True, errors="ignore")
        frame = frame.to_pandas().set_index("Period")
        self.assertAlmostEqual(frame.loc[1, "Depreciation_mn"], 180.0, places=9)
        self.assertAlmostEqual(frame.loc[2, "Depreciation_mn"], 0.18 * 820.0, places=9)
        # The pool remaining at the end of the life is cleared by a balancing allowance.
        self.assertAlmostEqual(frame["Depreciation_mn"].sum(), CAPEX, places=6)

    def test_losses_are_carried_forward(self) -> None:
        # A 6% interest charge on 90% gearing makes year 1 loss-making at a low tariff; relief lowers later tax.
        toy = _toy(tax_rate=0.25, debt_pct_of_capital_cost=0.9)
        relieved = calculate_lcoe(toy)
        forfeited = calculate_lcoe(toy.model_copy(update={"tax_loss_relief": False}))
        self.assertLessEqual(relieved, forfeited)


class FacilityDesignTest(unittest.TestCase):
    def _offshore(self, **update):
        return _audited_offshore().model_copy(update={"cost_of_debt": 0.07, **update})

    def test_half_pass_through_equals_half_the_discount(self) -> None:
        half = calculate_lcoe(self._offshore(green_discount_bps=250.0, green_discount_pass_through=0.5))
        direct = calculate_lcoe(self._offshore(green_discount_bps=125.0))
        self.assertAlmostEqual(half, direct, places=6)

    def test_a_facility_covering_the_tenor_equals_a_permanent_discount(self) -> None:
        permanent = calculate_lcoe(self._offshore(green_discount_bps=250.0))
        # Offshore debt runs to CfD expiry, so the tenor is the contract term.
        tenor = self._offshore().revenue_horizon_years
        covering = calculate_lcoe(self._offshore(green_discount_bps=250.0, green_discount_years=tenor))
        self.assertAlmostEqual(permanent, covering, places=6)

    def test_a_four_year_facility_delivers_part_of_the_effect(self) -> None:
        none = calculate_lcoe(self._offshore())
        permanent = calculate_lcoe(self._offshore(green_discount_bps=250.0))
        four = calculate_lcoe(self._offshore(green_discount_bps=250.0, green_discount_years=4))
        self.assertLess(permanent, four)
        self.assertLess(four, none)

    def test_the_cost_of_equity_can_move_with_the_debt_rate(self) -> None:
        linked = self._offshore(
            cost_of_debt=0.10, cost_of_equity_rate_beta=1.0, cost_of_equity_reference_debt_rate=0.07
        )
        self.assertAlmostEqual(linked.effective_cost_of_equity, 0.09 + (0.10 - 0.07), places=12)
        # The green discount lowers the debt rate but not the cost of equity.
        discounted = linked.model_copy(update={"green_discount_bps": 250.0})
        self.assertAlmostEqual(discounted.effective_cost_of_equity, linked.effective_cost_of_equity, places=12)

    def test_insurance_is_an_indexed_fixed_cost_like_use_of_system(self) -> None:
        insured = calculate_lcoe(self._offshore(insurance_per_kw_year=11.22, use_of_system_per_kw_year=0.0))
        charged = calculate_lcoe(self._offshore(insurance_per_kw_year=0.0, use_of_system_per_kw_year=11.22))
        self.assertAlmostEqual(insured, charged, places=6)


class ContractTenorAndP90SizingTest(unittest.TestCase):
    """Debt repaid inside the contract term and sized on one-year P90 output (2026-12-15).

    The toy is levered, untaxed and on the flat price basis, so with a 30/MWh tariff P50 CFADS is
    4.38 x 30 - 20 = 111.4 a year and P90 CFADS at a 0.9 ratio is 0.9 x 4.38 x 30 - 20 = 98.26.
    """

    TARIFF = 30.0
    RATIO = 0.9
    P50_CFADS = GENERATION_THOUSAND_MWH * 30.0 - FIXED_OM
    P90_CFADS = 0.9 * GENERATION_THOUSAND_MWH * 30.0 - FIXED_OM

    def _levered(self, **update) -> RenewableProjectAssumptions:
        settings = dict(
            targetting_dscr=True,
            debt_pct_of_capital_cost=None,
            dscr=1.30,
            max_debt_pct=0.95,
            price_basis="flat",
            p90_one_year_generation_ratio=self.RATIO,
            revenue_horizon_years=15,
            merchant_price_per_mwh=0.0,
        )
        settings.update(update)
        return _toy(**settings)

    def _run(self, assumptions: RenewableProjectAssumptions):
        frame, _, _, solved = calculate_cashflow_for_renewable_project(
            assumptions, self.TARIFF, return_model=True, errors="ignore"
        )
        return frame.to_pandas().set_index("Period"), solved

    def test_debt_is_sized_on_p90_and_repaid_within_the_term(self) -> None:
        frame, solved = self._run(self._levered(loan_tenor_years=20))
        service = self.P90_CFADS / 1.30
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, service * annuity(0.06, 15) / CAPEX, places=10)
        for period in range(1, 16):
            self.assertAlmostEqual(frame.loc[period, "Target_Debt_Service_mn"], service, places=8)
            self.assertAlmostEqual(frame.loc[period, "DSCR"], self.P50_CFADS / service, places=8)
        self.assertAlmostEqual(frame.loc[15, "Debt_Outstanding_EoP_mn"], 0.0, places=8)
        for period in range(16, 21):
            self.assertEqual(frame.loc[period, "Target_Debt_Service_mn"], 0.0)

    def test_the_legacy_tenor_sizes_debt_on_the_merchant_tail(self) -> None:
        # With the merchant price equal to the tariff the cash flow is level for 20 years; only the cap differs.
        capped, _ = self._run(self._levered(loan_tenor_years=20, merchant_price_per_mwh=self.TARIFF))
        _, legacy = self._run(
            self._levered(loan_tenor_years=20, merchant_price_per_mwh=self.TARIFF, loan_tenor_within_contract=False)
        )
        service = self.P90_CFADS / 1.30
        self.assertAlmostEqual(legacy.debt_pct_of_capital_cost, service * annuity(0.06, 20) / CAPEX, places=10)
        self.assertEqual(capped.loc[16, "Target_Debt_Service_mn"], 0.0)

    def test_the_cap_never_lengthens_a_shorter_loan(self) -> None:
        frame, solved = self._run(self._levered(loan_tenor_years=12, revenue_horizon_years=20))
        service = self.P90_CFADS / 1.30
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, service * annuity(0.06, 12) / CAPEX, places=10)
        self.assertEqual(frame.loc[13, "Target_Debt_Service_mn"], 0.0)

    def test_no_contract_term_leaves_the_tenor_alone(self) -> None:
        _, solved = self._run(self._levered(loan_tenor_years=18, revenue_horizon_years=None))
        service = self.P90_CFADS / 1.30
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, service * annuity(0.06, 18) / CAPEX, places=10)

    def test_a_contract_tail_sets_the_tenor_from_the_term(self) -> None:
        # With a zero tail the tenor is the contract term, even where it exceeds loan_tenor_years.
        frame, solved = self._run(
            self._levered(loan_tenor_years=12, revenue_horizon_years=18, contract_debt_tail_years=0)
        )
        service = self.P90_CFADS / 1.30
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, service * annuity(0.06, 18) / CAPEX, places=10)
        self.assertAlmostEqual(frame.loc[18, "Debt_Outstanding_EoP_mn"], 0.0, places=8)
        _, tailed = self._run(self._levered(revenue_horizon_years=18, contract_debt_tail_years=2))
        self.assertAlmostEqual(tailed.debt_pct_of_capital_cost, service * annuity(0.06, 16) / CAPEX, places=10)

    def test_offshore_debt_runs_to_cfd_expiry(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.07})
        for term in (15, 20):
            terms = offshore.model_copy(update={"revenue_horizon_years": term})
            frame, _, _, _ = calculate_cashflow_for_renewable_project(
                terms, calculate_lcoe(terms), return_model=True
            )
            services = frame["Target_Debt_Service_mn"].to_numpy()
            self.assertGreater(services[term], 0.0)
            self.assertTrue(bool((services[term + 1:] == 0.0).all()))
        # Without a contract term the class tenor (18) applies, so life-amortised figures are unchanged.
        life = offshore.model_copy(update={"revenue_horizon_years": None})
        frame, _, _, _ = calculate_cashflow_for_renewable_project(life, calculate_lcoe(life), return_model=True)
        services = frame["Target_Debt_Service_mn"].to_numpy()
        self.assertGreater(services[18], 0.0)
        self.assertTrue(bool((services[19:] == 0.0).all()))

    def test_onshore_and_solar_debt_runs_to_cfd_expiry(self) -> None:
        """The same rule as offshore (2026-12-16): 15 years on a 15-year CfD, 20 on a 20-year CfD."""
        for cls in (OnshoreWindAssumptions, UKLargeScaleSolarAssumptions):
            for term, tenor in ((15, 15), (20, 20), (None, 15)):
                with self.subTest(technology=cls.__name__, term=term):
                    assumptions = cls(cost_of_debt=0.07, revenue_horizon_years=term)
                    frame, _, _, _ = calculate_cashflow_for_renewable_project(
                        assumptions, calculate_lcoe(assumptions), return_model=True
                    )
                    services = frame["Target_Debt_Service_mn"].to_numpy()
                    self.assertGreater(services[tenor], 0.0)
                    self.assertTrue(bool((services[tenor + 1:] == 0.0).all()))

    def test_an_explicit_tenor_overrides_the_contract_rule_and_is_capped(self) -> None:
        for cls in (OffshoreWindAssumptions, OnshoreWindAssumptions, UKLargeScaleSolarAssumptions):
            with self.subTest(technology=cls.__name__):
                common = dict(cost_of_debt=0.07, revenue_horizon_years=20)
                self.assertEqual(cls(**common).effective_loan_tenor_years, 20)
                self.assertEqual(cls(**common, loan_tenor_years=25).effective_loan_tenor_years, 20)
                explicit = cls(**common, loan_tenor_years=12)
                self.assertEqual(explicit.effective_loan_tenor_years, 12)
                frame, _, _, _ = calculate_cashflow_for_renewable_project(
                    explicit, calculate_lcoe(explicit), return_model=True
                )
                services = frame["Target_Debt_Service_mn"].to_numpy()
                self.assertGreater(services[12], 0.0)
                self.assertTrue(bool((services[13:] == 0.0).all()))
                # A dump-and-reload keeps the choice, and giving both fields keeps the tail rule.
                again = cls(**{k: v for k, v in explicit.model_dump().items() if k in cls.model_fields})
                self.assertEqual(again.effective_loan_tenor_years, 12)
                both = cls(**common, loan_tenor_years=12, contract_debt_tail_years=2)
                self.assertEqual(both.effective_loan_tenor_years, 18)

    def test_the_p50_case_sizes_on_p50_cash_flow(self) -> None:
        frame, solved = self._run(self._levered(debt_sizing_case="p50"))
        service = self.P50_CFADS / 1.30
        self.assertAlmostEqual(solved.debt_pct_of_capital_cost, service * annuity(0.06, 15) / CAPEX, places=10)
        self.assertAlmostEqual(frame.loc[1, "DSCR"], 1.30, places=10)

    def test_a_unit_ratio_is_the_p50_case(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075})
        unit = calculate_lcoe(offshore.model_copy(update={"p90_one_year_generation_ratio": 1.0}))
        p50 = calculate_lcoe(offshore.model_copy(update={"debt_sizing_case": "p50"}))
        self.assertAlmostEqual(unit, p50, places=8)

    def test_p90_sizing_lowers_gearing_and_raises_the_required_tariff(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075})
        p90 = calculate_lcoe(offshore)
        p50 = calculate_lcoe(offshore.model_copy(update={"debt_sizing_case": "p50"}))
        self.assertGreater(p90, p50)

    def test_ratios_follow_their_sources(self) -> None:
        # Lee and Fields (2021) Table B6, 10% one-year uncertainty; standard normal 90% quantile 1.2815515655.
        self.assertAlmostEqual(WIND_P90_ONE_YEAR_RATIO, 1.0 - 1.2815515655446004 * 0.10, places=12)
        # Dobos, Gilman and Kasberg (2012) Table 3, fixed-tilt PV: P90e 33,604 / P50e 36,533 MWh.
        self.assertAlmostEqual(SOLAR_P90_ONE_YEAR_RATIO, 33604.0 / 36533.0, places=12)
        for wind in (OffshoreWindAssumptions(), FloatingOffshoreWindAssumptions(), OnshoreWindAssumptions()):
            self.assertEqual(wind.p90_one_year_generation_ratio, WIND_P90_ONE_YEAR_RATIO)
        for solar in (SolarPVAssumptions(), UKLargeScaleSolarAssumptions()):
            self.assertEqual(solar.p90_one_year_generation_ratio, SOLAR_P90_ONE_YEAR_RATIO)
        self.assertEqual(BESS2HourAssumptions().p90_one_year_generation_ratio, 1.0)

    def test_the_legacy_settings_switch_both_off(self) -> None:
        self.assertIs(LEGACY_ENGINE_SETTINGS["loan_tenor_within_contract"], False)
        self.assertEqual(LEGACY_ENGINE_SETTINGS["debt_sizing_case"], "p50")


class LegacyReproductionTest(unittest.TestCase):
    """Not hand references: these pin figures published before the audit, to prove the legacy switch."""

    def test_r1_life_amortised_offshore(self) -> None:
        base = cost_basis.apply_cost_basis(OffshoreWindAssumptions(), technology="Offshore wind").assumptions
        self.assertAlmostEqual(calculate_lcoe(base.model_copy(update=LEGACY_ENGINE_SETTINGS)), 56.43, places=2)

    def test_r2_offshore_20_year_at_7_5_percent(self) -> None:
        offshore = _audited_offshore().model_copy(update={"cost_of_debt": 0.075, **LEGACY_ENGINE_SETTINGS})
        self.assertAlmostEqual(calculate_lcoe(offshore), 111.89, places=2)


if __name__ == "__main__":
    unittest.main()
