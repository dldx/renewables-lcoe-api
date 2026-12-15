REPD extract: `/home/durand/Git/green-rates/data/processed/repd_extract/year=2026/month=12/date=2026-12-07.parquet` (14,425 GB rows)

Engine: CPI-indexed strike under nominal rates at 2.0% CPI, closure when the post-term merchant margin is negative, post-tax CFADS sculpting, tax-loss relief, DESNZ-basis insurance; 2024 prices (audit 2026-12-09, D-C1/D-C2/D-M3/D-M7).

Merchant tail (2026-12-13): after the 20-year term the plant sells at the DESNZ EEP 2024-2050 Reference baseload price (Annex M, 2024 prices, held at the 2050 value after 2050) times the 2025 capture ratio (wind 0.915, solar 0.826) [case 'eep_reference': Offshore wind 100.43 from 2050 for 10 years, Onshore wind 100.43 from 2050 for 5 years, Solar PV 90.66 from 2050 for 18 years GBP/MWh], and closes when that no longer covers its operating costs.

Population (audit D-M6): floating offshore identified by REPD site name or LCCC crosswalk contract technology and left unpriced (1.79 GW in the live pipeline); 483 REPD 'Revised' rows (10.07 GW, all technologies) superseded by another record of the same scheme and dropped; 24 rows whose CfD the LCCC register records as Terminated screened as uncontracted capacity in the 'terminated_cfd' class (3.38 GW in the live pipeline).

**Capacity by technology, bucket and contract status (GW)**
| Technology | Bucket | Contract | Projects | GW |
| --- | --- | --- | --- | --- |
| Offshore wind | committed | contracted | 6 | 10.44 |
| Offshore wind | committed | terminated_cfd | 1 | 1.40 |
| Offshore wind | consented | contracted | 7 | 11.54 |
| Offshore wind | consented | terminated_cfd | 1 | 2.40 |
| Offshore wind | consented | uncontracted | 18 | 14.60 |
| Offshore wind | delivered | contracted | 12 | 9.37 |
| Offshore wind | delivered | uncontracted | 38 | 6.64 |
| Offshore wind | planning | uncontracted | 12 | 18.66 |
| Offshore wind | withdrawn | uncontracted | 8 | 3.79 |
| Onshore wind | committed | contracted | 18 | 1.63 |
| Onshore wind | committed | terminated_cfd | 1 | 0.08 |
| Onshore wind | committed | uncontracted | 17 | 0.31 |
| Onshore wind | consented | contracted | 46 | 2.14 |
| Onshore wind | consented | terminated_cfd | 7 | 0.53 |
| Onshore wind | consented | uncontracted | 203 | 4.37 |
| Onshore wind | delivered | contracted | 25 | 1.54 |
| Onshore wind | delivered | uncontracted | 684 | 12.80 |
| Onshore wind | planning | contracted | 6 | 0.37 |
| Onshore wind | planning | uncontracted | 274 | 12.63 |
| Onshore wind | superseded | contracted | 2 | 0.40 |
| Onshore wind | superseded | uncontracted | 131 | 2.56 |
| Onshore wind | withdrawn | contracted | 1 | 0.01 |
| Onshore wind | withdrawn | uncontracted | 921 | 19.74 |
| Solar PV | committed | contracted | 52 | 2.01 |
| Solar PV | committed | uncontracted | 157 | 1.65 |
| Solar PV | consented | contracted | 247 | 9.77 |
| Solar PV | consented | terminated_cfd | 13 | 0.45 |
| Solar PV | consented | uncontracted | 3553 | 18.49 |
| Solar PV | delivered | contracted | 35 | 1.47 |
| Solar PV | delivered | uncontracted | 1348 | 9.60 |
| Solar PV | planning | contracted | 10 | 0.45 |
| Solar PV | planning | uncontracted | 638 | 16.56 |
| Solar PV | superseded | contracted | 2 | 0.06 |
| Solar PV | superseded | uncontracted | 212 | 1.77 |
| Solar PV | withdrawn | contracted | 3 | 0.10 |
| Solar PV | withdrawn | uncontracted | 818 | 7.21 |

**Pipeline capacity the screen cannot price**
| Technology | GW | Reason |
| --- | --- | --- |
| Battery | 117.12 | no CfD pot or administrative strike price; a battery is paid an arbitrage spread, not a strike, so a tariff hurdle would be the wrong object |
| Pumped Storage Hydroelectricity | 11.54 | the audited table carries no energy CAPEX for the storage rows, so a duration-specific cost cannot be built |
| Hydrogen | 4.22 | no audited cost row |
| Floating offshore wind (registered as Wind Offshore) | 1.79 | the REPD does not separate floating from fixed offshore and the cost table has no floating row |
| EfW Incineration | 1.24 | no audited cost row |
| Biomass (dedicated) | 0.43 | no audited cost row |
| Tidal Stream | 0.35 | the cost table prices it but the engine has no tidal assumption class |
| Advanced Conversion Technologies | 0.31 | no audited cost row |
| Anaerobic Digestion | 0.13 | no audited cost row |
| Liquid Air Energy Storage | 0.10 | same missing energy CAPEX as the other storage rows |
| Large Hydro | 0.06 | no audited cost row |
| Geothermal | 0.05 | no audited cost row |
| Landfill Gas | 0.05 | no audited cost row |
| Shoreline Wave | 0.03 | no audited cost row |
| Small Hydro | 0.02 | no audited cost row |
| Compressed Air Energy Storage | 0.01 | no audited cost row |

