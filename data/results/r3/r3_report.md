REPD extract: `/home/durand/Git/green-rates/data/processed/repd_extract/year=2026/month=12/date=2026-12-07.parquet` (14,425 GB rows; 5,042 screenable projects, 90.63 GW). 1 exact duplicate register row(s) were collapsed to avoid double-counting capacity.

Price base: 2024 real GBP (audited cost table `price_year = 2024`); model year 2030; contract term 20 years; merchant tail zero; AR8 administrative strike prices as the hurdle. Debt-rate grid 4.50%-12.00%; Bank Rate = debt rate - 2.50 pp (a stated assumption, not a market quote).

**Cohort delta requirement by debt rate** (one homogeneous tariff per technology/bucket cohort; the requirement is `(i - threshold) x 10,000`, linear interpolation on the grid)

| Technology | Bucket | Debt rate | Required δ (bps) | Status | δ=100 clears | δ=250 clears | Max offered dose |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Offshore wind | consented | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 8.25% | 31.4 | interpolated_exact_identity | yes | yes | restored_at_100bps |
| Offshore wind | consented | 9.00% | 106.4 | interpolated_exact_identity | no | yes | restored_at_200bps |
| Offshore wind | consented | 10.00% | 206.4 | interpolated_exact_identity | no | yes | restored_at_250bps |
| Offshore wind | consented | 11.00% | 306.4 | interpolated_exact_identity | no | no | not_restored_at_250bps |
| Offshore wind | consented | 12.00% | 406.4 | interpolated_exact_identity | no | no | not_restored_at_250bps |
| Offshore wind | planning | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 8.25% | 31.4 | interpolated_exact_identity | yes | yes | restored_at_100bps |
| Offshore wind | planning | 9.00% | 106.4 | interpolated_exact_identity | no | yes | restored_at_200bps |
| Offshore wind | planning | 10.00% | 206.4 | interpolated_exact_identity | no | yes | restored_at_250bps |
| Offshore wind | planning | 11.00% | 306.4 | interpolated_exact_identity | no | no | not_restored_at_250bps |
| Offshore wind | planning | 12.00% | 406.4 | interpolated_exact_identity | no | no | not_restored_at_250bps |
| Onshore wind | consented | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 11.00% | 91.3 | interpolated_exact_identity | yes | yes | restored_at_100bps |
| Solar PV | consented | 12.00% | 191.3 | interpolated_exact_identity | no | yes | restored_at_200bps |
| Solar PV | planning | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 11.00% | 91.3 | interpolated_exact_identity | yes | yes | restored_at_100bps |
| Solar PV | planning | 12.00% | 191.3 | interpolated_exact_identity | no | yes | restored_at_200bps |

**GW enabled per offered increment, overall (conditional on the debt rate)**

| Debt rate | Increment (bps) | GW enabled | GW clearing at from | GW clearing at to | Group GW |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4.50% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 4.50% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 4.50% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 4.50% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 5.25% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 5.25% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 5.25% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 5.25% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.00% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.00% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.00% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.00% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.75% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.75% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.75% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 6.75% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.00% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.00% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.00% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.00% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.50% | 0->100 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.50% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.50% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 7.50% | 0->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 8.25% | 0->100 | 34.258 | 56.369 | 90.627 | 90.627 |
| 8.25% | 100->200 | 0.000 | 90.627 | 90.627 | 90.627 |
| 8.25% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 8.25% | 0->250 | 34.258 | 56.369 | 90.627 | 90.627 |
| 9.00% | 0->100 | 0.000 | 56.369 | 56.369 | 90.627 |
| 9.00% | 100->200 | 34.258 | 56.369 | 90.627 | 90.627 |
| 9.00% | 200->250 | 0.000 | 90.627 | 90.627 | 90.627 |
| 9.00% | 0->250 | 34.258 | 56.369 | 90.627 | 90.627 |
| 10.00% | 0->100 | 0.000 | 56.369 | 56.369 | 90.627 |
| 10.00% | 100->200 | 0.000 | 56.369 | 56.369 | 90.627 |
| 10.00% | 200->250 | 34.258 | 56.369 | 90.627 | 90.627 |
| 10.00% | 0->250 | 34.258 | 56.369 | 90.627 | 90.627 |
| 11.00% | 0->100 | 36.816 | 19.553 | 56.369 | 90.627 |
| 11.00% | 100->200 | 0.000 | 56.369 | 56.369 | 90.627 |
| 11.00% | 200->250 | 0.000 | 56.369 | 56.369 | 90.627 |
| 11.00% | 0->250 | 36.816 | 19.553 | 56.369 | 90.627 |
| 12.00% | 0->100 | 0.000 | 19.553 | 19.553 | 90.627 |
| 12.00% | 100->200 | 36.816 | 19.553 | 56.369 | 90.627 |
| 12.00% | 200->250 | 0.000 | 56.369 | 56.369 | 90.627 |
| 12.00% | 0->250 | 36.816 | 19.553 | 56.369 | 90.627 |

**GW enabled per offered increment at δ = 0 -> 250, by technology and bucket**

