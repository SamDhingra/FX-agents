"""Gemini's contest strategies (research/contest/gemini/PREREGISTRATION_2026-12-15.md) on hand-built candles."""
import json

import numpy as np
import pandas as pd
import pytest

from fxagents import contest_gemini as G

SP = 0.02                                                   # bid/ask spread in the fake candles


def minutes(days: dict, start="09:00", end="16:59") -> pd.DataFrame:
    """days: {date string: f(local minute) -> mid, or (o, h, l, c)}. One bar per minute start..end NY."""
    rows = []
    for d, f in days.items():
        loc = pd.date_range(f"{d} {start}", f"{d} {end}", freq="1min", tz=G.NY)
        for ts in loc:
            v = f(ts.hour * 60 + ts.minute)
            if v is None:
                continue
            o, h, lo, c = (v, v, v, v) if np.isscalar(v) else v
            rows.append((ts.tz_convert("UTC"), o, h, lo, c))
    df = pd.DataFrame(rows, columns=["time", "o", "h", "l", "c"]).set_index("time")
    out = pd.DataFrame(index=df.index)
    for k in "ohlc":
        out[f"bid_{k}"] = df[k] - SP / 2
        out[f"ask_{k}"] = df[k] + SP / 2
    out["volume"] = 1
    return out


def weekdays(start: str, n: int) -> list[str]:
    return [str(d.date()) for d in pd.bdate_range(start, periods=n)]


def flat_history(m: int):
    """A valid S1 history day: 100 at 09:30, 100.2 from 09:31, 100.3 from 15:50 → σ = 0.002 at every half-hour."""
    return 100.0 if m <= 570 else 100.2 if m < 950 else 100.3


def s1_book(test_day):
    hist = weekdays("2025-03-03", 15)                         # 14 for σ (+ the first sets nothing before it)
    day = str(pd.bdate_range(hist[-1], periods=2)[1].date())
    return G.Minutes(minutes({**{d: flat_history for d in hist}, day: test_day})), day


def test_minutes_base_follows_daylight_saving():
    M = G.Minutes(minutes({"2025-01-15": lambda m: 100.0, "2025-07-15": lambda m: 100.0}))
    w, s = M.base[pd.Timestamp("2025-01-15").date()], M.base[pd.Timestamp("2025-07-15").date()]
    assert G._ts(w + 570 * G.MIN) == pd.Timestamp("2025-01-15 14:30", tz="UTC")
    assert G._ts(s + 570 * G.MIN) == pd.Timestamp("2025-07-15 13:30", tz="UTC")


def test_s1_bands_from_14_valid_sessions():
    M, day = s1_book(lambda m: 100.0)
    c = [x for x in G.s1_days(M) if str(x["date"]) == day][0]
    assert c["sig"][600] == pytest.approx(0.002) and c["prev"] == pytest.approx(100.3)
    assert c["ub"][600] == pytest.approx(100.3 * 1.0025) and c["lb"][600] == pytest.approx(100.0 * 0.9975)


def test_s1_long_breakout_held_to_1558():
    def day(m):
        return 100.0 if m == 570 else 100.2 if m < 599 else 100.7 if m == 599 else 100.8 if m < 958 else 101.0
    M, d = s1_book(day)
    r = G.s1_run(M)
    t = r["T"]
    assert len(t) == 1
    x = t.iloc[0]
    assert x.side == "long" and x.checkpoint == "10:00" and x.entry == pytest.approx(100.81)
    assert x.stop == pytest.approx(100.8 - 0.35)               # max(σ·open = 0.2, 0.35% of open = 0.35)
    assert x.why == "time" and x.exit == pytest.approx(100.99)
    assert x.R == pytest.approx((100.99 - 100.81) / (100.81 - 100.45))
    tw = r["twin"].iloc[0]                                     # control 1: the short twin leaves at 10:30 (back inside its band)
    assert tw.side == "short" and tw.why == "band" and tw.exit == pytest.approx(100.81)
    assert r["C1"].R.iloc[0] == pytest.approx((x.R + tw.R) / 2)
    c2 = r["C2"][r["C2"].entry_time.dt.tz_convert(G.NY).dt.date.astype(str) == d]
    assert len(c2) == 1 and c2.iloc[0].why == "time"           # control 2: long at 10:00, no band exit


def test_s1_band_exit_then_no_second_long():
    def day(m):
        return 100.0 if m == 570 else 100.2 if m < 599 else 100.7 if m == 599 else 100.8 if m < 689 else 100.5
    M, _ = s1_book(day)
    t = G.s1_run(M)["T"]
    assert len(t) == 1
    x = t.iloc[0]
    assert x.why == "band" and x.exit == pytest.approx(100.49)
    assert x.exit_time.tz_convert(G.NY).strftime("%H:%M") == "11:30"


