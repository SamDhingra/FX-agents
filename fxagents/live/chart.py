"""Full candle chart for one trade on the live page (Dec 14 2026).

Candles come from the bot's memory when it still holds them, otherwise from OANDA's candle history (mid prices), so
an old trade gets a chart too. The answer carries what the page draws: candles, the entry / exit markers, the stop as
it moved, the first target and any range the setup traded off. Times are UNIX seconds (UTC); the page shows NY time.
"""
from __future__ import annotations

import json
from collections import OrderedDict

import pandas as pd

GRAN = {1: "M1", 5: "M5", 15: "M15", 60: "H1"}
_CACHE: OrderedDict = OrderedDict()           # (symbol, tf, start, end) → bars; small, finished trades only


def _sec(ts) -> int:
    return int(pd.Timestamp(ts).tz_convert("UTC").timestamp())


def _trade(ctx, trade_id: str) -> dict | None:
    """An open position (live state) or a closed trade (journal), in one shape."""
    p = (getattr(ctx.state, "positions", None) or {}).get(trade_id)
    if p is not None and getattr(p, "status", "") == "open":
        return {"id": p.id, "symbol": p.symbol, "side": "LONG" if p.side > 0 else "SHORT", "strategy": p.strategy,
                "status": "open", "opened": p.opened_ts.isoformat() if p.opened_ts is not None else None, "closed": None,
                "entry": p.entry, "exit_price": None, "initial_stop": p.initial_stop, "final_stop": p.stop,
                "r_multiple": None, "realized": None, "events": list(p.events), "meta": dict(p.meta or {}),
                "rr": getattr(p, "rr", None), "risk_per_unit": getattr(p, "risk_per_unit", None),
                "last": p.last_price}
    r = ctx.journal.trade_by_id(trade_id)
    if r is None:
        return None
    r = dict(r)
    r["events"] = json.loads(r.get("events") or "[]")
    r["meta"] = {}
    return r


async def _bars(ctx, sym: str, tf: int, start: pd.Timestamp, end: pd.Timestamp) -> tuple[list, str]:
    try:
        m1 = ctx.store.m1(sym)
    except Exception:  # noqa: BLE001
        m1 = None
    if m1 is not None and len(m1) and m1.index[0] <= start:
        seg = m1[(m1.index >= start) & (m1.index <= end)]
        if tf > 1:
            seg = seg.resample(f"{tf}min", label="left", closed="left").agg(
                {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
        return [[_sec(t), float(x.open), float(x.high), float(x.low), float(x.close)] for t, x in seg.iterrows()], "memory"
    feed = getattr(ctx, "feed", None)
    name = (getattr(feed, "syms", None) or {}).get(sym)
    if feed is None or name is None or not hasattr(feed, "candles"):
        return [], "older than the bot keeps in memory, and no broker history here"
    out, cur = [], start
    for _ in range(4):                                      # ≤ 4 pages of 5,000 candles
        cs = await feed.candles(name, GRAN[tf], start=cur, count=5000)
        if not cs:
            break
        for c in cs:
            if not c.get("complete", True):
                continue
            t = pd.Timestamp(c["time"])
            if t > end:
                break
            m = c["mid"]
            out.append([_sec(t), float(m["o"]), float(m["h"]), float(m["l"]), float(m["c"])])
        last = pd.Timestamp(cs[-1]["time"])
        if last >= end or last <= cur:
            break
        cur = last
    return out, "OANDA history"


async def trade_chart(ctx, trade_id: str, tf: int | None = None) -> dict | None:
    t = _trade(ctx, trade_id)
    if t is None or not t.get("opened"):
        return None
    opened = pd.Timestamp(t["opened"])
    closed = pd.Timestamp(t["closed"]) if t.get("closed") else None
    now = getattr(ctx.state, "now", None)
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    held = ((closed or now) - opened).total_seconds() / 60
    if tf not in GRAN:
        tf = 1 if held <= 90 else 5 if held <= 8 * 60 else 15 if held <= 3 * 24 * 60 else 60
    start = opened - pd.Timedelta(minutes=tf * 90)
    end = min(now, (closed or now) + pd.Timedelta(minutes=tf * 40))
    key = (t["symbol"], tf, start.isoformat(), end.isoformat())
    if closed is not None and key in _CACHE:
        bars, src = _CACHE[key]
    else:
        bars, src = await _bars(ctx, t["symbol"], tf, start, end)
        if closed is not None and bars:
            _CACHE[key] = (bars, src)
            while len(_CACHE) > 64:
                _CACHE.popitem(last=False)
    side = 1 if str(t["side"]).upper().startswith("L") else -1
    # the stop as it moved: entry stop, then every stop_moved event
    stops = [[_sec(opened), float(t["initial_stop"])]] if t.get("initial_stop") is not None else []
    marks = [{"t": _sec(opened), "kind": "entry", "price": t.get("entry"), "side": side}]
    for e in t.get("events") or []:
        k = e.get("kind")
        try:
            ts = _sec(e["ts"])
        except (KeyError, ValueError, TypeError):
            continue
        if k == "stop_moved" and e.get("stop") is not None:
            stops.append([ts, float(e["stop"])])
        elif k == "partial" and e.get("price") is not None:
            marks.append({"t": ts, "kind": "partial", "price": float(e["price"]), "side": side})
    if closed is not None:
        marks.append({"t": _sec(closed), "kind": "exit", "price": t.get("exit_price"), "side": side,
                      "r": t.get("r_multiple"), "reason": t.get("exit_reason")})
    if stops:
        stops.append([_sec(closed or end), stops[-1][1]])
    target = None
    rpu = t.get("risk_per_unit") or (abs(float(t["entry"]) - float(t["initial_stop"])) if t.get("initial_stop") else None)
    rr = t.get("rr")
    if rpu and rr and float(rr) < 50:                     # rule books with no target carry rr 99
        target = float(t["entry"]) + side * float(rr) * float(rpu)
    zone = None
    m = t.get("meta") or {}
    if m.get("range_high") is not None and m.get("range_low") is not None:
        zone = {"high": float(m["range_high"]), "low": float(m["range_low"]), "label": "overnight range"}
    return {"trade": {k: t.get(k) for k in ("id", "symbol", "side", "strategy", "status", "opened", "closed", "entry",
                                             "exit_price", "initial_stop", "final_stop", "r_multiple", "realized",
                                             "exit_reason", "last")},
            "tf": tf, "tfs": sorted(GRAN), "bars": bars, "source": src, "stops": stops, "marks": marks,
            "target": target, "zone": zone,
            "events": [{k: v for k, v in e.items() if k in ("ts", "kind", "price", "stop", "why", "reason", "r", "qty")}
                       for e in (t.get("events") or [])][-40:]}
