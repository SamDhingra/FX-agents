"""Trading-path agents: MarketData → Selector (hourly) → Trader → Risk → PositionManager."""
from __future__ import annotations

import asyncio
import math
import re

import numpy as np
import pandas as pd

from ..bias import rule_check
from ..broker import OrderRejected
from ..indicators import in_windows
from ..models import Bar, Position, Signal
from ..mtf_whatif import live_m15_against
from ..strategies import Strategy
from .core import Agent
from ..timeutil import tfloor


def _hm(s: str) -> int:
    h, m = map(int, s.split(":"))
    return h * 60 + m


def qty_rules(ic: dict) -> tuple[float, float]:
    """(unit step, minimum units). Futures: whole contracts. OANDA fills these from the account."""
    step = float(ic.get("qty_step", 1) or 1)
    return step, max(float(ic.get("min_units", step) or step), step)


def margin_per_unit(ic: dict, price: float) -> float:
    """Margin (USD) one unit ties up. 0 when the broker's margin rate is unknown (futures/sim)."""
    return price * float(ic.get("multiplier", 1)) * float(ic.get("margin_rate") or 0)


def margin_in_use(cfg, state) -> float:
    used = 0.0
    for p in state.positions.values():
        if p.status == "open":
            used += p.open_qty * margin_per_unit(cfg["instruments"][p.symbol], p.last_price or p.entry)
    return used


def floor_step(x: float, step: float) -> float:
    return round(math.floor(x / step + 1e-9) * step, 9)


def round_step(x: float, step: float) -> float:
    return round(round(x / step) * step, 9)


def half_spread(cfg, sym: str) -> float:
    """Half the configured (estimated) bid/ask spread in price points."""
    from ..research import DEFAULT_SPREAD
    sp = ((cfg.get("shadow") or {}).get("spread") or {}).get(sym, DEFAULT_SPREAD.get(sym, 0.0))
    return float(sp or 0) / 2


def signal_tfs(cfg) -> list[str]:
    """Entry timeframes to fan out: the strategy book's, plus the playbook's when a book runs it."""
    tfs = [str(t) for t in cfg["timeframes"]["entry"]]
    from .setup_first import shadow_modes
    modes = {cfg["selector"].get("mode", "hourly_pick"), *shadow_modes(cfg)}
    if "playbook" in modes:
        from ..playbook import policy_from_cfg
        for t in policy_from_cfg(cfg).tfs:
            if t not in tfs:
                tfs.append(t)
    return tfs


def bias_stale_reason(b: dict, bc: dict, now) -> str | None:
    """Why a bias reading is too old to trade on, or None (Oct 26 2026). The reading is refreshed hourly; if the
    refresh stopped (no data, errors) an old "aligned" reading must not keep opening trades. bias.max_age_min = 0
    switches the check off; a reading with no timestamp is not judged. Shared by the trader's precheck (before a Jev
    call is spent) and Risk's bias gate."""
    max_age = float(bc.get("max_age_min", 150))
    if max_age > 0 and b.get("updated"):
        try:
            age = (pd.Timestamp(now) - pd.Timestamp(b["updated"])).total_seconds() / 60
        except (TypeError, ValueError):
            age = 0.0
        if age > max_age:
            return f"bias stale: last updated {int(age) // 60}h{int(age) % 60:02d}m ago (max {max_age:.0f} min)"
    return None


