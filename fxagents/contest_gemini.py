"""Gemini's three contest strategies, registered Dec 15 2026 before any data
(research/contest/gemini/PREREGISTRATION_2026-12-15.md; the entry itself: research/contest/gemini/submission.md).

  S1 NA-MOM        NDQ 1-minute: half-hourly breakout of a 14-session time-of-day noise band, band-trail exit, flat 15:58 NY
  S2 TSMOM-D       6 markets daily: 20-day close breakout with the 60-day average, 2 ATR stop, 10-day channel / 40-bar exit
  S3 R2K-NDQ-FADE  US2000 1-minute: short at 09:35 NY after an overnight rise (≤ 2%) that beat NDQ's, out 15:55 NY

Reimplemented from the spec; Gemini's reference code (read, never run) settles ambiguity. Fills on real OANDA bid/ask:
market orders at the open (buys at the ask, sells at the bid), a long's stop when the bid low reaches it (a short's: the
ask high), at the open if the bar opens beyond it. R = profit ÷ (entry fill − initial stop).

    python -m fxagents.contest_gemini --period seen|vault          (./fx.sh gemcontest [seen|vault])
    → data/year_test/gem_contest_<period>/report.md   (judged once; the vault only for a strategy that passed seen)
"""
from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

from .ibs_test import block_ci, diff_ci
from .imom import load_sets

NY = "America/New_York"
MIN = 60_000_000_000                     # one minute in ns
DAY = 1440 * MIN
PERIODS = {"seen": ("2021-01-01", "2026-10-01", "2023-11-17"), "vault": ("2016-01-01", "2021-01-01", "2018-07-01")}
M1_SETS = {"seen": ("holdout_m1", "dev_m1", "gem_m1"), "vault": ("old_m1_idx", "gem_old_m1")}
M1_HINT = {"seen": "./fx.sh export --name gem_m1 --gran M1 --from 2020-11-01 --until 2026-10-02 --symbols {sym}",
           "vault": "./fx.sh export --name gem_old_m1 --gran M1 --from 2015-11-01 --until 2021-01-02 --symbols {sym}"}
D_EXPORT = Path("data/export/tsmom_d")
D_HINT = ("./fx.sh export --name tsmom_d --gran D --from 2015-01-01 --until 2026-12-01 "
          "--symbols XAUUSD NDQ US2000 JP225 USDJPY WTICO_USD")
S2_SYMS = ("XAUUSD", "NDQ", "US2000", "JP225", "USDJPY", "WTICO_USD")
OUT = Path("data/year_test")
FIN = 0.05                               # financing, share of the entry value per year (contest rule)
SEED = 20261215
NAMES = {"s1": "S1 NA-MOM (NDQ noise-band momentum)", "s2": "S2 TSMOM-D (daily trend, 6 markets)",
         "s3": "S3 R2K-NDQ-FADE (US2000 opening fade)"}

# S1 (spec "Every parameter, fixed")
S1_LOOKBACK, S1_K, S1_STOP_SIG, S1_STOP_MIN = 14, 1.25, 1.0, 0.0035
S1_MIN_RANGE, S1_MAX_GAP, S1_MAX_SPREAD, S1_GRACE = 0.0025, 0.03, 0.0005, 5
CP_ENTRY = tuple(range(600, 901, 30))    # 10:00, 10:30 … 15:00 NY (minutes after midnight)
CP_ALL = CP_ENTRY + (930,)               # + 15:30 for the band trail
S1_EXIT = 958                            # 15:58
# S2
S2_ENTRY, S2_EXIT, S2_SMA, S2_ATR, S2_STOP, S2_MAX_BAR, S2_HOLD, S2_SPREAD = 20, 10, 60, 20, 2.0, 2.5, 40, 0.0020
S2_DRAWS = 200
# S3
S3_ATR, S3_STOP, S3_MAX_R, S3_MIN_RANGE, S3_SPREAD = 20, 1.0, 0.0200, 0.0025, 0.0008
S3_SIGNAL, S3_ENTRY, S3_EXIT = 574, 575, 955   # 09:34, 09:35, 15:55
RTH_OPEN, RTH_END, RTH_LATE, ROLL = 570, 960, 955, 1020   # 09:30, 16:00 (end, exclusive), 15:55, 17:00

# information: approximate yearly benchmark rates (%), registered with the test
USD_RATE = {2015: 0.13, 2016: 0.40, 2017: 1.00, 2018: 1.83, 2019: 2.16, 2020: 0.38, 2021: 0.08, 2022: 1.68,
            2023: 5.02, 2024: 5.14, 2025: 4.20, 2026: 3.70}
JPY_RATE = {2015: 0.05, **{y: -0.05 for y in range(2016, 2024)}, 2024: 0.15, 2025: 0.50, 2026: 0.95}


