"""
Strategy 3: Transatlantic Cash-Close MOC Dislocation Pair Arbitrage (XETRA-MOC-PAIR)
Preregistered frozen specification — zero post-hoc tuning.
"""

import numpy as np
import pandas as pd

# Frozen Parameters
TRADED_PAIR = ("DE30_EUR", "US30_USD")
FX_INST = "EUR_USD"
ANCHOR_TZ = "Europe/Berlin"
US_TZ = "America/New_York"
BAR_MINUTES = 5
OVERLAP_START_HM_BER = (15, 30)
AUCTION_RAMP_HM_BER = (17, 0)
LAST_PRE_BAR_HM_BER = (17, 30)
ENTRY_HM_BER = (17, 35)
MAX_EXIT_HM_BER = (21, 50)
MAX_EXIT_HM_NY = (15, 50)
EXPECTED_OVERLAP_BARS = 25
LOOKBACK_DAYS = 20
MIN_LOOKBACK_DAYS = 15
DISP_Z_MIN = 1.25
LATE_PUSH_SHARE_MIN = 0.30
FX_Z_MAX = 2.00
VOL_GUARD_MULT = 0.40
SPREAD_GUARD_MULT = 1.50
SPREAD_ABS_MAX = 0.00025
STOP_RANGE_MULT = 2.00
STOP_FLOOR = 0.0060
STOP_CAP = 0.0180


