# Gemini's second set, strategy 4 MACRO-YIELD-DRIFT: pre-registration (Dec 26 2026, before any data is read)

The entry is `submission.md` (strategy 4) and `macro_yield_drift.py`, corrected as Gemini confirmed in `addendum.docx` (line 115 reads
`gb["ny_hm"]`). Periods, fills, R, gates, vault rule and "judged once" are those of `PREREGISTRATION_2026-12-25.md`. This is attempt
number seven for Gemini.

## The strategy (summary; `submission.md` rules)

USDJPY traded, US 10-year note read, 5-minute candles. At a scheduled US release (08:30, 10:00 or 14:00 New York):

- **Entry, 15 minutes after the release:** the note and USDJPY must both have jumped, in opposite directions, over the 20 minutes
  from 5 minutes before the release: the note ≥ 1.50 and USDJPY ≥ 1.10 times its usual move at that time of day (1.4826 × the median
  absolute deviation of the last 20 sessions, at least 15). Each must still hold ≥ 65% of its furthest move. Trade USDJPY in
  the direction of its jump.
- **Guards:** 20-minute activity in both ≥ half its usual; USDJPY spread ≤ 1.6 × usual and ≤ 2.2 bps.
- **Stop:** 1.1 × USDJPY's jump from the last close on the entry side, kept in 0.30%–0.90%. **Exit:** 16:30 New York.
- At most one trade a New York day, the earliest slot that qualifies.

## The calendar (frozen in `fxagents/us_releases.py` with this commit)

975 slots, Jan 2021 → Sep 2026: 633 at 08:30, 250 at 10:00, 92 at 14:00. The release types are Gemini's fifteen. The dates are the
agencies' own, which corrects four things in the addendum's table (details in the file):

1. Factory orders: FRED release 239 is the IMF's weekly statistics, not factory orders. Census dates are used.
2. Personal income at 10:00: only the five days BEA released it then. Gemini's shortcut (same day as GDP = 10:00) is wrong for 2026.
3. March 5 and April 27 2026 are not personal income releases.
4. November 17 2025 construction spending is listed by Census at 10:00 and stays.

**2016–2020 has no calendar yet.** It is needed only if the strategy passes 2021–2026. It will then be built from the same agencies,
the same fifteen types, and committed before the vault is opened; until then the vault refuses to run.

## Controls (Gemini's, made exact)

- (a) **No bond confirmation:** the same scheduled slots, where USDJPY jumped ≥ 1.10 and held ≥ 65% but the note moved ≤ 0.75. Same guards,
  stop, exit and one-a-day rule.
- (b) **No scheduled release:** the full rule, unchanged, at 08:30, 10:00 and 14:00 on days when nothing is scheduled in that slot.

(Gemini also offered 11:15 as an alternative to (b). One is enough; (b) keeps the clock times the same.)

## Choices fixed here

1. The look-back uses every weekday's candles at that clock time, release or not, as the reference code does.
2. Without a full set of the four candles in both markets a slot is skipped and doesn't enter the look-back.
3. Stops are rounded to 3 decimals (reference code). An entry at or beyond its stop is dropped and counted.

## Information (never decides)

As for S1–S3, plus results by slot and by release type (a trade counts under every release in its slot), and the random-side average.

## Command

`./fx.sh gem2 seen s4` → `data/year_test/gem2_s4_seen/report.md`

## Outcome, seen 2021 → Sep 2026 (run Dec 26 2026)

**S4 MACRO-YIELD-DRIFT: closed.** 222 trades, +0.007R (95% −0.091 to +0.108), 2× spread −0.026, halves +0.022 / −0.010. Below both controls:
USDJPY jumps the bond did not confirm +0.238R (58 trades), no scheduled release +0.071R (195). The bond and the calendar added
nothing. The first control's average is not a finding: 58 trades, picked out afterwards. 2016–2020 was not opened.