# ── 1-minute data ────────────────────────────────────────────────────────────────────────────────────────────────
class Minutes:
    """1-minute bid/ask arrays (UTC ns times) and, per New York calendar date, the UTC time of local midnight at the
    day's trading-hours offset (09:30 local = base + 570 minutes; daylight saving changes at 02:00, never in RTH)."""

    def __init__(self, df: pd.DataFrame):
        idx = pd.DatetimeIndex(df.index).tz_convert("UTC").as_unit("ns")
        self.t = idx.asi8
        for c in ("bid_o", "bid_h", "bid_l", "bid_c", "ask_o", "ask_h", "ask_l", "ask_c"):
            setattr(self, c.replace("bid_", "b").replace("ask_", "a"), df[c].to_numpy(float))
        self.mo, self.mh = (self.bo + self.ao) / 2, (self.bh + self.ah) / 2
        self.ml, self.mc = (self.bl + self.al) / 2, (self.bc + self.ac) / 2
        self.n = len(self.t)
        dates = idx.tz_convert(NY).tz_localize(None).normalize().unique()
        noon = dates + pd.Timedelta(hours=12)
        off = noon - noon.tz_localize(NY).tz_convert("UTC").tz_localize(None)       # local − UTC
        base = (dates.as_unit("ns").asi8 - off.as_unit("ns").asi8)
        self.dates = [(d.date(), int(b)) for d, b in zip(dates, base)]
        self.base = dict(self.dates)

    def ge(self, ts: int) -> int:                       # first bar at or after ts
        return int(np.searchsorted(self.t, ts, "left"))

    def lt(self, ts: int) -> int:                       # last bar before ts
        return self.ge(ts) - 1

    def at(self, ts: int) -> int:                       # the bar starting exactly at ts, else −1
        i = self.ge(ts)
        return i if i < self.n and self.t[i] == ts else -1

    def weekdays(self):
        return [(d, b) for d, b in self.dates if d.weekday() < 5]


def _ts(ns: int) -> pd.Timestamp:
    return pd.Timestamp(int(ns), unit="ns", tz="UTC")


def walk(M: Minutes, k: int, side: int, stop: float, exit_ts: int, trail=None):
    """Manage a position entered at bar k's open. Returns (exit bar, fill, why, flat-after time) or None (data ended).
    Order per bar (as the reference code): time exit at the bar's open, the stop, then S1's band check on the close."""
    for i in range(k, M.n):
        ti = int(M.t[i])
        if ti >= exit_ts:
            return i, (M.bo[i] if side > 0 else M.ao[i]), "time", ti
        if side > 0 and M.bl[i] <= stop:
            return i, (M.bo[i] if i > k and M.bo[i] <= stop else stop), "stop", ti + MIN
        if side < 0 and M.ah[i] >= stop:
            return i, (M.ao[i] if i > k and M.ao[i] >= stop else stop), "stop", ti + MIN
        if trail is not None:
            ts_cp, base, ub, lb = trail
            nm = ti + MIN
            m, r = divmod(nm - base, MIN)
            if r == 0 and m in ub and nm > ts_cp and ((side > 0 and M.mc[i] < ub[m]) or (side < 0 and M.mc[i] > lb[m])):
                if i + 1 >= M.n:
                    return None
                return i + 1, (M.bo[i + 1] if side > 0 else M.ao[i + 1]), "band", nm
    return None


def m1_record(M: Minutes, base: int, k: int, side: int, entry: float, stop: float, x: int, fill: float, why: str,
              **extra) -> dict:
    risk = abs(entry - stop)
    t_out, roll = int(M.t[x]), base + ROLL * MIN
    nights = 0 if t_out < roll else 1 + (t_out - roll) // DAY          # 17:00 NY rollovers held through
    fin = FIN * nights / 365 * entry
    sp_in, sp_out = M.ao[k] - M.bo[k], M.ao[x] - M.bo[x]
    R = (side * (fill - entry) - fin) / risk
    return {"entry_time": _ts(M.t[k]), "side": "long" if side > 0 else "short", "entry": entry, "stop": stop,
            "exit_time": _ts(t_out), "exit": fill, "why": why, "risk": risk, "nights": int(nights), "R": R,
            "R2x": R - (sp_in + sp_out) / 2 / risk, "Rslip": R - (sp_out / risk if why == "stop" else 0.0), **extra}


