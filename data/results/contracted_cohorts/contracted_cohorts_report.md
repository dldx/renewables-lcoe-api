REPD extract: `/home/durand/Git/green-rates/data/processed/repd_extract/year=2026/month=12/date=2026-12-07.parquet` (14,425 GB rows)

**Reconciliation of R2's contracted population (GW)**
| Bucket | Technology | Projects | GW |
| --- | --- | --- | --- |
| committed | Offshore wind | 7 | 11.84 |
| committed | Onshore wind | 19 | 1.70 |
| committed | Solar PV | 52 | 2.01 |
| committed | All three | 78 | 15.55 |
| consented | Offshore wind | 8 | 13.94 |
| consented | Onshore wind | 53 | 2.67 |
| consented | Solar PV | 260 | 10.22 |
| consented | All three | 321 | 26.83 |

**Strike-assignment coverage of contracted capacity (GW)**
| Technology | Bucket | Assignment | Projects | REPD GW | Contracted GW |
| --- | --- | --- | --- | --- | --- |
| Offshore wind | committed | round_average | 3 | 5.00 | 5.00 |
| Offshore wind | committed | blended_contracts | 3 | 5.43 | 5.52 |
| Offshore wind | committed | terminated_contract | 1 | 1.40 | 0.00 |
| Offshore wind | consented | exact | 7 | 11.54 | 8.81 |
| Offshore wind | consented | terminated_contract | 1 | 2.40 | 0.00 |
| Onshore wind | committed | exact | 16 | 1.51 | 1.50 |
| Onshore wind | committed | blended_contracts | 1 | 0.07 | 0.08 |
| Onshore wind | committed | terminated_contract | 1 | 0.08 | 0.00 |
| Onshore wind | committed | live_contract | 1 | 0.04 | 0.00 |
| Onshore wind | consented | exact | 43 | 2.02 | 1.92 |
| Onshore wind | consented | round_average | 2 | 0.04 | 0.04 |
| Onshore wind | consented | blended_contracts | 1 | 0.08 | 0.08 |
| Onshore wind | consented | terminated_contract | 7 | 0.53 | 0.00 |
| Solar PV | committed | exact | 40 | 1.57 | 1.44 |
| Solar PV | committed | round_average | 9 | 0.37 | 0.37 |
| Solar PV | committed | live_contract | 3 | 0.07 | 0.00 |
| Solar PV | consented | exact | 227 | 9.00 | 8.37 |
| Solar PV | consented | round_average | 17 | 0.66 | 0.61 |
| Solar PV | consented | terminated_contract | 13 | 0.45 | 0.00 |
| Solar PV | consented | live_contract | 3 | 0.12 | 0.00 |
| Floating offshore wind (registered as Wind Offshore) | consented | terminated_contract | 1 | 0.03 | 0.00 |
| Floating offshore wind (registered as Wind Offshore) | consented | unpriced_segment | 3 | 0.76 | 0.00 |

**Excluded capacity by reason**
| Category | Technology | Bucket | Projects | GW |
| --- | --- | --- | --- | --- |
| live_contract | Onshore wind | committed | 1 | 0.04 |
| live_contract | Solar PV | committed | 3 | 0.07 |
| live_contract | Solar PV | consented | 3 | 0.12 |
| out_of_scope_status | Offshore wind | delivered | 12 | 9.37 |
| out_of_scope_status | Onshore wind | delivered | 25 | 1.54 |
| out_of_scope_status | Onshore wind | planning | 6 | 0.37 |
| out_of_scope_status | Onshore wind | superseded | 2 | 0.40 |
| out_of_scope_status | Onshore wind | withdrawn | 1 | 0.01 |
| out_of_scope_status | Solar PV | delivered | 35 | 1.47 |
| out_of_scope_status | Solar PV | planning | 10 | 0.45 |
| out_of_scope_status | Solar PV | superseded | 2 | 0.06 |
| out_of_scope_status | Solar PV | withdrawn | 3 | 0.10 |
| terminated_contract | Floating offshore wind (registered as Wind Offshore) | consented | 1 | 0.03 |
| terminated_contract | Offshore wind | committed | 1 | 1.40 |
| terminated_contract | Offshore wind | consented | 1 | 2.40 |
| terminated_contract | Onshore wind | committed | 1 | 0.08 |
| terminated_contract | Onshore wind | consented | 7 | 0.53 |
| terminated_contract | Solar PV | consented | 13 | 0.45 |
| unpriced_segment | Floating offshore wind (registered as Wind Offshore) | consented | 3 | 0.76 |

