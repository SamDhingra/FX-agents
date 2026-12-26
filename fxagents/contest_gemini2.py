"""Gemini's second set, registered before any data: strategies 1–3 on Dec 25 2026, strategy 4 and one change to 3 on Dec 26
(research/contest/gemini_round2/PREREGISTRATION_*.md; the entry itself: submission.md and addendum.md beside them).

  s1 WMR-FIX-REV     4 dollar pairs, 5m: fade the largest move into the 16:00 London fix, 16:05 → 18:00 London
  s2 LBMA-BOND-REV   gold, 1m: fade gold's move into the 15:00 London auction after the 10-year note's and the euro's
                     share is taken out, 15:05 London → 13:30 New York
  s3 XETRA-MOC-PAIR  DE30 against US30, 5m: fade the gap that opened into the Xetra close, 17:35 Berlin → the earlier of
                     21:50 Berlin and 15:50 New York; one trade = the average of the two legs
  s4 MACRO-YIELD-DRIFT  USDJPY, 5m: follow a joint jump of the 10-year note and USDJPY on a scheduled US release, 15 minutes
                     after it → 16:30 New York

Reimplemented from the spec; Gemini's reference code (read, never run) settles ambiguity. Fills on real OANDA bid/ask.

    python -m fxagents.contest_gemini2 --period seen|vault [--only s1 s2 s3 s4]        (./fx.sh gem2 [seen|vault] [s1 s2 s3 s4])
    → data/year_test/gem2_<strategy>_<period>/report.md   (judged once; the vault only for a strategy that passed seen)
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from . import us_releases
from .contest_gemini import DAY, FIN, MIN, NY, PERIODS, _f, _ts, info, judge, walk

LON, BER = "Europe/London", "Europe/Berlin"
EXPORT, OUT = Path("data/export"), Path("data/year_test")
SEED = 20261225
WARM = pd.Timedelta(days=75)
LOOK, MIN_LOOK = 20, 15
NAMES = {"s1": "S1 WMR-FIX-REV (fade the 16:00 London fix)", "s2": "S2 LBMA-BOND-REV (fade the 15:00 London gold auction)",
         "s3": "S3 XETRA-MOC-PAIR (DE30 against US30 after the Xetra close)",
         "s4": "S4 MACRO-YIELD-DRIFT (USDJPY after a US release the bond market confirms)"}
M5, M1 = "fx_m5", "gem2_m1"
M5_HINT = "./fx.sh export --name fx_m5 --gran M5 --from 2015-06-01 --until 2026-10-01 --symbols {}"
M1_HINT = "./fx.sh export --name gem2_m1 --gran M1 --from 2015-11-01 --until 2026-10-01 --symbols {}"
OWN_SETS = {"seen": ("holdout_m1", "dev_m1"), "vault": ("old_m1", "old_m1_idx")}      # gold and US30, already in hand

hm = lambda h, m: h * 60 + m                                                          # noqa: E731
# S1 (spec "Every parameter, fixed")
PAIRS = ("EURUSD", "GBPUSD", "AUDUSD", "USDCAD")
USD_SIGN = {"EURUSD": -1, "GBPUSD": -1, "AUDUSD": -1, "USDCAD": 1}
S1 = dict(start=hm(14, 30), late=hm(15, 30), entry=hm(16, 5), exit=hm(18, 0), bars=19, z=1.10, late_share=0.35, breadth=2,
          breadth_z=0.50, vol=0.40, spread=1.50, spread_abs=0.00035, stop=1.50, floor=0.0025, cap=0.0080, digits=5)
# S2 (exit in New York)
S2 = dict(start=hm(13, 45), late=hm(14, 35), entry=hm(15, 5), exit=hm(13, 30), bars=72, beta_bond=0.50, beta_eur=0.50, z=1.15,
          z_xau=0.85, bond_max=2.50, late_share=0.30, vol=0.40, vol_bond=0.35, spread=1.50, spread_abs=0.00040, stop=1.40,
          floor=0.0040, cap=0.0120, digits=2)
# S3
S3 = dict(start=hm(15, 30), late=hm(17, 0), entry=hm(17, 35), exit=hm(21, 50), exit_ny=hm(15, 50), bars=25, z=1.25, late_share=0.30,
          fx_max=2.00, vol=0.40, spread=1.50, spread_abs=0.00025, stop=2.00, floor=0.0060, cap=0.0180, digits=2)
# S4 (minutes from the release)
S4 = dict(slots=(hm(8, 30), hm(10, 0), hm(14, 0)), pre=-5, entry=15, exit=hm(16, 30), bars=4, mad=1.4826, z_bond=1.50, z=1.10, hold=0.65,
          vol=0.50, spread=1.60, spread_abs=0.00022, stop=1.10, floor=0.0030, cap=0.0090, digits=3, no_bond=0.75)


# ── candles ──────────────────────────────────────────────────────────────────────────────────────────────────────
class Bars:
    """Bid/ask candles as arrays, keyed by UTC open time in ns."""

    def __init__(self, df: pd.DataFrame, minutes: int):
        self.step = minutes * MIN
        self.t = pd.DatetimeIndex(df.index).tz_convert("UTC").as_unit("ns").asi8
        for c in ("bid_o", "bid_h", "bid_l", "bid_c", "ask_o", "ask_h", "ask_l", "ask_c"):
            setattr(self, c.replace("bid_", "b").replace("ask_", "a"), df[c].to_numpy(float))
        self.mo, self.mh = (self.bo + self.ao) / 2, (self.bh + self.ah) / 2
        self.ml, self.mc = (self.bl + self.al) / 2, (self.bc + self.ac) / 2
        self.v, self.n = df["volume"].to_numpy(float), len(df)

    def ge(self, ts: int) -> int:
        return int(np.searchsorted(self.t, ts, "left"))

    def at(self, ts: int) -> int:
        i = self.ge(ts)
        return i if i < self.n and self.t[i] == ts else -1


class Clock:
    """UTC ns of a local clock time on a weekday (daylight saving per day)."""

    def __init__(self, first, last):
        self.days = pd.bdate_range(first, last)
        self.base = {tz: self._base(tz) for tz in (LON, BER, NY)}

    def _base(self, tz):
        noon = self.days + pd.Timedelta(hours=12)                          # the offset that holds during trading hours
        utc = noon.tz_localize(tz).tz_convert("UTC").tz_localize(None) - pd.Timedelta(hours=12)
        return utc.as_unit("ns").asi8

    def __call__(self, i: int, tz: str, minute: int) -> int:
        return int(self.base[tz][i]) + minute * MIN


def group5(m1: pd.DataFrame) -> pd.DataFrame:
    """1-minute candles → 5-minute, stamped at the open; a 5-minute bar exists when any of its minutes does."""
    how = {f"{s}_{k}": f for s in ("bid", "ask") for k, f in (("o", "first"), ("h", "max"), ("l", "min"), ("c", "last"))}
    return m1.groupby(m1.index.floor("5min")).agg(how | {"volume": "sum"})


# ── trades ───────────────────────────────────────────────────────────────────────────────────────────────────────
def nights(a: int, b: int) -> int:
    """17:00 New York passes held through, from entry a to exit b."""
    la, lb = (_ts(x).tz_convert(NY).tz_localize(None) - pd.Timedelta(hours=17) for x in (a, b))
    return int((lb.normalize() - la.normalize()).days)


def trade(B: Bars, k: int, side: int, dist: float, exit_ts: int, digits: int) -> dict | None:
    """Enter at bar k's open. The stop hangs from the last close before it, on the side the entry pays."""
    ref = float(B.ac[k - 1] if side > 0 else B.bc[k - 1])
    stop = round(ref * (1 - side * dist), digits)
    entry = float(B.ao[k] if side > 0 else B.bo[k])
    risk = side * (entry - stop)
    if risk <= 0:
        return None
    w = walk(B, k, side, stop, exit_ts)
    if w is None:
        return None
    x, fill, why, _ = w
    n = nights(int(B.t[k]), int(B.t[x]))
    sp_in = B.ao[k] - B.bo[k]
    # an opening fill pays that bar's opening spread; a stop inside the bar the one at its close
    sp_out = B.ao[x] - B.bo[x] if why == "time" else B.ac[x] - B.bc[x]
    R = (side * (fill - entry) - FIN * n / 365 * entry) / risk
    mid = side * ((fill + side * sp_out / 2) - (entry - side * sp_in / 2)) / entry * 1e4
    return {"entry_time": _ts(B.t[k]), "side": "long" if side > 0 else "short", "entry": entry, "stop": stop,
            "exit_time": _ts(B.t[x]), "exit": float(fill), "why": why, "risk": risk, "nights": n, "R": R,
            "R2x": R - (sp_in + sp_out) / 2 / risk, "Rslip": R - (sp_out / risk if why == "stop" else 0.0),
            "bps_mid": mid, "spread_bps": (sp_in + sp_out) / 2 / entry * 1e4, "risk_bps": risk / entry * 1e4}