| Technology | Bucket | Debt rate | GW enabled (0->250) | Cohort GW |
| ---: | ---: | ---: | ---: | ---: |
| Offshore wind | consented | 4.50% | 0.000 | 14.600 |
| Offshore wind | consented | 5.25% | 0.000 | 14.600 |
| Offshore wind | consented | 6.00% | 0.000 | 14.600 |
| Offshore wind | consented | 6.75% | 0.000 | 14.600 |
| Offshore wind | consented | 7.00% | 0.000 | 14.600 |
| Offshore wind | consented | 7.50% | 0.000 | 14.600 |
| Offshore wind | consented | 8.25% | 14.600 | 14.600 |
| Offshore wind | consented | 9.00% | 14.600 | 14.600 |
| Offshore wind | consented | 10.00% | 14.600 | 14.600 |
| Offshore wind | consented | 11.00% | 0.000 | 14.600 |
| Offshore wind | consented | 12.00% | 0.000 | 14.600 |
| Offshore wind | planning | 4.50% | 0.000 | 19.658 |
| Offshore wind | planning | 5.25% | 0.000 | 19.658 |
| Offshore wind | planning | 6.00% | 0.000 | 19.658 |
| Offshore wind | planning | 6.75% | 0.000 | 19.658 |
| Offshore wind | planning | 7.00% | 0.000 | 19.658 |
| Offshore wind | planning | 7.50% | 0.000 | 19.658 |
| Offshore wind | planning | 8.25% | 19.658 | 19.658 |
| Offshore wind | planning | 9.00% | 19.658 | 19.658 |
| Offshore wind | planning | 10.00% | 19.658 | 19.658 |
| Offshore wind | planning | 11.00% | 0.000 | 19.658 |
| Offshore wind | planning | 12.00% | 0.000 | 19.658 |
| Onshore wind | consented | 4.50% | 0.000 | 4.368 |
| Onshore wind | consented | 5.25% | 0.000 | 4.368 |
| Onshore wind | consented | 6.00% | 0.000 | 4.368 |
| Onshore wind | consented | 6.75% | 0.000 | 4.368 |
| Onshore wind | consented | 7.00% | 0.000 | 4.368 |
| Onshore wind | consented | 7.50% | 0.000 | 4.368 |
| Onshore wind | consented | 8.25% | 0.000 | 4.368 |
| Onshore wind | consented | 9.00% | 0.000 | 4.368 |
| Onshore wind | consented | 10.00% | 0.000 | 4.368 |
| Onshore wind | consented | 11.00% | 0.000 | 4.368 |
| Onshore wind | consented | 12.00% | 0.000 | 4.368 |
| Onshore wind | planning | 4.50% | 0.000 | 15.185 |
| Onshore wind | planning | 5.25% | 0.000 | 15.185 |
| Onshore wind | planning | 6.00% | 0.000 | 15.185 |
| Onshore wind | planning | 6.75% | 0.000 | 15.185 |
| Onshore wind | planning | 7.00% | 0.000 | 15.185 |
| Onshore wind | planning | 7.50% | 0.000 | 15.185 |
| Onshore wind | planning | 8.25% | 0.000 | 15.185 |
| Onshore wind | planning | 9.00% | 0.000 | 15.185 |
| Onshore wind | planning | 10.00% | 0.000 | 15.185 |
| Onshore wind | planning | 11.00% | 0.000 | 15.185 |
| Onshore wind | planning | 12.00% | 0.000 | 15.185 |
| Solar PV | consented | 4.50% | 0.000 | 18.495 |
| Solar PV | consented | 5.25% | 0.000 | 18.495 |
| Solar PV | consented | 6.00% | 0.000 | 18.495 |
| Solar PV | consented | 6.75% | 0.000 | 18.495 |
| Solar PV | consented | 7.00% | 0.000 | 18.495 |
| Solar PV | consented | 7.50% | 0.000 | 18.495 |
| Solar PV | consented | 8.25% | 0.000 | 18.495 |
| Solar PV | consented | 9.00% | 0.000 | 18.495 |
| Solar PV | consented | 10.00% | 0.000 | 18.495 |
| Solar PV | consented | 11.00% | 18.495 | 18.495 |
| Solar PV | consented | 12.00% | 18.495 | 18.495 |
| Solar PV | planning | 4.50% | 0.000 | 18.321 |
| Solar PV | planning | 5.25% | 0.000 | 18.321 |
| Solar PV | planning | 6.00% | 0.000 | 18.321 |
| Solar PV | planning | 6.75% | 0.000 | 18.321 |
| Solar PV | planning | 7.00% | 0.000 | 18.321 |
| Solar PV | planning | 7.50% | 0.000 | 18.321 |
| Solar PV | planning | 8.25% | 0.000 | 18.321 |
| Solar PV | planning | 9.00% | 0.000 | 18.321 |
| Solar PV | planning | 10.00% | 0.000 | 18.321 |
| Solar PV | planning | 11.00% | 18.321 | 18.321 |
| Solar PV | planning | 12.00% | 18.321 | 18.321 |

**Project rows: one example per technology at the reference rate** (the full long table is the parquet / gzipped CSV; every row states that costs and tariffs are cohort-level, not project-specific)

| REPD ref | Site | Technology | Status | MW | Region | Debt rate | Threshold | Required δ (bps) | Status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2471 | East Anglia 1 North (EA 4) | Offshore wind | Awaiting Construction | 800.000 | Offshore | 9.00% | 7.94% | 106.4 | interpolated_exact_identity |
| 3417 | Shepherd's Rig Wind Farm | Onshore wind | Awaiting Construction | 81.000 | Scotland | 9.00% | 12.00% | 0.0 | clears_without_policy |
| 1310 | The Hollies Solar Park - Skegness - extension | Solar PV | Awaiting Construction | 1.400 | East Midlands | 9.00% | 10.09% | 0.0 | clears_without_policy |

**A single unconditional 'GW enabled by green rates' number does not exist.** The GW a dose enables is the difference between clearing sets at two debt rates, so it is zero while the whole pipeline already clears and zero again once the requirement exceeds the dose. The 0 -> 250 column above is the conditional answer; the overall GW enabled at 0 -> 250 across the grid ranges from 0.00 GW to 36.82 GW.
