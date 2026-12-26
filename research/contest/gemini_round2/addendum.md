<table>
<colgroup>
<col style="width: 100%" />
</colgroup>
<thead>
<tr class="header">
<th><p><strong>PRE-REGISTRATION CONFIRMATION &amp; TECHNICAL ADDENDUM</strong></p>
<p>OANDA (Canada) Automated CFD Strategies • Strategy 4 Code Patch, Frozen 2016–2026 US Macro Calendar &amp; Strategy 3 Per-Pair Scoring</p></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

| **Scope:** Strategies 3 & 4 Pre-Freeze | **Calendar Coverage:** 2016–2026 Official Archives | **Status:** Confirmed for Registration |
|----------------------------------------|----------------------------------------------------|----------------------------------------|

**1. Strategy 4 (MACRO-YIELD-DRIFT), Line 115: Confirmed Bug Fix**

**Confirmed:** wb\["ny_hm"\] on the right-hand side of & is an assignment-before-definition bug (raising UnboundLocalError on the first iteration and a misaligned boolean index thereafter) and should be **gb\["ny_hm"\]**.

The corrected window slice inside the for d in common_dates: loop in macro_yield_drift.py is:

<table>
<colgroup>
<col style="width: 100%" />
</colgroup>
<thead>
<tr class="header">
<th><p><strong>Corrected Code Patch — macro_yield_drift.py (Line 115)</strong></p>
<p>for d in common_dates:<br />
gj, gb = jpy_by_d[d], bnd_by_d[d]<br />
wj = gj[(gj["ny_hm"] &gt;= slot_hm - 5) &amp; (gj["ny_hm"] &lt;= slot_hm + 10)]<br />
wb = gb[(gb["ny_hm"] &gt;= slot_hm - 5) &amp; (gb["ny_hm"] &lt;= slot_hm + 10)]<br />
if len(wj) != 4 or len(wb) != 4:<br />
continue</p></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

**2. Frozen US Macro Release List (08:30, 10:00, 14:00 America/New_York, 2016–2026)**

To ensure complete, unbroken **2016–2026** historical coverage from official public records without vendor gaps, freeze the calendar to the **15 official U.S. federal statistical and Federal Reserve releases** below (dates available directly from primary agency archives and mirrored via St. Louis Fed FRED release/dates endpoints). Note that FRED release calendars display timestamps in US Central Time (7:30 am CT = 08:30 America/New_York; 9:00 am CT = 10:00 America/New_York).

*Table lists official embargo times; shutdown-cancelled or rescheduled releases follow the archived publication date and embargo stamp of the issuing agency.*

| **NY Slot** | **Agency** | **Exact Official Release Name**                                                         | **Freq.**  | **Official Source / FRED rid (2016–2026)** |
|-------------|------------|-----------------------------------------------------------------------------------------|------------|--------------------------------------------|
| **08:30**   | BLS        | Employment Situation (Nonfarm Payrolls, Unemployment, Wages)                            | Monthly    | bls.gov archive / FRED rid=50              |
| **08:30**   | BLS        | Consumer Price Index (CPI)                                                              | Monthly    | bls.gov archive / FRED rid=10              |
| **08:30**   | BLS        | Producer Price Index (PPI)                                                              | Monthly    | bls.gov archive / FRED rid=46              |
| **08:30**   | DOL (ETA)  | Unemployment Insurance Weekly Claims Report (Initial Claims)                            | Weekly     | oui.doleta.gov / FRED rid=180              |
| **08:30**   | BEA        | Gross Domestic Product (Advance, Second, and Third Estimates)                           | Monthly    | bea.gov/news/archive / FRED rid=53         |
| **08:30**   | BEA        | Personal Income and Outlays (PCE) — standard 08:30 releases                             | Monthly    | bea.gov/news/archive / FRED rid=54         |
| **08:30**   | Census     | Advance Monthly Sales for Retail and Food Services (exclude annual benchmark revisions) | Monthly    | census.gov/retail / FRED rid=9             |
| **08:30**   | Census     | Advance Report on Durable Goods Manufacturers' Shipments, Inventories, and Orders       | Monthly    | census.gov/manufacturing/m3 / FRED rid=95  |
| **08:30**   | Census     | New Residential Construction (Housing Starts & Building Permits)                        | Monthly    | census.gov/construction/nrc / FRED rid=27  |
| **10:00**   | BLS        | Job Openings and Labor Turnover Survey (JOLTS)                                          | Monthly    | bls.gov/jlt archive / FRED rid=192         |
| **10:00**   | Census     | New Residential Sales (New Home Sales)                                                  | Monthly    | census.gov/construction/nrs / FRED rid=97  |
| **10:00**   | Census     | Manufacturers' Shipments, Inventories, and Orders (Full M3 / Factory Orders)            | Monthly    | census.gov/manufacturing/m3 / FRED rid=239 |
| **10:00**   | Census     | Construction Spending (Value of Construction Put in Place; 10:00 ET releases only)      | Monthly    | census.gov/construction/c30 / FRED rid=229 |
| **10:00**   | BEA        | Personal Income and Outlays (PCE) — 10:00 rescheduled / GDP-collision releases only     | Occasional | bea.gov/news/archive (10:00 a.m. embargo)  |
| **14:00**   | Fed        | Scheduled FOMC Policy Statement / Rate Decision (8/yr; exclude emergency actions)       | 8 / year   | federalreserve.gov/.../fomccalendars.htm   |
| **14:00**   | Fed        | FOMC Meeting Minutes (8/yr, released 3 weeks post-meeting)                              | 8 / year   | federalreserve.gov/.../fomccalendars.htm   |

