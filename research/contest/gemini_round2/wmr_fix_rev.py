"""
Strategy 1: Conditional WM/Reuters 16:00 London Fix Liquidity-Provision Reversal (WMR-FIX-REV)
Preregistered frozen specification — zero post-hoc tuning.
"""

import numpy as np
import pandas as pd

# Frozen Parameters
PAIRS = ("EUR_USD", "GBP_USD", "AUD_USD", "USD_CAD")
USD_SIGN = {"EUR_USD": -1.0, "GBP_USD": -1.0, "AUD_USD": -1.0, "USD_CAD": 1.0}
TZ = "Europe/London"
BAR_MINUTES = 5
PREFIX_START_HM = (14, 30)
LATE_START_HM = (15, 30)
LAST_PREFIX_BAR_HM = (16, 0)
ENTRY_HM = (16, 5)
EXIT_HM = (18, 0)
EXPECTED_PREFIX_BARS = 19
LOOKBACK_DAYS = 20
MIN_LOOKBACK_DAYS = 15
Z_ENTRY_MIN = 1.10
LATE_SHARE_MIN = 0.35
BREADTH_MIN_COUNT = 2
BREADTH_Z_MIN = 0.50
VOL_GUARD_MULT = 0.40
SPREAD_GUARD_MULT = 1.50
SPREAD_ABS_MAX = 0.00035
STOP_RANGE_MULT = 1.50
STOP_FLOOR = 0.0025
STOP_CAP = 0.0080