Engine: CPI-indexed strike at 2.0% CPI under nominal rates; closure when the post-term merchant margin is negative; post-tax CFADS; DESNZ-basis insurance (audit 2026-12-09). Merchant tail (2026-12-13): after the 20-year term the plant sells at the DESNZ EEP 2024-2050 Reference baseload price (Annex M, 2024 prices, held at the 2050 value after 2050) times the 2025 capture ratio (wind 0.915, solar 0.826) [case 'eep_reference': Offshore wind 100.43 from 2050 for 10 years, Onshore wind 100.43 from 2050 for 5 years, Solar PV 90.66 from 2050 for 18 years GBP/MWh], and closes when that no longer covers its operating costs. By term: Offshore wind 15-year term 98.10 from 2045; Offshore wind 20-year term 100.43 from 2050; Onshore wind 15-year term 96.93 from 2045; Onshore wind 20-year term 100.43 from 2050; Solar PV 15-year term 89.29 from 2045; Solar PV 20-year term 90.66 from 2050 GBP/MWh. Committed (post-financial-close) capacity carries no green-discount rows. Priced contracted capacity (contract slices): 33.73 GW; REPD site capacity of the same projects: 37.28 GW.

**Re-pricing at the reference borrowing cost (7.00% debt, 2024 real GBP/MWh)**
| Round | Technology | Bucket | Projects | MW | Term | Assignment | Strike | Required | Headroom | Headroom % | Clears % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AR3 | Offshore wind | committed | 3 | 5,000.00 | 15 | round_average | 56.68 | 84.42 | -27.74 | -48.95 | 0.00 |
| AR3 | Onshore wind | consented | 2 | 36.70 | 15 | round_average | 55.74 | 40.69 | 15.05 | 27.01 | 100.00 |
| AR4 | Onshore wind | committed | 4 | 455.00 | 15 | exact | 59.18 | 40.69 | 18.49 | 31.25 | 100.00 |
| AR4 | Onshore wind | consented | 1 | 48.00 | 20 | exact | 72.24 | 47.26 | 24.98 | 34.58 | 100.00 |
| AR4 | Solar PV | committed | 10 | 418.90 | 15 | exact|round_average | 64.76 | 35.67 | 29.10 | 44.88 | 100.00 |
| AR4 | Solar PV | consented | 17 | 660.10 | 15 | round_average | 64.08 | 35.67 | 28.42 | 44.34 | 100.00 |
| AR5 | Onshore wind | committed | 5 | 416.40 | 15 | exact | 72.86 | 40.69 | 32.17 | 44.16 | 100.00 |
| AR5 | Onshore wind | consented | 10 | 613.30 | 15 | exact | 72.86 | 40.69 | 32.17 | 44.16 | 100.00 |
| AR5 | Solar PV | committed | 13 | 597.00 | 15 | exact | 65.49 | 35.67 | 29.82 | 45.54 | 100.00 |
| AR5 | Solar PV | consented | 29 | 1,177.30 | 15 | exact | 65.49 | 35.67 | 29.82 | 45.54 | 100.00 |
| AR6 | Offshore wind | committed | 3 | 5,435.00 | 15 | blended_contracts | 58.27 | 84.42 | -26.15 | -45.04 | 0.00 |
| AR6 | Offshore wind | consented | 1 | 900.00 | 15 | exact | 82.03 | 84.42 | -2.39 | -2.91 | 0.00 |
| AR6 | Onshore wind | committed | 5 | 262.80 | 15|15|20 | blended_contracts|exact | 70.99 | 41.00 | 29.99 | 42.24 | 100.00 |
| AR6 | Onshore wind | consented | 14 | 717.40 | 15 | blended_contracts|exact | 71.04 | 40.69 | 30.35 | 42.72 | 100.00 |
| AR6 | Solar PV | committed | 13 | 462.30 | 15 | exact | 69.77 | 35.67 | 34.10 | 48.88 | 100.00 |
| AR6 | Solar PV | consented | 66 | 2,986.60 | 15 | exact | 69.77 | 35.67 | 34.10 | 48.88 | 100.00 |
| AR6 & AR7a | Solar PV | consented | 1 | 50.00 | 15 | exact | 69.77 | 35.67 | 34.10 | 48.88 | 100.00 |
| AR7 | Offshore wind | consented | 6 | 10,635.00 | 20 | exact | 90.54 | 86.21 | 4.33 | 4.78 | 100.00 |
| AR7a | Onshore wind | committed | 3 | 446.00 | 20 | exact | 72.24 | 47.26 | 24.98 | 34.58 | 100.00 |
| AR7a | Onshore wind | consented | 19 | 722.30 | 20 | exact | 72.24 | 47.26 | 24.98 | 34.58 | 100.00 |
| AR7a | Solar PV | committed | 13 | 460.50 | 20 | exact | 65.23 | 41.94 | 23.29 | 35.70 | 100.00 |
| AR7a | Solar PV | consented | 131 | 4,782.60 | 20 | exact | 65.23 | 41.94 | 23.29 | 35.70 | 100.00 |

