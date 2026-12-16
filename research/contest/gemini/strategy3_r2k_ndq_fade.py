"""
Strategy 3: Cross-Market Small-Cap Opening Over-Extension Fade (R2K-NDQ-FADE)
Traded Instrument: US2000_USD (Russell 2000 CFD)
Reference Instrument: NAS100_USD (NDQ)
Timeframe: 1-minute bid/ask UTC bars.
"""

from collections import deque
import numpy as np
import pandas as pd


def signals(us2000_bars: pd.DataFrame, ndq_bars: pd.DataFrame) -> pd.DataFrame:
    """
    Generate R2K-NDQ-FADE short signals on US2000_USD using strictly past bars.

    Parameters
    ----------
    us2000_bars : pd.DataFrame
        UTC-indexed 1-minute bars for US2000_USD.
    ndq_bars : pd.DataFrame
        UTC-indexed 1-minute bars for NAS100_USD.

    Returns
    -------
    pd.DataFrame
        Columns: entry_time (UTC Timestamp), side ('short'), stop (float), exit_rule (str).
    """
    ATR_LEN = 20
    STOP_ATR = 1.0
    MIN_R_ON = 0.0
    MAX_R_ON = 0.0200
    MIN_RANGE = 0.0025
    MAX_SPREAD = 0.0008

    def prep(df: pd.DataFrame) -> pd.DataFrame:
        out = df.sort_index().copy()
        if out.index.tz is None:
            out.index = out.index.tz_localize("UTC")
        out = out.tz_convert("America/New_York")
        out["mid_o"] = 0.5 * (out["bid_o"] + out["ask_o"])
        out["mid_h"] = 0.5 * (out["bid_h"] + out["ask_h"])
        out["mid_l"] = 0.5 * (out["bid_l"] + out["ask_l"])
        out["mid_c"] = 0.5 * (out["bid_c"] + out["ask_c"])
        return out

    r2k = prep(us2000_bars)
    ndq = prep(ndq_bars)
    ndq_by_date = {d: g for d, g in ndq.groupby(ndq.index.date, sort=True)}

    tr_hist = deque(maxlen=ATR_LEN)
    prev_cl_r2k = None
    prev_cl_ndq = None
    trades = []

    for d, day_r2k in r2k.groupby(r2k.index.date, sort=True):
        if pd.Timestamp(d).dayofweek >= 5:
            continue
        day_ndq = ndq_by_date.get(d)
        tz = r2k.index.tz

        ts_0930 = pd.Timestamp(d.year, d.month, d.day, 9, 30, tz=tz)
        ts_0934 = pd.Timestamp(d.year, d.month, d.day, 9, 34, tz=tz)
        ts_0935 = pd.Timestamp(d.year, d.month, d.day, 9, 35, tz=tz)
        ts_1555 = pd.Timestamp(d.year, d.month, d.day, 15, 55, tz=tz)
        ts_1559 = pd.Timestamp(d.year, d.month, d.day, 15, 59, tz=tz)

        # Evaluate entry strictly using prior completed sessions + 09:34 close
        if (
            len(tr_hist) == ATR_LEN
            and prev_cl_r2k is not None
            and prev_cl_ndq is not None
            and day_ndq is not None
            and ts_0934 in day_r2k.index
            and ts_0935 in day_r2k.index
            and ts_0934 in day_ndq.index
        ):
            r_on_r2k = float(day_r2k.at[ts_0934, "mid_c"]) / prev_cl_r2k - 1.0
            r_on_ndq = float(day_ndq.at[ts_0934, "mid_c"]) / prev_cl_ndq - 1.0
            exec_row = day_r2k.loc[ts_0935]
            rel_spread = (exec_row["ask_o"] - exec_row["bid_o"]) / exec_row["mid_o"]

            if (
                MIN_R_ON < r_on_r2k <= MAX_R_ON
                and r_on_r2k > r_on_ndq
                and rel_spread <= MAX_SPREAD
            ):
                atr20 = float(np.mean(tr_hist))
                stop = float(exec_row["mid_o"]) + STOP_ATR * atr20
                trades.append({
                    "entry_time": ts_0935.tz_convert("UTC"),
                    "side": "short",
                    "stop": round(stop, 6),
                    "exit_rule": "stop_or_1555_ET_market",
                })

        # Update daily valid session history AFTER the session ends
        rth_r2k = day_r2k.loc[ts_0930:ts_1559]
        if ts_0930 in day_r2k.index and (rth_r2k.index >= ts_1555).any():
            r2k_o = float(day_r2k.at[ts_0930, "mid_o"])
            r2k_h = float(rth_r2k["mid_h"].max())
            r2k_l = float(rth_r2k["mid_l"].min())
            r2k_c = float(rth_r2k["mid_c"].iloc[-1])
            if (r2k_h - r2k_l) / r2k_o >= MIN_RANGE:
                if prev_cl_r2k is not None:
                    tr = max(r2k_h - r2k_l, abs(r2k_h - prev_cl_r2k), abs(r2k_l - prev_cl_r2k))
                    tr_hist.append(tr)
                prev_cl_r2k = r2k_c

        if day_ndq is not None and ts_0930 in day_ndq.index:
            rth_ndq = day_ndq.loc[ts_0930:ts_1559]
            if (rth_ndq.index >= ts_1555).any():
                prev_cl_ndq = float(rth_ndq["mid_c"].iloc[-1])

    return pd.DataFrame(trades, columns=["entry_time", "side", "stop", "exit_rule"])