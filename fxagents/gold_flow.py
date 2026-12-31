"""Gold breakout × futures order flow (registered Dec 31 2026, research/gold_flow/PREREGISTRATION_2026-12-31.md).

This file only PRICES the futures data; it has no download code. It lists the 60 minutes before every gold_breakout entry
and asks Databento's free metadata endpoint what the trades in them would cost.

    python -m fxagents.gold_flow          (./fx.sh flowquote; needs DATABENTO_API_KEY in .env)
    → data/year_test/gold_flow_quote/report.md, and the windows with their prices in windows.csv beside it
"""
from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pandas as pd

from . import gold_trail as GT
from .simple_rules import load

URL = "https://hist.databento.com/v0/metadata.get_cost"             # free; the only address this file calls
WHAT = {"dataset": "GLBX.MDP3", "schema": "trades", "symbols": "GC.v.0", "stype_in": "continuous"}
SETS, FIRST, END = ("holdout_m1", "dev_m1"), "2021-01-01", "2026-10-01"
MINUTES = 60
CREDIT = 125.0
OUT = Path("data/year_test/gold_flow_quote")


class Refused(RuntimeError):
    """Databento turned the request down for a reason that won't change by asking again."""


def windows(m1: pd.DataFrame) -> pd.DataFrame:
    """One row per book entry: side, and the 60 minutes up to the start of the fill minute."""
    a = GT.arrays(m1)
    rows = [{"entry_minute": a["idx"][j], "side": side} for j, side, *_ in GT.entries(a)]
    w = pd.DataFrame(rows, columns=["entry_minute", "side"])
    w["start"], w["end"] = w.entry_minute - pd.Timedelta(minutes=MINUTES), w.entry_minute
    return w[["start", "end", "side"]]


def gold() -> pd.DataFrame:
    """The seen period's OANDA gold minutes."""
    files = [Path("data/export") / s / "XAUUSD_M1.csv.gz" for s in SETS]
    if missing := [str(f) for f in files if not f.exists()]:
        raise SystemExit("gold prices missing: " + ", ".join(missing))
    m1 = pd.concat([load(f) for f in files]).sort_index()
    m1 = m1[~m1.index.duplicated()]
    return m1[(m1.index >= pd.Timestamp(FIRST, tz="UTC")) & (m1.index < pd.Timestamp(END, tz="UTC"))]


def price(client: httpx.Client, start: pd.Timestamp, end: pd.Timestamp, tries: int = 6, wait=time.sleep) -> float:
    """Dollars for one window, widened to whole 10 minutes."""
    q = WHAT | {"start": start.floor("10min").strftime("%Y-%m-%dT%H:%M"), "end": end.ceil("10min").strftime("%Y-%m-%dT%H:%M")}
    for k in range(tries):
        try:
            r = client.get(URL, params=q)
        except httpx.TransportError:
            r = None
        if r is not None and r.status_code == 200:
            return float(r.json())
        if r is not None and r.status_code in (401, 403):
            raise Refused("Databento didn't accept the key (check DATABENTO_API_KEY in .env)")
        if r is not None and r.status_code not in (408, 429) and r.status_code < 500:
            raise Refused(f"Databento refused {q['start']} (HTTP {r.status_code}): {r.text[:200]}")
        if k + 1 < tries:
            after = r.headers.get("retry-after", "") if r is not None else ""
            wait(min(float(after), 60) if after.isdigit() else 2 ** k)
    raise RuntimeError(f"no answer for {q['start']} after {tries} tries")


def quote(w: pd.DataFrame, client: httpx.Client, out: Path, workers: int = 4, wait=time.sleep) -> pd.DataFrame:
    """Price every window; answers are saved as they come, so a stopped run carries on where it was."""
    out.mkdir(parents=True, exist_ok=True)
    f = out / "windows.csv"
    known = {}
    if f.exists():
        old = pd.read_csv(f)
        known = {(s, e): u for s, e, u in zip(old.start, old.end, old.usd) if pd.notna(u)}
    w = w.assign(usd=[known.get((str(s), str(e))) for s, e in zip(w.start, w.end)]).reset_index(drop=True)
    w["usd"] = w.usd.astype(float)
    todo = [i for i in w.index if pd.isna(w.usd[i])]
    if todo:                                                            # one alone first: a bad key stops here
        w.loc[todo[0], "usd"] = price(client, w.start[todo[0]], w.end[todo[0]], wait=wait)
    try:
        with ThreadPoolExecutor(workers) as ex:
            for n in range(1, len(todo), 100):
                part = todo[n:n + 100]
                w.loc[part, "usd"] = list(ex.map(lambda i: price(client, w.start[i], w.end[i], wait=wait), part))
                print(f"  {min(n + 99, len(todo))} of {len(todo)} priced", flush=True)
    finally:
        w.to_csv(f, index=False)
    return w


def report(w: pd.DataFrame) -> str:
    total, by = float(w.usd.sum()), w.groupby(w.start.dt.year).usd.agg(["count", "sum"])
    fits = (f"It fits in Databento's ${CREDIT:.0f} sign-up credit, if that is unused." if total <= CREDIT
            else f"That is ${total - CREDIT:,.2f} more than Databento's ${CREDIT:.0f} sign-up credit.")
    md = ["# Gold breakout × futures order flow: what the data would cost", "",
          "Registered Dec 31 2026 (research/gold_flow/PREREGISTRATION_2026-12-31.md). **Nothing was bought.**", "",
          f"**${total:,.2f}** for {len(w):,} windows of {MINUTES} minutes before each gold breakout entry, "
          f"{w.start.min().date()} → {w.end.max().date()}. {fits}", "",
          f"{WHAT['dataset']}, schema {WHAT['schema']}, {WHAT['symbols']} ({WHAT['stype_in']}). Priced in whole 10 minutes, "
          "so the real bill should be a little lower.", "", "| year | windows | dollars |", "|---|---|---|"]
    md += [f"| {y} | {int(r['count'])} | {r['sum']:,.2f} |" for y, r in by.iterrows()]
    empty = int((w.usd == 0).sum())
    if empty:
        md += ["", f"{empty} windows cost nothing, which means Databento has no trades there (a holiday, or a gap)."]
    return "\n".join(md) + "\n"


def main(argv=None):
    argparse.ArgumentParser(description="Price the futures data for the gold flow test; buys nothing").parse_args(argv)
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        raise SystemExit("DATABENTO_API_KEY is not set. Add it to .env on this server (never in chat), then run this again.")
    w = windows(gold())
    print(f"{len(w):,} gold breakout entries; asking Databento for prices (free, nothing is bought) …", flush=True)
    try:
        with httpx.Client(auth=(key, ""), timeout=60) as c:
            w = quote(w, c, OUT)
    except (Refused, RuntimeError) as e:
        raise SystemExit(f"stopped: {e}\nNothing was bought. Run it again to carry on.") from None
    text = report(w)
    (OUT / "report.md").write_text(text)
    (OUT / "summary.json").write_text(json.dumps({"usd": round(float(w.usd.sum()), 2), "windows": len(w), **WHAT}, indent=1))
    print("\n" + text)


if __name__ == "__main__":
    main()
