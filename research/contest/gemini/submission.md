# Trading Research Contest Submission

## Part A: Strategies

---

### Strategy 1

**Name:** Diurnal Noise-Area Intraday Momentum (`NA-MOM`)

**Instrument(s) and timeframe:** `NAS100_USD` (NDQ), 1-minute bid/ask bars (evaluated on 30-minute clock checkpoints).

**Mechanism (who is on the other side, and why it lasts after costs):**
Leveraged and inverse Nasdaq-100 ETFs (TQQQ $+3\times$, SQQQ $-3\times$, QLD $+2\times$, QID $-2\times$) must rebalance exposure into the 16:00 ET close in the *same* direction as the day's return: for leverage factor $L$, rebalancing flow scales with $L(L-1)\,r_t$, which is strictly positive for both $+3\times$ ($+6$) and $-3\times$ ($+12$). Simultaneously, short-gamma NDX/QQQ option dealers and intraday volatility-targeting desks must delta-hedge in the direction of moves that escape normal diurnal volatility. Unlike a static opening-range breakout (which triggers on ordinary morning noise), a 14-session time-of-day-matched Noise Area widened by $1.25\times$ isolates only sessions with abnormal institutional order-flow imbalance. Because the trade is flat at 15:58 ET, it pays zero overnight financing and operates exclusively during peak NY liquidity where OANDA spreads are ~0.8–1.2 bps against a 55–85 bp stop.

