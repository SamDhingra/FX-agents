# Gold breakout × futures order flow: pre-registration (Dec 31 2026, before any futures data is bought or read)

Sam, Dec 30 2026, passing on a colleague's advice: use CME data to help decisions. The question, asked once: **do gold breakouts
backed by aggressive buying or selling in the futures beat the ones that aren't?** One rule, one threshold, fixed here.

## The book being tested

The gold_breakout book exactly as `fxagents/gold_trail.py` replays it (00:00–07:00 GMT+3 range, stop orders at the range, 1% stop,
flat 20:00 GMT+3, real OANDA bid/ask 1-minute prices). Entries, stops and exits don't change; the rule can only skip a day.
On 2021 → Sep 2026 that is about 1,461 days at +0.055R (already published).

## The futures data

Databento `GLBX.MDP3`, schema `trades`, symbol `GC.v.0` (`stype_in=continuous`: the COMEX gold contract with the most volume). Each trade has a
size and the side that started it (`B` buyer, `A` seller, `N` not given).

- **Bought:** for every book entry, the 60 minutes that end at the START of the minute the entry filled in. The fill minute itself
  and everything after it is never bought, so the rule can't see the breakout it is judging.
- **Order:** the windows are built from OANDA prices (`./fx.sh flowquote`), priced for free, and Sam approves the dollar total before
  anything is downloaded. `flowquote` has no download code.

## The rule (one primary)

`flow = (buyer-started contracts − seller-started contracts) / (both)` over the last **15 minutes** of the window, times the trade's
side. **Skip the day when flow ≤ 0** (the aggressive side was against the breakout, or balanced). Trades with side `N` are left out.

A day with fewer than 50 contracts with a side in those 15 minutes, or no data, is kept as the book trades it, and counted.

## Periods

| stage | entries | decides |
|---|---|---|
| seen | 1 Jan 2021 → 30 Sep 2026 | all gates |
| vault | 1 Jan 2016 → 31 Dec 2020 | bought and run once, only after a seen pass; the change per day must be above 0 |

Gold 2016–2020 was opened once before for a different breakout question (gold_add05), never for futures flow.

## Gates (seen), all must hold

`change` = the book with the rule minus the book without it, per day (a skipped day counts as 0R instead of its result).

1. at least 100 days skipped;
2. the 95% range of the change is above 0 (blocks of 5 trading days);
3. the change is above 0 in both halves (by day count);
4. it beats skipping the same number of random days (p < 0.05, 2,000 draws);
5. **it beats a free version:** the same rule using OANDA's own price, skip when the price change over the same 15 minutes is against the
   trade or zero. If price alone does as well, the futures data isn't worth paying for.

Pass → the vault once → practice as a paper book with live data costs worked out first. Fail → closed: no other window length,
threshold or depth data is tried on these days.

## Information (never decides)

The same rule over 5, 30 and 60 minutes; average R by flow quarter; contracts in the last 15 minutes against the 45 before; by year
and side; days without enough data; share of volume with no side.

## What the price check does

`./fx.sh flowquote` → `data/year_test/gold_flow_quote/report.md`. It lists the windows and asks Databento's free price endpoint for each one,
widened to whole 10 minutes as their documentation advises, so the total should come out slightly above the real bill.
