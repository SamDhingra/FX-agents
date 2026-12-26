# S1 WMR-FIX-REV (fade the 16:00 London fix), seen: entries 2021-01-01 → 2026-09-30

Registered before any data (research/contest/gemini_round2/PREREGISTRATION_2026-12-25.md). Real OANDA bid/ask; R after the spread.

Verdict: **no → closed** (failed: 95% range above 0, positive at 2× spread, both halves > 0, beats control a (3 hours earlier), beats control b (2 hours later), beats control c (random side, same entries))

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 330 | 46% | -0.056 (-0.111 to +0.001) | -0.104 | -0.056 / -0.057 |
| control a (3 hours earlier) | 408 | | +0.000 | | |
| control b (2 hours later) | 297 | | -0.042 | | |
| control c (random side, same entries) | 330 | | -0.042 | | |

- strategy − control a (3 hours earlier): -0.057 (95% range -0.131 to +0.017)
- strategy − control b (2 hours later): -0.014 (95% range -0.098 to +0.071)
- strategy − control c (random side, same entries): -0.015 (95% range -0.071 to +0.045)

Information (never decides):

- edge before costs -0.3 bps a trade, median spread 1.4 bps, median 1R 29 bps
- by year: 2021 -0.035 (61), 2022 -0.049 (73), 2023 -0.080 (49), 2024 -0.164 (44), 2025 -0.051 (60), 2026 +0.031 (43)
- by side: long -0.063 (182), short -0.048 (148)
- by pair: AUDUSD -0.093 (82), EURUSD -0.006 (89), GBPUSD -0.068 (79), USDCAD -0.064 (80)
- exits: time 297, stop 33
- stops one more spread worse: -0.061
- random side on the same entries: -0.042; 1,000 draws at least as good: p = 0.696

Where the days went: sessions 1541, look-back not filled 15, move too small 732, no push into the fix 368, other pairs disagree 85, traded 330

## Data

- EURUSD: 2020-10-18 → 2026-09-30, 444,086 candles
- GBPUSD: 2020-10-18 → 2026-09-30, 443,924 candles
- AUDUSD: 2020-10-18 → 2026-09-30, 443,624 candles
- USDCAD: 2020-10-18 → 2026-09-30, 443,929 candles
