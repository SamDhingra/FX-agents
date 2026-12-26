"""
Strategy 2: Rate- & FX-Orthogonalized LBMA 15:00 Gold Auction Dislocation Reversal (LBMA-BOND-REV)
Preregistered frozen specification — zero post-hoc tuning.
"""

import numpy as np
import pandas as pd

# Frozen Parameters
TRADED_INST = "XAU_USD"
SIGNAL_INSTS = ("USB10Y_USD", "EUR_USD")
ENTRY_TZ = "Europe/London"
EXIT_TZ = "America/New_York"
BAR_MINUTES = 1
WINDOW_START_HM_LON = (13, 45)
LATE_START_HM_LON = (14, 35)
WINDOW_END_BAR_HM_LON = (15, 4)
ENTRY_HM_LON = (15, 5)
EXIT_HM_NY = (13, 30)
MIN_BARS_IN_80M = 72
LOOKBACK_DAYS = 20
MIN_LOOKBACK_DAYS = 15
BETA_BOND = 0.50
BETA_EUR = 0.50
Z_RESID_MIN = 1.15
Z_XAU_MIN = 0.85
Z_BOND_MAX = 2.50
LATE_SHARE_MIN = 0.30
XAU_VOL_GUARD_MULT = 0.40
BOND_VOL_GUARD_MULT = 0.35
SPREAD_GUARD_MULT = 1.50
SPREAD_ABS_MAX = 0.00040
STOP_RANGE_MULT = 1.40
STOP_FLOOR = 0.0040
STOP_CAP = 0.0120


