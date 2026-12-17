# Stoic SBS to its stated definition (stoic_sbs_v2) — pre-registration (Dec 17 2026, before any run)

Sam, Dec 17 2026, after GPT's Stoic SBS audit: rewrite SBS to the Stoic definition as a new idea with its own test.

## Why

GPT's audit, checked against the code: the bot's `stoic_sbs` only sees a setup while its five pivots are the latest
five, so the bounce's own swing replaces them (median life 5 candles); about half of its "second taps" are the p4 low
itself, before p4 is confirmed; its trigger is the high made after the second tap, not a lower-timeframe break; and
some targets are already passed at entry. The current detector lost −0.07R a trade on 2021–2026 (trade atlas, 5,982
trades, 95% −0.10 to −0.04). The rewrite comes from reading the code against the description, not from those results.

## The rule (`btplugins/stoic_sbs_v2.py`, fixed now)

Long (shorts mirror). 15-minute mid candles, swings = 2-left / 2-right fractals known 2 candles later, alternating
(two highs in a row keep the higher, two lows the lower).

- **Sequence:** p0 low → p1 high → p2 higher low (first tap) → p3 higher high → p4 low below p2, above p0 (the first
  tap's liquidity is taken). **Armed** at the close of the candle that confirms p4, levels frozen.
- **On 3-minute candles after arming:**
  - **bounce**: a high reaches p4 + 0.5 ATR(15m);
  - **second tap**: after the bounce, a low within 0.35 ATR(15m) of p4 (a lower low inside that band moves it);
  - **entry**: the first 3m close above the last 3m swing high made before the second-tap low (never above the
    bounce high), at the next minute's price.
- **Stop:** second-tap low − 0.1 ATR(15m); at least 0.5 ATR of the 3m candles; at most 10% of price.
- **Target:** p3, full exit; no trade if p3 is less than 1R away at the decision.
- **Dropped:** 6 hours (24 setup candles) after arming, a close below p0, a low more than 0.35 ATR(15m) below p4, a
  high reaching p3 before the entry, or a newer armed sequence on the same side.
- **The bot's live rules:** fills 02:00–05:00, 08:30–11:30, 13:30–15:30, 20:00–23:59 NY; never against the 1H/4H/daily
  bias (side × score ≥ 0.25); no fills ±15 min around FOMC/CPI/NFP/PPI; out after 4 hours or at 15:50 NY; one trade at
  a time.

## The test

The bt engine's standard run (`./fx.sh bt btplugins/stoic_sbs_v2.py seen <SYMBOL>`): real OANDA bid/ask 1-minute
fills with stop slippage, spread, financing, CAD conversion, the look-ahead audit, and its pass gates: ≥ 100 trades,
95% range of avg R above 0 (5-day blocks), above 0 at 2× costs, both halves positive, beats the exact coin flip, and
**beats its control `old_definition`** (the bot's current stoic_sbs with the same filters, stop rules, target and
exits).

- **Primary:** 15-minute setups, default parameters above, on **XAUUSD, NDQ and US30, each judged on its own**,
  2021 → Sep 2026.
- **Vault:** an instrument that passes gets its 2016–2020 run once (the engine's ledger allows it only for the
  identical code and parameters, once per family per instrument). Only a vault pass leads to a paper book.
- Three instruments are three chances, so one passing by luck is more likely than for one; the vault run is the guard.
- Nothing is re-tuned after a run. A different setup timeframe or parameter is a new registration.

## Expected trade counts (synthetic random-walk gold only, no market data read)

About 8–15 signals per 400 days after the bias filter, against 3 for the old detector. On real data that may land
near or below the 100-trade gate per instrument over 2021–2026. If it does, the verdict is "too rare to judge", not a
pass.
