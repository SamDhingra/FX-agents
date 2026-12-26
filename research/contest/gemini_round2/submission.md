# OANDA Canada Preregistered Mechanical Trading Strategies (2021–2026)

Designing preregistered strategies for OANDA Canada CFDs over 2021–2026 requires filtering out classic academic anomalies that either fail OANDA's cost structure or decayed post-2020. Specifically, recent empirical replications indicate that unconditional equity last-half-hour momentum turned negative across the S&P 500, Nasdaq 100, and DAX from 2021 through 2026, standalone monthly turn-of-the-month windows lack sufficient trade count and statistical power ($t \approx 0.75$), high-frequency crude-to-CAD lead-lag now clears at sub-minute latency, and multi-day FX carry/momentum strategies lose roughly $500\text{ bps/year}$ per leg to modeled CFD overnight financing.

The four strategies below target structural benchmark fixings, cross-asset auction dislocations, transatlantic cash-close rebalancing, and bond-confirmed macro rate repricings. Each strategy is strictly two-sided or market-neutral (avoiding directional regime bias across the 17 Nov 2023 split), orthogonal to prior failed tests and queued `NA-MOM`, `TSMOM-D`, and `R2K-NDQ-FADE` specs, and flat ahead of `17:00 America/New_York` rollover so overnight CFD financing drag stays at $0.000R$.

---

## Comparison Matrix

| Strategy | Instruments | Timeframe | Mechanism | Est. Trades 2021–2026 | Est. Net $R$ | Spread Cost at $2\times$ in $R$ | Financing Cost in $R$ | Biggest Failure Risk |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. `WMR-FIX-REV`** | `EUR_USD`, `GBP_USD`, `AUD_USD`, `USD_CAD` (max 1/day) | `5m` | Dealer inventory unwind post-16:00 London WM/Reuters FX benchmark fix | ~400 | $\sim +0.13R$ | $\sim 0.085R$ | $0.000R$ | Unscheduled NY macro headline inside `15:30–16:00` London mimicking pre-fix dealer ramp |
| **2. `LBMA-BOND-REV`** | `XAU_USD` (signaled via `USB10Y_USD`, `EUR_USD`) | `1m` | Rate- & FX-orthogonalized `15:00` London LBMA PM gold auction overextension reverting into `13:30` NY COMEX settlement | ~300 | $\sim +0.15R$ | $\sim 0.057R$ | $0.000R$ | Structural break in physical bullion vs. real-yield correlation during sovereign reserve squeezes |
| **3. `XETRA-MOC-PAIR`** | `DE30_EUR` & `US30_USD` (signaled with `EUR_USD`) | `5m` | Beta-neutral transatlantic pair convergence after Xetra `17:30` Berlin closing-auction MOC imbalance | ~520 (260 pairs) | $\sim +0.065R$ / leg ($+0.13R$ / pair) | $\sim 0.021R$ / leg | $0.000R$ | Idiosyncratic European evening geopolitical shock decoupling Eurex FDAX from Wall Street |
| **4. `MACRO-YIELD-DRIFT`** | `USD_JPY` (signaled via `USB10Y_USD` + Macro Calendar) | `5m` | Institutional bond/FX reallocation drift following joint 10Y Treasury + JPY shock on scheduled US macro prints | ~230 | $\sim +0.18R$ | $\sim 0.040R$ | $0.000R$ | BoJ Ministry of Finance verbal or physical FX intervention abruptly reversing NY yield-driven trends |

---

## Strategy 1: Conditional WM/Reuters 16:00 London Fix Liquidity-Provision Reversal (`WMR-FIX-REV`)