# ── S1 NA-MOM ────────────────────────────────────────────────────────────────────────────────────────────────────
def s1_days(M: Minutes) -> list[dict]:
    """Walk NY weekdays with a 09:30 bar (reference code): the band context once 14 valid sessions and a previous close
    exist, then the history update after the day (valid = a bar at/after 15:55 and an RTH mid range ≥ 0.25%)."""
    hist = {cp: deque(maxlen=S1_LOOKBACK) for cp in CP_ALL}
    prev_close, out = None, []
    for d, base in M.weekdays():
        i0 = M.at(base + RTH_OPEN * MIN)
        if i0 < 0:
            continue
        iend = M.ge(base + RTH_END * MIN)
        day_open = float(M.mo[i0])
        if prev_close is not None and len(hist[CP_ENTRY[0]]) == S1_LOOKBACK:
            sig = {cp: float(np.mean(hist[cp])) for cp in CP_ALL}
            hi, lo = max(day_open, prev_close), min(day_open, prev_close)
            out.append({"date": d, "base": base, "i0": i0, "open": day_open, "prev": prev_close, "sig": sig,
                        "gap_ok": abs(day_open / prev_close - 1.0) <= S1_MAX_GAP,
                        "ub": {cp: hi * (1 + S1_K * sig[cp]) for cp in CP_ALL},
                        "lb": {cp: lo * (1 - S1_K * sig[cp]) for cp in CP_ALL}})
        late = M.t[iend - 1] >= base + RTH_LATE * MIN
        rng = (M.mh[i0:iend].max() - M.ml[i0:iend].min()) / day_open
        if late and rng >= S1_MIN_RANGE:
            for cp in CP_ALL:
                hist[cp].append(abs(float(M.mc[M.lt(base + cp * MIN)]) / day_open - 1.0))
            prev_close = float(M.mc[iend - 1])
    return out


def s1_one(M: Minutes, c: dict, k: int, side: int, dist: float, ts_cp: int, trail: bool = True):
    entry = float(M.ao[k] if side > 0 else M.bo[k])
    stop = float(M.mo[k]) - side * dist
    w = walk(M, k, side, stop, c["base"] + S1_EXIT * MIN, (ts_cp, c["base"], c["ub"], c["lb"]) if trail else None)
    if w is None:
        return None
    x, fill, why, flat_after = w
    cp = (ts_cp - c["base"]) // MIN
    return m1_record(M, c["base"], k, side, entry, stop, x, float(fill), why, checkpoint=f"{cp // 60:02d}:{cp % 60:02d}"), flat_after


def s1_run(M: Minutes) -> dict:
    """The strategy, its other-side twin per trade (control 1) and long-every-day-at-10:00 (control 2)."""
    days = s1_days(M)
    trades, twins, ctl2 = [], [], []
    for c in days:
        if not c["gap_ok"]:
            continue
        base, took, flat_after = c["base"], {1: False, -1: False}, c["base"] + RTH_OPEN * MIN
        for cp in CP_ENTRY:
            ts = base + cp * MIN
            if ts < flat_after:
                continue
            j, k = M.lt(ts), M.ge(ts)
            if j < c["i0"] or k >= M.n or M.t[k] >= ts + S1_GRACE * MIN:
                continue
            if (M.ao[k] - M.bo[k]) / M.mo[k] > S1_MAX_SPREAD:
                continue
            cc = M.mc[j]
            if cc > c["ub"][cp] and not took[1]:
                side = 1
            elif cc < c["lb"][cp] and not took[-1]:
                side = -1
            else:
                continue
            dist = max(S1_STOP_SIG * c["sig"][cp] * c["open"], S1_STOP_MIN * c["open"])
            took[side] = True
            res = s1_one(M, c, k, side, dist, ts)
            if res is None:
                break
            rec, flat_after = res
            twin = s1_one(M, c, k, -side, dist, ts)
            if twin is None:
                continue
            trades.append(rec)
            twins.append(twin[0])
        # control 2: long every day at 10:00 (same day filters), stop or 15:58, no band exit
        ts = base + CP_ENTRY[0] * MIN
        k = M.ge(ts)
        if k < M.n and M.t[k] < ts + S1_GRACE * MIN and (M.ao[k] - M.bo[k]) / M.mo[k] <= S1_MAX_SPREAD:
            dist = max(S1_STOP_SIG * c["sig"][CP_ENTRY[0]] * c["open"], S1_STOP_MIN * c["open"])
            res = s1_one(M, c, k, 1, dist, ts, trail=False)
            if res is not None:
                ctl2.append(res[0])
    T, W = pd.DataFrame(trades), pd.DataFrame(twins)
    C1 = T[["entry_time"]].assign(R=(T.R + W.R) / 2) if len(T) else pd.DataFrame(columns=["entry_time", "R"])
    return {"T": T, "twin": W, "C1": C1, "C2": pd.DataFrame(ctl2), "days": len(days)}


