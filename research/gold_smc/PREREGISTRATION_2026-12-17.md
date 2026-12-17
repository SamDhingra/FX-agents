# Gold overnight breakout × SMC zones and liquidity — pre-registration (Dec 17 2026, before any run)

_Design fixes made the same day after dry runs on synthetic random-walk prices only (no gold data read). H1: with
any alive 15m/1h/4h zone within 0.5R, ~90% of synthetic days were blocked, so the rule would mostly skip the book;
fresh 1 h / 4 h zones within 0.25R block about half (the same with 0.5R: ~67%; 4 h only: ~45%). Both reversals take
the first qualifying close whose stop is ≥ 0.2% away (the plain control otherwise lost most trades to the
minimum-stop rule)._

Sam, Dec 17 2026: "Other indicators need to be checked as well for reversal or for exit or entry in gold breakout:
sell-side liquidity, buy-side liquidity, FVG (5 min, 15 min, 1 h or 4 h), order block, breaker block, supply zone,
demand zone, DTFX zone."

One family, three roles, one primary each. Everything below is fixed before any data is read. Code:
`fxagents/gold_smc.py` (`./fx.sh goldsmc [seen|vault]`).

## The book being tested

The gold_breakout book exactly as `fxagents/gold_trail.py` replays it: 00:00–07:00 GMT+3 range, stop orders at the
range, 1% stop, flat 20:00 GMT+3, real OANDA bid/ask 1-minute prices. On 2021–Sep 2026 that is 1,461 days at
+0.055R (already published; this test does not change the entries of the book, only asks the questions below).

## Data

- **Seen:** holdout_m1 + dev_m1, 2021-01-01 → 2026-10-01. Zones and levels build from the first minute; trades are
  judged from **2021-02-01** (a month of warm-up for the 4-hour zones).
- **Vault:** old_m1, 2016-01-01 → 2021-01-01 (trades from 2016-02-01), opened **once**, only for a primary that
  passes on seen, judged on that primary alone. Note: gold 2016–2020 has been used once before for a different gold
  breakout question (gold_add05); it has never been used for zones or liquidity.

## Building blocks (all causal: a zone or level exists only from the close of the candle that confirms it)

Candles are mid prices on 5 min, 15 min, 1 h and 4 h, labelled by their END. ATR = Wilder 14 of that timeframe.
Swings: a 2-left / 2-right fractal, known at the close of the second candle after it.
Each zone has a side (+1 supports longs = demand-type, −1 resists longs = supply-type), a low and a high edge.

| zone | +1 (bullish) | −1 (bearish, mirror) |
|---|---|---|
| FVG | candles i−1, i, i+1 with low[i+1] > high[i−1]; gap ≥ 0.1 ATR; zone = high[i−1] … low[i+1]; known at close of i+1 | |
| order block | a close above the latest unbroken swing high (BOS) whose leg (from the swing low before it) is ≥ 2 ATR; the last down candle in that leg; zone = its low … high; known at the BOS close | |
| breaker | a bullish order block that dies (a close below its low) becomes a −1 breaker with the same box, known at that close; mirror for bearish blocks | |
| supply / demand | 1–3 base candles with body ≤ 0.5 × range, then a departure candle with body ≥ 1.5 ATR away from the base; zone = the base's low … high; known at the departure close | |
| DTFX | the same BOS leg as the order block (swing low → highest high up to the BOS close); zone = its 50%–79% retracement; known at the BOS close | |

A zone **dies** at the first close beyond its far edge (below the low for +1, above the high for −1) or when it
reaches its maximum age: 1 day (5 min), 3 days (15 min), 10 days (1 h), 30 days (4 h). Breakers are born from
dying order blocks and follow the same rule.

**Liquidity:** buy-side liquidity (BSL) = untaken highs, sell-side (SSL) = untaken lows, from
`fxagents/liquidity.level_map` with weight ≥ 2 (4-hour, daily and weekly swings, prior day and prior week high/low),
known only from their confirming candle, and only if known within the last 60 days (the Oct 23 lesson). A level is
taken the first minute the mid trades through it.

"Opposing" for a long = side −1 zones and BSL above; for a short = side +1 zones and SSL below.
R = the trade's own 1% stop distance.

## H1 — entry: skip the breakout when it runs straight into an opposing zone (primary)