- **Name:** `WMR-FIX-REV`
- **Instrument(s) and timeframe:** `EUR_USD`, `GBP_USD`, `AUD_USD`, `USD_CAD` on `5-minute` UTC bars (`EUR_USD` in hand; export `GBP_USD`, `AUD_USD`, `USD_CAD` 5m from OANDA). At most one instrument is traded on any London date.
- **Mechanism (who is forced to trade, why it persists after $2\times$ OANDA spread, and why it survives both 2021–2023 and 2024–2026):** Passive international equity/bond index funds, ETFs, and corporate treasuries submit price-insensitive "at-the-fix" orders ahead of the `15:57:30–16:02:30 Europe/London` WM/Reuters benchmark calculation window to achieve zero tracking error against benchmark valuations. FX dealer banks absorb this one-sided imbalance and pre-hedge inventory in the 90 minutes leading into `16:00 Europe/London` (where GBP and EUR spot volumes spike $3\times$ to $6\times$ normal levels), pushing spot prices past fundamental equilibrium before unwinding inventory once the fix window closes. Because conditional post-fix reversals in high-imbalance states typically span $6\text{--}15+\text{ bps}$ while OANDA G4 spreads during the London–NY overlap average $\sim 1.45\text{ bps}$ ($\sim 2.90\text{ bps}$ at $2\times$ spread), net expectancy remains comfortably positive at $2\times$ spread. Conditioning symmetrically on two-sided USD pre-fix ramps (requiring late `15:30–16:05` acceleration and cross-pair USD agreement) allows the strategy to trade both USD-buying and USD-selling fix imbalances; moreover, Krohn, Mueller, and Whelan (2024) show that WMR fix reversals strengthen during elevated FX volatility, aiding performance across both the 2021–2023 rate-hike volatility regime and the 2024–2026 cycle.
- **Entry (exact; IANA timezone; exact bar close/open; order type):** Convert OANDA bar-open UTC timestamps to `Europe/London`. On each weekday $d$, using strictly completed 5-minute bars `[14:30, ..., 16:00]` (where bar `16:00` closes at `16:05:00 Europe/London`, 2.5 minutes after the `16:02:30` WMR fix closes), compute each pair's 95-minute mid-price log return $r_{95,i} = \ln(\text{mid\_c}[16{:}00] / \text{mid\_o}[14{:}30])$ and final 35-minute log return $r_{35,i} = \ln(\text{mid\_c}[16{:}00] / \text{mid\_o}[15{:}30])$. Standardize $Z_i = r_{95,i} / \text{std20}_i$ (where $\text{std20}_i$ is the trailing 20-session sample standard deviation of $r_{95,i}$ over $[d-20, d-1]$), and orient into USD terms ($Z_{\text{usd},i} = -Z_i$ for `EUR_USD, GBP_USD, AUD_USD`; $Z_{\text{usd},i} = +Z_i$ for `USD_CAD`). Select $i^* = \arg\max_i |Z_{\text{usd},i}|$. If all filters pass, enter a **market order** on $i^*$ at **`16:05:00 Europe/London`** bar open (`ask_o` for `"long"`, `bid_o` for `"short"`), fading $r_{95,i^*}$ (`"short"` if $r_{95,i^*} > 0$; `"long"` if $r_{95,i^*} < 0$).
- **Stop (exact price or rule):** Let $M_{i^*}$ be the trailing 20-session ($[d-20, d-1]$) median post-fix fractional excursion $(\max(\text{mid\_h}[16{:}05..17{:}55]) - \min(\text{mid\_l}[16{:}05..17{:}55])) / \text{mid\_c}[16{:}00]$. Define fractional stop distance $d_{\text{stop}} = \text{clip}(1.50 \cdot M_{i^*}, 0.0025, 0.0080)$. For `"long"`, $\text{stop} = \text{ask\_c}[16{:}00] \cdot (1.0 - d_{\text{stop}})$ (triggered if any subsequent bar's $\text{bid\_l} \le \text{stop}$); for `"short"`, $\text{stop} = \text{bid\_c}[16{:}00] \cdot (1.0 + d_{\text{stop}})$ (triggered if any subsequent bar's $\text{ask\_h} \ge \text{stop}$).
- **Exit (exact; target, time, or condition):** Market order exit at **`18:00:00 Europe/London`** bar open (`bid_o` for long, `ask_o` for short), unless stopped out earlier at `stop`. No profit target or trailing tweak.
- **Filters (exact; no discretion; include valid-session & spread guards):**
  1. **Valid session & bar completeness:** Weekday Monday–Friday in `Europe/London`; all 19 pre-fix 5-minute bars (`14:30` through `16:00`) must be present for all 4 pairs, and the `16:05` entry bar must exist on $i^*$.
  2. **Endogenous holiday / liquidity guard:** Sum of `volume` (tick count) across `[14:30..16:00]` on $i^*$ must be $\ge 0.40 \times$ its trailing 20-session median $[d-20, d-1]$.
  3. **Spread guard:** Closing spread $(\text{ask\_c}[16{:}00] - \text{bid\_c}[16{:}00]) / \text{mid\_c}[16{:}00]$ on $i^*$ must be $\le 1.50 \times$ its trailing 20-session median `16:00` fractional spread AND $\le 0.00035$ ($3.5\text{ bps}$).
  4. **Displacement & late-fix acceleration:** $|Z_{\text{usd},i^*}| \ge 1.10$, $\text{sign}(r_{35,i^*}) == \text{sign}(r_{95,i^*})$, and $|r_{35,i^*}| \ge 0.35 \cdot |r_{95,i^*}|$.
  5. **Broad USD fix confirmation:** At least $2$ of the 4 pairs satisfy $\text{sign}(Z_{\text{usd},j}) == \text{sign}(Z_{\text{usd},i^*})$ and $|Z_{\text{usd},j}| \ge 0.50$.
- **Control(s) (strict matched control it must beat):**
  1. *Time-shifted placebo:* Identical code and filters shifted $-3\text{ hours}$ (`entry 13:05 → exit 15:00 Europe/London`) and $+2\text{ hours}$ (`entry 18:05 → exit 20:00 Europe/London`), outside the WMR fixing window.
  2. *Sign-shuffled control:* Exact same `entry_time`, `instrument`, $d_{\text{stop}}$, and `18:00 Europe/London` exit with 1,000-draw Rademacher ($\pm 1$) random side flips.
- **Expected trades (2021–2026) & Statistical Power check:** Estimated $380\text{--}430$ trades across $\sim 1,480$ weekdays (at most 1 trade/day across $\sim 230+$ distinct 5-trading-day bootstrap blocks, avoiding multi-pair same-day correlation clustering). Because the 115-minute time exit resolves $\sim 90\%$ of trades inside the $1R$ disaster stop, trade-level $\sigma_R$ is compressed to $\sim 0.54R$. At $+0.13R$ mean net return across $400$ independent daily trades, $t \approx (0.13 / 0.54) \cdot \sqrt{400} \approx 4.81$ (estimated annualized net Sharpe $\sim 1.30$, clearing the $\sim 0.82$ threshold).
- **Expected average $R$, assumed OANDA spread, $2\times$ spread cost in $R$, and financing drag in $R$:**
  - Expected average net $R$ ($1\times$ spread): $\sim +0.13R$ ($\sim +0.087R$ at $2\times$ spread).
  - Assumed $1\times$ OANDA spread (`16:05–18:00 London`): $\sim 1.45\text{ bps}$ basket-weighted (`EUR_USD` $\sim 1.3\text{ bps}$, `GBP_USD` $\sim 1.3\text{ bps}$, `USD_CAD` $\sim 1.3\text{ bps}$, `AUD_USD` $\sim 2.0\text{ bps}$) vs. typical $1R \approx 34\text{ bps}$ ($1\times \text{spread} \approx 0.043R$).
  - $2\times$ spread cost in $R$: $\sim 0.085R$ ($2.90\text{ bps} / 34\text{ bps}$).
  - Financing drag in $R$: $0.000R$ (`18:00 Europe/London` corresponds to `12:00–14:00 America/New_York` across all DST states, closing 3 to 5 hours prior to `17:00 America/New_York`).
