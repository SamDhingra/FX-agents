"""
Strategy 1: Diurnal Noise-Area Intraday Momentum (NA-MOM)
Instrument: NAS100_USD (NDQ), 1-minute bid/ask UTC bars.
"""

from collections import deque
import numpy as np
import pandas as pd


def signals(bars: pd.DataFrame) -> pd.DataFrame:
    """
    Generate NA-MOM trade signals using strictly past bars.

    Parameters
    ----------
    bars : pd.DataFrame
        UTC-indexed 1-minute bars with columns:
        bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.

    Returns
    -------
    pd.DataFrame
        Columns: entry_time (UTC Timestamp), side ('long'|'short'), stop (float), exit_rule (str).
    """
    LOOKBACK = 14
    BAND_K = 1.25
    STOP_SIGMA_MULT = 1.0
    STOP_MIN_PCT = 0.0035
    MIN_SESSION_RANGE = 0.0025
    MAX_GAP = 0.03
    MAX_SPREAD = 0.0005
    GRACE = pd.Timedelta(minutes=5)

    ENTRY_CPS = [(h, m) for h in range(10, 15) for m in (0, 30)] + [(15, 0)]
    ALL_CPS = ENTRY_CPS + [(15, 30)]

    df = bars.sort_index().copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    ny = df.tz_convert("America/New_York")
    ny["mid_o"] = 0.5 * (ny["bid_o"] + ny["ask_o"])
    ny["mid_h"] = 0.5 * (ny["bid_h"] + ny["ask_h"])
    ny["mid_l"] = 0.5 * (ny["bid_l"] + ny["ask_l"])
    ny["mid_c"] = 0.5 * (ny["bid_c"] + ny["ask_c"])

    hist_abs_moves = {cp: deque(maxlen=LOOKBACK) for cp in ALL_CPS}
    prev_close = None
    trades = []

    for d, day_df in ny.groupby(ny.index.date, sort=True):
        if pd.Timestamp(d).dayofweek >= 5:
            continue

        tz = ny.index.tz
        ts_0930 = pd.Timestamp(d.year, d.month, d.day, 9, 30, tz=tz)
        ts_1555 = pd.Timestamp(d.year, d.month, d.day, 15, 55, tz=tz)
        ts_1558 = pd.Timestamp(d.year, d.month, d.day, 15, 58, tz=tz)
        ts_1559 = pd.Timestamp(d.year, d.month, d.day, 15, 59, tz=tz)

        if ts_0930 not in day_df.index:
            continue
        day_open = float(day_df.at[ts_0930, "mid_o"])
        rth = day_df.loc[ts_0930:ts_1559]
        if rth.empty:
            continue

        # Generate signals using strictly prior valid sessions
        if prev_close is not None and len(hist_abs_moves[(10, 0)]) == LOOKBACK:
            gap = abs(day_open / prev_close - 1.0)
            if gap <= MAX_GAP:
                anchor_hi = max(day_open, prev_close)
                anchor_lo = min(day_open, prev_close)

                sigmas = {cp: float(np.mean(hist_abs_moves[cp])) for cp in ALL_CPS}
                ubs = {cp: anchor_hi * (1.0 + BAND_K * sigmas[cp]) for cp in ALL_CPS}
                lbs = {cp: anchor_lo * (1.0 - BAND_K * sigmas[cp]) for cp in ALL_CPS}

                took_long = False
                took_short = False
                flat_after = ts_0930

                for cp in ENTRY_CPS:
                    ts_cp = pd.Timestamp(d.year, d.month, d.day, cp[0], cp[1], tz=tz)
                    if ts_cp < flat_after:
                        continue
                    prev_bars = rth.loc[ts_0930 : ts_cp - pd.Timedelta(minutes=1)]
                    exec_bars = rth.loc[ts_cp : ts_cp + GRACE - pd.Timedelta(seconds=1)]
                    if prev_bars.empty or exec_bars.empty:
                        continue

                    c_cp = float(prev_bars["mid_c"].iloc[-1])
                    exec_ts = exec_bars.index[0]
                    exec_row = exec_bars.iloc[0]
                    rel_spread = (exec_row["ask_o"] - exec_row["bid_o"]) / exec_row["mid_o"]
                    if rel_spread > MAX_SPREAD:
                        continue

                    side = None
                    if c_cp > ubs[cp] and not took_long:
                        side = "long"
                    elif c_cp < lbs[cp] and not took_short:
                        side = "short"
                    if side is None:
                        continue

                    dist = max(STOP_SIGMA_MULT * sigmas[cp] * day_open, STOP_MIN_PCT * day_open)
                    entry_mid = float(exec_row["mid_o"])
                    stop = entry_mid - dist if side == "long" else entry_mid + dist

                    trades.append({
                        "entry_time": exec_ts.tz_convert("UTC"),
                        "side": side,
                        "stop": round(stop, 6),
                        "exit_rule": "stop_or_halfhour_band_cross_or_1558_ET",
                    })
                    if side == "long":
                        took_long = True
                    else:
                        took_short = True

                    # Advance flat_after so no overlapping position is signaled
                    exit_ts = ts_1558
                    post = rth.loc[exec_ts:ts_1558]
                    for bar_ts, row in post.iterrows():
                        if bar_ts >= ts_1558:
                            exit_ts = bar_ts
                            break
                        if side == "long" and row["bid_l"] <= stop:
                            exit_ts = bar_ts + pd.Timedelta(minutes=1)
                            break
                        if side == "short" and row["ask_h"] >= stop:
                            exit_ts = bar_ts + pd.Timedelta(minutes=1)
                            break
                        next_min = bar_ts + pd.Timedelta(minutes=1)
                        ncp = (next_min.hour, next_min.minute)
                        if ncp in ALL_CPS and next_min > ts_cp:
                            if (side == "long" and row["mid_c"] < ubs[ncp]) or (
                                side == "short" and row["mid_c"] > lbs[ncp]
                            ):
                                exit_ts = next_min
                                break
                    flat_after = exit_ts

        # Update valid session history AFTER today is finished
        has_late = (rth.index >= ts_1555).any()
        rth_range = (float(rth["mid_h"].max()) - float(rth["mid_l"].min())) / day_open
        if has_late and rth_range >= MIN_SESSION_RANGE:
            cp_moves = {}
            valid_cps = True
            for cp in ALL_CPS:
                ts_cp = pd.Timestamp(d.year, d.month, d.day, cp[0], cp[1], tz=tz)
                sub = rth.loc[ts_0930 : ts_cp - pd.Timedelta(minutes=1)]
                if sub.empty:
                    valid_cps = False
                    break
                cp_moves[cp] = abs(float(sub["mid_c"].iloc[-1]) / day_open - 1.0)
            if valid_cps:
                for cp in ALL_CPS:
                    hist_abs_moves[cp].append(cp_moves[cp])
                prev_close = float(rth["mid_c"].iloc[-1])

    return pd.DataFrame(trades, columns=["entry_time", "side", "stop", "exit_rule"])