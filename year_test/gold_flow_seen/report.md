# Gold breakout × futures order flow (seen, 2021 → Sep 2026)

Registered Dec 31 2026 before the data was bought (research/gold_flow/PREREGISTRATION_2026-12-31.md). Rule: skip the day when aggressive COMEX gold trading in the 15 minutes before the fill was against the breakout, or balanced.

The book on these days: 1461 days, avg +0.055R, win 50%. With the rule: 1085 days, avg +0.047R.

| verdict | skipped | skipped avg R | kept avg R | change per day (95% range) | halves | random p | free price version |
|---|---|---|---|---|---|---|---|
| **no** (95% range above 0, both halves > 0, beats random skips (p < 0.05), beats the free price version) | 376 of 1461 | +0.077 | +0.047 | -0.020 (-0.041 to -0.001) | -0.002 / -0.037 | 0.72 | -0.006 (62 skipped); flow minus free -0.035 to +0.005 |

**Closed. No other window, threshold or depth data is tried on these days, and the vault is not bought.**

## Information only

| window | skipped | skipped avg R | kept avg R | change per day |
|---|---|---|---|---|
| 5 min | 359 | +0.059 | +0.054 | -0.014 |
| 15 min | 376 | +0.077 | +0.047 | -0.020 |
| 30 min | 375 | +0.138 | +0.026 | -0.035 |
| 60 min | 396 | +0.069 | +0.050 | -0.019 |

| flow quarter | days | avg flow | avg R |
|---|---|---|---|
| 1 most against | 358 | -0.07 | +0.079 |
| 2 | 357 | +0.03 | +0.020 |
| 3 | 357 | +0.10 | +0.043 |
| 4 most with | 358 | +0.22 | +0.087 |

- busier than usual (last 15 minutes against the 45 before): avg +0.049R; quieter: +0.066R
- days without enough data (kept as normal): 31
- contracts with no side given: 1.8%
- data requested from Databento: $5.11

| year | days | skipped | skipped avg R | kept avg R |
|---|---|---|---|---|
| 2021 | 255 | 64 | +0.114 | +0.030 |
| 2022 | 256 | 83 | -0.018 | -0.009 |
| 2023 | 256 | 70 | -0.026 | +0.013 |
| 2024 | 258 | 63 | +0.198 | +0.014 |
| 2025 | 255 | 40 | +0.109 | +0.020 |
| 2026 | 181 | 56 | +0.142 | +0.303 |

| side | days | skipped | skipped avg R | kept avg R |
|---|---|---|---|---|
| buy | 760 | 168 | +0.082 | +0.066 |
| sell | 701 | 208 | +0.072 | +0.025 |
