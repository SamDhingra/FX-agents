# stoic_sbs_v2 (US30, code 4d1540e59dbf, engine 38440164bbc2, run 20261221-121740-85bd) on seen

Trades 64, win 36%, avg -0.206R (95% -0.447 … +0.160), 2× costs -0.306R, halves -0.166 / -0.248 (33 / 31 trades, split 2023-11-17), exact coin flip -0.188R, max drawdown 19.3R

Coin-flip edge (real − its coin twin, per trade) -0.018R (95% -0.181 … +0.315).

Random timing (same side, same time of day, random other days, same stop % and exits): -0.094R. Timing edge (real − random) -0.112R (95% -0.381 … +0.232); twins found for 100% of trades (twins obey the rule's entry window, news blackout, spread cap and Friday flat).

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

Funnel: signals 118 → not busy 117 → filled 117 → in window 64 → no news 64 → under daily cap 64 → risk ok 64 → taken 64

| year | trades | avg R |
|---|---|---|
| 2021 | 12 | +0.161 |
| 2022 | 16 | -0.222 |
| 2023 | 8 | -0.711 |
| 2024 | 15 | -0.226 |
| 2025 | 12 | -0.123 |
| 2026 | 1 | -1.015 |

| exit | trades | avg R |
|---|---|---|
| flat | 4 | +0.465 |
| max_hold | 11 | +0.452 |
| stop | 38 | -1.024 |
| target | 11 | +1.718 |

Variant old_definition: 20 trades, avg -0.095R
Engine 38440164bbc2 (fill-minute targets, open-first ordering, market slippage 10% of spread; 2× costs = every half-spread and slippage plus the financing charged again; halves split at the period's calendar midpoint).
Look-ahead audit: 20 cuts, 11 signals in the day before each cut compared both ways (missing, changed, or signalled on cut data but skipped by the full run), 0 failed.
