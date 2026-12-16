# Gemini's three contest strategies: pre-registration (Dec 15 2026, before any data is read)

The entry is in this folder word for word (`submission.md`, three reference files, `desk_mock.html`; sha256 in
`README.md`). Each strategy is tested exactly as written, with the contest rules in
`docs/AI_CONTEST_PROMPT_2026-12-14.md`. Where the spec and the reference code differ or say nothing, the reference code
decides; where neither decides, the choice is fixed below, before the run. The reference code is read, never run:
`fxagents/contest_gemini.py` reimplements each rule. Gemini may review that file before the run.

Contest strategies tested so far: these 3 (Gemini). ChatGPT's and Claude's entries are still to come. Each strategy is
judged on its own, so with 3 strategies the chance that one passes the 2021–2026 gates by luck alone is a few percent;
the single 2016–2020 run is the guard against that.

## The strategies (summary; the spec in `submission.md` rules)

| | Market, data | Entry | Stop | Exit |
|---|---|---|---|---|
| **S1 NA-MOM** | NDQ, 1-minute bid/ask | At 10:00, 10:30 … 15:00 NY, if the last 1-minute mid close is above max(09:30 open, previous close) × (1 + 1.25σ), buy at the next minute's ask (below the mirror band: sell at the bid). σ = average absolute move from the 09:30 open to that time over the last 14 valid sessions. At most one long and one short a day, one at a time. | entry mid ∓ max(σ × open, 0.35% × open) | Stop; or at a later half-hour (to 15:30) when the close is back inside its band (out at that minute's open); or 15:58 NY. |
| **S2 TSMOM-D** | XAUUSD, NDQ, US2000, JP225, USDJPY, WTICO_USD, daily bid/ask (17:00 NY) | Mid close above the prior 20 days' high and above its 60-day average: buy at the next open's ask (mirror for shorts). Skipped if the day's range > 2.5 ATR(20) or the open's spread > 20 bps. One position per market. | next open's mid ∓ 2 × ATR(20) | Stop; a close beyond the prior 10 days' opposite extreme (out at the next open); or after 40 daily bars (out at the next open). |
| **S3 R2K-NDQ-FADE** | US2000 traded, NDQ read, 1-minute bid/ask | At 09:35 NY, if US2000's move from the previous session's last RTH close to the 09:34 close is in (0, +2%] and above NDQ's move over the same span, sell US2000 at the 09:35 open's bid. Spread ≤ 8 bps. | 09:35 mid + 1 × ATR(20) of RTH true ranges (prior 20 valid sessions) | Stop; or 15:55 NY at the ask. |

All times are New York local time (daylight saving handled per day). Signals use mid prices; fills use the real bid/ask.

## Periods and data

| stage | entries | data | decides |
|---|---|---|---|
| seen | 1 Jan 2021 → 30 Sep 2026, halves split 17 Nov 2023 | S1, S3: `holdout_m1` + `dev_m1` (1-minute). S2: `tsmom_d` (daily, export below, to 1 Dec 2026 so trades entered by 30 Sep can finish) | all gates |
| vault | 1 Jan 2016 → 31 Dec 2020, split 1 Jul 2018 | S1, S3: `old_m1_idx`. S2: `tsmom_d` | run once, only for a strategy that passed seen; it must be positive there |

Warm-up uses only the data in the stage's own sets, so the first few weeks of each stage have no trades (S1 needs 14
valid sessions, S3 20, S2 60 daily bars). If US2000 is missing from a 1-minute set, the run stops and names the
export to make (`gem_m1` for seen, `gem_old_m1` for the vault; both are read when present).

S2 export (daily, before the run):
`./fx.sh export --name tsmom_d --gran D --from 2015-01-01 --until 2026-12-01 --symbols XAUUSD NDQ US2000 JP225 USDJPY WTICO_USD`

## How a trade is filled and measured

- Market entries and exits fill at the minute's (or day's) open on the right side: buys at the ask, sells at the bid.
- A long's stop fills when the bid low reaches it, a short's when the ask high does: at the stop, or at the open if
  that minute/day opens beyond it. A stop is checked on the entry bar too.
- R = profit ÷ (entry fill − initial stop). Spread is inside R.
- Financing 5% a year of the entry value: S2 per calendar day held; S1 and S3 only if a trade is ever still open at
  17:00 NY (see "missing bars").
- **2× costs** = one more spread (average of the entry and exit spreads), as the contest says ("double the spread").

## Gates (seen), each strategy on its own, all must hold

1. at least 100 trades;
2. average R above 0 with the 95% range above 0 (bootstrap over 5-trading-day blocks of NY entry days);
3. average R still above 0 at 2× costs;
4. average R above 0 in both halves;
5. higher average R than **each** of the two controls Gemini named (the 95% range of the difference is shown).

Then the vault, once: average R above 0 on 2016–2020. A strategy that passes both becomes a paper book in the demo
app with these rules frozen. A failure closes that strategy; nothing is re-tuned.

## Controls (Gemini's, made exact)

