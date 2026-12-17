# Gold breakout × SMC zones and liquidity (seen, 2021-01-01 → 2026-10-01)

Registered Dec 17 2026 before running (research/gold_smc/PREREGISTRATION_2026-12-17.md). Same entries as the gold_breakout book; real OANDA bid/ask; paired per day against the book as it trades today.

The book on these days: 1443 days, avg +0.055R, win 50%.

## H1 — skip when a fresh opposing 1h/4h zone sits within 0.25R ahead (primary)

| verdict | skipped | skipped avg R | kept avg R | change per day (95% range) | halves | random p |
|---|---|---|---|---|---|---|
| **no** (95% range above 0, both halves > 0, beats random skips (p < 0.05)) | 637 of 1443 | +0.036 | +0.070 | -0.016 (-0.042 to +0.005) | -0.016 / -0.017 | 0.19 |

Information only — each zone kind × timeframe on its own (skip when it alone blocks):

| zone | 5m | 15m | 1h | 4h |
|---|---|---|---|---|
| fvg | 429: +0.01 vs +0.07 | 359: +0.07 vs +0.05 | 220: +0.03 vs +0.06 | 181: +0.05 vs +0.06 |
| ob | 328: +0.07 vs +0.05 | 227: +0.07 vs +0.05 | 149: -0.02 vs +0.06 | 81: -0.04 vs +0.06 |
| breaker | 102: +0.02 vs +0.06 | 98: +0.05 vs +0.06 | 65: -0.07 vs +0.06 | 43: -0.07 vs +0.06 |
| sd | 89: -0.10 vs +0.07 | 90: +0.01 vs +0.06 | 72: +0.10 vs +0.05 | 25: +0.36 vs +0.05 |
| dtfx | 407: +0.04 vs +0.06 | 348: +0.05 vs +0.06 | 237: +0.04 vs +0.06 | 93: +0.17 vs +0.05 |

(cell = days blocked: their avg R vs the other days' avg R)

- the same with 15m zones too: 890 days skipped, change -0.029 (-0.061 to -0.002), halves -0.026 / -0.033
- fuel: untaken liquidity within 3R ahead: 1351 days, avg +0.060 vs -0.013 otherwise
- already swept the other side before the fill: 0 days, avg — vs +0.055 otherwise

## H2 — exit on a 5-minute rejection from an opposing 1h/4h zone (primary)

| verdict | days changed | avg R | change per day (95% range) | halves | with an extra spread |
|---|---|---|---|---|---|
| **no** (95% range above 0, both halves > 0, > 0 with an extra spread) | 1322 of 1443 | -0.001 | -0.056 (-0.092 to -0.024) | -0.033 / -0.080 | -0.072 |

- information, same with 15m zones: 1406 days changed, change -0.064 (-0.104 to -0.030), halves -0.034 / -0.094
- information, liquidity exit (took a level, closed back): 609 days changed, change -0.022 (-0.046 to +0.001), halves -0.008 / -0.036

## H3 — stop and reverse after opposing liquidity / an HTF zone, on a close back inside the range (primary)

| verdict | reversals | win | avg R | 95% range | 2× costs | halves | plain reversal (n, avg R) |
|---|---|---|---|---|---|---|---|
| **no** (95% range above 0, 2× costs > 0, both halves > 0, beats the plain reversal) | 1225 | 27% | -0.176 | -0.269 to -0.096 | -0.236 | -0.220 / -0.132 | 1287, -0.143 |

- information: the whole day (breakout closed early + reversal) vs the book: -0.112R per day

**No primary passes → the vault is not touched; all three are closed for this book.**
