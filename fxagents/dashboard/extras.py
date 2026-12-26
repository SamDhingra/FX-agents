"""Time machine, edge atlas and evening recap for the dashboard. Read-only: nothing here changes trading.

  timeline(main, c, day)  everything one book did on one NY day — equity, trades with their events, every setup seen
                          (and why it was taken or passed), Jev decisions, news, 5-minute candles — for the slider
  atlas(main)             the setup map as terrain: instrument × setup × hour, height = expectancy shrunk toward the
                          setup's own record, fog = how little data stands behind it, plus how many "peaks" pure luck
                          would produce among that many cells
  recap(main, day)        the day in numbers per book, and a short plain-language script (spoken in the browser)
"""
from __future__ import annotations

import json
import math
import time
from collections import defaultdict
from datetime import timedelta

import numpy as np
import pandas as pd

SHRINK_K = 12


def _day_bounds(main, day: str | None) -> tuple[str, pd.Timestamp, pd.Timestamp]:
    tz = main.cfg["timezone"]
    now = pd.Timestamp(main.state.now) if main.state.now is not None else pd.Timestamp.now(tz=tz)
    if now.tzinfo is None:
        now = now.tz_localize(tz)
    d = pd.Timestamp(day).tz_localize(tz) if day else now.normalize()
    return d.strftime("%Y-%m-%d"), d, d + pd.Timedelta(days=1)


