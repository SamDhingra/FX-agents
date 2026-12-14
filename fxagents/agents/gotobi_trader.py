"""Paper book `yen_short`: short USDJPY after the Tokyo 9:55 fixing on settlement days, rules frozen (Dec 14 2026).

From Claude's contest strategy (research/fx_clock/PREREGISTRATION_2026-12-14.md). On 2021 → Sep 2026 at OANDA's real
5-minute bid/ask it passed every gate, narrowly: 405 trades, +0.026R per trade (95% +0.003 … +0.049), +1.31 bps after
the spread, both halves positive, ahead of the same trade on other days. The rise before the fixing (the other half of
the gotobi story) failed, so this is a forward record on paper, the second hurdle.

Rules, Tokyo time (UTC+9 all year):
  • on settlement days — the 5th, 10th, 15th, 20th, 25th or 30th of the month, or the Friday before when one of them
    falls on a weekend (Tokyo date), Monday to Friday;
  • sell USDJPY at 9:55 (00:55 UTC), the open after the fixing; stop 0.5% above the last price before the entry;
  • out at 10:30 (01:30 UTC). No target, no news filter (the test had none), one trade a day.
  • skipped when fewer than 55 of the 60 one-minute candles of the hour before are there (the test skipped a day with a
    5-minute candle missing in that hour).
Config (shadow.yen_short): symbols [USDJPY], risk_pct. USDJPY is quoted in yen: its multiplier is an approximate USD
value of a 1-yen move per unit, and the book sizes with the same number, so a full stop costs exactly risk_pct and the
R record and dollars per R are right (unit counts are approximate).
"""
from __future__ import annotations

import json

import pandas as pd

from ..broker import OrderRejected
from ..models import Bar, Leg, Position
from .core import Agent
from .trading import floor_step, half_spread, qty_rules

STRATEGY = "yen_short"
SETTLEMENT = (5, 10, 15, 20, 25, 30)
ENTRY_UTC, EXIT_UTC = 55, 90                 # minutes after 00:00 UTC: 9:55 and 10:30 Tokyo
STOP_PCT = 0.5


def settlement_day(day) -> bool:
    """Same rule as fxagents.fx_clock_test.settlement_day, on a Tokyo date."""
    day = pd.Timestamp(day)
    if day.day in SETTLEMENT:
        return True
    return day.dayofweek == 4 and any((day + pd.Timedelta(days=k)).day in SETTLEMENT for k in (1, 2))