**Blocked** = at the fill, a **fresh** opposing zone on **1 h or 4 h** (any of the five kinds) whose near edge is
within **0.25R** ahead of the entry, or that contains the entry. Fresh = no later candle of its own timeframe has
traded back into it yet (unmitigated). Blocked days are skipped.

Measure: per day d = −R on blocked days, 0 otherwise (the paired change against the book).
Gates (all): ≥ 100 blocked days; 95% range of mean d above 0 (5-day block bootstrap of NY trading days, as in every
gold test); both halves (split at the middle day) above 0; better than skipping the same number of random days
(p < 0.05, 2,000 draws). Skipping saves costs, so the 2× costs gate is met when the above is.

Information only (never promoted without their own registration): the same with fresh 15 min zones added; each kind ×
timeframe on its own (5 min included); "fuel" = keep only when an untaken BSL (long) / SSL (short) lies within 3R ahead; "already swept" = between
07:00 GMT+3 and the fill, price took a liquidity level on the other side (SSL for a long, BSL for a short) — skip
those, or keep only those (both shown).

## H2 — exit: leave when price is rejected from an opposing higher-timeframe zone (primary)

After the fill, the first time price trades into an alive opposing **1 h or 4 h** zone (any kind) and a 5-minute
candle then closes back out of it on the losing side (long: close below the zone's low; short: above its high),
the trade closes at the next minute's open (bid for a long, ask for a short). If the stop or 20:00 comes first,
nothing changes.

Measure: per day d = R_new − R_book. Gates: ≥ 100 days changed; 95% range of mean d above 0; both halves above 0;
above 0 with one extra spread on each changed day.

Information only: the same with 15 min zones; "liquidity exit" = a long takes a BSL level and a 5-minute candle then
closes back below it (mirror for shorts).

## H3 — reversal: when the breakout fails after hitting opposing liquidity or a zone, stop and reverse (primary)

After the fill, once price has taken an opposing liquidity level (BSL for a long, SSL for a short) **or** traded into
an alive opposing 1 h / 4 h zone, the first 5-minute candle that closes back inside the overnight range (long: below
the range high; short: above the range low) with a reversal stop at least 0.2% of price away closes the breakout at
the next minute's open and opens the opposite trade at the same moment. Its stop: the extreme since the fill +
0.1 × ATR(15 min); flat at 20:00 GMT+3; no target; one reversal a day.

Measure: the reversal trades on their own (R on their own stop). Gates: ≥ 100 reversals; 95% range of the mean
above 0; above 0 at 2× costs; both halves above 0; better than the **plain reversal** (the same, without the
liquidity/zone condition: the first qualifying 5-minute close back inside the range).

Information only: the whole day (breakout closed early + reversal, in the breakout's R) against the book.

## Afterwards

- A primary that passes seen → `./fx.sh goldsmc vault`, that primary alone, once. Confirmed there → a paper book
  with the change, 60+ trading days, before anything touches the live account.
- A primary that fails is closed for this book. Nothing is re-tuned on the same data; the information rows can only
  seed a new, separately registered question with fresh data.
- Three primaries are tested, so one passing by luck on seen is more likely than for a single idea; that is what the
  single vault run is for.

## Outcome on seen (Dec 17 2026) — all three closed; the vault stays untouched

Book: 1,443 days, +0.055R.
- **H1 (skip near a fresh opposing 1h/4h zone): no.** 637 days skipped; they averaged +0.036R vs +0.070R kept, so
  skipping them loses −0.016R per day (95% −0.042 to +0.005), no better than random skips (p 0.19). Adding 15m zones
  is clearly worse (−0.029, −0.061 to −0.002).
- **H2 (exit on a rejection from an opposing 1h/4h zone): no.** Changes 1,322 days and costs −0.056R per day
  (−0.092 to −0.024), worse in both halves; with 15m zones −0.064; the liquidity-sweep exit −0.022.
- **H3 (stop and reverse after liquidity / a zone): no.** 1,225 reversals, 27% win, −0.176R each (−0.269 to −0.096),
  worse than the plain reversal (−0.143); the whole day −0.112R vs the book.
- "Already swept the other side before the fill" never happens by construction: price leaving the range on the
  other side first would have filled the other breakout.
