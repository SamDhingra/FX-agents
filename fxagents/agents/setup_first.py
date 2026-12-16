"""Setup-first selection, and the shadow book that runs it next to the real one.

Setup-first: at every 5m/15m close, scan EVERY live strategy (not just this hour's pick). Each setup
that forms becomes a candidate. Cheap hard gates first (entry window, news blackout, open positions,
HTF bias rule); only survivors are graded by Jev, with extra context: how this setup has done at this
hour historically (shrunk toward its overall record) and how it has done on today's bars so far.
The best-graded candidate that clears the gate is sent to Risk; if Risk refuses it, the next one is
tried. The hourly ranking is still passed to Jev as context, but it no longer decides what is seen.

Shadow book: a second, fully separate set of agents (own bus, state, journal, virtual broker) that
receives the same live bars and makes its own decisions with the OTHER selection mode. It never sends
orders: positions are virtual (filled at the live price ± an estimated half-spread) and are managed by
the same PositionManager rules. Its journal is a separate SQLite file, so the dashboard can show
Live vs Shadow side by side.
"""
from __future__ import annotations

import copy

import logging
from pathlib import Path

import pandas as pd

from ..bias import rule_check
from ..broker import PaperBroker
from ..indicators import in_windows
from ..journal import Journal
from ..models import Bar, Signal
from ..sim import Mgmt, backtest
from ..state import LiveState
from ..strategies import Strategy
from .core import Agent, Ctx
from .ops import JournalAgent, MonitorAgent
from .trading import PositionManagerAgent, RiskAgent, TraderAgent, _hm, jev_gate, jev_gate_why

log = logging.getLogger("shadow")