**S1**
- *Sign-shuffled, same times:* every S1 trade is also run as the other side: same entry minute, the same stop distance
  on the other side, managed by that side's own rules (its stop, its band at later half-hours, 15:58). With a 50/50 side
  the control's average is exactly the mean of the two versions of each trade, which is what is compared (it equals
  the average of infinitely many shuffles). 1,000 actual shuffles give a p-value (information).
- *Long every day at 10:00:* every day that S1 could trade (same warm-up, previous close, gap ≤ 3%, a bar within 5
  minutes of 10:00 with spread ≤ 5 bps): buy at that bar's ask, stop = mid − max(σ₁₀:₀₀ × open, 0.35% × open), out at
  15:58 or the stop. No band exit.

**S2**
- *Random dates and sides:* 200 draws. Each draw takes, per market, as many entries as S2 made there in the period, on
  random days of the period where the indicators are ready and the open's spread is ≤ 20 bps, side 50/50, then the
  same stop and exits. Entries may overlap. The control's average is over all draws.
- *Long on the same dates:* every S2 entry taken as a long instead (long stop, long exits). Longs are unchanged, so
  this asks whether the shorts beat buying.

**S3**
- *Short every day:* every day with the same checks (warm-up, previous closes of both markets, the 09:34 and 09:35
  US2000 bars and the 09:34 NDQ bar, spread ≤ 8 bps), whatever the overnight move: same stop and exit.
- *Inverse filter:* the same days where US2000's move is ≤ 0 or ≤ NDQ's (days above +2% that beat NDQ are in neither).

## Choices fixed here (the spec and code are silent)

1. **Missing bars.** "C at T" is the last bar before T, however old (reference code). A half-hour band check happens
   only if the bar just before that half-hour exists (reference code). A time exit fills at the first bar at or after
   the named minute; on an early-close day that is the next bar that exists (often 18:00 after the break), with the stop
   still checked until then and one night of financing charged.
2. **S1 after an exit.** Following the reference code: after a stop the next possible entry is the next half-hour;
   after a band exit at a half-hour, the other side may enter at that same half-hour.
3. **S2 after a stop.** Following the reference code: flat at that day's close, so a new signal that day can enter at
   the next open (including the other side).
4. **S2 entries on the last data day** are dropped (no next open).
5. **Ties**: a close exactly on the band or channel is not a signal (strict inequalities, as written).

## Information (never decides)

- Results by year, long vs short, exits, how often the stop was hit.
- **Stop slippage:** every stop fill one more spread worse (Gemini's audit point 4).
- **S2:** the 95% range with 20-day blocks (audit point 6; S2 holds up to 40 days, so 5-day blocks may be too
  narrow. If S2 passes with 5-day blocks but not with 20, that is flagged before any paper book). 2× spread and 2×
  financing together. Financing that varies by year and side (audit point 3), approximate: OANDA-style benchmark ±
  markup, long pays benchmark + 2.5% and short pays 2.5% − benchmark on the CFDs (negative = earns), long USDJPY earns
  (USD − JPY) − 1.0%, short pays (USD − JPY) + 1.0%. Benchmarks used, yearly averages in %:

  | | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | USD (gold, NDQ, US2000, WTICO) | 0.13 | 0.40 | 1.00 | 1.83 | 2.16 | 0.38 | 0.08 | 1.68 | 5.02 | 5.14 | 4.20 | 3.70 |
  | JPY (JP225) | 0.05 | −0.05 | −0.05 | −0.05 | −0.05 | −0.05 | −0.05 | −0.05 | −0.05 | 0.15 | 0.50 | 0.95 |

- **S1:** the 1,000-shuffle p-value.
- Data coverage per market (first and last day, sessions used).

## Command

`./fx.sh gemcontest seen` → `data/year_test/gem_contest_seen/report.md`; `./fx.sh gemcontest vault` only after a pass.

## Outcome, seen 2021 → Sep 2026 (run Dec 16 2026)

- **S1 NA-MOM: PASS.** 685 trades, +0.108R (95% +0.023 to +0.197), 2× spread +0.097, halves +0.162 / +0.050, beats random
  side by +0.084 (95% +0.025 to +0.146) and long-at-10:00 by +0.078 (95% −0.027 to +0.185). Information: 2026 −0.104
  (85 trades); shuffle p = 0.003. Next: the vault, once.
- **S2 TSMOM-D: closed.** 278 trades, +0.017R (95% −0.172 to +0.211), halves −0.055 / +0.098, below long-on-the-same-dates
  by −0.110 (shorts −0.406R).
- **S3 R2K-NDQ-FADE: closed.** 473 trades, +0.007R (95% −0.049 to +0.061); short-every-day −0.001.

## Outcome, vault 2016 → 2020 (run once, Dec 16 2026)

- **S1 NA-MOM: positive → paper book.** 603 trades, +0.109R (95% +0.033 to +0.187), 2× spread +0.080, halves +0.133 /
  +0.085, beats random side by +0.098 (95% +0.047 to +0.151) and long-at-10:00 by +0.089 (95% −0.016 to +0.199).
  Rules frozen as registered. Before the paper book: overlap with C10 (both trade strong NDQ mornings).
