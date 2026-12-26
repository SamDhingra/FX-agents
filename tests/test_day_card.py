"""Dec 25 2026: the after-the-close recap card, one-tap trade tags, and phone alerts that open the exact trade."""
import asyncio
from types import SimpleNamespace

import pandas as pd
import pytest

from fxagents.dashboard import extras
from fxagents.journal import Journal
from tests.test_notifier import FakeClient, make, pos

NY = "America/New_York"
T = lambda s: pd.Timestamp(s, tz=NY)


@pytest.mark.parametrize("now,end,show", [
    ("2026-12-17 17:00", "2026-12-17 17:00", True), ("2026-12-17 16:59", "2026-12-16 17:00", False),
    ("2026-12-18 07:59", "2026-12-17 17:00", True), ("2026-12-18 08:00", "2026-12-17 17:00", False),
    ("2026-12-20 12:00", "2026-12-18 17:00", True), ("2026-12-20 17:00", "2026-12-18 17:00", False),
    ("2026-12-21 17:05", "2026-12-21 17:00", True)])
def test_day_window(now, end, show):
    a, b, fresh = extras.day_window(T(now))
    assert b == T(end) and a == b - pd.Timedelta(days=1) and fresh is show


def _ctx(tmp_path, now):
    j = Journal(str(tmp_path / "j.sqlite"))
    for i, (cl, pnl, r) in enumerate([("2026-12-16T16:30:00-05:00", 99, 9), ("2026-12-16T18:10:00-05:00", -10.5, -1),
                                      ("2026-12-17T09:00:00-05:00", 25.5, 1.4)]):
        j.db.execute("INSERT INTO trades(id,symbol,side,strategy,status,opened,closed,realized,r_multiple) VALUES(?,?,?,?,?,?,?,?,?)",
                     (f"t{i}", "XAUUSD", "LONG", "gold_breakout", "closed", cl, cl, pnl, r))
    for act, why in [("taken", "qty 1 (fixed 0.03 lot, cut to the margin room)"), ("taken", "qty 3 (fixed 0.03 lot)"),
                     ("rejected", "cut to nothing")]:
        j.db.execute("INSERT INTO signals(ts,symbol,strategy,action,why) VALUES(?,?,?,?,?)", ("2026-12-17T03:00:00-05:00", "XAUUSD", "x", act, why))
    return SimpleNamespace(cfg={"timezone": NY}, state=SimpleNamespace(now=T(now)), journal=j)


def test_card_covers_the_trading_day_and_reports_cut_sizes(tmp_path):
    d = extras.day_card(_ctx(tmp_path, "2026-12-17 17:20"))
    assert d["show"] and [t["id"] for t in d["trades"]] == ["t1", "t2"]          # 16:30 the day before belongs to the 16th
    assert (d["pnl"], d["wins"], d["best"], d["worst"]) == (15.0, 1, "t2", "t1")
    assert len(d["cuts"]) == 1 and "margin room" in d["cuts"][0]["why"]


def test_tags_keep_the_grade_and_drop_unknown_ones(tmp_path):
    c = _ctx(tmp_path, "2026-12-17 17:20")
    extras.set_trade_tags(c.journal, "t2", ["chop"], ["chop", "news"])
    c.journal.db.execute("UPDATE live_review SET grade=4, lesson='wait' WHERE trade_id='t2'")
    assert extras.set_trade_tags(c.journal, "t2", ["news", "<b>"], ["chop", "news"]) == ["news"]
    assert tuple(c.journal.db.execute("SELECT grade, lesson FROM live_review").fetchone()) == (4, "wait")
    assert [t["tags"] for t in extras.day_card(c)["trades"]] == [[], ["news"]]


def test_alerts_link_to_the_trade_only_when_an_address_is_set(monkeypatch):
    a, _ = make(monkeypatch)
    a.cfg["dashboard"]["public_url"] = ""
    asyncio.run(a.on_open(pos()))
    assert "href" not in FakeClient.posts[-1]["json"]["text"]
    a.cfg["dashboard"]["public_url"] = "https://fx.example.com/"
    p = pos(); asyncio.run(a.on_open(p))
    assert f'href="https://fx.example.com/?trade={p.id}"' in FakeClient.posts[-1]["json"]["text"]
    asyncio.run(a.on_close({"position": p, "price": 2420.0}))
    assert f"?trade={p.id}" in FakeClient.posts[-1]["json"]["text"]
    a.cfg["dashboard"]["public_url"] = "javascript:alert(1)"
    assert a.trade_link(p) is None