**Published round capacity against the REPD site capacity that carries the round label (GW)**
| Round | Technology | Projects | REPD site GW | Published round GW | Difference GW | Difference % |
| --- | --- | --- | --- | --- | --- | --- |
| AR1 | Offshore wind | 0 | 0.00 | 1.16 |  |  |
| AR1 | Onshore wind | 0 | 0.00 | 0.75 |  |  |
| AR1 | Solar PV | 0 | 0.00 | 0.07 |  |  |
| AR2 | Offshore wind | 0 | 0.00 | 3.20 |  |  |
| AR3 | Offshore wind | 3 | 5.00 | 5.47 | -0.47 | -8.50 |
| AR3 | Onshore wind | 2 | 0.04 | 0.28 | -0.24 | -86.70 |
| AR4 | Offshore wind | 0 | 0.00 | 6.99 |  |  |
| AR4 | Onshore wind | 5 | 0.50 | 1.49 | -0.98 | -66.10 |
| AR4 | Solar PV | 27 | 1.08 | 2.21 | -1.13 | -51.20 |
| AR5 | Onshore wind | 15 | 1.03 | 1.70 | -0.68 | -39.60 |
| AR5 | Solar PV | 42 | 1.77 | 1.93 | -0.15 | -8.00 |
| AR6 | Offshore wind | 4 | 6.33 | 4.94 | 1.39 | 28.20 |
| AR6 | Onshore wind | 19 | 0.98 | 0.99 | -0.01 | -1.00 |
| AR6 | Solar PV | 79 | 3.45 | 3.29 | 0.16 | 4.90 |
| AR6 & AR7a | Solar PV | 1 | 0.05 |  |  |  |
| AR7 | Offshore wind | 6 | 10.63 | 8.24 | 2.39 | 29.00 |
| AR7a | Onshore wind | 22 | 1.17 | 1.31 | -0.14 | -10.60 |
| AR7a | Solar PV | 144 | 5.24 | 4.91 | 0.34 | 6.90 |
| Investment Contract | Offshore wind | 0 | 0.00 | 3.18 |  |  |

**Contracted GW clearing its own strike across the borrowing-cost grid, all in-scope capacity, δ = 0**
| Debt rate | Bank Rate | Contracted GW | Clearing GW | Share | REPD site GW |
| --- | --- | --- | --- | --- | --- |
| 4.50% | 2.00% | 33.73 | 23.22 | 68.80 | 37.28 |
| 5.25% | 2.75% | 33.73 | 23.22 | 68.80 | 37.28 |
| 6.00% | 3.50% | 33.73 | 23.22 | 68.80 | 37.28 |
| 6.75% | 4.25% | 33.73 | 22.32 | 66.20 | 37.28 |
| 7.00% | 4.50% | 33.73 | 22.32 | 66.20 | 37.28 |
| 7.50% | 5.00% | 33.73 | 22.32 | 66.20 | 37.28 |
| 8.25% | 5.75% | 33.73 | 20.94 | 62.10 | 37.28 |
| 9.00% | 6.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 10.00% | 7.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 11.00% | 8.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 12.00% | 9.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 13.00% | 10.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 14.00% | 11.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 15.00% | 12.50% | 33.73 | 14.40 | 42.70 | 37.28 |
| 16.00% | 13.50% | 33.73 | 14.40 | 42.70 | 37.28 |

