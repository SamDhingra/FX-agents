# stoic_sbs_v2 (XAUUSD, code 4d1540e59dbf, engine 38440164bbc2, run 20261221-121351-f76f) on seen

Trades 41, win 34%, avg -0.120R (95% -0.499 … +0.276), 2× costs -0.282R, halves -0.026 / -0.230 (22 / 19 trades, split 2023-11-17), exact coin flip -0.165R, max drawdown 11.6R

Coin-flip edge (real − its coin twin, per trade) +0.044R (95% -0.256 … +0.362).

Random timing (same side, same time of day, random other days, same stop % and exits): -0.137R. Timing edge (real − random) +0.016R (95% -0.408 … +0.436); twins found for 100% of trades (twins obey the rule's entry window, news blackout, spread cap and Friday flat).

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
| beats its variants | yes |

Funnel: signals 107 → not busy 107 → filled 107 → in window 41 → no news 41 → under daily cap 41 → risk ok 41 → taken 41

| year | trades | avg R |
|---|---|---|
| 2021 | 6 | -0.107 |
| 2022 | 7 | -0.160 |
| 2023 | 10 | +0.015 |
| 2024 | 6 | -0.866 |
| 2025 | 5 | -0.140 |
| 2026 | 7 | +0.368 |

| exit | trades | avg R |
|---|---|---|
| data_gap | 1 | +1.251 |
| flat | 5 | +0.105 |
| max_hold | 6 | +0.249 |
| stop | 22 | -1.032 |
| target | 7 | +2.071 |

Variant old_definition: 19 trades, avg -0.564R
Engine 38440164bbc2 (fill-minute targets, open-first ordering, market slippage 10% of spread; 2× costs = every half-spread and slippage plus the financing charged again; halves split at the period's calendar midpoint).
Look-ahead audit: 20 cuts, 12 signals in the day before each cut compared both ways (missing, changed, or signalled on cut data but skipped by the full run), 0 failed.
