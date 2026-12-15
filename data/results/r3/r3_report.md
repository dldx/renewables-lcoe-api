REPD extract: `/home/durand/Git/green-rates/data/processed/repd_extract/year=2026/month=12/date=2026-12-07.parquet` (14,425 GB rows; 4,718 screenable projects, 88.69 GW). 1 exact duplicate register row(s) were collapsed to avoid double-counting capacity.

Price base: 2024 real GBP (audited cost table `price_year = 2024`); required tariffs are CPI-indexed strikes (2.0% CPI) under nominal rates; model year 2030; contract term 20 years; after the 20-year term the plant sells at the DESNZ EEP 2024-2050 Reference baseload price (Annex M, 2024 prices, held at the 2050 value after 2050) times the 2025 capture ratio (wind 0.915, solar 0.826) [case 'eep_reference': Offshore wind 100.43 from 2050 for 10 years, Onshore wind 100.43 from 2050 for 5 years, Solar PV 90.66 from 2050 for 18 years GBP/MWh], and closes when that no longer covers its operating costs; DESNZ-basis insurance included; AR8 administrative strike prices as the hurdle. Debt-rate grid 4.50%-16.00%; Bank Rate = debt rate - 2.50 pp (a stated assumption, not a market quote).

**Cohort delta requirement by debt rate** (one homogeneous tariff per technology/bucket cohort; the requirement is `(i - threshold) x 10,000`, linear interpolation on the grid)

| Technology | Bucket | Debt rate | Required δ (bps) | Status | δ=100 clears | δ=250 clears | Max offered dose |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Offshore wind | consented | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | consented | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Offshore wind | planning | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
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
| Onshore wind | consented | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | consented | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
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
| Onshore wind | planning | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Onshore wind | planning | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | consented | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 4.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 5.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 6.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 6.75% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 7.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 7.50% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 8.25% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 9.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 10.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 11.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 12.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 13.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 14.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 15.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |
| Solar PV | planning | 16.00% | 0.0 | clears_without_policy | yes | yes | clears_without_policy |

**GW enabled per offered increment, overall (conditional on the debt rate)**

| Debt rate | Increment (bps) | GW enabled | GW clearing at from | GW clearing at to | Group GW |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4.50% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 4.50% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 4.50% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 4.50% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 5.25% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 5.25% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 5.25% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 5.25% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.75% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.75% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.75% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 6.75% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.50% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.50% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.50% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 7.50% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 8.25% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 8.25% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 8.25% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 8.25% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 9.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 9.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 9.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 9.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 10.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 10.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 10.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 10.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 11.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 11.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 11.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 11.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 12.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 12.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 12.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 12.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 13.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 13.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 13.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 13.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 14.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 14.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 14.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 14.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 15.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 15.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 15.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 15.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 16.00% | 0->100 | 0.000 | 88.686 | 88.686 | 88.686 |
| 16.00% | 100->200 | 0.000 | 88.686 | 88.686 | 88.686 |
| 16.00% | 200->250 | 0.000 | 88.686 | 88.686 | 88.686 |
| 16.00% | 0->250 | 0.000 | 88.686 | 88.686 | 88.686 |

**GW enabled per offered increment at δ = 0 -> 250, by technology and bucket**

