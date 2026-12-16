# Gemini's contest strategies (seen: entries 2021-01-01 → 2026-09-30)

Registered Dec 15 2026 before any data (research/contest/gemini/PREREGISTRATION_2026-12-15.md); the entry word for word in research/contest/gemini/. Real OANDA bid/ask; R after the spread (and financing on S2's overnight holds, 5% a year). 2× costs = one more spread.

## S1 NA-MOM (NDQ noise-band momentum)

Verdict: **PASS**

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 685 | 41% | +0.108 (+0.023 to +0.197) | +0.097 | +0.162 / +0.050 |
| control 1 (random side, same entries) | 685 | | +0.024 | | |
| control 2 (long every day at 10:00) | 1443 | | +0.031 | | |

- strategy − control 1 (random side, same entries): +0.084 (95% range +0.025 to +0.146)
- strategy − control 2 (long every day at 10:00): +0.078 (95% range -0.027 to +0.185)

Information (never decides):

- by year: 2021 +0.221 (108), 2022 +0.170 (136), 2023 +0.035 (126), 2024 +0.191 (127), 2025 +0.071 (103), 2026 -0.104 (85)
- by side: long +0.146 (346), short +0.070 (339)
- exits: band 340, time 182, stop 163
- stops one more spread worse: +0.106
- 1,000 random-side shuffles at least as good: p = 0.003
- by entry half-hour: 10:00 +0.096 (302), 10:30 +0.147 (125), 11:00 +0.269 (72), 11:30 +0.144 (50), 12:00 -0.215 (29), 12:30 +0.138 (13), 13:00 +0.030 (20), 13:30 -0.118 (24), 14:00 +0.053 (20), 14:30 +0.189 (16), 15:00 +0.191 (14)

## S2 TSMOM-D (daily trend, 6 markets)

Verdict: **no** (95% range above 0, both halves > 0, beats control 2 (long on the same dates))

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 278 | 32% | +0.017 (-0.172 to +0.211) | +0.002 | -0.055 / +0.098 |
| control 1 (random dates and sides) | 55600 | | -0.087 | | |
| control 2 (long on the same dates) | 278 | | +0.128 | | |

- strategy − control 1 (random dates and sides): +0.104 (95% range -0.072 to +0.299)
- strategy − control 2 (long on the same dates): -0.110 (95% range -0.237 to +0.019)

Information (never decides):

- by year: 2021 -0.246 (50), 2022 +0.219 (50), 2023 -0.124 (50), 2024 -0.052 (47), 2025 +0.262 (47), 2026 +0.073 (34)
- by side: long +0.299 (167), short -0.406 (111)
- exits: channel 141, stop 96, 40 bars 41
- stops one more spread worse: +0.011
- 95% range with 20-day blocks: -0.163 to +0.192
- 2× spread and 2× financing: -0.120; financing by year and side (approximate): +0.086; average days held 26.0

| market | trades | win | avg R | random dates and sides |
|---|---|---|---|---|
| XAUUSD | 45 | 36% | +0.254 | -0.030 |
| NDQ | 50 | 36% | +0.036 | -0.104 |
| US2000 | 51 | 25% | -0.385 | -0.154 |
| JP225 | 48 | 23% | -0.082 | -0.109 |
| USDJPY | 44 | 34% | +0.141 | -0.062 |
| WTICO_USD | 40 | 40% | +0.225 | -0.046 |

## S3 R2K-NDQ-FADE (US2000 opening fade)

Verdict: **no** (95% range above 0, positive at 2× spread, both halves > 0)

| | trades | win | avg R (95% range) | 2× spread | halves (split 2023-11-17) |
|---|---|---|---|---|---|
| strategy | 473 | 48% | +0.007 (-0.049 to +0.061) | -0.001 | -0.016 / +0.030 |
| control 1 (short every day) | 1478 | | -0.001 | | |
| control 2 (inverse filter) | 987 | | -0.003 | | |

- strategy − control 1 (short every day): +0.008 (95% range -0.033 to +0.049)
- strategy − control 2 (inverse filter): +0.010 (95% range -0.051 to +0.073)

Information (never decides):

- by year: 2021 -0.079 (97), 2022 +0.059 (78), 2023 -0.024 (73), 2024 +0.042 (92), 2025 +0.030 (82), 2026 +0.034 (51)
- by side: short +0.007 (473)
- exits: time 443, stop 30
- stops one more spread worse: +0.006
- days with every check in place: 1478; stopped out: 6%

## Data

- NDQ 1-minute: 2021-01-03 → 2026-09-30, 1467 warm sessions
- US2000 1-minute: 2020-11-01 → 2026-10-02
- XAUUSD daily: 2015-01-01 → 2026-12-01
- NDQ daily: 2015-01-01 → 2026-12-01
- US2000 daily: 2015-01-01 → 2026-12-01
- JP225 daily: 2015-01-01 → 2026-12-01
- USDJPY daily: 2015-01-01 → 2026-12-01
- WTICO_USD daily: 2015-01-01 → 2026-12-01

**Passed 2021–2026: s1 → run once on 2016–2020: ./fx.sh gemcontest vault**