def signals(bars: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """
    XETRA-MOC-PAIR: Transatlantic Cash-Close MOC Dislocation Pair Arbitrage.

    Parameters
    ----------
    bars : dict[str, pd.DataFrame]
        Mapping of {"DE30_EUR", "US30_USD", "EUR_USD"} to strictly past
        UTC-indexed 5-minute bar DataFrames (bar-open timestamps) containing
        columns: bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.

    Returns
    -------
    pd.DataFrame
        Two simultaneous opposite-leg rows per triggered afternoon with columns:
        ["entry_time", "instrument", "side", "stop", "exit_rule"].
    """
    syms = TRADED_PAIR + (FX_INST,)
    ov_start_m = OVERLAP_START_HM_BER[0] * 60 + OVERLAP_START_HM_BER[1]
    ramp_m = AUCTION_RAMP_HM_BER[0] * 60 + AUCTION_RAMP_HM_BER[1]
    last_pre_m = LAST_PRE_BAR_HM_BER[0] * 60 + LAST_PRE_BAR_HM_BER[1]
    entry_m = ENTRY_HM_BER[0] * 60 + ENTRY_HM_BER[1]

    prepped = {}
    for sym in syms:
        df = bars[sym].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        df["mid_o"] = 0.5 * (df["bid_o"] + df["ask_o"])
        df["mid_h"] = 0.5 * (df["bid_h"] + df["ask_h"])
        df["mid_l"] = 0.5 * (df["bid_l"] + df["ask_l"])
        df["mid_c"] = 0.5 * (df["bid_c"] + df["ask_c"])

        loc_ber = df.index.tz_convert(ANCHOR_TZ)
        loc_ny = df.index.tz_convert(US_TZ)
        df["ber_date"] = loc_ber.normalize().tz_localize(None)
        df["ber_wd"] = loc_ber.weekday
        df["ny_wd"] = loc_ny.weekday
        df["ber_hm"] = loc_ber.hour * 60 + loc_ber.minute
        df = df[(df["ber_wd"] < 5) & (df["ny_wd"] < 5)]
        prepped[sym] = df

    g_de = {d: g for d, g in prepped["DE30_EUR"].groupby("ber_date", sort=True)}
    g_us = {d: g for d, g in prepped["US30_USD"].groupby("ber_date", sort=True)}
    g_fx = {d: g for d, g in prepped["EUR_USD"].groupby("ber_date", sort=True)}
    common_dates = sorted(set(g_de) & set(g_us) & set(g_fx))

    recs = []
    for d in common_dates:
        de, us, fx = g_de[d], g_us[d], g_fx[d]
        w_de = de[(de["ber_hm"] >= ov_start_m) & (de["ber_hm"] <= last_pre_m)]
        w_us = us[(us["ber_hm"] >= ov_start_m) & (us["ber_hm"] <= last_pre_m)]
        w_fx = fx[(fx["ber_hm"] >= ov_start_m) & (fx["ber_hm"] <= last_pre_m)]

        if (
            len(w_de) != EXPECTED_OVERLAP_BARS
            or len(w_us) != EXPECTED_OVERLAP_BARS
            or len(w_fx) != EXPECTED_OVERLAP_BARS
        ):
            continue

        b1700_de = w_de[w_de["ber_hm"] == ramp_m]
        b1700_us = w_us[w_us["ber_hm"] == ramp_m]
        if b1700_de.empty or b1700_us.empty:
            continue

        de_end = w_de.iloc[-1]
        us_end = w_us.iloc[-1]
        fx_end = w_fx.iloc[-1]

        mc_de = float(de_end["mid_c"])
        mc_us = float(us_end["mid_c"])
        mc_fx = float(fx_end["mid_c"])

        r_de = float(np.log(mc_de / float(w_de["mid_o"].iloc[0])))
        r_us = float(np.log(mc_us / float(w_us["mid_o"].iloc[0])))
        r_fx = float(np.log(mc_fx / float(w_fx["mid_o"].iloc[0])))

        r35_de = float(np.log(mc_de / float(b1700_de["mid_o"].iloc[0])))
        r35_us = float(np.log(mc_us / float(b1700_us["mid_o"].iloc[0])))

        ent_de = de[de["ber_hm"] == entry_m]
        ent_us = us[us["ber_hm"] == entry_m]
        entry_ts = (
            ent_de.index[0]
            if (not ent_de.empty and not ent_us.empty and ent_de.index[0] == ent_us.index[0])
            else pd.NaT
        )

        d_str = pd.Timestamp(d).strftime("%Y-%m-%d")
        exit_ber_utc = pd.Timestamp(
            f"{d_str} {MAX_EXIT_HM_BER[0]:02d}:{MAX_EXIT_HM_BER[1]:02d}:00", tz=ANCHOR_TZ
        ).tz_convert("UTC")
        exit_ny_utc = pd.Timestamp(
            f"{d_str} {MAX_EXIT_HM_NY[0]:02d}:{MAX_EXIT_HM_NY[1]:02d}:00", tz=US_TZ
        ).tz_convert("UTC")
        exit_utc = min(exit_ber_utc, exit_ny_utc)
        ent_target_utc = pd.Timestamp(
            f"{d_str} {ENTRY_HM_BER[0]:02d}:{ENTRY_HM_BER[1]:02d}:00", tz=ANCHOR_TZ
        ).tz_convert("UTC")

        post_de = de[(de.index >= ent_target_utc) & (de.index < exit_utc)]
        post_us = us[(us.index >= ent_target_utc) & (us.index < exit_utc)]
        rng_de = (
            float((post_de["mid_h"].max() - post_de["mid_l"].min()) / mc_de)
            if len(post_de) >= 20
            else np.nan
        )
        rng_us = (
            float((post_us["mid_h"].max() - post_us["mid_l"].min()) / mc_us)
            if len(post_us) >= 20
            else np.nan
        )

        recs.append(
            {
                "ber_date": d,
                "entry_ts": entry_ts,
                "exit_ts": exit_utc,
                "r_de": r_de,
                "r_us": r_us,
                "r_fx": r_fx,
                "r35_de": r35_de,
                "r35_us": r35_us,
                "ask_de": float(de_end["ask_c"]),
                "bid_de": float(de_end["bid_c"]),
                "spr_de": float((de_end["ask_c"] - de_end["bid_c"]) / mc_de),
                "ticks_de": float(w_de["volume"].sum()),
                "rng_de": rng_de,
                "ask_us": float(us_end["ask_c"]),
                "bid_us": float(us_end["bid_c"]),
                "spr_us": float((us_end["ask_c"] - us_end["bid_c"]) / mc_us),
                "ticks_us": float(w_us["volume"].sum()),
                "rng_us": rng_us,
            }
        )

    ddf = pd.DataFrame(recs)
    if ddf.empty:
        return pd.DataFrame(columns=["entry_time", "instrument", "side", "stop", "exit_rule"])

    ddf = ddf.set_index("ber_date").sort_index()
    for col, out in (("r_de", "std_de"), ("r_us", "std_us"), ("r_fx", "std_fx")):
        ddf[out] = ddf[col].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).std(ddof=1)
    for col in ("ticks_de", "ticks_us", "spr_de", "spr_us", "rng_de", "rng_us"):
        ddf[f"med_{col}"] = ddf[col].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()

    trades = []
    for _, row in ddf.iterrows():
        if pd.isna(row["entry_ts"]) or any(
            pd.isna(row[c]) for c in ("std_de", "std_us", "std_fx", "med_rng_de", "med_rng_us")
        ):
            continue

        z_de = float(row["r_de"] / row["std_de"])
        z_us = float(row["r_us"] / row["std_us"])
        z_fx = float(row["r_fx"] / row["std_fx"])
        disp = z_de - z_us
        disp35 = float(row["r35_de"] / row["std_de"]) - float(row["r35_us"] / row["std_us"])

        if abs(disp) < DISP_Z_MIN:
            continue
        if np.sign(disp35) != np.sign(disp) or abs(disp35) < LATE_PUSH_SHARE_MIN * abs(disp):
            continue
        if abs(z_fx) > FX_Z_MAX:
            continue

        if (
            float(row["ticks_de"]) < VOL_GUARD_MULT * float(row["med_ticks_de"])
            or float(row["ticks_us"]) < VOL_GUARD_MULT * float(row["med_ticks_us"])
        ):
            continue
        if (
            float(row["spr_de"]) > SPREAD_GUARD_MULT * float(row["med_spr_de"])
            or float(row["spr_de"]) > SPREAD_ABS_MAX
            or float(row["spr_us"]) > SPREAD_GUARD_MULT * float(row["med_spr_us"])
            or float(row["spr_us"]) > SPREAD_ABS_MAX
        ):
            continue

        d_stop_de = float(np.clip(STOP_RANGE_MULT * float(row["med_rng_de"]), STOP_FLOOR, STOP_CAP))
        d_stop_us = float(np.clip(STOP_RANGE_MULT * float(row["med_rng_us"]), STOP_FLOOR, STOP_CAP))
        exit_iso = row["exit_ts"].strftime("%Y-%m-%dT%H:%M:%SZ")
        rule_str = f"time_exit_min(21:50_Europe/Berlin,15:50_America/New_York)({exit_iso})"

        if disp > 0.0:
            side_de, stop_de = "short", round(float(row["bid_de"]) * (1.0 + d_stop_de), 2)
            side_us, stop_us = "long", round(float(row["ask_us"]) * (1.0 - d_stop_us), 2)
        else:
            side_de, stop_de = "long", round(float(row["ask_de"]) * (1.0 - d_stop_de), 2)
            side_us, stop_us = "short", round(float(row["bid_us"]) * (1.0 + d_stop_us), 2)

        trades.append(
            {
                "entry_time": row["entry_ts"],
                "instrument": "DE30_EUR",
                "side": side_de,
                "stop": stop_de,
                "exit_rule": rule_str,
            }
        )
        trades.append(
            {
                "entry_time": row["entry_ts"],
                "instrument": "US30_USD",
                "side": side_us,
                "stop": stop_us,
                "exit_rule": rule_str,
            }
        )

    return pd.DataFrame(trades, columns=["entry_time", "instrument", "side", "stop", "exit_rule"])