| Technology | Bucket | Debt rate | GW enabled (0->250) | Cohort GW |
| ---: | ---: | ---: | ---: | ---: |
| Offshore wind | consented | 4.50% | 0.000 | 16.997 |
| Offshore wind | consented | 5.25% | 0.000 | 16.997 |
| Offshore wind | consented | 6.00% | 0.000 | 16.997 |
| Offshore wind | consented | 6.75% | 0.000 | 16.997 |
| Offshore wind | consented | 7.00% | 0.000 | 16.997 |
| Offshore wind | consented | 7.50% | 0.000 | 16.997 |
| Offshore wind | consented | 8.25% | 0.000 | 16.997 |
| Offshore wind | consented | 9.00% | 0.000 | 16.997 |
| Offshore wind | consented | 10.00% | 0.000 | 16.997 |
| Offshore wind | consented | 11.00% | 0.000 | 16.997 |
| Offshore wind | consented | 12.00% | 0.000 | 16.997 |
| Offshore wind | consented | 13.00% | 0.000 | 16.997 |
| Offshore wind | consented | 14.00% | 0.000 | 16.997 |
| Offshore wind | consented | 15.00% | 0.000 | 16.997 |
| Offshore wind | consented | 16.00% | 0.000 | 16.997 |
| Offshore wind | planning | 4.50% | 0.000 | 18.658 |
| Offshore wind | planning | 5.25% | 0.000 | 18.658 |
| Offshore wind | planning | 6.00% | 0.000 | 18.658 |
| Offshore wind | planning | 6.75% | 0.000 | 18.658 |
| Offshore wind | planning | 7.00% | 0.000 | 18.658 |
| Offshore wind | planning | 7.50% | 0.000 | 18.658 |
| Offshore wind | planning | 8.25% | 0.000 | 18.658 |
| Offshore wind | planning | 9.00% | 0.000 | 18.658 |
| Offshore wind | planning | 10.00% | 0.000 | 18.658 |
| Offshore wind | planning | 11.00% | 0.000 | 18.658 |
| Offshore wind | planning | 12.00% | 0.000 | 18.658 |
| Offshore wind | planning | 13.00% | 0.000 | 18.658 |
| Offshore wind | planning | 14.00% | 0.000 | 18.658 |
| Offshore wind | planning | 15.00% | 0.000 | 18.658 |
| Offshore wind | planning | 16.00% | 0.000 | 18.658 |
| Onshore wind | consented | 4.50% | 0.000 | 4.902 |
| Onshore wind | consented | 5.25% | 0.000 | 4.902 |
| Onshore wind | consented | 6.00% | 0.000 | 4.902 |
| Onshore wind | consented | 6.75% | 0.000 | 4.902 |
| Onshore wind | consented | 7.00% | 0.000 | 4.902 |
| Onshore wind | consented | 7.50% | 0.000 | 4.902 |
| Onshore wind | consented | 8.25% | 0.000 | 4.902 |
| Onshore wind | consented | 9.00% | 0.000 | 4.902 |
| Onshore wind | consented | 10.00% | 0.000 | 4.902 |
| Onshore wind | consented | 11.00% | 0.000 | 4.902 |
| Onshore wind | consented | 12.00% | 0.000 | 4.902 |
| Onshore wind | consented | 13.00% | 0.000 | 4.902 |
| Onshore wind | consented | 14.00% | 0.000 | 4.902 |
| Onshore wind | consented | 15.00% | 0.000 | 4.902 |
| Onshore wind | consented | 16.00% | 0.000 | 4.902 |
| Onshore wind | planning | 4.50% | 0.000 | 12.628 |
| Onshore wind | planning | 5.25% | 0.000 | 12.628 |
| Onshore wind | planning | 6.00% | 0.000 | 12.628 |
| Onshore wind | planning | 6.75% | 0.000 | 12.628 |
| Onshore wind | planning | 7.00% | 0.000 | 12.628 |
| Onshore wind | planning | 7.50% | 0.000 | 12.628 |
| Onshore wind | planning | 8.25% | 0.000 | 12.628 |
| Onshore wind | planning | 9.00% | 0.000 | 12.628 |
| Onshore wind | planning | 10.00% | 0.000 | 12.628 |
| Onshore wind | planning | 11.00% | 0.000 | 12.628 |
| Onshore wind | planning | 12.00% | 0.000 | 12.628 |
| Onshore wind | planning | 13.00% | 0.000 | 12.628 |
| Onshore wind | planning | 14.00% | 0.000 | 12.628 |
| Onshore wind | planning | 15.00% | 0.000 | 12.628 |
| Onshore wind | planning | 16.00% | 0.000 | 12.628 |
| Solar PV | consented | 4.50% | 0.000 | 18.944 |
| Solar PV | consented | 5.25% | 0.000 | 18.944 |
| Solar PV | consented | 6.00% | 0.000 | 18.944 |
| Solar PV | consented | 6.75% | 0.000 | 18.944 |
| Solar PV | consented | 7.00% | 0.000 | 18.944 |
| Solar PV | consented | 7.50% | 0.000 | 18.944 |
| Solar PV | consented | 8.25% | 0.000 | 18.944 |
| Solar PV | consented | 9.00% | 0.000 | 18.944 |
| Solar PV | consented | 10.00% | 0.000 | 18.944 |
| Solar PV | consented | 11.00% | 0.000 | 18.944 |
| Solar PV | consented | 12.00% | 0.000 | 18.944 |
| Solar PV | consented | 13.00% | 0.000 | 18.944 |
| Solar PV | consented | 14.00% | 0.000 | 18.944 |
| Solar PV | consented | 15.00% | 0.000 | 18.944 |
| Solar PV | consented | 16.00% | 0.000 | 18.944 |
| Solar PV | planning | 4.50% | 0.000 | 16.556 |
| Solar PV | planning | 5.25% | 0.000 | 16.556 |
| Solar PV | planning | 6.00% | 0.000 | 16.556 |
| Solar PV | planning | 6.75% | 0.000 | 16.556 |
| Solar PV | planning | 7.00% | 0.000 | 16.556 |
| Solar PV | planning | 7.50% | 0.000 | 16.556 |
| Solar PV | planning | 8.25% | 0.000 | 16.556 |
| Solar PV | planning | 9.00% | 0.000 | 16.556 |
| Solar PV | planning | 10.00% | 0.000 | 16.556 |
| Solar PV | planning | 11.00% | 0.000 | 16.556 |
| Solar PV | planning | 12.00% | 0.000 | 16.556 |
| Solar PV | planning | 13.00% | 0.000 | 16.556 |
| Solar PV | planning | 14.00% | 0.000 | 16.556 |
| Solar PV | planning | 15.00% | 0.000 | 16.556 |
| Solar PV | planning | 16.00% | 0.000 | 16.556 |

**Project rows: one example per technology at the reference rate** (the full long table is the parquet / gzipped CSV; every row states that costs and tariffs are cohort-level, not project-specific)

| REPD ref | Site | Technology | Status | MW | Region | Debt rate | Threshold | Required δ (bps) | Status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2471 | East Anglia 1 North (EA 4) | Offshore wind | Awaiting Construction | 800.000 | Offshore | 9.00% | 16.00% | 0.0 | clears_without_policy |
| 2767 | Chirmorie Wind Farm | Onshore wind | Awaiting Construction | 80.000 | Scotland | 9.00% | 16.00% | 0.0 | clears_without_policy |
| 1310 | The Hollies Solar Park - Skegness - extension | Solar PV | Awaiting Construction | 1.400 | East Midlands | 9.00% | 16.00% | 0.0 | clears_without_policy |

**A single unconditional 'GW enabled by green rates' number does not exist.** The GW a dose enables is the difference between clearing sets at two debt rates, so it is zero while the whole pipeline already clears and zero again once the requirement exceeds the dose. The 0 -> 250 column above is the conditional answer; the overall GW enabled at 0 -> 250 across the grid ranges from 0.00 GW to 0.00 GW.
