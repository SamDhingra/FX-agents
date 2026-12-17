from __future__ import annotations

import itertools
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from .. import indicators as ind


@dataclass
class RawSignal:
    i: int                 # bar index whose CLOSE triggers the entry
    side: int
    entry: float
    stop: float
    reason: str
    structural_target: float | None = None
    features: dict = field(default_factory=dict)


_LOCK = threading.Lock()
_CTX: "OrderedDict[tuple, dict]" = OrderedDict()


_OHLCV = ("open", "high", "low", "close", "volume")


def frame_key(df: pd.DataFrame) -> tuple:
    """Identity of a bar frame: first/last bar, length and a hash of EVERY OHLCV value (audit F14: a
    corrected high/open/volume anywhere — not just the last close/low — must give new indicators and
    signals). Hashing the raw bytes costs ~30µs for a 700-bar window, far below one context build."""
    if not len(df):
        return (0, 0, 0, 0)
    v = np.ascontiguousarray(df[[c for c in _OHLCV if c in df.columns]].to_numpy(dtype=float))
    return (df.index[0].value, df.index[-1].value, len(df), hash(v.tobytes()))


class Strategy:
    """A strategy is a pure function of bars → signals.

    `scan()` walks the whole frame causally and returns every signal it would have taken, so the
    same code powers live trading (take the signal on the last bar), the rolling evaluation that
    ranks strategies each hour, and the learner's parameter search.
    """

    name: ClassVar[str] = "base"
    family: ClassVar[str] = "base"
    description: ClassVar[str] = ""
    default_params: ClassVar[dict[str, Any]] = {}
    param_grid: ClassVar[dict[str, list]] = {}
    fast: ClassVar[bool] = False          # True: linear-time scan, safe on a whole history frame
    needs_peers: ClassVar[bool] = False   # True: reads ctx["peers"] (correlated instruments, e.g. SMT)

    def __init__(self, params: dict | None = None, version: str = "v1", rr: float = 1.0,
                 status: str = "live", origin: str = "builtin", tf: str = "5min") -> None:
        self.params = {**self.default_params, **(params or {})}
        self.tf = tf            # entry timeframe: "5min" | "15min" (anything pandas understands)
        self.version = version
        self.rr = rr
        self.status = status  # live | shadow | candidate | retired
        self.origin = origin

    # ── identity ──────────────────────────────────────────────────────────
    @property
    def tf_label(self) -> str:
        return f"{int(pd.Timedelta(self.tf).total_seconds() // 60)}m"

    @property
    def id(self) -> str:
        return f"{self.name}:{self.tf_label}@{self.version}"

    def spec(self) -> dict:
        return {"id": self.id, "class": self.name, "version": self.version, "params": self.params, "tf": self.tf,
                "rr": self.rr, "status": self.status, "origin": self.origin, "family": self.family,
                "created": getattr(self, "created", None), "vetted": bool(getattr(self, "vetted", False)),
                "meta": getattr(self, "meta", None) or {}}

    # ── to implement ──────────────────────────────────────────────────────
    def _scan(self, df: pd.DataFrame, ctx: dict) -> list[RawSignal]:
        raise NotImplementedError

    def bias(self, df: pd.DataFrame, ctx: dict) -> pd.Series:
        """Directional opinion per bar (+1/0/-1). Used when the learner composes confluence strategies."""
        return pd.Series(0, index=df.index)

    # ── shared plumbing ───────────────────────────────────────────────────
    @staticmethod
    def context(df: pd.DataFrame) -> dict:
        """Indicators computed once per frame and shared by every strategy scanning it — and by every
        agent looking at the same bars (trader, setup-first, today's-form check), via a small cache."""
        key = frame_key(df)
        with _LOCK:
            hit = _CTX.get(key)
            if hit is not None:
                _CTX.move_to_end(key)
                return hit
        ctx = Strategy._context(df)
        with _LOCK:
            _CTX[key] = ctx
            while len(_CTX) > 48:
                _CTX.popitem(last=False)
        return ctx

    @staticmethod
    def _context(df: pd.DataFrame) -> dict:
        c = df["close"]
        bar_delta = pd.Series(df.index).diff().median() if len(df) > 2 else pd.Timedelta("5min")
        line, sig, hist = ind.macd(c)
        return {
            "atr": ind.atr(df).to_numpy(),
            "ema50": ind.ema(c, 50).to_numpy(),
            "ema200": ind.ema(c, 200).to_numpy(),
            "rsi": ind.rsi(c).to_numpy(),
            "macd": line.to_numpy(), "macd_sig": sig.to_numpy(), "macd_hist": hist.to_numpy(),
            "adx": ind.adx(df).to_numpy(),
            "htf": ind.htf_bias(df).to_numpy() if len(df) > 60 else np.zeros(len(df)),
            "close_ts": df.index + bar_delta,
            "_pivots": {},
        }

    @staticmethod
    def pivots(df: pd.DataFrame, ctx: dict, left: int, right: int) -> list[ind.Pivot]:
        key = (left, right)
        if key not in ctx["_pivots"]:
            ctx["_pivots"][key] = ind.pivots(df, left, right)
        return ctx["_pivots"][key]

    def scan(self, df: pd.DataFrame, ctx: dict | None = None) -> list[RawSignal]:
        key = frame_key(df)
        if self.needs_peers and ctx is not None:      # SMT reads correlated frames: their data is identity too
            key += tuple(frame_key(p) for p in ctx.get("peers") or [])
        cache = self.__dict__.setdefault("_scan_cache", OrderedDict())
        with _LOCK:
            if key in cache:
                return cache[key]
        out = self._scan_full(df, ctx)
        with _LOCK:
            cache[key] = out
            while len(cache) > 12:
                cache.popitem(last=False)
        return out

    def _scan_full(self, df: pd.DataFrame, ctx: dict | None = None) -> list[RawSignal]:
        ctx = ctx or self.context(df)
        out = []
        a = ctx["atr"]
        # filters the learner can add to any strategy (validated out of sample before a version uses them):
        #   block_hours: NY hours (of the signal bar's close) when this version stays out
        #   sides:       "long" / "short" to keep one direction only
        block = set(int(h) for h in (self.params.get("block_hours") or []))
        sides = self.params.get("sides") or "both"
        for s in self._scan(df, ctx):
            if block and int(ctx["close_ts"][s.i].hour) in block:
                continue
            if (sides == "long" and s.side < 0) or (sides == "short" and s.side > 0):
                continue
            risk = abs(s.entry - s.stop)
            if risk <= 0 or not np.isfinite(risk):
                continue
            s.features.setdefault("atr", float(a[s.i]))
            s.features.setdefault("risk_atr", float(risk / a[s.i]) if a[s.i] else None)
            s.features["draw"] = drawing(df, s)
            out.append(s)
        # chronological, stable (same-bar order kept). Mirror detectors (strategies/smc.py) emit every long, then
        # every short; the simulator's one-trade-at-a-time check takes signals in list order, so a later long could
        # wipe out an earlier short (GPT Stoic SBS audit, Dec 17 2026).
        out.sort(key=lambda s: s.i)
        return out

    def variants(self, max_n: int = 8, rng: np.random.Generator | None = None) -> list[dict]:
        """Parameter sets for the learner to try (random subset of the grid)."""
        if not self.param_grid:
            return []
        keys = list(self.param_grid)
        combos = [dict(zip(keys, vals)) for vals in itertools.product(*self.param_grid.values())]
        combos = [c for c in combos if {**self.params, **c} != self.params]
        rng = rng or np.random.default_rng()
        if len(combos) > max_n:
            combos = [combos[j] for j in rng.choice(len(combos), max_n, replace=False)]
        return combos