def signals(bars: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """
    WMR-FIX-REV: Conditional WM/Reuters 16:00 London Fix Reversal.

    Parameters
    ----------
    bars : dict[str, pd.DataFrame]
        Mapping of {"EUR_USD", "GBP_USD", "AUD_USD", "USD_CAD"} to strictly past
        UTC-indexed 5-minute bar DataFrames (bar-open timestamps) containing
        columns: bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.

    Returns
    -------
    pd.DataFrame
        One row per trade with columns:
        ["entry_time", "instrument", "side", "stop", "exit_rule"].
    """
    daily_tables = {}
    entry_lookup = {}

    pre_start_m = PREFIX_START_HM[0] * 60 + PREFIX_START_HM[1]
    late_start_m = LATE_START_HM[0] * 60 + LATE_START_HM[1]
    last_pre_m = LAST_PREFIX_BAR_HM[0] * 60 + LAST_PREFIX_BAR_HM[1]
    entry_m = ENTRY_HM[0] * 60 + ENTRY_HM[1]
    exit_m = EXIT_HM[0] * 60 + EXIT_HM[1]

    for sym in PAIRS:
        df = bars[sym].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()

        df["mid_o"] = 0.5 * (df["bid_o"] + df["ask_o"])
        df["mid_h"] = 0.5 * (df["bid_h"] + df["ask_h"])
        df["mid_l"] = 0.5 * (df["bid_l"] + df["ask_l"])
        df["mid_c"] = 0.5 * (df["bid_c"] + df["ask_c"])

        loc = df.index.tz_convert(TZ)
        df["loc_date"] = loc.normalize().tz_localize(None)
        df["weekday"] = loc.weekday
        df["hm"] = loc.hour * 60 + loc.minute
        df = df[df["weekday"] < 5]

        ent_rows = df[df["hm"] == entry_m]
        ext_rows = df[df["hm"] == exit_m]
        ent_map = {d: ts for ts, d in zip(ent_rows.index, ent_rows["loc_date"])}
        ext_map = {d: ts for ts, d in zip(ext_rows.index, ext_rows["loc_date"])}
        entry_lookup[sym] = (ent_map, ext_map)

        recs = []
        for d, grp in df.groupby("loc_date", sort=True):
            pre = grp[(grp["hm"] >= pre_start_m) & (grp["hm"] <= last_pre_m)]
            late = grp[(grp["hm"] >= late_start_m) & (grp["hm"] <= last_pre_m)]
            b1430 = pre[pre["hm"] == pre_start_m]
            b1530 = late[late["hm"] == late_start_m]
            b1600 = pre[pre["hm"] == last_pre_m]

            if len(pre) != EXPECTED_PREFIX_BARS or b1430.empty or b1530.empty or b1600.empty:
                continue

            m_o_1430 = float(b1430["mid_o"].iloc[0])
            m_o_1530 = float(b1530["mid_o"].iloc[0])
            row_1600 = b1600.iloc[-1]
            m_c_1600 = float(row_1600["mid_c"])
            ask_c_1600 = float(row_1600["ask_c"])
            bid_c_1600 = float(row_1600["bid_c"])
            spr_1600 = (ask_c_1600 - bid_c_1600) / m_c_1600
            ticks_pre = float(pre["volume"].sum())

            r95 = float(np.log(m_c_1600 / m_o_1430))
            r35 = float(np.log(m_c_1600 / m_o_1530))

            # Post-fix range strictly shifted by 1 session before any signal usage
            post = grp[(grp["hm"] >= entry_m) & (grp["hm"] <= exit_m - BAR_MINUTES)]
            if len(post) >= 10:
                post_rng = float((post["mid_h"].max() - post["mid_l"].min()) / m_c_1600)
            else:
                post_rng = np.nan

            recs.append(
                {
                    "loc_date": d,
                    "r95": r95,
                    "r35": r35,
                    "spr_1600": spr_1600,
                    "ticks_pre": ticks_pre,
                    "ask_c_1600": ask_c_1600,
                    "bid_c_1600": bid_c_1600,
                    "post_rng": post_rng,
                }
            )

        ddf = pd.DataFrame(recs)
        if ddf.empty:
            daily_tables[sym] = pd.DataFrame()
            continue

        ddf = ddf.set_index("loc_date").sort_index()
        ddf["std20"] = ddf["r95"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).std(ddof=1)
        ddf["med_ticks20"] = ddf["ticks_pre"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        ddf["med_spr20"] = ddf["spr_1600"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        ddf["med_rng20"] = ddf["post_rng"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        ddf["z_pair"] = ddf["r95"] / ddf["std20"]
        ddf["z_usd"] = USD_SIGN[sym] * ddf["z_pair"]
        daily_tables[sym] = ddf

    if any(daily_tables[s].empty for s in PAIRS):
        return pd.DataFrame(columns=["entry_time", "instrument", "side", "stop", "exit_rule"])

    common_dates = sorted(set.intersection(*(set(daily_tables[s].index) for s in PAIRS)))
    trades = []

    for d in common_dates:
        rows = {s: daily_tables[s].loc[d] for s in PAIRS}
        if any(pd.isna(rows[s]["z_usd"]) or pd.isna(rows[s]["med_rng20"]) for s in PAIRS):
            continue

        best_sym = max(PAIRS, key=lambda s: abs(float(rows[s]["z_usd"])))
        r_best = rows[best_sym]
        z_usd_best = float(r_best["z_usd"])

        if abs(z_usd_best) < Z_ENTRY_MIN:
            continue

        dir_usd = np.sign(z_usd_best)
        confirm_cnt = sum(
            1
            for s in PAIRS
            if np.sign(float(rows[s]["z_usd"])) == dir_usd
            and abs(float(rows[s]["z_usd"])) >= BREADTH_Z_MIN
        )
        if confirm_cnt < BREADTH_MIN_COUNT:
            continue

        r95_val = float(r_best["r95"])
        r35_val = float(r_best["r35"])
        if np.sign(r35_val) != np.sign(r95_val) or abs(r35_val) < LATE_SHARE_MIN * abs(r95_val):
            continue

        if float(r_best["ticks_pre"]) < VOL_GUARD_MULT * float(r_best["med_ticks20"]):
            continue
        if (
            float(r_best["spr_1600"]) > SPREAD_GUARD_MULT * float(r_best["med_spr20"])
            or float(r_best["spr_1600"]) > SPREAD_ABS_MAX
        ):
            continue

        ent_map, ext_map = entry_lookup[best_sym]
        if d not in ent_map:
            continue
        entry_ts = ent_map[d]
        if d in ext_map:
            exit_ts = ext_map[d]
        else:
            loc_exit = pd.Timestamp(d).tz_localize(TZ) + pd.Timedelta(hours=EXIT_HM[0], minutes=EXIT_HM[1])
            exit_ts = loc_exit.tz_convert("UTC")

        d_stop = float(np.clip(STOP_RANGE_MULT * float(r_best["med_rng20"]), STOP_FLOOR, STOP_CAP))
        if r95_val > 0.0:
            side = "short"
            stop_px = round(float(r_best["bid_c_1600"]) * (1.0 + d_stop), 5)
        else:
            side = "long"
            stop_px = round(float(r_best["ask_c_1600"]) * (1.0 - d_stop), 5)

        trades.append(
            {
                "entry_time": entry_ts,
                "instrument": best_sym,
                "side": side,
                "stop": stop_px,
                "exit_rule": f"time_exit_18:00_Europe/London({exit_ts.strftime('%Y-%m-%dT%H:%M:%SZ')})",
            }
        )

    return pd.DataFrame(trades, columns=["entry_time", "instrument", "side", "stop", "exit_rule"])