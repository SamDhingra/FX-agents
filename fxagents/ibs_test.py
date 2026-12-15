"""Daily IBS swing (Gemini's contest strategy), registered Dec 14 2026 before any data
(research/ibs_swing/PREREGISTRATION_2026-12-14.md).

IBS = (close − low) / (high − low) of the daily candle (17:00 NY). Indices ("dip"): buy IBS < 0.20, out on a close
IBS > 0.50 or after 2 daily bars. Gold ("momentum"): buy IBS > 0.80, out on IBS < 0.50 or after 2 bars. Stop: signal
close − 2.5 × ATR(20). Long only, one trade at a time per market, decided at the close, filled at the next open.

Fills on real OANDA daily bid/ask candles: entry at the next open's ask, exits at an open's bid, the stop when a day's
bid low reaches it (at the open if the day opens through it). Financing 5% a year per calendar day held. Each family
against its long-every-day control.

    python -m fxagents.ibs_test [--period seen|vault]     (./fx.sh ibstest [seen|vault])
    → data/year_test/ibs_<period>/report.md   (needs data/export/ibs_d/<SYM>_D.csv.gz: ./fx.sh export --name ibs_d …)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

EXPORT = Path("data/export/ibs_d")
OUT = {"seen": Path("data/year_test/ibs_seen"), "vault": Path("data/year_test/ibs_vault")}
PERIODS = {"seen": ("2021-01-01", "2026-10-01", "2023-11-17"), "vault": ("2016-01-01", "2021-01-01", "2018-07-01")}
FAMILIES = {"dip": ("NDQ", "US30", "US2000", "US500", "JP225"), "momentum": ("XAUUSD",)}
EDGE, MID, MAX_BARS, ATR_N, STOP_ATR = 0.20, 0.50, 2, 20, 2.5
FIN = 0.05                      # financing, share of the entry value per year (registered)
TREND_N = 200                   # the 200-day filter of the 2006–2015 test
OLD_EXPORT = Path("data/export/ibs_old_d")
OLD_OUT = Path("data/year_test/ibs_old")
OLD = ("2006-01-01", "2016-01-01", "2011-01-01")
SEED = 20261214
NY = "America/New_York"


def load_daily(sym: str, root: Path = EXPORT) -> pd.DataFrame | None:
    p = root / f"{sym}_D.csv.gz"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    d.index = pd.to_datetime(d.pop("time"), utc=True)
    return d[~d.index.duplicated()].sort_index()


def signals(d: pd.DataFrame, kind: str, trend: bool = False) -> pd.DataFrame:
    """IBS, ATR(20) and the entry / exit conditions on bid candles (as the contest judge read them).
    trend (Dec 14 2026, the 2006–2015 test): entries and the control only while the close is above its 200-day simple
    average (that day included); before 200 days of history there is no entry."""
    o, h, l, c = d.bid_o, d.bid_h, d.bid_l, d.bid_c
    rng = (h - l).where(h - l > 0)
    ibs = (c - l) / rng
    tr = pd.concat([h, c.shift()], axis=1).max(axis=1) - pd.concat([l, c.shift()], axis=1).min(axis=1)
    atr = tr.rolling(ATR_N).mean()
    out = pd.DataFrame({"ibs": ibs, "atr": atr, "close": c})
    out["ok"] = (c > c.rolling(TREND_N).mean()) if trend else True
    if kind == "dip":
        out["enter"], out["leave"] = ibs < EDGE, ibs > MID
    else:
        out["enter"], out["leave"] = ibs > 1 - EDGE, ibs < MID
    return out


def trades(d: pd.DataFrame, kind: str, sym: str, every_day: bool = False, trend: bool = False) -> pd.DataFrame:
    """Walk the daily candles. Decision at candle i's close → fill at candle i+1's open. every_day: the control
    (enter at every close while flat, same stop and exits)."""
    s = signals(d, kind, trend)
    idx = d.index
    rows, pos = [], None
    n = len(d)
    for i in range(n):
        # 1. the open of candle i: a pending exit, a stop the open jumped through, or a pending entry
        if pos is not None and pos.get("exit_at") == i:
            px = float(d.bid_o.iloc[i])
            rows.append(close(pos, px, idx[i], pos["why_exit"]))
            pos = None
        if pos is not None and float(d.bid_o.iloc[i]) <= pos["stop"]:
            rows.append(close(pos, float(d.bid_o.iloc[i]), idx[i], "stop (gap)"))
            pos = None
        # entry ordered at the previous close?
        if pos is None and i > 0 and _want(s, i - 1, every_day) and not _closed_on(rows, idx[i]):
            ask = float(d.ask_o.iloc[i])
            stop = float(s.close.iloc[i - 1] - STOP_ATR * s.atr.iloc[i - 1])
            if np.isfinite(stop) and ask - stop > 0:
                pos = {"sym": sym, "entry_time": idx[i], "entry": ask, "stop": stop, "spread": ask - float(d.bid_o.iloc[i]),
                       "i0": i, "signal_ibs": float(s.ibs.iloc[i - 1])}
                if float(d.bid_o.iloc[i]) <= stop:              # opened through its own stop
                    rows.append(close(pos, float(d.bid_o.iloc[i]), idx[i], "stop (gap)"))
                    pos = None
        # 2. during candle i: the stop
        if pos is not None and float(d.bid_l.iloc[i]) <= pos["stop"]:
            rows.append(close(pos, pos["stop"], idx[i], "stop"))
            pos = None
        # 3. the close of candle i: the exit rule (filled at the next open)
        if pos is not None and "exit_at" not in pos:
            held = i - pos["i0"] + 1
            if bool(s.leave.iloc[i]):
                pos["exit_at"], pos["why_exit"] = i + 1, "ibs"
            elif held >= MAX_BARS:
                pos["exit_at"], pos["why_exit"] = i + 1, f"{MAX_BARS} bars"
    return pd.DataFrame(rows)                                  # a trade still open at the end of the data is left out


def _want(s: pd.DataFrame, j: int, every_day: bool) -> bool:
    if not np.isfinite(s.atr.iloc[j]) or not np.isfinite(s.ibs.iloc[j]) or not bool(s.ok.iloc[j]):
        return False
    return True if every_day else bool(s.enter.iloc[j])


def _closed_on(rows: list, t) -> bool:
    """A trade that closed at this open blocks a new entry at the same open (the judge: no entry on the exit day)."""
    return bool(rows) and rows[-1]["exit_time"] == t


def close(pos: dict, px: float, t, why: str) -> dict:
    days = max(0.0, (t - pos["entry_time"]).total_seconds() / 86400)
    risk = pos["entry"] - pos["stop"]
    fin = FIN * days / 365 * pos["entry"]
    gross = px - pos["entry"]
    return {**{k: pos[k] for k in ("sym", "entry_time", "entry", "stop", "spread", "signal_ibs")},
            "exit_time": t, "exit": px, "why": why, "days": days, "risk": risk,
            "R": (gross - fin) / risk, "R0": gross / risk, "R10": (gross - 2 * fin) / risk,
            "R2x": (gross - pos["spread"] - 2 * fin) / risk}


def block_ci(t: pd.DataFrame, col: str = "R", n: int = 4000, block: int = 5, seed: int = SEED) -> tuple[float, float]:
    """95% range of the mean, resampling blocks of `block` consecutive NY trading days (every trade of a day together)."""
    if len(t) < 2:
        return (np.nan, np.nan)
    day = pd.to_datetime(t.entry_time).dt.tz_convert(NY).dt.date
    days = np.array(sorted(day.unique()))
    groups = [days[i:i + block] for i in range(0, len(days), block)]
    by_day = {d: g[col].to_numpy(float) for d, g in t.assign(_d=day).groupby("_d")}
    sums = np.array([sum(by_day[d].sum() for d in g) for g in groups])
    cnts = np.array([sum(len(by_day[d]) for d in g) for g in groups])
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(groups), size=(n, len(groups)))
    m = sums[pick].sum(1) / np.maximum(cnts[pick].sum(1), 1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def diff_ci(a: pd.DataFrame, b: pd.DataFrame, n: int = 4000, seed: int = SEED) -> tuple[float, float]:
    """95% range of mean(a.R) − mean(b.R), resampling 5-day blocks of the calendar for both together."""
    if len(a) < 2 or len(b) < 2:
        return (np.nan, np.nan)
    da = pd.to_datetime(a.entry_time).dt.tz_convert(NY).dt.date
    db = pd.to_datetime(b.entry_time).dt.tz_convert(NY).dt.date
    days = np.array(sorted(set(da) | set(db)))
    groups = [days[i:i + 5] for i in range(0, len(days), 5)]
    gi = {d: k for k, g in enumerate(groups) for d in g}
    def agg(t, d):
        s, c = np.zeros(len(groups)), np.zeros(len(groups))
        np.add.at(s, d.map(gi).to_numpy(), t.R.to_numpy(float))
        np.add.at(c, d.map(gi).to_numpy(), 1)
        return s, c
    sa, ca = agg(a, da)
    sb, cb = agg(b, db)
    pick = np.random.default_rng(seed).integers(0, len(groups), size=(n, len(groups)))
    m = sa[pick].sum(1) / np.maximum(ca[pick].sum(1), 1) - sb[pick].sum(1) / np.maximum(cb[pick].sum(1), 1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def judge(t: pd.DataFrame, ctl: pd.DataFrame, split: str) -> dict:
    if not len(t):
        return {"n": 0, "pass": False, "gates": {"at least 100 trades": False}}
    lo, hi = block_ci(t)
    first = pd.to_datetime(t.entry_time) < pd.Timestamp(split, tz="UTC")
    h1 = float(t.R[first].mean()) if first.any() else np.nan
    h2 = float(t.R[~first].mean()) if (~first).any() else np.nan
    vs = float(t.R.mean() - ctl.R.mean()) if len(ctl) else np.nan
    vlo, vhi = diff_ci(t, ctl)
    res = {"n": int(len(t)), "win": float((t.R > 0).mean()), "avg": float(t.R.mean()), "lo": lo, "hi": hi,
           "avg_2x": float(t.R2x.mean()), "avg_fin0": float(t.R0.mean()), "avg_fin10": float(t.R10.mean()),
           "halves": [h1, h2], "control_n": int(len(ctl)), "control_avg": float(ctl.R.mean()) if len(ctl) else np.nan,
           "vs_control": vs, "vs_lo": vlo, "vs_hi": vhi,
           "exits": t.why.value_counts().to_dict(), "days_held": float(t.days.mean())}
    res["gates"] = {"at least 100 trades": res["n"] >= 100, "95% range above 0": lo > 0, "positive at 2× costs": res["avg_2x"] > 0,
                    "both halves > 0": all(np.isfinite(x) and x > 0 for x in (h1, h2)), "beats the long-every-day control": vs > 0}
    res["pass"] = all(res["gates"].values())
    return res


def run(period: str, root: Path = EXPORT, out: Path | None = None) -> dict:
    out = out or OUT[period]
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    if period == "vault":
        p = OUT["seen"] / "summary.json"
        seen = json.loads(p.read_text()) if p.exists() else {}
        if not any((seen.get(f) or {}).get("pass") for f in FAMILIES):
            raise SystemExit("registered: 2016–2020 is shown only for a family that passed on seen (information: it is the "
                             "author's training data)")
    a, b, split = PERIODS[period]
    A, B = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
    data = {s: load_daily(s, root) for fam in FAMILIES.values() for s in fam}
    data = {s: d for s, d in data.items() if d is not None and len(d) and d.index[0] <= A - pd.Timedelta(days=28)
            and d.index[-1] > A}                         # enough history before the period for ATR(20)
    if not data:
        raise SystemExit(f"no daily bid/ask data in {root} covering {a} → {b}: run ./fx.sh export --name ibs_d --gran D …")
    res, info, per = {}, {}, {}
    all_t = []
    for fam, syms in FAMILIES.items():
        if period == "vault" and not (json.loads((OUT["seen"] / "summary.json").read_text()).get(fam) or {}).get("pass"):
            continue
        ts, cs = [], []
        for s in syms:
            if s not in data:
                continue
            t = trades(data[s], fam, s)
            c = trades(data[s], fam, s, every_day=True)
            keep = lambda x: x[(x.entry_time >= A) & (x.entry_time < B)] if len(x) else x  # noqa: E731
            t, c = keep(t), keep(c)
            ts.append(t); cs.append(c)
            per[f"{fam}:{s}"] = {"n": int(len(t)), "avg": float(t.R.mean()) if len(t) else None,
                                 "win": float((t.R > 0).mean()) if len(t) else None,
                                 "control_avg": float(c.R.mean()) if len(c) else None}
        T = pd.concat(ts, ignore_index=True) if ts else pd.DataFrame()
        C = pd.concat(cs, ignore_index=True) if cs else pd.DataFrame()
        res[fam] = judge(T, C, split) | {"symbols": [s for s in syms if s in data]}
        if len(T):
            all_t.append(T.assign(family=fam))
    # information: each rule on the other family's markets
    for fam, other in (("dip", "momentum"), ("momentum", "dip")):
        xs = []
        for s in FAMILIES[other]:
            if s in data:
                t = trades(data[s], fam, s)
                xs.append(t[(t.entry_time >= A) & (t.entry_time < B)] if len(t) else t)
        X = pd.concat(xs, ignore_index=True) if xs else pd.DataFrame()
        info[f"{fam} rule on {other} markets"] = {"n": int(len(X)), "avg": float(X.R.mean()) if len(X) else None}
    out.mkdir(parents=True, exist_ok=True)
    if all_t:
        pd.concat(all_t, ignore_index=True).to_csv(out / "trades.csv.gz", index=False)
    (out / "summary.json").write_text(json.dumps(res | {"per_market": per, "info": info}, indent=1, default=str))
    (out / "report.md").write_text(report(period, a, b, res, per, info))
    return res


def report(period, a, b, res, per, info) -> str:
    f = lambda x, d=3: "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"  # noqa: E731
    md = [f"# Daily IBS swing ({period}, entries {a} → {b})", "",
          "Registered Dec 14 2026 before any data (research/ibs_swing/PREREGISTRATION_2026-12-14.md). Real OANDA daily "
          "bid/ask: entry at the next open's ask, exits at an open's bid, stop on the day's bid low; financing 5%/yr per "
          "day held. R after spread and financing. Control: the same trade entered every day.", "",
          "| family | markets | verdict | trades | win | avg R (95% range) | 2× costs | halves | long-every-day control | vs control (95% range) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for fam, r in res.items():
        if not r.get("n"):
            md.append(f"| {fam} | {', '.join(r.get('symbols', [])) or '—'} | no data | 0 | | | | | | |")
            continue
        v = "**PASS**" if r["pass"] else "**no** (" + ", ".join(k for k, ok in r["gates"].items() if not ok) + ")"
        md.append(f"| {fam} | {', '.join(r['symbols'])} | {v} | {r['n']} | {r['win']:.0%} | {f(r['avg'])} ({f(r['lo'])} to {f(r['hi'])}) | "
                  f"{f(r['avg_2x'])} | {f(r['halves'][0])} / {f(r['halves'][1])} | {f(r['control_avg'])} ({r['control_n']}) | "
                  f"{f(r['vs_control'])} ({f(r['vs_lo'])} to {f(r['vs_hi'])}) |")
    md += ["", "Financing (information): " + "; ".join(
        f"{fam} {f(r.get('avg_fin0'))} at 0%, {f(r.get('avg_fin10'))} at 10%" for fam, r in res.items() if r.get("n")),
        "", "Exits: " + "; ".join(f"{fam} {r.get('exits')} (avg {r.get('days_held', 0):.1f} days held)" for fam, r in res.items() if r.get("n")),
        "", "## Each market (information)", "", "| market | trades | win | avg R | its control |", "|---|---|---|---|---|"]
    md += [f"| {k} | {v['n']} | {v['win']:.0%} | {f(v['avg'])} | {f(v['control_avg'])} |" if v["n"] else f"| {k} | 0 | | | |"
           for k, v in per.items()]
    md += ["", "## Each rule on the other markets (information)", ""]
    md += [f"- {k}: {v['n']} trades, avg {f(v['avg'])}R" for k, v in info.items()]
    if period == "seen":
        passed = [f for f, r in res.items() if r.get("pass")]
        md += ["", f"**{', '.join(passed)} passed on 2021–2026 (the author's unseen years) → a paper book in the demo app. "
                   "2016–2020 (the author's training years, information only): ./fx.sh ibstest vault**" if passed
               else "**No family passed → the IBS swing is closed.**"]
    else:
        md += ["", "2016–2020 is inside the author's training years: information only, it doesn't decide anything."]
    return "\n".join(md) + "\n"


# ── Dec 14 2026: the IBS dip with a 200-day trend filter, judged on unseen 2006–2015 ─────────────────────────────
# research/ibs_swing/PREREGISTRATION_2026-12-14_trend_2006.md

def _pool(data: dict, syms, kind: str, A, B, every_day=False, trend=False) -> tuple[pd.DataFrame, dict]:
    frames, per = [], {}
    for s in syms:
        if s not in data:
            continue
        t = trades(data[s], kind, s, every_day=every_day, trend=trend)
        t = t[(t.entry_time >= A) & (t.entry_time < B)] if len(t) else t
        frames.append(t)
        per[s] = t
    return (pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()), per


def _brief(t: pd.DataFrame) -> dict:
    if not len(t):
        return {"n": 0}
    lo, hi = block_ci(t)
    return {"n": int(len(t)), "win": float((t.R > 0).mean()), "avg": float(t.R.mean()), "lo": lo, "hi": hi}


def run_old(root: Path = OLD_EXPORT, seen_root: Path = EXPORT, out: Path = OLD_OUT) -> dict:
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    a, b, split = OLD
    A, B = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
    syms = FAMILIES["dip"] + FAMILIES["momentum"]
    data = {s: d for s in syms if (d := load_daily(s, root)) is not None and len(d) > TREND_N + 30 and d.index[-1] > A}
    if not any(s in data for s in FAMILIES["dip"]):
        raise SystemExit(f"no index daily bid/ask in {root}: run ./fx.sh export --name ibs_old_d --gran D --from 2004-01-01 "
                         "--until 2016-01-01 --symbols NDQ US30 US2000 US500 JP225 XAUUSD")
    T, per = _pool(data, FAMILIES["dip"], "dip", A, B, trend=True)
    C, _ = _pool(data, FAMILIES["dip"], "dip", A, B, every_day=True, trend=True)
    P, per_plain = _pool(data, FAMILIES["dip"], "dip", A, B)
    res = judge(T, C, split) if len(T) else {"n": 0, "pass": False, "gates": {"at least 100 trades": False}}
    if len(T):
        vs = float(T.R.mean() - P.R.mean()) if len(P) else np.nan
        plo, phi = diff_ci(T, P)
        res.update(vs_plain=vs, vs_plain_lo=plo, vs_plain_hi=phi, plain=_brief(P))
        res["gates"]["beats the plain IBS dip rule"] = bool(np.isfinite(vs) and vs > 0)
        res["pass"] = all(res["gates"].values())
    info = {}
    Pc, _ = _pool(data, FAMILIES["dip"], "dip", A, B, every_day=True)
    info["plain dip rule, 2006–2015"] = _brief(P) | {"control_avg": float(Pc.R.mean()) if len(Pc) else None}
    for trend in (False, True):
        G, _ = _pool(data, FAMILIES["momentum"], "momentum", A, B, trend=trend)
        info[f"gold momentum{' + 200-day filter' if trend else ''}, 2006–2015"] = _brief(G)
    seen = {s: d for s in FAMILIES["dip"] if (d := load_daily(s, seen_root)) is not None and len(d)}
    for lbl, (x, y) in (("filtered dip rule, 2016–2020 (author's design years)", ("2016-01-01", "2021-01-01")),
                        ("filtered dip rule, 2021 → Sep 2026 (seen; suggested the filter)", ("2021-01-01", "2026-10-01"))):
        X, _ = _pool(seen, FAMILIES["dip"], "dip", pd.Timestamp(x, tz="UTC"), pd.Timestamp(y, tz="UTC"), trend=True)
        info[lbl] = _brief(X)
    markets = {s: {"first": str(data[s].index[0].date()), "filtered": _brief(per.get(s, pd.DataFrame())),
                   "plain": _brief(per_plain.get(s, pd.DataFrame()))} for s in FAMILIES["dip"] if s in data}
    out.mkdir(parents=True, exist_ok=True)
    if len(T):
        T.to_csv(out / "trades.csv.gz", index=False)
    (out / "summary.json").write_text(json.dumps({"filtered_dip": res, "info": info, "markets": markets}, indent=1, default=str))
    (out / "report.md").write_text(report_old(res, info, markets, sorted(data)))
    return res


def report_old(r: dict, info: dict, markets: dict, have: list) -> str:
    f = lambda x, d=3: "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"  # noqa: E731
    md = ["# IBS dip + 200-day trend filter, 2006–2015 (unseen)", "",
          "Registered Dec 14 2026 before the export (research/ibs_swing/PREREGISTRATION_2026-12-14_trend_2006.md). "
          "Buy an index day closing in its bottom 20% while above its 200-day average; out on a close in the upper half "
          "or after 2 days; stop 2.5 × ATR(20). Real OANDA daily bid/ask, financing 5%/yr. Data: " + ", ".join(have) + ".", ""]
    if not r.get("n"):
        return "\n".join(md + ["**No filtered trades in 2006–2015.**"]) + "\n"
    v = "**PASS**" if r["pass"] else "**no** (" + ", ".join(k for k, ok in r["gates"].items() if not ok) + ")"
    md += ["| | trades | win | avg R (95% range) | 2× costs | halves (split 2011) | control: every day above the 200-day | vs control (95%) | vs the plain rule (95%) |",
           "|---|---|---|---|---|---|---|---|---|",
           f"| **filtered dip** {v} | {r['n']} | {r['win']:.0%} | {f(r['avg'])} ({f(r['lo'])} to {f(r['hi'])}) | {f(r['avg_2x'])} | "
           f"{f(r['halves'][0])} / {f(r['halves'][1])} | {f(r['control_avg'])} ({r['control_n']}) | {f(r['vs_control'])} "
           f"({f(r['vs_lo'])} to {f(r['vs_hi'])}) | {f(r.get('vs_plain'))} ({f(r.get('vs_plain_lo'))} to {f(r.get('vs_plain_hi'))}) |", "",
           f"Exits: {r.get('exits')} · avg {r.get('days_held', 0):.1f} days held · financing 0%: {f(r.get('avg_fin0'))}, 10%: {f(r.get('avg_fin10'))}",
           "", "## Information (never a pass)", "", "| | trades | win | avg R (95% range) |", "|---|---|---|---|"]
    for k, x in info.items():
        md.append(f"| {k} | {x.get('n', 0)} | {x['win']:.0%} | {f(x['avg'])} ({f(x['lo'])} to {f(x['hi'])}) |" if x.get("n")
                  else f"| {k} | 0 | | |")
    md += ["", "## Each index, 2006–2015", "", "| market | data from | filtered: trades, avg R | plain: trades, avg R |", "|---|---|---|---|"]
    for s, m in markets.items():
        a, p = m["filtered"], m["plain"]
        md.append(f"| {s} | {m['first']} | {a.get('n', 0)}, {f(a.get('avg'))} | {p.get('n', 0)}, {f(p.get('avg'))} |")
    md += ["", ("**PASS → the filtered IBS dip starts as a paper book in the demo app (rules frozen).**" if r["pass"]
                else "**Not passed → the IBS swing stays closed.**")]
    return "\n".join(md) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Daily IBS swing (registered Dec 14 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS) + ("old",), default="seen")
    a = ap.parse_args(argv)
    if a.period == "old":
        run_old()
        print((OLD_OUT / "report.md").read_text())
        return
    run(a.period)
    print((OUT[a.period] / "report.md").read_text())


if __name__ == "__main__":
    main()
