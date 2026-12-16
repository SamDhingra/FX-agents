"""The new live owner page (Dec 14 2026): served at / for the owner (the older dashboard at /classic), trade charts from
memory or OANDA history with entry / stop / exit, hidden instruments left out of the desk."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd

from fxagents.live.chart import trade_chart
from fxagents.models import Leg, Position
from tests.test_live import live_client, login

NY = "America/New_York"


def m1_frame(start, n, p0=3700.0):
    idx = pd.date_range(start, periods=n, freq="1min", tz=NY)
    c = p0 + np.cumsum(np.random.default_rng(1).normal(0, .4, n))
    return pd.DataFrame({"open": c, "high": c + .3, "low": c - .3, "close": c}, index=idx)


def closed_trade(j, tid="t1", opened="2026-11-02 09:00", closed="2026-11-02 10:30"):
    ev = [{"ts": pd.Timestamp(opened, tz=NY).isoformat(), "kind": "entry", "price": 3700.0, "stop": 3663.0},
          {"ts": pd.Timestamp("2026-11-02 09:40", tz=NY).isoformat(), "kind": "stop_moved", "stop": 3690.0, "why": "+1R"},
          {"ts": pd.Timestamp(closed, tz=NY).isoformat(), "kind": "exit", "price": 3720.0, "reason": "target"}]
    j.db.execute("INSERT INTO trades(id,symbol,side,strategy,status,opened,closed,entry,exit_price,initial_stop,final_stop,"
                 "realized,r_multiple,exit_reason,events) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (tid, "XAUUSD", "LONG", "gold_breakout", "closed", pd.Timestamp(opened, tz=NY).isoformat(),
                  pd.Timestamp(closed, tz=NY).isoformat(), 3700.0, 3720.0, 3663.0, 3690.0, 54.0, 0.54, "target", json.dumps(ev)))
    j.db.commit()


def test_one_dashboard_for_the_owner_and_hidden_instruments(tmp_path, monkeypatch):
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    ctx.cfg["live_app"]["hide"] = ["US30", "US2000", "USDJPY"]
    login(c, "sam", "owner password 123", so)
    page = c.get("/").text                               # Dec 14 2026: the full dashboard is the only owner page
    assert "live_owner.js" in page and '"hide": ["US30", "US2000", "USDJPY"]' in page
    assert c.get("/classic").status_code in (401, 403, 404)
    desk = c.get("/api/live/desk").json()
    assert {m["symbol"] for m in desk["markets"]} == {"XAUUSD", "NDQ"}           # hidden ones are not on the desk


def test_bars_fall_back_to_oanda_history(tmp_path, monkeypatch):
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    recent = m1_frame("2026-11-02 08:00", 60)

    class Feed:
        syms = {"XAUUSD": "XAU_USD"}

        async def candles(self, name, gran, start=None, count=500):
            ts = pd.date_range(start, periods=120, freq="1min")
            return [{"time": t.isoformat(), "complete": True, "mid": {"o": "1", "h": "2", "l": "0.5", "c": "1.5"}} for t in ts]
    ctx.store, ctx.feed = SimpleNamespace(m1=lambda s: recent), Feed()
    login(c, "sam", "owner password 123", so)
    old = c.get("/api/bars", params={"symbol": "XAUUSD", "start": "2026-10-20T09:00:00-04:00", "end": "2026-10-20T10:00:00-04:00"}).json()
    assert old["source"] == "OANDA history" and len(old["bars"]) == 61 and old["bars"][0][0].startswith("2026-10-20T09:00")
    mem = c.get("/api/bars", params={"symbol": "XAUUSD", "start": "2026-11-02T08:10:00-05:00", "end": "2026-11-02T08:30:00-05:00"}).json()
    assert "source" not in mem and len(mem["bars"]) == 21                              # in memory: no broker call


def test_chart_for_a_closed_trade_from_memory(tmp_path, monkeypatch):
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    m1 = m1_frame("2026-11-01 20:00", 24 * 60)
    ctx.store = SimpleNamespace(m1=lambda s: m1)
    closed_trade(ctx.journal)
    ctx.state.now = pd.Timestamp("2026-11-02 14:00", tz=NY)
    assert c.get("/api/live/chart/t1").status_code == 401
    login(c, "sam", "owner password 123", so)
    r = c.get("/api/live/chart/t1").json()
    assert r["source"] == "memory" and r["tf"] == 1 and r["bars"]                # a 90-minute trade: 1-minute candles
    t0, t1 = pd.Timestamp("2026-11-02 09:00", tz=NY).timestamp(), pd.Timestamp("2026-11-02 10:30", tz=NY).timestamp()
    assert r["bars"][0][0] < t0 < t1 < r["bars"][-1][0]                       # context before and after the trade
    assert [m["kind"] for m in r["marks"]] == ["entry", "exit"] and r["marks"][1]["r"] == 0.54
    assert [s[1] for s in r["stops"]] == [3663.0, 3690.0, 3690.0]               # the stop as it moved
    assert r["target"] is None                                                  # gold breakout has no target
    r5 = c.get("/api/live/chart/t1?tf=5").json()
    assert r5["tf"] == 5 and 0 < len(r5["bars"]) < len(r["bars"])
    assert c.get("/api/live/chart/nope").status_code == 404


def test_chart_falls_back_to_oanda_history_and_open_positions():
    calls = []

    class Feed:
        syms = {"XAUUSD": "XAU_USD"}

        async def candles(self, name, gran, start=None, count=500):
            calls.append((name, gran))
            ts = pd.date_range(start, periods=300, freq="5min")
            return [{"time": t.isoformat(), "complete": True, "mid": {"o": "1", "h": "2", "l": "0.5", "c": "1.5"}} for t in ts]

    st = SimpleNamespace(now=pd.Timestamp("2026-11-02 12:00", tz=NY), positions={})
    p = Position("XAUUSD", 1, "smc_mss:5m@pb-xau-3c77", 3690.0, 3690.0, 10.0, 1.0,
                 pd.Timestamp("2026-11-02 10:00", tz=NY).to_pydatetime())
    p.add_leg(Leg(qty=1, price=3700.0, ts=p.opened_ts, kind="initial"))
    p.last_price = 3705.0
    p.risk_per_unit = 10.0
    st.positions[p.id] = p
    recent = m1_frame("2026-11-02 08:00", 60)                                     # memory starts too late → OANDA
    ctx = SimpleNamespace(state=st, store=SimpleNamespace(m1=lambda s: recent), feed=Feed(), journal=None)
    r = asyncio.run(trade_chart(ctx, p.id, 5))
    assert calls == [("XAU_USD", "M5")] and r["source"] == "OANDA history" and r["bars"]
    assert r["trade"]["status"] == "open" and r["target"] == 3710.0              # 1R target for a playbook cell
    assert [m["kind"] for m in r["marks"]] == ["entry"]


def test_desk_projects_stops_from_the_current_price(tmp_path, monkeypatch):
    """Dec 16 2026 (ChatGPT review): day P&L already contains the open P&L, so the 'if every stop is hit' figure is the
    loss from the current exit price to the stop (not entry to stop)."""
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    mult = float(ctx.cfg["instruments"]["XAUUSD"]["multiplier"])
    p = Position("XAUUSD", 1, "gold_breakout", 3680.0, 3680.0, 20.0, 99.0, pd.Timestamp("2026-11-02 09:00", tz=NY))
    p.add_leg(Leg(2.0, 3700.0, p.opened_ts, "initial"))
    p.last_price = 3690.0                                       # 10 under water; 10 more to the stop
    ctx.state.positions[p.id] = p
    login(c, "sam", "owner password 123", so)
    row = next(x for x in c.get("/api/live/desk").json()["positions"] if x["id"] == p.id)
    hs = float((ctx.cfg["shadow"].get("spread") or {}).get("XAUUSD", 0)) / 2
    assert row["risk_usd"] == round(20 * 2 * mult, 2)
    assert abs(row["to_stop_usd"] - round((10 - hs) * 2 * mult, 2)) < 0.02 and row["stop_missing"] is False


def test_desk_plans_warnings_decisions_and_room(tmp_path, monkeypatch):
    """Dec 16 2026 (Gemini + ChatGPT dashboard reviews): each trade's real target and deadline, warnings, the next
    decisions (holiday-aware) and the room left if every stop is hit — computed on the server."""
    import time as _t
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    st = ctx.state
    st.now = pd.Timestamp("2026-12-24 12:20", tz=NY)                      # Christmas Eve: indices stop 13:15
    ctx.cfg["mode"] = "live"
    st.equity, st.day_start_equity = 100000.0, 100000.0
    st.broker_sync_ts = _t.time() - 10
    c10 = Position("NDQ", 1, "c10_afternoon", 21290.0, 21290.0, 40.0, 99.0, pd.Timestamp("2026-12-23 13:00", tz=NY))
    c10.add_leg(Leg(1.0, 21330.0, c10.opened_ts, "initial")); c10.last_price = 21340.0
    c10.meta.update(target=21410.0, tp={"full": {"id": "9"}})
    s1 = Position("NDQ", 1, "na_mom", 21308.0, 21308.0, 72.0, 99.0, pd.Timestamp("2026-12-24 10:00", tz=NY))
    s1.add_leg(Leg(1.0, 21380.0, s1.opened_ts, "initial")); s1.last_price = 21340.0; s1.mfe_r = 1.2
    st.positions.update({c10.id: c10, s1.id: s1})
    login(c, "sam", "owner password 123", so)
    d = c.get("/api/live/desk").json()
    rows = {r["strategy"]: r for r in d["positions"]}
    assert rows["c10_afternoon"]["target"] == 21410.0 and rows["c10_afternoon"]["target_how"] == "rests at OANDA"
    assert rows["na_mom"]["target"] is None and "noise band" in rows["na_mom"]["plan"]
    assert rows["na_mom"]["deadline"] == "13:13" and rows["na_mom"]["deadline_why"] == "holiday early close"
    assert any("gave back" in h["text"] for h in rows["na_mom"]["hazards"])
    assert any(x["kind"] == "calendar" and "13:15" in x["text"] for x in d["decisions"])
    b = d["buffer"]
    assert b["to_stop_usd"] == round(sum(r["to_stop_usd"] for r in d["positions"]), 2) and not b["unknown"]
    cap = ctx.cfg["risk"]["daily_loss_limit_pct"] * 100000
    assert abs(b["room_usd"] - (cap + 0 - b["to_stop_usd"])) < 0.02
    assert d["status"]["env"] == "LIVE" and 5 <= d["status"]["sync_age_s"] <= 30


def test_gold_breakout_gain_in_five_minute_ranges(tmp_path, monkeypatch):
    from fxagents.live.web import gain_in_ranges
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    idx = pd.date_range("2026-12-15 06:00", periods=200, freq="1min", tz=NY)
    m1 = pd.DataFrame({"open": 3700.0, "high": 3701.0, "low": 3699.0, "close": 3700.0, "volume": 1.0}, index=idx)
    ctx.store = SimpleNamespace(m1=lambda s: m1)                 # every 5-min candle spans 2.0 → ATR 2.0
    p = Position("XAUUSD", 1, "gold_breakout", 3660.0, 3660.0, 37.0, 99.0, idx[0])
    p.add_leg(Leg(1.0, 3690.0, idx[0], "initial")); p.last_price = 3700.0
    hs = float((ctx.cfg["shadow"].get("spread") or {}).get("XAUUSD", 0)) / 2
    g = gain_in_ranges(ctx, p)
    assert g["atr"] == 2.0 and abs(g["x"] - (10 - hs) / 2) < 0.01 and "1 in 6" in g["band"]
    p.last_price = 3705.0
    assert "1 in 25" in gain_in_ranges(ctx, p)["band"]
    p.last_price = 3692.0
    assert "fragile" in gain_in_ranges(ctx, p)["band"]


def test_desk_sends_each_trade_a_trend_line_and_the_new_fonts_are_served(tmp_path, monkeypatch):
    from fxagents.live.web import spark
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    idx = pd.date_range("2026-12-15 09:00", periods=300, freq="1min", tz=NY)
    m1 = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(300.0), "volume": 1.0}, index=idx)
    ctx.store = SimpleNamespace(m1=lambda s: m1)
    p = Position("NDQ", 1, "na_mom", 1.0, 1.0, 1.0, 99.0, idx[100])
    v = spark(ctx, p)
    assert len(v) == 48 and v[0] == 100.0 and v[-1] == 299.0
    login(c, "sam", "owner password 123", so)
    assert c.get("/fonts/space-grotesk-700.woff").status_code == 200
    assert c.get("/fonts/nope.woff").status_code == 404
