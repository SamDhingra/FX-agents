"""Jev gate check on the gold breakout (registered Dec 16 2026)."""
import json

import numpy as np
import pandas as pd

from fxagents import jev_gate as JG


def rows(n, seed=1, model="jev-1.14.0"):
    rng = np.random.default_rng(seed)
    out = []
    for i, d in enumerate(pd.bdate_range("2026-12-17", periods=n, tz="America/New_York")):
        p = float(rng.uniform(0.2, 0.8))
        r = (1.0 if p >= 0.5 else -1.0) * float(rng.uniform(0.2, 1.5))          # Jev "knows": kept trades win
        ev = [{"kind": "entry", "jev": p, "jev_source": "jev", "jev_model": model, "htf_aligned": int(rng.choice([1, -1]))}]
        out.append({"opened": (d + pd.Timedelta(hours=1)).isoformat(), "r_multiple": r, "events": json.dumps(ev)})
    return out


def test_only_pinned_model_live_answers_count():
    assert len(JG.qualifying(rows(10))) == 10
    assert len(JG.qualifying(rows(10, model="jev-1.15.0"))) == 0
    early = rows(3)
    early[0]["opened"] = "2026-12-10T08:00:00-05:00"
    assert len(JG.qualifying(early)) == 2


def test_a_filter_that_knows_passes_and_noise_does_not():
    t = JG.qualifying(rows(150))
    t["sc"] = (t.aligned > 0).astype(float)                                   # a control with no skill
    good = JG.judge(t)
    assert good["pass"] and good["vs_rule"] > 0 and good["vs_scorecard"] > 0
    assert good["diagnostics"]["spearman"] > 0.5 and good["diagnostics"]["brier_skill"] > -1
    t["sc"] = (t.p >= 0.5).astype(float)                                      # a control as good as Jev → no pass
    assert not JG.judge(t)["pass"]
    assert not JG.judge(t.drop(columns="sc"))["pass"]                         # no scorecard → never passes
    t = JG.qualifying(rows(150, seed=2))
    t["R"] = np.random.default_rng(3).normal(0, 1, len(t))                    # Jev knows nothing
    assert not JG.judge(t)["pass"]
