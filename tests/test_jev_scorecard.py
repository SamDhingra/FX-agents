"""The same-facts scorecard for the Jev gate (Dec 17 2026 amendment)."""
import numpy as np
import pandas as pd
import pytest

from fxagents import jev_scorecard as JS


def m1(days=70, seed=4):
    idx = pd.date_range("2025-01-01", periods=days * 1440, freq="1min", tz="UTC")
    idx = idx[idx.dayofweek < 5]
    rng = np.random.default_rng(seed)
    mid = 2600 + np.cumsum(rng.normal(0, 0.35, len(idx)))
    hi, lo = mid + rng.uniform(0, 0.4, len(idx)), mid - rng.uniform(0, 0.4, len(idx))
    d = pd.DataFrame(index=idx)
    for side, off in (("bid", -0.15), ("ask", 0.15)):
        d[f"{side}_o"], d[f"{side}_h"], d[f"{side}_l"], d[f"{side}_c"] = mid + off, hi + off, lo + off, mid + off
    for s in "ohlc":
        d[f"m_{s}"] = (d[f"bid_{s}"] + d[f"ask_{s}"]) / 2
    return d


def test_history_features_and_a_frozen_choice():
    data = m1()
    t = JS.history(data)
    assert len(t) > 30 and set(t.side) <= {1, -1}
    X = JS.features(data, t)
    assert list(X.columns) == list(JS.FEATURES)
    ok = X.dropna()
    assert len(ok) > 10 and (ok.late >= 0).all() and (ok.width_atr > 0).all()
    sc = JS.choose(t, X)
    assert sc["kind"] in ("ridge", "single") and set(sc["keep_rates"]) >= {"all"}
    k = JS.keep(sc, X)
    assert set(k.unique()) <= {0.0, 1.0}
    assert JS.keep(sc, X.iloc[:1] * np.nan).iloc[0] == 1.0          # missing facts → the scorecard abstains (keeps)


def test_features_use_only_the_past():
    data = m1()
    t = JS.history(data).iloc[[-5]]
    cut = data[data.index <= pd.Timestamp(t.entry_time.iloc[0]).floor("min")]
    a, b = JS.features(data, t), JS.features(cut, t)
    pd.testing.assert_frame_equal(a, b)                             # later prices change nothing


def test_ridge_learns_a_planted_fact_and_falls_back_when_keep_rate_is_lopsided():
    rng = np.random.default_rng(1)
    n = 600
    X = pd.DataFrame(rng.normal(size=(n, len(JS.FEATURES))), columns=list(JS.FEATURES))
    t = pd.DataFrame({"entry_time": pd.date_range("2021-01-04", periods=n, freq="3D", tz="UTC"),
                      "R": 0.8 * X.mom + rng.normal(0, 0.5, n)})
    sc = JS.choose(t, X)
    assert sc["kind"] == "ridge" and sc["coef"][JS.FEATURES.index("mom")] > 0.2
    t["R"] = 0.5 + 0.05 * X.mom                                     # positive almost everywhere → keeps ~100%
    sc = JS.choose(t, X)
    assert sc["kind"] == "single" and 0.4 < sc["keep_rates"]["all"] < 0.6


def test_fit_runs_once(tmp_path, monkeypatch):
    monkeypatch.setattr(JS, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(JS, "FIT_FROM", "2025-01-01")
    sc = JS.fit(tmp_path / "out", m1=m1())
    assert (tmp_path / "out" / "report.md").exists() and sc["fit"]["trades"] > 30
    with pytest.raises(SystemExit, match="already holds"):
        JS.fit(tmp_path / "out", m1=m1())
    (tmp_path / "frozen.json").write_text("{}")
    with pytest.raises(SystemExit, match="frozen"):
        JS.fit(tmp_path / "out2", m1=m1())
