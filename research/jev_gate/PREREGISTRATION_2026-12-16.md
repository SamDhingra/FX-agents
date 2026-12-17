# Jev as a filter on the gold breakout: pre-registration (Dec 16 2026, before any data is read)

## Why

Gemini's Jev report (Dec 16) proposed letting Jev skip or halve rule-book trades ("meta-labelling"). Our evidence so
far says Jev adds nothing: its next-hour candle forecasts lost to a base rate (research/jev_replay, 7,509 decisions),
and its grades on 23 real hourly-pick trades had no useful link to results (jev_check). So Jev stays advisory. This
fixes, now, the single test that could change that for the gold breakout.

The gold breakout already asks Jev one question on every fill ("will this breakout follow through rather than fall
back into the range?") and logs the answer; its docstring fixed a first gate (Nov 9 2026). This adds the control that
gate was missing: Jev only sees facts we give it, so it must beat a plain rule built on the same facts.

## Data

- The `gold_breakout` **paper book's** journal (the frozen record; the account's journal is shown as information).
- Only trades whose entry event records `jev_source = jev` and `jev_model = jev-1.14.0` (the version pinned in
  config.yaml on Dec 16 2026). Heuristic fallbacks and other model versions are left out.
- Trades opened from Dec 17 2026 (the first day the entry event records the model and the bias alignment).
- The check runs once, when there are **at least 100** such closed trades: `./fx.sh jevgate`. Before that it only
  prints the count.

## Rules compared (on the same trades, nothing re-run)

- **All:** every trade (the book as it trades).
- **Jev filter:** keep a trade only when Jev's follow-through probability is ≥ 0.5.
- **Plain rule (control):** keep a trade only when the higher-timeframe bias shown to Jev agrees with the trade's side
  (`htf_aligned = +1`). This is the strongest single fact Jev is given, and it's what the heuristic fallback uses.

## Gates (all must hold)

1. at least 100 qualifying trades, and the Jev filter keeps at least 30 and skips at least 30;
2. trades Jev rated ≥ 0.5 beat trades it rated below 0.5: mean R difference with a 95% range above 0 (5-day blocks);
3. the Jev filter beats keeping everything: per trade, d = R × (kept − 1) summed by day; mean above 0 with a 95%
   range above 0 (a skip only helps if the skipped trades lost);
4. the Jev filter beats the plain rule: per trade, d = R × (kept by Jev − kept by the rule); mean above 0;
5. both halves (split at the middle trade's date) positive on gate 3.

## If it passes

The Jev filter may only **halve** a trade's size (never skip, never increase), and only on a new paper book with its
own forward record of at least 60 trading days. The account is unchanged until that record also holds. If it fails,
Jev stays advisory on this book and the question is closed.

## Amendment, Dec 17 2026 (before any forward trade's result was read)

Prompted by Gemini's review of this spec. Nothing in the forward record has been looked at; these changes only add
controls and reports.

1. **Second control: a frozen same-facts scorecard.** The bias rule is not the only fact Jev sees (it also gets the
   range, the time, the position against yesterday's high/low and 40 15-minute candles), so beating it alone would not
   show that Jev's judgment adds anything. `fxagents/jev_scorecard.py` builds price-only versions of those facts
   (range height ÷ daily ATR20, hours since 07:00 GMT+3, 15-minute momentum over 8 candles ÷ ATR14, entry beyond
   yesterday's high/low ÷ ATR, yesterday's close vs its 20-day average ÷ ATR; all signed to the trade, all from prices
   before the fill) and fits ONE ridge regression on the gold breakout's own trades 2021-01-01 → 2026-12-17:
   clipped R (−1.5 to 3), standardized features, alpha = number of trades, free intercept. It keeps a trade when its
   predicted R is above 0. **Keep-rate check:** if that rule keeps less than 30% or more than 80% of the history in
   either 2021–2023 or 2024–2026, the control is instead the single best fact: the feature and direction whose
   median split keeps the trades with the highest mean R on the same history, threshold frozen at that median. The fit
   runs once (`./fx.sh jevgate fit`) and its output is committed as `research/jev_gate/scorecard.json`. Weights,
   threshold and choice are never changed after that. A forward trade with a missing feature counts as kept by it.
   Forward features come from a 1-minute export covering the trades (`jev_fwd`), using the same code.
2. **Gates, replacing gate 4 and adding gate 6:**
   - 4. the Jev filter beats the plain rule AND the scorecard: per trade, d = R × (kept by Jev − kept by the
     control); mean above 0 for each control;
   - 6. both halves (split as in gate 5) positive on gate 4, for each control.
3. **Information only, not gates:** rank correlation of Jev's number with R, and the Brier skill score of Jev's
   number as a win forecast against the forward win rate. They separate "ranks trades but 0.5 is the wrong cut" from
   "no signal". The 0.5 cut and the ≥ 30 kept / ≥ 30 skipped requirement are unchanged.
4. **Not changed:** the question Jev is asked (the trade is held to 17:00 UTC or the 1% stop and Jev is told so;
   R is scored either way), the 100-trade count, the data and the start date.
5. **Power, stated plainly:** with 100 trades only a difference of about +0.4R per trade can clear gate 2. A fail
   means "no large edge", not "no edge". A separate, separately registered historical run on ~1,000 past fills
   (dates removed, the instrument unnamed, all levels as % or ATR from the overnight range) may inform the decision
   but never replaces this one.
6. **If it passes,** the follow-up halving book also records the spread paid at each half-close, so a wider spread at
   the breakout shows in its record (gate 3's halving = 0.5 × skipping equivalence holds before that cost).

### Scorecard fit result (Dec 17 2026, frozen)

`./fx.sh jevgate fit` on 1,461 gold breakout trades (2021 → 2026, avg +0.055R). Every ridge weight came out tiny
(largest +0.025R per sd, range height), so the ridge rule predicted R > 0 for every trade and kept 100% in both
stretches. As registered, the control is therefore **the best single fact: keep when 15-minute momentum in the
trade's direction ≥ 1.238 × ATR14** (the median), which keeps 49% of 2021–23 and 52% of 2024–26. Frozen in
`research/jev_gate/scorecard.json`; the threshold is the published report's 4-figure value.
