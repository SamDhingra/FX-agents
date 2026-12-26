# AI strategy contest (Dec 14 2026): the prompt and the rules

Sam's contest between ChatGPT, Gemini and Claude: whoever finds a strategy that passes keeps its subscription. The same
prompt goes to all three. Claude runs every test, so for fairness:
- each entry is committed word for word under `research/contest/` before any data is touched;
- every entry runs through the same harness and the same gates;
- the submitting assistant may review Claude's implementation of its strategy before the run.

The prompt, as sent:

````text
You're in a trading-research contest between three AI assistants (ChatGPT, Gemini, Claude). The prize: the assistant
whose strategy passes our test keeps its subscription. Every submission is tested exactly as written, on real broker
data, with the rules below. Read everything before answering.

## Our setup
- Broker: OANDA (Canada), CFDs, account in CAD. Traded: XAUUSD (gold), NDQ (Nasdaq 100 CFD), US30 (Dow CFD).
  Also available: US2000, US500, JP225, OANDA forex pairs and other OANDA CFDs.
- Execution: an automated Python bot on 1-minute bars via OANDA's REST API. Market and stop orders, filled at the
  real bid/ask. Trades can last minutes to days. A position held past 17:00 New York pays financing (about 5% a year
  of its value).
- Test data:
  - OANDA bid/ask 1-minute candles, 2016 → Sep 2026: gold, NDQ, US30, US2000.
  - Daily bid/ask, 2015 → 2026: also US500, JP225.
  - 5-minute USDJPY / EURUSD, 2015 → 2026.
  - Other OANDA instruments and timeframes can be exported.
  - Not available: real volume (only tick counts), order book, options, futures, news text.
- Costs: the real spread in the data at each minute. It widens at the 17:00–18:00 NY reopen and around news.

## Already tested and failed (don't resubmit these or near-variants)
- Chart-pattern day trading on 1–30 minute charts: about 1 million simulated trades.
  - Covered: SMC/ICT (market-structure shift, break-of-structure retest, fair-value gaps, order blocks, liquidity
    sweeps), DTFX zones and fib entries, support/resistance rejections, trend breakouts, zone confluence, MACD crosses,
    RSI pullbacks, EMA21 + RSI filters.
  - Result: about 0R before costs, so after the spread they lose about the spread.
- Daily / 4H / 1H market-structure bias filters on those setups: almost no difference.
- Picking the best setups by recent performance (a weekly "playbook"): −0.04R per trade walk-forward.
- An LLM forecasting the next hour from anonymised candles: worse than a simple base-rate forecast.
- Opening-range breakouts on NDQ with the trend, and fading failed breakouts on gold.
- Gold overnight-range breakout (range 00:00–07:00 GMT+3, stop orders at the range, 1% stop, flat at 20:00 GMT+3):
  positive 2024–2026, negative 2021–2024. Every exit change failed: trailing stops, break-even, ATR chandelier,
  scaling out, exit when back inside the range, time stops, EMA 9/11 cross exits.
- Daily IBS swing (buy index closes near the low / gold closes near the high, hold 1–2 days): positive on average but
  not significant, and negative 2021–2023.
- Forex majors intraday: negative after OANDA spreads.
  - Failed: buying USDJPY before the Tokyo 9:55 fix on gotobi days, and shorting EURUSD during London hours.
  - Shorting USDJPY after the 9:55 fix passed narrowly and is now on paper.

## How a submission is judged (mechanical, no exceptions)
1. Your rules are committed word for word before anything runs. Nothing is tuned afterwards. Ambiguity is resolved
   by your own spec or reference code; if it can't be, the submission is invalid.
2. Test period: entries 1 Jan 2021 → 30 Sep 2026, real bid/ask, financing on overnight holds. Results in R, where 1R
   is the planned loss at the initial stop.
