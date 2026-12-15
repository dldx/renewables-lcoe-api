"""Post-contract merchant price cases for the bankability programme (R2, R2.5 and R3).

A CfD pays its strike for the contract term: 20 years from AR7, 15 years for AR1-AR6. The asset runs for its
economic life, which the audited cost table sets at 30 years offshore, 25 onshore and 38 for solar PV. In the
years between the end of the term and the end of its life the plant sells into the wholesale market.

DESNZ sets administrative strike prices on the same basis. The AR7 ASP is "the price that sets the net
present value of this project's cash-flows equal to zero, taking account of the revenues in the wholesale
market ... throughout the project lifetime and after the end of the CfD" (DESNZ, *Contracts for Difference:
Methodology used to set Administrative Strike Prices for CfD Allocation Round 7*, July 2025, p. 8).
A screen that values the post-contract years at zero is therefore more conservative than the cap it is
compared with. Zero is kept as the ``"zero"`` case, a lower bound.

Wholesale price
    DESNZ, *Energy and emissions projections: 2024 to 2050* (published 3 February 2026), Annex M "Growth
    assumptions and prices", row "Price - Wholesale / Electricity (baseload)", p/kWh in real 2024 prices.
    The series is modelled with the DESNZ Dynamic Dispatch Model; it reflects the short-run marginal cost of
    generation, including the UK ETS and Carbon Price Support (Annex M notes 15 and 22). The values below
    are the 2030-2050 cells of the Reference, FFP_Low and FFP_High sheets, converted to GBP/MWh (x 10).
    The file read had SHA-256 b576fd4451e6e524ad7081c481804e115e6629cd3da80d4a5c5ffb89727fc058. The
    Reference price rises from 60.30 in 2030 to 109.72 in 2050. Gas falls over the same period, to 66.06
    p/therm, so the rise comes from the traded carbon value, which reaches 237.86 GBP/tCO2 in 2050.
    EEP stops at 2050, so years after 2050 are held at the 2050 value. That is an assumption of this
    module; DESNZ does not make it.

Capture ratio
    A wind or solar plant earns less than the baseload price. Its output is concentrated in hours when
    other wind or solar output is also high, and those hours have lower prices. The capture ratio is the
    output-weighted mean of the LCCC Intermittent Market Reference Price divided by its time-weighted mean,
    taken over the latest complete calendar year, 2025, from the green-rates lake:
    - wind (Elexon FUELHH ``WIND``, transmission-connected): 73.8211 / 80.6560 = 0.9153;
    - solar (Sheffield Solar PV_Live national estimate): 66.6455 / 80.6560 = 0.8263.
    IMRP is hourly. Settlement half-hours 2h-1 and 2h map to IMRP hour h, and PV_Live interval-end stamps are
    shifted to interval start before the join. The query is recorded in the green-rates openwiki
    (technical primer, Appendix B, query B11).
    Two cautions on the ratio. First, it is held constant at its observed value. As the wind and solar share
    rises toward 2050, cannibalisation is likely to push it lower, so the central case leans high on
    capture. The ``"eep_low"`` and ``"zero"`` cases bound it from below. Second, FUELHH ``WIND`` mixes
    offshore and onshore transmission output, so offshore and onshore wind share one ratio.

Price basis
    EEP converts to real prices with the GDP deflator; the engine indexes the merchant price at CPI, as it
    does the strike. The difference is ignored.

Timing
    Operation starts in the model year, so the post-contract window runs from ``model_year + term`` for
    ``life - term`` years. A 20-year contract from 2030 sells merchant from 2050. The engine takes one
    constant real merchant price, so the price used is the plain (undiscounted) mean of the yearly prices
    over that window.
"""

from __future__ import annotations

from typing import Mapping, Union

