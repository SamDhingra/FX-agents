# S4 MACRO-YIELD-DRIFT (USDJPY after a US release the bond market confirms), seen: entries 2021-01-01 → 2026-09-30

Registered before any data (research/contest/gemini_round2/PREREGISTRATION_S4_2026-12-26.md). Real OANDA bid/ask; R after the spread.

Verdict: **no → closed** (failed: 95% range above 0, positive at 2× spread, both halves > 0, beats control a (USDJPY jumped, the bond didn't), beats control b (no scheduled release))

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 222 | 48% | +0.007 (-0.091 to +0.108) | -0.026 | +0.022 / -0.010 |
| control a (USDJPY jumped, the bond didn't) | 58 | | +0.238 | | |
| control b (no scheduled release) | 195 | | +0.071 | | |

- strategy − control a (USDJPY jumped, the bond didn't): -0.231 (95% range -0.642 to +0.090)
- strategy − control b (no scheduled release): -0.064 (95% range -0.214 to +0.074)

Information (never decides):

- edge before costs +2.3 bps a trade, median spread 1.2 bps, median 1R 30 bps
- by year: 2021 +0.094 (26), 2022 -0.083 (50), 2023 +0.136 (44), 2024 -0.246 (45), 2025 +0.134 (39), 2026 +0.170 (18)
- by side: long +0.031 (115), short -0.019 (107)
- by slot (New York): 08:30 +0.028 (145), 10:00 -0.020 (49), 14:00 -0.055 (28)
- by release: CPI +0.016 (31), FOMC minutes -0.162 (15), FOMC statement +0.069 (13), GDP +0.066 (22), JOLTS +0.249 (18), PPI +0.075 (14), construction spending +0.088 (17), durable goods +0.115 (9), factory orders -0.120 (17), housing starts -0.641 (5), jobless claims +0.140 (61), jobs report -0.115 (27), new home sales -0.268 (5), personal income +0.071 (10), personal income (10:00) +0.097 (1), retail sales +0.169 (21)
- exits: time 172, stop 50
- stops one more spread worse: -0.001
- random side on the same entries: -0.055; 1,000 draws at least as good: p = 0.092

Where the days went: slots 947, jump too small 634, bond disagrees 7, gave the move back 80, candles missing 3, spread too wide 1, traded 222

## Data

- USDJPY: 2020-10-18 → 2026-09-30, 444,083 candles
- USB10Y: 2020-10-18 → 2026-09-30, 362,393 candles
