# Gemini's contest strategies (vault: entries 2016-01-01 → 2020-12-31)

Registered Dec 15 2026 before any data (research/contest/gemini/PREREGISTRATION_2026-12-15.md); the entry word for word in research/contest/gemini/. Real OANDA bid/ask; R after the spread (and financing on S2's overnight holds, 5% a year). 2× costs = one more spread.

2016–2020, run once for a strategy that passed 2021–2026: it must be positive here.

## S1 NA-MOM (NDQ noise-band momentum)

Verdict: **positive → paper book**

| | trades | win | avg R (95% range) | 2× spread | halves (split 2018-07-01) |
|---|---|---|---|---|---|
| strategy | 603 | 35% | +0.109 (+0.033 to +0.187) | +0.080 | +0.133 / +0.085 |
| control 1 (random side, same entries) | 603 | | +0.011 | | |
| control 2 (long every day at 10:00) | 1268 | | +0.020 | | |

- strategy − control 1 (random side, same entries): +0.098 (95% range +0.047 to +0.151)
- strategy − control 2 (long every day at 10:00): +0.089 (95% range -0.016 to +0.199)

Information (never decides):

- by year: 2016 +0.078 (129), 2017 +0.067 (120), 2018 +0.287 (120), 2019 -0.042 (118), 2020 +0.156 (116)
- by side: long +0.087 (308), short +0.132 (295)
- exits: band 328, time 166, stop 109
- stops one more spread worse: +0.104
- 1,000 random-side shuffles at least as good: p = 0.003
- by entry half-hour: 10:00 +0.099 (246), 10:30 +0.014 (99), 11:00 +0.160 (52), 11:30 +0.070 (44), 12:00 +0.561 (38), 12:30 +0.193 (42), 13:00 -0.273 (16), 13:30 +0.211 (14), 14:00 -0.075 (16), 14:30 +0.039 (20), 15:00 +0.057 (16)

## Data

- NDQ 1-minute: 2015-11-01 → 2020-12-31, 1314 warm sessions
