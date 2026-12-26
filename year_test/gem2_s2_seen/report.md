# S2 LBMA-BOND-REV (fade the 15:00 London gold auction), seen: entries 2021-01-01 → 2026-09-30

Registered before any data (research/contest/gemini_round2/PREREGISTRATION_2026-12-25.md). Real OANDA bid/ask; R after the spread.

Verdict: **no → closed** (failed: at least 100 trades, 95% range above 0, positive at 2× spread, both halves > 0, beats control b (2 hours later))

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 53 | 51% | -0.034 (-0.205 to +0.130) | -0.055 | -0.158 / +0.115 |
| control a (raw gold fade, same number of days) | 53 | | -0.087 | | |
| control b (2 hours later) | 15 | | +0.009 | | |

- strategy − control a (raw gold fade, same number of days): +0.052 (95% range -0.059 to +0.174)
- strategy − control b (2 hours later): -0.043 (95% range -0.537 to +0.401)

Information (never decides):

- edge before costs +2.3 bps a trade, median spread 1.6 bps, median 1R 81 bps
- by year: 2021 -0.081 (4), 2022 -0.325 (14), 2023 -0.044 (13), 2024 +0.206 (8), 2025 +0.027 (12), 2026 +0.827 (2)
- by side: long +0.183 (32), short -0.366 (21)
- exits: time 45, stop 8
- stops one more spread worse: -0.038
- random side on the same entries: -0.035; 1,000 draws at least as good: p = 0.489

Where the days went: gold sessions 1481, note or euro short of minutes 709, a named minute is missing 45, look-back not filled 15, gold's own move too small 624, no push into the auction 30, bond shock 2, spread too wide 3, traded 53

## Data

- XAUUSD: 2021-01-03 → 2026-09-30, 2,029,022 candles
- USB10Y: 2020-10-18 → 2026-09-30, 1,111,668 candles
- EURUSD: 2020-10-18 → 2026-09-30, 2,193,044 candles