def shuffle_p(T: pd.DataFrame, W: pd.DataFrame, n: int = 1000, seed: int = SEED) -> float:
    """Share of 1,000 random-side shuffles (same entries) whose average R is at least the strategy's."""
    if not len(T):
        return float("nan")
    long_ = np.where(T.side == "long", T.R, W.R)
    short_ = np.where(T.side == "long", W.R, T.R)
    coin = np.random.default_rng(seed).random((n, len(T))) < 0.5
    means = np.where(coin, long_, short_).mean(1)
    return float((means >= T.R.mean()).mean())


# ── S3 R2K-NDQ-FADE ──────────────────────────────────────────────────────────────────────────────────────────────
def s3_run(R: Minutes, N: Minutes) -> dict:
    """The strategy, short-every-day (control 1) and the inverse filter (control 2), on the same day universe."""
    tr, prev_r, prev_n = deque(maxlen=S3_ATR), None, None
    strat, every, inverse, days = [], [], [], 0
    for d, base in R.weekdays():
        nb = N.base.get(d)
        i34, i35 = R.at(base + S3_SIGNAL * MIN), R.at(base + S3_ENTRY * MIN)
        n34 = N.at(nb + S3_SIGNAL * MIN) if nb is not None else -1
        if len(tr) == S3_ATR and prev_r is not None and prev_n is not None and i34 >= 0 and i35 >= 0 and n34 >= 0:
            days += 1
            rr = float(R.mc[i34]) / prev_r - 1.0
            rn = float(N.mc[n34]) / prev_n - 1.0
            if (R.ao[i35] - R.bo[i35]) / R.mo[i35] <= S3_SPREAD:
                stop = float(R.mo[i35]) + S3_STOP * float(np.mean(tr))
                w = walk(R, i35, -1, stop, base + S3_EXIT * MIN)
                if w is not None:
                    x, fill, why, _ = w
                    rec = m1_record(R, base, i35, -1, float(R.bo[i35]), stop, x, float(fill), why, r_on=rr, r_ndq=rn)
                    every.append(rec)
                    if 0.0 < rr <= S3_MAX_R and rr > rn:
                        strat.append(rec)
                    if rr <= 0.0 or rr <= rn:
                        inverse.append(rec)
        i0 = R.at(base + RTH_OPEN * MIN)                    # history after the session (reference code)
        if i0 >= 0:
            iend = R.ge(base + RTH_END * MIN)
            if R.t[iend - 1] >= base + RTH_LATE * MIN:
                o, h, lo = float(R.mo[i0]), float(R.mh[i0:iend].max()), float(R.ml[i0:iend].min())
                if (h - lo) / o >= S3_MIN_RANGE:
                    if prev_r is not None:
                        tr.append(max(h - lo, abs(h - prev_r), abs(lo - prev_r)))
                    prev_r = float(R.mc[iend - 1])
        if nb is not None:
            j0 = N.at(nb + RTH_OPEN * MIN)
            if j0 >= 0:
                jend = N.ge(nb + RTH_END * MIN)
                if N.t[jend - 1] >= nb + RTH_LATE * MIN:
                    prev_n = float(N.mc[jend - 1])
    return {"T": pd.DataFrame(strat), "C1": pd.DataFrame(every), "C2": pd.DataFrame(inverse), "days": days}


# ── S2 TSMOM-D ───────────────────────────────────────────────────────────────────────────────────────────────────
def load_daily(sym: str, root: Path = D_EXPORT) -> pd.DataFrame | None:
    p = root / f"{sym}_D.csv.gz"
    if not p.exists():
        return None
    d = pd.read_csv(p)
    d.index = pd.to_datetime(d.pop("time"), utc=True)
    return d[~d.index.duplicated()].sort_index()


def s2_prep(d: pd.DataFrame) -> dict:
    o, h = (d.bid_o + d.ask_o) / 2, (d.bid_h + d.ask_h) / 2
    lo, c = (d.bid_l + d.ask_l) / 2, (d.bid_c + d.ask_c) / 2
    pc = c.shift(1)
    tr = pd.concat([h - lo, (h - pc).abs(), (lo - pc).abs()], axis=1).max(axis=1)
    P = {"o": o, "h": h, "l": lo, "c": c, "atr": tr.rolling(S2_ATR, min_periods=S2_ATR).mean(),
         "sma": c.rolling(S2_SMA, min_periods=S2_SMA).mean(),
         "d20hi": h.shift(1).rolling(S2_ENTRY, min_periods=S2_ENTRY).max(),
         "d20lo": lo.shift(1).rolling(S2_ENTRY, min_periods=S2_ENTRY).min(),
         "d10hi": h.shift(1).rolling(S2_EXIT, min_periods=S2_EXIT).max(),
         "d10lo": lo.shift(1).rolling(S2_EXIT, min_periods=S2_EXIT).min()}
    P = {k: v.to_numpy(float) for k, v in P.items()}
    for k in ("bid_o", "bid_h", "bid_l", "ask_o", "ask_h", "ask_l"):
        P[k] = d[k].to_numpy(float)
    P["t"] = pd.DatetimeIndex(d.index).as_unit("ns").asi8
    P["n"] = len(d)
    return P


