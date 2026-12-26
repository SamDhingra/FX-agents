"""
Strategy 4: Bond-Confirmed Scheduled US Macro Rate-Shock Continuation (MACRO-YIELD-DRIFT)
Preregistered frozen specification — zero post-hoc tuning.
"""

import numpy as np
import pandas as pd

# Frozen Parameters
TRADED_INST = "USD_JPY"
BOND_INST = "USB10Y_USD"
TZ = "America/New_York"
BAR_MINUTES = 5
ALLOWED_SLOT_HMS = ((8, 30), (10, 0), (14, 0))
PRE_OFFSET_MIN = -5
ENTRY_OFFSET_MIN = 15
EXIT_HM_NY = (16, 30)
LOOKBACK_DAYS = 20
MIN_LOOKBACK_DAYS = 15
MAD_SCALE = 1.4826
Z_BOND_MIN = 1.50
Z_JPY_MIN = 1.10
RETENTION_MIN = 0.65
VOL_GUARD_MULT = 0.50
SPREAD_GUARD_MULT = 1.60
SPREAD_ABS_MAX = 0.00022
STOP_IMPULSE_MULT = 1.10
STOP_FLOOR = 0.0030
STOP_CAP = 0.0090
MAX_TRADES_PER_NY_DAY = 1


def signals(
    bars: dict[str, pd.DataFrame],
    macro_timestamps_utc: pd.DatetimeIndex | None = None,
) -> pd.DataFrame:
    """
    MACRO-YIELD-DRIFT: Bond-Confirmed Scheduled US Macro Rate-Shock Continuation.

    Parameters
    ----------
    bars : dict[str, pd.DataFrame]
        Mapping of {"USD_JPY", "USB10Y_USD"} to strictly past UTC-indexed 5-minute
        bar DataFrames (bar-open timestamps) containing columns:
        bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.
        Optionally includes bars["MACRO_CALENDAR"] whose UTC DatetimeIndex holds
        scheduled US macro release timestamps.
    macro_timestamps_utc : pd.DatetimeIndex | None
        UTC DatetimeIndex of scheduled US economic release times (scheduled in
        advance; zero headline text or actual release numbers used).

    Returns
    -------
    pd.DataFrame
        One row per trade with columns:
        ["entry_time", "instrument", "side", "stop", "exit_rule"].
    """
    allowed_slots = {h * 60 + m for h, m in ALLOWED_SLOT_HMS}

    if macro_timestamps_utc is None and "MACRO_CALENDAR" in bars:
        macro_timestamps_utc = pd.to_datetime(bars["MACRO_CALENDAR"].index, utc=True)

    prepped = {}
    for sym in (TRADED_INST, BOND_INST):
        df = bars[sym].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        df["mid_o"] = 0.5 * (df["bid_o"] + df["ask_o"])
        df["mid_h"] = 0.5 * (df["bid_h"] + df["ask_h"])
        df["mid_l"] = 0.5 * (df["bid_l"] + df["ask_l"])
        df["mid_c"] = 0.5 * (df["bid_c"] + df["ask_c"])
        loc = df.index.tz_convert(TZ)
        df["ny_date"] = loc.normalize().tz_localize(None)
        df["ny_wd"] = loc.weekday
        df["ny_hm"] = loc.hour * 60 + loc.minute
        df = df[df["ny_wd"] < 5]
        prepped[sym] = df

    jpy_df = prepped[TRADED_INST]
    bnd_df = prepped[BOND_INST]

    common_dates = sorted(set(jpy_df["ny_date"]) & set(bnd_df["ny_date"]))
    if not common_dates:
        return pd.DataFrame(columns=["entry_time", "instrument", "side", "stop", "exit_rule"])

    if macro_timestamps_utc is not None:
        cal_utc = pd.to_datetime(macro_timestamps_utc, utc=True)
        cal_ny = cal_utc.tz_convert(TZ)
        scheduled_set = {
            (ts.normalize().tz_localize(None), ts.hour * 60 + ts.minute)
            for ts in cal_ny
            if (ts.hour * 60 + ts.minute) in allowed_slots and ts.weekday() < 5
        }
    else:
        scheduled_set = set()
        for d in common_dates:
            scheduled_set.add((d, 8 * 60 + 30))
            scheduled_set.add((d, 10 * 60))
            if pd.Timestamp(d).weekday() == 2:
                scheduled_set.add((d, 14 * 60))

    jpy_by_d = {d: g for d, g in jpy_df.groupby("ny_date", sort=True)}
    bnd_by_d = {d: g for d, g in bnd_df.groupby("ny_date", sort=True)}

    slot_tables = {}
    for slot_hm in sorted(allowed_slots):
        recs = []
        w_start = slot_hm + PRE_OFFSET_MIN
        w_last_bar = slot_hm + ENTRY_OFFSET_MIN - BAR_MINUTES
        ent_hm = slot_hm + ENTRY_OFFSET_MIN

        for d in common_dates:
            gj, gb = jpy_by_d[d], bnd_by_d[d]
            wj = gj[(gj["ny_hm"] >= w_start) & (gj["ny_hm"] <= w_last_bar)]
            wb = gb[(gb["ny_hm"] >= w_start) & (wb["ny_hm"] <= w_last_bar)]
            if len(wj) != 4 or len(wb) != 4:
                continue

            mo_j, mc_j = float(wj["mid_o"].iloc[0]), float(wj["mid_c"].iloc[-1])
            mo_b, mc_b = float(wb["mid_o"].iloc[0]), float(wb["mid_c"].iloc[-1])
            r_j = float(np.log(mc_j / mo_j))
            r_b = float(np.log(mc_b / mo_b))

            if r_j > 0:
                exc_j = float(wj["mid_h"].max()) - mo_j
                ret_j = (mc_j - mo_j) / exc_j if exc_j > 0 else 0.0
            else:
                exc_j = mo_j - float(wj["mid_l"].min())
                ret_j = (mo_j - mc_j) / exc_j if exc_j > 0 else 0.0

            if r_b > 0:
                exc_b = float(wb["mid_h"].max()) - mo_b
                ret_b = (mc_b - mo_b) / exc_b if exc_b > 0 else 0.0
            else:
                exc_b = mo_b - float(wb["mid_l"].min())
                ret_b = (mo_b - mc_b) / exc_b if exc_b > 0 else 0.0

            ent_bar = gj[gj["ny_hm"] == ent_hm]
            entry_ts = ent_bar.index[0] if not ent_bar.empty else pd.NaT
            d_str = pd.Timestamp(d).strftime("%Y-%m-%d")
            exit_ts = pd.Timestamp(
                f"{d_str} {EXIT_HM_NY[0]:02d}:{EXIT_HM_NY[1]:02d}:00", tz=TZ
            ).tz_convert("UTC")

            j_end = wj.iloc[-1]
            recs.append(
                {
                    "ny_date": d,
                    "entry_ts": entry_ts,
                    "exit_ts": exit_ts,
                    "r_j": r_j,
                    "r_b": r_b,
                    "ret_j": ret_j,
                    "ret_b": ret_b,
                    "ask_j": float(j_end["ask_c"]),
                    "bid_j": float(j_end["bid_c"]),
                    "spr_j": float((j_end["ask_c"] - j_end["bid_c"]) / mc_j),
                    "ticks_j": float(wj["volume"].sum()),
                    "ticks_b": float(wb["volume"].sum()),
                }
            )

        sdf = pd.DataFrame(recs)
        if sdf.empty:
            slot_tables[slot_hm] = pd.DataFrame()
            continue

        sdf = sdf.set_index("ny_date").sort_index()
        mad_fn = lambda x: float(np.median(np.abs(x - np.median(x)))) * MAD_SCALE
        sdf["vol_j"] = (
            sdf["r_j"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).apply(mad_fn, raw=True)
        )
        sdf["vol_b"] = (
            sdf["r_b"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).apply(mad_fn, raw=True)
        )
        sdf["med_ticks_j"] = (
            sdf["ticks_j"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        )
        sdf["med_ticks_b"] = (
            sdf["ticks_b"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        )
        sdf["med_spr_j"] = (
            sdf["spr_j"].shift(1).rolling(LOOKBACK_DAYS, min_periods=MIN_LOOKBACK_DAYS).median()
        )
        slot_tables[slot_hm] = sdf

    trades = []
    for d in common_dates:
        trades_today = 0
        for slot_hm in sorted(allowed_slots):
            if trades_today >= MAX_TRADES_PER_NY_DAY or (d, slot_hm) not in scheduled_set:
                continue
            sdf = slot_tables[slot_hm]
            if sdf.empty or d not in sdf.index:
                continue
            row = sdf.loc[d]
            if pd.isna(row["entry_ts"]) or pd.isna(row["vol_j"]) or pd.isna(row["vol_b"]):
                continue
            if float(row["vol_j"]) <= 0.0 or float(row["vol_b"]) <= 0.0:
                continue

            z_j = float(row["r_j"] / row["vol_j"])
            z_b = float(row["r_b"] / row["vol_b"])

            if abs(z_b) < Z_BOND_MIN or abs(z_j) < Z_JPY_MIN:
                continue
            if np.sign(z_j) != -np.sign(z_b):
                continue
            if float(row["ret_j"]) < RETENTION_MIN or float(row["ret_b"]) < RETENTION_MIN:
                continue

            if (
                float(row["ticks_j"]) < VOL_GUARD_MULT * float(row["med_ticks_j"])
                or float(row["ticks_b"]) < VOL_GUARD_MULT * float(row["med_ticks_b"])
            ):
                continue
            if (
                float(row["spr_j"]) > SPREAD_GUARD_MULT * float(row["med_spr_j"])
                or float(row["spr_j"]) > SPREAD_ABS_MAX
            ):
                continue

            d_stop = float(np.clip(STOP_IMPULSE_MULT * abs(float(row["r_j"])), STOP_FLOOR, STOP_CAP))
            if z_j > 0.0:
                side = "long"
                stop_px = round(float(row["ask_j"]) * (1.0 - d_stop), 3)
            else:
                side = "short"
                stop_px = round(float(row["bid_j"]) * (1.0 + d_stop), 3)

            exit_iso = row["exit_ts"].strftime("%Y-%m-%dT%H:%M:%SZ")
            trades.append(
                {
                    "entry_time": row["entry_ts"],
                    "instrument": TRADED_INST,
                    "side": side,
                    "stop": stop_px,
                    "exit_rule": f"time_exit_16:30_America/New_York({exit_iso})",
                }
            )
            trades_today += 1

    return pd.DataFrame(trades, columns=["entry_time", "instrument", "side", "stop", "exit_rule"])