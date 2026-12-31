"""Do gold breakouts backed by aggressive futures trading do better? (research/gold_flow/PREREGISTRATION_2026-12-31.md)

Judged once, on data already bought by ./fx.sh flowbuy. No network.

    python -m fxagents.gold_flow_judge    (./fx.sh flowtest) → data/year_test/gold_flow_seen/report.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import gold_flow as F
from . import gold_trail as GT
from .gold_flow_buy import STORE, path
from .gold_smc import _f, _verdict, judge_h1

OUT = Path("data/year_test/gold_flow_seen")
MAIN, SPANS = 15, (5, 15, 30, 60)
MIN_CONTRACTS = 50


def flows(d: pd.DataFrame, end: pd.Timestamp, side: int) -> dict:
    """Signed flow (towards the trade) and contracts over the last 5/15/30/60 minutes before the fill minute."""
    end_ns = end.as_unit("ns").value
    t, q = d.ts_recv.to_numpy(np.int64), d["size"].to_numpy(float)
    s = d.side.to_numpy(str)
    r = {}
    for m in SPANS:
        k = (t >= end_ns - m * 60_000_000_000) & (t < end_ns)
        b, a = q[k & (s == "B")].sum(), q[k & (s == "A")].sum()
        r[f"n{m}"], r[f"none{m}"] = b + a, q[k & (s == "N")].sum()
        r[f"flow{m}"] = side * (b - a) / (b + a) if b + a >= MIN_CONTRACTS else np.nan
    return r


def free(m1: pd.DataFrame, end: pd.Timestamp, side: int) -> float:
    """OANDA's own price change over the same 15 minutes, towards the trade."""
    a, b = m1.index.searchsorted(end - pd.Timedelta(minutes=MAIN)), m1.index.searchsorted(end)
    return side * (m1["m_c"].iat[b - 1] - m1["m_o"].iat[a]) if b > a else np.nan


def table(m1: pd.DataFrame, store: Path) -> pd.DataFrame:
    a = GT.arrays(m1)
    rows, missing = [], 0
    for j, side, entry, stop, risk, _spread, t1, *_ in GT.entries(a):
        end = a["idx"][j]
        p = path(store, end - pd.Timedelta(minutes=F.MINUTES))
        if not p.exists():
            missing += 1
            continue
        _jx, px, _why = GT.walk(a, j, t1, side, entry, stop, risk, "base")
        d = pd.read_csv(p, usecols=["ts_recv", "side", "size"], keep_default_na=False)
        rows.append({"entry_time": end, "side": side, "R": side * (px - entry) / risk, "free": free(m1, end, side),
                     **flows(d, end, side)})
    if missing:
        raise SystemExit(f"{missing} windows are not bought yet; run ./fx.sh flowbuy first")
    t = pd.DataFrame(rows)
    t["skip"] = t[f"flow{MAIN}"] <= 0                                    # NaN (too little data) compares False: kept
    t["skip_free"] = t.free <= 0
    return t


def judge(t: pd.DataFrame) -> dict:
    j, fr = judge_h1(t, "skip"), judge_h1(t, "skip_free")
    lo, hi = GT.paired(t, t.R.to_numpy() * (t.skip_free.astype(int) - t.skip.astype(int)).to_numpy())
    j["free_d"], j["free_skipped"], j["over_free"] = fr["d"], fr["skipped"], (lo, hi)
    j["gates"]["beats the free price version"] = bool(j["d"] > fr["d"])
    j["pass"] = all(j["gates"].values())
    return j


def _split(t: pd.DataFrame, by, name: str) -> list[str]:
    md = ["", f"| {name} | days | skipped | skipped avg R | kept avg R |", "|---|---|---|---|---|"]
    for k, g in t.groupby(by, observed=True):
        md.append(f"| {k} | {len(g)} | {int(g.skip.sum())} | {_f(g.R[g.skip].mean())} | {_f(g.R[~g.skip].mean())} |")
    return md