**Deterministic Calendar Rules to Freeze**

- **BEA 08:30 vs. 10:00 timestamp assignment:** BEA generally publishes *Personal Income and Outlays* at 08:30 America/New_York, but shifts the embargo to **10:00 America/New_York** when released on the same morning as *GDP* or during post-shutdown reschedulings (e.g., Nov 27, 2024; Apr 30, 2025; Dec 5, 2025; Jan 22, 2026; Mar 5, 2026; Apr 27, 2026). Assign each release strictly by BEA's archived embargo time (or, if pulling date-only from FRED rid=54, route dates coinciding with GDP rid=53 to 10:00 and all others to 08:30). Drop any off-cycle Census release not stamped 10:00 ET (such as Nov 17, 2025 Construction Spending stamped 8:00 am CT / 09:00 ET).

- **Private survey exclusions (dropped under the completeness rule):** Drop **Conference Board Consumer Confidence** and **NAR Existing-Home Sales** (paywalled / truncated on FRED). For **ISM Manufacturing PMI** and **ISM Services PMI** (10:00 America/New_York), ISM removed its series from FRED in 2016 and ismworld.org web calendars do not expose a single downloadable 2016–2020 table without scraping historical press releases—so drop both ISM series unless parsing ismworld.org / PRNewswire archives directly back to Jan 2016. The 15 federal/Fed releases above already provide roughly **175–190 unique (ny_date, slot_hm) events per year** (~1,000+ slots across Jan 2021 – Sep 2026), preserving Strategy 4's expected ~210–260 trade sample without private-vendor data.

- **Same-slot collisions:** Multiple releases at the same (ny_date, slot_hm) (e.g., Thursday CPI + Initial Claims at 08:30) collapse automatically into one slot entry inside scheduled_set.

**3. Strategy 3 (XETRA-MOC-PAIR): Confirmed Per-Pair Scoring & Pre-Registration Fix**

**Confirmed** — scoring Strategy 3 per pair (1 observation = 1 paired DE30_EUR + US30_USD entry) is statistically cleaner than per-leg scoring, with **one explicit 1R accounting convention** and **one pre-registration normalization fix** required before freezing so per-pair trade counting does not undercut the 100-trade gate:

**3.1 Exact Pair 1R Scoring Formula**

To honor 1R = planned loss at initial stop at the pair level while keeping independent leg stops (stop_de, stop_us), size each leg at **0.5 R planned initial-stop risk** so worst-case loss if both stops trigger equals -1.0 R:

<table>
<colgroup>
<col style="width: 100%" />
</colgroup>
<thead>
<tr class="header">
<th><p><strong>Frozen Per-Pair R Accounting Formula</strong></p>
<p>R_pair = 0.5 * R_DE30 + 0.5 * R_US30<br />
Expected net return: ~+0.065 R per pair | 2x spread cost: ~0.021 R per pair<br />
Note: 5-trading-day block-bootstrap t-statistic and 95% CI sign are invariant to the 0.5 vs. 1.0 scalar.</p></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

**3.2 Required Pre-Registration Fix for the 100-Pair Gate (corr_de_us Spread Scaling)**

When Strategy 3 was counted by legs (2 x N_pairs), clearing 100 trades was insensitive to pair count. Under **per-pair counting (N_pairs \>= 100)**, note that in xetra_moc_pair.py, z_de and z_us each have unit variance, so their unscaled difference z_de - z_us has theoretical standard deviation sqrt(2 \* (1 - rho)) rather than 1.0. During periods when transatlantic overlap correlation *rho* runs near 0.78–0.82, sqrt(2 \* (1 - rho)) drops to 0.60–0.66, turning DISP_Z_MIN = 1.25 into an unintended ~1.9–2.1 SD threshold that could compress 2021–2026 pair count close to or below 100 pairs after all filters.

Before freezing xetra_moc_pair.py, divide z_de - z_us by its exact trailing 20-session theoretical standard deviation sqrt(2 \* (1 - corr_20)) (zero new parameters, identical 20-session causal window, and the LATE_SHARE_MIN ratio cancels identically):

<table>
<colgroup>
<col style="width: 100%" />
</colgroup>
<thead>
<tr class="header">
<th><p><strong>Pre-Registration Patch — xetra_moc_pair.py (Spread Variance Normalization)</strong></p>
<p># Add alongside rolling std calculations in xetra_moc_pair.py:<br />
ddf["corr_de_us"] = (<br />
ddf["r_de"].shift(1).rolling(LOOKBACK, min_periods=MIN_LB).corr(ddf["r_us"].shift(1))<br />
)<br />
<br />
# Inside `for d, row in ddf.iterrows():` add `"corr_de_us"` to the NaN check,<br />
# then replace disp / disp35 with:<br />
scale_disp = float(np.sqrt(2.0 * np.clip(1.0 - float(row["corr_de_us"]), 0.05, 1.95)))<br />
disp = (z_de - z_us) / scale_disp<br />
disp35 = (<br />
float(row["r35_de"] / row["std_de"]) - float(row["r35_us"] / row["std_us"])<br />
) / scale_disp</p></th>
</tr>
</thead>
<tbody>
</tbody>
</table>

**Registration Status:** With those two lines frozen prior to registration and R_pair = 0.5 \* R_DE30 + 0.5 \* R_US30, Strategy 3 is confirmed for per-pair registration (~220–260 expected pairs over Jan 2021 – Sep 2026).
