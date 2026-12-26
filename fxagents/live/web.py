"""The live site's web layer (installed by dashboard.server.build_app when live_app.enabled).

Security model
  • Sign-in = user name + password + authenticator code. No shared token, no "remember the token" links.
  • Session cookie `fx_live`: random, HttpOnly, Secure behind https, SameSite=Lax, 30 days sliding; only its hash is
    stored server-side, so a copied database can't sign anyone in.
  • Every state-changing request under /api/ must carry the header `x-fx: 1` (a cross-site form can't add it) and,
    when the browser sends Origin, come from this site's own host.
  • Owner: everything the dashboard does today except backtesting (those endpoints answer 404 here), plus live
    controls and the members admin. Changing the copy switch / member risk cap needs a fresh authenticator code.
  • Member: only /api/m/* — their own account, key, limits, copies, and the bot's trades in R (no amounts of the
    owner's account). Every older endpoint is owner-only.
  • Every POST is written to the audit log (user, path, outcome) — bodies are not logged, so no key can end up there.
  • Responses carry no-store, frame-deny, no-sniff and a referrer policy.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from ..agents.trading import half_spread
from ..units import lot_units as _lot_units
from ..dashboard.jsonsafe import JSONResponse

from .auth import AuthStore, otpauth_uri, store_for
from .members import RISK_STATEMENT, MemberStore, check_key
from .vault import vault_from_env

STATIC = Path(__file__).resolve().parent.parent / "dashboard" / "static"
COOKIE = "fx_live"
BLOCKED = ("/api/bt", "/api/backtests", "/api/lab", "/api/research", "/api/setup_map/rebuild")
TAGS = ["followed plan", "early entry", "late entry", "moved stop", "cut winner", "held loser", "news", "chop",
        "FOMO", "revenge", "great setup", "bad fill"]


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{title}</title><meta name=robots content=noindex><link rel=stylesheet href='live.css'>"
        f"<body class=auth><main class=authbox>{body}</main></body></html>", status)


def _esc(s) -> str:
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def login_html(err: str = "", name: str = "", note: str = "", status: int = 401) -> HTMLResponse:
    return _page("FX-Agents Live · sign in", f"""
<div class=brand><span class=live-dot></span>FX-Agents <b>LIVE</b></div>
<p class=sub>Real-money account. Sign in with your password and the 6-digit code from your authenticator app.</p>
{f'<p class=ok>{_esc(note)}</p>' if note else ''}{f'<p class=err role=alert>{_esc(err)}</p>' if err else ''}
<form method=post action=login autocomplete=on>
 <label>User name<input name=name autocomplete=username required value="{_esc(name)}" autocapitalize=none spellcheck=false></label>
 <label>Password<input name=pw type=password autocomplete=current-password required></label>
 <label>Authenticator code<input name=code inputmode=numeric pattern="[0-9 ]{{6,7}}" autocomplete=one-time-code required></label>
 <button>Sign in</button>
</form><p class=fine>Have an invite? <a href=join>Create your account</a></p>
<script>if(/^\\?(trade|recap)=/.test(location.search))try{{sessionStorage.fxNext=location.search}}catch(e){{}}</script>""", status)


def join_html(err: str = "", code: str = "", name: str = "") -> HTMLResponse:
    return _page("FX-Agents Live · join", f"""
