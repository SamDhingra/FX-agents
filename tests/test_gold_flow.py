"""The price check for the gold flow test (registered Dec 31 2026): right windows, right questions, never a purchase."""
import inspect

import httpx
import pandas as pd
import pytest

from fxagents import gold_flow as F
from fxagents import gold_trail as GT
from tests.test_gold_smc import m1

T = lambda s: pd.Timestamp(s, tz="UTC")


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), auth=("db-secret", ""))


def test_windows_are_the_books_entries_and_stop_before_the_fill_minute():
    d = m1(30)
    w, t = F.windows(d), GT.trades(d)
    assert len(w) == len(t) >= 15 and list(w.end) == list(t.entry_time) and list(w.side) == list(t.side)
    assert ((w.end - w.start) == pd.Timedelta("60min")).all()


def test_asks_only_the_free_price_address_for_the_registered_data():
    seen = []

    def h(req):
        seen.append(req)
        return httpx.Response(200, json=0.02)
    assert F.price(client(h), T("2025-03-04 06:07"), T("2025-03-04 07:07")) == 0.02
    q = dict(seen[0].url.params)
    assert seen[0].method == "GET" and str(seen[0].url).startswith("https://hist.databento.com/v0/metadata.get_cost?")
    assert q == {"dataset": "GLBX.MDP3", "schema": "trades", "symbols": "GC.v.0", "stype_in": "continuous",
                 "start": "2025-03-04T06:00", "end": "2025-03-04T07:10"}
    assert "db-secret" not in str(seen[0].url)
    src = inspect.getsource(F)
    assert "get_range" not in src and "submit_job" not in src and ".post(" not in src


def test_busy_server_is_retried_and_a_bad_key_stops_without_showing_it():
    n, waits = [], []

    def busy(req):
        n.append(1)
        return httpx.Response(429, headers={"retry-after": "3"}) if len(n) < 3 else httpx.Response(200, json=0.5)
    assert F.price(client(busy), T("2025-03-04 06:00"), T("2025-03-04 07:00"), wait=waits.append) == 0.5 and waits == [3, 3]
    with pytest.raises(F.Refused) as e:
        F.price(client(lambda r: httpx.Response(401, text="db-secret")), T("2025-03-04 06:00"), T("2025-03-04 07:00"))
    assert "db-secret" not in str(e.value)


def test_a_stopped_run_carries_on_and_the_report_adds_up(tmp_path):
    w = F.windows(m1(30))
    calls = []

    def dies(req):
        calls.append(1)
        return httpx.Response(200, json=0.1) if len(calls) == 1 else httpx.Response(422, text="no")
    with pytest.raises(F.Refused):
        F.quote(w, client(dies), tmp_path, workers=1)
    calls.clear()

    def ok(req):
        calls.append(1)
        return httpx.Response(200, json=0.1)
    q = F.quote(w, client(ok), tmp_path)
    assert len(calls) == len(w) - 1 and q.usd.notna().all()                 # the first answer was kept
    text = F.report(q)
    assert f"${0.1 * len(w):,.2f}" in text and "Nothing was bought" in text and "fits in" in text
    assert "more than Databento's $125" in F.report(q.assign(usd=50.0))


def test_no_key_says_where_to_put_it(monkeypatch):
    monkeypatch.delenv("DATABENTO_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="never in chat"):
        F.main([])