def both_sides(B, k, side, dist, exit_ts, digits):
    """The trade and its other side (same entry bar, same stop distance), or None when either can't be placed."""
    a, b = trade(B, k, side, dist, exit_ts, digits), trade(B, k, -side, dist, exit_ts, digits)
    return (a, b) if a and b else None


def look(t: pd.DataFrame, col: str, how: str) -> pd.Series:
    """The last 20 sessions before this one (at least 15): sample σ or median."""
    r = t[col].shift(1).rolling(LOOK, min_periods=MIN_LOOK)
    return r.std(ddof=1) if how == "std" else r.median()


def frame(rows) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=None if rows else ["entry_time", "R", "R2x", "Rslip", "why", "side"])


def sgn(x) -> int:
    return int(np.sign(x))


# ── S1 WMR-FIX-REV ───────────────────────────────────────────────────────────────────────────────────────────────
def s1_table(B: Bars, clock: Clock, shift: int = 0, p: dict = S1) -> pd.DataFrame:
    rows = []
    for i in range(len(clock.days)):
        a, e, x = (clock(i, LON, p[c] + shift) for c in ("start", "entry", "exit"))
        s, z = B.ge(a), B.ge(e)
        if z - s != p["bars"]:
            continue
        lt, c = B.at(clock(i, LON, p["late"] + shift)), B.mc[z - 1]
        y = B.ge(x)
        rows.append({"day": i, "k": B.at(e), "exit": x, "r": np.log(c / B.mo[s]), "r_late": np.log(c / B.mo[lt]),
                     "spr": (B.ac[z - 1] - B.bc[z - 1]) / c, "ticks": B.v[s:z].sum(),
                     "rng": (B.mh[z:y].max() - B.ml[z:y].min()) / c if y - z >= 10 else np.nan})
    t = pd.DataFrame(rows, columns=["day", "k", "exit", "r", "r_late", "spr", "ticks", "rng"]).set_index("day")
    t["z"] = t.r / look(t, "r", "std")
    for c in ("ticks", "spr", "rng"):
        t["med_" + c] = look(t, c, "med")
    return t


