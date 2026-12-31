"""Buying (capped, never twice) and judging the gold flow data."""
import httpx
import numpy as np
import pandas as pd
import pytest

from fxagents import gold_flow as F
from fxagents import gold_flow_buy as B
from fxagents import gold_flow_judge as J
from fxagents import gold_trail as GT
from tests.test_gold_smc import m1

HEAD = "ts_recv,ts_event,rtype,publisher_id,instrument_id,action,side,depth,price,size,flags,ts_in_delta,sequence\n"


def server(usd=0.01, answer=None, log=None):
    def h(req):
        if req.method == "GET":
            return httpx.Response(200, json=usd)
        q = dict(httpx.QueryParams(req.content.decode()))
        if log is not None:
            log.append(q)
        return answer(q) if answer else httpx.Response(200, text=HEAD)
    return httpx.Client(transport=httpx.MockTransport(h))


def no_wait(_):
    pass


def test_buys_exactly_the_windows_once(tmp_path):
    w, log = F.windows(m1(20)), []
    led = B.run(w, server(log=log), tmp_path, wait=no_wait)
    assert len(log) == len(w) and led.spent == pytest.approx(0.01 * len(w))
    assert {q["end"] for q in log} == {f"{e:%Y-%m-%dT%H:%M}" for e in w.end}          # not a minute past the fill's start
    assert all(q["schema"] == "trades" and q["symbols"] == "GC.v.0" and q["stype_in"] == "continuous" for q in log)
    B.run(w, server(log=log), tmp_path, wait=no_wait)
    assert len(log) == len(w)


def test_over_the_limit_buys_nothing(tmp_path):
    w, log = F.windows(m1(20)), []
    with pytest.raises(B.OverCap):
        B.run(w, server(usd=1.0, log=log), tmp_path, wait=no_wait)
    assert log == [] and B.CAP == 6.0


def test_broken_downloads_count_and_the_ledger_stops_them(tmp_path):
    w, log = F.windows(m1(20)).iloc[:3], []

    def broken(q):
        raise httpx.ReadError("cut off")
    with pytest.raises(B.OverCap):
        B.run(w, server(usd=0.1, answer=broken, log=log), tmp_path, cap=0.35, workers=1, wait=no_wait)
    assert len(log) == 3 and B.Ledger(tmp_path / "ledger.csv").spent == pytest.approx(0.3)
    assert not list(tmp_path.glob("*.csv.gz"))


def test_a_refused_request_is_not_counted_and_odd_answers_are_not_saved(tmp_path):
    w = F.windows(m1(20))
    with pytest.raises(F.Refused):
        B.run(w, server(answer=lambda q: httpx.Response(422, text="no")), tmp_path, wait=no_wait)
    assert B.Ledger(tmp_path / "ledger.csv").spent == pytest.approx(0)
    with pytest.raises(F.Refused, match="unexpected answer"):
        B.run(w, server(answer=lambda q: httpx.Response(200, text="<html>")), tmp_path, wait=no_wait)
    assert not list(tmp_path.glob("*.csv.gz"))


def test_only_the_priced_windows_are_approved(tmp_path):
    w = F.windows(m1(20))
    w.assign(usd=0.1).to_csv(tmp_path / "w.csv", index=False)
    B.approved(w, tmp_path / "w.csv")
    with pytest.raises(SystemExit, match="not the ones"):
        B.approved(w.iloc[1:], tmp_path / "w.csv")


def test_flow_counts_only_the_minutes_before_the_fill():
    end = pd.Timestamp("2025-03-04 07:07", tz="UTC")
    at = lambda s: (end + pd.Timedelta(seconds=s)).as_unit("ns").value
    d = pd.DataFrame({"ts_recv": [at(-1), at(-600), at(-900), at(-901), at(0), at(-5)], "side": ["B", "A", "B", "A", "A", "N"],
                      "size": [60, 20, 20, 500, 900, 7]})
    r = J.flows(d, end, 1)
    assert r["n15"] == 100 and r["flow15"] == pytest.approx(0.6) and r["none15"] == 7
    assert J.flows(d, end, -1)["flow15"] == pytest.approx(-0.6)
    assert np.isnan(J.flows(d.iloc[1:2], end, 1)["flow15"])                             # under 50 contracts


def _fill(store, data, side_of):
    store.mkdir(parents=True, exist_ok=True)
    t = GT.trades(data)
    for e, s, r in zip(t.entry_time, t.side, t.R_base):
        ts = (e - pd.Timedelta("2min")).as_unit("ns").value
        B.save(B.path(store, e - pd.Timedelta("60min")), "ts_recv,side,size\n" + (f"{ts},{side_of(s, r)},100\n" if side_of(s, r) else ""))
    return t


def test_a_perfect_signal_passes_and_is_judged_once(tmp_path):
    data = m1(420, seed=3)
    t = _fill(tmp_path / "s", data, lambda s, r: "B" if (s > 0) == (r > 0) else "A")
    j = J.run(data, tmp_path / "s", tmp_path / "o")
    assert j["pass"] and j["skipped"] == int((t.R_base <= 0).sum()) and j["d"] > j["free_d"]
    assert "**PASS**" in (tmp_path / "o" / "report.md").read_text()
    with pytest.raises(SystemExit, match="judged once"):
        J.run(data, tmp_path / "s", tmp_path / "o")


def test_empty_days_are_kept_and_missing_ones_stop_the_test(tmp_path):
    data = m1(40)
    t = _fill(tmp_path / "s", data, lambda s, r: "")
    j = J.run(data, tmp_path / "s", tmp_path / "o")
    assert j["skipped"] == 0 and not j["pass"] and "**Closed." in (tmp_path / "o" / "report.md").read_text()
    B.path(tmp_path / "s", t.entry_time[0] - pd.Timedelta("60min")).unlink()
    with pytest.raises(SystemExit, match="1 windows are not bought"):
        J.run(data, tmp_path / "s", tmp_path / "o2")
    assert not (tmp_path / "o2").exists()
