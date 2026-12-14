# Gold overnight breakout: EMA exit (seen, 2021-01-01 → 2026-10-01)

Registered Dec 14 2026 before running (research/gold_ema/PREREGISTRATION_2026-12-14.md). Same entries as the gold_breakout book (00–07 GMT+3 range, 1% stop, flat 20:00 GMT+3, real OANDA bid/ask). Once armed, the trade exits at the next minute's open after a completed mid candle closes beyond the line against it; the stop never moves. Paired per trade against the book as it trades today.

The book today: 1461 trades, 50% win, avg +0.055R, net 29,999 pips.

| rule | verdict | trades changed | win | avg R | change vs today (95% range) | halves | vs control (95% range) | trend resumed after the exit | net pips |
|---|---|---|---|---|---|---|---|---|---|
| EMA 9, 15m, armed +0.5R (primary) | **no** (95% range above 0, both halves > 0, beats the control) | 542 | 55% | +0.030 | -0.025 (-0.045 to -0.004) | -0.018 / -0.033 | -0.007 (-0.020 to +0.006) | 37% | 17,653 |
| EMA 11, 15m | info | 518 | 55% | +0.030 | -0.025 (-0.045 to -0.005) | -0.019 / -0.032 | -0.007 (-0.022 to +0.007) | 36% | 17,960 |
| EMA 9, 5m | info | 663 | 57% | +0.035 | -0.020 (-0.043 to +0.004) | -0.018 / -0.022 | -0.002 (-0.008 to +0.006) | 57% | 19,825 |
| EMA 11, 5m | info | 659 | 57% | +0.041 | -0.014 (-0.036 to +0.010) | -0.015 / -0.014 | +0.004 (-0.005 to +0.013) | 53% | 22,924 |
| EMA 9, 15m, armed +1R | info | 190 | 51% | +0.047 | -0.007 (-0.021 to +0.006) | +0.008 / -0.023 | +0.011 (-0.009 to +0.031) | 25% | 24,354 |
| EMA 9 × EMA 21 cross, 15m | info | 241 | 50% | +0.051 | -0.004 (-0.015 to +0.007) | -0.002 / -0.006 | +0.014 (-0.008 to +0.035) | 15% | 28,196 |
| control: first pullback candle, 15m | info | 675 | 57% | +0.037 | -0.018 (-0.041 to +0.006) | -0.021 / -0.015 | – | 65% | 20,952 |

**ema9_15m does not pass → the vault is not touched; the EMA exit is closed for this book.**

## Diagnosis: what the EMA 9 exit does to each kind of trade (primary rule)

| group | trades | avg R today | avg R with EMA 9 exit | total R today → with exit |
|---|---|---|---|---|
| give-backs: reached +1R, closed ≤ 0 | 18 | -0.58R | +0.53R | -10.4 → +9.5 |
| runners: closed ≥ 2R | 25 | +2.68R | +1.26R | +66.9 → +31.4 |
| everything else | 1418 | +0.02R | +0.00R | +23.7 → +2.7 |
| all | 1461 | +0.05R | +0.03R | +80.2 → +43.6 |

The EMA 9 exit fired on 542 trades. After 37% of them, price went on past the best level the trade had reached when the exit fired (before the book's own exit): the reversal signal was a pullback.
