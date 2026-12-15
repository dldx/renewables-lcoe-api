"""R1.5 headline tables under the corrected engine (audit 2026-12-09); legacy values for comparison."""
import sys
sys.path.insert(0, "/home/durand/Git/renewable-lcoe-api")
import csv
import cost_basis, cfd_inputs
from model import calculate_lcoe
from schema import LEGACY_ENGINE_SETTINGS as LEG, OffshoreWindAssumptions, OnshoreWindAssumptions, UKLargeScaleSolarAssumptions

DESNZ = {"Offshore wind": 103.0, "Onshore wind": 58.0, "Solar PV": 60.0}  # DESNZ EGC 2025 Additional Estimates 2030
HURDLE = {"Offshore wind": 0.089, "Onshore wind": 0.076, "Solar PV": 0.076}  # DESNZ EGC 2025 Annex A rows 38-40 medium
CLASSES = {"Offshore wind": OffshoreWindAssumptions, "Onshore wind": OnshoreWindAssumptions, "Solar PV": UKLargeScaleSolarAssumptions}
out = "/home/durand/Git/renewable-lcoe-api/data/results/r1_5"
rows = []
term_rows = []
delta_rows = []
for tech, cls in CLASSES.items():
    applied = cost_basis.apply_cost_basis(cls(), technology=tech)
    a = cfd_inputs.apply_cfd_inputs(applied.assumptions, technology=tech).assumptions
    ins = cost_basis.insurance_for(tech, applied.capex_per_kw_total).gbp_per_kw_year
    life = a.model_copy(update={"revenue_horizon_years": None, "cost_of_debt": 0.075})
    legacy = calculate_lcoe(life.model_copy(update=LEG))
    new = calculate_lcoe(life)
    new_ins = calculate_lcoe(life.model_copy(update={"insurance_per_kw_year": ins}))
    desnz_basis = life.model_copy(update={"price_basis": "flat", "tax_rate": 0.0, "targetting_dscr": False,
                                          "debt_pct_of_capital_cost": 0.0, "cost_of_equity": HURDLE[tech],
                                          "insurance_per_kw_year": ins})
    db = calculate_lcoe(desnz_basis)
    rows.append({"technology": tech, "desnz_lcoe": DESNZ[tech], "insurance_gbp_per_kw_year": round(ins, 2),
                 "legacy_7_5pct": round(legacy, 2), "legacy_gap_pct": round((legacy / DESNZ[tech] - 1) * 100, 1),
                 "corrected_7_5pct": round(new, 2), "corrected_gap_pct": round((new / DESNZ[tech] - 1) * 100, 1),
                 "corrected_with_insurance": round(new_ins, 2), "corrected_with_insurance_gap_pct": round((new_ins / DESNZ[tech] - 1) * 100, 1),
                 "desnz_basis_real_pretax_hurdle": round(db, 2), "desnz_basis_gap_pct": round((db / DESNZ[tech] - 1) * 100, 1)})
    if tech == "Offshore wind":
        for rate in (0.045, 0.0625, 0.075):
            rec = {"debt_rate": rate}
            for label, horizon in (("life", None), ("cfd_15y", 15), ("cfd_20y", 20)):
                x = a.model_copy(update={"revenue_horizon_years": horizon, "cost_of_debt": rate})
                rec[f"{label}_legacy"] = round(calculate_lcoe(x.model_copy(update=LEG)), 2)
                rec[f"{label}_corrected"] = round(calculate_lcoe(x), 2)
                rec[f"{label}_corrected_insured"] = round(calculate_lcoe(x.model_copy(update={"insurance_per_kw_year": ins})), 2)
            term_rows.append(rec)
        x20 = a.model_copy(update={"revenue_horizon_years": 20, "cost_of_debt": 0.075, "insurance_per_kw_year": ins})
        tail40 = calculate_lcoe(x20.model_copy(update={"merchant_price_per_mwh": 40.0}))
        print("offshore 20y 7.5% insured merchant 40:", round(tail40, 2), " merchant 0:", round(calculate_lcoe(x20), 2))
        x20_ar4 = a.model_copy(update={"revenue_horizon_years": 15, "cost_of_debt": 0.025})
        print("AR4 financing 2.5% 15y: legacy", round(calculate_lcoe(x20_ar4.model_copy(update=LEG)), 2), "corrected", round(calculate_lcoe(x20_ar4), 2), "insured", round(calculate_lcoe(x20_ar4.model_copy(update={"insurance_per_kw_year": ins})), 2))
    x = a.model_copy(update={"revenue_horizon_years": 20, "cost_of_debt": 0.075})
    for label, base in (("legacy", x.model_copy(update=LEG)), ("corrected", x), ("corrected_insured", x.model_copy(update={"insurance_per_kw_year": ins}))):
        t0 = calculate_lcoe(base)
        t1 = calculate_lcoe(base.model_copy(update={"green_discount_bps": 250.0}))
        delta_rows.append({"technology": tech, "engine": label, "tariff_delta0": round(t0, 2), "tariff_delta250": round(t1, 2),
                           "change_pct": round((t1 / t0 - 1) * 100, 1)})
for name, data in (("r1_5_desnz_validation.csv", rows), ("r1_5_contract_term_offshore.csv", term_rows), ("r1_5_delta_at_20y.csv", delta_rows)):
    with open(f"{out}/{name}", "w", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=list(data[0].keys()))
        w.writeheader(); w.writerows(data)
    print(name); [print(r) for r in data]
