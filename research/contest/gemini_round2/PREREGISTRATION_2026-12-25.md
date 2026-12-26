# Gemini's second set, strategies 1 to 3: pre-registration (Dec 25 2026, before any data is read)

The entry is in this folder word for word (`submission.md` and the reference files; sha256 in `README.md`). The rules of
`docs/AI_CONTEST_PROMPT_2026-12-14.md` apply. Where the spec and the reference code differ or say nothing, the reference code
decides; where neither decides, the choice is fixed below. The reference code is read, never run:
`fxagents/contest_gemini2.py` reimplements each rule.

**Attempts so far.** Gemini's first set was three strategies (one passed). These are numbers four to six; strategy 4 will be
number seven, registered on its own once Gemini has revised it. Each is judged on its own, so across seven tries one
passing 2021–2026 by luck is possible; the single 2016–2020 run is the guard. `LBMA-BOND-REV` is also related to
`xau_london_fix_reversion_v1` (Oct 2026: 126 trades, 0.000R, failed): the bond and euro adjustment is what is new, and its
first control tests exactly that.

## The strategies (summary; `submission.md` rules)

| | Market, bars | Entry | Stop (from the last close on the entry side) | Exit |
|---|---|---|---|---|
| **S1 WMR-FIX-REV** | EURUSD, GBPUSD, AUDUSD, USDCAD, 5m; one a day | 16:05 London: fade the pair whose 14:30 → 16:05 move is largest in its own 20-day σ, if ≥ 1.10σ, with ≥ 35% of it after 15:30 in the same direction, and at least 2 of 4 pairs agree on the dollar by ≥ 0.50σ | 1.5 × median 16:05–18:00 range of the last 20 sessions, kept in 0.25%–0.80% | 18:00 London |
| **S2 LBMA-BOND-REV** | XAUUSD traded; US 10Y note and EURUSD read; 1m | 15:05 London: fade gold's 13:45 → 15:05 move after taking out half the note's and half the euro's σ-move, if the rest is ≥ 1.15σ and gold itself ≥ 0.85σ the same way, ≥ 30% of it after 14:35; no trade if the note moved > 2.5σ | 1.4 × median range to the exit, kept in 0.40%–1.20% | 13:30 New York |
| **S3 XETRA-MOC-PAIR** | DE30 and US30 traded; EURUSD read; 5m | 17:35 Berlin: when DE30's 15:30 → 17:35 move beats US30's by ≥ 1.25σ (≥ 30% of the gap after 17:00), sell DE30 and buy US30; the mirror when it lags. No trade if EURUSD moved > 2σ | each leg 2 × its median range to the exit, kept in 0.60%–1.80% | the earlier of 21:50 Berlin and 15:50 New York; a stopped leg leaves the other running |

Activity and spread guards, 20-session look-backs (at least 15) and every number are as in `submission.md`.

## Periods and data

| stage | entries | decides |
|---|---|---|
| seen | 1 Jan 2021 → 30 Sep 2026, halves split 17 Nov 2023 | all gates |
| vault | 1 Jan 2016 → 31 Dec 2020, split 1 Jul 2018 | run once, only for a strategy that passed seen; it must be positive there |

- **5-minute:** `fx_m5` (EURUSD, GBP_USD, AUD_USD, USD_CAD, DE30_EUR).
- **1-minute:** gold and US30 from the sets already in hand (seen: `holdout_m1` + `dev_m1`; vault: `old_m1` + `old_m1_idx`; US30 is grouped
  to 5 minutes as the spec says); US 10Y note and EURUSD from `gem2_m1`.
- Each stage loads its own period plus at most 75 days before it for the look-backs; nothing else is read. A strategy
  whose data is missing or doesn't cover the period (start later than 31 days in, or end more than 10 days early) doesn't
  run and names the export. Each strategy has its own result folder and is judged once.

## Fills and R

- Entries and time exits fill at that bar's open: buys at the ask, sells at the bid. A stop fills when the bid low (long) or the
  ask high (short) reaches it, at the stop, or at the open if the bar opens beyond it. The entry bar counts. In a bar that is
  the exit time, the exit comes first.
- R = profit ÷ (entry fill − stop). The spread is inside R. **2× spread** charges one more spread (average of entry and exit).
- Financing 5% a year of the entry value per 17:00 New York passed, only if a missing bar ever carries a trade that far.
- **S3 is one trade per day, not two:** its R is the average of the two legs' R (each leg risks the same). Gemini's count of
  ~520 trades is ~260 here; the 100-trade gate counts pairs.

