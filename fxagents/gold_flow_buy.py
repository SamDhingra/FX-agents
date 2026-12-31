"""Buy the futures trades for the gold flow test (research/gold_flow/PREREGISTRATION_2026-12-31.md).

Sam approved $5.11 with a hard stop at $6 on Dec 31 2026. Only the windows that were priced are bought. The price is asked
again first, every request is written to a ledger before it is sent, and a saved window is never bought twice.

    python -m fxagents.gold_flow_buy      (./fx.sh flowbuy; needs DATABENTO_API_KEY in .env)
    → data/futures/gc_flow/<window start>.csv.gz + ledger.csv (stays on the server; never published)
"""
from __future__ import annotations

import argparse
import gzip
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pandas as pd

from . import gold_flow as F

URL = "https://hist.databento.com/v0/timeseries.get_range"
STORE = Path("data/futures/gc_flow")
CAP = 6.0
NEEDED = {"ts_recv", "side", "size"}
EMPTY = "ts_recv,side,size\n"


class OverCap(RuntimeError):
    pass


def path(store: Path, start: pd.Timestamp) -> Path:
    return store / f"{start:%Y%m%dT%H%M}.csv.gz"


class Ledger:
    """Dollars asked for so far, on disk before each request goes out."""

    def __init__(self, f: Path, cap: float = CAP):
        self.f, self.cap, self.lock = f, cap, threading.Lock()
        self.spent = float(pd.read_csv(f).usd.sum()) if f.exists() else 0.0

    def add(self, name: str, usd: float) -> None:
        with self.lock:
            if usd > 0 and self.spent + usd > self.cap:
                raise OverCap(f"the next window would take spending past ${self.cap:.2f} (${self.spent:.2f} so far)")
            new = not self.f.exists()
            with self.f.open("a") as h:
                h.write(("window,usd\n" if new else "") + f"{name},{usd:.8f}\n")
                h.flush()
                os.fsync(h.fileno())
            self.spent += usd


def save(p: Path, text: str) -> None:
    tmp = p.with_suffix(".part")
    with gzip.open(tmp, "wt") as h:
        h.write(text)
    tmp.replace(p)


def buy(client: httpx.Client, start: pd.Timestamp, end: pd.Timestamp, usd: float, led: Ledger, store: Path,
        tries: int = 4, wait=time.sleep) -> None:
    p = path(store, start)
    if usd == 0:                                                        # priced at nothing: no trades there
        return save(p, EMPTY)
    q = F.WHAT | {"start": f"{start:%Y-%m-%dT%H:%M}", "end": f"{end:%Y-%m-%dT%H:%M}", "encoding": "csv"}
    for k in range(tries):
        led.add(p.name, usd)
        try:
            r = client.post(URL, data=q)
        except httpx.TransportError:                                    # may have been billed: stays in the ledger
            r = None
        if r is not None and r.is_success:
            text = r.text
            if not text.strip():
                return save(p, EMPTY)
            if not NEEDED <= set(text.split("\n", 1)[0].strip().split(",")):
                raise F.Refused(f"unexpected answer for {q['start']}; columns: {text.splitlines()[0][:200]}")
            return save(p, text)
        if r is not None:
            led.add(p.name, -usd)                                       # turned down, so not billed
            if r.status_code in (401, 403):
                raise F.Refused("Databento didn't accept the key, or the account can't buy this data")
            if r.status_code not in (408, 429) and r.status_code < 500:
                raise F.Refused(f"Databento refused {q['start']} (HTTP {r.status_code}): {r.text[:200]}")
        if k + 1 < tries:
            after = r.headers.get("retry-after", "") if r is not None else ""
            wait(min(float(after), 60) if after.isdigit() else 2 ** k)
    raise RuntimeError(f"no answer for {q['start']} after {tries} tries")


def run(w: pd.DataFrame, client: httpx.Client, store: Path, cap: float = CAP, workers: int = 4, wait=time.sleep) -> Ledger:
    store.mkdir(parents=True, exist_ok=True)
    led = Ledger(store / "ledger.csv", cap)
    todo = [(s, e) for s, e in zip(w.start, w.end) if not path(store, s).exists()]
    if not todo:
        return led
    print(f"{len(todo):,} of {len(w):,} windows to buy; asking for the price again …", flush=True)
    with ThreadPoolExecutor(workers) as ex:
        first = F.price(client, *todo[0], wait=wait)
        usd = [first, *ex.map(lambda x: F.price(client, *x, wait=wait), todo[1:])]
    if led.spent + sum(usd) > cap:
        raise OverCap(f"these windows now cost ${sum(usd):.2f}, on top of ${led.spent:.2f} already asked for; "
                      f"the limit is ${cap:.2f}")
    print(f"${sum(usd):.2f}, inside the ${cap:.2f} limit. Buying …", flush=True)
    jobs = [(s, e, u) for (s, e), u in zip(todo, usd)]
    jobs.sort(key=lambda x: x[2] == 0)                                  # a real window first, alone: checks the format
    buy(client, *jobs[0], led, store, wait=wait)
    for n in range(1, len(jobs), 100):
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(lambda x: buy(client, *x, led, store, wait=wait), jobs[n:n + 100]))
        print(f"  {min(n + 100, len(jobs))} of {len(jobs)} saved, ${led.spent:.2f}", flush=True)
    return led


def approved(w: pd.DataFrame, quoted: Path) -> None:
    """Only what was priced and approved may be bought."""
    if not quoted.exists():
        raise SystemExit("no price check found; run ./fx.sh flowquote first")
    q = pd.read_csv(quoted)
    if list(zip(q.start, q.end)) != [(str(s), str(e)) for s, e in zip(w.start, w.end)]:
        raise SystemExit("the windows are not the ones that were priced and approved. Nothing was bought.")


def main(argv=None):
    argparse.ArgumentParser(description="Buy the approved gold flow data, hard stop at $6").parse_args(argv)
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    if not key:
        raise SystemExit("DATABENTO_API_KEY is not set in .env on this server")
    w = F.windows(F.gold())
    approved(w, F.OUT / "windows.csv")
    try:
        with httpx.Client(auth=(key, ""), timeout=120) as c:
            led = run(w, c, STORE)
    except (F.Refused, RuntimeError) as e:
        raise SystemExit(f"stopped: {e}\nSaved windows are kept and won't be bought again.") from None
    print(f"All {len(w):,} windows are saved. Asked for ${led.spent:.2f} in total. Next: ./fx.sh flowtest")


if __name__ == "__main__":
    main()
