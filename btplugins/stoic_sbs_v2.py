"""stoic_sbs_v2 — Stoic Trader Swing Breakout Sequence, rewritten to the stated definition (registered Dec 17 2026,
research/stoic_sbs_v2/PREREGISTRATION_2026-12-17.md, before any run).

Why a rewrite (GPT audit of Dec 17 2026, checked against the code): the bot's stoic_sbs only sees a setup while its five
pivots are the LATEST five, so the first bounce's own swing replaces them (median life 5 candles); half of its "second
taps" are the p4 low itself, before p4 is even confirmed; and its trigger is the high made after the second tap, not the
bounce high between the two bottoms. On 2021–2026 it lost −0.07R a trade (trade atlas, 5,982 trades).

The sequence (long; shorts mirror), 15-minute mid candles, 2-left / 2-right swings known 2 candles after the swing:
    p0 low (origin) → p1 high (breakout) → p2 higher low (first tap) → p3 higher high (the quick push)
    → p4 low below p2 but above p0 (the first tap's liquidity is taken)
  ARMED at the close of the 15-minute candle that confirms p4, with p0…p4 frozen; later swings don't move it.
  Then on 3-minute candles (Stoic: "entry on the lower-timeframe break after the double bottom"):
  1. Bounce: a 3m high reaches p4 + 0.5 ATR(15m).
  2. Second tap: after the bounce, a 3m low comes back within 0.35 ATR(15m) of p4 (double bottom); a lower 3m low
     inside that band moves the tap.
  3. Entry: the first 3m close above the last 3m swing high made before the second-tap low (the lower-timeframe
     break; never above the bounce high) → market at the next minute.
  Stop: the second-tap low − 0.1 ATR(15m) (then the bot's live rules: at least 0.5 ATR of the entry candles,
  at most 10% of price). Target: p3, full exit; skipped if p3 is less than 1R away at the decision.
  Dropped (one entry per setup; a newer arming replaces it): 24 setup candles (6 hours) after arming, a close below
  p0, a low more than 0.35 ATR below p4, or a high reaching p3 before the entry.
Live rules as the bot's setups: entry windows 02:00–05:00, 08:30–11:30, 13:30–15:30, 20:00–23:59 NY, never against
the 1H/4H/daily bias (side × score ≥ 0.25), no fills ±15 min around FOMC/CPI/NFP/PPI, out after 4 hours or at 15:50.

Control it must beat (besides the exact coin flip): `definition="old"` = the bot's current stoic_sbs detector with the
same filters, stop rules, target (its p3) and exits.
"""
import numpy as np
import pandas as pd

from fxagents.bt import Exits, Signal, Strategy, ind

LIVE_WINDOWS = [(120, 300), (510, 690), (810, 930), (1200, 1440)]


def _pivots(H: np.ndarray, L: np.ndarray, k: int) -> list[tuple]:
    """(known_at, idx, kind, price) for strict-left / weak-right fractals, in the order they become known."""
    out = []
    for p in range(k, len(H) - k):
        if H[p] > H[p - k:p].max() and H[p] >= H[p + 1:p + k + 1].max():
            out.append((p + k, p, "H", float(H[p])))
        if L[p] < L[p - k:p].min() and L[p] <= L[p + 1:p + k + 1].min():
            out.append((p + k, p, "L", float(L[p])))
    out.sort()
    return out


def arms_long(H: np.ndarray, L: np.ndarray, P) -> list[tuple]:
    """Setup-timeframe sequences in one (possibly mirrored) view → [(candle where p4 is confirmed, levels)]."""
    piv = _pivots(H, L, P["swing"])
    zz: list[list] = []                                 # alternating swings: [idx, kind, price]
    out, last_p4 = [], None
    for kn, idx, kind, px in piv:
        if zz and zz[-1][1] == kind:                    # same kind twice → keep the more extreme
            if not ((kind == "H" and px > zz[-1][2]) or (kind == "L" and px < zz[-1][2])):
                continue
            zz[-1] = [idx, kind, px]
        else:
            zz.append([idx, kind, px])
        if kind != "L" or len(zz) < 5:
            continue
        seq = zz[-5:]
        if [q[1] for q in seq] != ["L", "H", "L", "H", "L"]:
            continue
        p0, p1, p2, p3, p4 = (q[2] for q in seq)
        if p2 > p0 and p3 > p1 and p0 < p4 < p2 and seq[4][0] != last_p4:
            last_p4 = seq[4][0]
            out.append((kn, {"p0": p0, "p1": p1, "p2": p2, "p3": p3, "p4": p4}))
    return out