<div class=brand><span class=live-dot></span>FX-Agents <b>LIVE</b></div>
<p class=sub>Create your account with the invite code you were given. You'll need an authenticator app
(Google Authenticator, 1Password, Authy…).</p>{f'<p class=err role=alert>{_esc(err)}</p>' if err else ''}
<form method=post action=join>
 <label>Invite code<input name=invite required value="{_esc(code)}" autocapitalize=none spellcheck=false></label>
 <label>User name<input name=name required value="{_esc(name)}" autocomplete=username autocapitalize=none
   pattern="[a-z0-9_.\\-]{{3,32}}" title="3–32 of a-z 0-9 _ . -"></label>
 <label>Password (12+ characters)<input name=pw type=password autocomplete=new-password required minlength=12></label>
 <button>Create account</button></form>""", 400 if err else 200)


def totp_setup_html(name: str, secret: str) -> HTMLResponse:
    uri = otpauth_uri(secret, name)
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    return _page("FX-Agents Live · authenticator", f"""
<div class=brand><span class=live-dot></span>FX-Agents <b>LIVE</b></div>
<h2>Add the authenticator</h2>
<p class=sub>Shown <b>once</b>. On this phone, tap the button to add it to your authenticator app, or type the key in by hand.
Then sign in with a code from the app to finish.</p>
<a class=btn href="{_esc(uri)}">Add to authenticator app</a>
<p class=key><code>{_esc(grouped)}</code></p>
<form method=post action=login>
 <input type=hidden name=name value="{_esc(name)}">
 <label>Password<input name=pw type=password autocomplete=current-password required></label>
 <label>Code from the app<input name=code inputmode=numeric autocomplete=one-time-code required></label>
 <button>Finish and sign in</button></form>""")


class Gate:
    def __init__(self, ctx, auth: AuthStore, members: MemberStore) -> None:
        self.ctx, self.auth, self.members = ctx, auth, members
        self.key_checks: dict[int, deque] = {}
        self.acct_cache: dict[int, tuple] = {}

    # ── who is asking ──
    def user(self, request: Request) -> dict | None:
        u = self.auth.session(request.cookies.get(COOKIE))
        request.state.user = u
        return u

    def ws_user(self, websocket) -> dict | None:
        return self.auth.session(websocket.cookies.get(COOKIE))

    def require(self, request: Request, role: str | None = None) -> dict:
        u = getattr(request.state, "user", None) or self.user(request)
        if u is None:
            raise HTTPException(401, "sign in")
        if role == "owner" and u["role"] != "owner":
            raise HTTPException(403, "owner only")
        return u

    # ── pages ──
    def index(self, request: Request, owner_html: str) -> HTMLResponse:
        u = self.user(request)
        if u is None:
            return login_html(status=200)
        if u["role"] == "owner":
            boot = json.dumps({"user": u["name"], "role": "owner", "tags": TAGS,
                               "hide": list((self.ctx.cfg.get("live_app") or {}).get("hide") or [])})
            html = owner_html.replace("</body>", f"<script>window.FX_LIVE={boot};</script>"
                                                 "<link rel=stylesheet href='live.css'><script src='live_owner.js'></script></body>", 1)
            return HTMLResponse(html)
        return HTMLResponse((STATIC / "member.html").read_text())

    async def _form(self, request: Request) -> dict:
        from urllib.parse import parse_qs
        f = parse_qs((await request.body()).decode(errors="ignore"))
        return {k: (v[0] if v else "") for k, v in f.items()}

    def _cookie(self, resp, request: Request, value: str):
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(COOKIE, value, httponly=True, samesite="lax", secure=secure, max_age=30 * 86400, path="/")
        return resp

    def ip(self, request: Request) -> str:
        return (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
                or (request.client.host if request.client else "")).strip()

    async def login_post(self, request: Request):
        f = await self._form(request)
        tok, why = self.auth.login(f.get("name", ""), f.get("pw", ""), f.get("code", ""), self.ip(request),
                                   request.headers.get("user-agent", ""))
        if not tok:
            await asyncio.sleep(1.0)
            return login_html(why, f.get("name", ""))
        return self._cookie(RedirectResponse("./", status_code=303), request, tok)

    def logout(self, request: Request):
        self.auth.logout(request.cookies.get(COOKIE))
        resp = RedirectResponse("./", status_code=303)
        resp.delete_cookie(COOKIE, path="/")
        return resp


def install(app, ctx) -> Gate:
    auth = store_for(ctx.cfg)
    vault = vault_from_env()
    members = getattr(ctx, "members", None) or MemberStore(Path(ctx.cfg["storage"]["db_path"]).parent / "members.sqlite", vault)
    gate = Gate(ctx, auth, members)
    ctx.members = members
    ctx.auth = auth
    db = ctx.journal.db
    db.execute("CREATE TABLE IF NOT EXISTS live_review(trade_id TEXT PRIMARY KEY, tags TEXT, grade INTEGER, lesson TEXT, "
               "updated REAL)")
    db.commit()

    @app.middleware("http")
    async def live_guard(request: Request, call_next):
        path = request.url.path
        if any(path.startswith(b) for b in BLOCKED):
            return JSONResponse({"detail": "not on the live site"}, status_code=404)
        mutating = request.method in ("POST", "PUT", "PATCH", "DELETE")
        if mutating and path.startswith("/api/"):
            if request.headers.get("x-fx") != "1":
                return JSONResponse({"detail": "missing x-fx header"}, status_code=403)
            origin = request.headers.get("origin")
            host = request.headers.get("x-forwarded-host") or request.headers.get("host")
            if origin and host and origin.split("://", 1)[-1].rstrip("/") != host:
                return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
        who = auth.session(request.cookies.get(COOKIE)) if mutating and path.startswith("/api/") else None
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        if mutating and path.startswith("/api/"):
            auth.log(who["id"] if who else None, "api", f"{request.method} {path} → {resp.status_code}")
        return resp

    # ── public pages ──
    @app.get("/login")
    async def login_get(request: Request):
        return login_html(status=200) if gate.user(request) is None else RedirectResponse("./", status_code=303)

    @app.get("/join")
    async def join_get(code: str = ""):
        return join_html(code=code)

    @app.post("/join")
    async def join_post(request: Request):
        f = await gate._form(request)
        try:
            uid, sec = auth.redeem(f.get("invite", ""), f.get("name", ""), f.get("pw", ""))
        except ValueError as e:
            await asyncio.sleep(1.0)
            return join_html(str(e), f.get("invite", ""), f.get("name", ""))
        if auth.user(uid)["role"] == "member":
            members.get(uid)
        return totp_setup_html(auth.user(uid)["name"], sec)

    @app.get("/live.css")
    async def live_css():
        from fastapi.responses import Response
        return Response((STATIC / "live.css").read_text(), media_type="text/css")

    @app.get("/live_owner.js")
    async def live_js(request: Request):
        from fastapi.responses import Response
        gate.require(request, "owner")
        return Response((STATIC / "live_owner.js").read_text(), media_type="application/javascript")

    # ── everyone signed in ──
    @app.get("/api/live/me")
    async def me(request: Request):
        u = gate.require(request)
        return {"user": u["name"], "role": u["role"], "sessions": auth.sessions_of(u["id"])}

    @app.post("/api/live/password")
    async def password(request: Request):
        u = gate.require(request)
        b = await request.json()
        try:
            auth.set_password(u["id"], str(b.get("old", "")), str(b.get("new", "")))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"ok": True, "msg": "password changed — sign in again on your devices"}

    # ── owner: live desk and controls ──
    @app.get("/api/live/desk")
    async def desk(request: Request):
        gate.require(request, "owner")
        return desk_data(ctx)

    @app.post("/api/live/manual")
    async def manual(request: Request):
        u = gate.require(request, "owner")
        b = await request.json()
        act = str(b.get("action", ""))
        if act not in ("close", "breakeven", "stop", "partial"):
            raise HTTPException(400, "unknown action")
        ev = {"action": act, "id": str(b.get("id", "")), "by": u["name"]}
        if act == "stop":
            try:
                ev["price"] = float(b["price"])
            except (KeyError, TypeError, ValueError):
                raise HTTPException(400, "stop price needed") from None
        if act == "partial":
            ev["frac"] = float(b.get("frac") or 0)
        await ctx.bus.publish("manual", ev)
        res = ev.get("result") or {"ok": False, "msg": "no position manager answered"}
        auth.log(u["id"], f"manual_{act}", f"{ev['id']} {res.get('msg', '')}"[:200])
        return res

    @app.post("/api/live/hold")
    async def hold_switch(request: Request):
        """Release (needs a fresh authenticator code: real money starts) or put back the live account's hold."""
        from . import hold as H
        u = gate.require(request, "owner")
        b = await request.json()
        on = bool(b.get("on"))
        if not on and not auth.check_code(u["id"], str(b.get("code", ""))):
            raise HTTPException(403, "authenticator code needed to release the hold")
        H.set_hold(ctx.cfg, on, u["name"])
        ctx.state.hold = H.REASON if on else ""
        auth.log(u["id"], "hold_on" if on else "hold_released", "")
        return {"hold": on}

    @app.get("/api/live/review")
    async def review(request: Request, days: int = 30):
        gate.require(request, "owner")
        return review_data(ctx, days)

    @app.post("/api/live/review/{trade_id}")
    async def review_save(trade_id: str, request: Request):
        gate.require(request, "owner")
        b = await request.json()
        tags = [t for t in (b.get("tags") or []) if t in TAGS][:8]
        grade = b.get("grade")
        grade = int(grade) if str(grade or "").isdigit() and 1 <= int(grade) <= 5 else None
        db.execute("INSERT INTO live_review(trade_id, tags, grade, lesson, updated) VALUES (?,?,?,?,?) ON CONFLICT(trade_id) "
                   "DO UPDATE SET tags=excluded.tags, grade=excluded.grade, lesson=excluded.lesson, updated=excluded.updated",
                   (trade_id, json.dumps(tags), grade, str(b.get("lesson") or "")[:1000], time.time()))
        db.commit()
        if "note" in b:
            ctx.journal.set_note(trade_id, str(b.get("note") or "")[:2000])
        return {"ok": True}

    @app.get("/api/live/compare")
    async def lcompare(request: Request, range: str = "month"):
        gate.require(request, "owner")
        return compare_data(ctx, range, members)

    # ── owner: members ──
    @app.get("/api/live/members")
    async def members_list(request: Request):
        gate.require(request, "owner")
        rows = []
        for u in auth.users():
            m = members.public(u["id"]) if u["role"] == "member" else None
            rows.append({"id": u["id"], "name": u["name"], "role": u["role"], "disabled": bool(u["disabled"]),
                         "last_login": u["last_login"], "member": m,
                         "copies": members.summary(u["id"]) if m else None})
        return {"users": rows, "invites": auth.invites(), "settings": {k: members.setting(k) for k in
                ("copy_enabled", "max_member_risk_pct", "copy_symbols")}, "statement": RISK_STATEMENT}

    @app.post("/api/live/invite")
    async def invite(request: Request):
        u = gate.require(request, "owner")
        b = await request.json()
        code = auth.invite(u["id"], "member", str(b.get("note") or ""))
        return {"code": code, "link": f"join?code={code}", "hours": 72}

    @app.post("/api/live/members/{uid}")
    async def member_admin(uid: int, request: Request):
        u = gate.require(request, "owner")
        b = await request.json()
        if "approved" in b:
            members.set_approved(uid, bool(b["approved"]))
            auth.log(u["id"], "member_approved" if b["approved"] else "member_unapproved", str(uid))
        if "disabled" in b:
            try:
                auth.set_disabled(uid, bool(b["disabled"]), u["id"])
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
            if b["disabled"]:
                members.set_copy(uid, False)
        return {"ok": True}

    @app.post("/api/live/settings")
    async def settings(request: Request):
        u = gate.require(request, "owner")
        b = await request.json()
        if not auth.check_code(u["id"], str(b.get("code", ""))):
            raise HTTPException(403, "authenticator code needed for this change")
        if "copy_enabled" in b:
            members.set_setting("copy_enabled", bool(b["copy_enabled"]))
        if "max_member_risk_pct" in b:
            v = float(b["max_member_risk_pct"])
            if not 0 < v <= 0.02:
                raise HTTPException(400, "member risk cap must be above 0 and at most 2% per trade")
            members.set_setting("max_member_risk_pct", v)
        auth.log(u["id"], "settings", json.dumps({k: b[k] for k in ("copy_enabled", "max_member_risk_pct") if k in b}))
        return {k: members.setting(k) for k in ("copy_enabled", "max_member_risk_pct", "copy_symbols")}

    @app.get("/api/live/chart/{trade_id}")
    async def chart(trade_id: str, request: Request, tf: int = 0):
        """Candles + entry/exit/stop/target for one trade (memory first, then OANDA history)."""
        from .chart import trade_chart
        gate.require(request, "owner")
        try:
            out = await trade_chart(ctx, trade_id, tf or None)
        except Exception as e:  # noqa: BLE001 — a broker hiccup must not 500 the page
            raise HTTPException(502, f"candles unavailable: {type(e).__name__}") from None
        if out is None:
            raise HTTPException(404, "no such trade")
        return out

    @app.get("/api/live/risk")
    async def risk_get(request: Request):
        gate.require(request, "owner")
        return risk_data(ctx)

    @app.post("/api/live/risk")
    async def risk_set(request: Request):
        """Change one book's risk per trade or one account limit. Raising needs a fresh authenticator code; nothing can
        go above the ceiling in the config file. Every change is in the audit log and the change history."""
        from .. import risk_controls as RC
        u = gate.require(request, "owner")
        b = await request.json()
        key, value = str(b.get("key", "")), b.get("value")
        if "lots" in b:                       # Dec 16 2026: a fixed lot size for a rule book (0 = size by risk)
            try:
                RC.check_lots(ctx.cfg, key, b.get("lots"))
            except ValueError as e:
                raise HTTPException(400, str(e)) from None
            if RC.lots_increase(ctx.cfg, key, b.get("lots")) and not auth.check_code(u["id"], str(b.get("code", ""))):
                raise HTTPException(403, "authenticator code needed to raise the lot size")
            ch = RC.set_lots(ctx.cfg, key, b.get("lots"), u["name"])
            auth.log(u["id"], "risk", f"{key} lots {ch['old']:g} → {ch['new']:g}")
            return risk_data(ctx)
        try:
            RC.check(ctx.cfg, key, value)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if RC.is_increase(ctx.cfg, key, value) and not auth.check_code(u["id"], str(b.get("code", ""))):
            raise HTTPException(403, "authenticator code needed to raise risk")
        try:
            ch = RC.set_value(ctx.cfg, key, value, u["name"])
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        auth.log(u["id"], "risk", f"{key} {ch['old']:.4%} → {ch['new']:.4%}")
        return risk_data(ctx)

    @app.get("/api/live/audit")
    async def audit(request: Request, limit: int = 200):
        gate.require(request, "owner")
        return {"rows": auth.audit(min(int(limit), 1000))}

    @app.get("/api/live/copies")
    async def copies_all(request: Request):
        gate.require(request, "owner")
        names = {u["id"]: u["name"] for u in auth.users()}
        return {"rows": [c | {"name": names.get(c["user_id"])} | {"state": None} for c in members.copies(None, 300)]}

    # ── members ──
    @app.get("/api/m/me")
    async def m_me(request: Request):
        u = gate.require(request)
        m = members.public(u["id"])
        since = time.time() - 30 * 86400
        return {"user": u["name"], "role": u["role"], "member": m, "statement": RISK_STATEMENT,
                "copy_global": bool(members.setting("copy_enabled")), "cap": members.setting("max_member_risk_pct"),
                "copy_symbols": members.setting("copy_symbols"),
                "summary_30d": members.summary(u["id"], since), "summary_all": members.summary(u["id"])}

    @app.get("/api/m/account")
    async def m_account(request: Request):
        u = gate.require(request)
        m = members.get(u["id"])
        hit = gate.acct_cache.get(u["id"])
        if hit and time.time() - hit[0] < 30 and hit[1] == m.get("verified"):
            return hit[2]                                   # one OANDA read per member per 30 s at most
        tok = members.token(u["id"])
        if not tok:
            return {"linked": False}
        try:
            s = await check_key(m["account_id"], tok, m["environment"] or "live")
        except ValueError as e:
            members.set_error(u["id"], str(e))
            return {"linked": True, "error": str(e)}
        finally:
            del tok
        out = {"linked": True, "environment": m["environment"], "currency": s["currency"], "nav": s["NAV"],
               "alias": s["alias"], "key": m["token_mask"]}
        gate.acct_cache[u["id"]] = (time.time(), m.get("verified"), out)
        return out

    @app.post("/api/m/key")
    async def m_key(request: Request):
        u = gate.require(request)
        q = gate.key_checks.setdefault(u["id"], deque(maxlen=5))
        if len(q) == 5 and time.time() - q[0] < 3600:
            raise HTTPException(429, "too many key checks — try again in an hour")
        q.append(time.time())
        b = await request.json()
        env = str(b.get("environment") or "live")
        try:
            s = await check_key(str(b.get("account_id", "")), str(b.get("token", "")), env)
        except ValueError as e:
            auth.log(u["id"], "key_check_failed", str(e)[:100])
            raise HTTPException(400, str(e)) from None
        members.save_key(u["id"], str(b["account_id"]).strip(), str(b["token"]).strip(), env, s)
        auth.log(u["id"], "key_saved", f"{env} {members.public(u['id'])['token_mask']}")
        return {"ok": True, "account": {"currency": s["currency"], "alias": s["alias"], "nav": s["NAV"]},
                "member": members.public(u["id"])}

    @app.delete("/api/m/key")
    async def m_key_delete(request: Request):
        u = gate.require(request)
        members.delete_key(u["id"])
        auth.log(u["id"], "key_deleted", "")
        return {"ok": True, "member": members.public(u["id"])}

    @app.post("/api/m/limits")
    async def m_limits(request: Request):
        u = gate.require(request)
        b = await request.json()
        try:
            return members.set_limits(u["id"], float(b.get("risk_pct", 0)), float(b.get("max_units", 0)),
                                      float(b.get("daily_loss_pct", 0)), list(b.get("symbols") or []))
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e)) from None

    @app.post("/api/m/copy")
    async def m_copy(request: Request):
        u = gate.require(request)
        b = await request.json()
        try:
            m = members.set_copy(u["id"], bool(b.get("on")), bool(b.get("consent")))
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        auth.log(u["id"], "copy_on" if m["copy_on"] else "copy_off", "")
        return m

    @app.get("/api/m/copies")
    async def m_copies(request: Request):
        u = gate.require(request)
        return {"rows": [c | {"state": None} for c in members.copies(u["id"], 200)]}

    @app.get("/api/m/feed")
    async def m_feed(request: Request):
        gate.require(request)
        return feed_data(ctx)

    return gate


