"""Jev as a filter on the gold breakout — the check registered Dec 16 2026 (research/jev_gate/PREREGISTRATION_2026-12-16.md).

Reads the gold_breakout paper book's journal (read-only). Until 100 qualifying trades exist it only reports the count;
then it judges once and writes data/year_test/jev_gate/report.md.

    python -m fxagents.jev_gate          (./fx.sh jevgate)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_config
from .journal import Journal

MODEL = "jev-1.14.0"
START = "2026-12-17"
MIN_TRADES, MIN_SIDE = 100, 30
OUT = Path("data/year_test/jev_gate")


def block_ci(t: pd.DataFrame, col: str = "R", n: int = 4000, block: int = 5, seed: int = 20261216) -> tuple[float, float]:
    """95% range of the mean, resampling blocks of 5 consecutive NY trading days (same method as the strategy tests)."""
    if len(t) < 2:
        return (np.nan, np.nan)
    day = pd.to_datetime(t.entry_time, utc=True).dt.tz_convert("America/New_York").dt.date
    days = np.array(sorted(day.unique()))
    groups = [days[i:i + block] for i in range(0, len(days), block)]
    by_day = {d: g[col].to_numpy(float) for d, g in t.assign(_d=day).groupby("_d")}
    sums = np.array([sum(by_day[d].sum() for d in g) for g in groups])
    cnts = np.array([sum(len(by_day[d]) for d in g) for g in groups])
    pick = np.random.default_rng(seed).integers(0, len(groups), size=(n, len(groups)))
    m = sums[pick].sum(1) / np.maximum(cnts[pick].sum(1), 1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def qualifying(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        if r.get("r_multiple") is None or not r.get("opened") or pd.Timestamp(r["opened"]) < pd.Timestamp(START, tz="America/New_York"):
            continue
        try:
            ev = next(e for e in json.loads(r.get("events") or "[]") if e.get("kind") == "entry")
        except (ValueError, StopIteration):
            continue
        if ev.get("jev_source") != "jev" or ev.get("jev_model") != MODEL or ev.get("jev") is None:
            continue
        out.append({"entry_time": pd.Timestamp(r["opened"]).tz_convert("UTC"), "R": float(r["r_multiple"]), "p": float(ev["jev"]),
                    "aligned": int(ev.get("htf_aligned") or 0)})
    return pd.DataFrame(out, columns=["entry_time", "R", "p", "aligned"])


def judge(t: pd.DataFrame) -> dict:
    keep = (t.p >= 0.5).astype(float)
    rule = (t.aligned > 0).astype(float)
    hi_, lo_ = t[keep > 0], t[keep == 0]
    gap = float(hi_.R.mean() - lo_.R.mean()) if len(hi_) and len(lo_) else np.nan
    # gate 2 as a per-trade contrast: +R/n_hi for kept, −R/n_lo for skipped, summed by day (5-day blocks)
    w = np.where(keep > 0, len(t) / max(len(hi_), 1), -len(t) / max(len(lo_), 1))
    g2 = block_ci(t.assign(R=t.R * w))
    d3 = t.assign(R=t.R * (keep - 1))
    g3 = block_ci(d3)
    d4 = t.assign(R=t.R * (keep - rule))
    half = t.entry_time.sort_values().iloc[len(t) // 2]
    first = d3[d3.entry_time < half].R.mean(), d3[d3.entry_time >= half].R.mean()
    res = {"n": len(t), "kept": int(keep.sum()), "skipped": int((keep == 0).sum()), "rule_kept": int(rule.sum()),
           "avg_all": float(t.R.mean()), "avg_kept": float(hi_.R.mean()) if len(hi_) else None,
           "avg_skipped": float(lo_.R.mean()) if len(lo_) else None, "gap": gap, "gap_ci": g2,
           "vs_all": float(d3.R.mean()), "vs_all_ci": g3, "vs_rule": float(d4.R.mean()),
           "avg_rule_kept": float(t[rule > 0].R.mean()) if rule.sum() else None, "halves": [float(x) for x in first]}
    res["gates"] = {"enough trades and both groups ≥ 30": len(t) >= MIN_TRADES and res["kept"] >= MIN_SIDE and res["skipped"] >= MIN_SIDE,
                    "rated ≥ 0.5 beat rated < 0.5 (95% range > 0)": bool(g2[0] > 0),
                    "filter beats keeping everything (95% range > 0)": bool(g3[0] > 0),
                    "filter beats the plain bias rule": bool(res["vs_rule"] > 0),
                    "both halves positive": all(np.isfinite(x) and x > 0 for x in first)}
    res["pass"] = all(res["gates"].values())
    return res


def run(out: Path = OUT) -> str:
    from .agents.setup_first import shadow_db_for, shadow_modes
    cfg = load_config()
    if (out / "summary.json").exists():
        return (out / "report.md").read_text()
    modes = shadow_modes(cfg)
    if "gold_breakout" not in modes:
        return "jevgate: no gold_breakout paper book on this site (run it on the practice server)\n"
    path = shadow_db_for(cfg, "gold_breakout", first=modes[0] == "gold_breakout")
    rows = [r for r in Journal(path).trades(limit=10000) if str(r.get("strategy") or "").startswith("gold_breakout")]
    t = qualifying(rows)
    if len(t) < MIN_TRADES:
        return (f"jevgate: {len(t)} of {MIN_TRADES} qualifying gold breakout paper trades so far "
                f"(Jev {MODEL}, from {START}). Nothing judged yet.\n")
    res = judge(t)
    f = lambda x: "—" if x is None or not np.isfinite(x) else f"{x:+.3f}"  # noqa: E731
    md = ["# Jev as a filter on the gold breakout (registered Dec 16 2026)", "",
          f"Paper book, Jev {MODEL}, trades from {START}: {res['n']}. Verdict: **{'PASS' if res['pass'] else 'FAIL'}**", "",
          "| | trades | avg R |", "|---|---|---|",
          f"| all | {res['n']} | {f(res['avg_all'])} |",
          f"| Jev ≥ 0.5 (kept) | {res['kept']} | {f(res['avg_kept'])} |",
          f"| Jev < 0.5 (would skip) | {res['skipped']} | {f(res['avg_skipped'])} |",
          f"| plain rule: bias agrees | {res['rule_kept']} | {f(res['avg_rule_kept'])} |", "",
          f"- kept − skipped: {f(res['gap'])} (95% {f(res['gap_ci'][0])} to {f(res['gap_ci'][1])})",
          f"- filter vs keeping all, per trade: {f(res['vs_all'])} (95% {f(res['vs_all_ci'][0])} to {f(res['vs_all_ci'][1])}); "
          f"halves {f(res['halves'][0])} / {f(res['halves'][1])}",
          f"- filter vs the plain rule, per trade: {f(res['vs_rule'])}", ""]
    md += [f"- {k}: {'yes' if v else '**no**'}" for k, v in res["gates"].items()]
    md += ["", "Pass → a new paper book where Jev may only halve size, 60+ trading days forward. Fail → Jev stays advisory; closed."]
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    text = "\n".join(md) + "\n"
    (out / "report.md").write_text(text)
    return text


if __name__ == "__main__":
    print(run())
