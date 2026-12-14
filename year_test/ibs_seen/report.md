# Daily IBS swing (seen, entries 2021-01-01 → 2026-10-01)

Registered Dec 14 2026 before any data (research/ibs_swing/PREREGISTRATION_2026-12-14.md). Real OANDA daily bid/ask: entry at the next open's ask, exits at an open's bid, stop on the day's bid low; financing 5%/yr per day held. R after spread and financing. Control: the same trade entered every day.

| family | markets | verdict | trades | win | avg R (95% range) | 2× costs | halves | long-every-day control | vs control (95% range) |
|---|---|---|---|---|---|---|---|---|---|
| dip | NDQ, US30, US2000, US500, JP225 | **no** (95% range above 0, both halves > 0) | 1136 | 61% | +0.035 (-0.002 to +0.074) | +0.021 | -0.015 / +0.092 | +0.010 (3095) | +0.025 (-0.003 to +0.052) |
| momentum | XAUUSD | **no** (95% range above 0, both halves > 0) | 262 | 48% | +0.027 (-0.019 to +0.071) | +0.008 | -0.022 / +0.072 | -0.007 (585) | +0.034 (-0.001 to +0.070) |

Financing (information): dip +0.042 at 0%, +0.028 at 10%; momentum +0.036 at 0%, +0.019 at 10%

Exits: dip {'ibs': 903, '2 bars': 194, 'stop': 39} (avg 2.0 days held); momentum {'ibs': 192, '2 bars': 69, 'stop': 1} (avg 2.2 days held)

## Each market (information)

| market | trades | win | avg R | its control |
|---|---|---|---|---|
| dip:NDQ | 228 | 61% | +0.060 | +0.031 |
| dip:US30 | 225 | 62% | +0.030 | +0.008 |
| dip:US2000 | 237 | 62% | +0.034 | +0.006 |
| dip:US500 | 215 | 66% | +0.061 | +0.029 |
| dip:JP225 | 231 | 54% | -0.007 | -0.023 |
| momentum:XAUUSD | 262 | 48% | +0.027 | -0.007 |

## Each rule on the other markets (information)

- dip rule on momentum markets: 214 trades, avg -0.025R
- momentum rule on dip markets: 1516 trades, avg -0.002R

**No family passed → the IBS swing is closed.**