# ── data builders (plain functions, tested directly) ─────────────────────────
def _r_now(p) -> float | None:
    try:
        return round(p.r_now(p.last_price), 2) if p.last_price else None
    except Exception:  # noqa: BLE001
        return None


def desk_data(ctx) -> dict:
    st, cfg = ctx.state, ctx.cfg
    inst = cfg["instruments"]
    risk = cfg["risk"]
    today = ctx.journal.summary(since=st.now.normalize().isoformat() if st.now is not None else None)
    loss_cap = float(risk.get("daily_loss_limit_pct", 0.02)) * (st.day_start_equity or st.equity or 0)
    day_pnl = (st.equity or 0) - (st.day_start_equity or st.equity or 0)
    pos = []
    for p in st.positions.values():
        if p.status != "open":
            continue
        mult = float(inst[p.symbol]["multiplier"])
        # Dec 16 2026 (ChatGPT review): the day P&L already includes each trade's open profit or loss, so the "if every
        # stop is hit" line takes the loss FROM THE CURRENT PRICE (exit side) to the stop, not from the entry
        to_stop = None
        if p.stop and p.last_price:
            exit_px = p.last_price - p.side * half_spread(cfg, p.symbol)
            to_stop = round(max(0.0, (exit_px - p.stop) * p.side) * p.open_qty * mult, 2)
        pos.append({"id": p.id, "to_stop_usd": to_stop, "stop_missing": not p.stop, "symbol": p.symbol, "side": "LONG" if p.side > 0 else "SHORT", "strategy": p.strategy,
                    "qty": p.open_qty, "lots": round(p.open_qty * mult / _lot_units(cfg, p.symbol), 2),
                    "sizing": p.meta.get("sizing"), "avg_entry": p.avg_entry, "mfe_r": round(p.mfe_r or 0, 2), "entry": p.entry, "stop": p.stop, "initial_stop": p.initial_stop,
                    "last": p.last_price, "r_now": _r_now(p), "stage": p.stage, "partial_done": p.partial_done,
                    "opened": p.opened_ts.isoformat() if p.opened_ts is not None else None,
                    "unrealized": round((p.last_price - p.avg_entry) * p.side * p.open_qty * mult, 2) if p.last_price else None,
                    "risk_usd": round(max(0.0, (p.avg_entry - p.stop) * p.side) * p.open_qty * mult, 2),
                    "be": round(p.entry + p.side * float(cfg["management"]["lock_r"]) * p.risk_per_unit, 6),
                    "target_1r": round(p.entry + p.side * p.rr * p.risk_per_unit, 6),
                    "pending_close": p.meta.get("pending_close"), "note": p.meta.get("note", ""),
                    "events": p.events[-12:]})
    markets = []
    hide = set((cfg.get("live_app") or {}).get("hide") or [])
    for sym, ic in inst.items():
        if sym in hide:
            continue
        b = (st.bias or {}).get(sym, {}) if hasattr(st, "bias") else {}
        markets.append({"symbol": sym, "trade": ic.get("trade", True) is not False, "price": st.last_prices.get(sym),
                        "bias": {k: b.get(k) for k in ("label", "score", "d", "h4", "h1", "pdh", "pdl", "state")}})
    sig = []
    try:
        sig = ctx.journal.signals(15)
    except Exception:  # noqa: BLE001
        pass
    news = ctx.news.brief(st.now, hours=8) if getattr(ctx, "news", None) and st.now is not None else []
    blocked = ctx.news.blocked(st.now) if getattr(ctx, "news", None) and st.now is not None else None
    copier = getattr(ctx, "copier", None)
    mem = getattr(ctx, "members", None)
    extra = desk_extras(ctx, pos, day_pnl, loss_cap, news)
    return {"now": st.now.isoformat() if st.now is not None else None, "mode": cfg["mode"], **extra,
            "account": {"equity": round(st.equity or 0, 2), "day_pnl": round(day_pnl, 2), "day_start": round(st.day_start_equity or 0, 2),
                        "loss_cap": round(loss_cap, 2), "loss_used": round(max(0.0, -day_pnl), 2),
                        "risk_pct": float(risk.get("risk_per_trade_pct", 0)),
                        "max_open": int(risk.get("max_open_positions", 0))},
            "trading_enabled": st.trading_enabled, "halt_reason": st.halt_reason, "today": today,
            "hold": bool(getattr(st, "hold", "")),
            "positions": pos, "markets": markets, "signals": sig, "news": news, "news_block": blocked,
            "flatten_at": cfg["sessions"]["flatten_at"],
            "members": {"copy_enabled": bool(mem.setting("copy_enabled")) if mem else False,
                        "linked": len(copier.members) if copier else 0}}


