"""The same-facts control for the Jev gate (amendment of Dec 17 2026 to research/jev_gate/PREREGISTRATION_2026-12-16.md,
committed before any forward trade's result is read).

Jev is shown, at each gold breakout fill: the side, entry and stop, the overnight range, the time, the Daily/4H/1H bias
and where price sits against yesterday's high/low, and the last 40 15-minute candles. This builds price-only versions
of those facts and fits one frozen ridge scorecard on the gold breakout's own history before Dec 17 2026. In the gate,
Jev must beat this scorecard on the same forward trades, not only the "bias agrees" rule.

Features (all from mid prices strictly before the entry minute, signed so + means "in the trade's favour"):
    width_atr  overnight range height ÷ daily ATR(20)
    late       hours from the range end (07:00 GMT+3) to the fill
    mom        last 8 completed 15-minute candles' move in the trade's direction ÷ 15-minute ATR(14)
    beyond     entry past yesterday's high (long) / low (short) ÷ daily ATR(20)
    trend      yesterday's close vs its 20-day average, in the trade's direction ÷ daily ATR(20)

    python -m fxagents.jev_scorecard fit      (./fx.sh jevgate fit) → data/year_test/jev_gate_fit/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .breakout_test import MIN_RANGE_MIN, RANGE_END, to_broker

FEATURES = ("width_atr", "late", "mom", "beyond", "trend")
CLIP = (-1.5, 3.0)                 # R is clipped to this before fitting so a few big runners don't set the weights
FIT_FROM, FIT_UNTIL = "2021-01-01", "2026-12-17"
STRETCHES = (("2021–2023", "2021-01-01", "2024-01-01"), ("2024–2026", "2024-01-01", "2026-12-17"))
KEEP_BAND = (0.30, 0.80)           # the ridge rule's keep rate must sit in this band in BOTH stretches, else fallback
FROZEN = Path("research/jev_gate/scorecard.json")
OUT = Path("data/year_test/jev_gate_fit")
EXPORT_SETS = ("holdout_m1", "dev_m1")


# ── features ──────────────────────────────────────────────────────────────
def _daily(m1: pd.DataFrame) -> pd.DataFrame:
    day, mins = to_broker(m1.index)
    g = pd.DataFrame({"h": m1["m_h"].to_numpy(), "l": m1["m_l"].to_numpy(), "c": m1["m_c"].to_numpy(),
                      "day": day, "min": mins})
    d = g.groupby("day").agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
    pc = d.c.shift()
    tr = pd.concat([d.h - d.l, (d.h - pc).abs(), (d.l - pc).abs()], axis=1).max(axis=1)
    rng = g[g["min"] < RANGE_END].groupby("day").agg(rh=("h", "max"), rl=("l", "min"), rn=("h", "size"))
    out = pd.DataFrame({"atrd": tr.rolling(20, min_periods=20).mean().shift(),     # known before the day starts
                        "pdh": d.h.shift(), "pdl": d.l.shift(), "pdc": d.c.shift(),
                        "sma20": d.c.rolling(20, min_periods=20).mean().shift()})
    return out.join(rng)


def _m15(m1: pd.DataFrame) -> pd.DataFrame:
    r = m1.resample("15min", label="right", closed="left")                       # label = the candle's END
    b = pd.DataFrame({"h": r["m_h"].max(), "l": r["m_l"].min(), "c": r["m_c"].last()}).dropna()
    pc = b.c.shift()
    tr = pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1)
    b["atr"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    return b


def features(m1: pd.DataFrame, trades: pd.DataFrame) -> pd.DataFrame:
    """One row per trade (entry_time UTC, side ±1, entry) → the five features; NaN where history is too short."""
    d, b = _daily(m1), _m15(m1)
    ends = b.index.as_unit("ns").asi8
    rows = []
    for t in trades.itertuples(index=False):
        ts = pd.Timestamp(t.entry_time).tz_convert("UTC").floor("min")
        day, mins = (int(x[0]) for x in to_broker(pd.DatetimeIndex([ts])))
        side, entry = int(t.side), float(t.entry)
        f = dict.fromkeys(FEATURES, np.nan)
        if day in d.index:
            r = d.loc[day]
            a = r.atrd
            if np.isfinite(a) and a > 0 and r.rn >= MIN_RANGE_MIN:
                f["width_atr"] = (r.rh - r.rl) / a
                f["beyond"] = side * (entry - (r.pdh if side > 0 else r.pdl)) / a
                f["trend"] = side * (r.pdc - r.sma20) / a
            f["late"] = (mins - RANGE_END) / 60
        k = int(np.searchsorted(ends, ts.as_unit("ns").value, side="right")) - 1   # last candle complete at the fill
        if k >= 8 and np.isfinite(b.atr.iat[k]) and b.atr.iat[k] > 0:
            f["mom"] = side * (b.c.iat[k] - b.c.iat[k - 8]) / b.atr.iat[k]
        rows.append(f)
    return pd.DataFrame(rows, columns=list(FEATURES), index=trades.index)


# ── the frozen scorecard ──────────────────────────────────────────────────
def fit_ridge(X: pd.DataFrame, R: pd.Series) -> dict:
    """Ridge on standardized features, clipped R, alpha = n (strong: roughly halves every weight); intercept free."""
    ok = X.notna().all(axis=1) & R.notna()
    X, y = X[ok].to_numpy(float), R[ok].clip(*CLIP).to_numpy(float)
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    n = len(y)
    beta = np.linalg.solve(Z.T @ Z + n * np.eye(Z.shape[1]), Z.T @ (y - y.mean()))
    return {"kind": "ridge", "features": list(FEATURES), "mean": mu.tolist(), "std": sd.tolist(), "coef": beta.tolist(),
            "intercept": float(y.mean()), "alpha": float(n), "clip": list(CLIP), "n": int(n),
            "keep_if": "predicted clipped R > 0"}


def best_single(X: pd.DataFrame, R: pd.Series) -> dict:
    """Fallback: the one feature and direction whose median split keeps the trades with the highest mean R."""
    best = None
    for f in FEATURES:
        x = X[f]
        ok = x.notna() & R.notna()
        med = float(x[ok].median())
        for s in (1, -1):
            keep = s * (x[ok] - med) >= 0
            m = float(R[ok][keep].mean()) if keep.any() else -np.inf
            if best is None or m > best["kept_mean_r"]:
                best = {"kind": "single", "feature": f, "direction": s, "threshold": med, "kept_mean_r": m,
                        "keep_if": f"{'+' if s > 0 else '−'}({f} − {med:.4g}) ≥ 0"}
    return best


def keep(sc: dict, X: pd.DataFrame) -> pd.Series:
    """1 = the scorecard keeps the trade. A trade with a missing feature is kept (the scorecard abstains)."""
    if sc["kind"] == "ridge":
        Z = (X[sc["features"]].to_numpy(float) - np.array(sc["mean"])) / np.array(sc["std"])
        pred = sc["intercept"] + Z @ np.array(sc["coef"])
        k = np.where(np.isfinite(pred), pred > 0, True)
    else:
        x = X[sc["feature"]].to_numpy(float)
        k = np.where(np.isfinite(x), sc["direction"] * (x - sc["threshold"]) >= 0, True)
    return pd.Series(k.astype(float), index=X.index)


def keep_rates(sc: dict, t: pd.DataFrame, X: pd.DataFrame) -> dict:
    k, et = keep(sc, X), pd.to_datetime(t.entry_time, utc=True)
    out = {"all": float(k.mean())}
    for name, a, b in STRETCHES:
        m = (et >= pd.Timestamp(a, tz="UTC")) & (et < pd.Timestamp(b, tz="UTC"))
        out[name] = float(k[m].mean()) if m.any() else float("nan")
    return out


def choose(t: pd.DataFrame, X: pd.DataFrame) -> dict:
    """The registered choice: the ridge rule, unless its keep rate leaves 30–80% in either stretch → best single fact."""
    ridge = fit_ridge(X, t.R)
    rates = keep_rates(ridge, t, X)
    inside = all(KEEP_BAND[0] <= rates[s[0]] <= KEEP_BAND[1] for s in STRETCHES)
    sc = ridge if inside else best_single(X, t.R)
    sc["keep_rates"] = keep_rates(sc, t, X)
    sc["ridge_keep_rates"], sc["ridge"] = rates, ridge
    sc["fit"] = {"from": FIT_FROM, "until": FIT_UNTIL, "trades": int(len(t))}
    return sc


# ── history: the gold breakout's own trades before Dec 17 2026 ─────────────
def history(m1: pd.DataFrame) -> pd.DataFrame:
    from . import gold_trail as GT
    a = GT.arrays(m1)
    rows = []
    for j, side, entry, stop, risk, _sp, t1, *_ in GT.entries(a):
        _jx, px, _why = GT.walk(a, j, t1, side, entry, stop, risk, "base")
        rows.append({"entry_time": a["idx"][j], "side": side, "entry": entry, "R": side * (px - entry) / risk})
    return pd.DataFrame(rows, columns=["entry_time", "side", "entry", "R"])


def load_m1(sets=EXPORT_SETS) -> pd.DataFrame:
    from .simple_rules import load
    parts = [load(Path("data/export") / s / "XAUUSD_M1.csv.gz") for s in sets
             if (Path("data/export") / s / "XAUUSD_M1.csv.gz").exists()]
    if not parts:
        raise SystemExit(f"no XAUUSD 1-minute bid/ask export in {', '.join(sets)}")
    m1 = pd.concat(parts).sort_index()
    return m1[~m1.index.duplicated()]


def fit(out: Path = OUT, m1: pd.DataFrame | None = None) -> dict:
    if FROZEN.exists():
        raise SystemExit(f"registered: the scorecard is already frozen in {FROZEN}; it is fitted once")
    if (out / "scorecard.json").exists():
        raise SystemExit(f"registered: {out} already holds the fit; commit its scorecard.json to {FROZEN}")
    m1 = load_m1() if m1 is None else m1
    m1 = m1[(m1.index >= pd.Timestamp(FIT_FROM, tz="UTC")) & (m1.index < pd.Timestamp(FIT_UNTIL, tz="UTC"))]
    t = history(m1)
    X = features(m1, t)
    sc = choose(t, X)
    out.mkdir(parents=True, exist_ok=True)
    t.join(X).to_csv(out / "trades.csv.gz", index=False)
    (out / "scorecard.json").write_text(json.dumps(sc, indent=1, default=float))
    r, kr = sc["ridge"], sc["ridge_keep_rates"]
    md = ["# Jev gate: the same-facts scorecard (fitted once, Dec 17 2026 amendment)", "",
          f"Gold breakout history {FIT_FROM} → {FIT_UNTIL}: {len(t)} trades ({int(X.notna().all(axis=1).sum())} with every "
          f"feature), avg {t.R.mean():+.3f}R.", "",
          "| feature | weight (per 1 sd) | mean | sd |", "|---|---|---|---|"]
    md += [f"| {f} | {c:+.4f} | {m:.3f} | {s:.3f} |" for f, c, m, s in zip(r["features"], r["coef"], r["mean"], r["std"])]
    md += ["", f"Ridge intercept {r['intercept']:+.4f} (alpha {r['alpha']:.0f}); keeps a trade when predicted R > 0.",
           f"Ridge keep rate: all {kr['all']:.0%}, " + ", ".join(f"{s[0]} {kr[s[0]]:.0%}" for s in STRETCHES) +
           f" (must be {KEEP_BAND[0]:.0%}–{KEEP_BAND[1]:.0%} in both).", "",
           f"**Frozen control: {sc['kind']}** — keep if {sc['keep_if']}; keep rate "
           + ", ".join(f"{k} {v:.0%}" for k, v in sc["keep_rates"].items()) + ".", "",
           f"Next: commit {out}/scorecard.json as {FROZEN} (Claude does this from the published results)."]
    (out / "report.md").write_text("\n".join(md) + "\n")
    return sc


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] != ["fit"]:
        raise SystemExit("usage: python -m fxagents.jev_scorecard fit")
    fit()
    print((OUT / "report.md").read_text())


if __name__ == "__main__":
    main()
