# IBS dip with a 200-day trend filter, on 2006–2015: pre-registration (Dec 14 2026, before that data is exported)

## Why this exists

The plain IBS swing failed on 2021 → Sep 2026: the index dip family averaged +0.035R (95% −0.002 to +0.074) and was
negative in its first half. Sam asked whether it can be improved. Any change chosen by looking at 2021–2026 and judged
on the same years would pass almost by construction, so the improvement is judged on data nobody here has seen:
**2006–2015**. That period is also outside the contest author's 2012–2020 design years for 2006–2011, and it includes
the 2008 crash.

**One variant, fixed now:** buy the dip only while the index is above its 200-day average. That filter was published
alongside IBS and RSI(2) index mean reversion well before this project. Honesty note: our 2021–2023 losses (the 2022
bear market) point the same way, so the idea is not independent of what we saw. That's why the decision rests only on
data we haven't seen.

## The rule (everything else exactly as the registered IBS dip rule)

- IBS = (close − low) ÷ (high − low) of the daily candle (17:00 NY), on bid prices.
- **Enter** when IBS < 0.20 **and the signal day's close is above the simple average of the last 200 daily closes**
  (that day included).
- **Exit** on a close with IBS > 0.50, or after 2 daily bars.
- **Stop:** the signal close − 2.5 × ATR(20).
- **Always:** long only, one trade at a time per market, decided at the close, filled at the next open's ask. Exits
  fill at an open's bid; the stop is hit on a day's bid low (at the open on a gap). Financing 5% a year per calendar
  day held.
- **Markets:** NDQ, US30, US2000, US500, JP225, whichever have daily bid/ask data with 200 days of history before the
  trade. They are pooled, and the bootstrap draws whole blocks of days.

## Control

The same trade entered on **every day the index is above its 200-day average**. That's the fair control: otherwise the
filter could look good just by keeping us long in rising markets.

## Gates on 2006-01-01 → 2015-12-31 (split 2011-01-01; all must hold)

- at least 100 trades;
- the mean R is above 0, with its 95% range above 0 (5-trading-day blocks);
- the mean R is above 0 at 2× costs;
- both halves are above 0;
- it beats its control (the mean R difference is above 0);
- **it beats the unfiltered IBS dip rule on the same years** (the mean R difference is above 0). Otherwise the filter
  isn't an improvement.

## Information (never a pass)

- the unfiltered dip rule on 2006–2015;
- gold momentum, plain and with the same filter, on 2006–2015;
- the filtered dip rule on 2016–2020 (the author's design years) and on 2021 → Sep 2026 (seen, the years that
  suggested it);
- each market on its own.

## What follows

- **Pass:** the filtered dip rule starts as a paper book in the demo app, rules frozen. Its forward record is the
  second hurdle.
- **Fail:** the IBS swing stays closed. No other filter, length or threshold is tried on these years.

## Data

OANDA daily bid/ask, exported as `ibs_old_d` from 2004-01-01 to 2016-01-01. OANDA's history for some index CFDs may
start later; the report shows each market's first date. The run is `./fx.sh ibsold`, which writes
`data/year_test/ibs_old/report.md`.