def _ny(ctx, t) -> pd.Timestamp:
    return pd.Timestamp(t).tz_convert(ctx.cfg["timezone"])


def position_plan(ctx, p, now: pd.Timestamp) -> dict:
    """How this position gets out, in plain words: its real target (and whether it rests at OANDA), its exit rule and
    its clock deadline (the earlier of the strategy's own time and today's session flatten, holiday-aware)."""
    from ..market_calendar import close_minute
    cfg, s = ctx.cfg, str(p.strategy or "")
    fa = int(cfg["sessions"]["flatten_at"][:2]) * 60 + int(cfg["sessions"]["flatten_at"][3:5])
    early = close_minute(now.date())
    flat = min(fa, early - 2) if early else fa
    side, rpu = p.side, p.risk_per_unit or abs(p.entry - p.initial_stop)
    tp = (p.meta.get("tp") or {})
    target, plan, own = None, "", None
    if s.startswith("c10_afternoon"):
        target, own = p.meta.get("target"), 945
        plan = "2R target, else out at 15:45"
    elif s.startswith("na_mom"):
        own = 958
        plan = "out when a half-hour closes back inside its noise band, else 15:58; no fixed target"
    elif "h1_vol_trend" in s:
        plan = "hourly trail (2 ATR from the best hourly close once +1R); no fixed target"
    elif s.startswith("gold_breakout"):
        own = int(round(((pd.Timestamp(now.date()).tz_localize("UTC") + pd.Timedelta(hours=17)).tz_convert(cfg["timezone"]).hour) * 60))
        plan = "no target; out at 17:00 UTC unless the 1% stop is hit"
    else:
        target = p.entry + side * p.rr * rpu if p.rr and p.rr < 50 else None
        plan = ("first target, then a runner" if not p.partial_done else "runner after the first target")
        mh = cfg["sessions"].get("max_hold_minutes")
        if mh and p.opened_ts is not None:
            o = _ny(ctx, p.opened_ts)
            m = o.hour * 60 + o.minute + int(mh)
            if m < 24 * 60 and o.date() == now.date():
                own = m
    dl = min(x for x in (own, flat) if x is not None)
    how = ("rests at OANDA" if ("full" in tp or "1" in tp) else "watched by the bot") if target is not None else None
    return {"target": round(target, 6) if target is not None else None, "target_how": how, "plan": plan,
            "deadline": f"{dl // 60:02d}:{dl % 60:02d}", "deadline_min": dl,
            "deadline_why": "holiday early close" if early and dl == flat and flat < fa else
                            ("session flatten" if dl == flat else "strategy exit time")}