def s2_trade(P: dict, e: int, side: int, stop: float):
    """Manage from entry bar e (bars e … n−2, as the reference loop). Returns (exit bar, fill, why, resume) or None."""
    for k in range(e, P["n"] - 1):
        if side > 0 and P["bid_l"][k] <= stop:
            return k, (P["bid_o"][k] if k > e and P["bid_o"][k] <= stop else stop), "stop", k
        if side < 0 and P["ask_h"][k] >= stop:
            return k, (P["ask_o"][k] if k > e and P["ask_o"][k] >= stop else stop), "stop", k
        chan = (side > 0 and P["c"][k] < P["d10lo"][k]) or (side < 0 and P["c"][k] > P["d10hi"][k])
        if chan or k - e + 1 >= S2_HOLD:
            return k + 1, (P["bid_o"][k + 1] if side > 0 else P["ask_o"][k + 1]), ("channel" if chan else "40 bars"), k + 1
    return None


def s2_record(P: dict, sym: str, e: int, side: int, stop: float, x: int, fill: float, why: str) -> dict:
    entry = float(P["ask_o"][e] if side > 0 else P["bid_o"][e])
    risk = abs(entry - stop)
    days = (P["t"][x] - P["t"][e]) / DAY
    fin = FIN * days / 365 * entry
    gross = side * (fill - entry)
    sp_in, sp_out = P["ask_o"][e] - P["bid_o"][e], P["ask_o"][x] - P["bid_o"][x]
    R = (gross - fin) / risk
    year = _ts(P["t"][e]).year
    alt = fin_alt(sym, side, year) * days / 365 * entry
    return {"sym": sym, "entry_time": _ts(P["t"][e]), "side": "long" if side > 0 else "short", "entry": entry,
            "stop": stop, "exit_time": _ts(P["t"][x]), "exit": fill, "why": why, "days": days, "risk": risk, "R": R,
            "R2x": R - (sp_in + sp_out) / 2 / risk, "R2x2f": R - (sp_in + sp_out) / 2 / risk - fin / risk,
            "Rslip": R - (sp_out / risk if why == "stop" else 0.0), "Ralt": (gross - alt) / risk}


def fin_alt(sym: str, side: int, year: int) -> float:
    """Information only: approximate OANDA-style financing rate paid per year (negative = earned)."""
    usd, jpy = USD_RATE.get(year, 3.7) / 100, JPY_RATE.get(year, 0.95) / 100
    if sym == "USDJPY":
        diff = usd - jpy
        return 0.01 - diff if side > 0 else 0.01 + diff
    base = jpy if sym == "JP225" else usd
    return base + 0.025 if side > 0 else 0.025 - base


def s2_strategy(P: dict, sym: str) -> list[dict]:
    """The reference loop: decide at bar t's close, enter at t+1's open; after a stop the same close may enter again,
    after a channel or 40-bar exit (filled at the next open) the next decision is at that next bar's close."""
    rows, t, n = [], S2_SMA, P["n"]
    while t < n - 1:
        a = P["atr"][t]
        if not np.isfinite(a) or a <= 0 or P["h"][t] - P["l"][t] > S2_MAX_BAR * a:
            t += 1
            continue
        c = P["c"][t]
        side = 1 if (c > P["d20hi"][t] and c > P["sma"][t]) else -1 if (c < P["d20lo"][t] and c < P["sma"][t]) else 0
        e = t + 1
        if side == 0 or (P["ask_o"][e] - P["bid_o"][e]) / P["o"][e] > S2_SPREAD:
            t += 1
            continue
        stop = float(P["o"][e] - side * S2_STOP * a)
        res = s2_trade(P, e, side, stop)
        if res is None:
            break
        x, fill, why, t = res
        rows.append(s2_record(P, sym, e, side, stop, x, float(fill), why) | {"bar": e})
    return rows