**Consented (pre-FID) contracted GW clearing its own strike, δ = 0 and δ = 250** (a discount on a fixed strike is a transfer to shareholders unless the strike is rebased; committed capacity carries no δ)
| Debt rate | Bank Rate | Contracted GW | Clearing GW (δ=0) | Share (δ=0) | Clearing GW (δ=250) | Share (δ=250) |
| --- | --- | --- | --- | --- | --- | --- |
| 4.50% | 2.00% | 19.83 | 19.83 | 100.00 | 19.83 | 100.00 |
| 5.25% | 2.75% | 19.83 | 19.83 | 100.00 | 19.83 | 100.00 |
| 6.00% | 3.50% | 19.83 | 19.83 | 100.00 | 19.83 | 100.00 |
| 6.75% | 4.25% | 19.83 | 18.93 | 95.50 | 19.83 | 100.00 |
| 7.00% | 4.50% | 19.83 | 18.93 | 95.50 | 19.83 | 100.00 |
| 7.50% | 5.00% | 19.83 | 18.93 | 95.50 | 19.83 | 100.00 |
| 8.25% | 5.75% | 19.83 | 17.55 | 88.50 | 19.83 | 100.00 |
| 9.00% | 6.50% | 19.83 | 11.02 | 55.60 | 18.93 | 95.50 |
| 10.00% | 7.50% | 19.83 | 11.02 | 55.60 | 18.93 | 95.50 |
| 11.00% | 8.50% | 19.83 | 11.02 | 55.60 | 17.55 | 88.50 |
| 12.00% | 9.50% | 19.83 | 11.02 | 55.60 | 11.02 | 55.60 |
| 13.00% | 10.50% | 19.83 | 11.02 | 55.60 | 11.02 | 55.60 |
| 14.00% | 11.50% | 19.83 | 11.02 | 55.60 | 11.02 | 55.60 |
| 15.00% | 12.50% | 19.83 | 11.02 | 55.60 | 11.02 | 55.60 |
| 16.00% | 13.50% | 19.83 | 11.02 | 55.60 | 11.02 | 55.60 |

**The AR7 offshore cohort against its own fixed strike, by borrowing cost**
| Debt rate | Bank Rate | MW | Strike | Required | Clears % |
| --- | --- | --- | --- | --- | --- |
| 4.50% | 2.00% | 10,635.00 | 90.54 | 79.56 | 100.00 |
| 5.25% | 2.75% | 10,635.00 | 90.54 | 81.55 | 100.00 |
| 6.00% | 3.50% | 10,635.00 | 90.54 | 83.54 | 100.00 |
| 6.75% | 4.25% | 10,635.00 | 90.54 | 85.54 | 100.00 |
| 7.00% | 4.50% | 10,635.00 | 90.54 | 86.21 | 100.00 |
| 7.50% | 5.00% | 10,635.00 | 90.54 | 87.54 | 100.00 |
| 8.25% | 5.75% | 10,635.00 | 90.54 | 89.54 | 61.40 |
| 9.00% | 6.50% | 10,635.00 | 90.54 | 91.54 | 0.00 |
| 10.00% | 7.50% | 10,635.00 | 90.54 | 94.18 | 0.00 |
| 11.00% | 8.50% | 10,635.00 | 90.54 | 96.81 | 0.00 |
| 12.00% | 9.50% | 10,635.00 | 90.54 | 99.41 | 0.00 |
| 13.00% | 10.50% | 10,635.00 | 90.54 | 101.99 | 0.00 |
| 14.00% | 11.50% | 10,635.00 | 90.54 | 104.53 | 0.00 |
| 15.00% | 12.50% | 10,635.00 | 90.54 | 107.04 | 0.00 |
| 16.00% | 13.50% | 10,635.00 | 90.54 | 109.50 | 0.00 |

**The non-debt floor: required tariff at a zero commercial debt rate, δ = 0**
| Technology | Term | At 0.00% debt | At 2.00% debt | At 7.00% debt |
| --- | --- | --- | --- | --- |
| Offshore wind | 15 | 60.85 | 67.73 | 84.42 |
| Offshore wind | 20 | 67.99 | 73.02 | 86.21 |
| Onshore wind | 15 | 31.50 | 34.03 | 40.69 |
| Onshore wind | 20 | 37.27 | 40.11 | 47.26 |
| Solar PV | 15 | 27.15 | 29.52 | 35.67 |
| Solar PV | 20 | 32.57 | 35.24 | 41.94 |

