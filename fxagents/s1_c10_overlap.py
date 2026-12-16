"""How much Gemini's S1 (NDQ noise-band momentum) and C10 (NDQ morning-to-afternoon, on the account) share.

Both bet on strong NDQ mornings carrying on. Running both doubles the bet on days they agree. This reads S1's trades
from its registered runs (data/year_test/gem_contest_{seen,vault}/trades.csv.gz) and replays C10's frozen rule
(agents/c10_trader.c10_signal, the same code the book runs) on the same 1-minute bid/ask: enter at the 13:00 open,
stop 1.25 ATR(15m) from the 13:00 close, target 2R, out at 15:45; skipped when the stop is outside 0.5–2.5 ATR or
the spread is over 10%/1.3 of the stop. Information only: it decides nothing about S1's rules.

    python -m fxagents.s1_c10_overlap          (./fx.sh s1c10) → data/year_test/s1_c10_overlap/report.md
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .agents.c10_trader import P as C10P, c10_signal
from .imom import load_sets

NY = "America/New_York"
OUT = Path("data/year_test/s1_c10_overlap")
RUNS = {"2021 → Sep 2026": ("gem_contest_seen", ("holdout_m1", "dev_m1"), "2021-01-01", "2026-10-01"),
        "2016 → 2020": ("gem_contest_vault", ("old_m1_idx", "gem_old_m1"), "2016-01-01", "2021-01-01")}


def c10_trades(m: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    """C10 on 1-minute bid/ask `m` (UTC index): one row per trade with NY date, side, R."""
    loc = m.copy()
    loc.index = m.index.tz_convert(NY)
    mid = pd.DataFrame({"open": (loc.bid_o + loc.ask_o) / 2, "high": (loc.bid_h + loc.ask_h) / 2,
                        "low": (loc.bid_l + loc.ask_l) / 2, "close": (loc.bid_c + loc.ask_c) / 2})
    df15 = mid.resample("15min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    t15 = df15.index
    tm = loc.index
    bo, ao, bl, ah, bh, al = (loc[c].to_numpy(float) for c in ("bid_o", "ask_o", "bid_l", "ask_h", "bid_h", "ask_l"))
    rows = []
    for day in pd.bdate_range(a, pd.Timestamp(b) - pd.Timedelta(days=1)):
        t1245 = pd.Timestamp(day.date()).tz_localize(NY) + pd.Timedelta(hours=12, minutes=45)
        i = t15.searchsorted(t1245)
        if i >= len(t15) or t15[i] != t1245:
            continue
        st = c10_signal(df15.iloc[max(0, i - 400): i + 1], NY)
        if not st:
            continue
        side = st["side"]
        k = tm.searchsorted(t1245 + pd.Timedelta(minutes=15))               # first minute at/after 13:00
        if k >= len(tm) or tm[k] >= t1245 + pd.Timedelta(minutes=20):
            continue
        entry = float(ao[k] if side > 0 else bo[k])
        stop = st["close"] - side * C10P["stop_atr"] * st["atr"]
        dist = (entry - stop) * side
        spread = float(ao[k] - bo[k])
        if dist <= 0 or not (0.5 * st["atr"] <= dist <= min(2.5 * st["atr"], 0.10 * entry)) or spread > C10P["spread_frac"] * dist:
            continue
        tgt = entry + side * C10P["target_r"] * dist
        t_exit = t1245 + pd.Timedelta(hours=3)                                 # 15:45
        fill, why, x = None, None, k
        for x in range(k, len(tm)):
            if tm[x] >= t_exit:
                fill, why = float(bo[x] if side > 0 else ao[x]), "time"
                break
            if (side > 0 and bl[x] <= stop) or (side < 0 and ah[x] >= stop):
                o = float(bo[x] if side > 0 else ao[x])
                fill, why = (o if x > k and side * (o - stop) <= 0 else stop), "stop"
                break
            if (side > 0 and bh[x] >= tgt) or (side < 0 and al[x] <= tgt):
                fill, why = tgt, "target"
                break
        if fill is None:
            continue
        rows.append({"date": day.date(), "side": side, "R": side * (fill - entry) / dist, "why": why,
                     "entry_time": tm[k], "exit_time": tm[x]})
    return pd.DataFrame(rows)


def compare(s1: pd.DataFrame, c10: pd.DataFrame) -> dict:
    s1 = s1.copy()
    s1["et"] = pd.to_datetime(s1.entry_time, utc=True).dt.tz_convert(NY)
    s1["xt"] = pd.to_datetime(s1.exit_time, utc=True).dt.tz_convert(NY)
    s1["date"] = s1.et.dt.date
    s1["sgn"] = np.where(s1.side == "long", 1, -1)
    d1 = s1.groupby("date").R.sum()
    d2 = c10.groupby("date").R.sum() if len(c10) else pd.Series(dtype=float)
    both_days = sorted(set(d1.index) & set(d2.index))
    same, stacked, stacked_R = 0, 0, []
    c10_on_stack, c10_alone = [], []
    for _, c in c10.iterrows():
        day = s1[s1.date == c.date]
        if not len(day):
            c10_alone.append(c.R)
            continue
        if (day.sgn == c.side).any():
            same += 1
        held = day[(day.et <= c.entry_time) & (day.xt > c.entry_time) & (day.sgn == c.side)]
        if len(held):
            stacked += 1
            stacked_R.append(float(held.R.sum() + c.R))
            c10_on_stack.append(c.R)
        else:
            c10_alone.append(c.R)
    days = sorted(set(d1.index) | set(d2.index))
    a1, a2 = d1.reindex(days, fill_value=0.0), d2.reindex(days, fill_value=0.0)
    comb = a1 + a2
    bad = int(((a1 < 0) & (a2 < 0)).sum())
    mean = lambda x: float(np.mean(x)) if len(x) else None  # noqa: E731
    return {"s1_trades": int(len(s1)), "s1_days": int(len(d1)), "s1_avg": mean(s1.R),
            "c10_trades": int(len(c10)), "c10_avg": mean(c10.R) if len(c10) else None,
            "days_both": len(both_days), "c10_days_s1_same_side": same,
            "c10_while_s1_open_same_side": stacked, "stacked_day_avg": mean(stacked_R),
            "stacked_worst": float(min(stacked_R)) if stacked_R else None,
            "c10_avg_stacked": mean(c10_on_stack), "c10_avg_alone": mean(c10_alone),
            "corr_daily": float(np.corrcoef(a1, a2)[0, 1]) if len(days) > 2 and a1.std() > 0 and a2.std() > 0 else None,
            "corr_both_days": float(np.corrcoef(d1[both_days], d2[both_days])[0, 1]) if len(both_days) > 2 else None,
            "days_both_lost": bad, "combined_daily_avg": float(comb.mean()), "combined_daily_sd": float(comb.std()),
            "s1_daily_sd": float(a1.std()), "c10_daily_sd": float(a2.std()), "active_days": len(days)}


def run(root: Path = Path("data/export"), yt: Path = Path("data/year_test")) -> dict:
    res = {}
    for name, (run_dir, sets, a, b) in RUNS.items():
        f = yt / run_dir / "trades.csv.gz"
        m = load_sets(sets, "NDQ", root)
        if not f.exists() or m is None:
            res[name] = {"missing": ("S1 trades " if not f.exists() else "") + ("NDQ 1-minute" if m is None else "")}
            continue
        s1 = pd.read_csv(f)
        s1 = s1[s1.strategy == "s1"]
        c10 = c10_trades(m[(m.index >= pd.Timestamp(a, tz="UTC") - pd.Timedelta(days=40)) & (m.index < pd.Timestamp(b, tz="UTC") + pd.Timedelta(days=1))], a, b)
        res[name] = compare(s1, c10)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    (OUT / "report.md").write_text(report(res))
    return res


def _f(x, d=3):
    return "—" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{d}f}"


def report(res: dict) -> str:
    md = ["# S1 (Gemini NDQ noise-band momentum) vs C10 (NDQ morning → afternoon): overlap", "",
          "S1's trades from its registered runs; C10 replayed with its frozen rule on the same 1-minute bid/ask "
          "(sanity check: the registered C10 test had 251 trades at +0.258R on 2021–Sep 2026 and 141 at +0.082R on "
          "2016–2020). R per trade; 'daily' = the R of all trades that day. Information only.", ""]
    for name, r in res.items():
        md += [f"## {name}", ""]
        if "missing" in r:
            md += [f"Missing: {r['missing']}", ""]
            continue
        md += ["| | trades | days | avg R | daily R spread (sd) |", "|---|---|---|---|---|",
               f"| S1 | {r['s1_trades']} | {r['s1_days']} | {_f(r['s1_avg'])} | {r['s1_daily_sd']:.2f} |",
               f"| C10 | {r['c10_trades']} | {r['c10_trades']} | {_f(r['c10_avg'])} | {r['c10_daily_sd']:.2f} |",
               f"| both together | | {r['active_days']} | {_f(r['combined_daily_avg'])} a day | {r['combined_daily_sd']:.2f} |", "",
               f"- C10 days on which S1 also traded: {r['days_both']} of {r['c10_trades']}; S1 took C10's side that day: "
               f"{r['c10_days_s1_same_side']}",
               f"- C10 entered while an S1 trade on the same side was still open (the bet really doubled): "
               f"{r['c10_while_s1_open_same_side']} days; those days together {_f(r['stacked_day_avg'])}R on average, "
               f"worst {_f(r['stacked_worst'])}R",
               f"- C10 on those doubled days {_f(r['c10_avg_stacked'])}R vs {_f(r['c10_avg_alone'])}R on its other days",
               f"- correlation of daily R: {_f(r['corr_daily'], 2)} over all days either traded; "
               f"{_f(r['corr_both_days'], 2)} on days both traded; days both lost: {r['days_both_lost']}", ""]
    return "\n".join(md) + "\n"


if __name__ == "__main__":
    run()
    print((OUT / "report.md").read_text())
