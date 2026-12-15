"""Daily IBS swing (registered Dec 14 2026): decided at the daily close on bid candles, filled at the next open's ask,
exits at an open's bid, stop on the bid low (at the open on a gap), 2-bar limit, no entry at the open a trade closed,
financing per calendar day, the long-every-day control."""
import numpy as np
import pandas as pd
import pytest

from fxagents import ibs_test as I


def daily(rows, start="2022-03-01", spread=0.5):
    """rows: (open, high, low, close) bid candles, one per weekday, stamped at 17:00 NY (22:00 UTC)."""
    idx = pd.bdate_range(start, periods=len(rows)).tz_localize("UTC") + pd.Timedelta(hours=22)
    a = np.array(rows, float)
    d = pd.DataFrame({"bid_o": a[:, 0], "bid_h": a[:, 1], "bid_l": a[:, 2], "bid_c": a[:, 3]}, index=idx)
    for s in "ohlc":
        d[f"ask_{s}"] = d[f"bid_{s}"] + spread
    return d


FLAT = [(100, 101, 99, 100)] * 25            # true range 2 a day; the signal day's own range counts too (as the judge)


def test_dip_entry_next_open_ask_and_ibs_exit_next_open_bid():
    d = daily(FLAT + [(100, 101, 95, 95.5),          # IBS 0.083 < 0.2 → buy at the next open
                      (96, 97, 95, 96.5),             # IBS 0.75 > 0.5 → out at the next open
                      (97, 98, 96, 97), (97, 98, 96, 97)])
    t = I.trades(d, "dip", "NDQ")
    assert len(t) == 1
    r = t.iloc[0]
    assert r.entry_time == d.index[26] and r.entry == 96.5                   # next open's ask
    assert r.stop == pytest.approx(95.5 - 2.5 * (19 * 2 + 6) / 20)          # signal close − 2.5 ATR(20) = 90.0
    assert r.exit_time == d.index[27] and r.exit == 97 and r.why == "ibs"    # next open's bid
    fin = 0.05 * r.days / 365 * 96.5
    assert r.R == pytest.approx((97 - 96.5 - fin) / (96.5 - 90.0))
    assert r.R2x == pytest.approx((97 - 96.5 - 0.5 - 2 * fin) / 6.5)


def test_two_bar_limit_and_no_entry_at_the_exit_open():
    low = (100, 101, 95, 95.4)                                                # IBS < 0.2 every day
    d = daily(FLAT + [low, low, low, low, low, (100, 101, 99, 100), (100, 101, 99, 100), (100, 101, 99, 100)])
    t = I.trades(d, "dip", "US30")
    assert list(t.why) == ["2 bars", "2 bars"]
    assert t.entry_time.iloc[0] == d.index[26] and t.exit_time.iloc[0] == d.index[28]
    assert t.entry_time.iloc[1] == d.index[29]           # the close of bar 28 is not acted on: the trade closed at its open


def test_stop_inside_the_day_and_on_a_gap():
    d = daily(FLAT + [(100, 101, 95, 95.5), (96, 96, 89, 92), (92, 93, 91, 92)])
    s = I.trades(d, "dip", "NDQ").iloc[0]
    assert s.why == "stop" and s.exit == pytest.approx(90.0) and s.R < -0.9
    d2 = daily(FLAT + [(100, 101, 95, 95.5), (96, 97, 95, 95.2), (88, 89, 87, 88), (88, 89, 87, 88)])
    g = I.trades(d2, "dip", "NDQ").iloc[0]
    assert g.why == "stop (gap)" and g.exit == 88 and g.R < -1                # filled at the open, worse than the stop


def test_momentum_is_the_mirror_and_control_trades_every_day():
    d = daily(FLAT + [(100, 105, 99.5, 104.8), (105, 106, 104, 105.8), (106, 107, 103, 103.2), (103, 104, 102, 103)])
    t = I.trades(d, "momentum", "XAUUSD")
    assert len(t) == 1 and t.iloc[0].entry_time == d.index[26] and t.iloc[0].why == "ibs"   # 103.2 is IBS 0.05 < 0.5
    c = I.trades(d, "momentum", "XAUUSD", every_day=True)
    assert len(c) > len(t)