def dbox(px, a, b, i0, i1, label: str, role: str = "zone") -> dict:
    """A drawn box between two prices (mirror-space values; px maps them to real prices)."""
    lo, hi = sorted((float(px(a)), float(px(b))))
    return {"k": "box", "lo": lo, "hi": hi, "i0": int(i0), "i1": int(i1), "label": label, "role": role}


def dline(px, x, i0, i1, label: str, role: str = "level") -> dict:
    return {"k": "line", "px": float(px(x)), "i0": int(i0), "i1": int(i1), "label": label, "role": role}


def drawing(df: pd.DataFrame, s: RawSignal) -> list[dict]:
    """What the setup saw, for the trade chart: the setup's own `features["draw"]` items (bar indices i0/i1 →
    bar start times t0/t1, prices real) plus the structural target. Kinds: box (lo–hi between t0 and t1),
    line (px from t0 to t1), mark (px at t0). Display only — never used for trading decisions."""
    idx = df.index
    def ts(i):
        return idx[max(0, min(int(i), len(idx) - 1))].isoformat() if i is not None else None
    out = []
    for d in (s.features.get("draw") or []):
        d = dict(d)
        for k in ("i0", "i1"):
            if k in d:
                d["t" + k[1]] = ts(d.pop(k))
        for k in ("lo", "hi", "px"):
            if d.get(k) is not None:
                d[k] = round(float(d[k]), 6)
        out.append(d)
    if s.structural_target is not None and np.isfinite(s.structural_target):
        out.append({"k": "line", "px": round(float(s.structural_target), 6), "t0": ts(s.i), "label": "structural target",
                    "role": "target"})
    out.append({"k": "mark", "px": round(float(s.entry), 6), "t0": ts(s.i), "label": "signal bar", "role": "signal"})
    return out


def in_window(ctx: dict, i: int, windows: list[list[str]] | None) -> bool:
    return True if not windows else ind.in_windows(ctx["close_ts"][i], windows)
