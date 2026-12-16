"""The pre-news report classifies account trades the safety step touched (Dec 16 2026)."""
import json

from fxagents.prenews_report import classify


def test_classify():
    assert classify({"exit_reason": "pre-news: CPI"}) == "closed before news"
    ev = [{"kind": "stop_moved", "why": "pre-news CPI"}]
    assert classify({"exit_reason": "stop", "events": json.dumps(ev)}) == "stop locked +0.1R before news"
    assert classify({"exit_reason": "time", "events": "[]"}) == "untouched"


def test_pairs_with_the_paper_trade_of_the_same_day():
    from fxagents.prenews_report import pair
    acc = {"symbol": "XAUUSD", "side": "LONG", "opened": "2026-12-01T07:00:30-05:00"}
    paper = [{"symbol": "XAUUSD", "side": "LONG", "opened": "2026-12-01T07:00:00-05:00", "r_multiple": 1.8},
             {"symbol": "XAUUSD", "side": "LONG", "opened": "2026-12-02T07:00:00-05:00", "r_multiple": -1.0},
             {"symbol": "XAUUSD", "side": "SHORT", "opened": "2026-12-01T07:01:00-05:00", "r_multiple": 0.5}]
    assert pair(acc, paper)["r_multiple"] == 1.8
    assert pair({**acc, "opened": "2026-12-03T07:00:00-05:00"}, paper) is None


def test_counts_entries_skipped_for_news(tmp_path):
    import pandas as pd
    from fxagents.journal import Journal
    from fxagents.prenews_report import _signal_counts
    j = Journal(str(tmp_path / "j.sqlite"))
    now = pd.Timestamp.now(tz="UTC")
    for action, why in (("taken", "qty 1"), ("rejected", "news blackout: CPI"), ("rejected", "max open positions")):
        j.add_signal({"ts": now.isoformat(), "symbol": "XAUUSD", "strategy": "gold_breakout", "side": 1, "entry": 1.0,
                      "stop": 0.9, "action": action, "why": why, "quality": None, "confidence": None})
    c = _signal_counts(str(tmp_path / "j.sqlite"), "gold_breakout", now - pd.Timedelta(days=1))
    assert c == {"taken": 1, "news": 1, "other": 1}
