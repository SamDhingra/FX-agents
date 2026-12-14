"""Three forex trades by the clock (Claude's contest strategy), registered Dec 14 2026 before any data
(research/fx_clock/PREREGISTRATION_2026-12-14.md).

    yen_buy     buy USDJPY   9:30 → 9:55 Tokyo, settlement days (5/10/15/20/25/30, or the Friday before), stop 0.5%
    yen_short   short USDJPY 9:55 → 10:30 Tokyo, settlement days, stop 0.5%
    euro_short  short EURUSD 9:00 → 13:00 London (UK summer time), every weekday, stop 1%

OANDA 5-minute bid/ask: entry at the entry bar's open (ask to buy, bid to short), exit at the open of the first bar at
or after the exit time, stop from the last close before the entry. Each trade against its control (yen: the same
times on non-settlement weekdays; euro: the same 4-hour short 01:00 → 05:00 London).

    python -m fxagents.fx_clock_test [--period seen|vault]     (./fx.sh fxclock [seen|vault])
    → data/year_test/fx_clock_<period>/report.md   (needs data/export/fx_m5/{USDJPY,EURUSD}_M5.csv.gz)
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .ibs_test import block_ci, diff_ci

EXPORT = Path("data/export/fx_m5")
OUT = {"seen": Path("data/year_test/fx_clock_seen"), "vault": Path("data/year_test/fx_clock_vault")}
PERIODS = {"seen": ("2021-01-01", "2026-10-01", "2023-11-17"), "vault": ("2016-01-01", "2021-01-01", "2018-07-01")}
# tag: (pair, side, clock, entry (h, m), exit (h, m), stop %, settlement only)
TRADES = {"yen_buy": ("USDJPY", +1, "Tokyo", (9, 30), (9, 55), 0.5, True),
          "yen_short": ("USDJPY", -1, "Tokyo", (9, 55), (10, 30), 0.5, True),
          "euro_short": ("EURUSD", -1, "London", (9, 0), (13, 0), 1.0, False)}
EURO_CONTROL = ((1, 0), (5, 0))
SETTLEMENT = (5, 10, 15, 20, 25, 30)
SWITCH = {True: 140, False: 500}
CONTEST_SPREAD = {"USDJPY": 0.001, "EURUSD": 0.00001}
CONTEST_COMM = 3.5 / 100000.0
FIVE = pd.Timedelta("5min")


def load_m5(pair: str, root: Path = EXPORT) -> pd.DataFrame | None:
    p = root / f"{pair}_M5.csv.gz"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    d.index = pd.to_datetime(d.pop("time"), utc=True)
    return d[~d.index.duplicated()].sort_index()


def settlement_day(day: pd.Timestamp) -> bool:
    """The 5th … 30th, or a Friday whose Saturday or Sunday is one of them."""
    if day.day in SETTLEMENT:
        return True
    return day.dayofweek == 4 and any((day + pd.Timedelta(days=k)).day in SETTLEMENT for k in (1, 2))


def utc_at(day: pd.Timestamp, hm: tuple[int, int], clock: str) -> pd.Timestamp:
    local = pd.Timestamp(day.year, day.month, day.day, hm[0], hm[1])
    if clock == "Tokyo":
        return (local - pd.Timedelta(hours=9)).tz_localize("UTC")
    return local.tz_localize("Europe/London", nonexistent="shift_forward", ambiguous=True).tz_convert("UTC")


def contest_cost_bp(pair: str, price: float) -> float:
    if pair == "USDJPY":
        return CONTEST_SPREAD[pair] / price * 1e4 + CONTEST_COMM * 1e4
    return (CONTEST_SPREAD[pair] + CONTEST_COMM) / price * 1e4


def one(d: pd.DataFrame, pair: str, side: int, entry_t: pd.Timestamp, exit_t: pd.Timestamp, stop_pct: float) -> dict | None:
    idx = d.index
    i = idx.get_indexer([entry_t])[0]
    if i < 12 or not (idx[i - 12:i] == entry_t - FIVE * np.arange(12, 0, -1)).all():
        return None                                     # the entry bar or a bar of the hour before is missing
    j = int(idx.searchsorted(exit_t))
    if j >= len(idx) or j <= i:
        return None
    last = float(d.bid_c.iat[i - 1])
    stop = last * (1 - side * stop_pct / 100)
    if side > 0:
        entry, lo, op = float(d.ask_o.iat[i]), d.bid_l.to_numpy()[i:j], d.bid_o.to_numpy()[i:j]
        hit = np.nonzero(lo <= stop)[0]
    else:
        entry, lo, op = float(d.bid_o.iat[i]), d.ask_h.to_numpy()[i:j], d.ask_o.to_numpy()[i:j]
        hit = np.nonzero(lo >= stop)[0]
    if len(hit):
        k = int(hit[0])
        o = float(op[k])
        through = (o <= stop) if side > 0 else (o >= stop)
        px, why = (o, "stop (gap)") if through and k > 0 else (min(stop, o) if side > 0 else max(stop, o), "stop")
    else:
        px, why = float(d.bid_o.iat[j] if side > 0 else d.ask_o.iat[j]), "time"
    risk = abs(entry - stop)
    spread = float(d.ask_o.iat[i] - d.bid_o.iat[i])
    mid = side * 1e4 * math.log(float(d.m_o.iat[j]) / float(d.m_o.iat[i])) if "m_o" in d else np.nan
    paper = side * 1e4 * math.log(float(d.bid_o.iat[j]) / float(d.bid_o.iat[i])) - contest_cost_bp(pair, float(d.bid_o.iat[i]))
    return {"entry_time": idx[i], "entry": entry, "stop": stop, "exit": px, "why": why, "spread": spread,
            "R": side * (px - entry) / risk, "R2x": (side * (px - entry) - spread) / risk,
            "bps": side * 1e4 * math.log(px / entry), "bps_mid": mid,
            "bps_contest": mid - contest_cost_bp(pair, float(d.m_o.iat[i])) if "m_o" in d else np.nan,
            "paper": paper, "spread_bps": spread / float(d.bid_o.iat[i]) * 1e4}


def run_trade(d: pd.DataFrame, tag: str, start: str, end: str, control: bool = False) -> pd.DataFrame:
    pair, side, clock, ent, ext, stop_pct, settle = TRADES[tag]
    if control and tag == "euro_short":
        ent, ext = EURO_CONTROL
    first = (d.index[0] - pd.Timedelta(days=1)).normalize().tz_localize(None)
    days = pd.date_range(first, pd.Timestamp(end) + pd.Timedelta(days=1), freq="D")
    rows = []
    for day in days:
        if day.dayofweek > 4:
            continue
        if settle and (settlement_day(day) == control):
            continue                                     # settlement days for the trade, the other weekdays for its control
        r = one(d, pair, side, utc_at(day, ent, clock), utc_at(day, ext, clock), stop_pct)
        if r is not None:
            rows.append(r)
    t = pd.DataFrame(rows)
    if len(t) and not control:                           # the author's safety switch, built from the start of the data
        n = SWITCH[settle]
        cum = np.r_[0.0, np.cumsum(t.paper.to_numpy())]
        k = np.arange(len(t))
        prev = cum[k] - cum[np.maximum(k - n, 0)]
        t["switch_on"] = (k < n) | (prev > 0)
    if len(t):
        t = t[(t.entry_time >= pd.Timestamp(start, tz="UTC")) & (t.entry_time < pd.Timestamp(end, tz="UTC"))]
    return t.reset_index(drop=True)


def judge(t: pd.DataFrame, c: pd.DataFrame, split: str) -> dict:
    if not len(t):
        return {"n": 0, "pass": False, "gates": {"at least 100 trades": False}}
    lo, hi = block_ci(t)
    first = t.entry_time < pd.Timestamp(split, tz="UTC")
    h = [float(t.R[first].mean()) if first.any() else np.nan, float(t.R[~first].mean()) if (~first).any() else np.nan]
    vs = float(t.R.mean() - c.R.mean()) if len(c) else np.nan
    vlo, vhi = diff_ci(t, c)
    on = t[t.switch_on] if "switch_on" in t else t
    res = {"n": int(len(t)), "win": float((t.R > 0).mean()), "avg": float(t.R.mean()), "lo": lo, "hi": hi,
           "avg_2x": float(t.R2x.mean()), "halves": h, "bps": float(t.bps.mean()), "bps_mid": float(t.bps_mid.mean()),
           "bps_contest": float(t.bps_contest.mean()), "spread_bps": float(t.spread_bps.median()),
           "control_n": int(len(c)), "control_avg": float(c.R.mean()) if len(c) else np.nan,
           "control_bps_mid": float(c.bps_mid.mean()) if len(c) else np.nan, "vs_control": vs, "vs_lo": vlo, "vs_hi": vhi,
           "stops": int(t.why.str.startswith("stop").sum()),
           "switch_n": int(len(on)), "switch_avg": float(on.R.mean()) if len(on) else np.nan}
    res["gates"] = {"at least 100 trades": res["n"] >= 100, "95% range above 0": lo > 0, "positive at 2× costs": res["avg_2x"] > 0,
                    "both halves > 0": all(np.isfinite(x) and x > 0 for x in h), "beats its control": vs > 0}
    res["pass"] = all(res["gates"].values())
    return res


def run(period: str, root: Path = EXPORT, out: Path | None = None) -> dict:
    out = out or OUT[period]
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    if period == "vault":
        p = OUT["seen"] / "summary.json"
        seen = json.loads(p.read_text()) if p.exists() else {}
        if not any((v or {}).get("pass") for v in seen.values()):
            raise SystemExit("registered: 2016–2020 is shown only after a trade passed on seen (information: it is the "
                             "author's training data)")
    a, b, split = PERIODS[period]
    data = {p: load_m5(p, root) for p in ("USDJPY", "EURUSD")}
    if not any(d is not None for d in data.values()):
        raise SystemExit(f"no 5-minute bid/ask data in {root}: run ./fx.sh export --name fx_m5 --gran M5 …")
    for d in data.values():
        if d is not None:
            for s in "ohlc":
                d[f"m_{s}"] = (d[f"bid_{s}"] + d[f"ask_{s}"]) / 2
    res, frames = {}, []
    for tag, spec in TRADES.items():
        d = data.get(spec[0])
        if d is None or d.index[0] > pd.Timestamp(a, tz="UTC") - pd.Timedelta(days=2):
            res[tag] = {"n": 0, "pass": False, "gates": {"data": False}, "note": f"no {spec[0]} data from {a}"}
            continue
        t = run_trade(d, tag, a, b)
        c = run_trade(d, tag, a, b, control=True)
        res[tag] = judge(t, c, split)
        frames.append(t.assign(trade=tag))
    out.mkdir(parents=True, exist_ok=True)
    if frames:
        pd.concat(frames, ignore_index=True).to_csv(out / "trades.csv.gz", index=False)
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "report.md").write_text(report(period, a, b, res))
    return res


def report(period, a, b, res) -> str:
    f = lambda x, d=3: "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"  # noqa: E731
    md = [f"# Forex clock trades ({period}, entries {a} → {b})", "",
          "Registered Dec 14 2026 before any data (research/fx_clock/PREREGISTRATION_2026-12-14.md). OANDA 5-minute "
          "bid/ask: buys fill at the ask, shorts at the bid, exits on the other side; stops from the last close. R = "
          "result ÷ stop distance; bps after OANDA's real spread.", "",
          "| trade | verdict | trades | win | avg R (95% range) | 2× costs | halves | its control | vs control (95% range) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for tag, r in res.items():
        if not r.get("n"):
            md.append(f"| {tag} | {r.get('note', 'no data')} | 0 | | | | | | |")
            continue
        v = "**PASS**" if r["pass"] else "**no** (" + ", ".join(k for k, ok in r["gates"].items() if not ok) + ")"
        md.append(f"| {tag} | {v} | {r['n']} | {r['win']:.0%} | {f(r['avg'])} ({f(r['lo'])} to {f(r['hi'])}) | {f(r['avg_2x'])} | "
                  f"{f(r['halves'][0])} / {f(r['halves'][1])} | {f(r['control_avg'])} ({r['control_n']}) | {f(r['vs_control'])} "
                  f"({f(r['vs_lo'])} to {f(r['vs_hi'])}) |")
    md += ["", "## Where the edge goes (information, basis points per trade)", "",
           "| trade | raw edge (mid, no costs) | its control, raw | at the contest's costs | at OANDA's real spread | OANDA median spread | stops hit | with the author's safety switch |",
           "|---|---|---|---|---|---|---|---|"]
    for tag, r in res.items():
        if r.get("n"):
            md.append(f"| {tag} | {f(r['bps_mid'], 2)} | {f(r['control_bps_mid'], 2)} | {f(r['bps_contest'], 2)} | {f(r['bps'], 2)} | "
                      f"{r['spread_bps']:.2f} | {r['stops']} | {r['switch_n']} trades, avg {f(r['switch_avg'])}R |")
    passed = [t for t, r in res.items() if r.get("pass")]
    if period == "seen":
        md += ["", f"**{', '.join(passed)} passed on 2021–2026 (the author's unseen years) → a paper book in the demo app.**" if passed
               else "**No trade passed → the forex clock trades are closed.**"]
    else:
        md += ["", "2016–2020 is inside the author's training years: information only."]
    return "\n".join(md) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Forex clock trades (registered Dec 14 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS), default="seen")
    a = ap.parse_args(argv)
    run(a.period)
    print((OUT[a.period] / "report.md").read_text())


if __name__ == "__main__":
    main()