def test_s1_stop_and_gap_through():
    def day(m):
        if m == 570:
            return 100.0
        if m < 599:
            return 100.2
        if m == 599:
            return 100.7
        return (100.8, 100.8, 100.40, 100.6) if m == 730 else 100.8 if m < 730 else 100.6
    M, _ = s1_book(day)
    x = G.s1_run(M)["T"].iloc[0]
    assert x.why == "stop" and x.exit == pytest.approx(100.45) and x.R == pytest.approx(-1.0)

    def gap(m):
        return day(m) if m < 730 else (100.3, 100.4, 100.2, 100.3) if m == 730 else 100.3
    M, _ = s1_book(gap)
    x = G.s1_run(M)["T"].iloc[0]
    assert x.why == "stop" and x.exit == pytest.approx(100.29)   # opened through the stop: filled at the bid open


def test_s1_short_and_gap_filter():
    def day(m):
        return 100.0 if m == 570 else 100.0 if m < 599 else 99.5 if m < 958 else 99.4
    M, _ = s1_book(day)
    x = G.s1_run(M)["T"].iloc[0]
    assert x.side == "short" and x.entry == pytest.approx(99.49) and x.stop == pytest.approx(99.5 + 0.35)
    M, _ = s1_book(lambda m: 97.0 if m < 599 else 96.0)       # opens 3.3% below the previous close: day skipped
    assert G.s1_run(M)["T"].empty


def r2k_history(m: int):
    return (100.0, 101.0, 99.0, 100.0) if m == 720 else 100.0   # RTH range 2% → TR 2.0


def test_s3_short_fade_and_controls():
    hist = weekdays("2025-03-03", 21)                         # 20 true ranges after the 21st
    d1, d2, d3 = [str(d.date()) for d in pd.bdate_range(hist[-1], periods=4)[1:]]

    def up(pct):                                           # up all day, back to 100 from 15:55 (next previous close)
        return lambda m: 100.0 * (1 + pct) if m < 955 else 100.0
    ndq = lambda m: 100.5 if m < 955 else 100.0             # noqa: E731  (NDQ +0.5% at 09:34 every test day)
    r = {**{d: r2k_history for d in hist}, d1: up(0.01), d2: up(0.004), d3: up(0.025)}
    n = {**{d: (lambda m: 100.0) for d in hist}, d1: ndq, d2: ndq, d3: ndq}
    out = G.s3_run(G.Minutes(minutes(r)), G.Minutes(minutes(n)))
    T, every, inv = out["T"], out["C1"], out["C2"]
    day = lambda t: t.entry_time.dt.tz_convert(G.NY).dt.date.astype(str).tolist()   # noqa: E731
    # d1: +1% vs NDQ +0.5% → the only strategy trade
    assert day(T) == [d1]
    x = T.iloc[0]
    assert x.side == "short" and x.entry == pytest.approx(100.99) and x.stop == pytest.approx(101.0 + 2.0)
    assert x.why == "time" and x.exit_time.tz_convert(G.NY).strftime("%H:%M") == "15:55"
    assert x.exit == pytest.approx(100.0 + SP / 2)
    assert day(every) == [d1, d2, d3]                          # control 1: every day with the checks in place
    assert day(inv) == [d2]                                    # control 2: up less than NDQ (d3 > 2% is in neither)


def daily(close: np.ndarray, start="2024-01-01", rng=0.5, spread=0.02) -> pd.DataFrame:
    idx = pd.bdate_range(start, periods=len(close), tz="UTC") + pd.Timedelta(hours=22)
    o = np.r_[close[0], close[:-1]]
    h, lo = np.maximum(o, close) + rng, np.minimum(o, close) - rng
    d = pd.DataFrame(index=idx)
    for k, v in zip("ohlc", (o, h, lo, close)):
        d[f"bid_{k}"], d[f"ask_{k}"] = v - spread / 2, v + spread / 2
    return d


def test_s2_breakout_then_channel_exit():
    c = np.r_[np.full(80, 100.0), [101.0, 102.0, 103.0, 104.0], np.full(15, 104.0), [102.5], np.full(10, 102.5)]
    P = G.s2_prep(daily(c))
    x = G.s2_strategy(P, "NDQ")[0]
    assert x["side"] == "long" and x["bar"] == 81             # close 101 > 20-day high 100.5 at bar 80 → next open
    assert x["stop"] == pytest.approx(P["o"][81] - 2 * P["atr"][80])
    assert x["entry"] == pytest.approx(P["o"][81] + 0.01)
    assert x["why"] == "channel" and x["exit"] == pytest.approx(102.5 - 0.01)   # close 102.5 < 10-day low 103.5