#: EEP 2024-2050 Annex M, "Price - Wholesale / Electricity (baseload)", GBP/MWh in real 2024 prices (the
#: p/kWh cells x 10, rounded to 4 dp). DESNZ (2026) Energy and emissions projections: 2024 to 2050, Annex M.
EEP_BASELOAD_GBP_PER_MWH: Mapping[str, Mapping[int, float]] = {
    "Reference": {
        2030: 60.2952, 2031: 60.0871, 2032: 61.0532, 2033: 62.2405, 2034: 63.5765, 2035: 64.6805,
        2036: 64.7455, 2037: 65.8433, 2038: 71.1418, 2039: 74.9753, 2040: 78.9154, 2041: 83.2688,
        2042: 88.5562, 2043: 90.2624, 2044: 94.1185, 2045: 97.156, 2046: 99.9417, 2047: 101.9508,
        2048: 104.9347, 2049: 106.4872, 2050: 109.7234,
    },
    "FFP_Low": {
        2030: 46.5075, 2031: 46.0754, 2032: 46.8583, 2033: 48.642, 2034: 49.7623, 2035: 51.6954,
        2036: 52.6832, 2037: 53.8836, 2038: 58.6895, 2039: 63.5417, 2040: 67.2207, 2041: 71.7817,
        2042: 75.9103, 2043: 79.472, 2044: 81.5912, 2045: 84.1045, 2046: 87.526, 2047: 90.2235,
        2048: 92.846, 2049: 93.372, 2050: 97.4656,
    },
    "FFP_High": {
        2030: 76.644, 2031: 74.455, 2032: 75.5688, 2033: 77.3612, 2034: 76.9196, 2035: 78.4121,
        2036: 77.7328, 2037: 78.668, 2038: 82.4806, 2039: 85.8389, 2040: 90.6609, 2041: 94.7415,
        2042: 98.9684, 2043: 102.1243, 2044: 106.3456, 2045: 108.919, 2046: 110.3846, 2047: 113.4671,
        2048: 112.4103, 2049: 107.8113, 2050: 106.9443,
    },
}

#: The last year EEP 2024-2050 projects; later years are held at this year's value (module docstring).
EEP_LAST_YEAR = 2050

#: Output-weighted and time-weighted LCCC IMRP in calendar 2025, GBP/MWh nominal, from the green-rates lake
#: (Elexon FUELHH WIND; Sheffield Solar PV_Live gsp_id 0; LCCC IMRP actuals). See the module docstring.
CAPTURE_2025_GBP_PER_MWH: Mapping[str, float] = {"wind": 73.8211, "solar": 66.6455}
IMRP_BASELOAD_2025_GBP_PER_MWH = 80.6560

#: Capture ratio by output profile: the 2025 output-weighted IMRP over the 2025 time-weighted IMRP.
CAPTURE_RATIO: Mapping[str, float] = {
    profile: price / IMRP_BASELOAD_2025_GBP_PER_MWH for profile, price in CAPTURE_2025_GBP_PER_MWH.items()
}

#: Audited cost-table row to output profile. Offshore and onshore wind share the FUELHH WIND ratio.
TECHNOLOGY_PROFILE: Mapping[str, str] = {
    "Offshore wind": "wind",
    "Onshore wind": "wind",
    "Solar PV": "solar",
}

#: Case name to EEP scenario sheet; ``None`` means the merchant tail is worth nothing.
CASES: Mapping[str, Union[str, None]] = {
    "eep_reference": "Reference",
    "eep_low": "FFP_Low",
    "eep_high": "FFP_High",
    "zero": None,
}

#: The central case for the bankability programme from 2026-12-13. Before that date every R-series run used
#: ``"zero"``.
CENTRAL_CASE = "eep_reference"

#: What a caller may pass as a merchant price: a flat GBP/MWh value or a case name from :data:`CASES`.
MerchantInput = Union[float, int, str]


class MerchantPriceError(ValueError):
    """A merchant price could not be resolved."""


def baseload_price(scenario: str, year: int) -> float:
    """EEP baseload wholesale price for ``year``, held at the 2050 value beyond 2050 (GBP/MWh, 2024 prices)."""
    series = EEP_BASELOAD_GBP_PER_MWH.get(scenario)
    if series is None:
        raise MerchantPriceError(f"unknown EEP scenario {scenario!r}; known: {sorted(EEP_BASELOAD_GBP_PER_MWH)}")
    if year < min(series):
        raise MerchantPriceError(f"no EEP price before {min(series)} is tabulated here (asked for {year})")
    return float(series[min(int(year), EEP_LAST_YEAR)])


