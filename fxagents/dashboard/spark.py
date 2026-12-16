"""A position's 1-minute closes since entry, thinned to a few dozen points — the trend line in the positions tables
(Dec 16 2026, Volt). Any problem → [] (the table just shows no line)."""
from __future__ import annotations

import pandas as pd


def price_path(store, symbol: str, opened, n: int = 48) -> list[float]:
    try:
        m1 = store.m1(symbol)
        if m1 is None or not len(m1):
            return []
        t = pd.Timestamp(opened).floor("min") if opened is not None else None
        i = int(m1.index.searchsorted(t)) if t is not None else max(0, len(m1) - n)
        v = m1.close.to_numpy()[i:][-600:]
    except Exception:  # noqa: BLE001
        return []
    v = [float(x) for x in v]
    if len(v) > n:
        step = len(v) / n
        v = [v[int(k * step)] for k in range(n - 1)] + [v[-1]]
    return [round(x, 5) for x in v]