class GotobiShortTrader(Agent):
    name = "trader"

    @property
    def risk_pct(self) -> float:
        return float((getattr(self, "_risk_src", None) or {}).get("risk_pct", 0.001))

    def start(self):
        super().start()
        c = (self.cfg.get("shadow") or {}).get(STRATEGY) or {}
        self.symbols = [s for s in (c.get("symbols") or ["USDJPY"]) if s in self.cfg["instruments"]]
        self._risk_src = c
        self.done: dict[str, object] = {}
        self.bus.subscribe("bar_1m", self.on_bar)
        self.adopt()

    def adopt(self):
        """Re-open a still-open trade from the journal after a restart (paper positions live in memory only)."""
        try:
            rows = [r for r in self.ctx.journal.trades(limit=20, status="open") if r.get("strategy") == STRATEGY]
        except Exception as e:  # noqa: BLE001
            self.log.warning("%s: could not read open trades: %s", STRATEGY, e)
            return
        for r in rows:
            if r["symbol"] not in self.symbols or any(p.id == r["id"] for p in self.state.positions.values()):
                continue
            opened = pd.Timestamp(r["opened"])
            entry, stop0 = float(r["entry"]), float(r["initial_stop"])
            pos = Position(r["symbol"], -1, STRATEGY, float(r["final_stop"]), stop0, abs(entry - stop0), 99.0, opened,
                           id=r["id"], reason=r.get("reason") or "", bias_mode="n/a")
            pos.add_leg(Leg(float(r["qty_initial"]), entry, opened, "initial"))
            try:
                pos.events = json.loads(r.get("events") or "[]")
            except ValueError:
                pos.events = []
            pos.meta.update(external_mgmt=True, no_pyramid=True, max_hold=10 ** 6)
            pos.last_price = entry
            pos.log(self.now(), "readopted", why="bot restarted; trade restored from the journal")
            self.state.positions[pos.id] = pos
            getattr(self.ctx.broker, "open_positions", {})[pos.id] = pos

    async def on_bar(self, bar: Bar):
        self.beat()
        sym = bar.symbol
        if sym not in self.symbols:
            return
        t = (bar.ts + pd.Timedelta("1min")).tz_convert("UTC")                    # this candle's close
        mins = t.hour * 60 + t.minute
        for pos in [p for p in self.state.positions.values() if p.symbol == sym and p.status == "open"
                    and p.strategy == STRATEGY and not p.meta.get("pending_close")]:
            held = (t - pd.Timestamp(pos.opened_ts).tz_convert("UTC")).total_seconds() / 60
            if mins >= EXIT_UTC or held >= EXIT_UTC - ENTRY_UTC:
                await self.close(pos, bar.close, "time_1030_tokyo")
        tokyo = (t + pd.Timedelta(hours=9)).tz_localize(None)
        if mins != ENTRY_UTC or tokyo.dayofweek >= 5 or self.done.get(sym) == tokyo.date():
            return
        self.done[sym] = tokyo.date()
        if not settlement_day(tokyo.normalize()):
            return
        await self.enter(sym, bar, t)

    async def enter(self, sym: str, bar: Bar, t: pd.Timestamp):
        m1 = self.ctx.store.m1(sym)
        hour = m1[(m1.index >= t - pd.Timedelta("60min")) & (m1.index < t)] if len(m1) else m1
        last = float(bar.close)
        stop = last * (1 + STOP_PCT / 100)
        hs = half_spread(self.cfg, sym)
        e0 = self.state.last_prices.get(sym, last) - hs
        rec = {"ts": self.now().isoformat(), "symbol": sym, "strategy": STRATEGY, "side": -1, "entry": round(e0, 4),
               "stop": round(stop, 4), "quality": None, "confidence": None}
        if len(hour) < 55:
            return self._reject(rec, f"only {len(hour)} of the 60 one-minute candles before the fixing are there")
        if not self.state.trading_enabled:
            return self._reject(rec, f"trading halted: {self.state.halt_reason}")
        dist = stop - e0
        equity = self.state.equity or await self.ctx.broker.equity()
        if not equity or equity <= 0 or dist <= 0:
            return self._reject(rec, "equity unknown" if not equity or equity <= 0 else "stop on the wrong side")
        ic = self.cfg["instruments"][sym]
        mult = float(ic["multiplier"])
        step, min_u = qty_rules(ic)
        qty = min(floor_step(equity * self.risk_pct / (dist * mult), step), float(ic["max_units"]))
        if qty < min_u:
            return self._reject(rec, f"{min_u:g} unit(s) exceed the {self.risk_pct:.2%} risk budget")
        pos = Position(sym, -1, STRATEGY, stop, stop, dist, 99.0, self.now(), jev_source="none", bias_mode="n/a",
                       reason=f"settlement day {t.date()}: sell after the Tokyo 9:55 fixing, out at 10:30; stop 0.5%")
        pos.meta.update(external_mgmt=True, no_pyramid=True, max_hold=10 ** 6)
        try:
            px = await self.ctx.broker.open(pos, qty, self.state.last_prices.get(sym, last))
        except OrderRejected as e:
            return self._reject(rec, f"broker guard: {e}")
        pos.risk_per_unit = abs(px - pos.initial_stop)
        pos.last_price = px
        pos.log(self.now(), "entry", price=px, qty=qty, stop=round(stop, 4),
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