# ChatGPT gold review (Dec 16 2026, Oct 2024–Sep 2026, the 223 breakouts in profit at 07:00 NY): how often the whole
# gain was given back by 08:30, by the gain measured in 5-minute ATRs. Description, not a rule.
GAIN_BANDS = ((1.7, "fragile — about 4 in 5 such gains were given back"),
              (3.2, "about half of such gains were given back"),
              (5.9, "about 1 in 6 such gains were given back"),
              (float("inf"), "rarely given back — about 1 in 25"))


def gain_in_ranges(ctx, p) -> dict | None:
    """The open gain as a multiple of gold's average 5-minute range (ATR 14 of completed 5-minute mid candles)."""
    from ..indicators import resample_ohlc
    try:
        m1 = ctx.store.m1(p.symbol)
    except Exception:  # noqa: BLE001
        return None
    if m1 is None or len(m1) < 15 * 5 or not p.last_price:
        return None
    b = resample_ohlc(m1.iloc[-400:], "5min").iloc[:-1]           # completed candles only
    if len(b) < 15:
        return None
    pc = b.close.shift(1)
    tr = pd.concat([b.high - b.low, (b.high - pc).abs(), (b.low - pc).abs()], axis=1).max(axis=1)
    atr = float(tr.iloc[-14:].mean())
    if not atr > 0:
        return None
    gain = (p.last_price - p.side * half_spread(ctx.cfg, p.symbol) - p.avg_entry) * p.side
    x = gain / atr
    band = next(t for lim, t in GAIN_BANDS if x < lim) if x > 0 else "no open gain"
    return {"x": round(x, 2), "atr": round(atr, 3), "band": band}


