"""Gold breakout EMA exit (registered Dec 14 2026): same entries as gold_trail; once +0.5R, out at the next minute's
open after a completed mid candle closes beyond EMA(9) against the trade. No look-ahead, the stop never moves."""
import numpy as np
import pandas as pd
import pytest

from fxagents import gold_ema as E
from fxagents import gold_trail as GT
from tests.test_breakout import frame, two_days


def _break_then(after):
    """Range 99.5–100.5 (00–07 broker), break up at 07:00 broker (04:00 UTC), then the given minute prices."""
    return two_days([100.0] * 100 + [99.5] * 10 + [100.0] * 90 + [100.5] * 10 + [100.0] * 210 + list(after))


def _giveback():
    up = list(np.round(np.linspace(100.6, 102.0, 60), 3))           # a steady run to about +1.3R
    down = list(np.round(np.linspace(102.0, 98.0, 400), 3))        # then a steady reversal through the stop
    return _break_then([100.6] * 5 + up + [102.0] * 30 + down + [98.0] * 600)


def test_base_matches_gold_trail():
    rng = np.random.default_rng(7)
    px = 2000 + np.cumsum(rng.normal(0, 0.8, 1440 * 10))
    m1 = frame(px, start="2025-03-02 21:00", spread=0.3)
    m1 = m1[m1.index.dayofweek < 5]
    t, g = E.trades(m1), GT.trades(m1)
    assert len(t) == len(g) > 3
    assert np.allclose(t.R_base, g.R_base) and (t.entry_time.values == g.entry_time.values).all()


def test_giveback_is_closed_in_profit_after_a_candle_close():
    m1 = _giveback()
    r = E.trades(m1).iloc[0]
    assert r.side == 1 and r.R_base == pytest.approx(-1, abs=0.05)        # the book: held through to the 1% stop
    assert r.why_ema9_15m == "ema" and r.R_ema9_15m > 0.5                 # the EMA exit banks most of the run
    assert r.why_ema9_5m == "ema" and r.R_ema9_5m >= r.R_ema9_15m - 1e-9  # 5m reacts no later than 15m here
    assert r.resumed_ema9_15m == False                                     # noqa: E712 — it really was a reversal


def test_exit_only_after_the_candle_closed_beyond_the_ema():
    m1 = _giveback()
    a = GT.arrays(m1)
    cd = E.candles(a, 15)
    j, side, entry, stop, risk, _, t1, *_ = GT.entries(a)[0]
    jx, px, why, _ = E.walk_ema(a, cd, j, t1, side, entry, stop, risk, "ema", 9, 0.5)
    ts = a["idx"][jx]
    assert why == "ema" and ts.minute % 15 == 0 and ts.second == 0       # the minute right after a 15m candle closed
    k = int(np.searchsorted(cd["done"], a["ns"][jx], side="right")) - 1
    assert cd["done"][k] == a["ns"][jx] and cd["c"][k] < cd[9][k]         # that candle closed below EMA 9
    assert not cd["c"][k - 1] < cd[9][k - 1] or cd["done"][k - 1] < a["ns"][j]   # the one before had not (after entry)
    assert px == a["bid_o"][jx]                                            # filled at the bid open of that minute


def test_not_armed_below_half_r_changes_nothing():
    m1 = _break_then([100.6] * 5 + [100.9] * 30 + list(np.linspace(100.9, 98.0, 300)) + [98.0] * 600)  # best ≈ +0.2R
    r = E.trades(m1).iloc[0]
    for name in E.RULES:
        assert r[f"R_{name}"] == pytest.approx(r.R_base) and r[f"why_{name}"] == r.why_base


def test_one_r_arming_waits_for_one_r():
    up = list(np.linspace(100.6, 101.4, 40))                                # best ≈ +0.7R: arms 0.5R, not 1R
    m1 = _break_then([100.6] * 5 + up + [101.4] * 30 + list(np.linspace(101.4, 98.0, 300)) + [98.0] * 600)
    r = E.trades(m1).iloc[0]
    assert r.why_ema9_15m == "ema" and r.why_ema9_15m_1r != "ema"
    assert r.R_ema9_15m_1r == pytest.approx(r.R_base)


def test_judge_gates_and_control():
    m1 = _giveback()
    t = E.trades(m1)
    j = E.judge(t, E.PRIMARY, "2025-03-04")
    assert set(j["gates"]) == {"changed ≥ 100", "95% range above 0", "both halves > 0", "beats the control"}
    assert not j["pass"]                                                    # one trade can never pass
    assert E.judge(t, E.CONTROL, "2025-03-04")["gates"]["beats the control"] is False


def test_vault_refuses_without_a_seen_pass_and_runs_once(tmp_path, monkeypatch):
    monkeypatch.setitem(E.OUT, "seen", tmp_path / "seen")
    with pytest.raises(SystemExit, match="only if ema9_15m passed"):
        E.run("vault", out=tmp_path / "vault", m1=two_days([100.0] * 1440))
    m1 = _giveback()
    m1.index = m1.index + (pd.Timestamp("2022-03-01", tz="UTC") - m1.index[0])
    E.run("seen", out=tmp_path / "seen", m1=m1)
    md = (tmp_path / "seen" / "report.md").read_text()
    assert "EMA 9, 15m, armed +0.5R (primary)" in md and "Diagnosis" in md
    with pytest.raises(SystemExit, match="judged once"):
        E.run("seen", out=tmp_path / "seen", m1=m1)