def s2_run(data: dict, A: pd.Timestamp, B: pd.Timestamp, seed: int = SEED) -> dict:
    """Pooled strategy; control 1 = random dates and sides (200 draws, same count per market); control 2 = the same
    entries taken long."""
    rng = np.random.default_rng(seed)
    a_ns, b_ns = A.as_unit("ns").value, B.as_unit("ns").value
    T, C1, C2, per = [], [], [], {}
    for sym, d in data.items():
        P = s2_prep(d)
        rows = [r for r in s2_strategy(P, sym) if a_ns <= r["entry_time"].value < b_ns]
        T += rows
        for r in rows:                                         # control 2: the same entry, long
            e = r["bar"]
            stop = float(P["o"][e] - S2_STOP * P["atr"][e - 1])
            res = s2_trade(P, e, 1, stop)
            if res is not None:
                C2.append(s2_record(P, sym, e, 1, stop, res[0], float(res[1]), res[2]))
        elig = [e for e in range(S2_SMA + 1, P["n"] - 1)
                if a_ns <= P["t"][e] < b_ns and np.isfinite(P["atr"][e - 1]) and P["atr"][e - 1] > 0
                and (P["ask_o"][e] - P["bid_o"][e]) / P["o"][e] <= S2_SPREAD]
        draws = []
        if rows and elig:
            for _ in range(S2_DRAWS):                          # control 1: random dates, random sides
                es = rng.choice(elig, size=len(rows), replace=len(rows) > len(elig))
                sides = rng.choice((1, -1), size=len(rows))
                for e, s in zip(es, sides):
                    stop = float(P["o"][e] - s * S2_STOP * P["atr"][e - 1])
                    res = s2_trade(P, int(e), int(s), stop)
                    if res is not None:
                        draws.append(s2_record(P, sym, int(e), int(s), stop, res[0], float(res[1]), res[2]))
        C1 += draws
        per[sym] = {"n": len(rows), "avg": float(np.mean([r["R"] for r in rows])) if rows else None,
                    "win": float(np.mean([r["R"] > 0 for r in rows])) if rows else None,
                    "random_avg": float(np.mean([r["R"] for r in draws])) if draws else None,
                    "first": str(d.index[0].date()), "last": str(d.index[-1].date())}
    return {"T": pd.DataFrame(T), "C1": pd.DataFrame(C1), "C2": pd.DataFrame(C2), "per": per}


# ── judging ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _mean(t: pd.DataFrame, col: str = "R") -> float:
    return float(t[col].mean()) if len(t) and col in t else float("nan")


def judge(T: pd.DataFrame, controls: dict, split: str) -> dict:
    if not len(T):
        return {"n": 0, "pass": False, "gates": {"at least 100 trades": False}, "controls": {}}
    lo, hi = block_ci(T)
    first = pd.to_datetime(T.entry_time) < pd.Timestamp(split, tz="UTC")
    h1 = float(T.R[first].mean()) if first.any() else np.nan
    h2 = float(T.R[~first].mean()) if (~first).any() else np.nan
    res = {"n": int(len(T)), "win": float((T.R > 0).mean()), "avg": float(T.R.mean()), "lo": lo, "hi": hi,
           "avg_2x": _mean(T, "R2x"), "halves": [h1, h2], "controls": {}}
    gates = {"at least 100 trades": res["n"] >= 100, "95% range above 0": bool(lo > 0),
             "positive at 2× spread": bool(res["avg_2x"] > 0),
             "both halves > 0": all(np.isfinite(x) and x > 0 for x in (h1, h2))}
    for name, C in controls.items():
        vs = res["avg"] - _mean(C)
        vlo, vhi = diff_ci(T, C) if len(C) else (np.nan, np.nan)
        res["controls"][name] = {"n": int(len(C)), "avg": _mean(C), "vs": vs, "vs_lo": vlo, "vs_hi": vhi}
        gates[f"beats {name}"] = bool(np.isfinite(vs) and vs > 0)
    res["gates"], res["pass"] = gates, all(gates.values())
    return res


def info(T: pd.DataFrame) -> dict:
    if not len(T):
        return {}
    y = pd.to_datetime(T.entry_time).dt.year
    out = {"by_year": {int(k): [int(len(g)), float(g.R.mean())] for k, g in T.groupby(y)},
           "by_side": {k: [int(len(g)), float(g.R.mean())] for k, g in T.groupby("side")},
           "exits": {k: int(v) for k, v in T.why.value_counts().items()},
           "stop_slip": _mean(T, "Rslip")}
    if "checkpoint" in T:
        out["by_checkpoint"] = {k: [int(len(g)), float(g.R.mean())] for k, g in T.groupby("checkpoint")}
    return out


# ── data checks and the run ──────────────────────────────────────────────────────────────────────────────────────
def _m1(period: str, sym: str, A: pd.Timestamp, B: pd.Timestamp, root: Path) -> tuple[pd.DataFrame | None, str | None]:
    m = load_sets(M1_SETS[period], sym, root)
    if m is None or not len(m):
        return None, f"no {sym} 1-minute data in {', '.join(M1_SETS[period])}: {M1_HINT[period].format(sym=sym)}"
    if m.index[0] > A + pd.Timedelta(days=31) or m.index[-1] < B - pd.Timedelta(days=10):
        return None, (f"{sym} 1-minute data covers {m.index[0].date()} → {m.index[-1].date()}, not the period "
                      f"{A.date()} → {B.date()}: {M1_HINT[period].format(sym=sym)}")
    return m, None