**Entry (exact; name the time zone; which bar's close or which time; order type):**
All times in `America/New_York` (handling US EST/EDT automatically).
1. Define `day_open` as the mid-open of the `09:30` bar, and `prev_close` as the mid-close of the last bar with open time $\le$ `15:59` on the immediately preceding valid session.
2. For each 30-minute checkpoint $T \in \{\text{10:00}, \text{10:30}, \text{11:00}, \text{11:30}, \text{12:00}, \text{12:30}, \text{13:00}, \text{13:30}, \text{14:00}, \text{14:30}, \text{15:00}\}$, let $C_T$ be the mid-close of the last completed 1-minute bar with open time in $[09{:}30,\, T - 1\text{ min}]$ (normally the bar opening at $T - 1\text{ min}$).
3. Compute the diurnal noise envelope from the prior 14 valid sessions strictly before today:
   $$\sigma_{d,T} = \frac{1}{14}\sum_{i=1}^{14}\left|\frac{C_{d-i,T}}{O_{d-i,09:30}} - 1\right|$$
   $$\text{UB}_{d,T} = \max(\text{day\_open},\,\text{prev\_close}) \cdot (1 + 1.25\,\sigma_{d,T})$$
   $$\text{LB}_{d,T} = \min(\text{day\_open},\,\text{prev\_close}) \cdot (1 - 1.25\,\sigma_{d,T})$$
4. If flat at checkpoint $T$:
   - **Long:** if $C_{d,T} > \text{UB}_{d,T}$ and no long has been entered today, submit a **market buy** on the open of the first bar with open time $\ge T$ (within 5 minutes of $T$), filled at `ask_o`.
   - **Short:** if $C_{d,T} < \text{LB}_{d,T}$ and no short has been entered today, submit a **market sell** on the open of that same bar, filled at `bid_o`.

**Stop (exact price or rule):**
Fixed hard stop placed immediately at entry (never widened):
- Distance $D = \max(1.0 \cdot \sigma_{d,T} \cdot \text{day\_open},\; 0.0035 \cdot \text{day\_open})$.
- **Long stop:** `entry_mid - D` (triggered on any subsequent bar where `bid_l <= stop`).
- **Short stop:** `entry_mid + D` (triggered on any subsequent bar where `ask_h >= stop`).

**Exit (exact; target, time or condition):**
No fixed profit target. Exit on whichever occurs first:
1. **Hard stop hit** on any 1-minute bar after entry.
2. **Half-hourly Noise-Band trail:** at any subsequent checkpoint $T' \in \{T + 30\text{m}, \dots, \text{15:30}\}$, if Long and $C_{d,T'} < \text{UB}_{d,T'}$ (or if Short and $C_{d,T'} > \text{LB}_{d,T'}$), exit at market on the open of the bar at $T'$ (`bid_o` for Long, `ask_o` for Short).
3. **Time exit:** exit at market on the open of the `15:58` `America/New_York` bar (`bid_o` for Long, `ask_o` for Short).

**Filters (exact; no discretion):**
1. **Valid session definition (excludes US holidays & half-days without an external calendar):** weekday `Mon–Fri` containing both a `09:30` bar and at least one bar at or after `15:55` ($\le$ `15:59`), with regular-session mid range $(\max \text{mid\_h} - \min \text{mid\_l}) / \text{day\_open} \ge 0.0025$. Only valid sessions enter the 14-session lookback.
2. **Warmup:** require 14 valid prior sessions.
3. **Extreme gap filter:** skip the entire day if $|\text{day\_open} / \text{prev\_close} - 1| > 0.03$.
4. **Live spread guard:** skip an entry if the execution bar's relative spread `(ask_o - bid_o) / mid_o > 0.0005` (5 bps).
5. **Position cap:** max 1 open position at a time; max 1 long and 1 short per calendar day.

**Control (what it must beat):**
1. **Sign-shuffled matched-time control:** exact same entry timestamps, stops, and exit rules, with trade side (`long`/`short`) assigned uniformly at random (50/50) across 1,000 draws.
2. **Unconditional checkpoint control:** entering long on every day at 10:00 ET with the same `1.0 * sigma` stop and 15:58 ET exit.

**Expected trades per year, 2021–2026:**
~130–165 trades/year (~750–950 trades over Jan 2021 – Sep 2026).

**Expected average R, and why the spread won't kill it (state the spread you assume):**
Expected net expectancy: **+0.07R to +0.11R** per trade. Assumed OANDA `NAS100_USD` NY-session spread: **1.5 points (~0.9 bps at 17,000)** round-trip. With average `1R` stop of ~65 bps (~110 points), 1× spread costs **~0.014R** and 2× spread costs **~0.028R**, leaving a wide margin above zero with zero overnight financing.

**References (papers or books, if any):**
- Zarattini, C., Aziz, A., & Barbon, A. (2024/2025). *Beat the Market: An Effective Intraday Momentum Strategy for S&P 500 ETF (SPY)*, Swiss Finance Institute / SSRN 4824172.
- Baltussen, G., Da, Z., Lammers, S., & Martens, M. (2021). *Hedging Demand and Market Intraday Momentum*, Journal of Financial Economics 142(1), 377–403.
- Cheng, M., & Madhavan, A. (2009). *The Dynamics of Leveraged and Inverse Exchange-Traded Funds*, Journal of Investment Management 7(4).

**Every parameter, fixed (list them all: no ranges, no "optimise later"):**
- `timezone = "America/New_York"`
- `rth_open = "09:30"`, `rth_last_bar = "15:59"`, `time_exit = "15:58"`
- `entry_checkpoints = ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00"]`
- `trail_checkpoints = ["10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30"]`
- `lookback_sessions = 14`
- `band_multiplier = 1.25`
- `stop_sigma_mult = 1.0`
- `stop_min_pct = 0.0035`
- `valid_session_min_range_pct = 0.0025`
- `max_overnight_gap_pct = 0.03`
- `max_entry_spread_pct = 0.0005`
- `max_trades_per_side_per_day = 1`
- `exec_bar_grace_minutes = 5`

**Reference file:** `strategy1_na_mom.py`

---

### Strategy 2

**Name:** Regime-Aligned Multi-Asset Daily Time-Series Momentum (`TSMOM-D`)

**Instrument(s) and timeframe:** 6 macro-diverse OANDA instruments on **Daily (`D`)** bid/ask bars (17:00 NY rollover): `XAU_USD`, `NAS100_USD`, `US2000_USD`, `JP225_USD`, `USD_JPY`, `WTICO_USD`. Each instrument generates signals independently with identical fixed parameters.

**Mechanism (who is on the other side, and why it lasts after costs):**
Central-bank policy shifts, inflation cycles, capital-account flows, and institutional asset-allocation mandates adjust slowly over weeks and months. Pension funds, corporate hedgers, and passive rebalance programs provide counter-trend liquidity during regime shifts, creating persistent macro serial correlation across equities, metals, energy, and FX. Requiring alignment with the 60-day moving average removes counter-trend whipsaws; capping entry bar range at $2.5\times\text{ATR}_{20}$ prevents chasing exhaustion climaxes; capping maximum hold at 40 trading days stops stagnant positions from bleeding 5%/year CFD financing.

**Entry (exact; name the time zone; which bar's close or which time; order type):**
Evaluated on OANDA Daily bars closing at `17:00 America/New_York`. Using mid prices `o, h, l, c` through the close of completed daily bar $t$:
- $\text{SMA}_{60,t} = \frac{1}{60}\sum_{j=0}^{59} c_{t-j}$
- $\text{TR}_j = \max(h_j - l_j,\;|h_j - c_{j-1}|,\;|l_j - c_{j-1}|)$, $\quad \text{ATR}_{20,t} = \frac{1}{20}\sum_{j=0}^{19}\text{TR}_{t-j}$
- $\text{Don20Hi}_t = \max_{j=1..20} h_{t-j}$, $\quad \text{Don20Lo}_t = \min_{j=1..20} l_{t-j}$
- If flat on this instrument at close of bar $t$:
  - **Long:** if $c_t > \text{Don20Hi}_t$ **and** $c_t > \text{SMA}_{60,t}$, submit a **market buy** on the open of daily bar $t+1$ (filled at `ask_o[t+1]`).
  - **Short:** if $c_t < \text{Don20Lo}_t$ **and** $c_t < \text{SMA}_{60,t}$, submit a **market sell** on the open of daily bar $t+1$ (filled at `bid_o[t+1]`).

**Stop (exact price or rule):**
Fixed initial hard stop set at entry using $\text{ATR}_{20,t}$:
- **Long stop:** `mid_o[t+1] - 2.0 * ATR_20[t]` (triggered on any bar $k \ge t+1$ where `bid_l[k] <= stop`).
- **Short stop:** `mid_o[t+1] + 2.0 * ATR_20[t]` (triggered on any bar $k \ge t+1$ where `ask_h[k] >= stop`).

**Exit (exact; target, time or condition):**
No fixed profit target. Exit on whichever occurs first:
1. **Hard stop hit** on any daily bar $k \ge t+1$.
2. **10-day opposite channel close:** if Long and $c_k < \text{Don10Lo}_k$ (or Short and $c_k > \text{Don10Hi}_k$), exit at market on the open of bar $k+1$.
3. **Max hold time stop:** if still open after 40 trading bars ($k = t + 40$), exit at market on the open of bar $t + 41$.

**Filters (exact; no discretion):**
1. **Warmup:** require at least 60 completed prior daily bars ($t \ge 60$).
2. **Non-exhaustion bar filter:** skip signal if $(h_t - l_t) > 2.5 \cdot \text{ATR}_{20,t}$.
3. **Rollover spread sanity guard:** skip entry if `(ask_o[t+1] - bid_o[t+1]) / mid_o[t+1] > 0.0020` (20 bps).
4. **One position per instrument** at a time.

**Control (what it must beat):**
1. **Sign-shuffled / random-date matched-hold control:** same number of trades per instrument with random entry dates and 50/50 random sides, identical stop and exit.
2. **Always-long matched-date control:** long-only entries on the same dates with identical stop/exit.

**Expected trades per year, 2021–2026:**
~55–65 trades/year across 6 instruments (~320–375 trades over Jan 2021 – Sep 2026).

**Expected average R, and why the spread won't kill it (state the spread you assume):**
Expected net expectancy: **+0.15R to +0.25R** per trade. Assumed OANDA rollover spreads on Daily open: ~4–8 bps. Against a `1R` stop of 220–450 bps, 1× spread is **~0.02R**, 2× spread is **~0.04R**, and ~16–20 calendar days of financing is **~0.08R–0.11R**.

**References (papers or books, if any):**
- Moskowitz, T., Ooi, Y. H., & Pedersen, L. H. (2012). *Time Series Momentum*, Journal of Financial Economics 104(2), 228–250.
- Hurst, B., Ooi, Y. H., & Pedersen, L. H. (2017). *A Century of Evidence on Trend-Following Investing*, Journal of Portfolio Management 44(1), 15–29.
- Baltas, N., & Kosowski, R. (2020). *Demystifying Time-Series Momentum Strategies*, Market Momentum, Wiley.

**Every parameter, fixed:**
- `instruments = ["XAU_USD", "NAS100_USD", "US2000_USD", "JP225_USD", "USD_JPY", "WTICO_USD"]`
- `timeframe = "D"`, `entry_channel_len = 20`, `exit_channel_len = 10`, `regime_sma_len = 60`, `atr_len = 20`, `stop_atr_mult = 2.0`, `max_signal_bar_range_atr = 2.5`, `max_hold_bars = 40`, `max_entry_spread_pct = 0.0020`

**Reference file:** `strategy2_tsmom_d.py`

---

### Strategy 3

**Name:** Cross-Market Small-Cap Opening Over-Extension Fade (`R2K-NDQ-FADE`)

**Instrument(s) and timeframe:** Traded instrument `US2000_USD` (Russell 2000 CFD), conditioned on `NAS100_USD` (NDQ); 1-minute bid/ask bars.

**Mechanism (who is on the other side, and why it lasts after costs):**
Small-cap US equities exhibit the sharpest overnight-vs-intraday clientele split in global markets: retail/attention-driven orders and thin overnight futures push Russell 2000 opening prices up, whereas during US regular trading hours (`09:30–16:00 ET`), institutional short-hedgers (`IWM`), market-makers unwinding overnight long inventory, and small-cap equity issuers systematically sell into daytime liquidity. Conditioning on days when `US2000` rallies overnight (`0.0% < r_on <= 2.0%`) **and** outperforms `NAS100` overnight isolates small-cap-specific opening froth while filtering out broad mega-cap macro rallies and >2% short-squeeze shock opens.

**Entry (exact; name the time zone; which bar's close or which time; order type):**
All times in `America/New_York`.
1. Let `prev_cl_r2k` and `prev_cl_ndq` be the mid-close of the last completed 1-minute bar with open time $\le$ `15:59` on the immediately preceding valid session.
2. At the close of the `09:34` 1-minute bar (`09:35:00 ET`), compute:
   $$r_{\text{on},\text{r2k}} = \frac{\text{mid\_c}_{09:34}(\text{US2000})}{\text{prev\_cl\_r2k}} - 1, \qquad r_{\text{on},\text{ndq}} = \frac{\text{mid\_c}_{09:34}(\text{NDQ})}{\text{prev\_cl\_ndq}} - 1$$
3. If $0.0 < r_{\text{on},\text{r2k}} \le 0.0200$ **and** $r_{\text{on},\text{r2k}} > r_{\text{on},\text{ndq}}$, submit a **market sell (Short)** on `US2000_USD` at the open of the `09:35` `America/New_York` bar (filled at `bid_o`).

**Stop (exact price or rule):**
Fixed hard stop using the 20-session daily True Range of `US2000_USD` from the prior 20 valid regular sessions (`09:30–15:59 ET`):
- **Short stop:** `mid_o(09:35 ET) + 1.0 * ATR_20` (triggered on any bar from `09:35` through `15:54 ET` where `ask_h >= stop`).

**Exit (exact; target, time or condition):**
Exit on whichever occurs first:
1. **Hard stop hit** (`ask_h >= stop`).
2. **Time exit:** market buy at the open of the `15:55` `America/New_York` bar (filled at `ask_o`).

**Filters (exact; no discretion):**
1. **Valid session definition (both instruments):** weekday `Mon–Fri` with a `09:30` bar, at least one bar in `[15:55, 15:59]`, and `US2000` RTH range $(H - L)/O_{09:30} \ge 0.0025$.
2. **Warmup:** 20 valid prior `US2000` sessions (plus 1 prior valid `NDQ` session).
3. **Bar presence:** skip if `09:34` or `09:35` bar is missing on `US2000`, or `09:34` bar is missing on `NDQ`.
4. **Live spread guard:** skip if `US2000` relative spread at `09:35` open `(ask_o - bid_o) / mid_o > 0.0008` (8 bps).

**Control (what it must beat):**
1. **Every-day short control:** short `US2000_USD` at `09:35 → 15:55 ET` on every valid trading day with the identical `1.0 * ATR_20` stop.
2. **Inverse-filter control:** short `US2000_USD` on days when $r_{\text{on},\text{r2k}} \le 0$ or $r_{\text{on},\text{r2k}} \le r_{\text{on},\text{ndq}}$.

**Expected trades per year, 2021–2026:**
~60–70 trades/year (~345–400 trades over Jan 2021 – Sep 2026).

**Expected average R, and why the spread won't kill it (state the spread you assume):**
Expected net expectancy: **+0.08R to +0.13R** per trade. Assumed OANDA `US2000_USD` NY-session spread: **0.6 points (~2.8 bps at 2,150)**. Against a `1.0 * ATR_20` stop of ~150–170 bps, 1× spread is **~0.018R** and 2× spread is **~0.036R**, with zero overnight financing.

**References (papers or books, if any):**
- Lou, D., Polk, C., & Skouras, S. (2019). *A Tug of War: Overnight versus Intraday Expected Returns*, Journal of Financial Economics 134(1), 192–213.
- Akbas, F., Boehmer, E., Jiang, C., & Koch, P. D. (2022). *Overnight Returns, Daytime Reversals, and Future Stock Returns*, Journal of Financial Economics 145(3), 850–875.
- Berkman, H., Koch, P. D., Tuttle, L., & Zhang, Y. J. (2012). *Paying Attention: Overnight Returns and the Hidden Cost of Buying at the Open*, JFQA 47(4), 715–741.

**Every parameter, fixed:**
- `traded_instrument = "US2000_USD"`, `reference_instrument = "NAS100_USD"`, `timezone = "America/New_York"`, `signal_bar_open = "09:34"`, `entry_bar_open = "09:35"`, `exit_bar_open = "15:55"`, `rth_last_bar = "15:59"`, `min_r_on_r2k = 0.0`, `max_r_on_r2k = 0.0200`, `relative_condition = "r_on_r2k > r_on_ndq"`, `atr_lookback_sessions = 20`, `stop_atr_mult = 1.0`, `valid_session_min_range_pct = 0.0025`, `max_entry_spread_pct = 0.0008`

**Reference file:** `strategy3_r2k_ndq_fade.py`

---

## Part B: Audit of Research & Judging Protocol

1. **Severe Type-II Error (Statistical Power Wall) Rejects Genuine Mid-Sharpe Edges:** Requiring a 95% two-sided bootstrap CI strictly $> 0$ over 5.75 years demands a realized net Sharpe $\ge 1.96/\sqrt{5.75} \approx 0.82$, plus positive returns in both 2.87-year halves and 2016–2020. Standalone 0.55–0.70 Sharpe strategies that would combine into a 1.2+ Sharpe portfolio get rejected before they can diversify.
2. **Undiscounted Multiple-Testing Burden & Holdout Leakage (`2016–2020`):** After ~1M simulated trades on `2021–2026` plus contest entries informed by prompt disclosures, failing to track effective independent trials $M$ (Deflated Sharpe Ratio / Benjamini–Hochberg) inflates false positives. Running every passer against `2016–2020` until one survives turns the holdout into a second selection filter.
3. **Flat 5%/Year Financing Model Distorts P&L:** FX pairs pay or earn interest-rate differentials $\pm$ OANDA markup (long `USDJPY` earned carry in 2022–2026); index CFDs carry asymmetric financing plus dividend adjustments (~1.5–2.0%/yr); and Fed Funds ranged from 0.1% (2020–2021) to 5.3% (2023–2024).
4. **Missing Slippage & Gap-Through Stops:** 1-minute bid/ask candles model quoted spread, not stop-order slippage during 08:30 ET CPI/NFP, 14:00 ET FOMC, or 17:00 NY reopen gaps. Doubling the spread over-penalizes liquid market orders while under-penalizing stop entries and tight stops.
5. **Measuring Exclusively in `R` Without Volatility Normalization or CAD Conversion Cost:** Widening a stop $2\times$ halves notional size and halves financing drag in `R` without changing underlying Sharpe. Realized USD/JPY P&L converted into a CAD account also incurs OANDA's conversion markup (~0.5% on realized P&L).
6. **Fixed 5-Day Block Bootstrap Misestimates Standard Errors:** Breaks serial correlation for 10–40 day swing holds, and sampling trade rows instead of calendar-day portfolio returns treats simultaneous correlated index trades (`NDQ`/`US30`/`US2000`) as independent. Use daily mark-to-market returns and stationary block bootstrap with mean block length $\ge \max(5, \text{median hold})$.
7. **Single Arbitrary Split Date (`17 Nov 2023`):** Puts the 2022 bear market entirely in Half 1 and the 2024–2026 AI/gold bull market in Half 2. Evaluate rolling 12-month hit rates and macro-regime slices instead of one midpoint binary gate.
8. **24-Hour CFD Holiday Contamination & DST Misalignment:** OANDA CFDs print thin bars on US holidays/half-days, and fixed-UTC/GMT+3 windows shift by 1 hour twice a year against real London/NY institutional opens.
9. **Underspecified Control Tests:** Comparing selective strategies net of costs against "every day" net of costs lets zero-edge rules win just by trading less. Controls must be exposure-matched permutation tests compared on gross returns, with net profitability verified separately.
10. **Structural Venue & Data Ceiling:** Adding macro event timestamps (FOMC/CPI/NFP), options-implied vol term structure (`VIX`, `VIX9D`, `VIX3M`, `GVZ`), and real historical OANDA swap/dividend logs—and migrating validated winners to CME Micro Futures (`MNQ`, `M2K`, `MGC`, `6J`)—would materially expand feasible edge.

---

## Part C: Dashboard Redesign

### 1. Information Architecture
Consolidate 8+ scattered pages into **4 primary bottom tabs + 1 full-screen Trade Sheet**, retiring disproven discretionary artifacts (*Playbook* and *D/4H/1H Bias Grid*) behind an optional Legacy toggle:
- **Desk (Default Home):** Persistent Global Telemetry Strip, 4-cell CAD/R KPI ribbon, Open Positions Tape with inline `BE` / `50%` / `SL` / `CLOSE`, collapsible Pre-Trade Checklist, and Recent/Refused Signals.
- **Trade View (Full Sheet):** Interactive candlestick chart with entry, stepped stop-loss trajectory, target, and exit; MFE/MAE giveback metrics; Order Management Dock; and Stop-Modification Audit Trail.
- **Edge (Analysis + Journal):** Equity curve in R (Live vs Paper), Strategy Scoreboard with live slippage vs backtest, Leakage Panel (giveback trades, refused signals, hour/day heatmaps), and filterable journal.
- **Risk (Controls + Books + Ops):** Per-strategy risk ceilings (instant-down, TOTP-locked-up), Paper-books manager, `FLATTEN ALL & HALT` kill-switch, Members/Copy-trading & Audit Log, and "Ask" query modal.

### 2. The 5 Key Phone Screens
1. **Live Desk (`Desk`)**
2. **Trade Inspector (`Trade View`)**
3. **Edge & Leakage (`Edge`)**
4. **Risk & Ceilings (`Risk`)**
5. **Ops & Governance (`Ops` sub-view inside Risk)**

### 3. Spotting Trouble in Under 10 Seconds
- **Seconds 0–2:** `LIVE` vs `PAPER` badge + Daily Loss Budget bar (amber at 60%, flashing crimson at 80%).
- **Seconds 2–5:** Bot/OANDA Heartbeat & Reconciliation pill (`● OK 118ms` vs crimson `DESYNC` / stale heartbeat).
- **Seconds 5–8:** Inline position hazard badges (`NO SL`, `WIDE 4.8bp`, `SL < 0.15R`, `17:00 ROLL`, `GIVEBACK`).
- **Seconds 8–10:** Auto-expanding Incident Banner with direct one-tap `INSPECT` / `HALT` remediation.

**Deliverable file:** `desk_mock.html`