def spark(ctx, p, n: int = 48) -> list[float]:
    """The trade's 1-minute closes since entry, at most n points (the desk's trend line)."""
    from ..dashboard.spark import price_path
    return price_path(getattr(ctx, "store", None), p.symbol, p.opened_ts, n) if getattr(ctx, "store", None) is not None else []


def desk_extras(ctx, rows: list[dict], day_pnl: float, loss_cap: float, news: list) -> dict:
    """Dec 16 2026 (Gemini + ChatGPT dashboard reviews): a status line, warnings per trade, the next decisions, and
    the room left if every stop is hit — all from the server, so every screen shows the same numbers."""
    import time as _t
    from ..market_calendar import close_minute, stale
    st, cfg = ctx.state, ctx.cfg
    now = _ny(ctx, st.now) if st.now is not None else pd.Timestamp.now(tz=cfg["timezone"])
    mins = now.hour * 60 + now.minute
    by_id = {p.id: p for p in st.positions.values()}
    decisions, unknown = [], False
    for r in rows:
        p = by_id.get(r["id"])
        if p is None:
            continue
        plan = position_plan(ctx, p, now)
        r.update(plan)
        hz = []
        if r.get("stop_missing"):
            hz.append(("n", "no stop"))
            unknown = True
        if r.get("to_stop_usd") is None:
            unknown = True
        if p.meta.get("pending_close"):
            hz.append(("n", "close failed — retrying"))
        if plan["deadline_min"] <= mins:
            hz.append(("n", "past its exit time"))
        elif plan["deadline_min"] - mins <= 15:
            hz.append(("w", f"exits at {plan['deadline']}"))
        if (p.mfe_r or 0) >= 1.0 and (r.get("r_now") is not None) and r["r_now"] <= 0.3:
            hz.append(("w", f"gave back from +{p.mfe_r:.1f}R"))
        if r.get("stop") and r.get("initial_stop") and (r["stop"] - r["entry"]) * p.side > 0:
            hz.append(("y", "stop in profit"))
        r["hazards"] = [{"level": a, "text": b} for a, b in hz]
        if str(p.strategy or "").startswith("gold_breakout"):
            r["gain_atr"] = gain_in_ranges(ctx, p)
        r["spark"] = spark(ctx, p)
        from ..dashboard import posinfo
        r["bias_now"] = posinfo.bias(st, cfg, p)
        r.update(posinfo.money(p, float(cfg["instruments"][p.symbol]["multiplier"]), plan["target"]))
        r.update(posinfo.pips(cfg, p, plan["target"]))
        decisions.append({"min": plan["deadline_min"], "time": plan["deadline"], "kind": "exit",
                          "text": f"{r['symbol']} {r['side'].lower()}: {plan['deadline_why']}"})
    early = close_minute(now.date())
    fa = cfg["sessions"]["flatten_at"]
    if early:
        decisions.append({"min": max(0, early - 30), "time": f"{(early - 30) // 60:02d}:{(early - 30) % 60:02d}",
                          "kind": "calendar", "text": f"holiday early close: no new entries; flat at "
                                                     f"{(early - 2) // 60}:{(early - 2) % 60:02d}, market stops {early // 60}:{early % 60:02d}"})
    else:
        decisions.append({"min": int(fa[:2]) * 60 + int(fa[3:5]), "time": fa, "kind": "flatten", "text": "session flatten: everything closes"})
    for n in (news or [])[:3]:
        m = mins + int(n.get("in_minutes", 0))
        if 0 <= n.get("in_minutes", 0) <= 240:
            decisions.append({"min": m, "time": f"{(m // 60) % 24:02d}:{m % 60:02d}", "kind": "news",
                              "text": f"{n.get('event')} ({n.get('tier')})"})
    decisions = sorted([d for d in decisions if d["min"] >= mins - 1], key=lambda d: d["min"])[:6]
    to_stop = sum(r.get("to_stop_usd") or 0 for r in rows)
    last = [pd.Timestamp(t) for t in (st.last_bar_ts or {}).values() if t]
    q_age = (pd.Timestamp.now(tz="UTC") - max(last).tz_convert("UTC")).total_seconds() - 60 if last else None
    sync = getattr(st, "broker_sync_ts", None)
    return {"status": {"env": "LIVE" if cfg["mode"] == "live" else "PRACTICE" if cfg["mode"] == "paper" else cfg["mode"].upper(),
                       "quote_age_s": round(q_age) if q_age is not None else None,
                       "sync_age_s": round(_t.time() - sync) if sync else None,
                       "calendar_stale": stale(now.date())},
            "buffer": {"room_usd": round(loss_cap + day_pnl - to_stop, 2) if loss_cap else None,
                       "to_stop_usd": round(to_stop, 2), "unknown": unknown},
            "decisions": decisions}