**Thresholds against the AR8 administrative strike price**
| Technology | Bucket | Term | MW | AR8 cap | Headroom at reference | Fails above (δ=0) | Fails above (δ=250) | Shift (bps) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Solar PV | consented | 20 | 18,944.40 | 75.00 | 44.10 | above 16.0% | above 16.0% |  |
| Offshore wind | consented | 20 | 16,997.40 | 113.00 | 23.70 | above 16.0% | above 16.0% |  |
| Onshore wind | consented | 20 | 4,906.10 | 92.00 | 48.60 | above 16.0% | above 16.0% |  |
| Offshore wind | planning | 20 | 18,658.00 | 113.00 | 23.70 | above 16.0% | above 16.0% |  |
| Solar PV | planning | 20 | 16,555.60 | 75.00 | 44.10 | above 16.0% | above 16.0% |  |
| Onshore wind | planning | 20 | 12,628.40 | 92.00 | 48.60 | above 16.0% | above 16.0% |  |

**AR5 back-test (direction only: the audited basis is the 2025 report, not the bid vintage)**
| Technology | Debt rate | Required | AR5 cap | Over cap | Audited CAPEX | Audited load factor |
| --- | --- | --- | --- | --- | --- | --- |
| Offshore wind | 7.75% | 86.84 | 61.31 | 41.60 | 2,670.00 | 0.48 |
| Onshore wind | 7.75% | 41.71 | 73.85 | -43.50 | 1,380.00 | 0.36 |
| Solar PV | 7.75% | 36.60 | 65.49 | -44.10 | 530.00 | 0.12 |

**Vintage reconciliation: offshore required tariff against the net load factor**
| Net load factor | Debt rate | Required | AR7 clearing | vs AR7 |
| --- | --- | --- | --- | --- |
| 0.48 | 7.00% | 86.21 | 91.20 | -5.50 |
| 0.55 | 7.00% | 73.54 | 91.20 | -19.40 |
| 0.60 | 7.00% | 66.30 | 91.20 | -27.30 |
| 0.65 | 7.00% | 60.18 | 91.20 | -34.00 |

**GW clearing the AR8 cap across the grid, δ = 0 bps**
| Debt rate | Clearing GW | Pipeline GW | Share |
| --- | --- | --- | --- |
| 4.50% | 88.69 | 88.69 | 100.00 |
| 5.25% | 88.69 | 88.69 | 100.00 |
| 6.00% | 88.69 | 88.69 | 100.00 |
| 6.75% | 88.69 | 88.69 | 100.00 |
| 7.00% | 88.69 | 88.69 | 100.00 |
| 7.50% | 88.69 | 88.69 | 100.00 |
| 8.25% | 88.69 | 88.69 | 100.00 |
| 9.00% | 88.69 | 88.69 | 100.00 |
| 10.00% | 88.69 | 88.69 | 100.00 |
| 11.00% | 88.69 | 88.69 | 100.00 |
| 12.00% | 88.69 | 88.69 | 100.00 |
| 13.00% | 88.69 | 88.69 | 100.00 |
| 14.00% | 88.69 | 88.69 | 100.00 |
| 15.00% | 88.69 | 88.69 | 100.00 |
| 16.00% | 88.69 | 88.69 | 100.00 |

**GW clearing the AR8 cap across the grid, δ = 250 bps**
| Debt rate | Clearing GW | Pipeline GW | Share |
| --- | --- | --- | --- |
| 4.50% | 88.69 | 88.69 | 100.00 |
| 5.25% | 88.69 | 88.69 | 100.00 |
| 6.00% | 88.69 | 88.69 | 100.00 |
| 6.75% | 88.69 | 88.69 | 100.00 |
| 7.00% | 88.69 | 88.69 | 100.00 |
| 7.50% | 88.69 | 88.69 | 100.00 |
| 8.25% | 88.69 | 88.69 | 100.00 |
| 9.00% | 88.69 | 88.69 | 100.00 |
| 10.00% | 88.69 | 88.69 | 100.00 |
| 11.00% | 88.69 | 88.69 | 100.00 |
| 12.00% | 88.69 | 88.69 | 100.00 |
| 13.00% | 88.69 | 88.69 | 100.00 |
| 14.00% | 88.69 | 88.69 | 100.00 |
| 15.00% | 88.69 | 88.69 | 100.00 |
| 16.00% | 88.69 | 88.69 | 100.00 |
