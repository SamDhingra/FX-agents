"""Owner risk controls (Dec 14 2026): per-book risk and account limits changed from the live dashboard, inside config
ceilings, saved across restarts; raising needs an authenticator code; the rule books read risk at every trade; the
playbook can be sized on half the account and limited to listed strategies."""
from __future__ import annotations

import copy
import time

import pytest

from fxagents import risk_controls as RC
from fxagents.agents.playbook_trader import cell_allowed
from fxagents.config import load_config
from fxagents.live import auth as A
from tests.test_live import live_client, login


def cfg_at(tmp_path, ceilings=None):
    cfg = copy.deepcopy(load_config("config.yaml"))
    cfg["storage"]["db_path"] = str(tmp_path / "journal.sqlite")
    cfg["live_app"] = {"enabled": True, "ceilings": ceilings or {"rules": 0.20, "playbook": 0.05}}
    return cfg


def test_set_value_respects_the_ceiling_and_survives_a_restart(tmp_path):
    cfg = cfg_at(tmp_path)
    assert RC.ceiling(cfg, "gold_breakout") == 0.20 and RC.ceiling(cfg, "playbook") == 0.05
    RC.set_value(cfg, "gold_breakout", 0.15, "sam")
    assert cfg["gold_breakout_account"]["risk_pct"] == 0.15
    with pytest.raises(ValueError, match="ceiling"):
        RC.set_value(cfg, "playbook", 0.06, "sam")
    with pytest.raises(ValueError, match="above 0"):
        RC.set_value(cfg, "c10", 0, "sam")
    with pytest.raises(ValueError, match="unknown"):
        RC.set_value(cfg, "everything", 0.01, "sam")
    fresh = cfg_at(tmp_path)                                   # a restart: the saved value comes back
    assert fresh["gold_breakout_account"]["risk_pct"] != 0.15
    assert RC.load(fresh) == {"gold_breakout": 0.15} and fresh["gold_breakout_account"]["risk_pct"] == 0.15
    lower = cfg_at(tmp_path, {"rules": 0.05})                  # the ceiling was lowered in the file → clamped
    RC.load(lower)
    assert lower["gold_breakout_account"]["risk_pct"] == 0.05
    v = RC.view(fresh, 2000)
    row = next(r for r in v["items"] if r["key"] == "gold_breakout")
    assert row["risk_usd"] == 300.0 and v["history"][-1]["new"] == 0.15


def test_playbook_risk_counts_on_its_share_of_the_account(tmp_path):
    cfg = cfg_at(tmp_path)
    cfg["risk"]["main_capital_frac"] = 0.5
    RC.set_value(cfg, "playbook", 0.04, "sam")
    row = next(r for r in RC.view(cfg, 2000)["items"] if r["key"] == "playbook")
    assert row["capital_frac"] == 0.5 and row["risk_usd"] == 40.0          # 4% of the $1,000 half


def test_default_ceilings_are_small_when_the_file_sets_none(tmp_path):
    cfg = cfg_at(tmp_path)
    cfg["live_app"] = {"enabled": True}
    assert RC.ceiling(cfg, "gold_breakout") == 0.02 and RC.ceiling(cfg, "playbook") == 0.01


def test_rule_books_read_risk_at_every_trade(tmp_path):
    from types import SimpleNamespace
    from fxagents.agents.breakout_trader import BreakoutTrader
    from fxagents.agents.c10_trader import C10Trader
    from fxagents.agents.h1_trend_trader import H1VolTrendTrader
    cfg = cfg_at(tmp_path)
    for key, cls in (("gold_breakout_account", BreakoutTrader), ("c10_account", C10Trader),
                     ("h1_trend_account", H1VolTrendTrader)):
        t = cls.__new__(cls)
        t.cfg, t.on_account = cfg, True
        t._risk_src = cfg[key]
        cfg[key]["risk_pct"] = 0.03
        assert t.risk_pct == 0.03
        RC.set_value(cfg, {"gold_breakout_account": "gold_breakout", "c10_account": "c10",
                           "h1_trend_account": "h1_trend"}[key], 0.12, "sam")
        assert t.risk_pct == 0.12                                           # no restart needed


def test_account_allowlist():
    cfg = {"playbook": {"account_allow": {"NDQ": ["trend_breakout", "smc_mss", "zone_confluence"],
                                           "XAUUSD": ["smc_mss:5min", "smc_bos_retest:15min", "dtfx_close_fib:3min"]}}}
    assert cell_allowed(cfg, "trend_breakout", "NDQ", "30min") and cell_allowed(cfg, "smc_mss", "NDQ", "3min")
    assert cell_allowed(cfg, "smc_mss", "XAUUSD", "5min") and not cell_allowed(cfg, "smc_mss", "XAUUSD", "3min")
    assert cell_allowed(cfg, "dtfx_close_fib", "XAUUSD", "3m") and not cell_allowed(cfg, "dtfx_close_fib", "NDQ", "3min")
    assert not cell_allowed(cfg, "ict_amd", "US30", "3min")                 # US30 not listed: never on the account
    assert cell_allowed(cfg, "ict_amd", "US30", "3min", shadow=True)        # paper books are never filtered
    assert cell_allowed({"playbook": {}}, "anything", "NDQ", "5min")        # no list = every cell


def test_risk_endpoint_needs_a_code_to_raise_not_to_lower(tmp_path, monkeypatch):
    c, ctx, au, so, sm = live_client(tmp_path, monkeypatch)
    ctx.cfg["live_app"]["ceilings"] = {"rules": 0.20, "playbook": 0.05}
    ctx.cfg["playbook"]["account_allow"] = {"XAUUSD": ["smc_mss:5min"]}
    ctx.state.equity = 2000.0
    h = {"x-fx": "1"}
    assert c.get("/api/live/risk").status_code == 401
    login(c, "sam", "owner password 123", so)
    r = c.get("/api/live/risk").json()
    assert {i["key"] for i in r["items"]} >= {"gold_breakout", "h1_trend", "c10", "playbook", "daily_loss_limit_pct"}
    assert r["strategies"] == [{"symbol": "XAUUSD", "setup": "smc_mss", "tf": "5min", "cells": []}]   # no playbook loaded
    old = ctx.cfg["gold_breakout_account"]["risk_pct"]
    assert c.post("/api/live/risk", json={"key": "gold_breakout", "value": 0.10}, headers=h).status_code == 403
    assert c.post("/api/live/risk", json={"key": "gold_breakout", "value": 0.10, "code": "000000"}, headers=h).status_code == 403
    assert ctx.cfg["gold_breakout_account"]["risk_pct"] == old
    r = c.post("/api/live/risk", json={"key": "gold_breakout", "value": 0.10,
                                       "code": A.totp_at(so, int(time.time() // 30) + 1)}, headers=h)
    assert r.status_code == 200 and ctx.cfg["gold_breakout_account"]["risk_pct"] == 0.10
    r = c.post("/api/live/risk", json={"key": "gold_breakout", "value": 0.05}, headers=h)   # lowering: no code
    assert r.status_code == 200 and ctx.cfg["gold_breakout_account"]["risk_pct"] == 0.05
    r = c.post("/api/live/risk", json={"key": "playbook", "value": 0.30}, headers=h)    # refused before any code
    assert r.status_code == 400 and "ceiling" in r.text
    assert sum(a["action"] == "risk" for a in au.audit()) == 2
    m = c.__class__(c.app, base_url="https://live.example")
    login(m, "raj", "member password 123", sm)
    assert m.get("/api/live/risk").status_code == 403
