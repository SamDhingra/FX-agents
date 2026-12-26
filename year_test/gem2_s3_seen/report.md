# S3 XETRA-MOC-PAIR (DE30 against US30 after the Xetra close), seen: entries 2021-01-01 → 2026-09-30

Registered before any data (research/contest/gemini_round2/PREREGISTRATION_2026-12-25.md, amended Dec 26). Real OANDA bid/ask; R after the spread. One trade = the average of the two legs.

Verdict: **no → closed** (failed: at least 100 trades, 95% range above 0, positive at 2× spread)

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 73 | 52% | +0.009 (-0.018 to +0.036) | -0.002 | +0.018 / +0.001 |
| control a (2 hours earlier) | 172 | | -0.007 | | |
| control b (random legs, same entries) | 73 | | -0.010 | | |

- strategy − control a (2 hours earlier): +0.016 (95% range -0.023 to +0.056)
- strategy − control b (random legs, same entries): +0.020 (95% range -0.009 to +0.050)

Information (never decides):

- edge before costs +1.2 bps a trade (average leg), median spread 1.0 bps, median 1R 103 bps
- by year: 2021 +0.054 (5), 2022 +0.027 (17), 2023 -0.005 (15), 2024 -0.017 (7), 2025 +0.019 (18), 2026 -0.018 (11)
- by side: long DE30, short US30 +0.033 (47), short DE30, long US30 -0.033 (26)
- by leg: DE30 +0.049, US30 -0.030
- exits: time 63, one leg stopped 10; carried past 17:00 New York by missing bars: 1
- stops one more spread worse: +0.009
- random side on the same entries: -0.010; 1,000 draws at least as good: p = 0.126

Where the days went: sessions 1462, look-back not filled 16, gap too small 1082, no push into the close 265, spread too wide 10, euro shock 11, quiet market 5, traded 73

## Data

- DE30: 2020-10-19 → 2026-09-30, 366,580 candles
- US30: 2021-01-03 → 2026-09-30, 2,005,235 candles
- EURUSD: 2020-10-18 → 2026-09-30, 444,086 candles
