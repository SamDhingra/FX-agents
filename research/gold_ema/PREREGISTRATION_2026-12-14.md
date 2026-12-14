# EMA exit for the gold overnight breakout: pre-registration (Dec 14, 2026, before any run)

## Why

Sam (Dec 14): the breakout trade often runs well into profit (about 700 pips on one day), then reverses hard, and he
had to close it by hand. Proposal: once in profit, exit when price closes back through a fast EMA (9 or 11). He asked
to look at the EMA at the point where each such trade turned, for all the losing ones.

Looking only at the trades that gave back is the trap. An EMA exit fires on every pullback, including the pullbacks
inside the big trend days that carry this strategy. So the rule is judged on every trade, against the book as it
trades today.

**Prior, written now.** Every exit change on this book has failed on 2021–2026: four trailing stops, break-even, a
3 × ATR chandelier (gold_trail), the ladder and the "back inside the range" exit (gold_ladder), and no-progress exits
(gold_more). They all failed for one reason. The 0.5R trail turned 119 give-backs from −0.44R into +0.23R, but it cut
the 25 trades of 2R or more from +2.68R to +0.94R, and those few days are the strategy's edge. An EMA cross is a
trailing exit by another name. The expected outcome is a fail.

## Cohort

The `gold_breakout` book's entries exactly (`fxagents.gold_trail.entries`):
- the range is 00:00–06:59 GMT+3;
- stop orders at the range from 07:00, one trade a day;
- the stop is 1% of the fill;
- there is no target;
- the trade is flat at 20:00 GMT+3;
- fills and exits use real OANDA bid/ask.

The baseline is `gold_trail.walk(mode="base")`, the book as it trades today.

## The EMA

- Candles are mid candles (bid/ask close average for the close; mid high/low) built from the 1-minute data, 15-minute
  or 5-minute, labelled by their open.
- EMA(n) is the standard exponential average of the closes (span n, no adjustment), run over the whole loaded period.
- A candle's close and EMA are known only when the candle has closed. There is no look-ahead.

## Candidate rule `ema9_15m` (the primary; one rule, nothing tuned)

1. **Armed** once the trade's best price on the exit side (best bid for a long, best ask for a short) has reached
   +0.5R. 1R is the initial stop distance (1% of the entry). Arming takes effect from the next minute.
2. **Trigger:** after arming, the first completed 15-minute candle that closes on or after the end of the arming
   minute and whose close is beyond EMA(9) against the trade. For a long that means close < EMA; for a short, close >
   EMA.
3. **Exit** at the open of the next minute, on the executable side (bid for a long, ask for a short).
4. The 1% stop and the 20:00 close stay in force. Whichever comes first closes the trade. The stop never moves.

## Information variants (never a pass)

| variant | change from the primary |
|---|---|
| `ema11_15m` | EMA(11) |
| `ema9_5m` | 5-minute candles |
| `ema11_5m` | EMA(11) on 5-minute candles |
| `ema9_15m_1r` | armed at +1R instead of +0.5R |
| `x9_21_15m` | EMA(9) closes beyond EMA(21) against the trade (a moving-average cross), armed at +0.5R |

## Control `adverse_15m`

Same arming. It exits at the first completed 15-minute candle whose close is against the trade relative to the
previous candle's close, with no EMA. It shows whether the EMA adds anything over "exit on the first pullback candle".

## Gates (the primary passes only if all hold)

Paired per trade: d = R(rule) − R(baseline).

- at least 100 trades changed;
- the mean d is above 0, with its 95% range above 0 (bootstrap over 5-day blocks of NY trading days, as gold_trail);
- both calendar halves are above 0;
- it beats the control: mean R(primary) − R(control) > 0 (its 95% range is shown).

Spread is paid on exit by both the rule and the baseline, so 2× costs doesn't change d. As in gold_trail, it is not
a gate.

## Diagnosis (information, answers Sam's question directly)

- **Give-backs:** trades whose best reached +1R or more and that closed at 0 or below without the rule. Count, average
  R without and with the primary.
- **Runners:** trades of 2R or more without the rule. Count, average R without and with the primary.
- **Whipsaws:** of the primary's exits, the share after which price went on, before the baseline exit, beyond the
  best price the trade had reached when the EMA exit fired. That is the share where the EMA said "reversal" and the
  trend resumed.

## Stages

| stage | data | split | rule |
|---|---|---|---|
| seen | 2021-01-01 → 2026-09-30 (`holdout_m1` + `dev_m1`) | 2023-11-17 | all gates |
| vault | 2016-01-01 → 2020-12-31 (`old_m1`), once for the exit family on this book | 2018-07-01 | only after a seen pass |

Today's trade, and anything after Sep 30 2026, is in neither stage.

## What follows

- **A failure at either stage** closes the EMA exit for this book. No other EMA length, timeframe or arming level is
  tried on the same data. The information rows are there to see, not to pick from.
- **A pass on seen and on the vault:** the rule starts as a new paper book `gold_breakout_ema` beside the frozen
  `gold_breakout` book, with its own forward record. It goes on the practice account only after that record agrees.

Code: `fxagents/gold_ema.py`; `./fx.sh goldema [seen|vault]` → `data/year_test/gold_ema_<stage>/report.md`.

## Outcome (Dec 14, 2026): fails on 2021–2026; the vault is not touched; the EMA exit is closed for this book

The book today: 1,461 trades, 50% win, +0.055R, 29,999 pips.

| rule | changed | avg R | vs today (95% range) | halves | vs control | trend resumed after exit |
|---|---|---|---|---|---|---|
| EMA 9, 15m, armed +0.5R (primary) | 542 | +0.030 | −0.025 (−0.045 to −0.004) | −0.018 / −0.033 | −0.007 | 37% |
| EMA 11, 15m | 518 | +0.030 | −0.025 | −0.019 / −0.032 | −0.007 | 36% |
| EMA 9, 5m | 663 | +0.035 | −0.020 | −0.018 / −0.022 | −0.002 | 57% |
| EMA 11, 5m | 659 | +0.041 | −0.014 | −0.015 / −0.014 | +0.004 | 53% |
| EMA 9, 15m, armed +1R | 190 | +0.047 | −0.007 | +0.008 / −0.023 | +0.011 | 25% |
| EMA 9 × 21 cross, 15m | 241 | +0.051 | −0.004 | −0.002 / −0.006 | +0.014 | 15% |
| control: first pullback candle | 675 | +0.037 | −0.018 | −0.021 / −0.015 | – | 65% |

Every variant is below the book; none is above it in both halves.

Diagnosis (primary):
- **Give-backs** (reached +1R, closed ≤ 0): only 18 trades in nearly six years. −10.4R became +9.5R.
- **Runners** (≥ 2R): 25 trades. +66.9R became +31.4R.
- **Everything else:** +23.7R became +2.7R.

Total: +80.2R became +43.6R. This is the prior's mechanism again: the exit rescues a few memorable days and pays for
it on the trend days the strategy lives on.