# ── Time machine ─────────────────────────────────────────────────────────────────────────────────────────────────
def timeline(main, c, day: str | None) -> dict:
    ds, a, b = _day_bounds(main, day)
    sa, sb = a.isoformat(), b.isoformat()
    db = c.journal.db
    eq = [[r[0], r[1]] for r in db.execute("SELECT ts, equity FROM equity WHERE ts >= ? AND ts < ? ORDER BY ts", (sa, sb))]
    if len(eq) > 1500:
        eq = eq[:: math.ceil(len(eq) / 1500)]
    tr = []
    for r in db.execute("SELECT * FROM trades WHERE opened < ? AND (closed IS NULL OR closed >= ?) ORDER BY opened", (sb, sa)):
        t = dict(r)
        t["events"] = json.loads(t.get("events") or "[]")
        tr.append({k: t.get(k) for k in ("id", "symbol", "side", "strategy", "opened", "closed", "entry", "initial_stop",
                                          "final_stop", "exit_price", "r_multiple", "realized", "exit_reason", "jev_quality",
                                          "events", "notes")})
    sig = [dict(r) for r in db.execute("SELECT ts, symbol, strategy, side, action, why FROM signals WHERE ts >= ? AND ts < ? "
                                       "ORDER BY ts LIMIT 1500", (sa, sb))]
    dec = []
    for r in main.journal.db.execute("SELECT ts, kind, source, symbol, strategy, outputs FROM decisions WHERE ts >= ? AND ts < ? "
                                     "ORDER BY ts LIMIT 600", (sa, sb)):
        d = dict(r)
        d["outputs"] = json.loads(d["outputs"] or "null")
        dec.append(d)
    bars = {}
    for sym in main.cfg["instruments"]:
        try:
            m1 = main.store.m1(sym)
            seg = m1[(m1.index >= a) & (m1.index < b)]
            if len(seg):
                f = seg.resample("5min", label="left", closed="left").agg(
                    {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
                bars[sym] = [[ts.isoformat(), round(float(x.open), 5), round(float(x.high), 5), round(float(x.low), 5),
                              round(float(x.close), 5)] for ts, x in f.iterrows()]
        except Exception:  # noqa: BLE001
            pass
    news = [{"ts": e["ts"].isoformat(), "title": e["title"], "tier": e["tier"]} for e in (getattr(main.news, "events", None) or [])
            if a <= e["ts"] < b] if main.news else []
    return {"day": ds, "start": sa, "end": sb, "equity": eq, "trades": tr, "signals": sig, "decisions": dec,
            "bars": bars, "news": news}


# ── Edge atlas ───────────────────────────────────────────────────────────────────────────────────────────────────
def atlas(main) -> dict:
    h = getattr(main, "setup_map", None)
    rows = getattr(getattr(h, "map", None), "rows", None)
    if not rows:
        return {"state": (getattr(h, "status", None) or {}).get("state", "off") if h else "off", "cells": []}
    from ..setup_map import setup_name
    acc: dict[tuple, list] = defaultdict(list)
    fam: dict[tuple, list] = defaultdict(list)
    for sym, sid, tfl, hour, wd, r in rows:
        n = setup_name(sid)
        acc[(sym, n, int(hour))].append(float(r))
        fam[(sym, n)].append(float(r))
    cells, ntest, sig = [], 0, 0
    for (sym, n, hr), rs in acc.items():
        x = np.asarray(rs)
        k = len(x)
        fo = float(np.mean(fam[(sym, n)]))
        mu = float(x.mean())
        sd = float(x.std(ddof=1)) if k > 1 else 1.0
        t = mu / (sd / math.sqrt(k)) if k > 1 and sd > 0 else 0.0
        shrunk = (mu * k + fo * SHRINK_K) / (k + SHRINK_K)
        if k >= 10:
            ntest += 1
            sig += abs(t) >= 2
        cells.append({"symbol": sym, "setup": n, "hour": hr, "n": k, "avg_r": round(mu, 3), "shrunk": round(shrunk, 3),
                      "win": round(float((x > 0).mean()), 3), "t": round(t, 2), "fog": round(max(0.0, 1 - k / 80), 3)})
    return {"state": "ready", "cells": cells, "tested": ntest, "peaks": sig, "luck_peaks": round(ntest * 0.0455, 1),
            "symbols": list(main.cfg["instruments"]), "built": (h.status or {}).get("built") if h else None}


# ── Evening recap ────────────────────────────────────────────────────────────────────────────────────────────────
def recap(main, day: str | None) -> dict:
    from . import ghosts
    ds, a, b = _day_bounds(main, day)
    sa, sb = a.isoformat(), b.isoformat()
    books = [("live", main)] + list((getattr(main, "shadows", None) or {}).items())
    out, lines = [], []
    for key, c in books:
        db = c.journal.db
        tr = [dict(r) for r in db.execute("SELECT symbol, side, strategy, r_multiple, realized, exit_reason FROM trades "
                                          "WHERE status='closed' AND closed >= ? AND closed < ? ORDER BY closed", (sa, sb))]
        sig = db.execute("SELECT action, COUNT(*) FROM signals WHERE ts >= ? AND ts < ? GROUP BY action", (sa, sb)).fetchall()
        seen = {r[0]: r[1] for r in sig}
        reasons = [r[0] for r in db.execute("SELECT why FROM signals WHERE ts >= ? AND ts < ? AND action != 'taken'", (sa, sb))]
        rc: dict[str, int] = {}
        for w in reasons:
            f = ghosts.filter_of("passed", w)
            rc[f] = rc.get(f, 0) + 1
        try:
            ghosts.ensure(c.journal)
            gsum = {r[0]: (r[1], r[2]) for r in db.execute(
                "SELECT filter, COUNT(*), SUM(r) FROM ghosts WHERE ts >= ? AND ts < ? AND r IS NOT NULL AND action != 'taken' "
                "GROUP BY filter", (sa, sb))}
        except Exception:  # noqa: BLE001
            gsum = {}
        rs = [t["r_multiple"] or 0 for t in tr]
        best = max(tr, key=lambda t: t["r_multiple"] or -9) if tr else None
        worst = min(tr, key=lambda t: t["r_multiple"] or 9) if tr else None
        bk = {"book": key, "mode": getattr(c, "selection_mode", key), "trades": len(tr), "sum_r": round(sum(rs), 2),
              "pnl": round(sum(t["realized"] or 0 for t in tr), 2), "wins": sum(1 for x in rs if x > 0),
              "best": best, "worst": worst, "seen": sum(seen.values()), "taken": seen.get("taken", 0),
              "passed_by": sorted(rc.items(), key=lambda x: -x[1])[:4],
              "ghosts": {k: {"n": v[0], "saved_r": round(-(v[1] or 0), 2)} for k, v in gsum.items()},
              "open": sum(1 for p in c.state.positions.values() if p.status == "open")}
        out.append(bk)
    # the script: a short paragraph per book, live first, then the paper books that traded
    nm = lambda k: "your practice account" if k == "live" else "the " + k.replace("_", " ") + " book"
    L = out[0]
    if L["trades"]:
        s = f"Today {nm('live')} closed {L['trades']} trade{'s' if L['trades'] != 1 else ''}, {L['wins']} winning, " \
            f"for {L['sum_r']:+.2f}R and {'a gain' if L['pnl'] >= 0 else 'a loss'} of ${abs(L['pnl']):,.0f}."
        if L["best"] and L["trades"] > 1:
            s += f" The best was {L['best']['symbol']} at {L['best']['r_multiple']:+.2f}R"
            s += f"; the worst {L['worst']['symbol']} at {L['worst']['r_multiple']:+.2f}R." if L["worst"] else "."
    else:
        s = f"No trades closed today in {nm('live')}."
    lines.append(s)
    if L["seen"]:
        p = L["seen"] - L["taken"]
        s = f"It saw {L['seen']} setups and took {L['taken']}."
        if L["passed_by"]:
            s += " It passed on " + str(p) + ", mostly because of " + ", ".join(f"{k.lower()} ({n})" for k, n in L["passed_by"][:2]) + "."
        lines.append(s)
    g = sorted(L["ghosts"].items(), key=lambda x: -abs(x[1]["saved_r"]))
    if g:
        k, v = g[0]
        lines.append(f"The {k.lower()} {'saved' if v['saved_r'] >= 0 else 'cost'} about {abs(v['saved_r']):.1f}R on "
                     f"{v['n']} blocked setup{'s' if v['n'] != 1 else ''}, by the ghost yardstick.")
    traded = [x for x in out[1:] if x["trades"]]
    if traded:
        lines.append("On paper: " + "; ".join(f"{x['book'].replace('_', ' ')} {x['trades']} trade{'s' if x['trades'] != 1 else ''}, "
                                              f"{x['sum_r']:+.2f}R" for x in traded) + ".")
    opn = sum(x["open"] for x in out)
    if opn:
        lines.append(f"{opn} position{'s are' if opn != 1 else ' is'} still open across the books.")
    if not main.state.trading_enabled:
        lines.append(f"Entries are paused: {main.state.halt_reason}.")
    return {"day": ds, "books": out, "script": " ".join(lines), "lines": lines}


# ── The day card: after the 17:00 New York close (Dec 25 2026) ──────────────────────────────────────────────────────
def day_window(now: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp, bool]:
    """The last finished trading day (17:00 → 17:00 New York; Saturday and Sunday fall back to Friday's) and whether it
    is still worth showing: until 08:00 the next morning, or all weekend."""
    at17 = lambda d: pd.Timestamp(d.year, d.month, d.day, 17, tz=now.tz)
    d = now.date() if now.hour >= 17 else now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    end = at17(d)
    return at17(d - timedelta(days=1)), end, now - end < pd.Timedelta(hours=48 if d.weekday() == 4 else 15)


def _review_table(db) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS live_review(trade_id TEXT PRIMARY KEY, tags TEXT, grade INTEGER, lesson TEXT, "
               "updated REAL)")


def trade_tags(journal, ids: list[str] | None = None) -> dict[str, list[str]]:
    _review_table(journal.db)
    out = {r[0]: json.loads(r[1] or "[]") for r in journal.db.execute("SELECT trade_id, tags FROM live_review")}
    return out if ids is None else {i: out.get(i, []) for i in ids}


def set_trade_tags(journal, trade_id: str, tags: list, allowed: list[str]) -> list[str]:
    """Tags only: a grade or lesson already written for the trade stays."""
    tags = [t for t in allowed if t in (tags or [])][:8]
    _review_table(journal.db)
    journal.db.execute("INSERT INTO live_review(trade_id, tags, updated) VALUES (?,?,?) ON CONFLICT(trade_id) "
                       "DO UPDATE SET tags=excluded.tags, updated=excluded.updated", (trade_id, json.dumps(tags), time.time()))
    journal.db.commit()
    return tags


def day_card(c) -> dict:
    """Result, best and worst trade, sizes that were cut, and each trade's tags for the last finished trading day."""
    tz = c.cfg["timezone"]
    now = pd.Timestamp(c.state.now) if c.state.now is not None else pd.Timestamp.now(tz=tz)
    now = now.tz_localize(tz) if now.tzinfo is None else now.tz_convert(tz)
    a, b, fresh = day_window(now)
    db, span = c.journal.db, (a.isoformat(), b.isoformat())
    tr = [dict(r) for r in db.execute("SELECT id, symbol, side, strategy, realized, r_multiple, exit_reason, closed FROM trades "
                                      "WHERE status='closed' AND closed >= ? AND closed < ? ORDER BY closed", span)]
    tags = trade_tags(c.journal, [t["id"] for t in tr])
    for t in tr:
        t["tags"] = tags[t["id"]]
    cuts = [dict(r) for r in db.execute("SELECT ts, symbol, strategy, why FROM signals WHERE action='taken' AND why LIKE '%cut to%' "
                                        "AND ts >= ? AND ts < ? ORDER BY ts", span)]
    by = sorted(tr, key=lambda t: t["realized"] or 0)
    return {"day": b.strftime("%Y-%m-%d"), "show": bool(fresh and tr), "trades": tr, "cuts": cuts,
            "pnl": round(sum(t["realized"] or 0 for t in tr), 2), "sum_r": round(sum(t["r_multiple"] or 0 for t in tr), 2),
            "wins": sum(1 for t in tr if (t["realized"] or 0) > 0),
            "best": by[-1]["id"] if by else None, "worst": by[0]["id"] if len(by) > 1 else None}


# ── TradingView: the bot's trades as a Pine Script indicator ──────────────────────────────────────────────────────────
def tv_symbol(cfg, sym: str) -> str:
    """OANDA's TradingView ticker for an instrument (XAU_USD → OANDA:XAUUSD, NAS100_USD → OANDA:NAS100USD)."""
    inst = ((cfg["instruments"].get(sym) or {}).get("oanda") or {}).get("instrument") or sym
    return "OANDA:" + str(inst).replace("_", "")


def pine_script(cfg, c, sym: str, book: str = "live", days: int = 30, max_trades: int = 150) -> str:
    """Pine Script v6 indicator that marks each trade of `book` on `sym` from the last `days`: an entry label with the
    strategy, a line from entry to exit coloured by the result, and the initial stop. Paste into TradingView's Pine
    editor on the matching chart (see tv_symbol). Times are UNIX ms, so the chart's time zone doesn't matter."""
    since = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)).isoformat()
    rows = [dict(r) for r in c.journal.db.execute(
        "SELECT opened, closed, side, strategy, entry, exit_price, initial_stop, r_multiple, status FROM trades "
        "WHERE symbol=? AND opened>=? ORDER BY opened DESC LIMIT ?", (sym, since, max_trades))][::-1]
    ms = lambda ts: int(pd.Timestamp(ts).value // 1_000_000)                     # noqa: E731
    clean = lambda s: str(s or "").replace('"', "'").replace("\\", "/")[:60]      # noqa: E731
    num = lambda v: "float(na)" if v is None or (isinstance(v, float) and not math.isfinite(v)) else repr(float(v))  # noqa: E731
    stamp = pd.Timestamp.now(tz=cfg["timezone"]).strftime("%Y-%m-%d %H:%M")
    head = [f"// FX-Agents — {book} book trades on {sym} ({tv_symbol(cfg, sym)}), last {days} days, generated {stamp} NY.",
            "// Paste into TradingView: Pine Editor → New → Indicator → replace everything → Save → Add to chart.",
            "// Re-generate it from the dashboard to include newer trades. Read-only: it only draws.",
            "//@version=6",
            f'indicator("FX-Agents · {sym} · {book} ({len(rows)} trades)", overlay=true, max_labels_count=500, max_lines_count=500)',
            'showStop = input.bool(true, "Show initial stops")',
            'showName = input.bool(true, "Show strategy names")']
    if not rows:
        return "\n".join(head + ['var table t = table.new(position.top_right, 1, 1)',
                                 'if barstate.islast',
                                 f'    table.cell(t, 0, 0, "No {sym} trades in the last {days} days", text_color=color.gray)', ""])
    strat = [r["strategy"].split("@")[0] for r in rows]
    body = [
        f"var tIn = array.from({', '.join(str(ms(r['opened'])) for r in rows)})",
        f"var tOut = array.from({', '.join(str(ms(r['closed'])) if r['closed'] else '0' for r in rows)})",
        f"var pIn = array.from({', '.join(num(r['entry']) for r in rows)})",
        f"var pOut = array.from({', '.join(num(r['exit_price']) for r in rows)})",
        f"var pStop = array.from({', '.join(num(r['initial_stop']) for r in rows)})",
        f"var rMul = array.from({', '.join(num(r['r_multiple']) for r in rows)})",
        f"var sides = array.from({', '.join('1' if r['side'] == 'LONG' else '-1' for r in rows)})",
        "var names = array.from(" + ", ".join(f'"{clean(s)}"' for s in strat) + ")",
        "if barstate.islastconfirmedhistory",
        "    for i = 0 to array.size(tIn) - 1",
        "        t0 = array.get(tIn, i)",
        "        t1 = array.get(tOut, i)",
        "        px = array.get(pIn, i)",
        "        sd = array.get(sides, i)",
        "        r = array.get(rMul, i)",
        "        isOpen = t1 == 0",
        "        col = isOpen ? color.orange : na(r) ? color.gray : r > 0 ? color.new(color.green, 0) : color.new(color.red, 0)",
        "        txt = (sd > 0 ? \"LONG\" : \"SHORT\") + (showName ? \"\\n\" + array.get(names, i) : \"\") + (isOpen ? \"\\nopen\" : na(r) ? \"\" : \"\\n\" + str.tostring(r, \"+0.00;-0.00\") + \"R\")",
        "        label.new(t0, px, txt, xloc=xloc.bar_time, style=sd > 0 ? label.style_label_up : label.style_label_down, "
        "color=color.new(sd > 0 ? color.teal : color.maroon, 10), textcolor=color.white, size=size.small)",
        "        if not isOpen",
        "            line.new(t0, px, t1, array.get(pOut, i), xloc=xloc.bar_time, color=col, width=2, style=line.style_dashed)",
        "            label.new(t1, array.get(pOut, i), \"x\", xloc=xloc.bar_time, style=label.style_circle, color=col, size=size.tiny)",
        "        if showStop and not na(array.get(pStop, i))",
        "            line.new(t0, array.get(pStop, i), isOpen ? t0 + 3600000 : t1, array.get(pStop, i), xloc=xloc.bar_time, "
        "color=color.new(color.red, 40), style=line.style_dotted)",
        ""]
    return "\n".join(head + body)
