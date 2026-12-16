# IBS dip + 200-day trend filter, 2006–2015 (unseen)

Registered Dec 14 2026 before the export (research/ibs_swing/PREREGISTRATION_2026-12-14_trend_2006.md). Buy an index day closing in its bottom 20% while above its 200-day average; out on a close in the upper half or after 2 days; stop 2.5 × ATR(20). Real OANDA daily bid/ask, financing 5%/yr. Data: JP225, NDQ, US2000, US30, US500, XAUUSD.

| | trades | win | avg R (95% range) | 2× costs | halves (split 2011) | control: every day above the 200-day | vs control (95%) | vs the plain rule (95%) |
|---|---|---|---|---|---|---|---|---|
| **filtered dip** **no** (95% range above 0, beats the plain IBS dip rule) | 1155 | 62% | +0.022 (-0.013 to +0.055) | +0.006 | +0.047 / +0.004 | -0.000 (3933) | +0.022 (-0.005 to +0.050) | -0.008 (-0.029 to +0.013) |

Exits: {'ibs': 942, '2 bars': 184, 'stop': 28, 'stop (gap)': 1} · avg 1.9 days held · financing 0%: +0.030, 10%: +0.013

## Information (never a pass)

| | trades | win | avg R (95% range) |
|---|---|---|---|
| plain dip rule, 2006–2015 | 1953 | 62% | +0.030 (+0.003 to +0.057) |
| gold momentum, 2006–2015 | 437 | 40% | -0.002 (-0.029 to +0.026) |
| gold momentum + 200-day filter, 2006–2015 | 287 | 41% | +0.007 (-0.031 to +0.046) |
| filtered dip rule, 2016–2020 (author's design years) | 626 | 62% | +0.017 (-0.026 to +0.059) |
| filtered dip rule, 2021 → Sep 2026 (seen; suggested the filter) | 812 | 63% | +0.042 (+0.003 to +0.083) |

## Each index, 2006–2015

| market | data from | filtered: trades, avg R | plain: trades, avg R |
|---|---|---|---|
| NDQ | 2004-01-01 | 246, +0.010 | 372, +0.026 |
| US30 | 2004-01-01 | 236, +0.042 | 386, +0.046 |
| US2000 | 2004-01-01 | 249, +0.013 | 441, +0.033 |
| US500 | 2004-01-01 | 249, +0.037 | 401, +0.045 |
| JP225 | 2004-01-01 | 175, +0.001 | 353, -0.003 |

**Not passed → the IBS swing stays closed.**
