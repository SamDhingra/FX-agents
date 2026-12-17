"""Gold breakout × SMC zones and liquidity (registered Dec 17 2026)."""
import json

import numpy as np
import pandas as pd
import pytest

from fxagents import gold_smc as GS


def m1(days=45, seed=7, drift=0.0):
    idx = pd.date_range("2025-03-03", periods=days * 1440, freq="1min", tz="UTC")
    idx = idx[idx.dayofweek < 5]
    rng = np.random.default_rng(seed)
    mid = 2600 + np.cumsum(rng.normal(drift, 0.45, len(idx)))
    hi, lo = mid + rng.uniform(0, 0.5, len(idx)), mid - rng.uniform(0, 0.5, len(idx))
    op = np.r_[mid[0], mid[:-1]]
    d = pd.DataFrame(index=idx)
    for side, off in (("bid", -0.15), ("ask", 0.15)):
        d[f"{side}_o"], d[f"{side}_h"] = op + off, np.maximum(hi, op) + off
        d[f"{side}_l"], d[f"{side}_c"] = np.minimum(lo, op) + off, mid + off
    for s in "ohlc":
        d[f"m_{s}"] = (d[f"bid_{s}"] + d[f"ask_{s}"]) / 2
    return d


def test_fvg_found_and_dies_on_a_close_through():
    ix = pd.date_range("2025-01-01", periods=40, freq="1h", tz="UTC")
    o = np.full(40, 100.0); h = o + 1; l = o - 1; c = o.copy()
    h[21], l[21], c[21], o[21] = 110, 100, 109, 101        # displacement
    o[22:], c[22:], l[22:], h[22:] = 109, 109, 105, 111     # candle 22 low 105 > candle 20 high 101 → bullish gap 101..105
    c[30], l[30] = 100, 99                                  # closes below 101 → dead
    b = pd.DataFrame({"o": o, "h": h, "l": l, "c": c}, index=ix)
    b["atr"] = 2.0
    b["end"] = ix.as_unit("ns").asi8
    b["start"] = b["end"] - 3_600_000_000_000
    z = GS.zones_tf(b, "1h", 240)
    f = z[(z.kind == "fvg") & (z.side == 1) & (z.lo == 101) & (z.hi == 105)]
    assert len(f) == 1 and f.born.iat[0] == b.end.iat[22] and f.dead.iat[0] == b.end.iat[30]


def test_zones_are_causal():
    data = m1(20)
    cut = data.index[len(data) * 2 // 3]
    full, _ = GS.all_zones(data)
    part, _ = GS.all_zones(data[data.index <= cut])
    t = int(cut.as_unit("ns").value) - 3 * 3_600_000_000_000            # well inside the cut data
    key = ["kind", "tf", "side", "lo", "hi", "born"]
    a = GS._alive(full, t)[key].sort_values(key).reset_index(drop=True)
    b = GS._alive(part, t)[key].sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)
    assert set(full.kind) >= {"fvg", "ob", "dtfx", "sd"}


def test_blocked_is_ahead_only():
    z = pd.DataFrame({"kind": ["fvg"] * 3, "tf": ["1h"] * 3, "side": [-1, -1, 1], "lo": [101.0, 120.0, 100.5],
                      "hi": [103.0, 125.0, 102.0], "born": [0, 0, 0], "dead": [10, 10, 10], "fresh": [10, 10, 10]})
    assert list(GS.blocked(z, 5, 1, 100.0, 4.0).lo) == [101.0]        # within 0.25R = 1 ahead; the +1 zone does not count
    assert GS.blocked(z, 5, -1, 102.5, 4.0).lo.tolist() == [100.5]    # for a short the bullish zone below blocks
    z.loc[0, "fresh"] = 4                                             # revisited before t → no longer an obstacle
    assert GS.blocked(z, 5, 1, 100.0, 4.0).empty


def test_run_once_and_vault_needs_a_seen_pass(tmp_path, monkeypatch):
    for p in GS.PERIODS:
        monkeypatch.setitem(GS.OUT, p, tmp_path / p)
    monkeypatch.setitem(GS.PERIODS, "seen", (["x"], "2025-03-01", "2025-06-01", "2025-03-20"))
    res = GS.run("seen", m1=m1())
    rep = (tmp_path / "seen" / "report.md").read_text()
    assert "H1" in rep and "H2" in rep and "H3" in rep and res["H1"]["n"] > 10
    with pytest.raises(SystemExit, match="judged once"):
        GS.run("seen", m1=m1())
    s = json.loads((tmp_path / "seen" / "summary.json").read_text())
    if not any(s[k]["pass"] for k in ("H1", "H2", "H3")):
        with pytest.raises(SystemExit, match="only for a primary"):
            GS.run("vault", m1=m1())
