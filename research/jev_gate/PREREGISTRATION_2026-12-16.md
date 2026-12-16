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