def s1_signals(B: dict, clock: Clock, shift: int = 0, p: dict = S1) -> tuple[list, Counter]:
    T = {s: s1_table(B[s], clock, shift, p) for s in PAIRS}
    days = sorted(set.intersection(*(set(T[s].index) for s in PAIRS)))
    out, why = [], Counter(sessions=len(days))
    for d in days:
        rows = {s: T[s].loc[d] for s in PAIRS}
        if any(np.isnan(r.z) or np.isnan(r.med_rng) for r in rows.values()):
            why["look-back not filled"] += 1
            continue
        usd = {s: USD_SIGN[s] * r.z for s, r in rows.items()}
        best = max(PAIRS, key=lambda s: abs(usd[s]))
        r = rows[best]
        if abs(usd[best]) < p["z"]:
            why["move too small"] += 1
        elif sum(sgn(u) == sgn(usd[best]) and abs(u) >= p["breadth_z"] for u in usd.values()) < p["breadth"]:
            why["other pairs disagree"] += 1
        elif sgn(r.r_late) != sgn(r.r) or abs(r.r_late) < p["late_share"] * abs(r.r):
            why["no push into the fix"] += 1
        elif r.ticks < p["vol"] * r.med_ticks:
            why["quiet market"] += 1
        elif r.spr > p["spread"] * r.med_spr or r.spr > p["spread_abs"]:
            why["spread too wide"] += 1
        elif r.k < 0:
            why["no entry bar"] += 1
        else:
            out.append({"sym": best, "k": int(r.k), "side": -sgn(r.r), "exit": int(r.exit),
                        "dist": float(np.clip(p["stop"] * r.med_rng, p["floor"], p["cap"]))})
    return out, why


def s1_run(B: dict, clock: Clock, A: int, Z: int) -> dict:
    def book(shift):
        sig, why = s1_signals(B, clock, shift)
        pairs = []
        for g in sig:
            if A <= B[g["sym"]].t[g["k"]] < Z:
                ab = both_sides(B[g["sym"]], g["k"], g["side"], g["dist"], g["exit"], S1["digits"])
                if ab is None:
                    why["entry beyond its stop, or data ended"] += 1
                else:
                    pairs.append((ab[0] | {"sym": g["sym"]}, ab[1]))
        return pairs, why
    main, why = book(0)
    T, W = frame([a for a, _ in main]), frame([b for _, b in main])
    return {"T": T, "twin": W, "funnel": why, "controls": {
        "control a (3 hours earlier)": frame([a for a, _ in book(-180)[0]]),
        "control b (2 hours later)": frame([a for a, _ in book(120)[0]]),
        "control c (random side, same entries)": mean_of(T, W)}}


def mean_of(T: pd.DataFrame, W: pd.DataFrame) -> pd.DataFrame:
    return T[["entry_time"]].assign(R=(T.R + W.R) / 2) if len(T) else frame([])


# ── S2 LBMA-BOND-REV ─────────────────────────────────────────────────────────────────────────────────────────────
def s2_table(X: Bars, N: Bars, E: Bars, clock: Clock, shift: int = 0, p: dict = S2) -> tuple[pd.DataFrame, Counter]:
    rows, why = [], Counter()
    for i in range(len(clock.days)):
        a, l_, e = (clock(i, LON, p[c] + shift) for c in ("start", "late", "entry"))
        x = clock(i, NY, p["exit"] + shift)
        w = [(B, B.ge(a), B.ge(e)) for B in (X, N, E)]
        if w[0][2] - w[0][1] < p["bars"]:
            continue
        why["gold sessions"] += 1
        if min(z - s for _, s, z in w) < p["bars"]:
            why["note or euro short of minutes"] += 1
            continue
        lt = X.at(l_)
        if lt < 0 or any(B.at(a) < 0 or B.at(e - B.step) < 0 for B, _, _ in w):
            why["a named minute is missing"] += 1
            continue
        rx, rb, re_ = (np.log(B.mc[z - 1] / B.mo[s]) for B, s, z in w)
        s, z = w[0][1:]
        c, y = X.mc[z - 1], X.ge(x)
        rows.append({"day": i, "k": X.at(e), "exit": x, "r": rx, "r_late": np.log(c / X.mo[lt]), "r_bond": rb, "r_eur": re_,
                     "spr": (X.ac[z - 1] - X.bc[z - 1]) / c, "ticks": X.v[s:z].sum(), "ticks_bond": N.v[w[1][1]:w[1][2]].sum(),
                     "rng": (X.mh[z:y].max() - X.ml[z:y].min()) / c if y - z >= 60 else np.nan})
    t = pd.DataFrame(rows, columns=["day", "k", "exit", "r", "r_late", "r_bond", "r_eur", "spr", "ticks", "ticks_bond",
                                    "rng"]).set_index("day")
    for c, o in (("r", "z"), ("r_bond", "z_bond"), ("r_eur", "z_eur")):
        t[o] = t[c] / look(t, c, "std")
    for c in ("ticks", "ticks_bond", "spr", "rng"):
        t["med_" + c] = look(t, c, "med")
    t["z_rest"] = t.z - p["beta_bond"] * t.z_bond - p["beta_eur"] * t.z_eur
    return t, why


