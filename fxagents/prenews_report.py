"""What the account's pre-news safety step did to the frozen rule books (Dec 16 2026, after ChatGPT's gold review).

Before a tier-1 / high-impact release the position manager locks +0.1R on a trade above +0.15R and closes anything
else. Paper books running a frozen rule skip that step (their record must match the test); the ACCOUNT applies it to
every trade, gold breakout included. This reads the account journal (read-only) and counts, per rule book: trades
the step closed, trades whose stop it tightened, and what those trades finished at, next to the book's other trades.

    python -m fxagents.prenews_report [--days 90]        (./fx.sh prenews [days]) → data/year_test/prenews/report.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .config import load_config
from .journal import Journal

BOOKS = ("gold_breakout", "h1_vol_trend", "c10_afternoon", "na_mom")


def classify(r: dict) -> str:
    why = str(r.get("exit_reason") or "")
    if why.startswith("pre-news"):
        return "closed before news"
    try:
        ev = json.loads(r.get("events") or "[]")
    except ValueError:
        ev = []
    if any(e.get("kind") == "stop_moved" and "pre-news" in str(e.get("why", "")) for e in ev):
        return "stop locked +0.1R before news"
    return "untouched"


def run(days: int, out: Path = Path("data/year_test/prenews")) -> str:
    cfg = load_config()
    j = Journal(cfg["storage"]["db_path"])
    rows = [r for r in j.trades(limit=5000) if str(r.get("strategy") or "").startswith(BOOKS)]
    since = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
    rows = [r for r in rows if r.get("opened") and pd.Timestamp(r["opened"]) >= since]
    md = [f"# Pre-news safety step on the account's rule books (last {days} days, {cfg['mode']})", "",
          "Read-only from the account journal. 'Locked' = stop moved to +0.1R before a release; 'closed' = closed "
          "before a release. Finished R includes everything after the step.", "",
          "| book | group | trades | finished avg R | total R | stopped at the locked +0.1R |", "|---|---|---|---|---|---|"]
    for b in BOOKS:
        mine = [r for r in rows if str(r["strategy"]).startswith(b)]
        if not mine:
            continue
        for g in ("untouched", "stop locked +0.1R before news", "closed before news"):
            grp = [r for r in mine if classify(r) == g]
            if not grp:
                continue
            rr = [float(r["r_multiple"]) for r in grp if r.get("r_multiple") is not None]
            locked_out = sum(1 for r in grp if g.startswith("stop locked") and "stop" in str(r.get("exit_reason") or ""))
            md.append(f"| {b} | {g} | {len(grp)} | {sum(rr) / len(rr):+.3f} | {sum(rr):+.2f} | "
                      f"{locked_out if g.startswith('stop locked') else ''} |" if rr else f"| {b} | {g} | {len(grp)} | — | — | |")
    if len(md) == 6:
        md.append("| — | no rule-book trades in the period | | | | |")
    out.mkdir(parents=True, exist_ok=True)
    text = "\n".join(md) + "\n"
    (out / "report.md").write_text(text)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=90)
    print(run(ap.parse_args(argv).days))


if __name__ == "__main__":
    main()
