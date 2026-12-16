"""
Strategy 2: Regime-Aligned Multi-Asset Daily Time-Series Momentum (TSMOM-D)
Instruments: XAU_USD, NAS100_USD, US2000_USD, JP225_USD, USD_JPY, WTICO_USD
Timeframe: Daily (D) bid/ask UTC bars (17:00 America/New_York close).
"""

import numpy as np
import pandas as pd


def signals(bars: pd.DataFrame) -> pd.DataFrame:
    """
    Generate TSMOM-D trade signals for a single instrument using strictly past bars.

    Parameters
    ----------
    bars : pd.DataFrame
        UTC-indexed Daily bars with columns:
        bid_o, bid_h, bid_l, bid_c, ask_o, ask_h, ask_l, ask_c, volume.

    Returns
    -------
    pd.DataFrame
        Columns: entry_time (UTC Timestamp), side ('long'|'short'), stop (float), exit_rule (str).
    """
    ENTRY_LEN = 20
    EXIT_LEN = 10
    SMA_LEN = 60
    ATR_LEN = 20
    STOP_ATR = 2.0
    MAX_BAR_ATR = 2.5
    MAX_HOLD = 40
    MAX_SPREAD = 0.0020

    df = bars.sort_index().copy()
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")

    o = 0.5 * (df["bid_o"] + df["ask_o"])
    h = 0.5 * (df["bid_h"] + df["ask_h"])
    l = 0.5 * (df["bid_l"] + df["ask_l"])
    c = 0.5 * (df["bid_c"] + df["ask_c"])

    prev_c = c.shift(1)
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr20 = tr.rolling(ATR_LEN, min_periods=ATR_LEN).mean()
    sma60 = c.rolling(SMA_LEN, min_periods=SMA_LEN).mean()

    don20_hi = h.shift(1).rolling(ENTRY_LEN, min_periods=ENTRY_LEN).max()
    don20_lo = l.shift(1).rolling(ENTRY_LEN, min_periods=ENTRY_LEN).min()
    don10_hi = h.shift(1).rolling(EXIT_LEN, min_periods=EXIT_LEN).max()
    don10_lo = l.shift(1).rolling(EXIT_LEN, min_periods=EXIT_LEN).min()

    n = len(df)
    trades = []
    in_pos = False
    side = None
    stop = np.nan
    entry_idx = -1

    for t in range(SMA_LEN, n - 1):
        # Manage any open position on completed bar t
        if in_pos:
            stopped = (
                (side == "long" and df["bid_l"].iat[t] <= stop)
                or (side == "short" and df["ask_h"].iat[t] >= stop)
            )
            channel_exit = (
                (side == "long" and c.iat[t] < don10_lo.iat[t])
                or (side == "short" and c.iat[t] > don10_hi.iat[t])
            )
            time_exit = (t - entry_idx + 1) >= MAX_HOLD
            if stopped:
                in_pos = False
            elif channel_exit or time_exit:
                in_pos = False
                continue

        if in_pos:
            continue

        cur_atr = atr20.iat[t]
        if np.isnan(cur_atr) or cur_atr <= 0:
            continue
        if (h.iat[t] - l.iat[t]) > MAX_BAR_ATR * cur_atr:
            continue

        new_side = None
        if c.iat[t] > don20_hi.iat[t] and c.iat[t] > sma60.iat[t]:
            new_side = "long"
        elif c.iat[t] < don20_lo.iat[t] and c.iat[t] < sma60.iat[t]:
            new_side = "short"
        if new_side is None:
            continue

        # Entry at open of bar t+1
        next_mid_o = o.iat[t + 1]
        rel_spread = (df["ask_o"].iat[t + 1] - df["bid_o"].iat[t + 1]) / next_mid_o
        if rel_spread > MAX_SPREAD:
            continue

        stop_px = (
            next_mid_o - STOP_ATR * cur_atr
            if new_side == "long"
            else next_mid_o + STOP_ATR * cur_atr
        )
        trades.append({
            "entry_time": df.index[t + 1],
            "side": new_side,
            "stop": round(float(stop_px), 6),
            "exit_rule": "stop_or_donchian10_close_next_open_or_40bars",
        })
        in_pos = True
        side = new_side
        stop = stop_px
        entry_idx = t + 1

    return pd.DataFrame(trades, columns=["entry_time", "side", "stop", "exit_rule"])