def s2_signals(t: pd.DataFrame, why: Counter, p: dict = S2) -> tuple[list, list]:
    """(the strategy's signals, every day that passes all the filters except the ones on the adjusted move)."""
    out, common = [], []
    for r in t.itertuples():
        if any(np.isnan(v) for v in (r.z, r.z_bond, r.z_eur, r.med_rng)):
            why["look-back not filled"] += 1
            continue
        g = {"k": int(r.k), "exit": int(r.exit), "z": r.z, "side": -sgn(r.z),
             "dist": float(np.clip(p["stop"] * r.med_rng, p["floor"], p["cap"]))}
        late = sgn(r.r_late) == sgn(r.r) and abs(r.r_late) >= p["late_share"] * abs(r.r)
        quiet = r.ticks < p["vol"] * r.med_ticks or r.ticks_bond < p["vol_bond"] * r.med_ticks_bond
        wide = r.spr > p["spread"] * r.med_spr or r.spr > p["spread_abs"]
        rest = abs(r.z_rest) >= p["z"] and abs(r.z) >= p["z_xau"] and sgn(r.z_rest) == sgn(r.z)
        if abs(r.z_bond) <= p["bond_max"] and late and not quiet and not wide and r.k >= 0:
            common.append(g)
        for bad, name in ((not rest, "gold's own move too small"), (abs(r.z_bond) > p["bond_max"], "bond shock"),
                          (not late, "no push into the auction"), (quiet, "quiet market"), (wide, "spread too wide"),
                          (r.k < 0, "no entry bar")):
            if bad:
                why[name] += 1
                break
        else:
            out.append(g)
    return out, common


def s2_run(B: dict, clock: Clock, A: int, Z: int) -> dict:
    X = B["XAUUSD"]
    inside = lambda gs: [g for g in gs if A <= X.t[g["k"]] < Z]            # noqa: E731

    def book(gs, why):
        pairs = [both_sides(X, g["k"], g["side"], g["dist"], g["exit"], S2["digits"]) for g in inside(gs)]
        why["entry beyond its stop, or data ended"] += sum(q is None for q in pairs)
        return [q for q in pairs if q]
    t, why = s2_table(X, B["USB10Y"], B["EURUSD"], clock)
    sig, common = s2_signals(t, why)
    main = book(sig, why)
    raw = sorted(inside(common), key=lambda g: -abs(g["z"]))[:len(main)]
    t2, w2 = s2_table(X, B["USB10Y"], B["EURUSD"], clock, 120)
    later = book(s2_signals(t2, w2)[0], w2)
    T, W = frame([a for a, _ in main]), frame([b for _, b in main])
    ctl = lambda q: frame(sorted((a for a, _ in q), key=lambda r: r["entry_time"]))      # noqa: E731
    return {"T": T, "twin": W, "funnel": +why, "controls": {
        "control a (raw gold fade, same number of days)": ctl(book(raw, Counter())),
        "control b (2 hours later)": ctl(later)}}


