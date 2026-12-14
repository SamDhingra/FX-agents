# Forex clock trades (seen, entries 2021-01-01 → 2026-10-01)

Registered Dec 14 2026 before any data (research/fx_clock/PREREGISTRATION_2026-12-14.md). OANDA 5-minute bid/ask: buys fill at the ask, shorts at the bid, exits on the other side; stops from the last close. R = result ÷ stop distance; bps after OANDA's real spread.

| trade | verdict | trades | win | avg R (95% range) | 2× costs | halves | its control | vs control (95% range) |
|---|---|---|---|---|---|---|---|---|
| yen_buy | **no** (95% range above 0, positive at 2× costs, both halves > 0, beats its control) | 405 | 44% | -0.023 (-0.041 to -0.005) | -0.047 | -0.020 / -0.025 | -0.001 (1085) | -0.022 (-0.040 to -0.003) |
| yen_short | **PASS** | 405 | 55% | +0.026 (+0.003 to +0.049) | +0.001 | +0.030 / +0.022 | -0.014 (1085) | +0.040 (+0.017 to +0.065) |
| euro_short | **no** (95% range above 0, positive at 2× costs, both halves > 0) | 1490 | 51% | +0.005 (-0.005 to +0.014) | -0.009 | +0.015 / -0.005 | -0.013 (1487) | +0.018 (+0.006 to +0.029) |

## Where the edge goes (information, basis points per trade)

| trade | raw edge (mid, no costs) | its control, raw | at the contest's costs | at OANDA's real spread | OANDA median spread | stops hit | with the author's safety switch |
|---|---|---|---|---|---|---|---|
| yen_buy | +0.08 | +1.16 | -0.34 | -1.17 | 1.23 | 0 | 91 trades, avg -0.034R |
| yen_short | +2.55 | +0.55 | +2.13 | +1.31 | 1.26 | 0 | 405 trades, avg +0.026R |
| euro_short | +1.86 | +0.14 | +1.46 | +0.51 | 1.38 | 1 | 1446 trades, avg +0.004R |

**yen_short passed on 2021–2026 (the author's unseen years) → a paper book in the demo app.**
