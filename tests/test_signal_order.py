"""Signals come out in time order (GPT Stoic SBS audit, Dec 17 2026): mirror detectors used to list every long, then
every short, and the simulator's one-trade-at-a-time check then dropped an earlier short behind a later long."""
import pandas as pd

from fxagents.config import load_config
from fxagents.indicators import resample_ohlc
from fxagents.sim import Mgmt, backtest, synth_1m
from fxagents.strategies.base import RawSignal, Strategy

CFG = load_config()
TZ = "America/New_York"


class LongsThenShorts(Strategy):
    name = "test_longs_then_shorts"

    def __init__(self, at_long, at_short, **kw):
        super().__init__(**kw)
        self.at_long, self.at_short = at_long, at_short

    def _scan(self, df, ctx):
        C, a = df["close"].to_numpy(), ctx["atr"]
        out = [RawSignal(i, 1, C[i], C[i] - 2 * a[i], "long") for i in self.at_long]
        out += [RawSignal(i, -1, C[i], C[i] + 2 * a[i], "short") for i in self.at_short]
        return out                                                    # longs first, like strategies/smc._mirror


def test_signals_are_chronological_and_an_earlier_short_survives():
    df = resample_ohlc(synth_1m(24500, 0.013, pd.Timestamp("2026-09-08 09:30", tz=TZ), 3, 7), "5min")
    ctx = Strategy.context(df)
    n = len(df)
    early, late = n // 8, n * 3 // 4                                  # far apart: the short is closed by then
    st = LongsThenShorts([late], [early])
    sigs = st.scan(df, ctx)
    assert [s.i for s in sigs] == [early, late]
    tr = backtest(st, df, ctx, Mgmt.from_cfg(CFG), [["00:00", "23:59"]], "23:59")
    assert sorted(t["side"] for t in tr) == [-1, 1]
