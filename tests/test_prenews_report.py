"""The pre-news report classifies account trades the safety step touched (Dec 16 2026)."""
import json

from fxagents.prenews_report import classify


def test_classify():
    assert classify({"exit_reason": "pre-news: CPI"}) == "closed before news"
    ev = [{"kind": "stop_moved", "why": "pre-news CPI"}]
    assert classify({"exit_reason": "stop", "events": json.dumps(ev)}) == "stop locked +0.1R before news"
    assert classify({"exit_reason": "time", "events": "[]"}) == "untouched"