def lot_preview(ctx, key: str) -> dict | None:
    """What a book's fixed lot would really trade right now (Dec 21 2026): the margin room and, for the gold breakout
    (its stop is 1% of price), the risk ceiling. Other books' stops are only known at the entry."""
    from .. import risk_controls as RC
    from ..agents.trading import book_qty, qty_rules
    st, cfg = ctx.state, ctx.cfg
    _, _, sym = RC._lot_at(cfg, key)
    ic, px, eq = cfg["instruments"].get(sym) or {}, (st.last_prices or {}).get(sym), st.equity
    if not (px and eq and ic):
        return None
    want, k = RC.get_lots(cfg, key), float(ic["multiplier"]) / _lot_units(cfg, sym)
    step, least = qty_rules(ic)
    dist = px * 0.01 if key == "gold_breakout" else px * 1e-6          # tiny = "ignore the stop", so only margin can cut
    qty, how = book_qty(cfg, st, {"lots": want}, ic, sym, px, eq, dist, 0.0, step, True)
    qty = 0.0 if qty < least else qty
    return {"lots": round(qty * k, 4), "want": want, "cut": qty * k < want - 1e-9, "how": how}


def risk_data(ctx) -> dict:
    """Risk controls + which allowed playbook strategies have a cell in the current playbook (a listed strategy with
    no cell never trades, so the page says so)."""
    from .. import risk_controls as RC
    from ..agents.playbook_trader import cell_allowed
    cfg = ctx.cfg
    out = RC.view(cfg, ctx.state.equity)
    for row in out["items"]:
        if row.get("lots"):
            row["next"] = lot_preview(ctx, row["key"])
    allow = (cfg.get("playbook") or {}).get("account_allow") or {}
    cells = []
    hold = getattr(ctx, "playbook", None)
    if hold is not None:
        cells = (hold.data or {}).get("cells", [])
    strategies = []
    for sym, items in allow.items():
        for item in items or []:
            name, _, tf = str(item).partition(":")
            hit = [c["id"] for c in cells if c.get("sym") == sym and c.get("setup") == name
                   and cell_allowed({"playbook": {"account_allow": {sym: [item]}}}, name, sym, c.get("tf", ""))]
            strategies.append({"symbol": sym, "setup": name, "tf": tf or "any", "cells": hit})
    rules = []
    for key, label in (("gold_breakout_account", "Gold overnight breakout"), ("h1_trend_account", "Gold H1 trend"),
                       ("c10_account", "C10 afternoon (NDQ)")):
        c = cfg.get(key) or {}
        rules.append({"key": key, "label": label, "on": bool(c.get("enabled")) and (cfg["mode"] != "live" or bool(c.get("allow_live"))),
                      "symbols": c.get("symbols") or []})
    out.update(strategies=strategies, rules=rules, equity=round(ctx.state.equity or 0, 2),
               playbook_source=getattr(hold, "source", None) if hold is not None else None)
    return out


