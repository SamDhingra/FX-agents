# Daily IBS swing (Gemini, contest strategy): pre-registration (Dec 14 2026, before any data is read)

## Source

Sam's file `gemini.py`, an AI-contest strategy, read only. We don't run its code; the rules are reimplemented in
`fxagents/ibs_test.py`.

IBS is where the day closed inside its range: (close − low) / (high − low). 0 is a close at the low, 1 at the high.

## The rules, as written by the author

- **Indices, "dip":** buy when a day closes in the bottom 20% of its range (IBS < 0.20). Sell when a later day closes
  in the upper half (IBS > 0.50), or after 2 daily bars.
- **Gold, "momentum":** buy when a day closes in the top 20% (IBS > 0.80). Sell when a later day closes in the lower
  half (IBS < 0.50), or after 2 daily bars.
- **Stop:** the signal day's close − 2.5 × ATR(20), where ATR is the simple mean of the last 20 true ranges.
- **Always:** long only, one trade at a time per market, no target.
- **Timing:** decided at the daily close (17:00 New York) and filled at the next daily open. On a day the trade
  closes, no new trade is opened.
- **Not tested:** the author's sizing (8% risk, up to about 7× the account). Results are in R.

## How we test it

- **Data:** OANDA daily bid/ask candles (17:00 NY alignment), exported as `ibs_d`.
  - Signals use bid prices, as the contest judge did.
  - Entry fills at the next candle's open **ask**, the real reopen spread.
  - The stop is hit when a day's bid low reaches it. It fills at the stop, or at the open if the day opens through it.
  - Exits fill at the next open's **bid**.
- **Financing:** 5% a year of the entry value, charged per calendar day held (a Friday-to-Monday hold counts 3 days).
  The report also shows 0% and 10%.
- **R:** (exit bid − entry ask − financing) ÷ (entry ask − stop).
- **2× costs:** one more entry spread, and double the financing.
- **Instruments:**
  - **Dip family:** NDQ, US30, US2000, US500 and JP225, whichever have data for the period. They are pooled, and the
    bootstrap draws whole blocks of days, so days when all the indices move together are counted together.
  - **Momentum family:** XAUUSD.

## Control (the bull-market trap)

Long-only index trades of 1–2 days made money in 2021–2026 almost whatever the entry day. So each family has a
control: the same entry, stop and exit rules, entered on **every** day. That is the long-every-day baseline.

The rule must beat its control: the mean R of the signal trades minus the mean R of the control trades must be above
0. Its 95% range is shown.

## Gates (each family on its own; a family passes only if all hold)

- at least 100 trades;
- the mean R is above 0, with its 95% range above 0 (bootstrap over 5-trading-day blocks);
- the mean R is above 0 at 2× costs;
- both calendar halves are above 0;
- it beats its control.

Two families are judged at once. A pass by luck is about 1 in 20 per family, and the vault is the second hurdle.

## Stages

| stage | entries | split | rule |
|---|---|---|---|
| seen | 2021-01-01 → 2026-09-30 | 2023-11-17 | all gates |
| vault | 2016-01-01 → 2020-12-31 | 2018-07-01 | only for a family that passed on seen, once |

The ATR and IBS history needs about 25 earlier days, so the export starts in 2015.

## Information (never a pass)

- each instrument on its own;
- the dip rule on gold and the momentum rule on the indices;
- financing at 0% and 10%;
- how many trades exit on IBS, after 2 bars, and on the stop.

## What follows

- **A family that fails** is closed. No threshold, holding time or stop is tuned on the same data.
- **A family that passes seen and vault** starts as a paper book in the demo app, with its own forward record.

Code: `fxagents/ibs_test.py`. Run with `./fx.sh ibstest [seen|vault]`, which writes
`data/year_test/ibs_<stage>/report.md`.
