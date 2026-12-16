"""Jev (TypeSafe System One) as the decision layer — the same pattern as the custom harness:
code builds a compact *state*, Jev answers typed questions (Score / Noul) with a confidence,
and ordinary code combines the answers. Every call is logged as a decision (inputs → outputs)
so the dashboard can show the lineage of each trade.

If TYPESAFE_API_KEY is missing or the API errors/times out, a transparent local heuristic answers
instead and the decision is tagged source="heuristic" — trading never blocks on the network.

An answer Jev did send but that can't be read (a question missing from the reply, a score with no level
probabilities, a value that isn't a number between 0 and 1) is treated exactly like a failed call (Oct 2026, after
TradingAgents' "REVIEW, not Hold" rule): the whole call falls back, is flagged (fallback=True, jev_error says
"unreadable: …"), and never quietly passes as Jev's judgement. Before this, a missing key was filled from the
heuristic one question at a time while the call still said source="jev", and a score with no probabilities read
as 0.0 — a silent "very poor" grade.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from typing import Any

log = logging.getLogger("jev")

try:
    from typesafe_sdk import AsyncTypeSafeClient, Noul, Score
    HAVE_SDK = True
except Exception:  # pragma: no cover
    HAVE_SDK = False

LEVELS_EDGE = ["Very poor: expect losses", "Poor: negative edge", "Neutral: no clear edge",
               "Good: positive edge", "Excellent: strong, consistent edge"]
LEVELS_SETUP = ["D: invalid or against structure", "C: weak, low-probability", "B: acceptable",
                "A: clean, textbook", "A+: high-conviction, multiple confluences"]


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def norm_score(ans: Any) -> float | None:
    """Map a ScoreAnswer to 0..1 using its probability distribution over the levels; None when it can't be read
    (no probabilities). The bare `score` is a level index, not 0..1, so it is not a stand-in."""
    probs = getattr(ans, "probabilities", None) or {}
    if not probs:
        return None
    k = max(int(x) for x in probs)
    return sum(int(i) * p for i, p in probs.items()) / k if k else None


def _unit(x: Any) -> float | None:
    """A finite number in 0..1, else None."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and 0.0 <= v <= 1.0 else None


class Unreadable(ValueError):
    """Jev replied, but not with an answer the bot can use."""


def read_answers(resp: Any, questions: dict) -> dict:
    """Every asked question → {"value", "confidence"}; raises Unreadable naming what is missing or malformed."""
    got = getattr(resp, "answers", None) or {}
    out, bad = {}, []
    for k in questions:
        ans = got.get(k)
        t = getattr(ans, "type", None)
        if ans is None:
            bad.append(f"{k} missing"); continue
        if t == "score":
            v, c = norm_score(ans), _unit(getattr(ans, "confidence", None))
            v = _unit(v)
        elif t == "noul":
            v = _unit(getattr(ans, "noul", None))
            c = round(abs(v - 0.5) * 2, 4) if v is not None else None
        elif t == "choice":
            v = getattr(ans, "choice", None)
            v = v if isinstance(v, str) and v else None
            c = _unit(getattr(ans, "confidence", None))
        else:
            bad.append(f"{k} type {t!r}"); continue
        if v is None or c is None:
            bad.append(f"{k} {'value' if v is None else 'confidence'} unreadable"); continue
        out[k] = {"value": round(v, 4) if isinstance(v, float) else v, "confidence": round(c, 4)}
    if bad:
        raise Unreadable("; ".join(bad))
    return out


