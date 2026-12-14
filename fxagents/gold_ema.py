"""EMA exit for the gold overnight breakout (registered Dec 14 2026, research/gold_ema/PREREGISTRATION_2026-12-14.md,
before any run). Same entries as the gold_breakout book (gold_trail.entries: 00–07 GMT+3 range, stop orders at the
range, 1% stop, flat 20:00 GMT+3, real bid/ask). Once the trade has been +0.5R, it exits at the next minute's open
after a completed 15-minute mid candle closes beyond EMA(9) against it. The stop never moves.

    python -m fxagents.gold_ema [--period seen|vault]     (./fx.sh goldema [seen|vault])
    → data/year_test/gold_ema_<period>/report.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import gold_trail as GT
from .simple_rules import NY, PIP, load

PERIODS = GT.PERIODS
OUT = {p: Path(f"data/year_test/gold_ema_{p}") for p in PERIODS}
PRIMARY = "ema9_15m"
CONTROL = "adverse_15m"
# name: (candle minutes, trigger kind, EMA length, arm at R)
RULES = {
    "ema9_15m": (15, "ema", 9, 0.5),
    "ema11_15m": (15, "ema", 11, 0.5),
    "ema9_5m": (5, "ema", 9, 0.5),
    "ema11_5m": (5, "ema", 11, 0.5),
    "ema9_15m_1r": (15, "ema", 9, 1.0),
    "x9_21_15m": (15, "cross", 9, 0.5),
    "adverse_15m": (15, "adverse", 0, 0.5),
}
LABEL = {"ema9_15m": "EMA 9, 15m, armed +0.5R (primary)", "ema11_15m": "EMA 11, 15m", "ema9_5m": "EMA 9, 5m",
         "ema11_5m": "EMA 11, 5m", "ema9_15m_1r": "EMA 9, 15m, armed +1R", "x9_21_15m": "EMA 9 × EMA 21 cross, 15m",
         "adverse_15m": "control: first pullback candle, 15m"}
ONE_MIN = 60_000_000_000


def candles(a: dict, minutes: int) -> dict:
    """Completed mid candles: close time (ns), close, EMA 9 / 11 / 21 and the previous close."""
    mid = pd.DataFrame({"c": (a["bid_c"] + a["ask_c"]) / 2}, index=a["idx"])
    b = mid.resample(f"{minutes}min", label="left", closed="left").c.last().dropna()
    out = {"done": (b.index + pd.Timedelta(minutes=minutes)).as_unit("ns").asi8, "c": b.to_numpy(float)}
    for n in (9, 11, 21):
        out[n] = b.ewm(span=n, adjust=False).mean().to_numpy(float)
    out["prev"] = np.r_[np.nan, out["c"][:-1]]
    return out


def against(cd: dict, k: int, side: int, kind: str, n: int) -> bool:
    c = cd["c"][k]
    if kind == "ema":
        return (c - cd[n][k]) * side < 0
    if kind == "cross":
        return (cd[9][k] - cd[21][k]) * side < 0
    p = cd["prev"][k]
    return bool(np.isfinite(p) and (c - p) * side < 0)


def walk_ema(a: dict, cd: dict, j0: int, j_end: int, side: int, entry: float, stop: float, risk: float,
             kind: str, n: int, arm: float) -> tuple[int, float, str, float]:
    """Minute by minute from the entry minute. In each minute: (1) armed and a new candle has closed beyond the line
    → out at this minute's open; (2) the fixed 1% stop; (3) update the best price and the arming.
    Returns (exit minute, price, why, best price when the EMA exit fired). Closure / time exits as gold_trail.walk."""
    t = a["ns"]
    j_end = min(j_end, len(t))
    gaps = np.nonzero(np.diff(t[j0:j_end + 1]) > 60 * ONE_MIN)[0]
    stop_end = j0 + int(gaps[0]) + 1 if len(gaps) else j_end
    best = entry
    arm_ns = None                                     # a trigger candle must close at or after this time
    last_k = int(np.searchsorted(cd["done"], t[j0], side="right")) - 1
    for j in range(j0, stop_end):
        k = int(np.searchsorted(cd["done"], t[j], side="right")) - 1
        if arm_ns is not None and k > last_k:
            for kk in range(last_k + 1, k + 1):       # usually one new candle; more only after a missing minute
                if cd["done"][kk] >= arm_ns and against(cd, kk, side, kind, n):
                    return j, (a["bid_o"][j] if side > 0 else a["ask_o"][j]), "ema", best
        last_k = max(last_k, k)
        lo = a["bid_l"][j] if side > 0 else a["ask_h"][j]
        if (lo - stop) * side <= 0:
            op = a["bid_o"][j] if side > 0 else a["ask_o"][j]
            px = stop if j == j0 else (min(stop, op) if side > 0 else max(stop, op))
            return j, px, "stop", best
        hi = a["bid_h"][j] if side > 0 else a["ask_l"][j]
        if (hi - best) * side > 0:
            best = hi
        if arm_ns is None and (best - entry) * side >= arm * risk:
            arm_ns = t[j] + ONE_MIN
    if len(gaps):
        j = stop_end - 1
        return j, (a["bid_c"][j] if side > 0 else a["ask_c"][j]), "closure", best
    if j_end >= len(t):
        j = len(t) - 1
        return j, (a["bid_c"][j] if side > 0 else a["ask_c"][j]), "end", best
    return j_end, (a["bid_o"][j_end] if side > 0 else a["ask_o"][j_end]), "time", best


def trades(m1: pd.DataFrame) -> pd.DataFrame:
    a = GT.arrays(m1)
    cds = {m: candles(a, m) for m in {v[0] for v in RULES.values()}}
    rows = []
    for j, side, entry, stop, risk, spread, t1, *_ in GT.entries(a):
        jb, pb, why_b = GT.walk(a, j, t1, side, entry, stop, risk, "base")
        fav = a["bid_h"] if side > 0 else a["ask_l"]
        seg = fav[j:jb + 1]
        best_b = (seg.max() if side > 0 else seg.min()) if len(seg) else entry
        r = {"entry_time": a["idx"][j], "side": side, "entry": entry, "risk": risk, "spread": spread,
             "R_base": side * (pb - entry) / risk, "pts_base": side * (pb - entry), "why_base": why_b,
             "best_R_base": side * (best_b - entry) / risk}
        for name, (mins, kind, n, arm) in RULES.items():
            jx, px, why, best_at = walk_ema(a, cds[mins], j, t1, side, entry, stop, risk, kind, n, arm)
            r[f"R_{name}"] = side * (px - entry) / risk
            r[f"pts_{name}"] = side * (px - entry)
            r[f"why_{name}"] = why
            if why == "ema" and jx < jb:              # did the trend go on past the best seen when the EMA said "out"?
                after = fav[jx:jb + 1]
                r[f"resumed_{name}"] = bool(len(after) and ((after.max() - best_at) if side > 0 else (best_at - after.min())) > 0)
            else:
                r[f"resumed_{name}"] = np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def judge(t: pd.DataFrame, name: str, split: str) -> dict:
    d = (t[f"R_{name}"] - t["R_base"]).to_numpy(float)
    lo, hi = GT.paired(t, d)
    first = (pd.to_datetime(t.entry_time) < pd.Timestamp(split, tz=NY)).to_numpy()
    halves = (float(d[first].mean()) if first.any() else np.nan, float(d[~first].mean()) if (~first).any() else np.nan)
    changed = int((np.abs(d) > 1e-9).sum())
    vc = (t[f"R_{name}"] - t[f"R_{CONTROL}"]).to_numpy(float)
    clo, chi = GT.paired(t, vc)
    res = {"rule": name, "n": len(t), "changed": changed, "avg_base": float(t.R_base.mean()),
           "avg": float(t[f"R_{name}"].mean()), "d": float(d.mean()), "lo": lo, "hi": hi, "halves": halves,
           "win": float((t[f"R_{name}"] > 0).mean()), "net_pips": float(t[f"pts_{name}"].sum() / PIP["XAUUSD"]),
           "vs_control": float(vc.mean()), "vs_control_lo": clo, "vs_control_hi": chi,
           "ema_exits": int((t[f"why_{name}"] == "ema").sum()),
           "resumed": float(t[f"resumed_{name}"].dropna().mean()) if t[f"resumed_{name}"].notna().any() else np.nan}
    res["gates"] = {"changed ≥ 100": changed >= 100, "95% range above 0": lo > 0,
                    "both halves > 0": all(np.isfinite(h) and h > 0 for h in halves),
                    "beats the control": name != CONTROL and res["vs_control"] > 0}
    res["pass"] = all(res["gates"].values())
    return res


def line(name: str, j: dict, gate: bool) -> str:
    v = ("**PASS**" if j["pass"] else "**no** (" + ", ".join(k for k, ok in j["gates"].items() if not ok) + ")") if gate else "info"
    res = f"{j['resumed']:.0%}" if np.isfinite(j["resumed"]) else "–"
    vc = "–" if name == CONTROL else f"{j['vs_control']:+.3f} ({j['vs_control_lo']:+.3f} to {j['vs_control_hi']:+.3f})"
    return (f"| {LABEL[name]} | {v} | {j['changed']} | {j['win']:.0%} | {j['avg']:+.3f} | {j['d']:+.3f} "
            f"({j['lo']:+.3f} to {j['hi']:+.3f}) | {j['halves'][0]:+.3f} / {j['halves'][1]:+.3f} | {vc} | {res} | "
            f"{j['net_pips']:,.0f} |")


def diagnosis(t: pd.DataFrame) -> list[str]:
    p = PRIMARY
    give = t[(t.best_R_base >= 1) & (t.R_base <= 0)]
    run_ = t[t.R_base >= 2]
    rest = t.drop(give.index.union(run_.index))
    m = lambda s: f"{s.mean():+.2f}R" if len(s) else "–"  # noqa: E731
    ex = t[t[f"why_{p}"] == "ema"]
    return ["", "## Diagnosis: what the EMA 9 exit does to each kind of trade (primary rule)", "",
            "| group | trades | avg R today | avg R with EMA 9 exit | total R today → with exit |", "|---|---|---|---|---|",
            f"| give-backs: reached +1R, closed ≤ 0 | {len(give)} | {m(give.R_base)} | {m(give[f'R_{p}'])} | "
            f"{give.R_base.sum():+.1f} → {give[f'R_{p}'].sum():+.1f} |",
            f"| runners: closed ≥ 2R | {len(run_)} | {m(run_.R_base)} | {m(run_[f'R_{p}'])} | "
            f"{run_.R_base.sum():+.1f} → {run_[f'R_{p}'].sum():+.1f} |",
            f"| everything else | {len(rest)} | {m(rest.R_base)} | {m(rest[f'R_{p}'])} | "
            f"{rest.R_base.sum():+.1f} → {rest[f'R_{p}'].sum():+.1f} |",
            f"| all | {len(t)} | {m(t.R_base)} | {m(t[f'R_{p}'])} | {t.R_base.sum():+.1f} → {t[f'R_{p}'].sum():+.1f} |", "",
            f"The EMA 9 exit fired on {len(ex)} trades. After "
            f"{ex[f'resumed_{p}'].dropna().mean():.0%} of them, price went on past the best level the trade had reached "
            "when the exit fired (before the book's own exit): the reversal signal was a pullback."
            if len(ex) and ex[f"resumed_{p}"].notna().any() else "The EMA 9 exit never fired."]


def run(period: str, out: Path | None = None, m1: pd.DataFrame | None = None) -> dict:
    out = out or OUT[period]
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    if period == "vault":
        p = OUT["seen"] / "summary.json"
        seen = json.loads(p.read_text()) if p.exists() else {}
        if not (seen.get(PRIMARY) or {}).get("pass"):
            raise SystemExit("registered: the vault is judged only if ema9_15m passed on seen")
    sets, a, b, split = PERIODS[period]
    if m1 is None:
        parts = [load(Path("data/export") / s / "XAUUSD_M1.csv.gz") for s in sets
                 if (Path("data/export") / s / "XAUUSD_M1.csv.gz").exists()]
        if not parts:
            raise SystemExit(f"no XAUUSD bid/ask export in {sets}")
        m1 = pd.concat(parts).sort_index()
        m1 = m1[~m1.index.duplicated()]
    m1 = m1[(m1.index >= pd.Timestamp(a, tz="UTC")) & (m1.index < pd.Timestamp(b, tz="UTC"))]
    t = trades(m1)
    out.mkdir(parents=True, exist_ok=True)
    t.to_csv(out / "trades.csv.gz", index=False)
    res = {name: judge(t, name, split) for name in RULES}
    base_pips = float(t.pts_base.sum() / PIP["XAUUSD"]) if len(t) else 0.0
    head = ("| rule | verdict | trades changed | win | avg R | change vs today (95% range) | halves | vs control (95% range) "
            "| trend resumed after the exit | net pips |\n|---|---|---|---|---|---|---|---|---|---|")
    md = [f"# Gold overnight breakout: EMA exit ({period}, {a} → {b})", "",
          "Registered Dec 14 2026 before running (research/gold_ema/PREREGISTRATION_2026-12-14.md). Same entries as the "
          "gold_breakout book (00–07 GMT+3 range, 1% stop, flat 20:00 GMT+3, real OANDA bid/ask). Once armed, the trade "
          "exits at the next minute's open after a completed mid candle closes beyond the line against it; the stop "
          "never moves. Paired per trade against the book as it trades today.", "",
          f"The book today: {len(t)} trades, {float((t.R_base > 0).mean()) if len(t) else 0:.0%} win, "
          f"avg {t.R_base.mean() if len(t) else float('nan'):+.3f}R, net {base_pips:,.0f} pips.", "", head]
    md += [line(name, res[name], name == PRIMARY) for name in RULES]
    if period == "seen":
        md += ["", ("**ema9_15m passes → one judgement on 2016–2020: ./fx.sh goldema vault**" if res[PRIMARY]["pass"]
                    else "**ema9_15m does not pass → the vault is not touched; the EMA exit is closed for this book.**")]
    else:
        md += ["", f"**Verdict on 2016–2020: {'CONFIRMED → new paper book gold_breakout_ema beside the frozen book' if res[PRIMARY]['pass'] else 'NOT CONFIRMED → the EMA exit is closed for this book'}.**"]
    if len(t):
        md += diagnosis(t)
    (out / "report.md").write_text("\n".join(md) + "\n")
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gold breakout EMA exit (registered Dec 14 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS), default="seen")
    a = ap.parse_args(argv)
    run(a.period)
    print((OUT[a.period] / "report.md").read_text())


if __name__ == "__main__":
    main()
