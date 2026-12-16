"""na_mom paper book (Dec 16 2026): Gemini's S1 on NDQ, the same trades as the registered test (contest_gemini)."""
import asyncio
import copy

import numpy as np
import pandas as pd

from fxagents import contest_gemini as G
from fxagents.agents.core import Ctx
from fxagents.agents.na_mom_trader import STRATEGY, NaMomTrader, day_context
from fxagents.agents.setup_first import MODES, shadow_modes
from fxagents.broker import PaperBroker
from fxagents.bus import Bus
from fxagents.config import load_config
from fxagents.models import Bar
from fxagents.state import LiveState

CFG = load_config("config.yaml")
NY = "America/New_York"


def ndq_minutes(days=45, seed=3):
    """09:00–16:59 NY minutes, a random walk with trending days, mid candles (open = the previous close)."""
    rng = np.random.default_rng(seed)
    out = []
    p = 18000.0
    for d in pd.bdate_range("2025-02-03", periods=days):
        drift = rng.normal(0, 0.00012)
        for ts in pd.date_range(f"{d.date()} 09:00", f"{d.date()} 16:59", freq="1min", tz=NY):
            o = p
            p = p * (1 + drift + rng.normal(0, 0.0006))
            out.append((ts.tz_convert("UTC"), o, max(o, p) + 1.0, min(o, p) - 1.0, p))
    return pd.DataFrame(out, columns=["ts", "open", "high", "low", "close"]).set_index("ts")


class Store:
    def __init__(self, m1, st): self.m, self.st = m1, st
    def m1(self, sym): return self.m[self.m.index < self.st.now]


class J:
    def __init__(self): self.signals = []
    def add_signal(self, s): self.signals.append(s)
    def trades(self, limit=50, status=None): return []


def run_book(m1):
    cfg = copy.deepcopy(CFG)
    cfg["shadow"]["spread"]["NDQ"] = 0.0
    st = LiveState(); st.equity = st.day_start_equity = st.equity_peak = 10_000_000   # the fake walk's stops are wide
    bus = Bus()
    closed = []

    def done(ev):
        p = ev["position"]
        if p.status == "open":                                     # a stop fill: what the position manager does
            p.status, p.exit_reason, p.closed_ts = "closed", "stop", st.now
            st.positions.pop(p.id, None)
        closed.append(p)
    bus.subscribe("position_closed", done)
    bus.subscribe("stop_filled", done)
    broker = PaperBroker(cfg, st, bus, slippage_ticks=0)
    ctx = Ctx(cfg, bus, st, Store(m1, st), broker, J(), None, None)
    tr = NaMomTrader(ctx); tr.start()

    async def go():
        for ts, r in m1.iterrows():
            st.now = ts + pd.Timedelta("1min"); st.last_prices["NDQ"] = r.close
            b = Bar("NDQ", ts, r.open, r.high, r.low, r.close, 1.0)
            await ctx.broker.on_bar(b)
            await tr.on_bar(b)
    asyncio.run(go())
    return tr, closed


def test_config_and_mode():
    assert "na_mom" in MODES and "na_mom" in shadow_modes(CFG)
    assert CFG["shadow"]["na_mom"]["symbols"] == ["NDQ"]


def test_bands_match_the_registered_test():
    m1 = ndq_minutes(days=20)
    bidask = pd.DataFrame(index=m1.index)
    for k, c in zip("ohlc", ("open", "high", "low", "close")):
        bidask[f"bid_{k}"] = bidask[f"ask_{k}"] = m1[c]
    ref = {str(c["date"]): c for c in G.s1_days(G.Minutes(bidask))}
    day = sorted(ref)[-1]
    c = day_context(m1, day, NY)
    assert c is not None
    for cp in G.CP_ALL:
        assert abs(c["ub"][cp] - ref[day]["ub"][cp]) < 1e-6 and abs(c["lb"][cp] - ref[day]["lb"][cp]) < 1e-6
    assert abs(c["prev"] - ref[day]["prev"]) < 1e-9 and c["gap_ok"] == ref[day]["gap_ok"]


def test_same_trades_as_the_registered_test():
    m1 = ndq_minutes()
    bidask = pd.DataFrame(index=m1.index)
    for k, c in zip("ohlc", ("open", "high", "low", "close")):
        bidask[f"bid_{k}"] = bidask[f"ask_{k}"] = m1[c]
    ref = G.s1_run(G.Minutes(bidask))["T"]
    tr, closed = run_book(m1)
    assert len(ref) >= 10 and all(p.strategy == STRATEGY for p in closed)
    got = sorted((pd.Timestamp(p.opened_ts).tz_convert("UTC"), p.side) for p in closed)
    want = sorted((t - pd.Timedelta(0), 1 if s == "long" else -1) for t, s in zip(ref.entry_time, ref.side))
    assert got == want
    why = {"time": "time_1558", "band": "band", "stop": "stop"}
    for p, (_, x) in zip(sorted(closed, key=lambda p: pd.Timestamp(p.opened_ts)), ref.sort_values("entry_time").iterrows()):
        assert p.exit_reason == why[x.why]
        assert pd.Timestamp(p.closed_ts).tz_convert("UTC") == x.exit_time + (pd.Timedelta("1min") if x.why == "stop" else pd.Timedelta(0))


def test_account_mode_respects_the_account_limits():
    cfg = copy.deepcopy(CFG)
    assert cfg["na_mom_account"]["enabled"] and cfg["na_mom_account"]["allow_live"] is False
    st = LiveState(); st.equity = st.day_start_equity = st.equity_peak = 10_000_000
    bus = Bus()
    m1 = ndq_minutes()
    ctx = Ctx(cfg, bus, st, Store(m1, st), PaperBroker(cfg, st, bus), J(), None, None)
    tr = NaMomTrader(ctx, on_account=True); tr.start()
    assert tr.name == "na_mom_trader" and tr.risk_pct == cfg["na_mom_account"]["risk_pct"]
    st.hold = "held by the owner"
    c = {"sig": {cp: 0.002 for cp in G.CP_ALL}, "open": 20000.0, "ub": {cp: 1e9 for cp in G.CP_ALL},
         "lb": {cp: 0.0 for cp in G.CP_ALL}}
    st.now = pd.Timestamp("2025-03-12 14:00", tz="UTC"); st.last_prices["NDQ"] = 20000.0
    asyncio.run(tr.enter("NDQ", 1, 600, c, 20010.0, Bar("NDQ", st.now - pd.Timedelta("1min"), 20000, 20001, 19999, 20000, 1)))
    rej = [s for s in ctx.journal.signals if s["action"] == "rejected"]
    assert rej and "held by the owner" in rej[0]["why"] and not st.positions


def test_risk_control_item():
    from fxagents import risk_controls as rc
    assert rc.ITEMS["na_mom"][1] == "na_mom_account" and "na_mom" in rc.BOOK_KEYS
    assert rc.get(CFG, "na_mom") == CFG["na_mom_account"]["risk_pct"]