class JevScorer:
    def __init__(self, cfg, state, bus) -> None:
        self.cfg, self.state, self.bus = cfg["jev"], state, bus
        self.key = os.environ.get("TYPESAFE_API_KEY", "")
        self.live = bool(self.cfg.get("enabled", True) and self.key and HAVE_SDK)
        self.client = AsyncTypeSafeClient(api_key=self.key, model=self.cfg.get("model") or None,
                                          timeout=self.cfg.get("timeout_s", 6)) if self.live else None
        self.calls = self.failures = self.unreadable = 0
        self._warned: dict[str, float] = {}

    @property
    def source(self) -> str:
        return "jev" if self.live else "heuristic"

    async def _ask(self, kind: str, state: dict, questions: dict, fallback: dict, meta: dict) -> dict:
        t0 = time.perf_counter()
        out, source, usage = fallback, "heuristic", None
        if self.live:
            try:
                self.calls += 1
                resp = await asyncio.wait_for(self.client.system_one(state=state, questions=questions),
                                              timeout=self.cfg.get("timeout_s", 6) + 1)
                out = read_answers(resp, questions)
                source = "jev"
                meta = {**meta, "model": getattr(resp, "model", None) or self.cfg.get("model") or "account-default",
                        "levels": {k: {str(i): round(float(p), 4) for i, p in (getattr(a, "probabilities", None) or {}).items()}
                                   for k, a in resp.answers.items() if a.type == "score"}}
                usage = getattr(resp, "usage", None)
                usage = usage.model_dump() if hasattr(usage, "model_dump") else None
            except Unreadable as e:   # Jev answered, but not readably → same as a failure, and flagged as such
                self.failures += 1; self.unreadable += 1
                out, source = fallback, "heuristic"
                log.warning("Jev %s unreadable (%s) — using heuristic", kind, e)
                meta = {**meta, "jev_error": f"unreadable: {e}"[:160]}
            except Exception as e:  # network, auth, rate-limit… fall back, never block trading
                self.failures += 1
                out, source = fallback, "heuristic"
                log.warning("Jev %s failed (%s) — using heuristic", kind, e)
                meta = {**meta, "jev_error": f"{type(e).__name__}: {e}"[:160]}
        decision = {"ts": (self.state.now.isoformat(timespec="seconds") if self.state.now else None),
                    "kind": kind, "source": source, "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "inputs": state, "outputs": out, "usage": usage, **meta}
        self.state.decisions.appendleft(decision)
        await self.bus.publish("decision", decision)
        fb = bool(self.live and source != "jev")
        if fb:
            self._warn(kind, meta)
        return {"answers": out, "source": source, "fallback": fb, "error": meta.get("jev_error"), "model": meta.get("model")}

    def _warn(self, kind: str, meta: dict) -> None:
        """One alert per kind per 30 minutes, so an outage is visible without flooding the alert list."""
        now = time.time()
        last = self._warned.get(kind, 0.0)
        if now - last < 1800 or not hasattr(self.state, "alert"):
            return
        self._warned[kind] = now
        sym = f" {meta['symbol']}" if meta.get("symbol") else ""
        self.state.alert("warn", f"Jev {kind}{sym}: {meta.get('jev_error', 'no answer')} — fell back to the rule-based "
                                 "stand-in; flagged, and it never passes a Jev gate.")

    # ── 1. which strategy for this symbol, this hour ──────────────────────
    async def rate_strategies(self, symbol: str, hour: int, regime: dict, cands: dict[str, dict]) -> dict:
        keys = {f"s{j}": sid for j, sid in enumerate(cands)}
        state = {"symbol": symbol, "hour_ny": hour, "regime": regime,
                 "strategies": {k: cands[sid] for k, sid in keys.items()}}
        questions: dict[str, Any] = {}
        if self.live:
            for k, sid in keys.items():
                questions[k] = Score(instructions=(
                    f"How effective will strategy {k} ({cands[sid]['name']}) be for day-trading {symbol} "
                    f"in the coming hour ({hour}:00 New York time)? Weigh its record at this hour, its "
                    f"overall and recent expectancy in R, sample size, and whether the regime suits it."),
                    criteria=LEVELS_EDGE)
            questions["trade_ok"] = Noul(instructions=(
                f"Are conditions suitable for intraday trading {symbol} in the coming hour "
                f"(adequate volatility and liquidity, no imminent high-impact news, not the session close)?"))
        fb = {k: self._h_strategy(cands[sid]) for k, sid in keys.items()}
        # scheduled news only lowers the bar here; the Risk agent hard-blocks entries around the release itself
        fb["trade_ok"] = {"value": 0.55 if regime.get("news_soon") else 0.7, "confidence": 0.4}
        res = await self._ask("strategy_rating", state, questions, fb, {"symbol": symbol})
        ans = res["answers"]
        return {"by_strategy": {sid: ans.get(k, fb[k]) for k, sid in keys.items()},
                "trade_ok": ans.get("trade_ok", fb["trade_ok"]), "source": res["source"], "fallback": res["fallback"]}

    @staticmethod
    def _h_strategy(c: dict) -> dict:
        e = c.get("this_hour_exp_shrunk", c["overall"]["expectancy"])
        rec = c.get("recent", {}).get("exp", 0.0)
        v = _sig(3.0 * e + 1.0 * rec)
        n = c["overall"]["n"]
        return {"value": round(v, 4), "confidence": round(min(0.9, n / 80), 4)}

    # ── 2. is this particular setup worth taking ─────────────────────────
    async def rate_signal(self, sig_info: dict) -> dict:
        questions: dict[str, Any] = {}
        if self.live:
            questions["quality"] = Score(instructions=(
                f"Grade this {sig_info['strategy']} {sig_info['side']} setup on {sig_info['symbol']} "
                f"for an intraday trade with the given stop. Consider structure, liquidity taken, "
                f"location (premium/discount), higher-timeframe alignment and the recent bars."),
                criteria=LEVELS_SETUP)
            questions["htf_aligned"] = Noul(instructions="Is this trade aligned with the higher-timeframe trend and market structure?")
        fb = self._h_signal(sig_info)
        res = await self._ask("signal_rating", sig_info, questions, fb, {"symbol": sig_info["symbol"],
                                                                         "strategy": sig_info["strategy"]})
        a = res["answers"]
        q = a.get("quality", fb["quality"])
        return {"quality": q["value"], "confidence": q["confidence"],
                "htf_aligned": a.get("htf_aligned", fb["htf_aligned"])["value"], "source": res["source"],
                "fallback": res["fallback"], "error": res["error"]}

    @staticmethod
    def _h_signal(s: dict) -> dict:
        x = 0.0
        ra = s.get("risk_atr") or 1.0
        x += 0.5 if 0.6 <= ra <= 2.5 else -0.5
        x += 0.6 * (s.get("htf_bias", 0) * (1 if s["side"] == "LONG" else -1))
        x += 1.2 * math.tanh(s.get("strategy_expectancy", 0.0))  # bounded: one great backtest ≠ certainty
        return {"quality": {"value": round(_sig(x - 0.4), 4), "confidence": 0.55},
                "htf_aligned": {"value": 0.7 if s.get("htf_bias", 0) * (1 if s["side"] == "LONG" else -1) > 0 else 0.35,
                                "confidence": 0.4}}

    # ── 2b. market regime: choppy / consolidating or trending ─────────────
    async def market_regime(self, info: dict) -> dict:
        """Jev's read of the market state. `info` carries the measured Choppiness Index (`chop`), recent 15m
        candles, ADX, ATR percentile and the higher-timeframe bias. Returns chop_prob (0 = clearly trending,
        1 = clearly choppy), its confidence and the source. Without Jev, the measured CHOP stands in."""
        questions: dict[str, Any] = {}
        if self.live:
            questions["choppy"] = Noul(instructions=(
                f"Look at the recent 15-minute candles of {info.get('symbol')}. Is the market choppy or "
                "consolidating (overlapping candles, no follow-through, range-bound) rather than trending in "
                "either direction? Answer yes for chop/consolidation, no for a clean trend."))
        ch = info.get("chop")
        v = 0.5 if ch is None else min(1.0, max(0.0, (float(ch) - 38.2) / (61.8 - 38.2)))
        fb = {"choppy": {"value": round(v, 4), "confidence": 0.3}}
        res = await self._ask("market_regime", info, questions, fb, {"symbol": info.get("symbol")})
        a = res["answers"].get("choppy", fb["choppy"])
        return {"chop_prob": a["value"], "confidence": a["confidence"], "source": res["source"], "fallback": res["fallback"]}

    # ── 2c. range breakout: will it follow through (gold_breakout book, logged only) ─
    async def breakout_follow(self, info: dict) -> dict:
        """Probability that a range breakout keeps going in its direction until the planned exit (17:00 UTC)
        rather than falling back into the range. Advisory only; without Jev a neutral answer (HTF alignment nudges
        it) stands in, flagged by source='heuristic'."""
        questions: dict[str, Any] = {}
        if self.live:
            questions["follow"] = Noul(instructions=(
                f"Price on {info.get('symbol')} has just broken {('above' if info.get('side') == 'LONG' else 'below')} "
                "its overnight range (00:00–07:00 GMT+3). The trade has no target and is held until 17:00 UTC unless "
                "a 1% stop is hit. Given the recent 15-minute candles, the higher-timeframe bias, where the range sits "
                "and the session ahead (London, then New York), is the breakout likely to follow through in its "
                "direction rather than fail back into the range?"))
        al = info.get("htf_bias", 0) * (1 if info.get("side") == "LONG" else -1)
        fb = {"follow": {"value": 0.55 if al > 0 else 0.45 if al < 0 else 0.5, "confidence": 0.2}}
        res = await self._ask("breakout_follow", info, questions, fb, {"symbol": info.get("symbol"),
                                                                      "strategy": info.get("strategy")})
        a = res["answers"].get("follow", fb["follow"])
        return {"prob": a["value"], "confidence": a["confidence"], "source": res["source"], "fallback": res["fallback"],
                "model": res.get("model")}

    # ── 3. pyramid add: is continuation likely ────────────────────────────
    async def continuation(self, info: dict) -> dict:
        questions: dict[str, Any] = {}
        if self.live:
            questions["continue"] = Noul(instructions=(
                "Is price likely to extend at least another 1R in the trade's direction before "
                "pulling back to the (now in-profit) stop?"))
        mom = info.get("momentum_aligned", 0)
        fb = {"continue": {"value": 0.62 if mom > 0 else 0.4, "confidence": 0.3}}
        res = await self._ask("pyramid_continuation", info, questions, fb, {"symbol": info["symbol"]})
        return {"prob": res["answers"].get("continue", fb["continue"])["value"], "source": res["source"],
                "fallback": res["fallback"], "error": res["error"]}

    # ── 4. bias safeguards ────────────────────────────────────────────────
    async def bias_audit(self, info: dict) -> dict:
        """Hourly: is the higher-timeframe bias still valid given what price is doing now?"""
        questions: dict[str, Any] = {}
        if self.live:
            questions["valid"] = Noul(instructions=(
                f"The composite Daily/4H/1H bias for {info['symbol']} is {info['label']} (score {info['score']}). "
                "Given the recent hourly bars, where price sits in the prior day's range, the liquidity pools "
                "and upcoming news, is this directional bias still valid for the next few hours?"))
        agree = info.get("h1", 0) * (1 if info["score"] > 0 else -1)
        v = 0.72 if agree > 0 else 0.42
        if info.get("pd_pos") is not None:  # buying in deep premium / selling in deep discount → less sure
            if (info["score"] > 0 and info["pd_pos"] > 1.0) or (info["score"] < 0 and info["pd_pos"] < 0.0):
                v -= 0.12
        fb = {"valid": {"value": round(v, 4), "confidence": 0.35}}
        res = await self._ask("bias_audit", info, questions, fb, {"symbol": info["symbol"]})
        return {"prob": res["answers"].get("valid", fb["valid"])["value"], "source": res["source"],
                "fallback": res["fallback"], "error": res["error"]}

    async def reversal(self, info: dict) -> dict:
        """Counter-bias exception: is this a genuine reversal after a liquidity raid?"""
        questions: dict[str, Any] = {}
        if self.live:
            questions["reversal"] = Noul(instructions=(
                f"This {info['side']} setup on {info['symbol']} goes AGAINST the higher-timeframe bias "
                f"({info['bias_label']}). A liquidity pool was raided ({info['raided']}) and the 1H structure "
                "has shifted in the trade's direction. Is this a genuine reversal worth a reduced-size trade, "
                "rather than a pullback inside the prevailing trend?"))
        v = 0.5 + (0.12 if info.get("raided") else 0) + (0.1 if info.get("h1_flipped") else 0)
        pd_pos = info.get("pd_pos")
        if pd_pos is not None and ((info["side"] == "LONG" and pd_pos < 0.25) or (info["side"] == "SHORT" and pd_pos > 0.75)):
            v += 0.05
        fb = {"reversal": {"value": round(min(v, 0.9), 4), "confidence": 0.35}}
        res = await self._ask("reversal_exception", info, questions, fb, {"symbol": info["symbol"],
                                                                          "strategy": info.get("strategy")})
        return {"prob": res["answers"].get("reversal", fb["reversal"])["value"], "source": res["source"],
                "fallback": res["fallback"], "error": res["error"]}

    # ── 4b. open-trade management advice (scored, never acted on) ─────────
    async def manage_trade(self, info: dict) -> dict:
        """Two questions about an OPEN trade, asked by the Jev trade adviser (agents/jev_advisor.py):
        worse  — will the trade finish (stop, target or the time exit) worse than its R right now? (→ cut)
        extend — will price go at least another 1R its way before the time exit, without first giving back
                 half the open profit? (→ add / let it run)
        Without Jev both answers are 0.5 with zero confidence, tagged source='heuristic' (never scored as Jev)."""
        questions: dict[str, Any] = {}
        if self.live:
            side = "long" if info.get("side") == "LONG" else "short"
            questions["worse"] = Noul(instructions=(
                f"You manage an open {side} {info.get('symbol')} intraday trade from the strategy described in "
                f"'thesis'. It exits at its stop, its target or at {info.get('time_exit_ny')} New York at the latest. "
                f"It is now at {info.get('r_now')}R. Given the recent candles, the trade's progress, the other index "
                "and any news due, will this trade most likely FINISH worse than it stands right now?"))
            questions["extend"] = Noul(instructions=(
                f"Will price most likely move at least another 1R in the trade's direction ({side}) before "
                f"{info.get('time_exit_ny')} New York, without first giving back half of the trade's open profit?"))
            if info.get("target") is not None:     # payoff-aware second opinion (Nov 2 2026): where does it END?
                questions["target"] = Noul(instructions=(
                    f"Probability that this {side} trade reaches its target ({info.get('target')}) BEFORE its stop "
                    f"({info.get('stop')}) and before {info.get('time_exit_ny')} New York."))
                questions["stop"] = Noul(instructions=(
                    f"Probability that this {side} trade hits its stop ({info.get('stop')}) BEFORE its target "
                    f"({info.get('target')}) and before {info.get('time_exit_ny')} New York."))
        fb = {"worse": {"value": 0.5, "confidence": 0.0}, "extend": {"value": 0.5, "confidence": 0.0}}
        res = await self._ask("trade_advice", info, questions, fb, {"symbol": info.get("symbol"),
                                                                   "strategy": info.get("strategy")})
        a = res["answers"]
        w, e = a.get("worse", fb["worse"]), a.get("extend", fb["extend"])
        out = {"p_worse": w["value"], "conf_worse": w["confidence"], "p_extend": e["value"],
               "conf_extend": e["confidence"], "source": res["source"], "fallback": res["fallback"]}
        if "target" in a and "stop" in a:
            out["p_target"], out["p_stop"] = a["target"]["value"], a["stop"]["value"]
        return out

    # ── 5. learner: is a candidate's improvement real ────────────────────
    async def rate_candidate(self, info: dict) -> dict:
        questions: dict[str, Any] = {}
        if self.live:
            questions["robust"] = Noul(instructions=(
                "Is this candidate strategy's out-of-sample improvement over the incumbent likely to be "
                "a real, persistent edge rather than overfitting or noise?"))
        oos, inc = info["candidate_oos"], info["incumbent_oos"]
        gain = oos["expectancy"] - inc["expectancy"]
        v = _sig(4 * gain) * min(1.0, oos["n"] / 40)
        fb = {"robust": {"value": round(v, 4), "confidence": 0.4}}
        res = await self._ask("candidate_review", info, questions, fb, {"symbol": info.get("symbol")})
        return {"prob": res["answers"].get("robust", fb["robust"])["value"], "source": res["source"], "fallback": res["fallback"]}

    async def aclose(self) -> None:
        if self.client is not None:
            try:
                await self.client.aclose()  # type: ignore[attr-defined]
            except Exception:
                pass
