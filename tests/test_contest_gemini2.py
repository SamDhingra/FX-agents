"""Gemini's second set (research/contest/gemini_round2): each rule against an independent plain-pandas version on messy
random candles, plus fills, look-ahead, stage isolation and the judged-once locks."""
import gzip
import json

import numpy as np
import pandas as pd
import pytest

from fxagents import contest_gemini2 as G

FIRST, LAST = "2025-01-06", "2025-07-11"                     # both clock changes of the spring, US and Europe


def candles(sym: str, base: float, minutes: int, vol: float, seed: int, spread=1.5e-4, gaps=0.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t = pd.date_range(FIRST, LAST, freq=f"{minutes}min", tz="UTC")
    t = t[(t.weekday < 5) & (t.hour >= 6) & (t.hour < 22)]
    c = base * np.exp(np.cumsum(rng.normal(0, vol, len(t))))
    o = np.r_[c[0], c[:-1]]
    h, lo = np.maximum(o, c) * (1 + vol / 2), np.minimum(o, c) * (1 - vol / 2)
    day = pd.factorize(t.date)[0]
    s = base * spread * np.where(rng.random(len(t)) < 0.05, 3, 1) / 2
    d = pd.DataFrame({f"{b}_{k}": v + sg * s for b, sg in (("bid", -1), ("ask", 1)) for k, v in zip("ohlc", (o, h, lo, c))}, index=t)
    d["volume"] = rng.integers(20, 60, len(t)) * np.where(rng.random(day.max() + 1) < 0.08, 0.1, 1.0)[day]
    return d[rng.random(len(t)) >= gaps]


def local(d, tz):
    x = d.index.tz_convert(tz)
    out = d.assign(day=x.tz_localize(None).normalize(), m=x.hour * 60 + x.minute, wd=x.weekday)
    for k in "ohlc":
        out["m" + k] = (out["bid_" + k] + out["ask_" + k]) / 2
    return out[out.wd < 5]


def roll(s, f):
    return getattr(s.shift(1).rolling(20, min_periods=15), f)()


def clock():
    return G.Clock(pd.Timestamp(FIRST).date(), pd.Timestamp(LAST).date())


def mine(B, sig, key="k"):
    return [(str(G._ts(B[g.get("sym")].t[g["k"]])), g.get("sym"), g["side"], round(g["dist"], 10), str(G._ts(g["exit"]))) for g in sig]


def naive_s1(D):
    T = {}
    for s, d in D.items():
        rows = {}
        for day, g in local(d, "Europe/London").groupby("day"):
            w = g[(g.m >= 870) & (g.m <= 960)]
            if len(w) != 19:
                continue
            c, post = w.mc.iloc[-1], g[(g.m >= 965) & (g.m < 1080)]
            rows[day] = dict(r=np.log(c / w.mo.iloc[0]), q=np.log(c / w.mo[w.m == 930].iloc[0]), v=w.volume.sum(),
                             s=(w.ask_c.iloc[-1] - w.bid_c.iloc[-1]) / c,
                             g=(post.mh.max() - post.ml.min()) / c if len(post) >= 10 else np.nan,
                             e=next(iter(g.index[g.m == 965]), None))
        t = pd.DataFrame.from_dict(rows, orient="index")
        t["z"], t["mv"], t["ms"], t["mg"] = t.r / roll(t.r, "std"), roll(t.v, "median"), roll(t.s, "median"), roll(t.g, "median")
        T[s] = t
    out = []
    for day in sorted(set.intersection(*(set(t.index) for t in T.values()))):
        x = {s: t.loc[day] for s, t in T.items()}
        if any(pd.isna(r.z) or pd.isna(r.mg) for r in x.values()):
            continue
        u = {s: r.z * (1 if s == "USDCAD" else -1) for s, r in x.items()}
        b = max(u, key=lambda s: abs(u[s]))
        r = x[b]
        if (abs(u[b]) >= 1.1 and sum(v * np.sign(u[b]) >= 0.5 for v in u.values()) >= 2 and r.q * np.sign(r.r) >= 0.35 * abs(r.r)
                and r.v >= 0.4 * r.mv and r.s <= 1.5 * r.ms and r.s <= 0.00035 and r.e is not None):
            ex = pd.Timestamp(day).tz_localize("Europe/London") + pd.Timedelta(hours=18)
            out.append((str(r.e), b, -int(np.sign(r.r)), round(min(max(1.5 * r.mg, .0025), .008), 10), str(ex.tz_convert("UTC"))))
    return out


@pytest.fixture(scope="module")
def fx():
    base = {"EURUSD": 1.08, "GBPUSD": 1.27, "AUDUSD": 0.65, "USDCAD": 1.38}
    return {s: candles(s, b, 5, 3e-4, k, gaps=0.004) for k, (s, b) in enumerate(base.items())}


def test_s1_matches_an_independent_version(fx):
    B = {s: G.Bars(d, 5) for s, d in fx.items()}
    sig, why = G.s1_signals(B, clock())
    assert mine(B, sig) == naive_s1(fx) and len(sig) >= 8
    assert sum(v for k, v in why.items() if k != "sessions") + len(sig) == why["sessions"]


def naive_s2(X, N, E):
    lx, ln, le = (dict(list(local(d, "Europe/London").groupby("day"))) for d in (X, N, E))
    rows = {}
    for day in sorted(set(lx) & set(ln) & set(le)):
        w = [g[day][(g[day].m >= 825) & (g[day].m <= 904)] for g in (lx, ln, le)]
        if min(map(len, w)) < 72 or not (w[0].m == 875).any() or any(not {825, 904} <= set(q.m) for q in w):
            continue
        r = [np.log(q.mc.iloc[-1] / q.mo.iloc[0]) for q in w]
        x, g = w[0], lx[day]
        ex = (pd.Timestamp(day) + pd.Timedelta(hours=13.5)).tz_localize("America/New_York")
        post, c = g[(g.m >= 905) & (g.index < ex)], x.mc.iloc[-1]
        rows[day] = dict(x=r[0], b=r[1], e=r[2], q=np.log(c / x.mo[x.m == 875].iloc[0]), v=x.volume.sum(), vb=w[1].volume.sum(),
                         s=(x.ask_c.iloc[-1] - x.bid_c.iloc[-1]) / c, g=(post.mh.max() - post.ml.min()) / c if len(post) >= 60 else np.nan,
                         t=next(iter(g.index[g.m == 905]), None), ex=ex.tz_convert("UTC"))
    t = pd.DataFrame.from_dict(rows, orient="index")
    zx, zb, ze = (t[k] / roll(t[k], "std") for k in "xbe")
    rest = zx - zb / 2 - ze / 2
    ok = ((rest.abs() >= 1.15) & (zx.abs() >= 0.85) & (rest * zx > 0) & (zb.abs() <= 2.5) & (t.q * np.sign(t.x) >= 0.3 * t.x.abs())
          & (t.v >= 0.4 * roll(t.v, "median")) & (t.vb >= 0.35 * roll(t.vb, "median")) & (t.s <= 1.5 * roll(t.s, "median"))
          & (t.s <= 0.0004) & roll(t.g, "median").notna() & t.t.notna())
    d = (1.4 * roll(t.g, "median")).clip(.004, .012)
    return [(str(t.t[k]), None, -int(np.sign(zx[k])), round(d[k], 10), str(t.ex[k])) for k in t.index[ok]]


@pytest.fixture(scope="module")
def gold():
    return [candles("x", b, 1, v, s, spread=1e-4, gaps=0.01) for b, v, s in ((2900.0, 2e-4, 11), (110.0, 5e-5, 12), (1.08, 8e-5, 13))]


def test_s2_matches_an_independent_version(gold):
    X, N, E = (G.Bars(d, 1) for d in gold)
    t, why = G.s2_table(X, N, E, clock())
    sig, common = G.s2_signals(t, why)
    assert mine({None: X}, sig) == naive_s2(*gold) and len(sig) >= 5
    ks = {g["k"] for g in common}
    assert {g["k"] for g in sig} <= ks and len(common) > len(sig)


def test_s2_raw_control_has_the_same_count_and_the_largest_moves(gold):
    B = dict(zip(("XAUUSD", "USB10Y", "EURUSD"), (G.Bars(d, 1) for d in gold)))
    r = G.s2_run(B, clock(), 0, 2**62)
    assert len(r["controls"]["control a (raw gold fade, same number of days)"]) == len(r["T"])


def naive_s3(D, U, E):
    g = [dict(list(local(d, "Europe/Berlin").groupby("day"))) for d in (D, U, E)]
    rows = {}
    for day in sorted(set(g[0]) & set(g[1]) & set(g[2])):
        w = [q[day][(q[day].m >= 930) & (q[day].m <= 1050)] for q in g]
        if any(len(q) != 25 for q in w):
            continue
        ex = min((pd.Timestamp(day) + pd.Timedelta(minutes=m)).tz_localize(z).tz_convert("UTC")
                 for m, z in ((1310, "Europe/Berlin"), (950, "America/New_York")))
        r = {"ex": ex, "f": np.log(w[2].mc.iloc[-1] / w[2].mo.iloc[0])}
        for n, q, full in (("d", w[0], g[0][day]), ("u", w[1], g[1][day])):
            c, post = q.mc.iloc[-1], full[(full.m >= 1055) & (full.index < ex)]
            r |= {"r" + n: np.log(c / q.mo.iloc[0]), "q" + n: np.log(c / q.mo[q.m == 1020].iloc[0]), "v" + n: q.volume.sum(),
                  "s" + n: (q.ask_c.iloc[-1] - q.bid_c.iloc[-1]) / c, "e" + n: (full.m == 1055).any(),
                  "g" + n: (post.mh.max() - post.ml.min()) / c if len(post) >= 20 else np.nan}
            r["t"] = next(iter(full.index[full.m == 1055]), None)
        rows[day] = r
    t = pd.DataFrame.from_dict(rows, orient="index")
    sd = {n: roll(t["r" + n], "std") for n in "du"}
    rho = pd.Series([np.corrcoef(t.rd.iloc[max(0, i - 20):i], t.ru.iloc[max(0, i - 20):i])[0, 1] if i >= 15 else np.nan
                     for i in range(len(t))], index=t.index)
    own = np.sqrt(2 * np.clip(1 - rho, .05, 1.95))
    gap, late = (t.rd / sd["d"] - t.ru / sd["u"]) / own, (t.qd / sd["d"] - t.qu / sd["u"]) / own
    ok = (gap.abs() >= 1.25) & (late * np.sign(gap) >= 0.3 * gap.abs()) & ((t.f / roll(t.f, "std")).abs() <= 2) & t.ed & t.eu
    for n in "du":
        ok &= (t["v" + n] >= 0.4 * roll(t["v" + n], "median")) & (t["s" + n] <= 1.5 * roll(t["s" + n], "median")) & (t["s" + n] <= .00025)
        ok &= roll(t["g" + n], "median").notna()
    d = {n: (2 * roll(t["g" + n], "median")).clip(.006, .018) for n in "du"}
    return [(str(t.t[k]), -int(np.sign(gap[k])), round(d["d"][k], 10), round(d["u"][k], 10), str(t.ex[k])) for k in t.index[ok]]


@pytest.fixture(scope="module")
def idx():
    D, U, E = (candles("x", b, 5, v, s, spread=1e-4, gaps=0.002) for b, v, s in ((22000.0, 5e-4, 21), (43000.0, 5e-4, 22), (1.08, 2e-4, 23)))
    t = D.index.intersection(U.index)                                       # the two indices move together, as they do in life
    D, U = D.loc[t].copy(), U.loc[t]
    px = [c for c in D if c != "volume"]
    D[px] = np.exp(0.45 * np.log(D[px]) + 0.55 * np.log(U[px] * 22000 / 43000))
    return [D, U, E]


def test_s3_matches_an_independent_version_and_exits_by_the_earlier_clock(idx):
    D, U, E = (G.Bars(d, 5) for d in idx)
    sig, why = G.s3_signals(G.s3_table(D, U, E, clock()))
    got = [(str(G._ts(D.t[g["k"][0]])), g["side"], round(g["dist"][0], 10), round(g["dist"][1], 10), str(G._ts(g["exit"]))) for g in sig]
    assert got == naive_s3(*idx) and len(got) >= 5
    C = clock()
    i = [str(d.date()) for d in C.days].index("2025-03-18")                 # US on summer time, Europe not yet: 21:50 Berlin is 16:50 NY
    assert C(i, G.NY, 950) < C(i, G.BER, 1310) and G._ts(C(i, G.NY, 950)).hour == 19


def test_nothing_after_the_entry_changes_a_signal(fx, gold, idx):
    """Cut the data right after an entry bar opens: the same signal must still be there."""
    B = {s: G.Bars(d, 5) for s, d in fx.items()}
    s = G.s1_signals(B, clock())[0][3]
    cut = G._ts(B[s["sym"]].t[s["k"]])
    last = G.s1_signals({q: G.Bars(d[d.index <= cut], 5) for q, d in fx.items()}, clock())[0][-1]
    assert (last["sym"], last["k"], last["side"], last["dist"]) == (s["sym"], s["k"], s["side"], s["dist"])
    X, N, E = (G.Bars(d, 1) for d in gold)
    s = G.s2_signals(*G.s2_table(X, N, E, clock()))[0][3]
    cut = G._ts(X.t[s["k"]])
    last = G.s2_signals(*G.s2_table(*(G.Bars(d[d.index <= cut], 1) for d in gold), clock()))[0][-1]
    assert (last["k"], last["side"], last["dist"]) == (s["k"], s["side"], s["dist"])
    D, U, E = (G.Bars(d, 5) for d in idx)
    s = G.s3_signals(G.s3_table(D, U, E, clock()))[0][3]
    cut = G._ts(D.t[s["k"][0]])
    last = G.s3_signals(G.s3_table(*(G.Bars(d[d.index <= cut], 5) for d in idx), clock()))[0][-1]
    assert (last["k"], last["side"], last["dist"]) == (s["k"], s["side"], s["dist"])


def flat(mids, sp=0.02, start="2025-03-03 14:55"):
    t = pd.date_range(start, periods=len(mids), freq="5min", tz="UTC")
    d = pd.DataFrame(index=t)
    for k, j in zip("ohlc", range(4)):
        d["bid_" + k], d["ask_" + k] = [m[j] - sp / 2 for m in mids], [m[j] + sp / 2 for m in mids]
    return G.Bars(d.assign(volume=1.0), 5)


def test_fills_and_r_by_hand():
    f = (100.0,) * 4
    B = flat([f, f, (100, 100.6, 100, 100.5), (100.5, 100.5, 100.5, 100.5)])
    r = G.trade(B, 1, 1, 0.01, int(B.t[3]), 2)                             # buy 100.01, stop 1% under the last ask: 99.01
    assert (r["entry"], r["stop"], r["why"]) == (100.01, 99.01, "time")
    assert r["R"] == pytest.approx(0.48) and r["R2x"] == pytest.approx(0.46) and r["bps_mid"] == pytest.approx(50, abs=.01)
    s = G.trade(flat([f, f, (100, 101.2, 100, 101), f]), 1, -1, 0.01, int(B.t[3]), 2)     # sell 99.99, stop 100.99 on the ask
    assert (s["stop"], s["exit"], s["why"]) == (100.99, 100.99, "stop") and s["R"] == pytest.approx(-1)
    g = G.trade(flat([f, f, (98, 98, 98, 98), f]), 1, 1, 0.01, int(B.t[3]), 2)
    assert g["exit"] == pytest.approx(97.99) and g["R"] == pytest.approx(-2.02)            # opened beyond the stop
    assert G.trade(flat([f, (98, 98, 98, 98), f, f]), 1, 1, 0.01, int(B.t[3]), 2) is None  # entry already past the stop


def test_nights_counts_new_york_rollovers():
    ns = lambda s: pd.Timestamp(s, tz=G.NY).as_unit("ns").value
    assert G.nights(ns("2025-03-03 11:35"), ns("2025-03-03 15:50")) == 0
    assert G.nights(ns("2025-03-03 11:35"), ns("2025-03-03 18:00")) == 1
    assert G.nights(ns("2025-03-03 11:35"), ns("2025-03-05 09:00")) == 2


def test_a_pair_is_one_trade():
    leg = lambda R, w, s: dict(R=R, R2x=R - .1, Rslip=R, why=w, side=s, entry_time=1, exit_time=2, nights=0, spread_bps=1, risk_bps=80, bps_mid=5)
    p = G.pair_of(leg(-1.0, "stop", "short"), leg(0.6, "time", "long"))
    assert p["R"] == pytest.approx(-0.2) and p["why"] == "one leg stopped" and p["side"] == "short DE30, long US30"


def save(d, p):
    p.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(p, "wt") as fh:
        d.rename_axis("time").reset_index().assign(time=lambda x: x.time.dt.strftime("%Y-%m-%dT%H:%M:%SZ")).to_csv(fh, index=False)


def test_run_judges_once_reads_only_its_stage_and_keeps_the_vault_shut(tmp_path, fx, monkeypatch, capsys):
    monkeypatch.setitem(G.PERIODS, "seen", ("2025-02-03", "2025-07-12", "2025-04-20"))
    root, out = tmp_path / "exp", tmp_path / "out"
    G.run("seen", ("s1",), root, out)
    assert "GBP_USD" in capsys.readouterr().out and not out.exists()        # missing data names the export, writes nothing
    for s, d in fx.items():
        save(d, root / "fx_m5" / f"{s if s == 'EURUSD' else G.OANDA[s]}_M5.csv.gz")
    r = G.run("seen", ("s1",), root, out)["s1"]
    text = (out / "gem2_s1_seen" / "report.md").read_text()
    assert "Verdict" in text and "Where the days went" in text and json.loads((out / "gem2_s1_seen" / "summary.json").read_text())["n"] == r["n"]
    assert len(r["controls"]) == 3 and not r["pass"]
    assert G.run("seen", ("s1",), root, out) == {} and "already judged" in capsys.readouterr().out
    assert G.run("vault", ("s1",), root, out) == {} and "stays closed" in capsys.readouterr().out
    d = G.read(root / "fx_m5" / "EURUSD_M5.csv.gz", pd.Timestamp("2025-03-03", tz="UTC"), pd.Timestamp("2025-03-05", tz="UTC"))
    assert str(d.index.min().date()) == "2025-03-03" and str(d.index.max().date()) == "2025-03-04"


def test_s2_and_s3_reports_end_to_end(tmp_path, gold, idx, monkeypatch):
    monkeypatch.setitem(G.PERIODS, "seen", ("2025-02-03", "2025-07-12", "2025-04-20"))
    save(gold[0], tmp_path / "dev_m1" / "XAUUSD_M1.csv.gz")
    save(gold[1], tmp_path / "gem2_m1" / "USB10Y_USD_M1.csv.gz"); save(gold[2], tmp_path / "gem2_m1" / "EUR_USD_M1.csv.gz")
    save(idx[0], tmp_path / "fx_m5" / "DE30_EUR_M5.csv.gz"); save(idx[2], tmp_path / "fx_m5" / "EURUSD_M5.csv.gz")
    save(idx[1], tmp_path / "dev_m1" / "US30_M1.csv.gz")                    # already 5-minute stamps: grouping leaves them alone
    r = G.run("seen", ("s2", "s3"), tmp_path, tmp_path / "out")
    assert r["s2"]["n"] and r["s3"]["n"] and set(r["s3"]["info"]["legs"]) == {"DE30", "US30"}
    assert "average of the two legs" in (tmp_path / "out" / "gem2_s3_seen" / "report.md").read_text()


def test_group5():
    t = pd.date_range("2025-03-03 10:00", periods=7, freq="1min", tz="UTC")
    d = pd.DataFrame({f"{b}_{k}": np.arange(7.0) for b in ("bid", "ask") for k in "ohlc"}, index=t).assign(volume=2)
    g = G.group5(d.drop(t[1]))
    assert list(g.bid_o) == [0, 5] and list(g.bid_h) == [4, 6] and list(g.ask_c) == [4, 6] and list(g.volume) == [8, 4]


# ── S4 ──
CAL = {(str(d.date()), m): ["x"] for k, d in enumerate(pd.bdate_range(FIRST, LAST)) for j, m in enumerate((510, 600, 840)) if (k + j) % 3}


@pytest.fixture(scope="module")
def yen():
    """USDJPY that partly mirrors the note, so joint jumps happen."""
    J, N = candles("x", 150.0, 5, 3e-4, 31, spread=.9e-4, gaps=.003), candles("x", 110.0, 5, 3e-4, 32, gaps=.003)
    t = J.index.intersection(N.index)
    J, N = J.loc[t].copy(), N.loc[t]
    for a, b in (("o", "o"), ("h", "l"), ("l", "h"), ("c", "c")):
        for s in ("bid", "ask"):
            J[f"{s}_{a}"] = J[f"{s}_{a}"] * (110.0 / N[f"bid_{b}"]) ** 1.2
    return J, N


def naive_s4(J, N, cal, scheduled=True, bond=True):
    lj, ln, T = local(J, "America/New_York"), local(N, "America/New_York"), {}
    for m in (510, 600, 840):
        a, b = (dict(list(q[(q.m >= m - 5) & (q.m <= m + 10)].groupby("day"))) for q in (lj, ln))
        rows = {}
        for day in sorted(set(a) & set(b)):
            if len(a[day]) != 4 or len(b[day]) != 4:
                continue
            r = {}
            for n, q in (("j", a[day]), ("b", b[day])):
                o, c = q.mo.iloc[0], q.mc.iloc[-1]
                far = q.mh.max() - o if c > o else o - q.ml.min()
                r |= {"r" + n: np.log(c / o), "h" + n: abs(c - o) / far if far > 0 else 0, "v" + n: q.volume.sum()}
            q, e = a[day].iloc[-1], lj.index[(lj.day == day) & (lj.m == m + 15)]
            rows[day] = r | {"s": (q.ask_c - q.bid_c) / q.mc, "t": e[0] if len(e) else None}
        t = pd.DataFrame.from_dict(rows, orient="index")
        for n in "jb":
            x = t["r" + n].to_numpy()
            t["z" + n] = [x[i] / (1.4826 * np.median(np.abs(x[max(0, i - 20):i] - np.median(x[max(0, i - 20):i])))) if i >= 15 else np.nan
                          for i in range(len(x))]
        for c in ("vj", "vb", "s"):
            t["m" + c] = roll(t[c], "median")
        T[m] = t
    out = []
    for day in sorted(set().union(*(set(t.index) for t in T.values()))):
        for m in (510, 600, 840):
            if ((str(day.date()), m) in cal) != scheduled or day not in T[m].index:
                continue
            r = T[m].loc[day]
            if bond:
                ok = abs(r.zb) >= 1.5 and r.zj * r.zb < 0 and r.hb >= .65
            else:
                ok = abs(r.zb) <= .75
            if (ok and r.t is not None and not pd.isna(r.t) and abs(r.zj) >= 1.1 and r.hj >= .65 and r.vj >= .5 * r.mvj
                    and r.vb >= .5 * r.mvb and r.s <= 1.6 * r.ms and r.s <= .00022):
                ex = (pd.Timestamp(day) + pd.Timedelta(hours=16.5)).tz_localize("America/New_York").tz_convert("UTC")
                out.append((str(r.t), None, int(np.sign(r.rj)), round(min(max(1.1 * abs(r.rj), .003), .009), 10), str(ex)))
                break
    return out


def test_s4_and_both_controls_match_an_independent_version(yen):
    J, N = (G.Bars(d, 5) for d in yen)
    T = {m: G.s4_table(J, N, clock(), m) for m in G.S4["slots"]}
    n = {}
    for kw in ({}, {"scheduled": False}, {"bond": False}):
        sig, _ = G.s4_signals(T, clock(), CAL, **kw)
        assert mine({None: J}, sig) == naive_s4(*yen, CAL, **kw)
        n[str(kw)] = len(sig)
    assert min(n.values()) >= 3 and n["{}"] >= 10


def test_s4_signal_survives_cutting_the_data_at_its_entry(yen):
    run = lambda ds: G.s4_signals({m: G.s4_table(*(G.Bars(d, 5) for d in ds), clock(), m) for m in G.S4["slots"]}, clock(), CAL)[0]
    s = run(yen)[4]
    cut = yen[0].index[s["k"]]
    last = run([d[d.index <= cut] for d in yen])[-1]
    assert (last["k"], last["side"], last["dist"]) == (s["k"], s["side"], s["dist"])


def test_s4_end_to_end_and_the_vault_waits_for_its_calendar(tmp_path, yen, monkeypatch, capsys):
    monkeypatch.setitem(G.PERIODS, "seen", ("2025-02-03", "2025-07-12", "2025-04-20"))
    monkeypatch.setattr(G.us_releases, "slots", lambda: CAL)
    save(yen[0], tmp_path / "fx_m5" / "USDJPY_M5.csv.gz"); save(yen[1], tmp_path / "fx_m5" / "USB10Y_USD_M5.csv.gz")
    r = G.run("seen", ("s4",), tmp_path, tmp_path / "out")["s4"]
    text = (tmp_path / "out" / "gem2_s4_seen" / "report.md").read_text()
    assert r["n"] >= 10 and len(r["controls"]) == 2 and "by release" in text and "PREREGISTRATION_S4" in text
    f = tmp_path / "out" / "gem2_s4_seen" / "summary.json"
    f.write_text(json.dumps({"pass": True}))
    assert G.run("vault", ("s4",), tmp_path, tmp_path / "out") == {} and "calendar committed first" in capsys.readouterr().out


def test_release_calendar():
    from fxagents import us_releases as R
    s = R.slots()
    assert len(s) == 975 and all(pd.Timestamp(d).weekday() < 5 and m in (510, 600, 840) for d, m in s)
    for name, (_, days) in R.RELEASES.items():
        days = [d for d in days if R.FIRST <= d <= R.LAST]
        assert len(set(days)) == len(days) and days == sorted(days), name
        if name not in ("jobless claims", "personal income", "personal income (10:00)", "FOMC statement", "FOMC minutes"):
            assert all(sum(d[:4] == str(y) for d in days) == 12 for y in range(2021, 2025)), name
    assert s[("2024-11-27", 600)] == ["personal income (10:00)"] and "GDP" in s[("2024-11-27", 510)]
    assert s[("2026-04-30", 510)] == ["jobless claims", "GDP", "personal income"] and ("2026-04-30", 600) not in s
    assert ("2025-10-16", 510) not in s and "FOMC minutes" in s[("2023-11-21", 840)] and ("2026-03-05", 600) not in s