# ── S3 XETRA-MOC-PAIR ────────────────────────────────────────────────────────────────────────────────────────────
def s3_table(D: Bars, U: Bars, E: Bars, clock: Clock, placebo: bool = False, p: dict = S3) -> pd.DataFrame:
    sh, rows = (-120 if placebo else 0), []
    for i in range(len(clock.days)):
        a, l_, e = (clock(i, BER, p[c] + sh) for c in ("start", "late", "entry"))
        x = clock(i, BER, hm(17, 30)) if placebo else min(clock(i, BER, p["exit"]), clock(i, NY, p["exit_ny"]))
        w = [(B, B.ge(a), B.ge(e)) for B in (D, U, E)]
        if any(z - s != p["bars"] for _, s, z in w):
            continue
        row = {"day": i, "exit": x, "k_de": D.at(e), "k_us": U.at(e), "r_fx": np.log(E.mc[w[2][2] - 1] / E.mo[w[2][1]])}
        for n, (B, s, z) in zip(("de", "us"), w):
            c, y = B.mc[z - 1], B.ge(x)
            row |= {f"r_{n}": np.log(c / B.mo[s]), f"late_{n}": np.log(c / B.mo[B.at(l_)]), f"ticks_{n}": B.v[s:z].sum(),
                    f"spr_{n}": (B.ac[z - 1] - B.bc[z - 1]) / c,
                    f"rng_{n}": (B.mh[z:y].max() - B.ml[z:y].min()) / c if y - z >= 20 else np.nan}
        rows.append(row)
    cols = ["day", "exit", "k_de", "k_us", "r_fx"] + [f"{c}_{n}" for n in ("de", "us") for c in ("r", "late", "ticks", "spr", "rng")]
    t = pd.DataFrame(rows, columns=cols).set_index("day")
    for c in ("r_de", "r_us", "r_fx"):
        t["sd_" + c[2:]] = look(t, c, "std")
    for c in ("ticks_de", "ticks_us", "spr_de", "spr_us", "rng_de", "rng_us"):
        t["med_" + c] = look(t, c, "med")
    rho = t.r_de.shift(1).rolling(LOOK, min_periods=MIN_LOOK).corr(t.r_us.shift(1))
    own = np.sqrt(2 * (1 - rho).clip(0.05, 1.95))                         # the gap's expected σ (amendment, Dec 26 2026)
    t["gap"] = (t.r_de / t.sd_de - t.r_us / t.sd_us) / own
    t["gap_late"] = (t.late_de / t.sd_de - t.late_us / t.sd_us) / own
    t["z_fx"] = t.r_fx / t.sd_fx
    return t


def s3_signals(t: pd.DataFrame, p: dict = S3) -> tuple[list, Counter]:
    out, why = [], Counter(sessions=len(t))
    for r in t.itertuples():
        if any(np.isnan(v) for v in (r.gap, r.z_fx, r.med_rng_de, r.med_rng_us)):
            why["look-back not filled"] += 1
        elif abs(r.gap) < p["z"]:
            why["gap too small"] += 1
        elif sgn(r.gap_late) != sgn(r.gap) or abs(r.gap_late) < p["late_share"] * abs(r.gap):
            why["no push into the close"] += 1
        elif abs(r.z_fx) > p["fx_max"]:
            why["euro shock"] += 1
        elif r.ticks_de < p["vol"] * r.med_ticks_de or r.ticks_us < p["vol"] * r.med_ticks_us:
            why["quiet market"] += 1
        elif any(s > p["spread"] * m or s > p["spread_abs"] for s, m in ((r.spr_de, r.med_spr_de), (r.spr_us, r.med_spr_us))):
            why["spread too wide"] += 1
        elif r.k_de < 0 or r.k_us < 0:
            why["no entry bar"] += 1
        else:
            d = [float(np.clip(p["stop"] * m, p["floor"], p["cap"])) for m in (r.med_rng_de, r.med_rng_us)]
            out.append({"k": (int(r.k_de), int(r.k_us)), "side": -sgn(r.gap), "exit": int(r.exit), "dist": d})
    return out, why


def pair_of(de: dict, us: dict) -> dict:
    """One trade a day: the average of the two legs."""
    avg = {c: (de[c] + us[c]) / 2 for c in ("R", "R2x", "Rslip", "spread_bps", "risk_bps", "bps_mid")}
    n = (de["why"] == "stop") + (us["why"] == "stop")
    return avg | {"entry_time": de["entry_time"], "exit_time": max(de["exit_time"], us["exit_time"]),
                  "side": f"{de['side']} DE30, {us['side']} US30", "why": ("time", "one leg stopped", "both legs stopped")[n],
                  "R_de": de["R"], "R_us": us["R"], "nights": max(de["nights"], us["nights"])}


def s3_run(B: dict, clock: Clock, A: int, Z: int) -> dict:
    D, U = B["DE30"], B["US30"]

    def book(placebo):
        sig, why = s3_signals(s3_table(D, U, B["EURUSD"], clock, placebo))
        out = []
        for g in sig:
            if not A <= D.t[g["k"][0]] < Z:
                continue
            legs = [both_sides(b, k, s, d, g["exit"], S3["digits"])
                    for b, k, s, d in zip((D, U), g["k"], (g["side"], -g["side"]), g["dist"])]
            if None in legs:
                why["entry beyond its stop, or data ended"] += 1
                continue
            out.append((pair_of(legs[0][0], legs[1][0]), pair_of(legs[0][1], legs[1][1])))
        return out, why
    main, why = book(False)
    T, W = frame([a for a, _ in main]), frame([b for _, b in main])
    return {"T": T, "twin": W, "funnel": why, "controls": {
        "control a (2 hours earlier)": frame([a for a, _ in book(True)[0]]),
        "control b (random legs, same entries)": mean_of(T, W)}}


# ── S4 MACRO-YIELD-DRIFT ─────────────────────────────────────────────────────────────────────────────────────────
def held(B: Bars, s: int, z: int) -> tuple[float, float]:
    """(log move over bars s … z−1, how much of its furthest point in that direction is left at the end)."""
    o, c = B.mo[s], B.mc[z - 1]
    r = float(np.log(c / o))
    far = B.mh[s:z].max() - o if r > 0 else o - B.ml[s:z].min()
    return r, float(abs(c - o) / far) if far > 0 else 0.0