def test_block_ci_and_judge_gates():
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2021-01-04", periods=400).tz_localize("UTC")
    t = pd.DataFrame({"entry_time": days, "R": rng.normal(0.3, 0.5, 400), "R2x": rng.normal(0.25, 0.5, 400),
                      "R0": 0.3, "R10": 0.3, "why": "ibs", "days": 1.0})
    ctl = t.assign(R=rng.normal(0.0, 0.5, 400))
    lo, hi = I.block_ci(t)
    assert 0.2 < lo < 0.3 < hi < 0.4
    j = I.judge(t, ctl, "2021-10-01")
    assert j["pass"] and j["vs_control"] > 0.2 and j["vs_lo"] > 0
    j2 = I.judge(t, t.assign(R=t.R + 0.1), "2021-10-01")
    assert not j2["pass"] and not j2["gates"]["beats the long-every-day control"]


def test_run_writes_a_report_once_and_the_vault_waits(tmp_path, monkeypatch):
    rng = np.random.default_rng(3)
    root = tmp_path / "ibs_d"
    root.mkdir()
    n = 1500
    c = 100 + np.cumsum(rng.normal(0, 1, n))
    o = np.r_[c[0], c[:-1]]
    rows = np.c_[o, np.maximum(o, c) + 0.6, np.minimum(o, c) - 0.6, c]
    for sym in ("NDQ", "XAUUSD"):
        daily(rows, start="2020-11-02").rename_axis("time").reset_index().to_csv(root / f"{sym}_D.csv.gz", index=False)
    monkeypatch.setitem(I.OUT, "seen", tmp_path / "seen")
    monkeypatch.setitem(I.OUT, "vault", tmp_path / "vault")
    res = I.run("seen", root=root)
    assert res["dip"]["symbols"] == ["NDQ"] and res["momentum"]["symbols"] == ["XAUUSD"] and res["dip"]["n"] > 20
    md = (tmp_path / "seen" / "report.md").read_text()
    assert "long-every-day control" in md and "Each market" in md
    with pytest.raises(SystemExit, match="judged once"):
        I.run("seen", root=root)
    if not any(r.get("pass") for r in res.values()):
        with pytest.raises(SystemExit, match="only for a family that passed on seen"):
            I.run("vault", root=root)


# ── Dec 14 2026: the 200-day trend filter, judged on 2006–2015 ──────────────────────────────────────────────────────

def test_trend_filter_blocks_dips_below_the_200_day_average():
    up = [(100 + k * .1, 101 + k * .1, 99 + k * .1, 100 + k * .1) for k in range(230)]          # a steady rise
    dip_above = (123, 124, 118, 118.4)                                  # IBS 0.07, close still above the 200-day mean
    d = daily(up + [dip_above, (119, 121, 118.5, 120.5), (121, 122, 120, 121), (121, 122, 120, 121)])
    assert len(I.trades(d, "dip", "NDQ", trend=True)) == 1
    down = [(200 - k * .1, 201 - k * .1, 199 - k * .1, 200 - k * .1) for k in range(230)]       # a steady fall
    dip_below = (177, 178, 172, 172.4)
    d2 = daily(down + [dip_below, (173, 175, 172.5, 174.5), (175, 176, 174, 175), (175, 176, 174, 175)])
    assert len(I.trades(d2, "dip", "NDQ")) == 1 and len(I.trades(d2, "dip", "NDQ", trend=True)) == 0
    assert len(I.trades(d2, "dip", "NDQ", every_day=True, trend=True)) == 0      # the control is filtered too
    short = daily(up[:150] + [dip_above, (119, 121, 118.5, 120.5), (121, 122, 120, 121)])
    assert len(I.trades(short, "dip", "NDQ", trend=True)) == 0                  # fewer than 200 days: no entry


def test_run_old_judges_once_with_the_extra_gate(tmp_path):
    rng = np.random.default_rng(9)
    root, seen = tmp_path / "old", tmp_path / "seen"
    root.mkdir(); seen.mkdir()
    n = 3000
    c = 100 + np.cumsum(rng.normal(0.02, 1, n))
    o = np.r_[c[0], c[:-1]]
    rows = np.c_[o, np.maximum(o, c) + 0.8, np.minimum(o, c) - 0.8, c]
    for sym in ("NDQ", "US30", "XAUUSD"):
        daily(rows, start="2004-06-01").rename_axis("time").reset_index().to_csv(root / f"{sym}_D.csv.gz", index=False)
    r = I.run_old(root=root, seen_root=seen, out=tmp_path / "out")
    assert r["n"] > 10 and "beats the plain IBS dip rule" in r["gates"]
    md = (tmp_path / "out" / "report.md").read_text()
    assert "2006–2015 (unseen)" in md and "plain dip rule, 2006–2015" in md and "Each index" in md
    with pytest.raises(SystemExit, match="judged once"):
        I.run_old(root=root, seen_root=seen, out=tmp_path / "out")
