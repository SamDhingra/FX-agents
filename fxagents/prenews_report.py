"""What the account's pre-news safety step did to the frozen rule books (Dec 16 2026, after ChatGPT's gold review).

Before a tier-1 / high-impact release the position manager locks +0.1R on a trade above +0.15R and closes anything
else. Paper books running a frozen rule skip that step (their record must match the test); the ACCOUNT applies it to
every trade, gold breakout included. This reads the account journal (read-only) and counts, per rule book: trades
the step closed, trades whose stop it tightened, and what those trades finished at, next to the book's other trades.
Each account trade is paired with the same book's PAPER trade that day (same symbol and side, entered within an
hour): the paper book holds through news, so the pair shows what the step changed (fills differ a little too, so the
untouched trades' pairs are shown as the yardstick).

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


def paper_trades(cfg, book: str) -> list[dict]:
    """The paper book's trades (its own journal), or [] when this site runs no such paper book."""
    from .agents.setup_first import shadow_db_for, shadow_modes
    modes = shadow_modes(cfg)
    if book not in modes:
        return []
    path = Path(shadow_db_for(cfg, book, first=modes[0] == book))
    if not path.exists():
        return []
    return [r for r in Journal(str(path)).trades(limit=5000) if str(r.get("strategy") or "").startswith(book)]


def pair(r: dict, paper: list[dict]) -> dict | None:
    t = pd.Timestamp(r["opened"])
    best = None
    for q in paper:
        if q.get("symbol") != r.get("symbol") or q.get("side") != r.get("side") or not q.get("opened"):
            continue
        dt = abs((pd.Timestamp(q["opened"]) - t).total_seconds())
        if dt <= 3600 and (best is None or dt < best[0]):
            best = (dt, q)
    return best[1] if best else None


def run(days: int, out: Path = Path("data/year_test/prenews")) -> str:
    cfg = load_config()
    j = Journal(cfg["storage"]["db_path"])
    rows = [r for r in j.trades(limit=5000) if str(r.get("strategy") or "").startswith(BOOKS)]
    since = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
    rows = [r for r in rows if r.get("opened") and pd.Timestamp(r["opened"]) >= since]
    site = {"paper": "practice account", "live": "LIVE account"}.get(cfg["mode"], cfg["mode"])
    md = [f"# Pre-news safety step on the account's rule books (last {days} days, {site})", "",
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
    md += ["", "## The same days in the paper book (holds through news)", "",
           "| book | group | pairs | account total R | paper total R | account − paper |", "|---|---|---|---|---|---|"]
    detail = []
    for b in BOOKS:
        mine = [r for r in rows if str(r["strategy"]).startswith(b) and r.get("r_multiple") is not None]
        paper = paper_trades(cfg, b)
        if not mine:
            continue
        if not paper:
            md.append(f"| {b} | — | no paper book on this site | | | |")
            continue
        for g in ("untouched", "stop locked +0.1R before news", "closed before news"):
            pr = [(r, pair(r, paper)) for r in mine if classify(r) == g]
            pr = [(r, q) for r, q in pr if q is not None and q.get("r_multiple") is not None]
            if not pr:
                continue
            a = sum(float(r["r_multiple"]) for r, _ in pr)
            p_ = sum(float(q["r_multiple"]) for _, q in pr)
            md.append(f"| {b} | {g} | {len(pr)} | {a:+.2f} | {p_:+.2f} | **{a - p_:+.2f}** |")
            if g != "untouched":
                detail += [f"| {b} | {pd.Timestamp(r['opened']).tz_convert('America/New_York'):%Y-%m-%d %H:%M} | "
                           f"{r['side']} | {g} | {float(r['r_multiple']):+.2f} | {float(q['r_multiple']):+.2f} | "
                           f"{q.get('exit_reason') or ''} |" for r, q in pr]
    if detail:
        md += ["", "| book | entered (NY) | side | step | account R | paper R | paper exit |", "|---|---|---|---|---|---|---|"] + detail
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
