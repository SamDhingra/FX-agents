"""S1 vs C10 overlap (information only)."""
import numpy as np
import pandas as pd

from fxagents import s1_c10_overlap as O

NY = "America/New_York"


def _t(d, hm):
    return pd.Timestamp(f"{d} {hm}", tz=NY)


def test_compare_counts_days_sides_and_stacking():
    s1 = pd.DataFrame([
        {"entry_time": _t("2025-03-03", "10:00").tz_convert("UTC"), "exit_time": _t("2025-03-03", "15:58").tz_convert("UTC"), "side": "long", "R": 1.0},
        {"entry_time": _t("2025-03-04", "10:00").tz_convert("UTC"), "exit_time": _t("2025-03-04", "11:00").tz_convert("UTC"), "side": "long", "R": -1.0},
        {"entry_time": _t("2025-03-05", "10:30").tz_convert("UTC"), "exit_time": _t("2025-03-05", "15:58").tz_convert("UTC"), "side": "short", "R": 0.5},
    ])
    c10 = pd.DataFrame([
        {"date": pd.Timestamp("2025-03-03").date(), "side": 1, "R": 2.0, "entry_time": _t("2025-03-03", "13:00")},   # stacked
        {"date": pd.Timestamp("2025-03-04").date(), "side": 1, "R": -1.0, "entry_time": _t("2025-03-04", "13:00")},  # same side, S1 already out
        {"date": pd.Timestamp("2025-03-05").date(), "side": 1, "R": -1.0, "entry_time": _t("2025-03-05", "13:00")},  # other side
        {"date": pd.Timestamp("2025-03-06").date(), "side": -1, "R": 2.0, "entry_time": _t("2025-03-06", "13:00")},  # alone
    ])
    r = O.compare(s1, c10)
    assert r["days_both"] == 3 and r["c10_days_s1_same_side"] == 2 and r["c10_while_s1_open_same_side"] == 1
    assert r["stacked_day_avg"] == 3.0 and r["c10_avg_stacked"] == 2.0
    assert r["days_both_lost"] == 1 and r["active_days"] == 4
    assert abs(r["combined_daily_avg"] - (3.0 - 2.0 - 0.5 + 2.0) / 4) < 1e-9
    assert "doubled" in O.report({"x": r})


def test_c10_replay_runs_and_trades_a_strong_morning():
    days = pd.bdate_range("2025-03-03", periods=30)
    rows = []
    for j, d in enumerate(days):
        up = j == len(days) - 1                        # the last day: a steady rise from the open into 13:00
        base = 100.0
        for ts in pd.date_range(f"{d.date()} 09:00", f"{d.date()} 16:59", freq="1min", tz=NY):
            m = ts.hour * 60 + ts.minute
            if up:
                p = base + max(0, min(m, 790) - 570) * 0.02          # +4.4 by 13:00, then flat
            else:
                p = base + 0.3 * np.sin(m / 7.0)
            rows.append((ts.tz_convert("UTC"), p))
    t, p = zip(*rows)
    p = np.asarray(p)
    m = pd.DataFrame(index=pd.DatetimeIndex(t))
    for k in "ohlc":
        v = p + (0.05 if k == "h" else -0.05 if k == "l" else 0)
        m[f"bid_{k}"], m[f"ask_{k}"] = v - 0.01, v + 0.01
    c = O.c10_trades(m, "2025-03-03", "2025-04-15")
    assert list(c.side) == [1] and c.date.iloc[0] == days[-1].date()