def run(period: str, root: Path = Path("data/export"), droot: Path = D_EXPORT, out: Path | None = None,
        only: tuple = ("s1", "s2", "s3")) -> dict:
    out = out or OUT / f"gem_contest_{period}"
    if (out / "summary.json").exists():
        raise SystemExit(f"registered: {out} already holds a result; judged once")
    if period == "vault":
        p = OUT / "gem_contest_seen" / "summary.json"
        seen = json.loads(p.read_text()) if p.exists() else {}
        only = tuple(s for s in only if (seen.get(s) or {}).get("pass"))
        if not only:
            raise SystemExit("registered: 2016–2020 runs only for a strategy that passed seen (none did)")
    a, b, split = PERIODS[period]
    A, B = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
    # every needed input first, so the registered run is complete or doesn't start
    need, problems, m1 = set(), [], {}
    if "s1" in only:
        need.add("NDQ")
    if "s3" in only:
        need |= {"NDQ", "US2000"}
    for sym in sorted(need):
        m1[sym], err = _m1(period, sym, A, B, root)
        if err:
            problems.append(err)
    daily = {}
    if "s2" in only:
        for sym in S2_SYMS:
            d = load_daily(sym, droot)
            if d is None or d.index[0] > A - pd.Timedelta(days=100) or d.index[-1] < B + pd.Timedelta(days=55):
                problems.append(f"{sym} daily: " + ("missing" if d is None else f"{d.index[0].date()} → {d.index[-1].date()}")
                                + f" (needs 100 days before {a} and 55 after {b})")
            else:
                daily[sym] = d
        if len(daily) < len(S2_SYMS):
            problems.append(D_HINT)
    if problems:
        raise SystemExit("data missing, nothing was run:\n  " + "\n  ".join(dict.fromkeys(problems)))
    M = {s: Minutes(df) for s, df in m1.items()}
    cover = {f"{s} 1-minute": {"first": str(df.index[0].date()), "last": str(df.index[-1].date())} for s, df in m1.items()}
    keep = lambda x: x[(x.entry_time >= A) & (x.entry_time < B)].reset_index(drop=True) if len(x) else x  # noqa: E731
    res, frames = {}, []
    if "s1" in only:
        r = s1_run(M["NDQ"])
        T, W = r["T"], r["twin"]
        if len(T):
            inside = (T.entry_time >= A) & (T.entry_time < B)
            T, W = T[inside].reset_index(drop=True), W[inside].reset_index(drop=True)
        C1 = T[["entry_time"]].assign(R=(T.R + W.R) / 2) if len(T) else r["C1"]
        res["s1"] = judge(T, {"control 1 (random side, same entries)": C1,
                              "control 2 (long every day at 10:00)": keep(r["C2"])}, split)
        res["s1"]["info"] = info(T) | {"shuffle_p": shuffle_p(T, W), "days_warm": r["days"]}
        frames.append(T.assign(strategy="s1"))
        cover["NDQ 1-minute"]["sessions"] = r["days"]
    if "s3" in only:
        r = s3_run(M["US2000"], M["NDQ"])
        T = keep(r["T"])
        res["s3"] = judge(T, {"control 1 (short every day)": keep(r["C1"]),
                              "control 2 (inverse filter)": keep(r["C2"])}, split)
        res["s3"]["info"] = info(T) | {"days_checked": r["days"],
                                       "stop_share": float((T.why == "stop").mean()) if len(T) else None}
        frames.append(T.assign(strategy="s3"))
    if "s2" in only:
        r = s2_run(daily, A, B)
        T = r["T"]
        res["s2"] = judge(T, {"control 1 (random dates and sides)": r["C1"],
                              "control 2 (long on the same dates)": r["C2"]}, split)
        lo20, hi20 = block_ci(T, block=20) if len(T) else (np.nan, np.nan)
        res["s2"]["info"] = info(T) | {"ci20": [lo20, hi20], "avg_2x2f": _mean(T, "R2x2f"), "avg_alt_fin": _mean(T, "Ralt"),
                                       "days_held": _mean(T, "days"), "per_market": r["per"]}
        frames.append(T.drop(columns=["bar"], errors="ignore").assign(strategy="s2"))
        cover |= {f"{s} daily": {"first": v["first"], "last": v["last"]} for s, v in r["per"].items()}
    out.mkdir(parents=True, exist_ok=True)
    frames = [f for f in frames if len(f)]
    if frames:
        pd.concat(frames, ignore_index=True).to_csv(out / "trades.csv.gz", index=False)
    (out / "summary.json").write_text(json.dumps(res | {"coverage": cover}, indent=1, default=str))
    (out / "report.md").write_text(report(period, a, b, split, res, cover))
    return res


# ── report ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _f(x, d: int = 3) -> str:
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"