def signals(bars: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """
    LBMA-BOND-REV: Rate- & FX-Orthogonalized LBMA 15:00 Gold Auction Dislocation Reversal.

    Parameters
    ----------
    bars : dict[str, pd.DataFrame]
        Mapping of {"XAU_USD", "USB10Y_USD", "EUR_USD"} to strictly past
        UTC-indexed 1-minute bar DataFrames (bar-open timestamps) containing
        columns: bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.

    Returns
    -------
    pd.DataFrame
        One row per trade with columns:
        ["entry_time", "instrument", "side", "stop", "exit_rule"].
    """
    req_syms = (TRADED_INST,) + SIGNAL_INSTS
    w_start_m = WINDOW_START_HM_LON[0] * 60 + WINDOW_START_HM_LON[1]
    late_start_m = LATE_START_HM_LON[0] * 60 + LATE_START_HM_LON[1]
    w_end_m = WINDOW_END_BAR_HM_LON[0] * 60 + WINDOW_END_BAR_HM_LON[1]
    entry_m = ENTRY_HM_LON[0] * 60 + ENTRY_HM_LON[1]

    prepped = {}
    for sym in req_syms:
        df = bars[sym].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        df["mid_o"] = 0.5 * (df["bid_o"] + df["ask_o"])
        df["mid_h"] = 0.5 * (df["bid_h"] + df["ask_h"])
        df["mid_l"] = 0.5 * (df["bid_l"] + df["ask_l"])
        df["mid_c"] = 0.5 * (df["bid_c"] + df["ask_c"])

        loc_lon = df.index.tz_convert(ENTRY_TZ)
        loc_ny = df.index.tz_convert(EXIT_TZ)
        df["lon_date"] = loc_lon.normalize().tz_localize(None)
        df["lon_wd"] = loc_lon.weekday
        df["ny_wd"] = loc_ny.weekday
        df["lon_hm"] = loc_lon.hour * 60 + loc_lon.minute
        df = df[(df["lon_wd"] < 5) & (df["ny_wd"] < 5)]
        prepped[sym] = df

    xau_groups = {d: g for d, g in prepped["XAU_USD"].groupby("lon_date", sort=True)}
    bnd_groups = {d: g for d, g in prepped["USB10Y_USD"].groupby("lon_date", sort=True)}
    eur_groups = {d: g for d, g in prepped["EUR_USD"].groupby("lon_date", sort=True)}
    common_dates = sorted(set(xau_groups) & set(bnd_groups) & set(eur_groups))

    recs = []
    for d in common_dates:
        gx = xau_groups[d]
        gb = bnd_groups[d]
        ge = eur_groups[d]

        wx = gx[(gx["lon_hm"] >= w_start_m) & (gx["lon_hm"] <= w_end_m)]
        wb = gb[(gb["lon_hm"] >= w_start_m) & (gb["lon_hm"] <= w_end_m)]
        we = ge[(ge["lon_hm"] >= w_start_m) & (ge["lon_hm"] <= w_end_m)]

        if min(len(wx), len(wb), len(we)) < MIN_BARS_IN_80M:
            continue

        bx_start = wx[wx["lon_hm"] == w_start_m]
        bx_late = wx[wx["lon_hm"] == late_start_m]
        bx_end = wx[wx["lon_hm"] == w_end_m]
        bb_start = wb[wb["lon_hm"] == w_start_m]
        bb_end = wb[wb["lon_hm"] == w_end_m]
        be_start = we[we["lon_hm"] == w_start_m]
        be_end = we[we["lon_hm"] == w_end_m]

        if any(b.empty for b in (bx_start, bx_late, bx_end, bb_start, bb_end, be_start, be_end)):
            continue

        end_row_x = bx_end.iloc[-1]
        mc_x = float(end_row_x["mid_c"])
        r_xau = float(np.log(mc_x / float(bx_start["mid_o"].iloc[0])))
        r_xau30 = float(np.log(mc_x / float(bx_late["mid_o"].iloc[0])))
        r_bnd = float(np.log(float(bb_end["mid_c"].iloc[-1]) / float(bb_start["mid_o"].iloc[0])))
        r_eur = float(np.log(float(be_end["mid_c"].iloc[-1]) / float(be_start["mid_o"].iloc[0])))

        ask_c_1504 = float(end_row_x["ask_c"])
        bid_c_1504 = float(end_row_x["bid_c"])
        spr_1504 = (ask_c_1504 - bid_c_1504) / mc_x
        ticks_xau = float(wx["volume"].sum())
        ticks_bnd = float(wb["volume"].sum())

        ent_bar = gx[gx["lon_hm"] == entry_m]
        entry_ts = ent_bar.index[0] if not ent_bar.empty else pd.NaT

        d_str = pd.Timestamp(d).strftime("%Y-%m-%d")
        ent_target_utc = pd.Timestamp(f"{d_str} {ENTRY_HM_LON[0]:02d}:{ENTRY_HM_LON[1]:02d}:00", tz=ENTRY_TZ).tz_convert("UTC")
        exit_ts_target = pd.Timestamp(f"{d_str} {EXIT_HM_NY[0]:02d}:{EXIT_HM_NY[1]:02d}:00", tz=EXIT_TZ).tz_convert("UTC")

        post_x = gx[(gx.index >= ent_target_utc) & (gx.index < exit_ts_target)]
        post_rng = (
            float((post_x["mid_h"].max() - post_x["mid_l"].min()) / mc_x)
            if len(post_x) >= 60
            else np.nan
        )

        recs.append(
            {
                "lon_date": d,
                "entry_ts": entry_ts,
                "exit_ts": exit_ts_target,
                "r_xau": r_xau,
                "r_xau30": r_xau30,
                "r_bnd": r_bnd,
                "r_eur": r_eur,
                "ask_c_1504": ask_c_1504,
                "bid_c_1504": bid_c_1504,
                "spr_1504": spr_1504,
                "ticks_xau": ticks_xau,
                "ticks_bnd": ticks_bnd,
                "post_rng": post_rng,
            }
        )

    ddf = pd.DataFrame(recs)
    if ddf.empty:
        return pd.DataFrame(columns=["entry_time", "instrument", "side", "stop", "exit_rule"])

    ddf = ddf.set_index("lon_date").sort_index()
    ddf["std_xau"] = ddf["r_xau"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).std(ddof=1)
    ddf["std_bnd"] = ddf["r_bnd"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).std(ddof=1)
    ddf["std_eur"] = ddf["r_eur"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).std(ddof=1)
    ddf["med_ticks_xau"] = ddf["ticks_xau"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
    ddf["med_ticks_bnd"] = ddf["ticks_bnd"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
    ddf["med_spr"] = ddf["spr_1504"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
    ddf["med_rng"] = ddf["post_rng"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()

    trades = []
    for _, row in ddf.iterrows():
        if (
            pd.isna(row["entry_ts"])
            or pd.isna(row["std_xau"])
            or pd.isna(row["std_bnd"])
            or pd.isna(row["std_eur"])
            or pd.isna(row["med_rng"])
        ):
            continue

        z_xau = float(row["r_xau"] / row["std_xau"])
        z_bnd = float(row["r_bnd"] / row["std_bnd"])
        z_eur = float(row["r_eur"] / row["std_eur"])
        z_resid = z_xau - BETA_BOND * z_bnd - BETA_EUR * z_eur

        if abs(z_resid) < Z_RESID_MIN or abs(z_xau) < Z_XAU_MIN:
            continue
        if np.sign(z_resid) != np.sign(z_xau):
            continue
        if abs(z_bnd) > Z_BOND_MAX:
            continue

        r_x = float(row["r_xau"])
        r_x30 = float(row["r_xau30"])
        if np.sign(r_x30) != np.sign(r_x) or abs(r_x30) < LATE_SHARE_MIN * abs(r_x):
            continue

        if float(row["ticks_xau"]) < XAU_VOL_GUARD_MULT * float(row["med_ticks_xau"]):
            continue
        if float(row["ticks_bnd"]) < BOND_VOL_GUARD_MULT * float(row["med_ticks_bnd"]):
            continue
        if (
            float(row["spr_1504"]) > SPREAD_GUARD_MULT * float(row["med_spr"])
            or float(row["spr_1504"]) > SPREAD_ABS_MAX
        ):
            continue

        d_stop = float(np.clip(STOP_RANGE_MULT * float(row["med_rng"]), STOP_FLOOR, STOP_CAP))
        if z_resid > 0.0:
            side = "short"
            stop_px = round(float(row["bid_c_1504"]) * (1.0 + d_stop), 2)
        else:
            side = "long"
            stop_px = round(float(row["ask_c_1504"]) * (1.0 - d_stop), 2)

        exit_iso = row["exit_ts"].strftime("%Y-%m-%dT%H:%M:%SZ")
        trades.append(
            {
                "entry_time": row["entry_ts"],
                "instrument": TRADED_INST,
                "side": side,
                "stop": stop_px,
                "exit_rule": f"time_exit_13:30_America/New_York({exit_iso})",
            }
        )

    return pd.DataFrame(trades, columns=["entry_time", "instrument", "side", "stop", "exit_rule"])