- **References (papers/books, if any):**
  - Krohn, I., Mueller, P., & Whelan, P. (2024). *Foreign Exchange Fixings and Returns around the Clock*. Journal of Finance, 79(1), 541–578.
  - Melvin, M., & Prins, J. (2015). *Equity Hedging and Exchange Rates at the London 4 p.m. Fix*. Journal of Financial Markets, 22, 50–72.
  - Breedon, F., & Ranaldo, A. (2013). *Intraday Patterns in FX Returns and Order Flow*. Journal of Money, Credit and Banking, 45(5), 953–965.
- **Every parameter, fixed (list all; no ranges, no "tune later"):**
  - `PAIRS = ("EUR_USD", "GBP_USD", "AUD_USD", "USD_CAD")`
  - `TZ = "Europe/London"`
  - `BAR_MINUTES = 5`
  - `PREFIX_START_HM = (14, 30)`
  - `LATE_START_HM = (15, 30)`
  - `LAST_PREFIX_BAR_HM = (16, 0)`
  - `ENTRY_HM = (16, 5)`
  - `EXIT_HM = (18, 0)`
  - `EXPECTED_PREFIX_BARS = 19`
  - `LOOKBACK_DAYS = 20`
  - `MIN_LOOKBACK_DAYS = 15`
  - `Z_ENTRY_MIN = 1.10`
  - `LATE_SHARE_MIN = 0.35`
  - `BREADTH_MIN_COUNT = 2`
  - `BREADTH_Z_MIN = 0.50`
  - `VOL_GUARD_MULT = 0.40`
  - `SPREAD_GUARD_MULT = 1.50`
  - `SPREAD_ABS_MAX = 0.00035`
  - `STOP_RANGE_MULT = 1.50`
  - `STOP_FLOOR = 0.0025`
  - `STOP_CAP = 0.0080`
- **Python reference:** Provided in standalone file `wmr_fix_rev.py`.

---

## Strategy 2: Rate- & FX-Orthogonalized LBMA 15:00 Gold Auction Dislocation Reversal (`LBMA-BOND-REV`)

- **Name:** `LBMA-BOND-REV`
- **Instrument(s) and timeframe:** `XAU_USD` traded on `1-minute` UTC bars (already in hand); `USB10Y_USD` and `EUR_USD` `1-minute` UTC bars (exportable on demand from OANDA) used strictly as zero-cost mid-price conditioning inputs.
- **Mechanism (who is forced to trade, why it persists after $2\times$ OANDA spread, and why it survives both 2021–2023 and 2024–2026):** Physical bullion banks, mining producer hedgers, central bank execution desks, and gold ETF authorized participants execute wholesale physical and benchmark orders tied to ICE Benchmark Administration's daily `15:00 Europe/London` LBMA PM Gold Price electronic auction. Caminschi and Heaney (2014) and Nilsson (2015) document systematic pre-auction price pressure and volume surges ahead of `15:00 Europe/London` followed by post-auction mean reversion. Price-only gold breakout fades fail because half of intraday gold moves reflect genuine shifts in US real yields and the US dollar. By orthogonalizing `XAU_USD`'s `13:45 → 15:05 Europe/London` return (starting after `08:30 America/New_York` macro spikes have settled) against contemporaneous `USB10Y_USD` (US 10Y T-Note) and `EUR_USD` standardized moves ($Z_{\text{resid}} = Z_{\text{XAU}} - 0.50 \cdot Z_{\text{BOND}} - 0.50 \cdot Z_{\text{EUR}}$), the strategy isolates pure bullion-specific auction order imbalance and rides COMEX futures arbitrage convergence into the `13:30 America/New_York` COMEX GC daily settlement. During peak London–NY overlap hours, OANDA's `XAU_USD` spread averages $\sim 1.60\text{ bps}$ ($\sim 3.20\text{ bps}$ at $2\times$ spread) against $\sim 10+\text{ bps}$ gross cross-asset convergence and a $\sim 56\text{ bps}$ $1R$ stop. Because $Z_{\text{resid}}$ strips out 2022 rate-hike shocks (when falling `USB10Y_USD` justified lower gold) and trades two-sided physical auction overextensions and producer-hedging dips alike, it adapts cleanly across both the 2021–2023 chop and the 2024–2026 bull trend.
- **Entry (exact; IANA timezone; exact bar close/open; order type):** On each weekday $d$ in `Europe/London`, over strictly completed 1-minute bars `[13:45, ..., 15:04]` ($80$ minutes ending at `15:05:00 Europe/London`, after the `15:00` LBMA PM auction clears), compute log mid-price returns $r_{\text{xau}}$, $r_{\text{bond}}$, $r_{\text{eur}}$ from `mid_o[13:45]` to `mid_c[15:04]`, plus final 30-minute gold return $r_{\text{xau30}} = \ln(\text{mid\_c}[15{:}04] / \text{mid\_o}[14{:}35])$. Normalize each 80-minute return by its trailing 20-session ($[d-20, d-1]$) standard deviation to obtain $Z_{\text{XAU}}$, $Z_{\text{BOND}}$, $Z_{\text{EUR}}$, and compute $Z_{\text{resid}} = Z_{\text{XAU}} - 0.50 \cdot Z_{\text{BOND}} - 0.50 \cdot Z_{\text{EUR}}$. If all filters hold, submit a **market order** on `XAU_USD` at **`15:05:00 Europe/London`** bar open (`ask_o` for `"long"`, `bid_o` for `"short"`), fading $Z_{\text{resid}}$ (`"short"` if $Z_{\text{resid}} > 0$; `"long"` if $Z_{\text{resid}} < 0$).
- **Stop (exact price or rule):** Let $M_{\text{xau}}$ be the trailing 20-session ($[d-20, d-1]$) median fractional range $(\max(\text{mid\_h}) - \min(\text{mid\_l})) / \text{mid\_c}[15{:}04]$ of `XAU_USD` over `[15:05 Europe/London, 13:30 America/New_York)`. Set $d_{\text{stop}} = \text{clip}(1.40 \cdot M_{\text{xau}}, 0.0040, 0.0120)$. For `"long"`, $\text{stop} = \text{ask\_c}[15{:}04] \cdot (1.0 - d_{\text{stop}})$; for `"short"`, $\text{stop} = \text{bid\_c}[15{:}04] \cdot (1.0 + d_{\text{stop}})$.
- **Exit (exact; target, time, or condition):** Market order exit at **`13:30:00 America/New_York`** bar open (COMEX Gold Futures regular settlement; corresponds to `18:30 Europe/London` normally and `17:30 Europe/London` during the 3-week US/UK DST offset—strictly $2.4$ to $3.4$ hours after entry), or earlier if `stop` is touched.
- **Filters (exact; no discretion; include valid-session & spread guards):**
  1. **Valid session & bar completeness:** Weekday in both `Europe/London` and `America/New_York`; at least $72$ of $80$ 1-minute bars present in `[13:45..15:04] Europe/London` across all 3 instruments, including exact `13:45`, `14:35`, and `15:04` bars, plus `15:05 Europe/London` entry bar on `XAU_USD`.
  2. **Endogenous holiday / liquidity guard:** Cumulative `XAU_USD` tick `volume` over `[13:45..15:04]` $\ge 0.40 \times$ trailing 20-session median, AND `USB10Y_USD` tick `volume` over `[13:45..15:04]` $\ge 0.35 \times$ trailing 20-session median (ensures both London bullion and US Treasury cash/futures markets are open—automatically skipping US bond holidays and UK bank holidays).
  3. **Spread guard:** `XAU_USD` fractional spread $(\text{ask\_c}[15{:}04] - \text{bid\_c}[15{:}04]) / \text{mid\_c}[15{:}04] \le 1.50 \times$ trailing 20-session median `15:04` spread AND $\le 0.00040$ ($4.0\text{ bps}$).
  4. **Orthogonalized dislocation & auction ramp:** $|Z_{\text{resid}}| \ge 1.15$, $|Z_{\text{XAU}}| \ge 0.85$, $\text{sign}(Z_{\text{resid}}) == \text{sign}(Z_{\text{XAU}})$, $\text{sign}(r_{\text{xau30}}) == \text{sign}(r_{\text{xau}})$, and $|r_{\text{xau30}}| \ge 0.30 \cdot |r_{\text{xau}}|$.
  5. **Extreme bond-shock veto:** $|Z_{\text{BOND}}| \le 2.50$.
