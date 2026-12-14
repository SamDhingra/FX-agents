"""yen_short paper book (Dec 14 2026): short USDJPY at 9:55 Tokyo on settlement days, stop 0.5% above the last price,
out at 10:30 Tokyo; skipped on other days and when the hour before has gaps. Same rules as fxagents.fx_clock_test."""
import asyncio
import copy

import numpy as np
import pandas as pd

from fxagents import fx_clock_test as FT
from fxagents.agents.core import Ctx
from fxagents.agents.gotobi_trader import STRATEGY, GotobiShortTrader, settlement_day
from fxagents.agents.setup_first import MODES, shadow_modes
from fxagents.broker import PaperBroker
from fxagents.bus import Bus
from fxagents.config import load_config
from fxagents.models import Bar
from fxagents.state import LiveState

CFG = load_config("config.yaml")


def yen_minutes(start="2025-03-03", days=12, seed=5, drop=None):
    idx = pd.date_range(start, periods=days * 1440, freq="1min", tz="UTC")
    idx = idx[idx.dayofweek < 5]
    p = 150 + np.cumsum(np.random.default_rng(seed).normal(0, 0.004, len(idx)))
    d = pd.DataFrame({"open": np.r_[p[0], p[:-1]], "high": p + 0.003, "low": p - 0.003, "close": p}, index=idx)
    if drop is not None:
        d = d.drop(d.index[(d.index >= drop) & (d.index < drop + pd.Timedelta("10min"))])
    return d


class Store:
    def __init__(self, m1, st): self.m, self.st = m1, st
    def m1(self, sym): return self.m[self.m.index < self.st.now]


class J:
    def __init__(self): self.signals = []
    def add_signal(self, s): self.signals.append(s)
    def trades(self, limit=50, status=None): return []


def run_book(m1):
    cfg = copy.deepcopy(CFG)
    st = LiveState(); st.equity = st.day_start_equity = st.equity_peak = 100000
    bus = Bus()
    closed = []
    bus.subscribe("position_closed", lambda ev: closed.append(ev["position"]))
    ctx = Ctx(cfg, bus, st, Store(m1, st), PaperBroker(cfg, st, bus), J(), None, None)
    tr = GotobiShortTrader(ctx); tr.start()
    sel = m1[(m1.index.hour == 0) & (m1.index.minute >= 50) | (m1.index.hour == 1)]

    async def go():
        for ts, r in sel.iterrows():
            st.now = ts + pd.Timedelta("1min"); st.last_prices["USDJPY"] = r.close
            b = Bar("USDJPY", ts, r.open, r.high, r.low, r.close, 1.0)
            await ctx.broker.on_bar(b)
            await tr.on_bar(b)
    asyncio.run(go())
    return tr, closed


def test_config_and_mode():
    assert "yen_short" in MODES and "yen_short" in shadow_modes(CFG)
    ic = CFG["instruments"]["USDJPY"]
    assert ic["trade"] is False and ic["research"] is False
    assert settlement_day(pd.Timestamp("2025-03-05")) == FT.settlement_day(pd.Timestamp("2025-03-05")) is True
    for d in pd.date_range("2025-01-01", "2025-12-31"):
        assert settlement_day(d) == FT.settlement_day(d)                  # the paper book and the test agree


def test_shorts_on_settlement_days_only_with_the_tested_times_and_stop():
    m1 = yen_minutes()                                   # Mar 3–14 2025: Mar 5, Mar 10, and Fri Mar 14 (the 15th is a Saturday)
    tr, closed = run_book(m1)
    taken = [s for s in tr.ctx.journal.signals if s["action"] == "taken"]
    days = sorted({pd.Timestamp(p.opened_ts).tz_convert("UTC").date() for p in closed})
    assert len(taken) == len(closed) == 3 and [str(d) for d in days] == ["2025-03-05", "2025-03-10", "2025-03-14"]
    for p in closed:
        o = pd.Timestamp(p.opened_ts).tz_convert("UTC")
        c = pd.Timestamp(p.closed_ts).tz_convert("UTC")
        assert (o.hour, o.minute) == (0, 55) and p.side == -1 and p.strategy == STRATEGY
        assert (c.hour, c.minute) == (1, 30) and p.exit_reason == "time_1030_tokyo"
        last = m1.close[o - pd.Timedelta("1min")]
        assert abs(p.initial_stop - last * 1.005) < 1e-9                  # 0.5% above the last price before the entry
        risk_usd = p.initial_qty * p.risk_per_unit * CFG["instruments"]["USDJPY"]["multiplier"]
        assert abs(risk_usd - 100000 * 0.005) / 500 < 0.02                # a full stop costs ≈ the 0.5% budget


def test_skips_a_day_with_gaps_before_the_fixing():
    m1 = yen_minutes(drop=pd.Timestamp("2025-03-05 00:20", tz="UTC"))
    tr, closed = run_book(m1)
    rej = [s for s in tr.ctx.journal.signals if s["action"] == "rejected"]
    assert len(closed) == 2 and rej and "candles before the fixing" in rej[0]["why"]