def review_data(ctx, days: int = 30) -> dict:
    import pandas as pd
    since = (ctx.state.now - pd.Timedelta(days=max(1, min(int(days), 365)))).isoformat() if ctx.state.now is not None else None
    db = ctx.journal.db
    q = "SELECT t.*, r.tags AS rtags, r.grade, r.lesson FROM trades t LEFT JOIN live_review r ON r.trade_id=t.id " \
        "WHERE t.status='closed'" + (" AND t.closed>=?" if since else "") + " ORDER BY t.closed DESC LIMIT 500"
    rows = [dict(x) for x in db.execute(q, (since,) if since else ())]
    trades, by_tag, by_setup, by_day, by_hour = [], {}, {}, {}, {}
    for t in rows:
        tags = json.loads(t.get("rtags") or "[]")
        r = t.get("r_multiple") or 0.0
        setup = str(t.get("strategy") or "").split(":")[0]
        trades.append({"id": t["id"], "symbol": t["symbol"], "side": t["side"], "strategy": t["strategy"], "opened": t["opened"],
                       "closed": t["closed"], "r": r, "pnl": t.get("realized"), "exit": t.get("exit_reason"),
                       "note": t.get("notes") or "", "tags": tags, "grade": t.get("grade"), "lesson": t.get("lesson") or ""})
        for k, d in [(x, by_tag) for x in tags] + [(setup, by_setup), ((t["closed"] or "")[:10], by_day),
                                                    (int(t.get("hour") or 0), by_hour)]:
            a = d.setdefault(k, {"n": 0, "r": 0.0, "wins": 0})
            a["n"] += 1
            a["r"] = round(a["r"] + r, 3)
            a["wins"] += int(r > 0)
    n = len(trades)
    reviewed = sum(1 for t in trades if t["tags"] or t["grade"] or t["lesson"])
    return {"days": days, "n": n, "reviewed": reviewed, "sum_r": round(sum(t["r"] for t in trades), 2),
            "win_rate": round(sum(t["r"] > 0 for t in trades) / n, 3) if n else 0.0, "trades": trades,
            "by_tag": by_tag, "by_setup": by_setup, "by_day": dict(sorted(by_day.items())), "by_hour": by_hour, "tags": TAGS}


def compare_data(ctx, rng: str, members: MemberStore | None) -> dict:
    import pandas as pd

    from ..dashboard.server import by_symbol, compare_start
    now = ctx.state.now
    days = {"week": 7, "month": 30, "quarter": 90}.get(rng)
    since = (now.normalize() - pd.Timedelta(days=days - 1)).isoformat() if days and now is not None else None
    out = []
    for key, c in (("live", ctx), *((getattr(ctx, "shadows", None) or {}).items())):
        own = compare_start(ctx, c) if key != "live" else None
        s_b = own if own and (since is None or own > since) else since
        sm = c.journal.summary(since=s_b)
        daily = c.journal.daily(s_b[:10] if s_b else None)
        cum, curve = 0.0, []
        for d in sorted(daily):
            cum = round(cum + daily[d]["r"], 2)
            curve.append([d, cum])
        out.append({"book": key, "mode": getattr(c, "selection_mode", key), "paper": key != "live", "since": s_b,
                    "trades": sm["trades"], "win_rate": sm["win_rate"], "sum_r": sm["sum_r"], "avg_r": sm.get("avg_r", 0.0),
                    "pnl": sm["pnl"], "curve": curve, "symbols": by_symbol(c.journal, s_b),
                    "best_day": max((v["r"] for v in daily.values()), default=0.0),
                    "worst_day": min((v["r"] for v in daily.values()), default=0.0)})
    copies = None
    if members is not None:
        rows = [c for c in members.copies(None, 2000) if c["status"] in ("closed", "open", "failed", "skipped")]
        if since:
            t0 = pd.Timestamp(since).timestamp()
            rows = [c for c in rows if (c["opened"] or 0) >= t0]
        done = [c for c in rows if c["status"] == "closed"]
        copies = {"copied": len([c for c in rows if c["status"] in ("closed", "open")]), "closed": len(done),
                  "failed": sum(c["status"] == "failed" for c in rows), "skipped": sum(c["status"] == "skipped" for c in rows),
                  "sum_r": round(sum(c["r"] or 0 for c in done), 2)}
    return {"range": rng, "since": since, "books": out, "copies": copies}


def feed_data(ctx) -> dict:
    """What a member may see of the bot: open trades and recent results, in R and prices only."""
    st = ctx.state
    open_ = [{"symbol": p.symbol, "side": "LONG" if p.side > 0 else "SHORT", "entry": p.entry, "stop": p.stop,
              "r_now": _r_now(p), "opened": p.opened_ts.isoformat() if p.opened_ts is not None else None,
              "setup": str(p.strategy).split(":")[0]} for p in st.positions.values() if p.status == "open"]
    recent = [{"symbol": t["symbol"], "side": t["side"], "r": t.get("r_multiple"), "closed": t.get("closed"),
               "setup": str(t.get("strategy") or "").split(":")[0], "exit": t.get("exit_reason")}
              for t in ctx.journal.trades(30)]
    return {"now": st.now.isoformat() if st.now is not None else None, "open": open_, "recent": recent,
            "trading": st.trading_enabled}
