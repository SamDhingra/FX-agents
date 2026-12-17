"""Gold overnight breakout × SMC zones and liquidity (registered Dec 17 2026, research/gold_smc/PREREGISTRATION_2026-12-17.md,
before any run). Same entries as the gold_breakout book (fxagents/gold_trail.py). Three primaries:

    H1 entry     skip the day when the fill runs into a fresh opposing 1h/4h zone within 0.25R
    H2 exit      leave on a 5-minute rejection from an opposing 1h/4h zone
    H3 reversal  after taking opposing liquidity or touching an opposing 1h/4h zone, a 5-minute close back inside
                 the overnight range closes the breakout and opens the opposite trade

Zones: FVG, order block, breaker, supply/demand, DTFX on 5m / 15m / 1h / 4h; liquidity = weight ≥ 2 levels of
fxagents/liquidity.level_map. All causal.

    python -m fxagents.gold_smc --period seen|vault     (./fx.sh goldsmc [seen|vault])
    → data/year_test/gold_smc_<period>/report.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import gold_trail as GT
from .breakout_test import RANGE_END, exit_walk, to_broker
from .simple_rules import NY, load

PERIODS = {"seen": (["holdout_m1", "dev_m1"], "2021-01-01", "2026-10-01", "2021-02-01"),
           "vault": (["old_m1"], "2016-01-01", "2021-01-01", "2016-02-01")}
OUT = {p: Path(f"data/year_test/gold_smc_{p}") for p in PERIODS}
TFS = {"5m": ("5min", 288), "15m": ("15min", 288), "1h": ("1h", 240), "4h": ("4h", 180)}
KINDS = ("fvg", "ob", "breaker", "sd", "dtfx")
H1_TFS, HTF = ("1h", "4h"), ("1h", "4h")
BLOCK_R, FUEL_R = 0.25, 3.0
LIQ_DAYS = 60
MIN_REV_PCT = 0.002
SEED = 20261217
NS_MIN = 60_000_000_000


# ── candles and zones ─────────────────────────────────────────────────────
def candles(m1: pd.DataFrame, rule: str) -> pd.DataFrame:
    r = m1.resample(rule, label="right", closed="left")                       # label = the candle's END
    b = pd.DataFrame({"o": r["m_o"].first(), "h": r["m_h"].max(), "l": r["m_l"].min(), "c": r["m_c"].last()}).dropna()
    pc = b.c.shift()
    tr = pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1)
    b["atr"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    b["end"] = b.index.as_unit("ns").asi8
    b["start"] = b["end"] - int(pd.Timedelta(rule).value)
    return b


def _die(C: np.ndarray, end: np.ndarray, k: int, side: int, lo: float, hi: float, max_age: int) -> tuple[int, bool]:
    """(index where the zone dies, died by a close through its far edge?)"""
    stop = min(k + max_age, len(C) - 1)
    seg = C[k + 1:stop + 1]
    hit = seg < lo if side > 0 else seg > hi
    if hit.any():
        return k + 1 + int(np.argmax(hit)), True
    return stop, False


def zones_tf(b: pd.DataFrame, tf: str, max_age: int) -> pd.DataFrame:
    """Every zone on one timeframe: kind, tf, side, lo, hi, born (ns), dead (ns)."""
    O, H, L, C, A, E = (b[k].to_numpy(float) for k in ("o", "h", "l", "c", "atr", "end"))
    E = b["end"].to_numpy(np.int64)
    n = len(C)
    raw: list[tuple] = []                                    # (kind, side, lo, hi, born index)
    # FVG
    for i in range(1, n - 1):
        a = A[i + 1]
        if not np.isfinite(a):
            continue
        if L[i + 1] > H[i - 1] and L[i + 1] - H[i - 1] >= 0.1 * a:
            raw.append(("fvg", 1, H[i - 1], L[i + 1], i + 1))
        if H[i + 1] < L[i - 1] and L[i - 1] - H[i + 1] >= 0.1 * a:
            raw.append(("fvg", -1, H[i + 1], L[i - 1], i + 1))
    # swings → BOS → order block + DTFX
    last_h = last_l = None                                   # (price, idx, broken)
    for i in range(n):
        p = i - 2                                            # fractal at p is known at the close of p + 2
        if p >= 2:
            if H[p] > H[p - 1] and H[p] > H[p - 2] and H[p] >= H[p + 1] and H[p] >= H[p + 2]:
                last_h = [H[p], p, False]
            if L[p] < L[p - 1] and L[p] < L[p - 2] and L[p] <= L[p + 1] and L[p] <= L[p + 2]:
                last_l = [L[p], p, False]
        if not np.isfinite(A[i]):
            continue
        for side, sw, opp in ((1, last_h, last_l), (-1, last_l, last_h)):
            if sw is None or sw[2] or opp is None or not (C[i] > sw[0] if side > 0 else C[i] < sw[0]):
                continue
            sw[2] = True
            s0 = opp[1]
            if s0 >= i:
                continue
            hh, ll = H[s0:i + 1].max(), L[s0:i + 1].min()
            leg = hh - ll
            if leg < 2 * A[i]:
                continue
            for k in range(i, s0 - 1, -1):                   # the last opposite-colour candle in the leg
                if (C[k] < O[k]) if side > 0 else (C[k] > O[k]):
                    raw.append(("ob", side, L[k], H[k], i))
                    break
            if side > 0:
                raw.append(("dtfx", 1, hh - 0.79 * leg, hh - 0.5 * leg, i))
            else:
                raw.append(("dtfx", -1, ll + 0.5 * leg, ll + 0.79 * leg, i))
    # supply / demand: 1–3 small-bodied base candles, then a departure candle with body ≥ 1.5 ATR
    body, rng = np.abs(C - O), H - L
    small = body <= 0.5 * np.where(rng > 0, rng, np.inf)
    for j in range(1, n):
        if not np.isfinite(A[j]) or body[j] < 1.5 * A[j]:
            continue
        k = j
        while k - 1 >= 0 and j - (k - 1) <= 3 and small[k - 1]:
            k -= 1
        if k == j:
            continue
        lo, hi = L[k:j].min(), H[k:j].max()
        if C[j] > O[j] and C[j] > hi:
            raw.append(("sd", 1, lo, hi, j))
        elif C[j] < O[j] and C[j] < lo:
            raw.append(("sd", -1, lo, hi, j))
    def fresh(k: int, d: int, lo: float, hi: float) -> int:
        """End of the first later candle that trades back into the zone (mitigated), or its death."""
        seg = (H[k + 1:d + 1] >= lo) & (L[k + 1:d + 1] <= hi)
        return E[k + 1 + int(np.argmax(seg))] if seg.any() else E[d]

    rows = []
    for kind, side, lo, hi, k in raw:
        d, by_close = _die(C, E, k, side, lo, hi, max_age)
        rows.append((kind, tf, side, lo, hi, E[k], E[d], fresh(k, d, lo, hi)))
        if kind == "ob" and by_close:                        # a failed block flips into a breaker
            d2, _ = _die(C, E, d, -side, lo, hi, max_age)
            rows.append(("breaker", tf, -side, lo, hi, E[d], E[d2], fresh(d, d2, lo, hi)))
    return pd.DataFrame(rows, columns=["kind", "tf", "side", "lo", "hi", "born", "dead", "fresh"])


def all_zones(m1: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    bars = {tf: candles(m1, rule) for tf, (rule, _) in TFS.items()}
    z = pd.concat([zones_tf(bars[tf], tf, age) for tf, (_, age) in TFS.items()], ignore_index=True)
    return z, bars


# ── liquidity ─────────────────────────────────────────────────────────────
def liquidity(m1: pd.DataFrame) -> pd.DataFrame:
    """BSL (side +1) / SSL (side −1) levels of weight ≥ 2: price, side, known (ns), dead (ns: taken or 60 days), taken."""
    from .liquidity import level_map
    r = m1.resample("1h", label="left", closed="left")
    h1 = pd.DataFrame({"open": r["m_o"].first(), "high": r["m_h"].max(), "low": r["m_l"].min(),
                       "close": r["m_c"].last()}).dropna()
    h1.index = h1.index.tz_convert(NY)
    lv = level_map(h1)
    lv = lv[lv.weight >= 2].copy()
    known = lv.known.dt.tz_convert("UTC").astype("datetime64[ns, UTC]").astype(np.int64).to_numpy()
    hh, hl = h1["high"].to_numpy(float), h1["low"].to_numpy(float)
    hs = h1.index.tz_convert("UTC").as_unit("ns").asi8
    mt, mh, ml = m1.index.as_unit("ns").asi8, m1["m_h"].to_numpy(float), m1["m_l"].to_numpy(float)
    horizon = LIQ_DAYS * 86_400 * 1_000_000_000
    dead, taken = np.empty(len(lv), np.int64), np.zeros(len(lv), bool)
    for q, (px, side, kn) in enumerate(zip(lv.price.to_numpy(float), lv.side.to_numpy(int), known)):
        end = kn + horizon
        a, b_ = np.searchsorted(hs, kn, "left"), np.searchsorted(hs, end, "right")
        seg = hh[a:b_] >= px if side > 0 else hl[a:b_] <= px
        dead[q] = end
        if seg.any():
            h0 = hs[a + int(np.argmax(seg))]
            i0, i1 = np.searchsorted(mt, max(h0, kn), "left"), np.searchsorted(mt, h0 + 3_600_000_000_000, "left")
            ms = mh[i0:i1] >= px if side > 0 else ml[i0:i1] <= px
            if ms.any():
                dead[q], taken[q] = mt[i0 + int(np.argmax(ms))], True
    return pd.DataFrame({"price": lv.price.to_numpy(float), "side": lv.side.to_numpy(int), "known": known,
                         "dead": dead, "taken": taken})


# ── per day ───────────────────────────────────────────────────────────────
def _alive(z: pd.DataFrame, t: int) -> pd.DataFrame:
    return z[(z.born <= t) & (z.dead > t)]


def blocked(z: pd.DataFrame, t: int, side: int, entry: float, risk: float) -> pd.DataFrame:
    """Opposing zones still FRESH (not yet revisited) at t whose near edge is within BLOCK_R × R ahead of the entry
    (or that contain it)."""
    o = z[(z.side == -side) & (z.born <= t) & (z.fresh > t)]
    if side > 0:
        return o[(o.hi > entry) & (o.lo - entry <= BLOCK_R * risk)]
    return o[(o.lo < entry) & (entry - o.hi <= BLOCK_R * risk)]


def first_rejection(z: pd.DataFrame, b5: pd.DataFrame, side: int) -> tuple[int | None, int | None]:
    """(5m index of the first touch of any opposing zone, 5m index of the first rejection close after a touch)."""
    if z.empty or b5.empty:
        return None, None
    h, l, c = b5.h.to_numpy(), b5.l.to_numpy(), b5.c.to_numpy()
    st, en = b5.start.to_numpy(), b5.end.to_numpy()
    touch, rej = None, None
    for lo, hi, born, dead in zip(z.lo.to_numpy(), z.hi.to_numpy(), z.born.to_numpy(), z.dead.to_numpy()):
        live = (st >= born) & (en <= dead)
        tm = live & ((h >= lo) if side > 0 else (l <= hi))
        if not tm.any():
            continue
        k0 = int(np.argmax(tm))
        touch = k0 if touch is None else min(touch, k0)
        back = live[k0:] & ((c[k0:] < lo) if side > 0 else (c[k0:] > hi))
        if back.any():
            k1 = k0 + int(np.argmax(back))
            rej = k1 if rej is None else min(rej, k1)
    return touch, rej


def day_rows(m1: pd.DataFrame, judge_from: str) -> pd.DataFrame:
    a = GT.arrays(m1)
    _bday, bmin = to_broker(a["idx"])
    z, bars = all_zones(m1)
    lq = liquidity(m1)
    b5, b15 = bars["5m"], bars["15m"]
    e5, e15 = b5.end.to_numpy(), b15.end.to_numpy()
    atr15 = b15.atr.to_numpy()
    zl = z[z.tf.isin(H1_TFS)]
    zh = z[z.tf.isin(HTF)]
    z15 = z[z.tf == "15m"]
    lk, ld, lp, ls, lt = (lq[k].to_numpy() for k in ("known", "dead", "price", "side", "taken"))
    horizon = LIQ_DAYS * 86_400 * 1_000_000_000
    cut = pd.Timestamp(judge_from, tz="UTC")
    rows = []
    for j, side, entry, stop, risk, spread, t1, rh, rl in GT.entries(a):
        if a["idx"][j] < cut:
            continue
        tf_ = int(a["ns"][j])
        jx, px, why = GT.walk(a, j, t1, side, entry, stop, risk, "base")
        R0 = side * (px - entry) / risk
        r = {"entry_time": a["idx"][j], "side": side, "entry": entry, "risk": risk, "spread": spread, "R": R0, "why": why}
        # H1: blocked + information rows
        bl = blocked(zl, tf_, side, entry, risk)
        r["blocked"] = not bl.empty
        ball = blocked(z, tf_, side, entry, risk)
        r["blocked_15m"] = bool(r["blocked"] or ((ball.tf == "15m") & ball.kind.isin(KINDS)).any())
        for kind in KINDS:
            for tf in TFS:
                r[f"blk_{kind}_{tf}"] = bool(((ball.kind == kind) & (ball.tf == tf)).any())
        alive_lv = (lk <= tf_) & (ld > tf_) & (lk >= tf_ - horizon)
        ahead = (lp > entry) & (lp <= entry + FUEL_R * risk) if side > 0 else (lp < entry) & (lp >= entry - FUEL_R * risk)
        r["fuel"] = bool((alive_lv & (ls == side) & ahead).any())
        t07 = tf_ - int(bmin[j] - RANGE_END) * NS_MIN                    # 07:00 GMT+3 of this broker day
        r["swept_first"] = bool((lt & (ls == -side) & (ld >= t07) & (ld < tf_) & (lk >= ld - horizon)).any())
        # 5m candles after the fill, up to the book's exit and 20:00
        t_end = int(min(a["ns"][min(jx, len(a["ns"]) - 1)], a["ns"][min(t1, len(a["ns"]) - 1)]))
        k_a, k_b = np.searchsorted(b5.start.to_numpy(), tf_, "left"), np.searchsorted(e5, t_end, "right")
        w5 = b5.iloc[k_a:k_b]
        opp_h = zh[(zh.side == -side) & (zh.born < t_end) & (zh.dead > tf_)]
        touch, rej = first_rejection(opp_h, w5, side)
        r["R_h2"], r["h2"] = R0, False
        if rej is not None:
            jd = int(np.searchsorted(a["ns"], int(w5.end.iat[rej]), "left"))
            if jd < jx and jd < t1:
                pxd = a["bid_o"][jd] if side > 0 else a["ask_o"][jd]
                r["R_h2"], r["h2"] = side * (pxd - entry) / risk, True
        opp_15 = z15[(z15.side == -side) & (z15.born < t_end) & (z15.dead > tf_)]
        _t15, rej15 = first_rejection(opp_15, w5, side)
        r["R_h2_15m"] = R0
        if rej15 is not None:
            jd = int(np.searchsorted(a["ns"], int(w5.end.iat[rej15]), "left"))
            if jd < jx and jd < t1:
                r["R_h2_15m"] = side * ((a["bid_o"][jd] if side > 0 else a["ask_o"][jd]) - entry) / risk
        # liquidity on the trade's side, alive at the fill and taken after it
        sid = alive_lv & (ls == side) & ((lp > entry) if side > 0 else (lp < entry)) & lt & (ld > tf_) & (ld < t_end)
        t_liq = int(ld[sid].min()) if sid.any() else None
        r["R_liqexit"] = R0
        if t_liq is not None:
            lvl = lp[sid][np.argmin(ld[sid])]
            c5, en5 = w5.c.to_numpy(), w5.end.to_numpy()
            back = (en5 > t_liq) & ((c5 < lvl) if side > 0 else (c5 > lvl))
            if back.any():
                jd = int(np.searchsorted(a["ns"], int(en5[int(np.argmax(back))]), "left"))
                if jd < jx and jd < t1:
                    r["R_liqexit"] = side * ((a["bid_o"][jd] if side > 0 else a["ask_o"][jd]) - entry) / risk
        # H3: reversal (primary: after liquidity or an HTF zone touch) and the plain reversal control
        c5, en5 = w5.c.to_numpy(), w5.end.to_numpy()
        inside = (c5 < rh) if side > 0 else (c5 > rl)
        cond = np.zeros(len(w5), bool)
        if touch is not None:
            cond[touch:] = True
        if t_liq is not None:
            cond |= en5 > t_liq
        for tag, mask in (("rev", inside & cond), ("plain", inside)):
            r[f"{tag}_R"] = r[f"{tag}_R2"] = r[f"{tag}_day"] = np.nan
            rs, got = -side, None
            for k in np.nonzero(mask)[0]:                     # the first qualifying close: stop ≥ 0.2% away
                jd = int(np.searchsorted(a["ns"], int(en5[k]), "left"))
                if not (jd < jx and jd < t1):
                    break
                pxd = a["bid_o"][jd] if side > 0 else a["ask_o"][jd]
                ext = (a["m_h"][j:jd].max() if side > 0 else a["m_l"][j:jd].min())
                q = int(np.searchsorted(e15, int(a["ns"][jd]), "right")) - 1
                buf = 0.1 * atr15[q] if q >= 0 and np.isfinite(atr15[q]) else 0.0
                rstop = ext + buf if side > 0 else ext - buf
                rrisk = rs * (pxd - rstop)
                if rrisk >= MIN_REV_PCT * pxd:
                    got = (jd, pxd, rstop, rrisk)
                    break
            if got is None:
                continue
            jd, pxd, rstop, rrisk = got
            jx2, px2, _w = exit_walk(a, jd, t1, rs, rstop)
            sp2 = a["ask_o"][jd] - a["bid_o"][jd]
            rR = rs * (px2 - pxd) / rrisk
            r[f"{tag}_R"], r[f"{tag}_R2"] = rR, rR - sp2 / rrisk
            r[f"{tag}_day"] = side * (pxd - entry) / risk + rR * rrisk / risk
        rows.append(r)
    return pd.DataFrame(rows)


# ── judging ───────────────────────────────────────────────────────────────
def _halves(t: pd.DataFrame, d: np.ndarray) -> tuple[float, float]:
    mid = t.entry_time.sort_values().iloc[len(t) // 2]
    first = (t.entry_time < mid).to_numpy()
    return (float(d[first].mean()) if first.any() else np.nan, float(d[~first].mean()) if (~first).any() else np.nan)


def _pos(xs) -> bool:
    return all(np.isfinite(x) and x > 0 for x in xs)


def judge_h1(t: pd.DataFrame, flag: str = "blocked", draws: int = 2000) -> dict:
    sk = t[flag].to_numpy(bool)
    d = np.where(sk, -t.R.to_numpy(float), 0.0)
    lo, hi = GT.paired(t, d)
    rng = np.random.default_rng(SEED)
    R = t.R.to_numpy(float)
    n_s = int(sk.sum())
    obs = float(d.mean())
    rand = np.array([-R[rng.choice(len(R), n_s, replace=False)].sum() / len(R) for _ in range(draws)]) if n_s else np.array([0.0])
    p = float((rand >= obs).mean())
    halves = _halves(t, d)
    gates = {"≥ 100 days skipped": n_s >= 100, "95% range above 0": lo > 0, "both halves > 0": _pos(halves),
             "beats random skips (p < 0.05)": p < 0.05}
    return {"skipped": n_s, "n": len(t), "avg_skipped": float(R[sk].mean()) if n_s else np.nan,
            "avg_kept": float(R[~sk].mean()) if n_s < len(R) else np.nan, "d": obs, "lo": lo, "hi": hi,
            "halves": halves, "p_random": p, "gates": gates, "pass": all(gates.values())}


def judge_h2(t: pd.DataFrame, col: str = "R_h2") -> dict:
    d = (t[col] - t.R).to_numpy(float)
    ch = np.abs(d) > 1e-12
    lo, hi = GT.paired(t, d)
    halves = _halves(t, d)
    d2 = d - np.where(ch, t.spread / t.risk, 0.0)
    gates = {"≥ 100 days changed": int(ch.sum()) >= 100, "95% range above 0": lo > 0, "both halves > 0": _pos(halves),
             "> 0 with an extra spread": float(d2.mean()) > 0}
    return {"changed": int(ch.sum()), "n": len(t), "avg": float(t[col].mean()), "d": float(d.mean()), "lo": lo, "hi": hi,
            "halves": halves, "d_2x": float(d2.mean()), "gates": gates, "pass": all(gates.values())}


def judge_h3(t: pd.DataFrame) -> dict:
    v = t[t.rev_R.notna()]
    pl = t[t.plain_R.notna()]
    if len(v) < 2:
        return {"n": len(v), "gates": {"≥ 100 reversals": False}, "pass": False}
    d = v.rev_R.to_numpy(float)
    lo, hi = GT.paired(v, d)
    halves = _halves(v, d)
    gates = {"≥ 100 reversals": len(v) >= 100, "95% range above 0": lo > 0, "2× costs > 0": float(v.rev_R2.mean()) > 0,
             "both halves > 0": _pos(halves), "beats the plain reversal": float(d.mean()) > float(pl.plain_R.mean())}
    day = t.rev_day.where(t.rev_day.notna(), t.R) - t.R
    return {"n": len(v), "avg": float(d.mean()), "lo": lo, "hi": hi, "avg_2x": float(v.rev_R2.mean()),
            "win": float((d > 0).mean()), "halves": halves, "plain_n": len(pl), "plain_avg": float(pl.plain_R.mean()),
            "day_d": float(day.mean()), "gates": gates, "pass": all(gates.values())}


# ── run ───────────────────────────────────────────────────────────────────
def _f(x, nd=3):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{nd}f}"


def _verdict(j: dict) -> str:
    return "**PASS**" if j["pass"] else "**no** (" + ", ".join(k for k, ok in j["gates"].items() if not ok) + ")"


def report(t: pd.DataFrame, res: dict, period: str, a: str, b: str) -> str:
    h1, h2, h3 = res["H1"], res["H2"], res["H3"]
    md = [f"# Gold breakout × SMC zones and liquidity ({period}, {a} → {b})", "",
          "Registered Dec 17 2026 before running (research/gold_smc/PREREGISTRATION_2026-12-17.md). Same entries as the "
          "gold_breakout book; real OANDA bid/ask; paired per day against the book as it trades today.", "",
          f"The book on these days: {len(t)} days, avg {t.R.mean():+.3f}R, win {(t.R > 0).mean():.0%}.", "",
          "## H1 — skip when a fresh opposing 1h/4h zone sits within 0.25R ahead (primary)", "",
          "| verdict | skipped | skipped avg R | kept avg R | change per day (95% range) | halves | random p |",
          "|---|---|---|---|---|---|---|",
          f"| {_verdict(h1)} | {h1['skipped']} of {h1['n']} | {_f(h1['avg_skipped'])} | {_f(h1['avg_kept'])} | "
          f"{_f(h1['d'])} ({_f(h1['lo'])} to {_f(h1['hi'])}) | {_f(h1['halves'][0])} / {_f(h1['halves'][1])} | {h1['p_random']:.2f} |", "",
          "Information only — each zone kind × timeframe on its own (skip when it alone blocks):", "",
          "| zone | " + " | ".join(TFS) + " |", "|---|" + "---|" * len(TFS)]
    for kind in KINDS:
        cells = []
        for tf in TFS:
            m = t[f"blk_{kind}_{tf}"]
            cells.append(f"{int(m.sum())}: {_f(t.R[m].mean(), 2)} vs {_f(t.R[~m].mean(), 2)}" if m.any() else "0")
        md.append(f"| {kind} | " + " | ".join(cells) + " |")
    md += ["", "(cell = days blocked: their avg R vs the other days' avg R)", ""]
    j15 = judge_h1(t, "blocked_15m", draws=500)
    md.append(f"- the same with 15m zones too: {j15['skipped']} days skipped, change {_f(j15['d'])} "
              f"({_f(j15['lo'])} to {_f(j15['hi'])}), halves {_f(j15['halves'][0])} / {_f(j15['halves'][1])}")
    for name, col in (("fuel: untaken liquidity within 3R ahead", "fuel"),
                      ("already swept the other side before the fill", "swept_first")):
        m = t[col]
        md.append(f"- {name}: {int(m.sum())} days, avg {_f(t.R[m].mean())} vs {_f(t.R[~m].mean())} otherwise")
    md += ["", "## H2 — exit on a 5-minute rejection from an opposing 1h/4h zone (primary)", "",
           "| verdict | days changed | avg R | change per day (95% range) | halves | with an extra spread |", "|---|---|---|---|---|---|",
           f"| {_verdict(h2)} | {h2['changed']} of {h2['n']} | {_f(h2['avg'])} | {_f(h2['d'])} ({_f(h2['lo'])} to {_f(h2['hi'])}) | "
           f"{_f(h2['halves'][0])} / {_f(h2['halves'][1])} | {_f(h2['d_2x'])} |", ""]
    for name, col in (("same with 15m zones", "R_h2_15m"), ("liquidity exit (took a level, closed back)", "R_liqexit")):
        j = judge_h2(t, col)
        md.append(f"- information, {name}: {j['changed']} days changed, change {_f(j['d'])} ({_f(j['lo'])} to {_f(j['hi'])}), "
                  f"halves {_f(j['halves'][0])} / {_f(j['halves'][1])}")
    md += ["", "## H3 — stop and reverse after opposing liquidity / an HTF zone, on a close back inside the range (primary)", "",
           "| verdict | reversals | win | avg R | 95% range | 2× costs | halves | plain reversal (n, avg R) |",
           "|---|---|---|---|---|---|---|---|"]
    if h3["n"] >= 2:
        md.append(f"| {_verdict(h3)} | {h3['n']} | {h3['win']:.0%} | {_f(h3['avg'])} | {_f(h3['lo'])} to {_f(h3['hi'])} | "
                  f"{_f(h3['avg_2x'])} | {_f(h3['halves'][0])} / {_f(h3['halves'][1])} | {h3['plain_n']}, {_f(h3['plain_avg'])} |")
        md += ["", f"- information: the whole day (breakout closed early + reversal) vs the book: {_f(h3['day_d'])}R per day"]
    else:
        md.append(f"| {_verdict(h3)} | {h3['n']} | | | | | | |")
    passed = [k for k in ("H1", "H2", "H3") if res[k]["pass"]]
    md += [""]
    if period == "seen":
        md.append(f"**{', '.join(passed)} pass → one vault run: ./fx.sh goldsmc vault**" if passed
                  else "**No primary passes → the vault is not touched; all three are closed for this book.**")
    else:
        md.append("**Vault verdict: " + "; ".join(f"{k} {'CONFIRMED' if res[k]['pass'] else 'NOT CONFIRMED'}"
                                                 for k in res.get("judged", [])) + ".**")
    return "\n".join(md) + "\n"


def run(period: str, out: Path | None = None, m1: pd.DataFrame | None = None) -> dict:
    out = out or OUT[period]
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    judged = ["H1", "H2", "H3"]
    if period == "vault":
        p = OUT["seen"] / "summary.json"
        seen = json.loads(p.read_text()) if p.exists() else {}
        judged = [k for k in judged if (seen.get(k) or {}).get("pass")]
        if not judged:
            raise SystemExit("registered: the vault is opened only for a primary that passed on seen")
    sets, a, b, judge_from = PERIODS[period]
    if m1 is None:
        parts = [load(Path("data/export") / s / "XAUUSD_M1.csv.gz") for s in sets
                 if (Path("data/export") / s / "XAUUSD_M1.csv.gz").exists()]
        if not parts:
            raise SystemExit(f"no XAUUSD bid/ask export in {sets}")
        m1 = pd.concat(parts).sort_index()
        m1 = m1[~m1.index.duplicated()]
    m1 = m1[(m1.index >= pd.Timestamp(a, tz="UTC")) & (m1.index < pd.Timestamp(b, tz="UTC"))]
    t = day_rows(m1, judge_from)
    res = {"H1": judge_h1(t), "H2": judge_h2(t), "H3": judge_h3(t), "judged": judged}
    if period == "vault":
        for k in ("H1", "H2", "H3"):
            if k not in judged:
                res[k] = {**res[k], "pass": False, "gates": {"not judged on the vault": False}}
    out.mkdir(parents=True, exist_ok=True)
    t.to_csv(out / "days.csv.gz", index=False)
    (out / "report.md").write_text(report(t, res, period, a, b))
    (out / "summary.json").write_text(json.dumps(res, indent=1, default=str))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gold breakout × SMC zones and liquidity (registered Dec 17 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS), default="seen")
    a = ap.parse_args(argv)
    run(a.period)
    print((OUT[a.period] / "report.md").read_text())


if __name__ == "__main__":
    main()