def report(t: pd.DataFrame, j: dict, spent: float | None) -> str:
    kept = t.R[~t.skip]
    md = ["# Gold breakout × futures order flow (seen, 2021 → Sep 2026)", "",
          "Registered Dec 31 2026 before the data was bought (research/gold_flow/PREREGISTRATION_2026-12-31.md). Rule: skip the day "
          "when aggressive COMEX gold trading in the 15 minutes before the fill was against the breakout, or balanced.", "",
          f"The book on these days: {len(t)} days, avg {t.R.mean():+.3f}R, win {(t.R > 0).mean():.0%}. "
          f"With the rule: {len(kept)} days, avg {_f(kept.mean())}R.", "",
          "| verdict | skipped | skipped avg R | kept avg R | change per day (95% range) | halves | random p | free price version |",
          "|---|---|---|---|---|---|---|---|",
          f"| {_verdict(j)} | {j['skipped']} of {j['n']} | {_f(j['avg_skipped'])} | {_f(j['avg_kept'])} | {_f(j['d'])} "
          f"({_f(j['lo'])} to {_f(j['hi'])}) | {_f(j['halves'][0])} / {_f(j['halves'][1])} | {j['p_random']:.2f} | "
          f"{_f(j['free_d'])} ({j['free_skipped']} skipped); flow minus free {_f(j['over_free'][0])} to {_f(j['over_free'][1])} |", "",
          "**PASS → price the 2016–2020 windows, ask Sam, then one vault run.**" if j["pass"]
          else "**Closed. No other window, threshold or depth data is tried on these days, and the vault is not bought.**", "",
          "## Information only", "", "| window | skipped | skipped avg R | kept avg R | change per day |", "|---|---|---|---|---|"]
    for m in SPANS:
        s = t[f"flow{m}"] <= 0
        md.append(f"| {m} min | {int(s.sum())} | {_f(t.R[s].mean())} | {_f(t.R[~s].mean())} | {_f(-t.R[s].sum() / len(t))} |")
    ok = t[t[f"flow{MAIN}"].notna()].copy()
    if len(ok) >= 8:
        ok["q"] = pd.qcut(ok[f"flow{MAIN}"].rank(method="first"), 4, labels=["1 most against", "2", "3", "4 most with"])
        md += ["", "| flow quarter | days | avg flow | avg R |", "|---|---|---|---|"]
        md += [f"| {k} | {len(g)} | {_f(g[f'flow{MAIN}'].mean(), 2)} | {_f(g.R.mean())} |" for k, g in ok.groupby("q", observed=True)]
        pace = ok.n15 / ((ok.n60 - ok.n15) / 3).replace(0, np.nan)
        busy = pace > pace.median()
        md += ["", f"- busier than usual (last 15 minutes against the 45 before): avg {_f(ok.R[busy].mean())}R; quieter: {_f(ok.R[~busy].mean())}R"]
    side_all, none = t.n60.sum(), t.none60.sum()
    md += [f"- days without enough data (kept as normal): {int(t[f'flow{MAIN}'].isna().sum())}",
           f"- contracts with no side given: {none / max(side_all + none, 1):.1%}"]
    if spent is not None:
        md.append(f"- data requested from Databento: ${spent:.2f}")
    md += _split(t, t.entry_time.dt.year, "year") + _split(t, t.side.map({1: "buy", -1: "sell"}), "side")
    return "\n".join(md) + "\n"


def run(m1: pd.DataFrame, store: Path = STORE, out: Path = OUT) -> dict:
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    t = table(m1, store)
    j = judge(t)
    led = store / "ledger.csv"
    out.mkdir(parents=True, exist_ok=True)
    t.to_csv(out / "days.csv.gz", index=False)
    (out / "report.md").write_text(report(t, j, float(pd.read_csv(led).usd.sum()) if led.exists() else None))
    (out / "summary.json").write_text(json.dumps(j, indent=1, default=str))
    return j


def main(argv=None):
    argparse.ArgumentParser(description="Gold breakout × futures order flow (registered Dec 31 2026)").parse_args(argv)
    run(F.gold())
    print((OUT / "report.md").read_text())


if __name__ == "__main__":
    main()
