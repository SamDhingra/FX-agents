"""Paper book `na_mom`: Gemini's S1 "noise-area intraday momentum" on NDQ, rules frozen (Dec 16 2026).

Contest entry (research/contest/gemini/, registered Dec 15 2026). On OANDA's real 1-minute bid/ask it passed every
gate on 2021 → Sep 2026 (685 trades, +0.108R, 95% +0.023 … +0.197) and was positive on the untouched 2016–2020 vault
(603 trades, +0.109R, 95% +0.033 … +0.187). It did not clearly beat "long every day at 10:00" in either period, and
2026 so far was negative, so this is a forward record on paper first.

Rules (fxagents/contest_gemini.py is the tested version; New York time, mid prices):
  • σ(T) = average |close of the last minute before T ÷ 09:30 open − 1| over the last 14 valid sessions, for
    T = 10:00, 10:30 … 15:00 and 15:30. A valid session has a 09:30 minute, a minute at or after 15:55 and an
    09:30–15:59 range of at least 0.25%. Previous close = the last 09:30–15:59 minute of the last valid session.
  • bands: UB = max(09:30 open, previous close) × (1 + 1.25σ); LB = min(…) × (1 − 1.25σ).
  • at 10:00, 10:30 … 15:00, flat: the close just before T above UB → buy; below LB → sell. At most one long and one
    short a day. Skipped when the 09:30 open is more than 3% from the previous close or the spread is over 5 bps.
  • stop = entry mid ∓ max(σ × open, 0.35% × open). Out when a later half-hour (to 15:30) closes back inside the band
    (long: below UB; short: above LB), or at 15:58.
Config (shadow.na_mom): symbols [NDQ], risk_pct. On the account too (Dec 16 2026, `na_mom_account.enabled`; real
money only with `allow_live`): the same frozen rules send real orders at `na_mom_account.risk_pct`, inside the
account's limits (halt / hold, max open positions, positions per symbol, the index-per-direction cap, the margin
budget); the stop rests at the broker. The paper book keeps running unchanged. The 14-session history comes from the bar store, or from OANDA when
the store holds less (the app keeps about 12 days of 1-minute candles).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..broker import OrderRejected
from ..models import Bar, Leg, Position
from ..market_calendar import window_block
from .core import Agent
from .trading import account_block, account_margin_cap, floor_step, half_spread, qty_rules

STRATEGY = "na_mom"
LOOKBACK, K, STOP_SIG, STOP_MIN = 14, 1.25, 1.0, 0.0035
MIN_RANGE, MAX_GAP, MAX_SPREAD = 0.0025, 0.03, 0.0005
CP_ENTRY = tuple(range(600, 901, 30))          # 10:00 … 15:00 (NY minutes after midnight)
CP_ALL = CP_ENTRY + (930,)                     # + 15:30 for the band exit
OPEN, END, LATE, EXIT = 570, 960, 955, 958     # 09:30, 16:00 (exclusive), 15:55, 15:58
GRACE = 5


def day_context(m1: pd.DataFrame, day, tz: str = "America/New_York") -> dict | None:
    """Bands for NY date `day` from 1-minute mid candles `m1` (index = candle start, any tz; columns open/high/low/
    close). Same walk as contest_gemini.s1_days: sessions before `day`, newest 14 valid ones. None if not enough
    history or no 09:30 candle on `day`."""
    if not len(m1):
        return None
    loc = m1.copy()
    loc.index = m1.index.tz_convert(tz)
    mod = loc.index.hour * 60 + loc.index.minute
    dates = loc.index.date
    day = pd.Timestamp(day).date()
    hist, prev_close, today = [], None, None
    for d, g in loc.groupby(dates, sort=True):
        if d > day or pd.Timestamp(d).dayofweek >= 5:
            continue
        gm = mod[dates == d]
        if OPEN not in set(gm):
            continue
        rth = g[(gm >= OPEN) & (gm < END)]
        rm = rth.index.hour * 60 + rth.index.minute
        o = float(rth.open.iloc[0])
        if d == day:
            today = o
            break
        if rm[-1] < LATE or (rth.high.max() - rth.low.min()) / o < MIN_RANGE:
            continue
        moves = {}
        for cp in CP_ALL:
            before = rth.close[rm < cp]
            moves[cp] = abs(float(before.iloc[-1]) / o - 1.0)
        hist.append(moves)
        prev_close = float(rth.close.iloc[-1])
    if today is None or prev_close is None or len(hist) < LOOKBACK:
        return None
    hist = hist[-LOOKBACK:]
    sig = {cp: float(np.mean([h[cp] for h in hist])) for cp in CP_ALL}
    hi, lo = max(today, prev_close), min(today, prev_close)
    return {"open": today, "prev": prev_close, "sig": sig, "gap_ok": abs(today / prev_close - 1.0) <= MAX_GAP,
            "ub": {cp: hi * (1 + K * sig[cp]) for cp in CP_ALL}, "lb": {cp: lo * (1 - K * sig[cp]) for cp in CP_ALL}}


class NaMomTrader(Agent):
    name = "trader"

    def __init__(self, ctx, on_account: bool = False):
        super().__init__(ctx)
        self.on_account = on_account
        if on_account:
            self.name = "na_mom_trader"                   # the account already has a "trader"
            self.log = __import__("logging").getLogger(self.name)

    @property
    def risk_pct(self) -> float:
        return float((getattr(self, "_risk_src", None) or {}).get("risk_pct", 0.001))

    def start(self):
        super().start()
        c = (self.cfg.get("na_mom_account") if self.on_account else (self.cfg.get("shadow") or {}).get(STRATEGY)) or {}
        self.symbols = [s for s in (c.get("symbols") or ["NDQ"]) if s in self.cfg["instruments"]]
        self._risk_src = c
        self.tz = self.cfg["timezone"]
        self.ctxs: dict[str, tuple] = {}          # sym → (date, context or None)
        self.done: dict[str, tuple] = {}          # sym → (date, set of checkpoints decided)
        self.took: dict[str, tuple] = {}          # sym → (date, {1: bool, -1: bool})
        self.bus.subscribe("bar_1m", self.on_bar)
        self.adopt()

    # ── restart ──────────────────────────────────────────────────────────────────────────────────────────────
    def adopt(self):
        """Remember which sides today already took; on paper also re-open a still-open trade from the journal (the
        account's runtime state restores its own positions)."""
        try:
            rows = [r for r in self.ctx.journal.trades(limit=40, status=None) if r.get("strategy") == STRATEGY]
        except Exception as e:  # noqa: BLE001
            self.log.warning("%s: could not read trades: %s", STRATEGY, e)
            return
        today = pd.Timestamp(self.now()).tz_convert(self.tz).date()
        for r in rows:
            opened = pd.Timestamp(r["opened"])
            side = 1 if r["side"] == "LONG" else -1
            if opened.tz_convert(self.tz).date() == today:
                self._took(r["symbol"], today)[side] = True
            if self.on_account or r.get("status") != "open" or r["symbol"] not in self.symbols \
                    or any(p.id == r["id"] for p in self.state.positions.values()):
                continue
            entry, stop0 = float(r["entry"]), float(r["initial_stop"])
            pos = Position(r["symbol"], side, STRATEGY, float(r["final_stop"]), stop0, abs(entry - stop0), 99.0, opened,
                           id=r["id"], reason=r.get("reason") or "", bias_mode="n/a")
            pos.add_leg(Leg(float(r["qty_initial"]), entry, opened, "initial"))
            try:
                pos.events = json.loads(r.get("events") or "[]")
            except ValueError:
                pos.events = []
            pos.meta.update(external_mgmt=True, no_pyramid=True, max_hold=10 ** 6)
            try:                                          # the reason starts with the entry half-hour ("10:30 close …")
                h, mm = (r.get("reason") or "").split()[0].split(":")
                pos.meta["checkpoint"] = int(h) * 60 + int(mm)
            except (ValueError, IndexError):
                pass
            pos.last_price = entry
            pos.log(self.now(), "readopted", why="bot restarted; trade restored from the journal")
            self.state.positions[pos.id] = pos
            getattr(self.ctx.broker, "open_positions", {})[pos.id] = pos

    def _took(self, sym: str, day) -> dict:
        if self.took.get(sym, (None,))[0] != day:
            self.took[sym] = (day, {1: False, -1: False})
        return self.took[sym][1]

    # ── history ──────────────────────────────────────────────────────────────────────────────────────────────
    async def history(self, sym: str, day) -> pd.DataFrame:
        """1-minute mid candles covering the last ~30 sessions: the store if it reaches back far enough, else OANDA."""
        m1 = self.ctx.store.m1(sym)
        need = pd.Timestamp(day).tz_localize(self.tz) - pd.Timedelta(days=30)
        if len(m1) and m1.index[0] <= need:
            return m1
        feed = getattr(self.ctx, "feed", None)
        name = (getattr(feed, "syms", None) or {}).get(sym)
        if feed is None or name is None or not hasattr(feed, "candles"):
            return m1
        rows, cur = [], need.tz_convert("UTC")
        for _ in range(12):                                  # ≤ 12 pages of 5,000 minutes (~ 6 weeks)
            cs = await feed.candles(name, "M1", start=cur, count=5000)
            if not cs:
                break
            for c in cs:
                if c.get("complete", True):
                    m = c["mid"]
                    rows.append((pd.Timestamp(c["time"]), float(m["o"]), float(m["h"]), float(m["l"]), float(m["c"])))
            last = pd.Timestamp(cs[-1]["time"])
            if last <= cur:
                break
            cur = last
        if not rows:
            return m1
        h = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close"]).set_index("ts")
        h.index = pd.DatetimeIndex(h.index).tz_convert(m1.index.tz if len(m1) else "UTC")
        both = pd.concat([h, m1[["open", "high", "low", "close"]]]) if len(m1) else h
        return both[~both.index.duplicated(keep="last")].sort_index()

    async def context(self, sym: str, day) -> dict | None:
        if self.ctxs.get(sym, (None,))[0] != day:
            try:
                c = day_context(await self.history(sym, day), day, self.tz)
            except Exception as e:  # noqa: BLE001
                self.log.warning("%s: no bands for %s %s: %s", STRATEGY, sym, day, e)
                c = None
            self.ctxs[sym] = (day, c)
            if c is None:
                self.log.info("%s: no trading %s %s (history or the 09:30 candle missing)", STRATEGY, sym, day)
        return self.ctxs[sym][1]

    # ── bars ─────────────────────────────────────────────────────────────────────────────────────────────────
    async def on_bar(self, bar: Bar):
        self.beat()
        sym = bar.symbol
        if sym not in self.symbols:
            return
        t = (bar.ts + pd.Timedelta("1min")).tz_convert(self.tz)           # this candle's close
        if t.dayofweek >= 5:
            return
        mins, day = t.hour * 60 + t.minute, t.date()
        mine = [p for p in self.state.positions.values() if p.symbol == sym and p.status == "open"
                and p.strategy == STRATEGY and not p.meta.get("pending_close")]
        if mine or (OPEN < mins <= EXIT):
            c = await self.context(sym, day) if (mine or mins >= CP_ENTRY[0]) else None
        else:
            return
        for pos in mine:                                                  # exits (the stop is the broker's)
            if mins >= EXIT or pd.Timestamp(pos.opened_ts).tz_convert(self.tz).date() != day:
                await self.close(pos, bar.close, "time_1558")
                continue
            if c is None or mins not in CP_ALL or mins <= int(pos.meta.get("checkpoint", 0)):
                continue
            if (pos.side > 0 and bar.close < c["ub"][mins]) or (pos.side < 0 and bar.close > c["lb"][mins]):
                await self.close(pos, bar.close, "band")
        if c is None or not c["gap_ok"]:
            return
        dd = self.done.get(sym)
        if dd is None or dd[0] != day:
            self.done[sym] = dd = (day, set())
        for cp in CP_ENTRY:
            if cp in dd[1] or not (cp <= mins < cp + GRACE):
                continue
            dd[1].add(cp)
            if any(p.symbol == sym and p.strategy == STRATEGY and p.status == "open"
                   for p in self.state.positions.values()):
                continue
            close = self._close_before(sym, t.normalize() + pd.Timedelta(minutes=cp), bar)
            took = self._took(sym, day)
            side = 1 if (close > c["ub"][cp] and not took[1]) else -1 if (close < c["lb"][cp] and not took[-1]) else 0
            if side:
                took[side] = True
                await self.enter(sym, side, cp, c, close, bar)

    def _close_before(self, sym: str, T: pd.Timestamp, bar: Bar) -> float:
        """The close of the last minute starting before T (normally the candle that just closed)."""
        if bar.ts < T:
            return float(bar.close)
        m1 = self.ctx.store.m1(sym)
        prev = m1[m1.index < T]
        return float(prev.close.iloc[-1]) if len(prev) else float(bar.close)

    async def enter(self, sym: str, side: int, cp: int, c: dict, close: float, bar: Bar):
        mid = self.state.last_prices.get(sym, bar.close)
        hs = half_spread(self.cfg, sym)
        e0 = mid + side * hs
        if self.on_account:                                # the side the order really fills on
            qt = await self.ctx.broker.quote(sym)
            if qt:
                e0 = qt[1] if side > 0 else qt[0]
                hs, mid = (qt[1] - qt[0]) / 2, (qt[0] + qt[1]) / 2
        dist = max(STOP_SIG * c["sig"][cp] * c["open"], STOP_MIN * c["open"])
        stop = mid - side * dist
        rec = {"ts": self.now().isoformat(), "symbol": sym, "strategy": STRATEGY, "side": side, "entry": round(e0, 2),
               "stop": round(stop, 2), "quality": None, "confidence": None}
        if 2 * hs / mid > MAX_SPREAD:
            return self._reject(rec, f"spread {2 * hs:.2f} over 5 bps")
        if not self.state.trading_enabled:
            return self._reject(rec, f"trading halted: {self.state.halt_reason}")
        why = window_block(self.now(), sym, EXIT)          # a holiday early close: the exit can't happen (Dec 16 2026)
        if why:
            return self._reject(rec, why)
        if self.on_account:
            why = account_block(self.cfg, self.state, sym, side)
            if why:
                return self._reject(rec, why)
        equity = self.state.equity or await self.ctx.broker.equity()
        if not equity or equity <= 0:
            return self._reject(rec, "equity unknown")
        ic = self.cfg["instruments"][sym]
        mult = float(ic["multiplier"])
        step, min_u = qty_rules(ic)
        risk = (e0 - stop) * side
        qty = min(floor_step(equity * self.risk_pct / (risk * mult), step), float(ic["max_units"]))
        if self.on_account:
            qty = account_margin_cap(self.cfg, self.state, ic, e0, equity, qty, step)
        if qty < min_u:
            return self._reject(rec, f"{min_u:g} unit(s) exceed the {self.risk_pct:.2%} risk budget or the margin room")
        q = float(ic.get("tick_size") or 0)
        if q:
            stop = round(stop / q) * q
        band = c["ub"][cp] if side > 0 else c["lb"][cp]
        word = "above the upper" if side > 0 else "below the lower"
        pos = Position(sym, side, STRATEGY, stop, stop, risk, 99.0, self.now(), jev_source="none", bias_mode="n/a",
                       reason=f"{cp // 60}:{cp % 60:02d} close {close:.1f} {word} noise band {band:.1f} "
                              f"(σ {c['sig'][cp]:.2%}); stop {dist:.1f}; out on a half-hour back inside, or 15:58")
        pos.meta.update(external_mgmt=True, no_pyramid=True, max_hold=10 ** 6, checkpoint=cp,
                        band=round(band, 2), sigma=round(c["sig"][cp], 5))
        try:
            px = await self.ctx.broker.open(pos, qty, mid)
        except OrderRejected as e:
            return self._reject(rec, f"broker guard: {e}")
        pos.risk_per_unit = abs(px - pos.initial_stop)
        pos.last_price = px
        pos.log(self.now(), "entry", price=px, qty=qty, stop=round(stop, 2),
                risk_ccy=round(qty * pos.risk_per_unit * mult, 2))
        self.state.positions[pos.id] = pos
        self.ctx.journal.add_signal(rec | {"action": "taken", "why": f"qty {qty}"})
        await self.bus.publish("position_opened", pos)

    async def close(self, pos: Position, price: float, reason: str):
        try:
            px = await self.ctx.broker.close(pos, price)
        except OrderRejected as e:
            pos.meta["pending_close"] = reason
            pos.log(self.now(), "close_failed", why=str(e)[:200], reason=reason)
            return
        if px is None:
            return
        pos.status, pos.exit_reason, pos.closed_ts, pos.last_price = "closed", reason, self.now(), px
        pos.log(pos.closed_ts, "exit", price=px, reason=reason, realized=round(pos.realized, 2))
        self.state.realized_today += pos.realized
        self.state.positions.pop(pos.id, None)
        await self.bus.publish("position_closed", {"position": pos, "price": px})

    def _reject(self, rec: dict, why: str):
        self.ctx.journal.add_signal(rec | {"action": "rejected", "why": why})
        self.log.info("%s: no trade %s: %s", STRATEGY, rec["symbol"], why)
