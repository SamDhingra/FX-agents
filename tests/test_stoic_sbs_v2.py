"""stoic_sbs_v2 (registered Dec 17 2026): the Stoic SBS sequence to its stated definition."""
import numpy as np
import pandas as pd

from fxagents.bt import data, engine
from fxagents.bt.run import load_plugin

cls, _ = load_plugin("btplugins/stoic_sbs_v2.py")


def market(points, per=6, ltf_wiggle=True):
    """Minute prices walking through the 15m closes `points` (per 15m candles between points); inside each 15m
    candle the minutes go straight, with a small 3m zig-zag so lower-timeframe swings exist."""
    c15 = np.concatenate([np.linspace(a, b, per, endpoint=False) for a, b in zip(points[:-1], points[1:])] + [[points[-1]]])
    mins = np.concatenate([np.linspace(a, b, 15, endpoint=False) for a, b in zip(np.r_[c15[0], c15[:-1]], c15)])
    if ltf_wiggle:
        mins = mins + 0.08 * np.sin(np.arange(len(mins)) * 2 * np.pi / 9)
    idx = pd.date_range("2025-03-04 14:00", periods=len(mins), freq="1min", tz="UTC")   # 09:00 NY onwards
    o = np.r_[mins[0], mins[:-1]]
    d = pd.DataFrame(index=idx)
    for side, sh in (("bid", -0.01), ("ask", 0.01)):
        d[f"{side}_o"], d[f"{side}_c"] = o + sh, mins + sh
        d[f"{side}_h"], d[f"{side}_l"] = np.maximum(o, mins) + 0.02 + sh, np.minimum(o, mins) - 0.02 + sh
    return data.from_frame(d)


def raw(points, per=6, **kw):
    lead = [103 + 0.3 * np.sin(k) for k in range(320 // per + 2)]          # ≥ 300 setup candles of quiet first
    s = cls(use_bias=False, **kw)
    m = market(lead + points, per)
    return [r for r in s._raw(m) if r[1] == 1], m


# p0 100 → p1 104 → p2 102 → p3 108 → p4 101 → bounce 103 → second tap ~101.1 → up → 107
SEQ = [103, 100, 104, 102, 108, 101, 103, 101.1, 104.5, 107]


def test_full_sequence_fires_once_on_the_3m_break_after_the_second_tap():
    out, m = raw(SEQ)
    assert len(out) == 1
    t, side, stop, target, c, a, lv = out[0]
    assert abs(target - lv["p3"]) < 1e-9 and lv["p0"] < lv["p4"] < lv["p2"] and lv["p3"] > lv["p1"]
    assert stop < lv["tap"] <= lv["p4"] + 0.35 * 2 and c > lv["trigger"] and lv["trigger"] <= lv["neck"]


def test_no_second_tap_no_trade_and_a_deep_tap_kills_it():
    assert raw([103, 100, 104, 102, 108, 101, 103, 106, 107])[0] == []           # bounce, no return to p4
    assert raw([103, 100, 104, 102, 108, 101, 103, 96, 104.5, 107])[0] == []     # second low far under p4


def test_plugin_runs_mirrors_and_passes_the_lookahead_audit():
    from tests.test_h4_donchian import gold
    m = data.from_frame(gold(160, 9))
    s = cls(use_bias=False, min_target_r=0.0)
    sigs = s.signals(m)
    assert sigs and {x.side for x in sigs} == {1, -1}
    assert all((x.target - x.stop) * x.side > 0 for x in sigs)
    assert [x.t for x in sigs] == sorted(x.t for x in sigs)
    au = engine.lookahead_audit(s, m, sigs, n_check=6, warm_days=30)
    assert au["checked"] > 0 and au["failed"] == 0, au
    old = cls(definition="old", use_bias=False, min_target_r=0.0).signals(m)
    assert old                                                                    # the control runs too