def s4_table(J: Bars, N: Bars, clock: Clock, slot: int, p: dict = S4) -> pd.DataFrame:
    rows = []
    for i in range(len(clock.days)):
        a, e = clock(i, NY, slot + p["pre"]), clock(i, NY, slot + p["entry"])
        (js, jz), (ns, nz) = ((B.ge(a), B.ge(e)) for B in (J, N))
        if jz - js != p["bars"] or nz - ns != p["bars"]:
            continue
        (r, h), (rb, hb), c = held(J, js, jz), held(N, ns, nz), J.mc[jz - 1]
        rows.append({"day": i, "k": J.at(e), "exit": clock(i, NY, p["exit"]), "r": r, "h": h, "r_bond": rb, "h_bond": hb,
                     "spr": (J.ac[jz - 1] - J.bc[jz - 1]) / c, "ticks": J.v[js:jz].sum(), "ticks_bond": N.v[ns:nz].sum()})
    t = pd.DataFrame(rows, columns=["day", "k", "exit", "r", "h", "r_bond", "h_bond", "spr", "ticks", "ticks_bond"]).set_index("day")
    mad = lambda x: np.nanmedian(np.abs(x - np.nanmedian(x)))        # noqa: E731 (from 15 sessions on, as written)
    for c, o in (("r", "z"), ("r_bond", "z_bond")):
        u = t[c].shift(1).rolling(LOOK, min_periods=MIN_LOOK).apply(mad, raw=True) * p["mad"]
        t[o] = t[c] / u.where(u > 0)
    for c in ("ticks", "ticks_bond", "spr"):
        t["med_" + c] = look(t, c, "med")
    return t


def s4_signals(T: dict, clock: Clock, cal: dict, scheduled: bool = True, bond: bool = True, p: dict = S4) -> tuple[list, Counter]:
    """scheduled=False: control b, the slots with nothing on the calendar. bond=False: control a, the note stayed quiet."""
    out, why = [], Counter()
    for i, d in enumerate(str(x.date()) for x in clock.days):
        if not us_releases.FIRST <= d <= us_releases.LAST:
            continue
        for slot in p["slots"]:
            if ((d, slot) in cal) != scheduled:
                continue
            why["slots"] += 1
            if i not in T[slot].index:
                why["candles missing"] += 1
                continue
            r = T[slot].loc[i]
            if r.k < 0:
                why["no entry bar"] += 1
            elif np.isnan(r.z) or np.isnan(r.z_bond):
                why["look-back not filled"] += 1
            elif abs(r.z) < p["z"] or (abs(r.z_bond) < p["z_bond"] if bond else abs(r.z_bond) > p["no_bond"]):
                why["jump too small" if bond else "not a USDJPY-only jump"] += 1
            elif bond and sgn(r.z) != -sgn(r.z_bond):
                why["bond disagrees"] += 1
            elif r.h < p["hold"] or (bond and r.h_bond < p["hold"]):
                why["gave the move back"] += 1
            elif r.ticks < p["vol"] * r.med_ticks or r.ticks_bond < p["vol"] * r.med_ticks_bond:
                why["quiet market"] += 1
            elif r.spr > p["spread"] * r.med_spr or r.spr > p["spread_abs"]:
                why["spread too wide"] += 1
            else:
                out.append({"k": int(r.k), "exit": int(r.exit), "side": sgn(r.r), "slot": slot, "day": d,
                            "dist": float(np.clip(p["stop"] * abs(r.r), p["floor"], p["cap"]))})
                break                                                               # one trade a day
    return out, why


def s4_run(B: dict, clock: Clock, A: int, Z: int) -> dict:
    J, cal = B["USDJPY"], us_releases.slots()
    T = {slot: s4_table(J, B["USB10Y"], clock, slot) for slot in S4["slots"]}

    def book(**kw):
        sig, why = s4_signals(T, clock, cal, **kw)
        pairs = []
        for g in sig:
            if A <= J.t[g["k"]] < Z:
                ab = both_sides(J, g["k"], g["side"], g["dist"], g["exit"], S4["digits"])
                if ab is None:
                    why["entry beyond its stop, or data ended"] += 1
                else:
                    tag = {"slot": f"{g['slot'] // 60:02d}:{g['slot'] % 60:02d}", "release": "; ".join(cal.get((g["day"], g["slot"]), []))}
                    pairs.append((ab[0] | tag, ab[1]))
        return pairs, why
    main, why = book()
    return {"T": frame([a for a, _ in main]), "twin": frame([b for _, b in main]), "funnel": why, "controls": {
        "control a (USDJPY jumped, the bond didn't)": frame([a for a, _ in book(bond=False)[0]]),
        "control b (no scheduled release)": frame([a for a, _ in book(scheduled=False)[0]])}}


RUN = {"s1": s1_run, "s2": s2_run, "s3": s3_run, "s4": s4_run}


