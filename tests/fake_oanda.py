"""In-memory stand-in for the OANDA v20 REST API (only the endpoints the bot uses).

Mirrors the documented request/response shapes closely enough to exercise the adapter: precision
checks on prices/units, stopLossOnFill, partial trade closes, stop edits, stop fills, candles.
"""
from __future__ import annotations

import json
import math
from decimal import Decimal

import httpx
import pandas as pd

ACCT = "101-002-1234567-001"
TOKEN = "practice-token"

SPECS = {
    "XAU_USD": {"displayPrecision": 3, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.05", "px": 3650.0},
    "SPX500_USD": {"displayPrecision": 1, "tradeUnitsPrecision": 1, "minimumTradeSize": "0.1", "marginRate": "0.05", "px": 6600.0},
    "NAS100_USD": {"displayPrecision": 1, "tradeUnitsPrecision": 1, "minimumTradeSize": "0.1", "marginRate": "0.05", "px": 24500.0},
    "US30_USD": {"displayPrecision": 1, "tradeUnitsPrecision": 1, "minimumTradeSize": "0.1", "marginRate": "0.05", "px": 46500.0},
    "US2000_USD": {"displayPrecision": 2, "tradeUnitsPrecision": 1, "minimumTradeSize": "0.1", "marginRate": "0.05", "px": 2450.0},
    "USD_JPY": {"displayPrecision": 3, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.0333", "px": 150.0},
    "EUR_USD": {"displayPrecision": 5, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.02", "px": 1.10},
    "GBP_USD": {"displayPrecision": 5, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.0333", "px": 1.30},
    "AUD_USD": {"displayPrecision": 5, "tradeUnitsPrecision": 0, "minimumTradeSize": "1", "marginRate": "0.0333", "px": 0.66},
}


def _dp(s: str) -> int:
    d = Decimal(s).as_tuple().exponent
    return -d if d < 0 else 0


class FakeOanda:
    def __init__(self, nav: float = 13700.0, currency: str = "CAD", usdcad: float = 1.37) -> None:
        self.nav, self.currency, self.usdcad = nav, currency, usdcad
        self.prices = {k: v["px"] for k, v in SPECS.items()}
        self.trades: dict[str, dict] = {}
        self.next_id = 100
        self.requests: list[tuple[str, str, dict | None]] = []
        self.cancel_next: str | None = None     # make the next order be cancelled with this reason
        self.drop_stop_next = False              # make the next fill come back without its stop
        self.now = pd.Timestamp.now(tz="UTC").floor("min")
        self.page_cap = 5000                     # real OANDA can return fewer candles than `count`
        self.spread: dict[str, float] = {}       # instrument → full bid/ask spread (default 0)
        self.fx_down = False                     # account-currency conversion pricing unavailable
        # injected failures: [method, path substring, mode, times] with mode "timeout_before" (never reaches
        # OANDA), "timeout_after" (executes, response lost) or an HTTP status (not executed)
        self.faults: list[list] = []
        self._closed: dict[str, tuple[float, float]] = {}   # trade id → (units closed, close value)
        self.orders: dict[str, dict] = {}                     # client order id → order (GET /orders/@id)
        self.deferred: list[tuple] = []                       # "defer" fault: requests that execute later
        self.limits: dict[str, dict] = {}                     # order id → resting LIMIT order (reduce-only targets)

    def flush_deferred(self) -> None:
        """Execute requests held by a "defer" fault (an order that reaches OANDA after its response timed out)."""
        held, self.deferred = self.deferred, []
        for args in held:
            self.route(*args)

    # ── helpers for tests ──
    def hit_stop(self, tid: str) -> None:
        t = self.trades[tid]
        self._record_close(t, abs(float(t["currentUnits"])), float(t["stopLossOrder"]["price"]))
        t["state"] = "CLOSED"
        t["currentUnits"] = "0"

    def _record_close(self, t: dict, n: float, px: float) -> None:
        """averageClosePrice is the average over EVERY close of the trade (partials included), like OANDA."""
        u, v = self._closed.get(t["id"], (0.0, 0.0))
        u, v = u + n, v + n * px
        self._closed[t["id"]] = (u, v)
        t["averageClosePrice"] = f"{v / u:.{SPECS[t['instrument']]['displayPrecision'] + 2}f}"
        t["realizedPL"] = "0"

    def touch(self, name: str, px: float) -> list[str]:
        """Move the price; fill every pending reduce-only LIMIT whose level the bid (sells) / ask (buys) reached.
        Fills reduce the instrument's open trades oldest first (FIFO), like OANDA."""
        self.prices[name] = px
        hs = self.spread.get(name, 0.0) / 2
        done = []
        for oid, o in list(self.limits.items()):
            if o["state"] != "PENDING" or o["instrument"] != name:
                continue
            sell = o["units"].startswith("-")
            lvl = float(o["price"])
            if not ((sell and px - hs >= lvl) or (not sell and px + hs <= lvl)):
                continue
            left = abs(float(o["units"]))
            for t in sorted(self.open_trades(), key=lambda x: int(x["id"])):
                if o.get("tradeID") and t["id"] != o["tradeID"]:
                    continue                                   # a linked take-profit closes only its own trade
                if t["instrument"] != name or left <= 1e-9:
                    continue
                cur = float(t["currentUnits"])
                if (cur > 0) != sell:
                    continue
                n = min(left, abs(cur))
                self._record_close(t, n, lvl)
                rest = abs(cur) - n
                t["currentUnits"] = str((1 if cur > 0 else -1) * rest) if rest > 1e-9 else "0"
                if rest <= 1e-9:
                    t["state"] = "CLOSED"
                left -= n
            o["state"] = "FILLED"
            done.append(oid)
        return done

    def open_trades(self) -> list[dict]:
        return [t for t in self.trades.values() if t["state"] == "OPEN"]

    # ── transport ──
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("Authorization") != f"Bearer {getattr(self, 'token', TOKEN)}":
            return httpx.Response(401, json={"errorMessage": "Insufficient authorization to perform request."})
        body = json.loads(req.content) if req.content else None
        path = req.url.path
        q = dict(req.url.params)
        self.requests.append((req.method, path, body))
        for f in self.faults:
            if f[3] > 0 and req.method == f[0] and f[1] in path:
                f[3] -= 1
                if f[2] == "timeout_before":
                    raise httpx.ReadTimeout("injected timeout", request=req)
                if f[2] == "timeout_after":
                    self.route(req, path, q, body)
                    raise httpx.ReadTimeout("injected timeout (executed)", request=req)
                if f[2] == "defer":
                    self.deferred.append((req, path, q, body))
                    raise httpx.ReadTimeout("injected timeout (executes later)", request=req)
                return httpx.Response(f[2], json={"errorMessage": "injected failure"})
        return self.route(req, path, q, body)

    def route(self, req: httpx.Request, path: str, q: dict, body: dict | None) -> httpx.Response:
        a = f"/v3/accounts/{ACCT}"
        if path == "/v3/accounts":
            return self.ok({"accounts": [{"id": ACCT, "tags": []}]})
        if path.startswith("/v3/accounts/") and not path.startswith(a):
            return httpx.Response(403, json={"errorMessage": "The provided request was forbidden."})
        if path == f"{a}/summary":
            return self.ok({"account": {"id": ACCT, "alias": "Primary", "currency": self.currency, "NAV": f"{self.nav:.4f}",
                                        "hedgingEnabled": False, "openTradeCount": len(self.open_trades())}})
        if path == f"{a}/instruments":
            names = q.get("instruments", "").split(",")
            return self.ok({"instruments": [{"name": n, "type": "CFD", **{k: v for k, v in SPECS[n].items() if k != "px"}}
                                            for n in names if n in SPECS]})
        if path == f"{a}/pricing":
            n = q["instruments"]
            if n == "USD_CAD" and not self.fx_down:
                return self.ok({"prices": [{"instrument": n, "closeoutBid": str(self.usdcad - 0.0001),
                                            "closeoutAsk": str(self.usdcad + 0.0001)}]})
            if n in SPECS:
                hs = self.spread.get(n, 0.0) / 2
                bid, ask = self.prices[n] - hs, self.prices[n] + hs
                return self.ok({"prices": [{"instrument": n, "bids": [{"price": str(bid)}], "asks": [{"price": str(ask)}],
                                            "closeoutBid": str(bid), "closeoutAsk": str(ask)}]})
            return httpx.Response(400, json={"errorMessage": f"Invalid instrument {n}"})
        if path.startswith("/v3/instruments/") and path.endswith("/candles"):
            return self.candles(path.split("/")[3], q)
        if path == f"{a}/orders" and req.method == "POST":
            if body["order"].get("type") == "LIMIT":
                return self.limit(body["order"])
            return self.order(body["order"])
        if path == f"{a}/pendingOrders":
            return self.ok({"orders": [o for o in self.limits.values() if o["state"] == "PENDING"]})
        if path.startswith(f"{a}/orders/") and not path.startswith(f"{a}/orders/@"):
            parts = path[len(a) + 8:].split("/")
            o = self.limits.get(parts[0])
            if o is None:
                return httpx.Response(404, json={"errorCode": "ORDER_DOESNT_EXIST", "errorMessage": "no such order"})
            if len(parts) > 1 and parts[1] == "cancel" and req.method == "PUT":
                if o["state"] != "PENDING":
                    return httpx.Response(404, json={"errorCode": "ORDER_DOESNT_EXIST", "errorMessage": "not pending"})
                o["state"] = "CANCELLED"
                return self.ok({"orderCancelTransaction": {"id": str(self._id()), "orderID": o["id"]}})
            return self.ok({"order": o})
        if path.startswith(f"{a}/orders/@"):
            o = self.orders.get(path.split("@", 1)[1])
            if o is None:
                return httpx.Response(404, json={"errorCode": "ORDER_DOESNT_EXIST", "errorMessage": "no such order"})
            return self.ok({"order": o})
        if path == f"{a}/openTrades":
            return self.ok({"trades": self.open_trades()})
        if path == f"{a}/openPositions":
            pos: dict[str, dict] = {}
            for t in self.open_trades():
                p = pos.setdefault(t["instrument"], {"instrument": t["instrument"], "long": {"units": "0"}, "short": {"units": "0"}})
                u = float(t["currentUnits"])
                side = "long" if u > 0 else "short"
                p[side]["units"] = str(float(p[side]["units"]) + u)
            return self.ok({"positions": list(pos.values())})
        if path.startswith(f"{a}/trades/"):
            parts = path[len(a) + 8:].split("/")
            tid = parts[0]
            t = self.trades.get(tid)
            if tid.startswith("@"):                   # by client id (GET /trades/@{clientID})
                t = next((x for x in self.trades.values() if (x.get("clientExtensions") or {}).get("id") == tid[1:]), None)
            if t is None:
                return httpx.Response(404, json={"errorCode": "NO_SUCH_TRADE", "errorMessage": "Trade not found"})
            if len(parts) == 1:
                return self.ok({"trade": t})
            if parts[1] == "close":
                return self.close(t, body.get("units", "ALL"))
            if parts[1] == "orders" and "takeProfit" in body:      # a take-profit linked to this trade
                tp = body["takeProfit"]
                if _dp(tp["price"]) > SPECS[t["instrument"]]["displayPrecision"]:
                    return httpx.Response(400, json={"errorCode": "PRICE_PRECISION_EXCEEDED", "errorMessage": "bad precision"})
                if t["state"] != "OPEN":
                    return httpx.Response(404, json={"errorCode": "NO_SUCH_TRADE", "errorMessage": "closed"})
                oid = str(self._id())
                self.limits[oid] = {"id": oid, "type": "TAKE_PROFIT", "state": "PENDING", "instrument": t["instrument"],
                                    "tradeID": t["id"], "units": str(-float(t["currentUnits"])), "price": tp["price"],
                                    "clientExtensions": tp.get("clientExtensions") or {}}
                t["takeProfitOrder"] = {"id": oid, "type": "TAKE_PROFIT", "price": tp["price"]}
                return self.ok({"takeProfitOrderTransaction": {"id": oid, "type": "TAKE_PROFIT_ORDER", "price": tp["price"]}})
            if parts[1] == "orders":
                sl = body["stopLoss"]
                if _dp(sl["price"]) > SPECS[t["instrument"]]["displayPrecision"]:
                    return httpx.Response(400, json={"errorCode": "PRICE_PRECISION_EXCEEDED", "errorMessage": "bad precision"})
                if t["state"] != "OPEN":
                    return httpx.Response(404, json={"errorCode": "NO_SUCH_TRADE", "errorMessage": "closed"})
                t["stopLossOrder"] = {"id": str(self._id()), "type": "STOP_LOSS", "price": sl["price"], "timeInForce": "GTC"}
                return self.ok({"stopLossOrderTransaction": {"type": "STOP_LOSS_ORDER", "price": sl["price"]}})
        return httpx.Response(404, json={"errorMessage": f"no route {req.method} {path}"})

    def ok(self, d: dict, code: int = 200) -> httpx.Response:
        return httpx.Response(code, json=d | {"lastTransactionID": str(self.next_id)})

    def _id(self) -> int:
        self.next_id += 1
        return self.next_id

    def candles(self, name: str, q: dict) -> httpx.Response:
        step = {"M1": "1min", "H1": "1h"}[q["granularity"]]
        count = int(q.get("count", 500))
        cur = self.now.floor(step)               # the forming candle
        if "from" in q:
            start = pd.Timestamp(q["from"]).tz_convert("UTC").ceil(step)
            if q.get("includeFirst") == "false" and start == pd.Timestamp(q["from"]):
                start += pd.Timedelta(step)
            idx = pd.date_range(start, cur, freq=step)[:min(count, self.page_cap)]
        else:
            idx = pd.date_range(end=cur, periods=count, freq=step)
        base = SPECS[name]["px"]
        out = []
        for ts in idx:
            k = ts.value // 60_000_000_000
            o = base * (1 + 0.002 * math.sin(k / 37))
            c = base * (1 + 0.002 * math.sin((k + 1) / 37))
            dp = SPECS[name]["displayPrecision"]
            out.append({"time": ts.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"), "volume": 10, "complete": bool(ts < cur),
                        "mid": {"o": f"{o:.{dp}f}", "h": f"{max(o, c) * 1.0003:.{dp}f}",
                                "l": f"{min(o, c) * 0.9997:.{dp}f}", "c": f"{c:.{dp}f}"}})
        return self.ok({"instrument": name, "granularity": q["granularity"], "candles": out})

    def order(self, o: dict) -> httpx.Response:
        n = o["instrument"]
        sp = SPECS[n]
        if o.get("type") != "MARKET" or "stopLossOnFill" not in o:
            return httpx.Response(400, json={"errorCode": "BAD_TEST_ORDER", "errorMessage": "the fake only takes MARKET+SL"})
        if _dp(o["stopLossOnFill"]["price"]) > sp["displayPrecision"]:
            return httpx.Response(400, json={"orderRejectTransaction": {"rejectReason": "STOP_LOSS_ON_FILL_PRICE_PRECISION_EXCEEDED"},
                                             "errorCode": "STOP_LOSS_ON_FILL_PRICE_PRECISION_EXCEEDED", "errorMessage": "precision"})
        if _dp(o["units"].lstrip("-")) > sp["tradeUnitsPrecision"]:
            return httpx.Response(400, json={"errorCode": "UNITS_PRECISION_EXCEEDED", "errorMessage": "units precision"})
        cid = (o.get("clientExtensions") or {}).get("id")
        if self.cancel_next:
            why, self.cancel_next = self.cancel_next, None
            if cid:
                self.orders[cid] = {"id": str(self.next_id + 1), "state": "CANCELLED", "clientExtensions": o["clientExtensions"]}
            return self.ok({"orderCreateTransaction": {"id": str(self._id())},
                            "orderCancelTransaction": {"id": str(self._id()), "reason": why}}, 201)
        side = -1 if o["units"].startswith("-") else 1
        fill_px = self.prices[n] + side * self.spread.get(n, 0.0) / 2
        if o.get("priceBound") and (fill_px - float(o["priceBound"])) * side > 0:
            if cid:
                self.orders[cid] = {"id": str(self.next_id + 1), "state": "CANCELLED", "clientExtensions": o["clientExtensions"]}
            return self.ok({"orderCreateTransaction": {"id": str(self._id())},
                            "orderCancelTransaction": {"id": str(self._id()), "reason": "BOUNDS_VIOLATION"}}, 201)
        tid = str(self._id())
        px = f"{fill_px:.{sp['displayPrecision']}f}"
        t = {"id": tid, "instrument": n, "price": px, "state": "OPEN", "initialUnits": o["units"], "currentUnits": o["units"],
             "realizedPL": "0", "unrealizedPL": "0", "openTime": self.now.strftime("%Y-%m-%dT%H:%M:%S.000000000Z"),
             **({"clientExtensions": o["tradeClientExtensions"]} if o.get("tradeClientExtensions") else {}),
             "stopLossOrder": {"id": str(self._id()), "type": "STOP_LOSS", "price": o["stopLossOnFill"]["price"], "timeInForce": "GTC"}}
        if self.drop_stop_next:
            self.drop_stop_next = False
            t.pop("stopLossOrder")
        self.trades[tid] = t
        if cid:
            self.orders[cid] = {"id": str(int(tid) - 1), "state": "FILLED", "tradeOpenedID": tid,
                                "clientExtensions": o["clientExtensions"]}
        return self.ok({"orderCreateTransaction": {"id": str(int(tid) - 1)},
                        "orderFillTransaction": {"id": str(self._id()), "price": px,
                                                 "tradeOpened": {"tradeID": tid, "units": o["units"], "price": px}}}, 201)

    def limit(self, o: dict) -> httpx.Response:
        sp = SPECS[o["instrument"]]
        if o.get("positionFill") != "REDUCE_ONLY" or _dp(o["price"]) > sp["displayPrecision"]:
            return httpx.Response(400, json={"errorCode": "BAD_TEST_ORDER", "errorMessage": "fake: reduce-only limits"})
        oid = str(self._id())
        self.limits[oid] = {"id": oid, "type": "LIMIT", "state": "PENDING", "instrument": o["instrument"],
                            "units": o["units"], "price": o["price"], "positionFill": "REDUCE_ONLY",
                            **({"clientExtensions": o["clientExtensions"]} if o.get("clientExtensions") else {})}
        return self.ok({"orderCreateTransaction": {"id": oid, "type": "LIMIT_ORDER"}}, 201)

    def close(self, t: dict, units: str) -> httpx.Response:
        if t["state"] != "OPEN":
            return httpx.Response(404, json={"orderRejectTransaction": {"rejectReason": "TRADE_DOESNT_EXIST"},
                                             "errorCode": "TRADE_DOESNT_EXIST", "errorMessage": "closed"})
        cur = float(t["currentUnits"])
        sign = 1 if cur > 0 else -1
        n = abs(cur) if units == "ALL" else float(units)
        px = f"{self.prices[t['instrument']]:.{SPECS[t['instrument']]['displayPrecision']}f}"
        fill = {"id": str(self._id()), "price": px}
        self._record_close(t, min(n, abs(cur)), float(px))
        if n >= abs(cur) - 1e-9:
            t["state"], t["currentUnits"] = "CLOSED", "0"
            fill["tradesClosed"] = [{"tradeID": t["id"], "units": str(-sign * abs(cur))}]
        else:
            t["currentUnits"] = str(sign * (abs(cur) - n))
            fill["tradeReduced"] = {"tradeID": t["id"], "units": str(-sign * n)}
        return self.ok({"orderCreateTransaction": {"id": str(self._id())}, "orderFillTransaction": fill})