# ─────────────────────────────────────────────────────────────────────────────
class MarketDataAgent(Agent):
    """Stores bars, lets the broker check resting stops, then fans out 1m and entry-TF (5m, 15m) events."""
    name = "market_data"

    def start(self):
        super().start()
        self.bus.subscribe("bar", self.on_bar)
        self.bus.subscribe("backfill", self.on_backfill)
        self.tfs = [(tf, int(pd.Timedelta(tf).total_seconds() // 60)) for tf in signal_tfs(self.cfg)]

    async def on_backfill(self, bars: list[Bar]):
        """Missed bars after an outage: into the store for indicators/bias only. No stop checks,
        no management, no entry signals — those only ever run on live bars."""
        for bar in bars:
            self.ctx.store.append(bar)
            self.state.last_prices[bar.symbol] = bar.close
            self.state.last_bar_ts[bar.symbol] = bar.ts.isoformat()

    async def on_bar(self, bar: Bar):
        self.beat()
        self.ctx.store.append(bar)
        self.state.last_prices[bar.symbol] = bar.close
        self.state.last_bar_ts[bar.symbol] = bar.ts.isoformat()
        if bar.ts.minute == 59:
            # This bar is the hour's final minute (Oct 26 2026): refresh the bias for THIS symbol now, before the stops,
            # management and entry signals of this bar run, so an entry on the first bar after an hour closes is judged
            # on the completed hour (the research engine's bias_frame does the same). The bus awaits the handler.
            await self.bus.publish("hour_closed", {"symbol": bar.symbol, "hour": bar.ts + pd.Timedelta("1min")})
        await self.ctx.broker.on_bar(bar)                 # 1) resting stops
        await self.bus.publish("bar_1m", bar)              # 2) trade management
        mins = bar.ts.hour * 60 + bar.ts.minute + 1
        for tf, n in self.tfs:                             # 3) new entries on each entry-TF close
            if mins % n == 0:
                await self.bus.publish("bar_signal", {"symbol": bar.symbol, "tf": tf,
                                                      "ts": bar.ts + pd.Timedelta("1min")})


# ─────────────────────────────────────────────────────────────────────────────
class SelectorAgent(Agent):
    """Each hour, per symbol: rank live strategies by (Jev rating × confidence) blended with
    hour-of-day statistics, and activate the best one(s). A symbol can also sit the hour out."""
    name = "selector"

    def start(self):
        super().start()
        self.last_hour: dict[str, pd.Timestamp] = {}
        self.bus.subscribe("clock", self.on_clock)
        self.bus.subscribe("stats_updated", self.on_stats)

    async def on_stats(self, _):
        await self.select_all()  # only symbols without a decision for this hour yet

    async def on_clock(self, now):
        self.beat()
        # select a few minutes before the hour so the hour starts with a decision
        nxt = tfloor(now + pd.Timedelta("3min"), "h")
        if any(self.last_hour.get(s) != nxt for s in self.cfg["instruments"]):
            await self.select_all()

    def regime(self, symbol: str, now: pd.Timestamp) -> dict:
        df = self.ctx.store.tf(symbol, "5min")
        if len(df) < 60:
            return {}
        ctx = Strategy.context(df.iloc[-600:])
        a = ctx["atr"]
        pct = float((a[-1] > a[-288:]).mean()) if len(a) > 20 else 0.5
        wins = self.cfg["sessions"]["entry_windows"]
        nxt = now + pd.Timedelta("30min")
        b = self.state.bias.get(symbol, {})
        return {"atr_percentile": round(pct, 2), "adx": round(float(ctx["adx"][-1]), 1),
                "htf_bias": {k: b.get(k) for k in ("label", "score", "d", "h4", "h1", "pd_pos", "state")},
                "rsi": round(float(ctx["rsi"][-1]), 1), "in_entry_window": in_windows(nxt, wins),
                "news_soon": self.ctx.news.brief(now, hours=1.5) if self.ctx.news else [],
                "event_day": bool(self.ctx.news and self.ctx.news.risk_mult(now) < 1),
                "trend_5m": "up" if df["close"].iloc[-1] > ctx["ema200"][-1] else "down"}

    async def select_all(self, force: bool = False):
        now = self.now()
        hour_ts = tfloor(now + pd.Timedelta("3min"), "h")
        for sym in self.cfg["instruments"]:
            if not force and self.last_hour.get(sym) == hour_ts:
                continue
            self.last_hour[sym] = hour_ts
            await self.select(sym, hour_ts)

    async def select(self, sym: str, hour_ts: pd.Timestamp):
        sel_cfg, jcfg = self.cfg["selector"], self.cfg["jev"]
        stats = self.state.strategy_stats.get(sym, {})
        live = [s for s in self.ctx.book.live() if s.id in stats]
        if not live:
            return
        wins = self.cfg["sessions"]["entry_windows"]
        if not any(in_windows(hour_ts + pd.Timedelta(minutes=m), wins) for m in range(0, 60, 5)):
            # no entries possible this hour → don't spend Jev calls
            self.state.selections[sym] = []
            return
        hour = hour_ts.hour
        k = sel_cfg["hour_shrinkage_k"]
        cands, quant = {}, {}
        for st in live:
            s = stats[st.id]
            h = s["by_hour"].get(hour, {"n": 0, "exp": 0.0, "win": 0.0})
            shrunk = (h["n"] * h["exp"] + k * s["expectancy"]) / (h["n"] + k)
            live_rec = self.ctx.journal.live_stats(sym, st.id)
            cands[st.id] = {
                "name": st.id, "family": st.family, "timeframe": st.tf_label, "description": st.description[:220],
                "overall": {k2: s[k2] for k2 in ("n", "win_rate", "expectancy", "pf", "max_dd_r")},
                "this_hour": h, "this_hour_exp_shrunk": round(shrunk, 3),
                "recent": {"n": s["recent_n"], "exp": s["recent_exp"]},
                "live_trades": live_rec, "rr": st.rr}
            quant[st.id] = quant_score(shrunk, s["n"], s["recent_exp"], s.get("recent_n", 0), live_rec,
                                       sel_cfg["min_trades_for_stats"])
        regime = self.regime(sym, hour_ts)
        rating = await self.ctx.jev.rate_strategies(sym, hour, regime, cands)
        w = jcfg["weight"]
        ranked = []
        for sid, r in rating["by_strategy"].items():
            conf, jv = r["confidence"], r["value"]
            combined = w * (conf * jv + (1 - conf) * quant[sid]) + (1 - w) * quant[sid]
            ranked.append({"id": sid, "combined": round(combined, 3), "jev": round(jv, 3),
                           "jev_conf": round(conf, 3), "quant": round(quant[sid], 3),
                           "hour_exp": cands[sid]["this_hour_exp_shrunk"], "n": cands[sid]["overall"]["n"],
                           "source": rating["source"]})
        ranked.sort(key=lambda x: -x["combined"])
        trade_ok = rating["trade_ok"]["value"]
        per_tf: dict[str, int] = {}
        for r in ranked:   # best strategy per entry timeframe (5m and 15m each get a pick)
            tf = self.ctx.book.get(r["id"]).tf_label
            r["tf"] = tf
            tok_ok = trade_ok >= 0.4 or not jcfg.get("trade_ok_gate", True)   # Nov 9 2026: off — Jev showed no skill
            ok = r["combined"] >= jcfg["min_select_score"] and tok_ok and per_tf.get(tf, 0) < sel_cfg["top_n_per_tf"]
            r["selected"] = ok
            if ok:
                per_tf[tf] = per_tf.get(tf, 0) + 1
        self.state.selections[sym] = ranked
        picked = [r["id"] for r in ranked if r["selected"]]
        await self.bus.publish("selection", {"symbol": sym, "hour": hour, "picked": picked,
                                             "trade_ok": trade_ok, "ranked": ranked})
        self.log.info("%s %02d:00 → %s (trade_ok %.2f, %s)", sym, hour, picked or "sit out", trade_ok, rating["source"])


# ─────────────────────────────────────────────────────────────────────────────
class TraderAgent(Agent):
    """Runs this hour's selected strategy per symbol on each signal-TF close; Jev grades each setup."""
    name = "trader"

    def start(self):
        super().start()
        self.bus.subscribe("bar_signal", self.on_signal_bar)
        self.bus.subscribe("tv_signal", self.on_tradingview)
        self.window = 700

    async def on_signal_bar(self, ev):
        self.beat()
        sym, tf = ev["symbol"], ev["tf"]
        if self.cfg["mode"] != "sim" and self.now() is not None and self.now() - ev["ts"] > pd.Timedelta("5min"):
            return   # safety net: never trade a setup from an old bar (catch-up after an outage)
        picks = [r["id"] for r in self.state.selections.get(sym, []) if r.get("selected")]
        picks = [p for p in picks if self.ctx.book.get(p) is not None and self.ctx.book.get(p).tf == tf]
        if not picks:
            return
        df = self.ctx.store.tf(sym, tf).iloc[-self.window:]
        if len(df) < 120:
            return
        ctx = self.bar_context(sym, tf, df)
        for sid in picks:
            st = self.ctx.book.get(sid)
            if st is None:
                continue
            for rs in self.last_bar_signals(st, sym, tf, df, ctx):
                sig = Signal(sym, st.id, rs.side, rs.entry, rs.stop, ev["ts"], rs.reason,
                             rs.features, rs.structural_target, rr=st.rr)
                await self.evaluate(sig, ctx, df)

    def bar_context(self, sym: str, tf: str, df: pd.DataFrame) -> dict:
        """Indicators for the newest bar. Replays read them from the precomputed oracle."""
        oracle = getattr(self.ctx, "oracle", None)
        if oracle is not None:
            c = oracle.ctx_at(sym, tf, df.index[-1])
            if c is not None:
                return c
        return Strategy.context(df)

    def last_bar_signals(self, st, sym: str, tf: str, df: pd.DataFrame, ctx: dict) -> list:
        """Signals a strategy fires on the newest bar. Live: scan the window. Replay: look them up in
        the oracle, which scanned the whole period once (strategies are causal, so it's the same thing
        minus the per-bar rescans)."""
        oracle = getattr(self.ctx, "oracle", None)
        if oracle is not None:
            hit = oracle.at(st, sym, tf, df.index[-1])
            if hit is not None:
                return hit
        last = len(df) - 1
        return [rs for rs in st.scan(df, ctx) if rs.i == last]

    def bias_precheck(self, sig: Signal) -> str | None:
        """Cheap hard-rule check BEFORE spending a Jev call (Risk re-checks everything)."""
        if getattr(self.ctx, "ignore_bias", False):       # playbook_nobias shadow book (Oct 29 2026)
            return None
        bc = self.cfg["bias"]
        b = self.state.bias_for(sig.symbol)               # this book's own loss guard (Oct 26 2026)
        if not b:
            return "bias not ready"
        stale = bias_stale_reason(b, bc, self.now())      # same check as Risk, so no Jev call is spent on it (Oct 26 2026)
        if stale:
            return stale
        if b["suspended"]:
            return "bias suspended"
        mode = rule_check(sig.side, b["score"], bc["min_align"])
        if mode == "neutral" and bc.get("neutral_policy", "skip") == "skip":
            return f"bias neutral ({b['score']:+.2f})"
        if mode == "counter" and not (bc["safeguards"].get("reversal_exception") and b["h1"] == sig.side):
            return f"counter to {b['label']} bias"
        return None

    async def evaluate(self, sig: Signal, ctx: dict | None, df: pd.DataFrame):
        if self.cfg["instruments"].get(sig.symbol, {}).get("trade", True) is False:
            return              # watch-only symbol (live site: gold / US30): no Jev call, nothing to send to Risk
        why = self.bias_precheck(sig)
        if why:
            self.ctx.journal.add_signal({"ts": sig.ts.isoformat(), "symbol": sig.symbol, "strategy": sig.strategy,
                                         "side": "LONG" if sig.side > 0 else "SHORT", "entry": sig.entry,
                                         "stop": sig.stop, "action": "filtered", "why": why})
            return
        stats = self.state.strategy_stats.get(sig.symbol, {}).get(sig.strategy, {})
        recent = df.iloc[-12:][["open", "high", "low", "close"]].round(4)
        b = self.state.bias.get(sig.symbol, {})
        info = {"symbol": sig.symbol, "strategy": sig.strategy, "side": "LONG" if sig.side > 0 else "SHORT",
                "entry": sig.entry, "stop": sig.stop, "target_1r": sig.target, "structural_target": sig.structural_target,
                "reason": sig.reason, "risk_atr": sig.features.get("risk_atr"),
                "htf_bias": 1 if b.get("score", 0) > 0 else -1 if b.get("score", 0) < 0 else 0,
                "htf_detail": {k: b.get(k) for k in ("label", "score", "d", "h4", "h1", "pd_pos", "pdh", "pdl", "state")},
                "news_next_hours": self.ctx.news.brief(self.now(), 3) if self.ctx.news else [],
                "rsi": round(float(ctx["rsi"][-1]), 1) if ctx else None,
                "strategy_expectancy": stats.get("expectancy", 0.0), "strategy_win_rate": stats.get("win_rate"),
                "recent_bars": recent.to_dict("split")["data"], "time_ny": str(sig.ts)}
        g = await self.ctx.jev.rate_signal(info)
        jc = self.cfg["jev"]
        ok = jev_gate(g, jc)
        rec = {"ts": sig.ts.isoformat(), "symbol": sig.symbol, "strategy": sig.strategy, "side": info["side"],
               "entry": sig.entry, "stop": sig.stop, "quality": g["quality"], "confidence": g["confidence"]}
        if not ok:
            self.ctx.journal.add_signal(rec | {"action": "skipped", "why": jev_gate_why(g, jc)})
            return
        await self.bus.publish("entry_request", {"signal": sig, "grade": g, "record": rec})

    async def on_tradingview(self, payload: dict):
        """TradingView alert → treated as one more strategy: graded by Jev, sized and checked by Risk."""
        sym = payload["symbol"]
        side = 1 if str(payload["side"]).lower() in ("buy", "long") else -1
        price = float(payload.get("price") or self.state.last_prices.get(sym, 0))
        stop = payload.get("stop")
        if stop is None:  # no stop in alert → derive 1 ATR stop (a trade never goes without one)
            df = self.ctx.store.tf(sym, "5min").iloc[-300:]
            a = float(Strategy.context(df)["atr"][-1]) if len(df) > 20 else price * 0.002
            stop = price - side * a
        sig = Signal(sym, f"tradingview:{payload.get('strategy', 'alert')}", side, price, float(stop),
                     self.now(), payload.get("comment", "TradingView alert"), {}, rr=float(payload.get("rr", 1.0)))
        df = self.ctx.store.tf(sym, "5min").iloc[-self.window:]
        await self.evaluate(sig, Strategy.context(df) if len(df) > 60 else None, df)


# ─────────────────────────────────────────────────────────────────────────────
def quant_score(shrunk: float, n: int, recent_exp: float, recent_n: int, live_rec: dict, m: int,
                old_penalty: bool = False) -> float:
    """The hourly pick's statistical score, 0…1 (0.5 = no edge). Since Nov 9 2026 a strategy with few trades is not
    cut by a flat ×0.6 (which kept every new strategy out, however good): instead each average counts in proportion to
    its evidence, n / (n + m) with m = min_trades_for_stats. A new strategy with a positive record can be picked; three
    lucky trades can't outrank a long positive record. old_penalty=True gives the rule before Nov 9 (for comparisons)."""
    if old_penalty:
        q = 1 / (1 + math.exp(-(3.0 * shrunk + 1.0 * recent_exp
                                + (0.5 * live_rec.get("expectancy", 0.0) if (live_rec.get("n") or 0) >= 5 else 0))))
        return q * 0.6 if n < m else q
    ev = lambda k: k / (k + m) if k > 0 else 0.0                                    # noqa: E731
    ln = live_rec.get("n") or 0
    z = 3.0 * shrunk * ev(n) + 1.0 * recent_exp * ev(recent_n or n) + 0.5 * live_rec.get("expectancy", 0.0) * ev(ln)
    return 1 / (1 + math.exp(-z))


def jev_gate(g: dict, jc: dict) -> bool:
    """True = the signal may go on to Risk. 'enforce': quality and confidence gates block.
    'advisory': Jev's grade never blocks (except below advisory_floor) — it sets the size instead.
    A grade that is only the local heuristic because Jev was down or timed out (g['fallback']) never passes an
    'enforce' gate (Oct 2026 audit): the heuristic is a stand-in, not a judgement, and the thresholds are Jev's.
    The thresholds are used exactly as configured (a hidden ×0.8 on the confidence used to lower the bar)."""
    if jc.get("signal_gate", "enforce") == "advisory":
        q, c = float(g.get("quality", 0)), float(g.get("confidence", 0))
        band = jc.get("size_from_quality", [0.3, 0.7])
        if not band:                                      # null = Jev's grade is logged only and never changes size
            g["size_mult"] = 1.0
        else:
            lo, hi = band
            g["size_mult"] = round(0.5 + 0.5 * min(1.0, max(0.0, (q - lo) / (hi - lo))), 3)   # 0.5× … 1.0×
            if g.get("fallback"):
                g["size_mult"] = 0.5
        return q >= jc.get("advisory_floor", 0.0)
    if g.get("fallback") and jc.get("fallback_blocks", True):
        return False
    return g["quality"] >= jc["min_signal_quality"] and g["confidence"] >= jc["min_signal_confidence"]


def jev_gate_why(g: dict, jc: dict) -> str:
    """Say which part of the Jev gate failed — quality, confidence or both."""
    if jc.get("signal_gate", "enforce") == "advisory":
        return f"Jev quality {g['quality']:.2f} below advisory floor {jc.get('advisory_floor', 0.0):.2f}"
    if g.get("fallback") and jc.get("fallback_blocks", True):
        err = str(g.get("error") or "")
        if err.startswith("unreadable"):
            return f"Jev answer {err[:90]} — flagged; a heuristic grade does not pass the gate"
        return "Jev unavailable (timeout/error) — a heuristic grade does not pass the gate"
    q_min, c_min = jc["min_signal_quality"], jc["min_signal_confidence"]
    parts = []
    if g["quality"] < q_min:
        parts.append(f"quality {g['quality']:.2f} < {q_min:.2f}")
    if g["confidence"] < c_min:
        parts.append(f"confidence {g['confidence']:.2f} < {c_min:.2f}")
    return "Jev " + " and ".join(parts or [f"grade {g['quality']:.2f}"])


class RiskAgent(Agent):
    """Final gate before the broker: stop mandatory, ≤10% of trade value, risk-%-of-equity sizing,
    exposure limits, entry windows, news blackouts, kill switch."""
    name = "risk"

    def start(self):
        super().start()
        self.bus.subscribe("entry_request", self.on_request)
        # heartbeat = "alive", not "busy": Risk only works when a setup asks to enter, so without this the
        # dashboard showed it stale for hours on a quiet day
        self.bus.subscribe("clock", self.on_clock)

    async def on_clock(self, now):
        self.beat()

    def _reject(self, rec: dict, why: str):
        self.ctx.journal.add_signal(rec | {"action": "rejected", "why": why})
        self.log.info("rejected %s %s: %s", rec["symbol"], rec["strategy"], why)

    async def on_request(self, req):
        self.beat()
        sig: Signal = req["signal"]
        rec = req["record"]
        r, s = self.cfg["risk"], self.cfg["sessions"]
        now = self.now()
        if not self.state.trading_enabled:
            return self._reject(rec, f"trading halted: {self.state.halt_reason}")
        if getattr(self.state, "entries_blocked", ""):
            return self._reject(rec, f"entries blocked: {self.state.entries_blocked}")
        if getattr(self.state, "hold", ""):
            return self._reject(rec, self.state.hold)
        if self.cfg["instruments"].get(sig.symbol, {}).get("trade", True) is False:
            return self._reject(rec, f"instrument off: {sig.symbol} is watch-only (trade: false)")
        if not in_windows(now, s["entry_windows"]):
            return self._reject(rec, "outside entry windows")
        if now.hour * 60 + now.minute >= _hm(s["flatten_at"]) - 20 and now.hour < 17:
            return self._reject(rec, "too close to session flatten")
        nb = self.ctx.news.blocked(now) if self.ctx.news else None
        if nb:
            return self._reject(rec, f"news blackout: {nb['title']} ({nb['tier']}, {nb['phase']})")
        open_pos = [p for p in self.state.positions.values() if p.status == "open"]
        pb = req.get("playbook") or {}           # playbook book: per-instrument caps + exit profile
        if len(open_pos) >= r["max_open_positions"]:
            return self._reject(rec, "max open positions")
        if sum(p.symbol == sig.symbol for p in open_pos) >= int(pb.get("max_per_symbol", r["max_positions_per_symbol"])):
            return self._reject(rec, "already positioned in symbol")
        # NDQ / US30 move together: one index position at a time for EVERY book, not just playbook entries
        # (Oct 2026 audit F7 — the cap used to depend on the playbook passing its `group` metadata)
        grp = pb.get("group") or {"members": list(r.get("index_group", ["NDQ", "US30", "US2000"])),
                                  "max": int(r.get("index_group_max", 1))}
        if sig.symbol in grp.get("members", []) and \
                sum(p.symbol in grp["members"] and p.side == sig.side for p in open_pos) >= int(grp.get("max", 99)):
            # same direction only: long NDQ + long US30 is one bet at double size; long one + short the other is not
            return self._reject(rec, "index group full (one index position per direction at a time)")
        if pb and any(p.strategy == sig.strategy for p in open_pos):
            return self._reject(rec, "this playbook cell already has a position")
        if sig.stop is None:
            return self._reject(rec, "no stop loss")

        # ── HARD higher-timeframe bias rule (all strategies) + safeguards ──
        gate = await self.bias_gate(sig, req["grade"], now)
        if gate.get("reject"):
            return self._reject(rec, gate["reject"])
        risk_mult = gate["risk_mult"] * (self.ctx.news.risk_mult(now) if self.ctx.news else 1.0)
        risk_mult *= float((req.get("grade") or {}).get("size_mult", 1.0))   # Jev advisory mode: grade → size
        st_ = self.ctx.book.get(sig.strategy) if self.ctx.book is not None else None
        if st_ is not None and (getattr(st_, "meta", None) or {}).get("probation"):   # losing, kept only so the account trades
            risk_mult *= float((self.cfg.get("learner") or {}).get("probation_risk_mult", 0.5))

        ic = self.cfg["instruments"][sig.symbol]
        mult, tick = float(ic["multiplier"]), float(ic["tick_size"])
        mid = self.state.last_prices.get(sig.symbol, sig.entry)
        # size from the side the order fills on (ask for longs, bid for shorts): a fresh broker quote, else the
        # mid ± half the configured spread. Sizing from the mid understates the stop distance by half a spread.
        q = await self.ctx.broker.quote(sig.symbol)
        price = (q[1] if sig.side > 0 else q[0]) if q else mid + sig.side * half_spread(self.cfg, sig.symbol)
        stop = sig.stop
        # enforce minimum stop (noise) using ATR
        a = sig.features.get("atr")
        if a and abs(price - stop) < r["min_stop_atr"] * a:
            stop = price - sig.side * r["min_stop_atr"] * a
        stop = round(round(stop / tick) * tick, 10)
        if (price - stop) * sig.side <= 0:
            return self._reject(rec, "stop on wrong side of price")
        dist = abs(price - stop)
        if dist / price > r["max_stop_pct_of_trade_value"]:
            return self._reject(rec, f"stop {dist/price:.2%} of trade value > {r['max_stop_pct_of_trade_value']:.0%}")
        # spread as a fraction of the risk (Oct 2026 audit F6): one full spread is the round-trip friction. Logged on
        # every entry; with risk.cost_cap_enforce it also blocks entries above risk.cost_cap_r.
        spread = (q[1] - q[0]) if q else 2 * half_spread(self.cfg, sig.symbol)
        cost_r = spread / dist if dist > 0 else 0.0
        cap = float(r.get("cost_cap_r") or 0)
        over_cap = bool(cap) and cost_r > cap
        if over_cap and r.get("cost_cap_enforce", False):
            return self._reject(rec, f"cost {cost_r:.2f}R of the stop (spread {spread:.4g} vs stop {dist:.4g}) > cap {cap:.2f}R")
        equity = self.state.equity or await self.ctx.broker.equity()
        if not equity or equity <= 0:
            return self._reject(rec, "account equity unknown (broker or FX rate unavailable)")
        # risk.main_capital_frac (Dec 14 2026, live): this book is sized on that share of the account (e.g. 0.5);
        # the margin room below still uses the whole account
        risk_ccy = equity * float(r.get("main_capital_frac", 1.0) or 1.0) * r["risk_per_trade_pct"] * risk_mult
        step, min_u = qty_rules(ic)
        # brokers that take a price bound (OANDA priceBound): the fill can be up to `slip` worse than `price`,
        # so size for that worst case and send the bound with the order
        bound = bool(getattr(self.ctx.broker, "price_bound", False))
        slip = float(r.get("max_entry_slippage_frac_of_risk", 0.1)) * dist if bound else 0.0
        qty = min(floor_step(risk_ccy / ((dist + slip) * mult), step), float(ic["max_units"]))
        lots = 0.0 if getattr(self.ctx, "is_shadow", False) else playbook_lots(self.cfg, sig.symbol)
        how = f"{r['risk_per_trade_pct'] * risk_mult:.2%} risk"
        if lots > 0:
            # a fixed lot is exactly that lot: no news / bias / probation size cuts. It is still held to the playbook's
            # risk ceiling (config file) and the total margin budget.
            from .. import risk_controls
            from ..units import lot_units
            cap = risk_controls.ceilings(self.cfg)["playbook"]
            risk_ccy = equity * float(r.get("main_capital_frac", 1.0) or 1.0) * cap
            want = min(floor_step(lots * lot_units(self.cfg, sig.symbol) / mult, step), float(ic["max_units"]))
            qty, how, risk_mult = min(want, floor_step(risk_ccy / ((dist + slip) * mult), step)), f"fixed {lots:g} lot", 1.0
            if qty < want:
                how += f" cut to the {cap:.0%} risk ceiling"
        mpu = margin_per_unit(ic, price)
        if mpu:   # margin-funded brokers (OANDA CFDs): never size past what the account can fund
            room = r.get("max_margin_pct_total", 0.60) * equity - margin_in_use(self.cfg, self.state)
            if not lots:
                room = min(room, r.get("max_margin_pct_per_position", 0.25) * equity)
            if floor_step(room / mpu, step) < qty:
                how += f", cut to the margin room ({margin_note(self.cfg, self.state, ic, price, equity, qty)})"
                qty = max(0.0, floor_step(room / mpu, step))
                if qty < min_u:
                    return self._reject(rec, f"margin: {min_u:g} unit(s) need ${min_u*mpu:,.0f}, only ${max(room,0):,.0f} of margin budget left")
        if qty < min_u:
            return self._reject(rec, f"{min_u:g} unit(s) risk ${min_u*(dist+slip)*mult:,.0f} > budget ${risk_ccy:,.0f}")

        pos = Position(sig.symbol, sig.side, sig.strategy, stop, stop, dist, sig.rr, now,
                       jev_quality=req["grade"]["quality"], jev_confidence=req["grade"]["confidence"],
                       jev_source=req["grade"]["source"], reason=sig.reason,
                       bias_mode=gate["mode"], risk_mult=round(risk_mult, 3))
        pos.meta["sizing"] = how
        pos.meta["m15_live"] = self.m15_tag(sig)                         # shadow tag, never used to decide (Oct 26 2026)
        w = self.m15_wait_tag(sig)                                      # shadow tag, never used to decide (Nov 2 2026)
        if w is not None:
            pos.meta["m15_wait"] = w
            if w:
                pos.log(now, "m15_wait_tag", note="last M15 candle closed against: m15_wait1 would wait one M15 candle")
        if sig.features.get("draw"):
            pos.meta["draw"] = sig.features["draw"]                      # what the setup saw, for the trade chart
        if bound:
            pos.meta["price_bound"] = round(price + sig.side * slip, 10)
        if gate.get("no_pyramid"):
            pos.meta["no_pyramid"] = True
        if pb.get("mgmt") == "scalp":            # scalp exit profile: all out at 1R, no adds, 30-minute max hold
            pos.meta.update(no_pyramid=True, full_exit=True, max_hold=30)
        if gate.get("rr"):
            pos.rr = gate["rr"]
        if pb.get("mgmt") == "trend":            # trend exit profile: first target 2R, no adds, up to 8 hours
            pos.meta.update(no_pyramid=True, max_hold=480)
            pos.rr = max(pos.rr, 2.0)
        if str(pb.get("mgmt", "")).startswith("tp"):   # fixed take-profit: all out at the target (tp1, tp1.5, tp2 …)
            pos.meta.update(no_pyramid=True, full_exit=True)
            pos.rr = float(str(pb["mgmt"])[2:])
        try:
            # a live quote is the fill price; without one the broker (paper/shadow) adds its own half-spread
            # to the mid, so pass the mid (not price) or the spread would be paid twice
            px = await self.ctx.broker.open(pos, qty, price if q else mid)
        except OrderRejected as e:
            return self._reject(rec, f"broker: {e}")
        pos.risk_per_unit = abs(px - pos.initial_stop)
        pos.last_price = px
        qty = pos.open_qty or qty
        # post-fill: a fill worse than planned (no price bound at this broker, or a gap) can push the real
        # initial risk past the budget → cut the excess units now
        tol = float(r.get("post_fill_risk_tolerance", 0.1))
        if pos.risk_per_unit and qty * pos.risk_per_unit * mult > risk_ccy * (1 + tol):
            keep = floor_step(risk_ccy / (pos.risk_per_unit * mult), step)
            cut = round_step(qty - max(keep, min_u), step)
            self.log.warning("%s filled @ %s: risk $%.0f > budget $%.0f → cutting %g of %g units", sig.symbol, px,
                             qty * pos.risk_per_unit * mult, risk_ccy, cut, qty)
            if cut > 0:
                before = pos.closed_qty
                try:
                    await self.ctx.broker.reduce(pos, cut, px)
                    pos.log(now, "risk_trim", qty=cut, why="fill worse than the risk budget allows")
                except OrderRejected as e:
                    pos.log(now, "risk_trim_failed", qty=cut, why=str(e)[:200])
                trimmed = round(pos.closed_qty - before, 9)
                if trimmed > 0 and pos.legs:
                    # the trimmed units never were part of the trade: the initial size (partial size, journal R)
                    # is what's left. Open quantity and the trim's booked cost are unchanged.
                    pos.legs[0].qty = round(pos.legs[0].qty - trimmed, 9)
                    pos.closed_qty = round(pos.closed_qty - trimmed, 9)
            qty = pos.open_qty
        pos.log(now, "entry", price=px, qty=qty, stop=stop, risk_ccy=round(qty * pos.risk_per_unit * mult, 2),
                bias=gate["mode"], bias_score=gate.get("score"), risk_mult=round(risk_mult, 3),
                cost_r=round(cost_r, 3), over_cost_cap=over_cap, m15_live=pos.meta.get("m15_live"), rr=pos.rr)
        self.state.positions[pos.id] = pos
        self.ctx.journal.add_signal(rec | {"action": "taken", "why": f"qty {qty} ({how}), risk ${qty*pos.risk_per_unit*mult:,.0f}, "
                                           f"cost {cost_r:.2f}R" + (f" (over the {cap:.2f}R cap — log only)" if over_cap else "")})
        self.dynamic_review(sig, pos, px, spread, cost_r)
        await self.bus.publish("position_opened", pos)


    def dynamic_review(self, sig: Signal, pos: Position, px: float, spread: float, cost_r: float) -> None:
        """Shadow review gate hook (Oct 26 2026, docs/dynamic_controller.md): hand the entry to the reviewers AFTER it is
        filled and registered, so it can change nothing. Synchronous and cheap (the packet is built here, the model calls
        run as background tasks); it never raises and never waits. Placed after the fill rather than at the m15 tag so
        an order the broker refused is not reviewed (or paid for) and the packet carries the real fill price."""
        rv = getattr(self.ctx, "dyn_review", None)
        if rv is None:
            return
        try:
            rv.submit_entry(sig=sig, pos=pos, price=px, spread=spread, cost_r=cost_r)
        except Exception as e:  # noqa: BLE001 — a review must never stop or delay an entry
            self.log.warning("dynamic review hook: %r", e)

    def m15_wait_tag(self, sig: Signal) -> bool | None:
        """m15_wait1 shadow tag (Nov 2 2026, research/m15_wait): did the last COMPLETED 15m candle close against a 3m/5m
        entry? The rule (wait for the next M15 close) passed its single 2016–2020 judgement narrowly (+0.009R); it is
        only recorded here. None for other timeframes or without bars."""
        m = re.search(r":(\d+)m@", sig.strategy or "")
        if not m or int(m.group(1)) not in (3, 5) or self.ctx.store is None:
            return None
        try:
            b = self.ctx.store.tf(sig.symbol, "15min")
            b = b[b.index + pd.Timedelta("15min") <= pd.Timestamp(sig.ts)]
            if not len(b):
                return None
            o, c = float(b["open"].iloc[-1]), float(b["close"].iloc[-1])
            return bool((c - o) * sig.side < 0)
        except Exception:  # noqa: BLE001 — a tag must never stop an entry
            return None

    def m15_tag(self, sig: Signal) -> bool | None:
        """Shadow tag (Oct 26 2026): is the 15m candle in progress moving against a 3m / 5m entry? Not confirmed on
        2016–2020 (fxagents/mtf_whatif.py), so it is only recorded for the journal and the trade story. None for other
        timeframes or when the minute bars are missing."""
        m = re.search(r":(\d+)m@", sig.strategy or "")
        if not m or int(m.group(1)) not in (3, 5):
            return None
        try:
            return live_m15_against(self.ctx.store.m1(sig.symbol), sig.ts, sig.side, sig.entry)
        except Exception:  # noqa: BLE001 — a tag must never stop an entry
            return None

    async def bias_gate(self, sig: Signal, grade: dict, now) -> dict:
        if getattr(self.ctx, "ignore_bias", False):       # playbook_nobias shadow book (Oct 29 2026): no bias rule at all
            b = self.state.bias_for(sig.symbol) or {}
            sc = b.get("score")
            rel = rule_check(sig.side, sc, self.cfg["bias"]["min_align"]) if sc is not None else "unknown"
            return {"mode": f"ignored:{rel}", "risk_mult": 1.0, "score": sc}   # what the rule would have said, for the split
        bc = self.cfg["bias"]
        sg = bc["safeguards"]
        b = self.state.bias_for(sig.symbol)               # shared reading + THIS book's own loss guard (Oct 26 2026)
        if not b:
            return {"reject": "bias not ready (need hourly history)"}
        stale = bias_stale_reason(b, bc, now)             # stale bias (Oct 26 2026)
        if stale:
            return {"reject": stale}
        if b["suspended"]:
            return {"reject": f"bias suspended after {b['aligned_losses']} aligned losses — waiting for fresh 1H break"}
        mode = rule_check(sig.side, b["score"], bc["min_align"])
        if mode == "aligned":
            if b["in_doubt"]:
                if grade["quality"] < sg["doubt_min_quality"]:
                    return {"reject": f"bias in doubt (Jev audit {b['audit_p']}) and setup grade {grade['quality']:.2f} < {sg['doubt_min_quality']}"}
                return {"mode": "in_doubt", "risk_mult": 0.5, "score": b["score"]}
            return {"mode": "aligned", "risk_mult": 1.0, "score": b["score"]}
        if mode == "neutral":
            if bc.get("neutral_policy", "skip") == "reduced":
                return {"mode": "neutral_reduced", "risk_mult": 0.5, "no_pyramid": True, "score": b["score"]}
            return {"reject": f"bias neutral (score {b['score']:+.2f}: D{b['d']:+d} 4H{b['h4']:+d} 1H{b['h1']:+d})"}
        # counter-bias → only the controlled reversal exception
        if not sg.get("reversal_exception", True):
            return {"reject": f"counter to {b['label']} bias"}
        df = self.ctx.store.tf(sig.symbol, "5min").iloc[-30:]   # last ~2.5h
        raided = []
        if sig.side > 0:
            lo = float(df["low"].min())
            raided += [n for n, lv in (("PDL", b["pdl"]), ("Asia low", b["asia_lo"])) if lv and lo < lv]
        else:
            hi = float(df["high"].max())
            raided += [n for n, lv in (("PDH", b["pdh"]), ("Asia high", b["asia_hi"])) if lv and hi > lv]
        h1_flipped = b["h1"] == sig.side
        if not raided or not h1_flipped:
            return {"reject": f"counter to {b['label']} bias (exception needs raid {'✓' if raided else '✗'} + 1H shift {'✓' if h1_flipped else '✗'})"}
        res = await self.ctx.jev.reversal({"symbol": sig.symbol, "strategy": sig.strategy,
                                           "side": "LONG" if sig.side > 0 else "SHORT", "bias_label": b["label"],
                                           "raided": ", ".join(raided), "h1_flipped": h1_flipped, "pd_pos": b.get("pd_pos"),
                                           "setup_grade": grade["quality"]})
        if res.get("fallback") and self.cfg["jev"].get("fallback_blocks", True):
            # the stand-in rates every raid + 1H shift at 0.72, above the 0.7 bar — it must not open a counter-bias trade
            return {"reject": "counter-bias reversal needs Jev, and Jev didn't answer (fallback, flagged)"}
        if res["prob"] < sg["reversal_min_jev"]:
            return {"reject": f"counter-bias reversal not confirmed by Jev ({res['prob']:.2f})"}
        return {"mode": "reversal_exception", "risk_mult": sg["reversal_risk_mult"], "no_pyramid": True,
                "rr": 1.0, "score": b["score"]}


# ─────────────────────────────────────────────────────────────────────────────
class PositionManagerAgent(Agent):
    """1:1 first target → bank a partial and move the stop into profit → pyramid adds (Jev-confirmed,
    never risking open profit) with a stepped trailing stop → flatten at session end."""
    name = "position_manager"

    def start(self):
        super().start()
        self.bus.subscribe("bar_1m", self.on_bar)
        self.bus.subscribe("stop_filled", self.on_stop)
        self.bus.subscribe("flatten_all", self.on_flatten_all)
        self.bus.subscribe("flatten_symbol", self.on_flatten_symbol)
        self.bus.subscribe("pre_news", self.on_pre_news)
        self.bus.subscribe("position_opened", self.on_opened)
        self.bus.subscribe("manual", self.on_manual)
        self.m = self.cfg["management"]

    async def on_opened(self, pos: Position):
        """Brokers that can hold a resting target (OANDA, audit F5): put the first target at the broker now, so it
        fills at the level instead of as a market order after a candle touched it. Books with their own
        management (external_mgmt) place their own."""
        place = getattr(self.ctx.broker, "place_target", None)
        if place is None or pos.meta.get("external_mgmt") or pos.meta.get("tp") or pos.status != "open":
            return
        full = not self.m["pyramid"]["enabled"] or pos.meta.get("full_exit")
        if full:
            qty = pos.open_qty
        else:
            step, min_u = qty_rules(self.cfg["instruments"][pos.symbol])
            qty = floor_step(pos.initial_qty * self.m["partial_at_target"], step)
            if qty < min_u:
                return
        try:
            await place(pos, self.lvl(pos, 1), qty, "full" if full else "1")
        except Exception as e:  # noqa: BLE001 — a missing resting target only means the old market-after-touch exit
            self.log.warning("%s: resting target not placed: %s", pos.symbol, e)

    def lvl(self, pos: Position, step: int) -> float:
        r = pos.rr + (step - 1) * self.m["trail_step_r"]
        return pos.entry + pos.side * r * pos.risk_per_unit

    def stop_after(self, pos: Position, step: int) -> float:
        base = 0.0 if step == 1 else pos.rr + (step - 2) * self.m["trail_step_r"]
        return pos.entry + pos.side * (base + self.m["lock_r"]) * pos.risk_per_unit

    async def on_bar(self, bar: Bar):
        self.beat()
        for pos in [p for p in self.state.positions.values() if p.symbol == bar.symbol and p.status == "open"]:
            await self.manage(pos, bar)

    async def manage(self, pos: Position, bar: Bar):
        broker, now = self.ctx.broker, self.now()
        mult = float(self.cfg["instruments"][pos.symbol]["multiplier"])
        hi = bar.high if pos.side > 0 else bar.low
        lo = bar.low if pos.side > 0 else bar.high
        pos.last_price = bar.close
        new_best = pos.r_now(hi) > pos.mfe_r
        if new_best or "best_ts" not in pos.meta:
            pos.meta["best_ts"] = now.isoformat()          # when the trade last made a new best price
        pos.mfe_r = max(pos.mfe_r, pos.r_now(hi))
        pos.mae_r = min(pos.mae_r, pos.r_now(lo))

        # 0) an earlier close (flatten, pre-news, target, time exit …) failed at the broker → retry it every bar
        if pos.meta.get("pending_close"):
            return await self.close(pos, bar.close, pos.meta["pending_close"])

        # 1) time exits (day trading)
        s = self.cfg["sessions"]
        mins = now.hour * 60 + now.minute
        held = (now - pos.opened_ts).total_seconds() / 60
        max_hold = float(pos.meta.get("max_hold", s["max_hold_minutes"]))
        if not pos.meta.get("hold_overnight") and ((_hm(s["flatten_at"]) <= mins < 17 * 60) or held >= max_hold):
            return await self.close(pos, bar.close, "session_flat" if held < max_hold else "max_hold")
        if pos.meta.get("external_mgmt"):
            return              # its own trader manages stops (e.g. the h1_vol_trend book); time exits still apply

        # 2) target steps. A step only counts (pos.stage) once its partial and its stop move went through at the
        #    broker; a step whose level was hit but whose action failed stays pending in meta["step_hit"] and is
        #    retried on the next bar, even if price has come back below the level.
        while (hi - self.lvl(pos, pos.stage + 1)) * pos.side >= 0 or pos.meta.get("step_hit", 0) > pos.stage:
            nxt = pos.stage + 1
            pos.meta["step_hit"] = max(pos.meta.get("step_hit", 0), nxt)
            level = self.lvl(pos, nxt)
            if nxt == 1:
                pos.meta.setdefault("t1", bar.ts.isoformat())     # runner rules only use structure formed after this
                if not self.m["pyramid"]["enabled"] or pos.meta.get("full_exit"):
                    pos.stage = nxt
                    if not await self.close(pos, level, "target", limit=True):
                        pos.stage = nxt - 1                    # still open → the pending step retries next bar
                    return
                step, min_u = qty_rules(self.cfg["instruments"][pos.symbol])
                part = floor_step(pos.initial_qty * self.m["partial_at_target"], step)
                if part >= min_u and not pos.partial_done:
                    done = float(pos.meta.get("partial_got", 0.0))     # booked by an earlier attempt that failed midway
                    before = pos.closed_qty
                    try:
                        px = await broker.reduce(pos, round_step(part - done, step), bar.close, limit=level)
                    except OrderRejected as e:
                        pos.meta["partial_got"] = done + pos.closed_qty - before
                        pos.log(now, "partial_failed", why=str(e)[:200])
                        self.log.warning("%s partial failed (retry next bar): %s", pos.symbol, e)
                        return
                    if pos.status != "open":
                        return              # closed meanwhile (flatten supervisor, stop): nothing was banked
                    if px is None and (pos.meta.get("tp") or {}).get("1"):
                        return              # the resting target at the broker hasn't filled yet: checked next bar
                    if px is None or pos.closed_qty - before <= 1e-9:
                        pos.log(now, "partial_noop", why="broker reduced nothing")
                        return              # nothing filled → not banked; the pending step retries next bar
                    pos.partial_done = True
                    pos.meta.pop("partial_got", None)
                    pos.log(now, "partial", price=px, qty=part, r=pos.rr, level=round(level, 6))   # level: fill slippage audit
                    await self.bus.publish("position_updated", {"position": pos, "event": "partial",
                                                                "msg": f"banked {part} @ {px} (+{pos.rr:g}R)"})
            new_stop = self.stop_after(pos, nxt)
            if (new_stop - pos.stop) * pos.side > 0:
                try:
                    await broker.move_stop(pos, new_stop)
                except OrderRejected as e:
                    pos.log(now, "stop_move_failed", why=str(e)[:200], stage=nxt)
                    self.log.warning("%s stop move failed (retry next bar): %s", pos.symbol, e)
                    return
                if pos.status != "open":
                    return
                pos.log(now, "stop_moved", stop=pos.stop, stage=nxt)
                await self.bus.publish("position_updated", {"position": pos, "event": "stop_to_profit",
                                                            "msg": f"stop → {pos.stop} (locks +{pos.r_now(pos.stop):.2f}R)"})
            pos.stage = nxt
            if ((self.m.get("runner") or {}).get("add_mode", "step")) in ("step", "both"):
                await self.maybe_pyramid(pos, level, mult, bar)
            if pos.status != "open":
                return

        # 3) runner rules after the first target (management.trail_gap_r / management.runner); each only
        #    ratchets the stop toward profit and is re-sent on a ≥0.1R improvement
        if pos.stage >= 1 and pos.risk_per_unit:
            run = self.m.get("runner") or {}
            # runner target (Nov 9 2026): the rest of the trade closes once price reaches target_r (never below the
            # first target + one step: a 2R trend target runs to 3R). Same rule as research.simulate_live.
            tr = float(run.get("target_r", 0) or 0)
            if tr > 0:
                tgt = pos.entry + pos.side * max(tr, pos.rr + self.m["trail_step_r"]) * pos.risk_per_unit
                pos.meta["runner_target"] = tgt                  # shown on the dashboard's position card
                if (hi - tgt) * pos.side >= 0:
                    return await self.close(pos, tgt, "runner_target", limit=True)
            gap = float(self.m.get("trail_gap_r", 0) or 0)
            cands = []
            if gap > 0:
                cands.append(("trail", pos.mfe_r - gap))
            stall = float(run.get("stall_minutes", 0) or 0)
            if stall > 0:
                idle = (now - pd.Timestamp(pos.meta["best_ts"])).total_seconds() / 60
                if idle >= stall:
                    cands.append((f"stalled {idle:.0f} min", pos.mfe_r - float(run.get("stall_gap_r") or 0.5)))
            add_mode = run.get("add_mode", "step")
            piv = self.last_pivot(pos) if (run.get("structure_trail") or add_mode in ("structure", "both")) else None
            if add_mode in ("structure", "both") and piv is not None:
                # structure add: a fresh higher low (lower high) after the first target arms it; the next new best
                # price adds — the trend has pulled back, held, and resumed
                seen = pos.meta.get("piv_seen")
                if seen is None or (piv - seen) * pos.side > 0:
                    pos.meta["piv_seen"], pos.meta["armed"] = piv, True
                if pos.meta.get("armed") and new_best:
                    pos.meta["armed"] = False
                    await self.maybe_pyramid(pos, bar.close, mult, bar, structure=True)
                    if pos.status != "open":
                        return
            if run.get("structure_trail"):
                if piv is not None:
                    cands.append(("higher low" if pos.side > 0 else "lower high",
                                  pos.r_now(piv - pos.side * self.half_spread(pos.symbol))
                                  - float(run.get("struct_buf_r") or 0.1)))
            if cands:
                why, best_r = max(cands, key=lambda c: c[1])
                new_stop = pos.entry + pos.side * best_r * pos.risk_per_unit
                if (new_stop - pos.stop) * pos.side >= 0.1 * pos.risk_per_unit:
                    # the stop triggers on the bid (longs) / ask (shorts): if that's already through, exit now
                    far = bar.close - pos.side * self.half_spread(pos.symbol)
                    if (far - new_stop) * pos.side <= 0.02 * pos.risk_per_unit:
                        return await self.close(pos, bar.close, "trail_stop")
                    try:
                        await broker.move_stop(pos, new_stop)
                    except OrderRejected as e:
                        pos.log(now, "stop_move_failed", why=str(e)[:200])
                        return
                    if pos.status != "open":
                        return
                    pos.log(now, "stop_moved", stop=pos.stop, stage=pos.stage, why=why)
                    await self.bus.publish("position_updated", {"position": pos, "event": "stop_to_profit",
                                                                "msg": f"stop → {pos.stop} ({why}; locks +{pos.r_now(pos.stop):.2f}R)"})

    def half_spread(self, sym: str) -> float:
        return half_spread(self.cfg, sym)

    def last_pivot(self, pos: Position) -> float | None:
        """Highest confirmed 1-minute swing low (longs; lowest swing high for shorts) in the rising chain of
        pivots CONFIRMED after the first target was hit — pivot half-width = the entry timeframe in minutes.
        Same rule as research.simulate_live."""
        if "t1" not in pos.meta:
            return None
        tf = pos.strategy.split(":")[1].split("@")[0] if ":" in pos.strategy else "5m"
        try:
            k = int((self.m.get("runner") or {}).get("struct_k") or pd.Timedelta(tf.replace("m", "min")).total_seconds() // 60)
        except ValueError:
            k = 5
        df = self.ctx.store.tf(pos.symbol, "1min")
        df = df[df.index >= tfloor(pd.Timestamp(pos.opened_ts), "1min")]
        if len(df) < 2 * k + 1:
            return None
        x = (df["low"] if pos.side > 0 else -df["high"]).to_numpy(float)
        t1 = pd.Timestamp(pos.meta["t1"])
        last = None
        for p in range(k, len(x) - k):
            if df.index[p + k] >= t1 and x[p] <= x[p - k:p + k + 1].min() and (last is None or x[p] > last):
                last = x[p]
        return None if last is None else (last if pos.side > 0 else -last)

    async def maybe_pyramid(self, pos: Position, level: float, mult: float, bar: Bar, structure: bool = False):
        pc = self.m["pyramid"]
        if not pc["enabled"] or pos.adds >= pc["max_adds"] or not self.state.trading_enabled or pos.meta.get("no_pyramid") \
                or pos.status != "open" or self.state.entries_blocked:
            return
        if not structure and pos.stage < int(pc.get("from_step", 1)):
            return          # e.g. from_step 2: no add right after banking the first partial
        if self.ctx.news and self.ctx.news.blocked(self.now()):
            return  # never add into a news release
        step, min_u = qty_rules(self.cfg["instruments"][pos.symbol])
        add_qty = max(min_u, round_step(pos.initial_qty * pc["add_size_frac"], step))
        # hard ceiling on units
        if pos.open_qty + add_qty > float(self.cfg["instruments"][pos.symbol]["max_units"]):
            return
        # worst case if stopped right after adding must stay ≥ 0 (never turn a winner into a loser)
        new_avg = (pos.avg_entry * pos.open_qty + level * add_qty) / (pos.open_qty + add_qty)
        open_after = pos.open_qty + add_qty
        worst = pos.realized + (pos.stop - new_avg) * pos.side * open_after * mult \
            - self.ctx.broker.commission(pos.symbol, add_qty + open_after)
        if pc.get("never_risk_open_profit", True) and worst < 0:
            pos.log(self.now(), "pyramid_skipped", why="would risk open profit", worst=round(worst, 2))
            return
        if pc["require_continuation"]:
            df = self.ctx.store.tf(pos.symbol, "5min").iloc[-300:]
            c = Strategy.context(df) if len(df) > 60 else None
            mom = 0
            if c is not None:
                mom = int(np.sign(df["close"].iloc[-1] - c["ema50"][-1]) == pos.side and np.sign(c["macd_hist"][-1]) == pos.side)
            res = await self.ctx.jev.continuation({
                "symbol": pos.symbol, "side": "LONG" if pos.side > 0 else "SHORT", "strategy": pos.strategy,
                "r_now": round(pos.r_now(bar.close), 2), "stage": pos.stage, "stop_locked_r": round(pos.r_now(pos.stop), 2),
                "momentum_aligned": mom, "adx": round(float(c["adx"][-1]), 1) if c is not None else None,
                "news_next_hours": self.ctx.news.brief(self.now(), 2) if self.ctx.news else [],
                "recent_bars_5m": df.iloc[-8:][["open", "high", "low", "close"]].round(4).to_dict("split")["data"]})
            if res.get("fallback") and self.cfg["jev"].get("fallback_blocks", True):
                pos.log(self.now(), "pyramid_skipped", why="Jev didn't answer (fallback, flagged)")
                return
            if res["prob"] < pc["min_continuation_prob"]:
                pos.log(self.now(), "pyramid_skipped", why=f"continuation {res['prob']:.2f}")
                return
            if pos.status != "open" or self.state.entries_blocked:
                return              # closed / session flatten started during the Jev call
        mpu = margin_per_unit(self.cfg["instruments"][pos.symbol], bar.close)
        if mpu:
            eq = self.state.equity or 0.0
            if margin_in_use(self.cfg, self.state) + add_qty * mpu > self.cfg["risk"].get("max_margin_pct_total", 0.60) * eq:
                pos.log(self.now(), "pyramid_skipped", why="margin budget")
                return
        try:
            px = await self.ctx.broker.add(pos, add_qty, bar.close)
        except OrderRejected as e:
            pos.log(self.now(), "pyramid_skipped", why=f"broker: {e}")
            return
        pos.adds += 1
        pos.log(self.now(), "pyramid", price=px, qty=add_qty, stop=pos.stop, worst_case=round(worst, 2))
        await self.bus.publish("position_updated", {"position": pos, "event": "pyramid",
                                                    "msg": f"added {add_qty} @ {px}; worst case +${worst:,.0f}"})

    async def close(self, pos: Position, price: float, reason: str, limit: bool = False) -> bool:
        try:
            px = await self.ctx.broker.close(pos, price, limit=price if limit else None)
        except OrderRejected as e:
            # whatever did fill is already booked by the broker; the position stays open and every following
            # bar retries the close with this reason (meta["pending_close"]), as does the flatten supervisor
            pos.meta["pending_close"] = reason
            pos.log(self.now(), "close_failed", why=str(e)[:200], reason=reason)
            self.log.warning("%s close (%s) failed, will retry: %s", pos.symbol, reason, e)
            return False
        if px is None and limit:
            return False                             # a resting target that hasn't filled yet: retried next bar
        pos.meta.pop("pending_close", None)
        if limit and not any(e.get("kind") == "limit_exit" and e.get("resting") for e in pos.events[-3:]):
            pos.log(self.now(), "limit_exit", level=round(price, 6), price=px, reason=reason)   # market after a touch
        await self.finalize(pos, px, reason)
        return True

    async def finalize(self, pos: Position, px: float, reason: str):
        if pos.status == "closed":
            return
        pos.status, pos.exit_reason, pos.closed_ts = "closed", reason, self.now()
        pos.last_price = px
        pos.log(pos.closed_ts, "exit", price=px, reason=reason, realized=round(pos.realized, 2))
        self.state.realized_today += pos.realized
        self.state.positions.pop(pos.id, None)
        await self.bus.publish("position_closed", {"position": pos, "price": px})

    async def on_stop(self, ev):
        pos: Position = ev["position"]
        reason = ev.get("reason") or ("stop" if pos.stage == 0 else ("breakeven_plus_stop" if pos.stage == 1 else "trail_stop"))
        await self.finalize(pos, ev["price"], reason)

    async def on_pre_news(self, ev):
        """Just before a release: protect winners (stop to breakeven+), close everything else.
        Paper books that run a frozen rule with its own exits (external_mgmt: C10, gold breakout, H1 trend, EMA/RSI,
        daily RSI2) are left alone: their tested rules hold through news, and the paper record must match the test
        (Nov 9 2026, Astra exit review). On the practice account the safety exit still applies to every trade."""
        paper = getattr(self.ctx, "book_key", None) not in (None, "live")
        for pos in list(self.state.positions.values()):
            if paper and pos.meta.get("external_mgmt"):
                pos.log(self.now(), "pre_news_skipped", event=ev.get("event"), why="frozen rule book: holds through news")
                continue
            px = self.state.last_prices.get(pos.symbol, pos.entry)
            if ev["action"] == "protect" and pos.r_now(px) > self.m["lock_r"] + 0.05:
                be = pos.entry + pos.side * self.m["lock_r"] * pos.risk_per_unit
                if (be - pos.stop) * pos.side > 0:
                    await self.ctx.broker.move_stop(pos, be)
                    pos.log(self.now(), "stop_moved", stop=pos.stop, stage=pos.stage, why=f"pre-news {ev['event']}")
                    await self.bus.publish("position_updated", {"position": pos, "event": "stop_to_profit",
                                                                "msg": f"pre-news ({ev['event']}): stop → {pos.stop}"})
            else:
                await self.close(pos, px, f"pre-news: {ev['event']}")

    async def on_manual(self, ev: dict):
        """Owner actions from the dashboard (Oct 31 2026), routed through here like every other exit so the broker
        rules still apply. ev = {action: close | breakeven | stop | partial, id, price?, frac?, by}. The outcome is
        written back into ev["result"] = {ok, msg}. Stops still only move toward profit and must stay on the
        protective side of the current price; a partial must leave something open."""
        pos = self.state.positions.get(str(ev.get("id") or ""))
        act, by = ev.get("action"), str(ev.get("by") or "dashboard")[:40]
        res = ev.setdefault("result", {"ok": False, "msg": ""})
        if pos is None or pos.status != "open":
            res["msg"] = "no such open position"
            return
        now = self.now()
        px = float(self.state.last_prices.get(pos.symbol, pos.last_price or pos.entry))
        far = px - pos.side * self.half_spread(pos.symbol)          # where a stop would trigger right now
        try:
            if act == "close":
                ok = await self.close(pos, px, f"manual close ({by})")
                res.update(ok=ok, msg="closed" if ok else "close sent; OANDA hasn't confirmed — retrying every bar")
                return
            if act in ("breakeven", "stop"):
                new = (pos.entry + pos.side * self.m["lock_r"] * pos.risk_per_unit) if act == "breakeven" else float(ev["price"])
                new = self.ctx.broker.round_px(pos.symbol, new)
                if (new - pos.stop) * pos.side <= 0:
                    res["msg"] = "a stop may only move toward profit"
                    return
                if (far - new) * pos.side <= 0:
                    res["msg"] = "price is already through that level — close the trade instead"
                    return
                await self.ctx.broker.move_stop(pos, new)
                pos.log(now, "stop_moved", stop=pos.stop, why=f"manual {act} ({by})")
                await self.bus.publish("position_updated", {"position": pos, "event": "manual_stop",
                                                            "msg": f"stop → {pos.stop} (by hand, {by})"})
                res.update(ok=True, msg=f"stop → {pos.stop}")
                return
            if act == "partial":
                frac = float(ev.get("frac") or 0)
                step, min_u = qty_rules(self.cfg["instruments"][pos.symbol])
                qty = floor_step(pos.open_qty * frac, step)
                if not 0 < frac < 1 or qty < min_u or qty >= pos.open_qty:
                    res["msg"] = "that share is too small, or would close the whole trade (use Close)"
                    return
                before = pos.closed_qty
                fill = await self.ctx.broker.reduce(pos, qty, px)
                got = pos.closed_qty - before
                if fill is None or got <= 1e-9:
                    res["msg"] = "nothing was closed at OANDA"
                    return
                pos.log(now, "partial", price=fill, qty=got, why=f"manual ({by})")
                await self.bus.publish("position_updated", {"position": pos, "event": "manual_partial", "frac": frac,
                                                            "msg": f"banked {got:g} @ {fill} by hand ({by})"})
                res.update(ok=True, msg=f"closed {got:g} @ {fill}")
                return
            res["msg"] = "unknown action"
        except OrderRejected as e:
            res["msg"] = str(e)[:200]

    async def on_flatten_all(self, why):
        for pos in list(self.state.positions.values()):
            await self.close(pos, self.state.last_prices.get(pos.symbol, pos.entry), f"flatten: {why}")

    async def on_flatten_symbol(self, ev):
        for pos in [p for p in list(self.state.positions.values()) if p.symbol == ev["symbol"]]:
            await self.close(pos, self.state.last_prices.get(pos.symbol, pos.entry), f"flatten: {ev.get('why')}")


# ─────────────────────────────────────────────────────────────────────────────
def account_block(cfg, state, sym: str, side: int) -> str:
    """The practice account's limits that apply to a frozen rule trading on the account (C10, gold breakout, gold H1
    trend): entries blocked / hold, watch-only instrument, max open positions, one position per symbol, and the
    one-index-per-direction cap. Returns why it is blocked, or ""."""
    r = cfg["risk"]
    if getattr(state, "entries_blocked", ""):
        return f"entries blocked: {state.entries_blocked}"
    if getattr(state, "hold", ""):
        return state.hold
    if cfg["instruments"].get(sym, {}).get("trade", True) is False:
        return f"instrument off: {sym} is watch-only (trade: false)"
    open_pos = [p for p in state.positions.values() if p.status == "open"]
    if len(open_pos) >= r["max_open_positions"]:
        return "max open positions"
    if sum(p.symbol == sym for p in open_pos) >= r["max_positions_per_symbol"]:
        return "already positioned in symbol"
    grp = list(r.get("index_group", ["NDQ", "US30", "US2000"]))
    if sym in grp and sum(p.symbol in grp and p.side == side for p in open_pos) >= int(r.get("index_group_max", 1)):
        return "index group full (one index position per direction at a time)"
    return ""


def account_margin_cap(cfg, state, ic: dict, price: float, equity: float, qty: float, step: float,
                       fixed: bool = False) -> float:
    """Cut a frozen rule's account order to the per-position and total margin budgets. A lot size the owner fixed
    (`fixed`) is his own per-position choice, so only the total budget cuts it (Dec 21 2026)."""
    r = cfg["risk"]
    mpu = margin_per_unit(ic, price)
    if not mpu:
        return qty
    room = r.get("max_margin_pct_total", 0.60) * equity - margin_in_use(cfg, state)
    if not fixed:
        room = min(room, r.get("max_margin_pct_per_position", 0.25) * equity)
    return min(qty, max(0.0, floor_step(room / mpu, step)))


# ─────────────────────────────────────────────────────────────────────────────
class FlattenSupervisor(Agent):
    """Session-end guard on the WALL clock, independent of new bars and of the bus handler chain (which a
    slow Jev call can hold up). From flatten_at − sessions.flatten_buffer_s it blocks new entries, closes every
    position at the last known price, closes anything else the broker still holds on our instruments,
    retries every few seconds and verifies the broker is flat. Still not flat at flatten_at → error alert.
    Paper/live only: sim and replays run on a simulated clock (their bar_1m time exit covers them)."""
    name = "flatten_supervisor"

    def __init__(self, ctx, manager: PositionManagerAgent) -> None:
        super().__init__(ctx)
        self.pm = manager
        self.task: asyncio.Task | None = None
        self.period = 5.0
        self.clock = lambda: pd.Timestamp.now(tz=self.cfg["timezone"])     # real time, injectable for tests
        self.flat_day = self.alert_day = None

    def start(self):
        super().start()
        if self.cfg["mode"] in ("paper", "live") and not self.cfg.get("replay"):
            try:
                self.task = asyncio.get_running_loop().create_task(self.run())
            except RuntimeError:          # no event loop (built outside asyncio): nothing to schedule
                self.task = None

    async def run(self):
        while True:
            try:
                await self.tick(self.clock())
            except Exception:  # noqa: BLE001 — the guard must never die
                self.log.exception("flatten supervisor tick failed")
            await asyncio.sleep(self.period)

    def _held(self, pos: dict[str, float]) -> dict[str, float]:
        return {k: v for k, v in pos.items() if v and k in self.cfg["instruments"]}

    async def tick(self, now: pd.Timestamp) -> bool | None:
        """None outside the flatten window, else True once the broker is verified flat."""
        self.beat()
        s = self.cfg["sessions"]
        fa = _hm(s["flatten_at"]) * 60
        label = s["flatten_at"]
        sec = now.hour * 3600 + now.minute * 60 + now.second
        # Dec 16 2026: on a holiday early close (market_calendar) everything is flat 2 minutes before the earliest stop,
        # and new entries stop 30 minutes before it — a position can't be closed once the market has stopped
        from ..market_calendar import close_minute, stale
        early = close_minute(now.date())
        if early is not None and early > 0 and (early - 2) * 60 < fa:
            fa = (early - 2) * 60
            label = f"{(early - 2) // 60}:{(early - 2) % 60:02d} (holiday early close)"
            if (early - 30) * 60 <= sec < fa - float(s.get("flatten_buffer_s", 60)):
                self.state.entries_blocked = f"session flatten soon: market stops early today at {early // 60}:{early % 60:02d}"
                return None
        if stale(now.date()) and self.alert_day != ("stale", now.date()):
            self.alert_day = ("stale", now.date())
            self.state.alert("warn", "holiday calendar (fxagents/market_calendar.py) has expired — update it")
        if not (fa - float(s.get("flatten_buffer_s", 60)) <= sec < 17 * 3600):
            if self.state.entries_blocked.startswith("session flatten"):
                self.state.entries_blocked = ""
            return None
        self.state.entries_blocked = f"session flatten at {label}"
        day = now.date()
        if self.flat_day == day:
            return True
        for pos in [p for p in list(self.state.positions.values()) if p.status == "open"]:
            try:
                await self.pm.close(pos, self.state.last_prices.get(pos.symbol, pos.last_price or pos.entry), "session_flat")
            except Exception as e:  # noqa: BLE001
                self.log.warning("%s session close failed: %s", pos.symbol, e)
        why = ""
        try:
            held = self._held(await self.ctx.broker.broker_positions())
            for sym, q in held.items():
                if not any(p.symbol == sym for p in self.state.positions.values()):
                    await self.ctx.broker.flatten_orphan(sym, q)     # not (or no longer) ours → close it too
            held = self._held(await self.ctx.broker.broker_positions())
            if held:
                why = "broker still holds " + ", ".join(f"{k} {v:+g}" for k, v in held.items())
        except Exception as e:  # noqa: BLE001
            why = f"could not verify at the broker: {e}"
        if not why and not any(p.status == "open" for p in self.state.positions.values()):
            self.flat_day = day
            self.log.info("flat for the session (%s)", now.strftime("%H:%M:%S"))
            return True
        if sec >= fa and self.alert_day != day:
            self.alert_day = day
            msg = f"NOT FLAT at {label}: {why or 'positions still open'} — still retrying every {self.period:g}s"
            self.state.alert("error", msg)
            await self.bus.publish("alert", {"msg": msg, "event": "kill_switch", "title": "⚠ FX-Agents"})
        return False


def book_lots(src: dict | None) -> float:
    """The owner's fixed lot size for an account book (`<book>_account.lots`), 0 = size by risk."""
    try:
        return max(0.0, float((src or {}).get("lots") or 0))
    except (TypeError, ValueError):
        return 0.0


def margin_note(cfg, state, ic: dict, price: float, equity: float, qty: float) -> str:
    """What the wanted size needs in margin and what the total budget has left, in plain words (USD)."""
    room = cfg["risk"].get("max_margin_pct_total", 0.60) * equity - margin_in_use(cfg, state)
    return f"{qty:g} units need ${qty * margin_per_unit(ic, price):,.0f}, ${max(0.0, room):,.0f} free"


def playbook_lots(cfg, sym: str) -> float:
    """The owner's fixed lot size for playbook trades (Dec 21 2026): gold only, `risk.playbook_gold_lots`; 0 = by risk."""
    return book_lots({"lots": (cfg.get("risk") or {}).get("playbook_gold_lots")}) if sym == "XAUUSD" else 0.0


def book_qty(cfg, state, src: dict | None, ic: dict, sym: str, price: float, equity: float, dist: float,
             risk_pct: float, step: float, on_account: bool) -> tuple[float, str]:
    """Order size for a rule book (Dec 16 2026, Sam: fixed lots on the live account).
    - `lots` set on the account book: that many lots (lots × lot units ÷ multiplier), but never more than the book's
      risk ceiling (`live_app.ceilings.rules` × equity at the stop) — a fixed lot can't get round the ceiling;
    - otherwise: `risk_pct` of equity at the stop, as before.
    Then the instrument's max units and, on the account, the margin budgets. Returns (units, how it was sized)."""
    from .. import risk_controls
    from ..units import lot_units
    mult = float(ic.get("multiplier", 1) or 1)
    if dist <= 0:
        return 0.0, "no stop distance"
    lots = book_lots(src) if on_account else 0.0
    if lots > 0:
        qty, how = floor_step(lots * lot_units(cfg, sym) / mult, step), f"fixed {lots:g} lot"
        cap = risk_controls.ceilings(cfg)["rules"]
        top = floor_step(equity * cap / (dist * mult), step)
        if qty > top:
            qty, how = top, f"fixed {lots:g} lot cut to the {cap:.0%} risk ceiling"
    else:
        qty, how = floor_step(equity * risk_pct / (dist * mult), step), f"{risk_pct:.2%} risk"
    qty = min(qty, float(ic.get("max_units", qty) or qty))
    if on_account and qty > 0:
        cut = account_margin_cap(cfg, state, ic, price, equity, qty, step, fixed=lots > 0)
        if cut < qty:
            how += f", cut to the margin room ({margin_note(cfg, state, ic, price, equity, qty)})"
            qty = cut
    return qty, how