def report(period: str, a: str, b: str, split: str, res: dict, cover: dict) -> str:
    end = (pd.Timestamp(b) - pd.Timedelta(days=1)).date()
    md = [f"# Gemini's contest strategies ({period}: entries {a} → {end})", "",
          "Registered Dec 15 2026 before any data (research/contest/gemini/PREREGISTRATION_2026-12-15.md); the entry "
          "word for word in research/contest/gemini/. Real OANDA bid/ask; R after the spread (and financing on S2's "
          "overnight holds, 5% a year). 2× costs = one more spread.", ""]
    if period == "vault":
        md += ["2016–2020, run once for a strategy that passed 2021–2026: it must be positive here.", ""]
    for key in ("s1", "s2", "s3"):
        r = res.get(key)
        if r is None:
            continue
        md += [f"## {NAMES[key]}", ""]
        if not r.get("n"):
            md += ["**No trades.**", ""]
            continue
        if period == "seen":
            v = "**PASS**" if r["pass"] else "**no** (" + ", ".join(k for k, ok in r["gates"].items() if not ok) + ")"
        else:
            v = "**positive → paper book**" if r["avg"] > 0 else "**not positive → closed**"
        md += [f"Verdict: {v}", "", "| | trades | win | avg R (95% range) | 2× spread | halves (split " + split + ") |",
               "|---|---|---|---|---|---|",
               f"| strategy | {r['n']} | {r['win']:.0%} | {_f(r['avg'])} ({_f(r['lo'])} to {_f(r['hi'])}) | "
               f"{_f(r['avg_2x'])} | {_f(r['halves'][0])} / {_f(r['halves'][1])} |"]
        for name, c in r["controls"].items():
            md.append(f"| {name} | {c['n']} | | {_f(c['avg'])} | | |")
        md += [""] + [f"- strategy − {name}: {_f(c['vs'])} (95% range {_f(c['vs_lo'])} to {_f(c['vs_hi'])})"
                      for name, c in r["controls"].items()]
        i = r.get("info", {})
        md += ["", "Information (never decides):", "",
               "- by year: " + ", ".join(f"{y} {_f(v[1])} ({v[0]})" for y, v in i.get("by_year", {}).items()),
               "- by side: " + ", ".join(f"{s} {_f(v[1])} ({v[0]})" for s, v in i.get("by_side", {}).items()),
               "- exits: " + ", ".join(f"{k} {v}" for k, v in i.get("exits", {}).items()),
               f"- stops one more spread worse: {_f(i.get('stop_slip'))}"]
        if key == "s1":
            md += [f"- 1,000 random-side shuffles at least as good: p = {i.get('shuffle_p', float('nan')):.3f}",
                   "- by entry half-hour: " + ", ".join(f"{k} {_f(v[1])} ({v[0]})" for k, v in i.get("by_checkpoint", {}).items())]
        if key == "s3":
            md += [f"- days with every check in place: {i.get('days_checked')}; stopped out: "
                   + (f"{i['stop_share']:.0%}" if i.get("stop_share") is not None else "—")]
        if key == "s2":
            md += [f"- 95% range with 20-day blocks: {_f(i['ci20'][0])} to {_f(i['ci20'][1])}"
                   + (" ← **passes with 5-day blocks but not 20: flagged before any paper book**"
                      if r.get("pass") and not i["ci20"][0] > 0 else ""),
                   f"- 2× spread and 2× financing: {_f(i.get('avg_2x2f'))}; financing by year and side (approximate): "
                   f"{_f(i.get('avg_alt_fin'))}; average days held {i.get('days_held', 0):.1f}",
                   "", "| market | trades | win | avg R | random dates and sides |", "|---|---|---|---|---|"]
            md += [f"| {s} | {p['n']} | " + (f"{p['win']:.0%} | {_f(p['avg'])}" if p["n"] else " | ") + f" | {_f(p['random_avg'])} |"
                   for s, p in i.get("per_market", {}).items()]
        md.append("")
    md += ["## Data", ""] + [f"- {s}: {c['first']} → {c['last']}" + (f", {c['sessions']} warm sessions" if c.get("sessions") else "")
                             for s, c in cover.items()]
    if period == "seen":
        passed = [k for k in ("s1", "s2", "s3") if (res.get(k) or {}).get("pass")]
        md += ["", (f"**Passed 2021–2026: {', '.join(passed)} → run once on 2016–2020: ./fx.sh gemcontest vault**" if passed
                    else "**Nothing passed → Gemini's three strategies are closed.**")]
    return "\n".join(md) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gemini's contest strategies (registered Dec 15 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS), default="seen")
    a = ap.parse_args(argv)
    run(a.period)
    print((OUT / f"gem_contest_{a.period}" / "report.md").read_text())


if __name__ == "__main__":
    main()