def test_s2_stop_then_same_close_may_enter():
    c = np.r_[np.full(80, 100.0), [101.0, 102.0, 103.0, 104.0], np.full(15, 104.0), [90.0], np.full(10, 90.0)]
    P = G.s2_prep(daily(c))
    rows = G.s2_strategy(P, "NDQ")
    assert rows[0]["why"] == "stop" and rows[0]["exit"] == pytest.approx(rows[0]["stop"])


def test_s2_forty_bar_exit_and_controls():
    c = np.r_[np.full(80, 100.0), 100.0 + np.arange(1, 61) * 0.6, np.full(30, 136.0)]
    d = daily(c)
    P = G.s2_prep(d)
    x = G.s2_strategy(P, "XAUUSD")[0]
    assert x["why"] == "40 bars" and x["days"] >= 54           # 40 daily bars ≈ 8 weeks
    assert x["R"] < (x["exit"] - x["entry"]) / x["risk"]      # financing charged
    A, B = d.index[0], d.index[-1]
    out = G.s2_run({"XAUUSD": d}, A, B)
    assert len(out["C2"]) == len(out["T"])                    # same entries, long
    assert len(out["C1"]) > 0


def test_s2_spread_and_exhaustion_filters():
    c = np.r_[np.full(80, 100.0), [101.0], np.full(20, 101.0)]
    wide = daily(c)
    wide.loc[wide.index[81], "ask_o"] += 1.0                  # 1% spread at the entry open
    assert G.s2_strategy(G.s2_prep(wide), "NDQ") == []
    big = daily(np.r_[np.full(80, 100.0), [110.0], np.full(20, 110.0)])
    assert G.s2_strategy(G.s2_prep(big), "NDQ") == []         # signal bar range > 2.5 ATR: skipped


def test_fin_alt_signs():
    assert G.fin_alt("NDQ", 1, 2023) == pytest.approx(0.0502 + 0.025)
    assert G.fin_alt("NDQ", -1, 2023) < 0                     # shorts earned interest in 2023
    assert G.fin_alt("USDJPY", 1, 2023) < 0                   # long USDJPY earned carry
    assert G.fin_alt("JP225", 1, 2021) == pytest.approx(-0.0005 + 0.025)


def test_run_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setitem(G.PERIODS, "seen", ("2025-03-20", "2025-05-01", "2025-04-10"))
    monkeypatch.setattr(G, "OUT", tmp_path / "out")
    root, droot = tmp_path / "export", tmp_path / "export" / "tsmom_d"
    (root / "holdout_m1").mkdir(parents=True)
    droot.mkdir(parents=True)
    days = weekdays("2025-03-03", 45)
    rs = np.random.default_rng(1)
    paths = {d: rs.normal(0, 0.004) for d in days}
    nd = {d: (lambda m, s=s: 100.0 if m == 570 else 100.0 * (1 + s * min(1.0, (m - 570) / 120))) for d, s in paths.items()}
    r2 = {d: (lambda m, s=s: (100 * (1 + s), 101.0, 99.0, 100 * (1 + s)) if m == 720 else 100 * (1 + s)) for d, s in paths.items()}
    minutes(nd).reset_index().to_csv(root / "holdout_m1" / "NDQ_M1.csv.gz", index=False)
    minutes(r2).reset_index().to_csv(root / "holdout_m1" / "US2000_M1.csv.gz", index=False)
    c = 100 + np.cumsum(rs.normal(0, 1, 420))
    for s in G.S2_SYMS:
        daily(c, start="2024-06-03").reset_index(names="time").to_csv(droot / f"{s}_D.csv.gz", index=False)
    res = G.run("seen", root=root, droot=droot)
    rep = (tmp_path / "out" / "gem_contest_seen" / "report.md").read_text()
    assert set(res) == {"s1", "s2", "s3"} and "Gemini's contest strategies" in rep
    assert all(not r["pass"] for r in res.values())           # far fewer than 100 trades
    summ = json.loads((tmp_path / "out" / "gem_contest_seen" / "summary.json").read_text())
    assert "coverage" in summ
    with pytest.raises(SystemExit, match="judged once"):
        G.run("seen", root=root, droot=droot)


def test_run_stops_before_anything_when_data_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "OUT", tmp_path / "out")
    with pytest.raises(SystemExit, match="nothing was run"):
        G.run("seen", root=tmp_path, droot=tmp_path)
    assert not (tmp_path / "out").exists()


def test_vault_needs_a_seen_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "OUT", tmp_path)
    (tmp_path / "gem_contest_seen").mkdir()
    (tmp_path / "gem_contest_seen" / "summary.json").write_text(json.dumps({"s1": {"pass": False}}))
    with pytest.raises(SystemExit, match="none did"):
        G.run("vault", root=tmp_path, droot=tmp_path)
