# Three forex trades by the clock (Claude, contest strategy): pre-registration (Dec 14 2026, before any data)

## Source

Sam's file `claude_forext.py`, an AI-contest strategy, read only. We don't run its code; the rules are reimplemented
in `fxagents/fx_clock_test.py`. Times follow the author's clocks: Tokyo is always UTC+9; London follows UK summer time.

## The three trades, as written

| trade | pair | side | entry → exit (local) | stop | days |
|---|---|---|---|---|---|
| `yen_buy` | USDJPY | buy | 9:30 → 9:55 Tokyo | 0.5% | settlement days |
| `yen_short` | USDJPY | short | 9:55 → 10:30 Tokyo | 0.5% | settlement days |
| `euro_short` | EURUSD | short | 9:00 → 13:00 London | 1% | every weekday |

- **Settlement days:** the 5th, 10th, 15th, 20th, 25th and 30th (Tokyo date). If one falls on a weekend, the Friday
  before.
- **Entry** at the open of the 5-minute bar at the entry time. **Exit** at the open of the first bar at or after the
  exit time.
- **Stop:** measured from the last closed price before the entry.
- **Skipped:** a day where any of the 12 bars in the hour before the entry is missing.

## How we test it

- **Data:** OANDA 5-minute bid/ask candles, exported as `fx_m5`.
  - A buy fills at the ask and exits at the bid. A short fills at the bid and exits at the ask.
  - A stop fills at its price when a bar reaches it (bid low for a buy, ask high for a short), or at the open if a bar
    opens through it.
- **Costs:** OANDA's real spread at those minutes, which is the point of the test. The contest charged a 0.1-pip
  spread plus $3.50 a lot.
- **Financing:** none. Nothing is held across 17:00 NY.
- **Units:** R (the result ÷ the stop distance) and basis points.
- **2× costs:** one more entry spread.
- **Each trade is judged on its own:** three candidates.

**The author's sizing and "safety switch" are not part of the primary test.** The switch takes a trade only while the
sum of its last 140 (or 500) paper results is above zero. The primary question is whether the edge itself survives
OANDA's costs. The switch version is shown as information.

## Controls

- **`yen_buy` / `yen_short`:** the same trade at the same Tokyo times on weekdays that are **not** settlement days.
  The claim is that the settlement days are different.
- **`euro_short`:** the same 4-hour short from 01:00 to 05:00 London on the same weekdays, outside European office
  hours. The claim is about European hours specifically.

## Gates (each trade on its own; it passes only if all hold)

- at least 100 trades;
- the mean R is above 0, with its 95% range above 0 (bootstrap over 5-trading-day blocks);
- the mean R is above 0 at 2× costs;
- both calendar halves are above 0;
- it beats its control (mean R of the trade minus mean R of its control above 0).

## Stages

The author designed this on 2012–2020; the contest's unseen years were 2021 on.

| stage | entries | split | rule |
|---|---|---|---|
| seen | 2021-01-01 → 2026-09-30 | 2023-11-17 | all gates; this decides |
| 2016–2020 | 2016-01-01 → 2020-12-31 | 2018-07-01 | information only: the author's training years |

## Information (never a pass)

- each trade at mid prices, with no costs (the raw edge);
- each trade at the contest's costs;
- the author's safety-switch version;
- how often the stop is hit.

## What follows

- **A trade that fails** is closed. No time, day or stop is tuned on the same data.
- **A trade that passes** starts as a paper book in the demo app. USDJPY and EURUSD would have to be added to the
  instruments for that, watch-only.

Code: `fxagents/fx_clock_test.py`. Run with `./fx.sh fxclock [seen|vault]`, which writes
`data/year_test/fx_clock_<stage>/report.md`.

## Outcome (Dec 14, 2026): `yen_short` passes on 2021–2026; `yen_buy` and `euro_short` fail and are closed

| trade | trades | avg R (95% range) | 2× costs | halves | vs control (95% range) | bps: raw / at OANDA's spread |
|---|---|---|---|---|---|---|
| `yen_buy` | 405 | −0.023 (−0.041 to −0.005) | −0.047 | −0.020 / −0.025 | −0.022 | +0.08 / −1.17 |
| `yen_short` | 405 | +0.026 (+0.003 to +0.049) | +0.001 | +0.030 / +0.022 | +0.040 (+0.017 to +0.065) | +2.55 / +1.31 |
| `euro_short` | 1,490 | +0.005 (−0.005 to +0.014) | −0.009 | +0.015 / −0.005 | +0.018 | +1.86 / +0.51 |

**`yen_short` passes every gate, but narrowly:**
- the 95% range starts at only +0.003;
- at 2× costs it is +0.001;
- it was one of three trades tested at once, so a lucky pass is more likely than for a single candidate.

OANDA's median spread at 9:55 Tokyo is 1.26 bps, about half the raw edge of 2.55 bps.

**The two halves of the gotobi story disagree.** The rise before the 9:55 fix is gone in 2021–2026 (raw +0.08 bps);
the fall after it remains.

As registered, `yen_short` goes to a paper book in the demo app, and its forward record is the second hurdle. The
2016–2020 run is information only (the author's training years).