- **Control(s) (strict matched control it must beat):**
  1. *Unconditioned raw gold fade placebo:* Replace $Z_{\text{resid}}$ with raw $Z_{\text{XAU}}$ at the exact same quantile/trade frequency (directly tests whether `USB10Y_USD` + `EUR_USD` orthogonalization provides genuine structural edge over raw gold fading).
  2. *Non-fixing time placebo:* Identical cross-asset rule evaluated 2 hours later (`17:05 Europe/London → 15:30 America/New_York`).
- **Expected trades (2021–2026) & Statistical Power check:** Estimated $280\text{--}330$ trades across $\sim 195+$ independent 5-trading-day blocks. With time-exit variance compression ($\sigma_R \approx 0.58R$) and estimated $+0.15R$ net mean return across $\sim 300$ trades, $t \approx (0.15 / 0.58) \cdot \sqrt{300} \approx 4.48$ (estimated annualized net Sharpe $\sim 1.15$).
- **Expected average $R$, assumed OANDA spread, $2\times$ spread cost in $R$, and financing drag in $R$:**
  - Expected average net $R$ ($1\times$ spread): $\sim +0.15R$ ($\sim +0.121R$ at $2\times$ spread).
  - Assumed $1\times$ OANDA `XAU_USD` spread (`15:05 London → 13:30 NY` overlap): $\sim 1.60\text{ bps}$ (`USB10Y_USD` and `EUR_USD` are signal-only, $0\text{ bps}$ execution cost) vs. typical $1R \approx 56\text{ bps}$ ($1\times \text{spread} \approx 0.029R$).
  - $2\times$ spread cost in $R$: $\sim 0.057R$ ($3.20\text{ bps} / 56\text{ bps}$).
  - Financing drag in $R$: $0.000R$ (exits at `13:30 America/New_York`, 3.5 hours ahead of `17:00 America/New_York`).
- **References (papers/books, if any):**
  - Caminschi, A., & Heaney, R. (2014). *Fixing a Leaky Fixing: Short-Term Market Reactions to the London PM Gold Price Fixing*. Journal of Futures Markets, 34(11), 1003–1039.
  - Nilsson, M. (2015) / *Fixing the Fix for Silver and Gold* (2020), documenting persistent pre-fix pressure and post-15:00 London recovery after the March 2015 IBA electronic auction transition.
- **Every parameter, fixed (list all; no ranges, no "tune later"):**
  - `TRADED_INST = "XAU_USD"`
  - `SIGNAL_INSTS = ("USB10Y_USD", "EUR_USD")`
  - `ENTRY_TZ = "Europe/London"`
  - `EXIT_TZ = "America/New_York"`
  - `BAR_MINUTES = 1`
  - `WINDOW_START_HM_LON = (13, 45)`
  - `LATE_START_HM_LON = (14, 35)`
  - `WINDOW_END_BAR_HM_LON = (15, 4)`
  - `ENTRY_HM_LON = (15, 5)`
  - `EXIT_HM_NY = (13, 30)`
  - `MIN_BARS_IN_80M = 72`
  - `LOOKBACK_DAYS = 20`
  - `MIN_LOOKBACK_DAYS = 15`
  - `BETA_BOND = 0.50`
  - `BETA_EUR = 0.50`
  - `Z_RESID_MIN = 1.15`
  - `Z_XAU_MIN = 0.85`
  - `Z_BOND_MAX = 2.50`
  - `LATE_SHARE_MIN = 0.30`
  - `XAU_VOL_GUARD_MULT = 0.40`
  - `BOND_VOL_GUARD_MULT = 0.35`
  - `SPREAD_GUARD_MULT = 1.50`
  - `SPREAD_ABS_MAX = 0.00040`
  - `STOP_RANGE_MULT = 1.40`
  - `STOP_FLOOR = 0.0040`
  - `STOP_CAP = 0.0120`