def sbs_long(arms, end_s, A_s, b3, P) -> list[tuple]:
    """After each arming (setup-timeframe candle close), walk the 3-minute candles: bounce, second tap, then the
    lower-timeframe break. One entry per setup; a newer arming replaces an older one. → [(3m index, stop, target, levels)]."""
    O, H, L, C, st3 = b3
    hk = [(i + P["swing"], i) for i in range(P["swing"], len(H) - P["swing"])           # 3m swing highs (known, idx)
          if H[i] > H[i - P["swing"]:i].max() and H[i] >= H[i + 1:i + P["swing"] + 1].max()]
    hk_known = np.array([k for k, _ in hk], int)
    hk_idx = np.array([i for _, i in hk], int)
    out = []
    for n, (k15, lv) in enumerate(arms):
        a = A_s[k15]
        if not np.isfinite(a) or a <= 0:
            continue
        t_arm = end_s[k15]
        t_next = end_s[arms[n + 1][0]] if n + 1 < len(arms) else np.iinfo(np.int64).max
        t_exp = t_arm + P["expiry"] * (end_s[1] - end_s[0] if len(end_s) > 1 else 0)
        j0 = int(np.searchsorted(st3, t_arm, "left"))
        tol, bounced, tap_i, tap_low, neck = P["tap_tol_atr"] * a, False, None, np.inf, -np.inf
        for j in range(j0, len(C)):
            if st3[j] >= min(t_exp, t_next):
                break
            if C[j] < lv["p0"] or L[j] < lv["p4"] - tol or H[j] >= lv["p3"]:
                break
            if tap_i is None:
                if bounced and L[j] <= lv["p4"] + tol:
                    tap_i, tap_low = j, float(L[j])
                    continue
                neck = max(neck, float(H[j]))
                if H[j] >= lv["p4"] + P["bounce_atr"] * a:
                    bounced = True
                continue
            if L[j] < tap_low:
                tap_i, tap_low = j, float(L[j])
                continue
            # the last 3m swing high before the second-tap low, known by now
            ok = (hk_idx < tap_i) & (hk_known <= j)
            trig = float(H[hk_idx[ok][-1]]) if ok.any() else neck
            trig = min(trig, neck)
            if C[j] > trig:
                stop = tap_low - P["stop_buf_atr"] * a
                out.append((j, float(stop), float(lv["p3"]), {**lv, "neck": neck, "trigger": trig, "tap": tap_low}))
                break
    return out


class StoicSbsV2(Strategy):
    name = "stoic_sbs_v2"
    symbol = "XAUUSD"
    description = ("Stoic SBS to the stated definition: breakout → first tap → new high → p4 takes the first tap → "
                   "bounce → second tap within 0.35 ATR (double bottom) → close above the neckline; target p3.")
    params = {"tf": 15, "ltf": 3, "definition": "stoic", "swing": 2, "bounce_atr": 0.5, "tap_tol_atr": 0.35, "expiry": 24,
              "stop_buf_atr": 0.1, "min_target_r": 1.0, "use_bias": True, "min_align": 0.25,
              "min_stop_atr": 0.5, "max_stop_pct": 0.10}
    exits = Exits(target_r=None, max_hold_min=240, flat_at=950)
    entry_windows = LIVE_WINDOWS
    news_block = (15, 15)
    variants = {"old_definition": {"definition": "old"}}
    warmup_days = 90

    def _raw(self, m) -> list[tuple]:
        """[(decision time ns, side, stop, target, close at the decision, ATR for the stop floor, info)], real prices,
        before the live filters. New definition: decisions on 3-minute closes; old: on setup-timeframe closes."""
        P = self.params
        b = m.bars(int(P["tf"]))
        if len(b) < 300:
            return []
        O, H, L, C = (b[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        A, end_s = ind.atr(b, 14), b.end.to_numpy()
        if P["definition"] == "old":
            from fxagents.research import _signals
            from fxagents.strategies import Strategy as BotStrategy, build_strategy
            df = b[["o", "h", "l", "c", "v"]].set_axis(["open", "high", "low", "close", "volume"], axis=1)
            st = build_strategy({"class": "stoic_sbs", "tf": f"{P['tf']}min", "params": {}})
            ctx = BotStrategy._context(df)
            ctx["peers"] = []
            sigs = sorted(_signals(st, df, ctx, offsets=8), key=lambda s: s.i)
            return [(int(end_s[s.i]), int(s.side), float(s.stop), float(s.structural_target), float(C[s.i]),
                     float(A[s.i]), {"definition": "old"}) for s in sigs if s.structural_target is not None]
        b3 = m.bars(int(P["ltf"]))
        O3, H3, L3, C3 = (b3[k].to_numpy(float) for k in ("o", "h", "l", "c"))
        s3, e3, A3 = b3.start.to_numpy(), b3.end.to_numpy(), ind.atr(b3, 14)
        out = []
        for side, (h, l), view3 in ((1, (H, L), (O3, H3, L3, C3, s3)), (-1, (-L, -H), (-O3, -L3, -H3, -C3, s3))):
            for j, st, tg, lv in sbs_long(arms_long(h, l, P), end_s, A, view3, P):
                out.append((int(e3[j]), side, side * st, side * tg, float(C3[j]), float(A3[j]),
                            {k: side * v for k, v in lv.items()}))
        return sorted(out, key=lambda r: r[0])

    def signals(self, m):
        P = self.params
        raw = self._raw(m)
        if not raw:
            return []
        score = np.zeros(len(raw))
        if P["use_bias"]:
            from fxagents.bias import bias_frame
            h = m.bars("1h")
            h1 = h[["o", "h", "l", "c"]].set_axis(["open", "high", "low", "close"], axis=1)
            when = pd.DatetimeIndex(pd.to_datetime([r[0] for r in raw], utc=True))
            uw = when.unique().sort_values()
            sc = bias_frame(h1, uw.tz_convert(h1.index.tz))["score"].to_numpy()
            score = sc[uw.get_indexer(when)]
        out = []
        for n, (t, side, stop, target, c, a, info) in enumerate(raw):
            if not np.isfinite(a):
                continue
            if P["use_bias"] and not (np.isfinite(score[n]) and side * score[n] >= P["min_align"]):
                continue
            if abs(c - stop) < P["min_stop_atr"] * a:
                stop = c - side * P["min_stop_atr"] * a
            risk = (c - stop) * side
            if risk <= 0 or risk / c > P["max_stop_pct"]:
                continue
            if (target - c) * side < P["min_target_r"] * risk:
                continue
            out.append(Signal(t=t, side=side, stop=float(stop), target=float(target),
                              tag=f"sbs {P['definition']}", info=info))
        return out