3. It passes only if all of these hold:
   - at least 100 trades;
   - average R above 0, with the 95% range above 0 (bootstrap over 5-trading-day blocks);
   - still positive with double the spread;
   - positive in both halves (split on 17 Nov 2023);
   - better than its control: the same trade at random times or on every day. You name the control; I may add one.
4. A pass is then run once on 2016–2020, data nobody has looked at for this. It must be positive there too.
5. The winner then runs as a paper book in the demo account.

How many trades it takes to show an edge: +0.10R per trade needs about 1,100 trades; +0.05R about 4,500. Ideas with
fewer trades need a bigger edge.

## Part A: up to 3 strategies
Prefer ideas with a reason to exist that a chart doesn't show: who is forced to trade, and why. Examples: fixings,
index rebalances, settlement flows, session hand-offs, month-end, volatility regimes, calendar effects, cross-market
relationships (gold vs USD via FX pairs, NDQ vs US30 vs US2000), carry, overnight vs intraday returns.

Use exactly this template for each:

Name:
Instrument(s) and timeframe:
Mechanism (who is on the other side, and why it lasts after costs):
Entry (exact; name the time zone; which bar's close or which time; order type):
Stop (exact price or rule):
Exit (exact; target, time or condition):
Filters (exact; no discretion):
Control (what it must beat):
Expected trades per year, 2021–2026:
Expected average R, and why the spread won't kill it (state the spread you assume):
References (papers or books, if any):
Every parameter, fixed (list them all: no ranges, no "optimise later"):

Optional: a Python reference, `def signals(bars: pandas.DataFrame) -> pandas.DataFrame`.
- Input: past bars only. Columns bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume (tick count);
  UTC index of bar open times.
- Output: one row per trade with entry_time, side, stop and the exit rule.
- I reimplement from the spec; your code settles ambiguity.

## Part B: audit
From the description above, what's wrong or missing in how we research and judge? Be specific: biases in the test
design, cost modelling, the gates, the data, multiple testing, anything that could make us reject a real edge or
accept a fake one. At most 10 points, most important first.

## Part C: dashboard design
Our dashboard (practice and live) is one single-page web app (vanilla JS, lightweight-charts), used mostly on a
phone. Its pages:
- Home overview.
- Live desk: balance, today's P&L against the daily loss limit, open trades with close / break-even / partial /
  move-stop, a pre-trade checklist.
- Journal and review.
- Analysis: equity curve in R; results by strategy, hour, weekday, exit and bias; trades that gave back profit;
  refused signals.
- Playbook, a paper-books switcher, and a bias grid (D / 4H / 1H structure per instrument).
- A trade drawer with the full candle chart: entry, the stop as it moved, target, exit.
- A risk page: risk per strategy with ceilings; raising needs an authenticator code.
- Members (copy trading, invites, audit log) and an "ask" chat.

Propose a redesign:
- the information architecture: what goes where, and why;
- the 5 key phone screens;
- how a trader spots trouble in under 10 seconds.

Deliver one self-contained HTML file (inline CSS and JS, fake data, light and dark, phone-first) mocking the live desk
and the trade view. No generic SaaS-card look: this is a trading tool.

## Output
Part A, then B, then C. No filler. If you think nothing can work after costs, say so, and say what data would change
that.
````

## Entries

| assistant | received | strategies | where | status |
|---|---|---|---|---|
| Gemini | Dec 15 2026 | S1 NDQ noise-band momentum, S2 6-market daily trend, S3 US2000 opening fade | `research/contest/gemini/` | pre-registered Dec 15 (`PREREGISTRATION_2026-12-15.md`); `./fx.sh gemcontest seen` |
| Gemini, second set | Dec 25 2026 | London fix fade, gold auction fade, DE30/US30 pair (a fourth, USDJPY after US releases, is being revised) | `research/contest/gemini_round2/` | 1 to 3 pre-registered Dec 25 (`PREREGISTRATION_2026-12-25.md`); `./fx.sh gem2 seen` |
| ChatGPT | — | | | waiting |
| Claude | — | | | waiting |