## Gates (seen), each strategy on its own, all must hold

1. at least 100 trades;
2. average R above 0 with the 95% range above 0 (bootstrap over blocks of 5 trading days);
3. average R still above 0 at 2× spread;
4. average R above 0 in both halves;
5. higher average R than **each** control below (the 95% range of the difference is shown).

Then the vault, once: average R above 0 on 2016–2020. Passing both makes it a paper book with these rules frozen. A failure
closes the strategy; nothing is re-tuned.

## Controls (Gemini's, made exact)

- **S1:** (a) every clock time 3 hours earlier (entry 13:05, exit 15:00 London); (b) 2 hours later (entry 18:05, exit 20:00);
  (c) random side: the average of each trade and its other side (same entry, same stop distance), which equals infinitely
  many random draws.
- **S2:** (a) raw gold fade: among days that pass every filter other than the ones on the adjusted move, the N days with the
  largest raw gold σ-move, faded, where N is the strategy's own trade count; (b) every clock time 2 hours later (entry
  17:05 London, exit 15:30 New York).
- **S3:** (a) every clock time 2 hours earlier (window 13:30 → 15:35, last part from 15:00, entry 15:35, exit 17:30 Berlin); (b)
  random legs: the average of each pair and the same pair with the sides swapped.

A shifted control recomputes its own σ, medians and guards at its own times.

## Choices fixed here

1. Dates, weekdays and clock times are local (London, Berlin, New York), daylight saving handled per day.
2. Look-backs count sessions with complete bars, as the reference code does, not calendar days.
3. S2 needs the 14:35 bar only on gold (reference code; the spec's text reads as all three).
4. Stop prices are rounded as in the reference code (5 decimals S1, 2 decimals S2 and S3).
5. A time exit without a bar at that minute fills at the next bar that exists, with the stop still checked until then.
6. An entry whose fill is already at or beyond its stop is dropped and counted.

## Information (never decides)

By year, side, pair and exit; the edge before costs in basis points (mid to mid) and the median spread; stops one more
spread worse; a 1,000-draw random-side p-value; for S2 also the random-side average; how many days each filter removed;
data coverage, including how often the 10-year note has a full set of minutes.

## Command

`./fx.sh gem2 [seen|vault] [s1 s2 s3]` → `data/year_test/gem2_<strategy>_<period>/report.md`

## Amendment to S3 (Dec 26 2026, asked for by Gemini, before any S3 result)

Gemini's addendum (`addendum.docx`, text in `addendum.md`) asks for one change now that a pair counts as one trade. At this commit no
result of this test has been published and Claude has seen none. If S3 was already run under the first version, that
result stands and this amendment is void.

- **The gap is divided by its own expected σ:** `gap = (Z_DE30 − Z_US30) / sqrt(2 × (1 − ρ))`, with ρ the correlation of the two
  markets' window moves over the same last 20 sessions (at least 15), and 1 − ρ kept within 0.05–1.95. The after-17:00 part
  is divided by the same number, so the 30% rule is unchanged. The threshold stays 1.25.
- What it does: when the two markets move together, a smaller raw gap now counts, so there are more trades than before.
- Control (a) uses the same formula at its own times. Everything else is unchanged; the pair's R was already the average
  of the two legs, which is Gemini's 0.5 + 0.5.

## Outcome, seen 2021 → Sep 2026 (run Dec 26 2026, after the amendment)

- **S1 WMR-FIX-REV: closed.** 330 trades, −0.056R (95% −0.111 to +0.001), 2× spread −0.104, halves −0.056 / −0.057, below all three
  controls. Before costs −0.3 bps a trade: no reversal to trade at these times and sizes.
- **S2 LBMA-BOND-REV: closed.** 53 trades, −0.034R (95% −0.205 to +0.130), halves −0.158 / +0.115. 709 of 1,481 sessions had too few
  1-minute candles in the 10-year note or the euro (the rule asks for 72 of 80), so about half the days were never tested.
- **S3 XETRA-MOC-PAIR (amended): closed.** 73 pairs, +0.009R (95% −0.018 to +0.036), 2× spread −0.002, halves +0.018 / +0.001. Gemini
  expected 220–260 pairs and +0.065R.

The 2016–2020 data was not opened for any of them.