class SetupFirstTrader(TraderAgent):
    """Scans every live strategy on each entry-TF close and trades the best Jev-graded setup."""
    name = "trader"

    def start(self):
        super().start()
        sf = self.cfg.get("setup_first", {}) or {}
        self.max_graded = int(sf.get("max_graded_per_bar", 3))
        self.today_ctx = bool(sf.get("today_context", True))

    # --- cheap gates (no Jev call) -------------------------------------------------
    def precheck(self, sig: Signal) -> str | None:
        now = self.now()
        s, r = self.cfg["sessions"], self.cfg["risk"]
        if not self.state.trading_enabled:
            return f"trading halted: {self.state.halt_reason}"
        if not in_windows(now, s["entry_windows"]):
            return "outside entry windows"
        if now.hour * 60 + now.minute >= _hm(s["flatten_at"]) - 20 and now.hour < 17:
            return "too close to session flatten"
        nb = self.ctx.news.blocked(now) if self.ctx.news else None
        if nb:
            return f"news blackout: {nb['title']}"
        open_pos = [p for p in self.state.positions.values() if p.status == "open"]
        if len(open_pos) >= r["max_open_positions"]:
            return "max open positions"
        if sum(p.symbol == sig.symbol for p in open_pos) >= r["max_positions_per_symbol"]:
            return "already positioned in symbol"
        return self.bias_precheck(sig)

    def hour_prior(self, sym: str, sid: str, hour: int) -> dict:
        s = self.state.strategy_stats.get(sym, {}).get(sid)
        if not s:
            return {"n": 0, "exp": 0.0, "shrunk_exp": 0.0}
        h = s["by_hour"].get(hour, {"n": 0, "exp": 0.0, "win": 0.0})
        k = self.cfg["selector"]["hour_shrinkage_k"]
        shrunk = (h["n"] * h["exp"] + k * s["expectancy"]) / (h["n"] + k)
        return {"n": h["n"], "exp": round(h["exp"], 3), "win": round(h.get("win", 0.0), 3),
                "overall_n": s["n"], "overall_exp": round(s["expectancy"], 3), "shrunk_exp": round(shrunk, 3)}

    def history_prior(self, sym: str, sid: str, hour: int) -> dict | None:
        h = getattr(self.ctx, "setup_map", None)
        if h is None or h.map is None:
            return None
        return h.map.prior(sym, sid, hour, int(self.now().dayofweek))

    def today_form(self, st: Strategy, df: pd.DataFrame, ctx: dict, tf_min: int) -> dict:
        """How this setup has played out on today's bars so far (backtest of today only)."""
        try:
            now = self.now()
            day_start = (now - pd.Timedelta(hours=17)).normalize() + pd.Timedelta(hours=17)   # 17:00 NY roll
            idx = df.index + pd.Timedelta(minutes=tf_min)
            start_i = int((idx < day_start).sum())
            if start_i >= len(df) - 1:
                return {"n": 0}
            s = self.cfg["sessions"]
            tr = backtest(st, df, Strategy.context(df), Mgmt.from_cfg(self.cfg, rr=st.rr, bar_minutes=tf_min),
                          s["entry_windows"], s["flatten_at"], start_i=start_i)
            tr = [t for t in tr if t["ts"] < idx[-1]]
            if not tr:
                return {"n": 0}
            rs = [t["r"] for t in tr]
            return {"n": len(rs), "sum_r": round(sum(rs), 2), "wins": sum(1 for x in rs if x > 0)}
        except Exception as e:  # noqa: BLE001 — context only; never block trading on it
            self.log.debug("today_form %s: %s", st.id, e)
            return {"n": 0}

    async def on_signal_bar(self, ev):
        self.beat()
        sym, tf = ev["symbol"], ev["tf"]
        if self.cfg["mode"] != "sim" and self.now() is not None and self.now() - ev["ts"] > pd.Timedelta("5min"):
            return
        # nothing can trade now → don't scan (and don't count untradeable setups as "seen")
        if not self.state.trading_enabled or not in_windows(self.now(), self.cfg["sessions"]["entry_windows"]):
            return
        strategies = [s for s in self.ctx.book.live() if s.tf == tf]
        if not strategies:
            return
        df = self.ctx.store.tf(sym, tf).iloc[-self.window:]
        if len(df) < 120:
            return
        ctx = self.bar_context(sym, tf, df)
        tf_min = int(pd.Timedelta(tf).total_seconds() // 60)
        hour = self.now().hour
        ranking = {r["id"]: i + 1 for i, r in enumerate(self.state.selections.get(sym, []))}
        cands = []
        for st in strategies:
            for rs in self.last_bar_signals(st, sym, tf, df, ctx):
                sig = Signal(sym, st.id, rs.side, rs.entry, rs.stop, ev["ts"], rs.reason,
                             rs.features, rs.structural_target, rr=st.rr)
                why = self.precheck(sig)
                if why:
                    self.ctx.journal.add_signal(self._rec(sig) | {"action": "filtered", "why": why})
                    continue
                prior = self.hour_prior(sym, st.id, hour)
                hist = self.history_prior(sym, st.id, hour)
                key = hist["shrunk_exp"] if hist and hist.get("level") != "none" else prior["shrunk_exp"]
                cands.append((key, st, sig, prior, hist))
        if not cands:
            return
        cands.sort(key=lambda c: -c[0])
        graded = []
        for _, st, sig, prior, hist in cands[: self.max_graded]:
            extra = {"setup_this_hour_12d": prior, "hourly_rank": ranking.get(st.id),
                     "candidates_on_this_bar": len(cands)}
            if hist and hist.get("level") != "none":
                extra["setup_history_90d"] = hist   # same setup, same hour & weekday, last ~90 days (shrunk)
            if self.today_ctx:
                extra["setup_today"] = self.today_form(st, df, ctx, tf_min)
            g = await self.grade(sig, ctx, df, extra)
            graded.append((g, sig))
        for _, st, sig, _, _ in cands[self.max_graded:]:
            self.ctx.journal.add_signal(self._rec(sig) | {"action": "skipped",
                                                          "why": f"not in top {self.max_graded} setups on this bar"})
        jc = self.cfg["jev"]
        graded.sort(key=lambda x: -(x[0]["quality"] * (0.5 + 0.5 * x[0]["confidence"])))
        taken = False
        for g, sig in graded:
            rec = self._rec(sig) | {"quality": g["quality"], "confidence": g["confidence"]}
            if taken:
                self.ctx.journal.add_signal(rec | {"action": "skipped", "why": "a better setup was taken on this bar"})
                continue
            if not jev_gate(g, jc):
                self.ctx.journal.add_signal(rec | {"action": "skipped",
                                                   "why": jev_gate_why(g, jc)})
                continue
            before = {p.id for p in self.state.positions.values()}
            await self.bus.publish("entry_request", {"signal": sig, "grade": g, "record": rec})
            taken = any(p.id not in before and p.symbol == sig.symbol for p in self.state.positions.values())

    @staticmethod
    def _rec(sig: Signal) -> dict:
        return {"ts": sig.ts.isoformat(), "symbol": sig.symbol, "strategy": sig.strategy,
                "side": "LONG" if sig.side > 0 else "SHORT", "entry": sig.entry, "stop": sig.stop}

    async def grade(self, sig: Signal, ctx: dict, df: pd.DataFrame, extra: dict) -> dict:
        stats = self.state.strategy_stats.get(sig.symbol, {}).get(sig.strategy, {})
        b = self.state.bias.get(sig.symbol, {})
        info = {"symbol": sig.symbol, "strategy": sig.strategy, "side": "LONG" if sig.side > 0 else "SHORT",
                "entry": sig.entry, "stop": sig.stop, "target_1r": sig.target, "structural_target": sig.structural_target,
                "reason": sig.reason, "risk_atr": sig.features.get("risk_atr"),
                "htf_bias": 1 if b.get("score", 0) > 0 else -1 if b.get("score", 0) < 0 else 0,
                "htf_detail": {k: b.get(k) for k in ("label", "score", "d", "h4", "h1", "pd_pos", "pdh", "pdl", "state")},
                "news_next_hours": self.ctx.news.brief(self.now(), 3) if self.ctx.news else [],
                "rsi": round(float(ctx["rsi"][-1]), 1) if ctx else None,
                "strategy_expectancy": stats.get("expectancy", 0.0), "strategy_win_rate": stats.get("win_rate"),
                "recent_bars": df.iloc[-12:][["open", "high", "low", "close"]].round(4).to_dict("split")["data"],
                "time_ny": str(sig.ts), **extra}
        return await self.ctx.jev.rate_signal(info)


# ─────────────────────────────────────────────────────────────────────────────
_SHARED = ("bias", "strategy_stats", "selections", "strategy_registry", "news", "news_source",
           "news_block", "last_prices", "last_bar_ts", "learner_log")


class ShadowState(LiveState):
    """Own positions/equity/alerts/decisions; market context (bias, stats, news, prices) read live
    from the real state, so both books always see exactly the same picture."""

    def __init__(self, main: LiveState, **kw):
        object.__setattr__(self, "_main", main)
        super().__init__(**kw)

    def __getattribute__(self, k):
        if k in _SHARED:
            return getattr(object.__getattribute__(self, "_main"), k)
        return object.__getattribute__(self, k)

    def __setattr__(self, k, v):
        if k in _SHARED:
            return          # context is owned by the real agents
        object.__setattr__(self, k, v)


    def bias_for(self, sym: str):
        """The shared structural reading with THIS book's own loss guard laid over it (Oct 26 2026): label, score and
        timeframes are the practice account's, but a suspension comes only from this book's own losses."""
        b = object.__getattribute__(self, "_main").bias.get(sym)
        if not b:
            return b
        g = self.guards.get(sym) or {}
        susp = bool(g.get("suspended"))
        state = b.get("state")
        if susp:
            state = "SUSPENDED"
        elif state == "SUSPENDED":                       # suspended on the practice account only
            state = "IN DOUBT" if b.get("in_doubt") else b.get("label")
        return b | {"suspended": susp, "aligned_losses": int(g.get("aligned_losses", 0)), "state": state}


class ShadowBroker(PaperBroker):
    """Virtual fills at the live price ± an estimated half-spread (OANDA charges the spread, not commission)."""

    def __init__(self, cfg, state, bus, spreads: dict[str, float]) -> None:
        super().__init__(cfg, state, bus)
        self.spreads = spreads

    def _slip(self, sym: str, side: int) -> float:
        sp = self.spreads.get(sym)
        if sp is None:
            return super()._slip(sym, side)
        return side * sp / 2

    def _hs(self, sym: str) -> float:
        return float(self.spreads.get(sym, 0.0)) / 2

    async def reduce(self, pos, qty, ref_price, limit=None):
        # OANDA ignores limit prices on these closes: fill at market (the latest price, far side of the spread)
        return await super().reduce(pos, qty, self.state.last_prices.get(pos.symbol, ref_price), limit=None)

    async def close(self, pos, ref_price, limit=None):
        return await super().close(pos, self.state.last_prices.get(pos.symbol, ref_price) if limit is not None else ref_price,
                                   limit=None)

    store = None            # the live bar store (set by build_shadow): stops missed while the app was down

    def _gap_stop(self, pos, bar):
        """A position restored after a restart: did a stop trigger in the minutes the app was down? Those catch-up
        bars are stored but never replayed live. Returns the fill price or None."""
        t0 = pos.meta.pop("gap_from", None)
        if t0 is None or self.store is None:
            return None
        try:
            df = self.store.m1(pos.symbol)
            df = df[(df.index >= pd.Timestamp(t0)) & (df.index < bar.ts)]
        except Exception:  # noqa: BLE001
            return None
        hs = self._hs(pos.symbol)
        for o, h, l in zip(df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy()):
            far = (l - hs) if pos.side > 0 else (h + hs)
            if (far - pos.stop) * pos.side <= 0:
                fo = o - pos.side * hs
                return self.round_px(pos.symbol, fo if (fo - pos.stop) * pos.side < 0 else pos.stop)
        return None

    async def on_bar(self, bar) -> None:
        """Resting stops trigger when the bid (longs) / ask (shorts) reaches them, not the mid."""
        hs = self._hs(bar.symbol)
        for pos in list(self.open_positions.values()):
            if pos.symbol != bar.symbol or pos.open_qty <= 0:
                continue
            px = self._gap_stop(pos, bar)
            if px is not None:
                self._book(pos, pos.open_qty, px)
                self.open_positions.pop(pos.id, None)
                pos.log(bar.ts, "gap_stop", why="stop reached while the app was restarting", price=px)
                await self.bus.publish("stop_filled", {"position": pos, "price": px, "ts": bar.ts})
                continue
            far = (bar.low - hs) if pos.side > 0 else (bar.high + hs)
            if (far - pos.stop) * pos.side <= 0:
                far_open = bar.open - pos.side * hs
                px = self.round_px(pos.symbol, far_open if (far_open - pos.stop) * pos.side < 0 else pos.stop)
                self._book(pos, pos.open_qty, px)
                self.open_positions.pop(pos.id, None)
                await self.bus.publish("stop_filled", {"position": pos, "price": px, "ts": bar.ts})


class ShadowFeedAgent(Agent):
    """Lives on the REAL bus. After the real MarketData agent has stored each live bar, replays it into
    the shadow book in the same order the real book uses: resting stops → management → entry signals."""
    name = "shadow_feed"

    def __init__(self, main_ctx: Ctx, shadow_ctx: Ctx):
        super().__init__(main_ctx)
        self.sh = shadow_ctx
        from .trading import signal_tfs
        self.tfs = [(tf, int(pd.Timedelta(tf).total_seconds() // 60)) for tf in signal_tfs(main_ctx.cfg)]

    def start(self):
        super().start()
        self.bus.subscribe("bar", self.on_bar)
        self.bus.subscribe("clock", self.on_clock)
        self.bus.subscribe("pre_news", lambda ev: self.sh.bus.publish("pre_news", ev))

    async def on_bar(self, bar: Bar):
        self.beat()
        self.sh.state.now = self.state.now
        await self.sh.broker.on_bar(bar)
        await self.sh.bus.publish("bar_1m", bar)
        mins = bar.ts.hour * 60 + bar.ts.minute + 1
        for tf, n in self.tfs:
            if mins % n == 0:
                await self.sh.bus.publish("bar_signal", {"symbol": bar.symbol, "tf": tf,
                                                         "ts": bar.ts + pd.Timedelta("1min")})

    async def on_clock(self, now):
        self.sh.state.now = now
        await self.sh.bus.publish("clock", now)


MODES = ("hourly_pick", "setup_first", "playbook", "playbook_regime", "playbook_allhours", "playbook_nobias", "playbook_regime_nobias",
         "playbook_nobias_allhours", "h1_vol_trend", "ema21_rsi55", "gold_breakout", "daily_rsi2_adx2", "c10_afternoon",
         "yen_short", "na_mom")
PLAYBOOK_MODES = ("playbook", "playbook_regime", "playbook_allhours", "playbook_nobias", "playbook_regime_nobias",
                  "playbook_nobias_allhours")
NOBIAS_MODES = ("playbook_nobias", "playbook_regime_nobias", "playbook_nobias_allhours")   # the hard bias rule switched off (paper)
REGIME_MODES = ("playbook_regime", "playbook_regime_nobias")       # chop/trend routing (regime.py)
# playbook_allhours (Oct 29 2026, Sam): the same cells with no gaps between sessions — entries 20:00 → 15:50 NY
# (the 15:50 flatten and the "no entries in the last 20 minutes before it" rule still apply, so the last entry is
# 15:29; the 17:00–20:00 daily break stays closed). News blackouts unchanged. Paper only.
ALLHOURS_WINDOWS = [["20:00", "23:59"], ["00:00", "15:50"]]


# Nov 5 2026: the chop + no-bias book lost its chop filter and became playbook_nobias_allhours (no bias rule, all hours)
ALLHOURS_MODES = ("playbook_allhours", "playbook_regime_nobias", "playbook_nobias_allhours")


def book_cfg(cfg: dict, mode: str) -> dict:
    """The config a shadow book runs with: the main config, except the all-hours books' entry windows."""
    if mode not in ALLHOURS_MODES:
        return cfg
    c = copy.deepcopy(cfg)
    c["sessions"]["entry_windows"] = [list(w) for w in ALLHOURS_WINDOWS]
    return c


def shadow_db_path(main_path: str, mode: str | None = None) -> str:
    """journal_shadow.sqlite for the first (or only) shadow book, journal_<mode>.sqlite for the others."""
    p = Path(main_path)
    return str(p.with_name(p.stem + "_" + (mode or "shadow") + (p.suffix or ".sqlite")))


def shadow_modes(cfg) -> list[str]:
    """The shadow books to run, in order. `shadow.modes: [playbook, setup_first]` runs several side by side;
    the older single `shadow.mode` still works. The real book's own mode is never duplicated as a shadow."""
    sc = cfg.get("shadow") or {}
    if not sc.get("enabled"):
        return []
    live = cfg["selector"].get("mode", "hourly_pick")
    want = sc.get("modes") or [sc.get("mode") or ("hourly_pick" if live != "hourly_pick" else "setup_first")]
    out = []
    for m in want:
        m = str(m).strip()
        if m not in MODES:
            log.warning("shadow mode %r ignored (use one of %s)", m, ", ".join(MODES))
        elif m != live and m not in out:
            out.append(m)
    return out


def shadow_db_for(cfg, mode: str, first: bool) -> str:
    sc = cfg.get("shadow") or {}
    paths = sc.get("db_paths") or {}
    if paths.get(mode):
        return paths[mode]
    if first and sc.get("db_path"):
        return sc["db_path"]
    return shadow_db_path(cfg["storage"]["db_path"], None if first else mode)


def build_shadow(main: Ctx, equity: float, mode: str | None = None, first: bool = True):
    """Create one shadow book. Returns (shadow_ctx, [agents], feed) — agents are started by the caller."""
    from ..bus import Bus
    cfg = main.cfg
    sc = cfg.get("shadow", {}) or {}
    bus = Bus()
    st = ShadowState(main.state, mode=cfg["mode"])
    st.now = main.state.now
    broker = ShadowBroker(cfg, st, bus, {k: float(v) for k, v in (sc.get("spread") or {}).items()})
    broker.cash = float(equity)
    st.equity = st.equity_peak = st.day_start_equity = float(equity)
    mode = mode or (shadow_modes(cfg) or ["setup_first"])[0]
    journal = Journal(shadow_db_for(cfg, mode, first))
    sctx = Ctx(book_cfg(cfg, mode), bus, st, main.store, broker, journal, main.jev, main.book, main.news)
    sctx.ignore_bias = mode in NOBIAS_MODES     # Oct 29 2026 (+ Nov 4: chop routing without the bias rule): paper only
    if mode == "h1_vol_trend":
        from .h1_trend_trader import H1VolTrendTrader
        trader = H1VolTrendTrader(sctx)
    elif mode == "ema21_rsi55":
        from .ema_rsi_trader import EmaRsiTrader
        trader = EmaRsiTrader(sctx)
    elif mode == "daily_rsi2_adx2":
        from .daily_rule_trader import DailyRuleTrader
        trader = DailyRuleTrader(sctx)
    elif mode == "c10_afternoon":
        from .c10_trader import C10Trader
        trader = C10Trader(sctx)
    elif mode == "gold_breakout":
        from .breakout_trader import BreakoutTrader
        trader = BreakoutTrader(sctx)
    elif mode == "yen_short":                    # Dec 14 2026: short USDJPY after the Tokyo fixing (fx_clock test)
        from .gotobi_trader import GotobiShortTrader
        trader = GotobiShortTrader(sctx)
    elif mode == "na_mom":                       # Dec 16 2026: Gemini's S1 NDQ noise-band momentum (contest, passed)
        from .na_mom_trader import NaMomTrader
        sctx.feed = getattr(main, "feed", None)  # the 14-session history comes from OANDA when the store is short
        trader = NaMomTrader(sctx)
    elif mode in PLAYBOOK_MODES:
        from .playbook_trader import PlaybookHolder, PlaybookTrader
        sctx.playbook = getattr(main, "playbook", None) or PlaybookHolder()
        sctx.regime_route = mode in REGIME_MODES     # same cells, plus the chop/trend routing (regime.py)
        trader = PlaybookTrader(sctx)
    else:
        trader = SetupFirstTrader(sctx) if mode == "setup_first" else TraderAgent(sctx)
    from .analyst import TradeAnalystAgent
    from .jev_advisor import JevAdvisorAgent
    from .context import BookGuardAgent
    from .dynamic_review import DynamicReviewAgent
    agents = [trader, RiskAgent(sctx), PositionManagerAgent(sctx), TradeAnalystAgent(sctx), JournalAgent(sctx),
              MonitorAgent(sctx), JevAdvisorAgent(sctx), BookGuardAgent(sctx),
              DynamicReviewAgent(sctx)]     # the adviser switches itself off outside jev_advisor.books; the review gate outside dynamic.books
    feed = ShadowFeedAgent(main, sctx)
    sctx.selection_mode = mode
    sctx.book_key = mode
    broker.store = main.store
    if cfg["mode"] in ("paper", "live") and not cfg.get("replay"):
        restore_shadow(sctx, journal.path)
    return sctx, agents, feed


def rebuild_balance(sctx: Ctx, now) -> float | None:
    """A paper book's balance after a restart (Nov 3 2026). It used to restart at the practice account's equity, so after
    each update every paper book showed the same number. Now: the book's starting capital (its journal's first equity
    reading) + everything its trades have realized since. Today's start = that minus what closed today; the peak is the
    highest balance after any close. Returns the balance, or None when the book has no history yet (fresh book)."""
    db = sctx.journal.db
    first = db.execute("SELECT ts, equity FROM equity ORDER BY ts ASC LIMIT 1").fetchone()
    if not first or not first[1] or first[1] <= 0:
        return None
    ts0, base = str(first[0]), float(first[1])
    rows = db.execute("SELECT closed, COALESCE(realized, 0), status FROM trades WHERE opened >= ? ORDER BY COALESCE(closed, '9999')",
                      (ts0,)).fetchall()
    st, broker = sctx.state, sctx.broker
    cash, peak = base, base
    from ..structure import trading_day as _tday
    tz = sctx.cfg.get("timezone", "America/New_York")
    ny = lambda x: (lambda t: t.tz_convert(tz) if t.tz is not None else t)(pd.Timestamp(x))
    try:
        day0 = _tday(ny(now))                                     # 17:00 NY trading day the clock is in
    except Exception:  # noqa: BLE001
        day0 = None
    today_real = 0.0
    for closed, realized, status in rows:
        cash += float(realized)
        if status == "closed":
            peak = max(peak, cash)
            if day0 is not None and closed:
                try:
                    if _tday(ny(closed)) == day0:
                        today_real += float(realized)
                except Exception:  # noqa: BLE001
                    pass
    broker.cash = cash
    st.equity = cash + sum(p.unrealized(st.last_prices.get(p.symbol, p.entry), broker.mult(p.symbol))
                           for p in broker.open_positions.values())
    st.equity_peak = max(peak, st.equity)
    st.day_start_equity = cash - today_real
    log.info("shadow %s: balance rebuilt from its journal: %.2f (start %.2f, %d trades)",
             getattr(sctx, "book_key", ""), cash, base, len(rows))
    return cash


def restore_shadow(sctx: Ctx, journal_path: str) -> int:
    """Shadow books keep their positions in memory, so an update/restart used to drop every open paper trade
    (Oct 21 2026). Each book now saves its open positions — with their management state (stage, partial done,
    targets) — to <journal>_runtime.json on every position event and clock tick, like the real account's
    runtime_state.json, and puts them back here before its agents start. Returns how many were restored."""
    from ..state import RuntimeStore
    p = Path(journal_path)
    store = RuntimeStore(p.with_name(p.stem + "_runtime.json"))
    st, broker = sctx.state, sctx.broker
    now = st.now or pd.Timestamp.now(tz=sctx.cfg["timezone"])
    n = 0
    try:
        since = pd.Timestamp(store.path.stat().st_mtime, unit="s", tz="UTC") if store.path.exists() else None
        halt, saved = store.restore(st, now)
    except Exception as e:  # noqa: BLE001 — a damaged file must never stop the app; the journal still has the trades
        log.warning("shadow %s: could not restore open positions (%s)", sctx.book_key if hasattr(sctx, "book_key") else "", e)
        halt, saved = "", []
    for pos in saved:
        if pos.status != "open" or pos.open_qty <= 1e-12:
            continue
        pos.log(now, "readopted", why="app restarted; position restored from the shadow book's runtime state")
        if since is not None:
            pos.meta["gap_from"] = since.isoformat()        # check the missed minutes against its stop
        st.positions[pos.id] = pos
        broker.open_positions[pos.id] = pos
        n += 1
    if halt:
        st.trading_enabled, st.halt_reason = False, halt
    try:
        rebuild_balance(sctx, now)
    except Exception as e:  # noqa: BLE001 — a bad journal must never stop the app
        log.warning("shadow %s: could not rebuild the balance (%s)", getattr(sctx, "book_key", ""), e)
    for topic in ("position_opened", "position_updated", "position_closed", "stop_filled", "clock"):
        sctx.bus.subscribe(topic, lambda _ev, store=store, st=st: store.save(st))
    sctx.runtime_store = store
    if n:
        log.info("shadow %s: %d open position(s) restored after the restart", getattr(sctx, "book_key", ""), n)
    store.save(st)
    return n
