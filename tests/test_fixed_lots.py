"""Dec 16 2026 (Sam): a fixed lot size per rule book on the live account, set from the Risk page (raising needs the
authenticator code), still cut to the book's risk ceiling and the margin budgets; plus the bias and dollar figures
shown next to each open trade."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from fxagents import risk_controls as RC
from fxagents.agents.trading import book_qty
from fxagents.dashboard import posinfo
from fxagents.live import auth as A
from fxagents.models import Leg, Position
from tests.test_live import live_client, login
from tests.test_risk_controls import cfg_at

GOLD = {"multiplier": 1.0, "max_units": 1e6, "margin_rate": 0.0}


def _state():
    return SimpleNamespace(positions={})


def test_fixed_lots_replace_risk_sizing_on_the_account_only(tmp_path):
    cfg = cfg_at(tmp_path)
    src = {"risk_pct": 0.03, "lots": 0.03}
    # 0.03 lot of gold = 3 oz (OANDA units), whatever the 3% would give
    assert book_qty(cfg, _state(), src, GOLD, "XAUUSD", 2700, 1000, 20, 0.03, 1, True) == (3.0, "fixed 0.03 lot")
    # paper books ignore it
    assert book_qty(cfg, _state(), src, GOLD, "XAUUSD", 2700, 1000, 20, 0.03, 1, False)[0] == 1.0
    # no lots: by risk, as before (1000 × 3% ÷ $20 = 1.5 → 1)
    assert book_qty(cfg, _state(), {"risk_pct": 0.03}, GOLD, "XAUUSD", 2700, 1000, 20, 0.03, 1, True) == (1.0, "3.00% risk")


def test_fixed_lots_never_go_past_the_risk_ceiling_or_the_margin(tmp_path):
    cfg = cfg_at(tmp_path, {"rules": 0.20})
    # 0.05 lot = 5 oz × $60 stop = $300 > 20% of $1000 → cut to 3 oz
    qty, how = book_qty(cfg, _state(), {"lots": 0.05}, GOLD, "XAUUSD", 2700, 1000, 60, 0.03, 1, True)
    assert qty == 3.0 and "ceiling" in how
    # Dec 21 2026 (Sam: "still trading at the default lot size"): the 40%-per-position budget used to cut a fixed lot
    # silently. 5% of $2700 = $135 a unit: 3 units = $405 > 40% of $1000, but inside the 80% total → the full lot
    ic = dict(GOLD, margin_rate=0.05)
    cfg["risk"]["max_margin_pct_per_position"], cfg["risk"]["max_margin_pct_total"] = 0.40, 0.80
    assert book_qty(cfg, _state(), {"lots": 0.03}, ic, "XAUUSD", 2700, 1000, 20, 0.03, 1, True) == (3.0, "fixed 0.03 lot")
    assert book_qty(cfg, _state(), {"risk_pct": 0.09}, ic, "XAUUSD", 2700, 1000, 20, 0.09, 1, True)[0] == 2.0   # by risk: still 40%
    ic["margin_rate"] = 0.15                   # $405 a unit; the total budget ($800) holds one → cut, and it says why
    qty, how = book_qty(cfg, _state(), {"lots": 0.03}, ic, "XAUUSD", 2700, 1000, 20, 0.03, 1, True)
    assert qty == 1.0 and "3 units need $1,215, $800 free" in how


def test_lots_setting_needs_a_ceiling_and_survives_a_restart(tmp_path):
    cfg = cfg_at(tmp_path, {"rules": 0.20, "lots": 0.10})
    assert RC.lots_increase(cfg, "gold_breakout", 0.03) and not RC.lots_increase(cfg, "gold_breakout", 0)
    RC.set_lots(cfg, "gold_breakout", 0.03, "sam")
    assert cfg["gold_breakout_account"]["lots"] == 0.03
    assert not RC.lots_increase(cfg, "gold_breakout", 0.02) and RC.lots_increase(cfg, "gold_breakout", 0.04)
    with pytest.raises(ValueError, match="ceiling"):
        RC.set_lots(cfg, "gold_breakout", 0.2, "sam")
    with pytest.raises(ValueError, match="no lot size"):
        RC.set_lots(cfg, "daily_loss_limit_pct", 0.01, "sam")
    fresh = cfg_at(tmp_path, {"rules": 0.20, "lots": 0.10})
    assert RC.load(fresh)["gold_breakout:lots"] == 0.03 and fresh["gold_breakout_account"]["lots"] == 0.03
    row = next(i for i in RC.view(fresh, 1000)["items"] if i["key"] == "gold_breakout")
    assert row["lots"] == 0.03 and row["lots_ceiling"] == 0.10
    assert "lots" not in next(i for i in RC.view(fresh, 1000)["items"] if i["key"] == "max_drawdown_pct")


def test_lots_endpoint_needs_a_code_to_raise(tmp_path, monkeypatch):
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    ctx.cfg["live_app"]["ceilings"] = {"rules": 0.20, "playbook": 0.05, "lots": 0.10}
    ctx.state.equity = 2000.0
    h = {"x-fx": "1"}
    login(c, "sam", "owner password 123", so)
    assert c.post("/api/live/risk", json={"key": "h1_trend", "lots": 0.03}, headers=h).status_code == 403
    r = c.post("/api/live/risk", json={"key": "h1_trend", "lots": 0.03, "code": A.totp_at(so, int(time.time() // 30) + 1)}, headers=h)
    assert r.status_code == 200 and ctx.cfg["h1_trend_account"]["lots"] == 0.03
    r = c.post("/api/live/risk", json={"key": "h1_trend", "lots": 0}, headers=h)          # back to risk sizing: no code
    assert r.status_code == 200 and ctx.cfg["h1_trend_account"]["lots"] == 0
    assert c.post("/api/live/risk", json={"key": "h1_trend", "lots": 0.5}, headers=h).status_code == 400


def _pos(side=1, stop=2690.0, rr=99.0, meta=None):
    p = Position("XAUUSD", side, "gold_breakout", stop, stop, 10.0, rr, None, bias_mode="n/a")
    p.add_leg(Leg(3.0, 2700.0, None, "initial"))
    p.meta.update(meta or {})
    return p


def test_position_dollars():
    p = _pos()
    assert posinfo.money(p, 1.0, posinfo.fixed_target(p)) == {"risk_usd": 30.0, "locked_usd": 0.0,
                                                             "initial_risk_usd": 30.0, "target_usd": None}
    p.stop = 2705.0                                                         # trailed into profit
    m = posinfo.money(p, 1.0, None)
    assert m["risk_usd"] == 0.0 and m["locked_usd"] == 15.0
    q = _pos(rr=2.0)
    assert posinfo.fixed_target(q) == 2720.0 and posinfo.money(q, 1.0, 2720.0)["target_usd"] == 60.0
    assert posinfo.fixed_target(_pos(meta={"target": 2750.0})) == 2750.0


def test_bias_against_the_trade():
    st = SimpleNamespace(bias={"XAUUSD": {"score": -0.6, "label": "BEARISH", "state": "BEARISH", "d": -1, "h4": -1, "h1": 1}})
    b = posinfo.bias(st, {"bias": {"min_align": 0.25}}, _pos())
    assert b["rel"] == "against" and b["label"] == "Bearish" and b["at_entry"] is None
    assert [t["dir"] for t in b["tfs"]] == [-1, -1, 1]
    assert posinfo.bias(st, {"bias": {"min_align": 0.25}}, _pos(side=-1))["rel"] == "with"
    assert posinfo.bias(SimpleNamespace(bias={}), {}, _pos()) is None


def test_a_lot_the_broker_cannot_fill_is_refused_when_set(tmp_path):
    cfg = cfg_at(tmp_path, {"rules": 0.20, "lots": 0.50})
    cfg["instruments"]["NDQ"].update(multiplier=1, qty_step=0.1, min_units=0.1, margin_rate=0.05)
    with pytest.raises(ValueError, match="smallest is 0.1"):
        RC.set_lots(cfg, "c10", 0.03, "sam")
    with pytest.raises(ValueError, match="steps of 0.1"):
        RC.set_lots(cfg, "c10", 0.25, "sam")
    assert RC.set_lots(cfg, "c10", 0.3, "sam")["new"] == 0.3


def _playbook_order(tmp_path, monkeypatch, gold_lots, sym="XAUUSD", stop_pct=0.002, margin_rate=0.05):
    """One playbook entry through the real RiskAgent on a paper broker."""
    import asyncio

    import pandas as pd

    from fxagents.agents.trading import RiskAgent
    from fxagents.models import Signal
    from tests.test_playbook import make_ctx
    ctx = make_ctx(tmp_path, [])
    ctx.cfg["live_app"] = {"ceilings": {"playbook": 0.05}}
    ctx.cfg["risk"].update(risk_per_trade_pct=0.01, main_capital_frac=0.5, max_margin_pct_per_position=0.40,
                           max_margin_pct_total=0.80, playbook_gold_lots=gold_lots)
    ctx.cfg["instruments"][sym].update(multiplier=1, qty_step=1 if sym == "XAUUSD" else 0.1, min_units=0.1, max_units=200,
                                       tick_size=0.01, margin_rate=margin_rate)
    px = 2700.0
    ctx.state.last_prices[sym], ctx.state.equity = px, 2000.0
    ctx.state.now = pd.Timestamp("2026-09-30 09:45", tz="America/New_York")
    r = RiskAgent(ctx)
    monkeypatch.setattr(r, "dynamic_review", lambda *a, **k: None)
    sig = Signal(ts=ctx.state.now, symbol=sym, side=1, strategy="smc_mss:5m@pb-xau-d", entry=px,
                 stop=px * (1 - stop_pct), rr=1.0, reason="t", features={})
    grade = {"quality": .6, "confidence": .6, "source": "stub"}
    asyncio.run(r.on_request({"signal": sig, "record": {"ts": "t", "symbol": sym, "strategy": sig.strategy, "side": 1, "entry": px, "stop": sig.stop},
                              "grade": grade, "playbook": {"mgmt": "std", "max_per_symbol": 3}}))
    return next(iter(ctx.state.positions.values()), None), ctx.journal.signals(1)[0]["why"]


def test_playbook_gold_lot_is_what_trades(tmp_path, monkeypatch):
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir(); (tmp_path / "c").mkdir()
    p, why = _playbook_order(tmp_path / "a", monkeypatch, 0)            # by risk: $10 ÷ $5.4 → 1 oz
    assert p.open_qty == 1 and "1.00% risk" in why
    p, why = _playbook_order(tmp_path / "b", monkeypatch, 0.03)
    assert p.open_qty == 3 and "fixed 0.03 lot" in why and p.meta["sizing"] == "fixed 0.03 lot"
    p, why = _playbook_order(tmp_path / "c", monkeypatch, 0.03, stop_pct=0.01)      # $27 stop: 5% of half = $50 → 1 oz
    assert p.open_qty == 1 and "5% risk ceiling" in why


def test_playbook_gold_lot_leaves_ndq_alone(tmp_path, monkeypatch):
    p, why = _playbook_order(tmp_path, monkeypatch, 0.03, sym="NDQ")
    assert "fixed" not in why


def test_pips_for_the_detail_view(tmp_path):
    cfg = cfg_at(tmp_path)
    p = _pos(rr=2.0)
    p.last_price = 2705.0
    assert posinfo.pips(cfg, p, 2720.0) == {"pip_word": "pips", "pips_now": 50.0, "pips_to_stop": 150.0,
                                            "pips_to_target": 150.0, "pips_risk": 100.0}
