"""Forex clock trades (registered Dec 14 2026): Tokyo / London times, settlement days, bid/ask fills, stops from the
last close, controls, the author's switch, and a planted settlement-day effect that the test must find."""
import numpy as np
import pandas as pd
import pytest

from fxagents import fx_clock_test as F


def m5(start, end, base=150.0, spread=0.01, seed=0, bump=None):
    """5-minute bid/ask frame with a flat random walk; bump(ts_index) adds a drift in price units per bar."""
    idx = pd.date_range(start, end, freq="5min", tz="UTC")
    idx = idx[idx.dayofweek < 5]
    step = np.random.default_rng(seed).normal(0, base * 0.0001, len(idx))
    if bump is not None:
        step = step + bump(idx)
    mid = base + np.cumsum(step)
    d = pd.DataFrame(index=idx)
    for s, sh in (("bid", -spread / 2), ("ask", spread / 2)):
        d[f"{s}_o"] = mid + sh
        d[f"{s}_c"] = mid + sh
        d[f"{s}_h"] = mid + sh + base * 0.00005
        d[f"{s}_l"] = mid + sh - base * 0.00005
    for s in "ohlc":
        d[f"m_{s}"] = (d[f"bid_{s}"] + d[f"ask_{s}"]) / 2
    return d


def test_clocks_and_settlement_days():
    assert F.utc_at(pd.Timestamp("2024-03-05"), (9, 30), "Tokyo") == pd.Timestamp("2024-03-05 00:30", tz="UTC")
    assert F.utc_at(pd.Timestamp("2024-01-10"), (9, 0), "London") == pd.Timestamp("2024-01-10 09:00", tz="UTC")
    assert F.utc_at(pd.Timestamp("2024-07-10"), (9, 0), "London") == pd.Timestamp("2024-07-10 08:00", tz="UTC")   # UK summer time
    assert F.settlement_day(pd.Timestamp("2024-03-05")) and not F.settlement_day(pd.Timestamp("2024-03-06"))
    assert F.settlement_day(pd.Timestamp("2024-05-24"))          # Friday; Saturday 25th is a settlement date
    assert not F.settlement_day(pd.Timestamp("2024-05-23"))


def test_one_trade_fills_and_exits_on_the_right_bars():
    d = m5("2024-03-04", "2024-03-06")
    t0, t1 = pd.Timestamp("2024-03-05 00:30", tz="UTC"), pd.Timestamp("2024-03-05 00:55", tz="UTC")
    r = F.one(d, "USDJPY", +1, t0, t1, 0.5)
    assert r["entry_time"] == t0 and r["entry"] == d.ask_o[t0] and r["exit"] == d.bid_o[t1] and r["why"] == "time"
    assert r["stop"] == pytest.approx(d.bid_c[t0 - F.FIVE] * 0.995)
    s = F.one(d, "USDJPY", -1, t1, pd.Timestamp("2024-03-05 01:30", tz="UTC"), 0.5)
    assert s["entry"] == d.bid_o[t1] and s["exit"] == d.ask_o[pd.Timestamp("2024-03-05 01:30", tz="UTC")]
    gap = d.copy()
    gap.loc[gap.index > t0 + F.FIVE, ["bid_o", "bid_l"]] -= 5                  # a crash after the entry bar
    g = F.one(gap, "USDJPY", +1, t0, t1, 0.5)
    assert g["why"] == "stop (gap)" and g["R"] < -1
    holed = d.drop(t0 - 3 * F.FIVE)
    assert F.one(holed, "USDJPY", +1, t0, t1, 0.5) is None                     # a bar missing in the hour before


def test_controls_and_switch():
    d = m5("2024-01-01", "2024-03-31")
    t = F.run_trade(d, "yen_buy", "2024-01-01", "2024-04-01")
    c = F.run_trade(d, "yen_buy", "2024-01-01", "2024-04-01", control=True)
    assert all(F.settlement_day(x.tz_convert(None).normalize()) for x in t.entry_time)
    assert not any(F.settlement_day(x.tz_convert(None).normalize()) for x in c.entry_time)
    assert "switch_on" in t and t.switch_on.all()                              # fewer than 140 signals: always on
    e = F.run_trade(d, "euro_short", "2024-01-01", "2024-04-01", control=True)
    assert (e.entry_time.dt.hour == 1).all()                                   # 01:00 London in winter = 01:00 UTC


def test_planted_settlement_effect_is_found(tmp_path, monkeypatch):
    def bump(idx):                                                             # USDJPY rises 9:30–9:55 Tokyo on settlement days
        tk = idx + pd.Timedelta(hours=9)
        on = np.array([F.settlement_day(pd.Timestamp(x).normalize()) for x in tk.tz_convert(None)])
        mins = tk.hour * 60 + tk.minute
        return np.where(on & (mins >= 570) & (mins < 595), 0.02, 0.0)
    root = tmp_path / "fx_m5"
    root.mkdir()
    d = m5("2020-12-01", "2023-06-30", bump=bump, spread=0.004, seed=2)
    d.drop(columns=[c for c in d.columns if c.startswith("m_")]).rename_axis("time").reset_index().to_csv(root / "USDJPY_M5.csv.gz", index=False)
    monkeypatch.setitem(F.OUT, "seen", tmp_path / "seen")
    res = F.run("seen", root=root)
    yb = res["yen_buy"]
    assert yb["n"] > 100 and yb["avg"] > 0 and yb["vs_control"] > 0 and yb["lo"] > 0
    assert res["euro_short"]["n"] == 0                                         # no EURUSD file
    assert "Where the edge goes" in (tmp_path / "seen" / "report.md").read_text()
    with pytest.raises(SystemExit, match="judged once"):
        F.run("seen", root=root)