**The largest priced projects at the reference borrowing cost (7.00% debt, δ = 0)**
| Project | Operator | Country | Technology | Status | Round | Segment | Assignment | MW | Term | Strike | Strike min | Strike max | Required | Headroom | Headroom % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Berwick Bank Offshore Wind Farm | Scottish Southern Energy Renewables | Scotland | Offshore wind | consented | AR7 | offshore_scotland | exact | 4,100.00 | 20 | 89.49 | 89.49 | 89.49 | 86.21 | 3.28 | 3.67 |
| Hornsea 3 | Orsted (formerly Dong Energy) | England | Offshore wind | committed | AR6 | offshore|offshore_permitted_reduction | blended_contracts | 2,955.00 | 15 | 59.92 | 59.92 | 59.92 | 84.42 | -24.50 | -40.89 |
| Dogger Bank A & B (was Creyke Beck A & B) | SSE/Equinor (formerly Statoil, formerly Forewind) | England | Offshore wind | committed | AR3 | offshore | round_average | 2,400.00 | 15 | 56.68 | 55.25 | 57.98 | 84.42 | -27.74 | -48.95 |
| Dogger Bank South East | RWE Renewables UK Limited & Masdar | England | Offshore wind | consented | AR7 | offshore | exact | 1,500.00 | 20 | 91.20 | 91.20 | 91.20 | 86.21 | 4.99 | 5.47 |
| Dogger Bank South West | RWE Renewables UK Limited & Masdar | England | Offshore wind | consented | AR7 | offshore | exact | 1,500.00 | 20 | 91.20 | 91.20 | 91.20 | 86.21 | 4.99 | 5.47 |
| East Anglia 3 (EA 3) | Scottish Power Renewables | England | Offshore wind | committed | AR6 | offshore|offshore_permitted_reduction | blended_contracts | 1,400.00 | 15 | 55.12 | 55.12 | 55.12 | 84.42 | -29.30 | -53.14 |
| Sofia (Teesside B) | RWE Renewables UK Limited | England | Offshore wind | committed | AR3 | offshore | round_average | 1,400.00 | 15 | 56.68 | 55.25 | 57.98 | 84.42 | -27.74 | -48.95 |
| The East Anglia Array - Norfolk Vanguard East | RWE Renewables UK Limited | England | Offshore wind | consented | AR7 | offshore | exact | 1,380.00 | 20 | 91.20 | 91.20 | 91.20 | 86.21 | 4.99 | 5.47 |
| The East Anglia Array - Norfolk Vanguard West | RWE Renewables UK Limited | England | Offshore wind | consented | AR7 | offshore | exact | 1,380.00 | 20 | 91.20 | 91.20 | 91.20 | 86.21 | 4.99 | 5.47 |
| Dogger Bank C (was Teesside A) | SSE/Equinor (formerly Statoil, formerly Forewind) | England | Offshore wind | committed | AR3 | offshore | round_average | 1,200.00 | 15 | 56.68 | 55.25 | 57.98 | 84.42 | -27.74 | -48.95 |
| Inch Cape | Red Rock Power (ICOL) | Scotland | Offshore wind | committed | AR6 | offshore|offshore_permitted_reduction | blended_contracts | 1,080.00 | 15 | 57.86 | 57.86 | 57.86 | 84.42 | -26.56 | -45.90 |
| East Anglia 2 (EA 2) | Scottish Power Renewables | England | Offshore wind | consented | AR6 | offshore | exact | 900.00 | 15 | 82.03 | 82.03 | 82.03 | 84.42 | -2.39 | -2.91 |
| Awel y Mor Offshore Wind Farm | RWE Renewables | Wales | Offshore wind | consented | AR7 | offshore | exact | 775.00 | 20 | 91.20 | 91.20 | 91.20 | 86.21 | 4.99 | 5.47 |
| Longfield | Longfield Solar Energy Farm Limited (part of EDF Renwables) | England | Solar PV | consented | AR6 | solar | exact | 500.00 | 15 | 69.77 | 69.77 | 69.77 | 35.67 | 34.10 | 48.88 |
| West Burton Solar Project | Island Green Power | England | Solar PV | consented | AR7a | solar | exact | 480.00 | 20 | 65.23 | 65.23 | 65.23 | 41.94 | 23.29 | 35.70 |