def merchant_price(case: str, *, technology: str, first_year: int, years: int) -> float:
    """The constant real merchant price for one technology over its post-contract window.

    Args:
        case: a key of :data:`CASES`.
        technology: an audited cost-table row in :data:`TECHNOLOGY_PROFILE`.
        first_year: the first calendar year after the contract term.
        years: the length of the post-contract window (life minus term). Zero or less means no window.

    Returns:
        The mean EEP baseload price over the window times the technology's capture ratio, GBP/MWh in
        2024 prices; 0.0 for the ``"zero"`` case or an empty window.
    """
    if case not in CASES:
        raise MerchantPriceError(f"unknown merchant case {case!r}; known: {sorted(CASES)}")
    scenario = CASES[case]
    if scenario is None or years <= 0:
        return 0.0
    profile = TECHNOLOGY_PROFILE.get(technology)
    if profile is None:
        raise MerchantPriceError(
            f"no capture ratio for {technology!r}; known: {sorted(TECHNOLOGY_PROFILE)}"
        )
    window = [baseload_price(scenario, first_year + offset) for offset in range(int(years))]
    return sum(window) / len(window) * CAPTURE_RATIO[profile]


def resolve(
    value: MerchantInput, *, technology: str, model_year: int, term_years: int, life_years: int
) -> float:
    """Turn a flat price or a case name into the GBP/MWh the engine takes.

    A number is returned unchanged, as a flat price for every technology and window (the behaviour before
    2026-12-13). A string names a case and is priced for this technology's own window, which starts at
    ``model_year + term_years`` and lasts ``life_years - term_years`` years.
    """
    if isinstance(value, str):
        return merchant_price(
            value,
            technology=technology,
            first_year=int(model_year) + int(term_years),
            years=int(life_years) - int(term_years),
        )
    return float(value)


def case_table(
    case: str, *, model_year: int, lives: Mapping[str, int], terms: tuple[int, ...] = (15, 20)
) -> list[dict]:
    """The resolved price for every technology and term, for reports and metadata.

    ``lives`` maps each technology to its economic life; callers take it from the audited cost table
    (``cost_basis.load_cost_rows()[row].life_years``) so this module carries no life assumption of its own.
    """
    rows = []
    for technology, life in lives.items():
        for term in terms:
            rows.append(
                {
                    "technology": technology,
                    "contract_term_years": int(term),
                    "first_merchant_year": int(model_year) + int(term),
                    "merchant_years": int(life) - int(term),
                    "merchant_price_gbp_per_mwh": round(
                        resolve(case, technology=technology, model_year=model_year, term_years=term,
                                life_years=life),
                        2,
                    ),
                }
            )
    return rows


def describe(value: MerchantInput, *, model_year: int, lives: Mapping[str, int], term_years: int = 20) -> str:
    """One sentence stating the merchant-tail basis, for reports and metadata, with the resolved prices."""
    if isinstance(value, str) and value not in CASES:
        raise MerchantPriceError(f"unknown merchant case {value!r}; known: {sorted(CASES)}")
    zero = CASES[value] is None if isinstance(value, str) else float(value) == 0.0
    if zero:
        return "no merchant revenue after the term (merchant price zero), so the plant closes at the end of the term"
    if not isinstance(value, str):
        return (
            f"a flat merchant price of {float(value):.2f} GBP/MWh (2024 prices) after the term; the plant closes "
            "when that no longer covers its operating costs"
        )
    prices = ", ".join(
        f"{row['technology']} {row['merchant_price_gbp_per_mwh']:.2f} from {row['first_merchant_year']} for "
        f"{row['merchant_years']} years"
        for row in case_table(value, model_year=model_year, lives=lives, terms=(int(term_years),))
    )
    ratios = ", ".join(f"{profile} {ratio:.3f}" for profile, ratio in CAPTURE_RATIO.items())
    return (
        f"after the {int(term_years)}-year term the plant sells at the DESNZ EEP 2024-2050 {CASES[value]} baseload "
        f"price (Annex M, 2024 prices, held at the {EEP_LAST_YEAR} value after {EEP_LAST_YEAR}) times the 2025 "
        f"capture ratio ({ratios}) [case '{value}': {prices} GBP/MWh], and closes when that no longer covers "
        "its operating costs"
    )
