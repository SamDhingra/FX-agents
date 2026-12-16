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