- **Python reference:** Provided in standalone file `lbma_bond_rev.py`.

---

## Strategy 3: Transatlantic Cash-Close MOC Dislocation Pair Arbitrage (`XETRA-MOC-PAIR`)

- **Name:** `XETRA-MOC-PAIR`
- **Instrument(s) and timeframe:** `DE30_EUR` and `US30_USD` traded simultaneously as volatility-matched opposite legs on `5-minute` UTC bars (`US30_USD` 1m resampled to 5m already in hand; export `DE30_EUR` 5m from OANDA); `EUR_USD` `5-minute` bars (already in hand) used as an FX-shock filter.
- **Mechanism (who is forced to trade, why it persists after $2\times$ OANDA spread, and why it survives both 2021–2023 and 2024–2026):** During the 2-hour transatlantic equity cash overlap culminating in Xetra's `17:30–17:35 Europe/Berlin` closing auction, European institutional mandates, pension funds, and DAX/EuroStoxx ETF desks must complete all daily cash creations, redemptions, and Market-On-Close (MOC) country allocations before Frankfurt closes. Domestic MOC imbalances frequently push `DE30_EUR` $\ge 1.25\text{ SD}$ out of line with industrial-weighted US large-cap equities (`US30_USD`). At `17:35 Europe/Berlin`, European cash order flow halts, while Eurex DAX futures (`DE30_EUR`) continue trading electronically until `22:00 Europe/Berlin` alongside NYSE afternoon hours. Eurex market makers unwind closing-auction inventory against US index futures over the US afternoon (`17:35 Berlin → min(21:50 Berlin, 15:50 NY)`). Because OANDA spreads during US afternoon / Eurex evening hours average $\sim 1.05\text{ bps}$ on `DE30_EUR` and $\sim 0.75\text{ bps}$ on `US30_USD` ($\sim 0.90\text{ bps}$ per leg, or $\sim 1.80\text{ bps}$ at $2\times$ spread), spread cost is roughly $0.021R$ per leg at $2\times$ spread. Simultaneously entering one long leg and one volatility-matched short leg neutralizes global equity market beta, allowing the pair to survive both the 2022 global bear market and the 2024–2026 equity bull trend while cutting 5-trading-day block-bootstrap variance by more than half.
- **Entry (exact; IANA timezone; exact bar close/open; order type):** On each weekday $d$ in `Europe/Berlin`, using strictly completed 5-minute bars `[15:30, ..., 17:30]` ($25$ bars spanning `[15:30:00, 17:35:00) Europe/Berlin`, covering the transatlantic cash overlap through the Xetra closing auction), compute 125-minute log mid-price returns $r_{\text{de}}$, $r_{\text{us}}$, $r_{\text{fx}}$ (`mid_o[15:30]` to `mid_c[17:30]`) and final 35-minute closing-auction ramp returns $r_{35,\text{de}}$, $r_{35,\text{us}}$ (`mid_o[17:00]` to `mid_c[17:30]`). Standardize by trailing 20-session ($[d-20, d-1]$) standard deviations $\text{std}_{\text{de}}$, $\text{std}_{\text{us}}$, $\text{std}_{\text{fx}}$: $Z_{\text{de}} = r_{\text{de}} / \text{std}_{\text{de}}$, $Z_{\text{us}} = r_{\text{us}} / \text{std}_{\text{us}}$, $Z_{\text{fx}} = r_{\text{fx}} / \text{std}_{\text{fx}}$, $D = Z_{\text{de}} - Z_{\text{us}}$, and $D_{35} = (r_{35,\text{de}} / \text{std}_{\text{de}}) - (r_{35,\text{us}} / \text{std}_{\text{us}})$. If all filters pass, emit **two simultaneous market orders** at **`17:35:00 Europe/Berlin`** bar open:
  - If $D \ge +1.25$: `"short"` `DE30_EUR` (at `bid_o`) and `"long"` `US30_USD` (at `ask_o`).
  - If $D \le -1.25$: `"long"` `DE30_EUR` (at `ask_o`) and `"short"` `US30_USD` (at `bid_o`).
- **Stop (exact price or rule):** For each leg $k \in \{\text{DE30\_EUR}, \text{US30\_USD}\}$, let $M_k$ be that instrument's trailing 20-session ($[d-20, d-1]$) median fractional range $(\max(\text{mid\_h}) - \min(\text{mid\_l})) / \text{mid\_c}[17{:}30]$ over `[17:35 Europe/Berlin, exit)`. Set $d_{\text{stop},k} = \text{clip}(2.00 \cdot M_k, 0.0060, 0.0180)$ (using $2.00\times$ range prevents premature single-leg unhedging while strictly capping each row's $1R$ tail risk). Anchor long stop at $\text{ask\_c}[17{:}30] \cdot (1.0 - d_{\text{stop},k})$ and short stop at $\text{bid\_c}[17{:}30] \cdot (1.0 + d_{\text{stop},k})$.
- **Exit (exact; target, time, or condition):** Market order exit on both legs at **`min(21:50:00 Europe/Berlin, 15:50:00 America/New_York)`** bar open (ensuring both Eurex FDAX and NYSE cash markets remain open during the entire hold across all US/Europe DST regimes, and flattening at least 70 minutes before `17:00 America/New_York`), or earlier on an individual leg if its $1R$ stop triggers.
- **Filters (exact; no discretion; include valid-session & spread guards):**
  1. **Valid session & bar completeness:** Weekday in both `Europe/Berlin` and `America/New_York`; all $25$ 5-minute bars in `[15:30..17:30] Europe/Berlin` present on `DE30_EUR`, `US30_USD`, and `EUR_USD`, plus `17:35 Europe/Berlin` entry bar present on both equity indices.
  2. **Endogenous holiday / liquidity guard:** Cumulative tick `volume` over `[15:30..17:30] Europe/Berlin` on *both* `DE30_EUR` and `US30_USD` must be $\ge 0.40 \times$ their respective trailing 20-session medians (automatically drops German Xetra holidays AND US NYSE holidays/early closes without external calendars).
  3. **Spread guard:** At `17:30` bar close, fractional spread on *both* `DE30_EUR` and `US30_USD` must be $\le 1.50 \times$ their trailing 20-session median `17:30` spread AND $\le 0.00025$ ($2.5\text{ bps}$).
  4. **MOC divergence & auction push:** $|D| \ge 1.25$, $\text{sign}(D_{35}) == \text{sign}(D)$, and $|D_{35}| \ge 0.30 \cdot |D|$.
  5. **FX translation shock veto:** $|Z_{\text{fx}}| \le 2.00$ (skips macro/ECB currency shock sessions where sharp EUR repricing drives fundamental DAX-vs-US exporter divergence).