# ── data ─────────────────────────────────────────────────────────────────────────────────────────────────────────
OANDA = {"EURUSD": "EUR_USD", "GBPUSD": "GBP_USD", "AUDUSD": "AUD_USD", "USDCAD": "USD_CAD", "DE30": "DE30_EUR",
         "USB10Y": "USB10Y_USD", "USDJPY": "USD_JPY", "US30": "US30", "XAUUSD": "XAUUSD"}
# strategy → symbol → (where it lives, bar minutes)
NEED = {"s1": {s: ("m5", 5) for s in PAIRS}, "s2": {"XAUUSD": ("own", 1), "USB10Y": ("m1", 1), "EURUSD": ("m1", 1)},
        "s3": {"DE30": ("m5", 5), "US30": ("own", 5), "EURUSD": ("m5", 5)}, "s4": {"USDJPY": ("m5", 5), "USB10Y": ("m5", 5)}}


def read(path: Path, lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DataFrame:
    """Only the rows of the stage asked for: a seen run never looks at the vault years, and the other way round."""
    a, b = (t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in (lo, hi))
    parts = [c[(c.time >= a) & (c.time < b)] for c in pd.read_csv(path, chunksize=500_000)]
    d = pd.concat(parts) if parts else pd.DataFrame(columns=["time"])
    d.index = pd.to_datetime(d.pop("time"), utc=True)
    return d


def load(sym: str, src: str, period: str, A: pd.Timestamp, B: pd.Timestamp, root: Path):
    """(candles, None) or (None, what to do about it)."""
    sets, g = {"own": (OWN_SETS[period], "M1"), "m5": ((M5,), "M5"), "m1": ((M1,), "M1")}[src]
    files = [f for s in sets for f in [next((q for q in (root / s / f"{n}_{g}.csv.gz" for n in dict.fromkeys((sym, OANDA[sym])))
                                             if q.exists()), None)] if f]
    hint = {"m5": M5_HINT, "m1": M1_HINT}.get(src, "it should be in " + " or ".join(sets) + " ({})").format(OANDA[sym])
    if not files:
        return None, f"{sym} missing: {hint}"
    d = pd.concat([read(f, A - WARM, B) for f in files]).sort_index()
    d = d[~d.index.duplicated()]
    if not len(d):
        return None, f"{sym} has no candles in {A.date()} → {B.date()}: {hint}"
    if d.index[0] > A + pd.Timedelta(days=31) or d.index[-1] < B - pd.Timedelta(days=10):
        return None, (f"{sym} covers {d.index[0].date()} → {d.index[-1].date()}, not {A.date()} → {B.date()}: {hint}")
    return d, None


# ── the run ──────────────────────────────────────────────────────────────────────────────────────────────────────
def random_side_p(T: pd.DataFrame, W: pd.DataFrame, n: int = 1000) -> float:
    if not len(T):
        return float("nan")
    coin = np.random.default_rng(SEED).random((n, len(T))) < 0.5
    return float((np.where(coin, T.R.to_numpy(), W.R.to_numpy()).mean(1) >= T.R.mean()).mean())


def score(s: str, r: dict, split: str) -> dict:
    T, W = r["T"], r["twin"]
    res = judge(T, r["controls"], split)
    i = info(T) | {"funnel": dict(r["funnel"]), "random_p": random_side_p(T, W), "random_avg": float(mean_of(T, W).R.mean())
                   if len(T) else None}
    if len(T):
        i |= {"bps_mid": float(T.bps_mid.mean()), "spread_bps": float(T.spread_bps.median()), "risk_bps": float(T.risk_bps.median()),
              "overnight": int((T.nights > 0).sum())}
        if "sym" in T:
            i["by_pair"] = {k: [int(len(g)), float(g.R.mean())] for k, g in T.groupby("sym")}
        if "slot" in T:
            i["by_slot"] = {k: [int(len(g)), float(g.R.mean())] for k, g in T.groupby("slot")}
            by = T[["R"]].assign(release=T.release.str.split("; ")).explode("release")
            i["by_release"] = {k: [int(len(g)), float(g.R.mean())] for k, g in by.groupby("release")}
        if "R_de" in T:
            i["legs"] = {"DE30": float(T.R_de.mean()), "US30": float(T.R_us.mean())}
    return res | {"info": i}


def run(period: str, only=("s1", "s2", "s3", "s4"), root: Path = EXPORT, out: Path = OUT) -> dict:
    a, b, split = PERIODS[period]
    A, B = pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
    done, cache = {}, {}
    for s in only:
        d = out / f"gem2_{s}_{period}"
        if (d / "summary.json").exists():
            print(f"{s}: already judged, see {d}/report.md", flush=True)
            continue
        if period == "vault":
            p = out / f"gem2_{s}_seen" / "summary.json"
            if not (p.exists() and json.loads(p.read_text()).get("pass")):
                print(f"{s}: 2016–2020 stays closed (it hasn't passed 2021–2026)", flush=True)
                continue
            if s == "s4" and a < us_releases.FIRST:
                print("s4: 2016–2020 needs its release calendar committed first (registered Dec 26 2026)", flush=True)
                continue
        bars, cover, bad = {}, {}, []
        for sym, (src, step) in NEED[s].items():
            if (sym, src) not in cache:
                cache[(sym, src)] = load(sym, src, period, A, B, root)
            df, err = cache[(sym, src)]
            if err:
                bad.append(err)
                continue
            cover[sym] = {"first": str(df.index[0].date()), "last": str(df.index[-1].date()), "candles": int(len(df))}
            bars[sym] = Bars(group5(df) if src == "own" and step == 5 else df, step)
        if bad:
            print(f"{s}: not run, data missing:\n  " + "\n  ".join(bad), flush=True)
            continue
        print(f"{s}: running {NAMES[s]} …", flush=True)
        res = score(s, RUN[s](bars, Clock((A - WARM).date(), B.date()), A.as_unit("ns").value, B.as_unit("ns").value) | {}, split)
        d.mkdir(parents=True, exist_ok=True)
        (d / "report.md").write_text(report(s, period, res, cover))
        (d / "summary.json").write_text(json.dumps(res | {"coverage": cover}, indent=1, default=str))
        done[s] = res
    return done


def report(s: str, period: str, r: dict, cover: dict) -> str:
    a, b, split = PERIODS[period]
    i, md = r["info"], [f"# {NAMES[s]}, {period}: entries {a} → {(pd.Timestamp(b) - pd.Timedelta(days=1)).date()}", "",
                        "Registered before any data (research/contest/gemini_round2/PREREGISTRATION_"
                        + ("S4_2026-12-26.md). " if s == "s4" else "2026-12-25.md" + (", amended Dec 26). " if s == "s3" else "). "))
                        +
                        "Real OANDA bid/ask; R after the spread."
                        + (" One trade = the average of the two legs." if s == "s3" else ""), ""]
    funnel = ["", "Where the days went: " + ", ".join(f"{k} {v}" for k, v in i["funnel"].items() if v) + f", traded {r['n']}"]
    data = ["", "## Data", ""] + [f"- {k}: {c['first']} → {c['last']}, {c['candles']:,} candles" for k, c in cover.items()]
    if not r["n"]:
        return "\n".join(md + ["Verdict: **no** (no trades)"] + funnel + data) + "\n"
    if period == "seen":
        v = ("**PASS → run once on 2016–2020: ./fx.sh gem2 vault " + s + "**" if r["pass"]
             else "**no → closed** (failed: " + ", ".join(k for k, ok in r["gates"].items() if not ok) + ")")
    else:
        v = "**positive → paper book**" if r["avg"] > 0 else "**not positive → closed**"
    md += [f"Verdict: {v}", "", f"| | trades | win | avg R (95% range) | 2× spread | halves (split {split}) |", "|---|---|---|---|---|---|",
           f"| strategy | {r['n']} | {r['win']:.0%} | {_f(r['avg'])} ({_f(r['lo'])} to {_f(r['hi'])}) | {_f(r['avg_2x'])} | "
           f"{_f(r['halves'][0])} / {_f(r['halves'][1])} |"]
    md += [f"| {n} | {c['n']} | | {_f(c['avg'])} | | |" for n, c in r["controls"].items()] + [""]
    md += [f"- strategy − {n}: {_f(c['vs'])} (95% range {_f(c['vs_lo'])} to {_f(c['vs_hi'])})" for n, c in r["controls"].items()]
    rows = lambda q: ", ".join(f"{k} {_f(v[1])} ({v[0]})" for k, v in q.items())      # noqa: E731
    md += ["", "Information (never decides):", "",
           f"- edge before costs {i['bps_mid']:+.1f} bps a trade{' (average leg)' if s == 's3' else ''}, median spread "
           f"{i['spread_bps']:.1f} bps, median 1R {i['risk_bps']:.0f} bps",
           "- by year: " + rows(i["by_year"]), "- by side: " + rows(i["by_side"])]
    if "by_pair" in i:
        md.append("- by pair: " + rows(i["by_pair"]))
    if "by_slot" in i:
        md += ["- by slot (New York): " + rows(i["by_slot"]), "- by release: " + rows(i["by_release"])]
    if "legs" in i:
        md.append("- by leg: " + ", ".join(f"{k} {_f(v)}" for k, v in i["legs"].items()))
    md += ["- exits: " + ", ".join(f"{k} {v}" for k, v in i["exits"].items())
           + (f"; carried past 17:00 New York by missing bars: {i['overnight']}" if i["overnight"] else ""),
           f"- stops one more spread worse: {_f(i['stop_slip'])}",
           f"- random side on the same entries: {_f(i['random_avg'])}; 1,000 draws at least as good: p = {i['random_p']:.3f}"]
    return "\n".join(md + funnel + data) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Gemini's second set (registered Dec 25 and 26 2026)")
    ap.add_argument("--period", choices=tuple(PERIODS), default="seen")
    ap.add_argument("--only", nargs="*", choices=tuple(RUN), default=[])
    a = ap.parse_args(argv)
    done = run(a.period, tuple(a.only) or tuple(RUN), EXPORT, OUT)
    for s in done:
        print("\n" + (OUT / f"gem2_{s}_{a.period}" / "report.md").read_text())


if __name__ == "__main__":
    main()
