# stoic_sbs_v2 (NDQ, code 4d1540e59dbf, engine 38440164bbc2, run 20261221-121604-b8f8) on seen

Trades 70, win 36%, avg -0.014R (95% -0.393 … +0.260), 2× costs -0.133R, halves +0.207 / -0.170 (29 / 41 trades, split 2023-11-17), exact coin flip -0.028R, max drawdown 13.8R

Coin-flip edge (real − its coin twin, per trade) +0.014R (95% -0.309 … +0.251).

Random timing (same side, same time of day, random other days, same stop % and exits): -0.116R. Timing edge (real − random) +0.102R (95% -0.316 … +0.389); twins found for 100% of trades (twins obey the rule's entry window, news blackout, spread cap and Friday flat).

| gate | |
|---|---|
| ≥ 100 trades | no |
| avg R > 0 | no |
| 95% range above 0 | no |
| positive at 2× costs | no |
| positive in both halves | no |
| beats the coin flip (95% above 0) | no |
| beats random timing (95% above 0) | no |
| PASS | no |
| beats its variants | no |

Funnel: signals 128 → not busy 126 → filled 126 → in window 70 → no news 70 → under daily cap 70 → risk ok 70 → taken 70

| year | trades | avg R |
|---|---|---|
| 2021 | 11 | +0.527 |
| 2022 | 8 | -0.624 |
| 2023 | 11 | +0.451 |
| 2024 | 14 | +0.360 |
| 2025 | 18 | -0.655 |
| 2026 | 8 | +0.004 |

| exit | trades | avg R |
|---|---|---|
| flat | 4 | +0.242 |
| max_hold | 9 | +0.258 |
| stop | 38 | -1.023 |
| target | 19 | +1.823 |

Variant old_definition: 24 trades, avg +0.126R
Engine 38440164bbc2 (fill-minute targets, open-first ordering, market slippage 10% of spread; 2× costs = every half-spread and slippage plus the financing charged again; halves split at the period's calendar midpoint).
Look-ahead audit: 20 cuts, 10 signals in the day before each cut compared both ways (missing, changed, or signalled on cut data but skipped by the full run), 0 failed.