- **Control(s) (strict matched control it must beat):**
  1. *Pre-close overlap placebo:* Same pair-divergence rule triggered 2 hours earlier (`15:35 → 17:30 Europe/Berlin`, while European MOC cash orders are still pushing rather than unwinding).
  2. *Leg-sign permutation control:* Randomly swap which leg is long vs. short on the exact same trigger dates and timestamps.
- **Expected trades (2021–2026) & Statistical Power check:** Estimated $\sim 260$ trigger afternoons $\times 2$ legs $= \sim 520$ trades across $\sim 185+$ distinct 5-trading-day blocks. Because `DE30_EUR` and `US30_USD` share $\sim 0.80$ intraday correlation during US afternoon hours, opposite-signed volatility-matched legs compress the per-pair average $R$ standard deviation to $\sigma_{\text{pair\_avg}} \approx 0.16\text{--}0.22R$ (directly exploiting Rule 5's compressed-variance pathway). At $+0.065R$ net per leg ($+0.130R$ combined per pair-day) over $260$ pair-days, $t \approx (0.065 / 0.20) \cdot \sqrt{260} \approx 5.24$ (estimated annualized net Sharpe $\sim 1.40$).
- **Expected average $R$, assumed OANDA spread, $2\times$ spread cost in $R$, and financing drag in $R$:**
  - Expected average net $R$ ($1\times$ spread): $\sim +0.065R$ per leg / $\sim +0.130R$ per pair-day ($\sim +0.055R$ per leg at $2\times$ spread).
  - Assumed $1\times$ OANDA spread (`17:35–21:50 Berlin`): `DE30_EUR` $\sim 1.05\text{ bps}$, `US30_USD` $\sim 0.75\text{ bps}$ ($\sim 0.90\text{ bps}$ leg average) vs. typical $1R \approx 88\text{ bps}$ ($1\times \text{spread} \approx 0.010R$ per leg).
  - $2\times$ spread cost in $R$: $\sim 0.021R$ per leg ($1.80\text{ bps} / 88\text{ bps}$).
  - Financing drag in $R$: $0.000R$ (exits no later than `15:50 America/New_York`).
- **References (papers/books, if any):**
  - Baltussen, G., Da, Z., Lammers, S., & Martens, M. (2021). *Hedging Demand and Market Intraday Momentum*. Journal of Financial Economics, 142(1), 377–403 (documenting FDAX `08:00–22:00` trading structure and post-close reversal of end-of-day hedging pressure).
  - Xetra intraday/closing auction volume structure (`09:00–17:30 CET` continuous trading followed by `17:30 CET` closing auction).
- **Every parameter, fixed (list all; no ranges, no "tune later"):**
  - `TRADED_PAIR = ("DE30_EUR", "US30_USD")`
  - `FX_INST = "EUR_USD"`
  - `ANCHOR_TZ = "Europe/Berlin"`
  - `US_TZ = "America/New_York"`
  - `BAR_MINUTES = 5`
  - `OVERLAP_START_HM_BER = (15, 30)`
  - `AUCTION_RAMP_HM_BER = (17, 0)`
  - `LAST_PRE_BAR_HM_BER = (17, 30)`
  - `ENTRY_HM_BER = (17, 35)`
  - `MAX_EXIT_HM_BER = (21, 50)`
  - `MAX_EXIT_HM_NY = (15, 50)`
  - `EXPECTED_OVERLAP_BARS = 25`
  - `LOOKBACK_DAYS = 20`
  - `MIN_LOOKBACK_DAYS = 15`
  - `DISP_Z_MIN = 1.25`
  - `LATE_PUSH_SHARE_MIN = 0.30`
  - `FX_Z_MAX = 2.00`
  - `VOL_GUARD_MULT = 0.40`
  - `SPREAD_GUARD_MULT = 1.50`
  - `SPREAD_ABS_MAX = 0.00025`
  - `STOP_RANGE_MULT = 2.00`
  - `STOP_FLOOR = 0.0060`
  - `STOP_CAP = 0.0180`
- **Python reference:** Provided in standalone file `xetra_moc_pair.py`.

---

## Strategy 4: Bond-Confirmed Scheduled US Macro Rate-Shock Continuation (`MACRO-YIELD-DRIFT`)

- **Name:** `MACRO-YIELD-DRIFT`
- **Instrument(s) and timeframe:** `USD_JPY` traded on `5-minute` UTC bars (already in hand); `USB10Y_USD` `5-minute` UTC bars (exportable on demand from OANDA) + **Scheduled US Economic Calendar release timestamps** (`08:30`, `10:00`, and `14:00 America/New_York`, passed as UTC timestamps—zero headline text used).
- **Mechanism (who is forced to trade, why it persists after $2\times$ OANDA spread, and why it survives both 2021–2023 and 2024–2026):** While spot FX often impounds minor isolated news within 5 minutes, major scheduled US macro surprises (`08:30` CPI/NFP/PPI/Retail Sales/PCE/GDP/Claims, `10:00` ISM/JOLTS/Confidence, `14:00` FOMC) that forcefully reprice the **10-year US Treasury curve (`USB10Y_USD`)** trigger multi-hour secondary institutional flows: inelastic fixed-income mutual fund and mortgage-convexity hedging (Brooks, Katz & Lustig 2018), CTA yield-curve rebalancing, and Japanese life-insurer / cross-currency basis FX hedge adjustments during New York institutional hours. Rather than paying wider spreads on `USB10Y_USD` ($\sim 3.2\text{ bps}$) or trading during the chaotic `[T_macro, T_macro + 15m)` spread spike, we wait 15 minutes (`T_macro + 15m`) for spreads to normalize, verify a joint `USB10Y_USD` + `USD_JPY` rate-differential co-jump that has retained $\ge 65\%$ of its initial excursion, and execute solely on `USD_JPY`—OANDA's tightest instrument in basis points ($\sim 0.95\text{ bps}$ at $1\times$ spread; $\sim 1.90\text{ bps}$ at $2\times$ spread). Because the signal is symmetric (long `USD_JPY` when `USB10Y_USD` drops on hawkish shocks; short `USD_JPY` when `USB10Y_USD` rallies on dovish shocks), it captures both the 2021–2023 inflation/rate-hike shocks and the two-way 2024–2026 disinflation/rate-cut and BoJ/Fed divergence swings—while providing directional momentum diversification when Strategies 1–3 stand aside.
- **Entry (exact; IANA timezone; exact bar close/open; order type):** For each scheduled US macro release timestamp $T_{\text{macro}}$ aligned to `08:30:00`, `10:00:00`, or `14:00:00 America/New_York` (Mon–Fri), inspect the four strictly completed 5-minute bars `[T_macro - 5m, T_macro, T_macro + 5m, T_macro + 10m]` spanning `[T_macro - 5m, T_macro + 15m)`. Compute 20-minute log mid-price returns $r_{\text{bond}} = \ln(\text{mid\_c}[T_{\text{macro}} + 10\text{m}] / \text{mid\_o}[T_{\text{macro}} - 5\text{m}])$ on `USB10Y_USD` and $r_{\text{jpy}} = \ln(\text{mid\_c}[T_{\text{macro}} + 10\text{m}] / \text{mid\_o}[T_{\text{macro}} - 5\text{m}])$ on `USD_JPY`. Scale each by $1.4826 \cdot \text{MAD}_{20\text{d}}$ (robust MAD-scaled standard deviation of the same 20-minute time-of-day slot across $[d-20, d-1]$, preventing prior outlier CPI prints from inflating the denominator) to obtain $Z_{\text{bond}}$ and $Z_{\text{jpy}}$. If all filters hold and no earlier trade from that NY date is open, enter a **market order** on `USD_JPY` at **`T_macro + 15 minutes`** bar open (`08:45`, `10:15`, or `14:15 America/New_York`): `"long"` if $Z_{\text{bond}} \le -1.50$ and $Z_{\text{jpy}} \ge +1.10$; `"short"` if $Z_{\text{bond}} \ge +1.50$ and $Z_{\text{jpy}} \le -1.10$.
- **Stop (exact price or rule):** Structural impulse-origin invalidation stop: set fractional stop distance $d_{\text{stop}} = \text{clip}(1.10 \cdot |r_{\text{jpy}}|, 0.0030, 0.0090)$ (if `USD_JPY` retraces $110\%$ of the initial macro shock back past its $T_{\text{macro}} - 5\text{m}$ pre-release level, the macro drift thesis is invalidated). For `"long"`, $\text{stop} = \text{ask\_c}[T_{\text{macro}} + 10\text{m}] \cdot (1.0 - d_{\text{stop}})$; for `"short"`, $\text{stop} = \text{bid\_c}[T_{\text{macro}} + 10\text{m}] \cdot (1.0 + d_{\text{stop}})$.
- **Exit (exact; target, time, or condition):** Market order exit at **`16:30:00 America/New_York`** bar open (30 minutes prior to `17:00 America/New_York` rollover and spread widening), or earlier if `stop` is hit.
- **Filters (exact; no discretion; include valid-session & spread guards):**
  1. **Valid session & calendar slot:** Weekday in `America/New_York`; $T_{\text{macro}}$ is a scheduled US macro calendar release at `08:30`, `10:00`, or `14:00 America/New_York`; all 4 5-minute bars `[T_macro - 5m .. T_macro + 10m]` exist on both `USD_JPY` and `USB10Y_USD`, plus `T_macro + 15m` entry bar exists on `USD_JPY`.
  2. **One active trade at a time:** At most **1 trade per NY date** (if an `08:45` trade triggers on date $d$, skip `10:15` and `14:15` on date $d$).
  3. **Endogenous holiday / liquidity guard:** 20-minute tick `volume` across `[T_macro - 5m .. T_macro + 10m]` on *both* `USD_JPY` and `USB10Y_USD` must be $\ge 0.50 \times$ their trailing 20-weekday medians for that exact slot.
  4. **Post-print spread normalization guard:** `USD_JPY` closing spread $(\text{ask\_c}[T_{\text{macro}} + 10\text{m}] - \text{bid\_c}[T_{\text{macro}} + 10\text{m}]) / \text{mid\_c}[T_{\text{macro}} + 10\text{m}] \le 1.60 \times$ trailing 20-weekday median spread at that slot AND $\le 0.00022$ ($2.2\text{ bps}$).
  5. **Joint bond-yen shock & $65\%$ retention filter:** $|Z_{\text{bond}}| \ge 1.50$, $|Z_{\text{jpy}}| \ge 1.10$, $\text{sign}(Z_{\text{jpy}}) == -\text{sign}(Z_{\text{bond}})$, and both `USD_JPY` and `USB10Y_USD` retain $\ge 0.65$ of their `[T_macro - 5m .. T_macro + 10m]` peak directional excursion from `mid_o[T_macro - 5m]` at `mid_c[T_macro + 10m]`.
- **Control(s) (strict matched control it must beat):**
  1. *Non-bond-confirmed FX jump placebo:* Same `USD_JPY` $|Z_{\text{jpy}}| \ge 1.10$ and $65\%$ retention rules at `08:45 / 10:15 / 14:15 America/New_York` on days where $|Z_{\text{bond}}| \le 0.75$ (tests whether US Treasury curve confirmation drives the continuation).
  2. *Non-scheduled timestamp placebo:* Identical joint `USB10Y_USD` + `USD_JPY` rule evaluated on non-macro days or at `11:15 America/New_York`.
- **Expected trades (2021–2026) & Statistical Power check:** Across $\sim 950\text{--}1,050$ scheduled US `08:30 / 10:00 / 14:00 America/New_York` calendar slots over 5.75 years, estimated $210\text{--}260$ trades qualify across $\sim 165+$ distinct 5-trading-day blocks (capped at 1 trade/day). With right-skewed trend runners into `16:30 NY` ($\sigma_R \approx 0.72R$) and estimated $+0.18R$ net mean return over $\sim 230$ trades, $t \approx (0.18 / 0.72) \cdot \sqrt{230} \approx 3.79$ (estimated annualized net Sharpe $\sim 1.05$).
- **Expected average $R$, assumed OANDA spread, $2\times$ spread cost in $R$, and financing drag in $R$:**
  - Expected average net $R$ ($1\times$ spread): $\sim +0.18R$ ($\sim +0.160R$ at $2\times$ spread).
  - Assumed $1\times$ OANDA `USD_JPY` spread (`08:45–16:30 NY` after 15m normalization guard): $\sim 0.95\text{ bps}$ ($\sim 1.4\text{ pips}$ at $147$) vs. typical $1R \approx 48\text{ bps}$ ($1\times \text{spread} \approx 0.020R$).
  - $2\times$ spread cost in $R$: $\sim 0.040R$ ($1.90\text{ bps} / 48\text{ bps}$).
  - Financing drag in $R$: $0.000R$ (exits at `16:30 America/New_York`).
- **References (papers/books, if any):**
  - Brooks, J., Katz, M., & Lustig, H. (2018). *Post-FOMC Announcement Drift in U.S. Bond Markets*. NBER Working Paper 25127.
  - Lahaye, J., Laurent, S., & Neely, C. J. (2011) / Andersen, T. G., Bollerslev, T., Diebold, F. X., & Vega, C. (2007). *Jumps, Cojumps and Macro Announcements* across US Treasuries and G10 FX.
- **Every parameter, fixed (list all; no ranges, no "tune later"):**
  - `TRADED_INST = "USD_JPY"`
  - `BOND_INST = "USB10Y_USD"`
  - `TZ = "America/New_York"`
  - `BAR_MINUTES = 5`
  - `ALLOWED_SLOT_HMS = ((8, 30), (10, 0), (14, 0))`
  - `PRE_OFFSET_MIN = -5`
  - `ENTRY_OFFSET_MIN = 15`
  - `EXIT_HM_NY = (16, 30)`
  - `LOOKBACK_DAYS = 20`
  - `MIN_LOOKBACK_DAYS = 15`
  - `MAD_SCALE = 1.4826`
  - `Z_BOND_MIN = 1.50`
  - `Z_JPY_MIN = 1.10`
  - `RETENTION_MIN = 0.65`
  - `VOL_GUARD_MULT = 0.50`
  - `SPREAD_GUARD_MULT = 1.60`
  - `SPREAD_ABS_MAX = 0.00022`
  - `STOP_IMPULSE_MULT = 1.10`
  - `STOP_FLOOR = 0.0030`
  - `STOP_CAP = 0.0090`
  - `MAX_TRADES_PER_NY_DAY = 1`
- **Python reference:** Provided in standalone file `macro_yield_drift.py`.

---

## What Data Would Unlock Even Stronger Edges

Adding four compact, cheap-to-ingest external datasets (none requiring low-latency colocation) would open high-Sharpe structural edges while still executing 100% through your OANDA REST Python bot:

1. **Daily Policy-Rate / OIS / 1M Forward Points for G10 Currencies (FRED / central bank overnight rates):** Because OANDA CFD overnight financing reflects real interest-rate differentials minus OANDA's $\sim 2.5\%$ admin spread, knowing exact daily G10 short-rate differentials (`SOFR, CORRA, ESTR, SONIA, TONAR, RBA, RBNZ`) lets you build **positive-net-carry cross-pair filters** (only taking multi-day swing trades in direct crosses like `AUD_JPY`, `GBP_CHF`, or `USD_MXN` when net OANDA swap after the $2.5\%$ markup is strictly positive, turning overnight financing from a $-5\%/\text{yr}$ headwind into a tailwind).
2. **Daily ETF Shares Outstanding & Creation/Redemption Flows (`GLD`, `IAU`, `SLV`, `SPY`, `QQQ`, `TLT`):** End-of-day ETF share-count changes published each evening directly reveal whether bullion Authorized Participants or fixed-income desks must execute physical/futures creation or redemption hedges at the *next* day's `15:00 Europe/London` LBMA auction or `16:00 Europe/London` WMR fix.
3. **CBOE Volatility Term Structure (`VIX9D`, `VIX`, `VIX3M`, `MOVE`, `GVZ` — free daily/15m history):** Conditioning dealer inventory-reversal strategies (such as US-close-to-European-open liquidity relief or `XETRA-MOC-PAIR`) on `VIX9D / VIX` backwardation isolates sessions when dealer VaR and short-gamma constraints actually bind, substantially increasing per-trade expectancy while cutting sample size noise.
4. **US Treasury Auction Schedule & Offering Sizes (`FiscalData.Treasury.gov` free REST API):** Exact timestamps (`11:30` and `13:00 America/New_York`) and bid-to-cover / tail metrics for 2Y, 5Y, 10Y, and 30Y Treasury auctions unlock intraday post-auction primary-dealer relief rallies on `USB10Y_USD`, `XAU_USD`, and `USD_JPY` without multi-day CFD financing drag.