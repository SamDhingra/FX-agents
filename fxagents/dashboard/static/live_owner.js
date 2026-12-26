/* FX-Agents LIVE — the owner's additions to the dashboard (loaded only on the live site, only for the owner).
   Adds: LIVE badge · Desk (account, limits, one-tap controls per open trade, pre-trade checklist, latest setups,
   markets) · Journal & review (tags, grade, notes, lessons, weekly patterns) · Compare redesigned for live ·
   Members (invites, approvals, copy switch with authenticator code, audit) · Account security.
   Removes: Backtests and Backtester (their endpoints answer 404 on the live site). */
(() => {
"use strict";
const L = window.FX_LIVE || {};
document.body.classList.add("fxlive");

/* every state-changing request carries x-fx: 1 (the server refuses it otherwise — cross-site forms can't add it) */
const _fetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => {
  const m = String((init && init.method) || (input && input.method) || "GET").toUpperCase();
  if(m !== "GET" && m !== "HEAD"){ init = {...init, headers: new Headers(init.headers || {})}; init.headers.set("x-fx", "1"); }
  return _fetch(input, init);
};
const J = async (url, body, method) => {
  const r = await fetch(url, body === undefined && !method ? {credentials:"same-origin"} :
    {method: method || "POST", credentials:"same-origin", headers:{"content-type":"application/json"}, body: JSON.stringify(body || {})});
  let d = null; try{ d = await r.json(); }catch(e){}
  if(!r.ok) throw new Error((d && d.detail) || ("HTTP " + r.status));
  return d;
};
const E = s => esc(s);
const R = (x, d=2) => sR(x, d);
const ago = iso => { if(!iso) return ""; const s = (Date.now() - new Date(iso)) / 1000; return s < 90 ? Math.round(s) + "s" : s < 5400 ? Math.round(s/60) + "m" : Math.round(s/3600) + "h"; };

/* ── remove research pages that don't belong on the live site ── */
for(const p of ["backtests", "bt"]){ $$(`[data-p="${p}"]`).forEach(x => x.remove()); const s = $("#p-" + p); if(s) s.remove(); delete titles[p]; }
const mi = MORE.indexOf("backtests"); if(mi >= 0) MORE.splice(mi, 1);
const mj = MORE.indexOf("bt"); if(mj >= 0) MORE.splice(mj, 1);

/* ── LIVE badge ── */
const tchips = $(".tchips");
if(tchips) tchips.insertAdjacentHTML("afterbegin", `<span class="livebadge" title="Real-money account"><i></i>LIVE</span>`);
const brand = $(".brand small"); if(brand) brand.textContent = "LIVE · REAL MONEY";

/* ── status line on every page (Dec 16 2026, Gemini + ChatGPT reviews): prices, broker check, room at the stops ── */
const topbar = $("header.top");
if(topbar) topbar.insertAdjacentHTML("afterend", `<div class="lv-strip" id="lvStrip" role="status" aria-live="polite"><span class="mut">Checking the account…</span></div>`);
const ageTxt = s => s == null ? "—" : s < 90 ? `${Math.max(0, s)}s` : s < 5400 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`;
function strip(d){
  const el = $("#lvStrip"); if(!el || !d) return;
  const st = d.status || {}, b = d.buffer || {};
  const q = st.quote_age_s, y = st.sync_age_s;
  const qs = q == null ? "w" : q > 600 ? "n" : q > 120 ? "w" : "y", ys = y == null ? "w" : y > 180 ? "n" : y > 90 ? "w" : "y";
  const room = b.unknown ? ["n", "room at stops unknown — a stop is missing"]
    : b.room_usd == null ? ["w", "no daily limit set"]
    : [b.room_usd < 0 ? "n" : b.room_usd < 0.25 * (d.account.loss_cap || 1) ? "w" : "y",
       b.room_usd < 0 ? `${money(-b.room_usd, 0)} past the daily limit if every stop is hit` : `${money(b.room_usd, 0)} of room if every stop is hit`];
  const state = d.hold ? ["w", "on hold"] : !d.trading_enabled ? ["n", "entries off"] : ["y", "trading"];
  /* one slim line (Dec 25 2026): the balance away from the desk, and otherwise only what is wrong */
  STRIP = d; opsHold(d);
  const a = d.account, bad = [];
  if(qs !== "y") bad.push(`<span class="s-${qs}" title="Time since the last completed 1-minute candle">prices ${ageTxt(q)} old</span>`);
  if(ys !== "y") bad.push(`<span class="s-${ys}" title="Time since the bot last compared its positions with OANDA's">broker checked ${ageTxt(y)} ago</span>`);
  if(b.unknown || (b.room_usd != null && room[0] !== "y")) bad.push(`<button class="s-${room[0]} lv-link" data-go="desk">${room[1]}</button>`);
  if(st.calendar_stale) bad.push(`<span class="s-n">holiday calendar expired</span>`);
  const bal = page === "desk" ? "" : `<div class="sl-bal"><b class="num">${money(a.equity, 2)}</b><span class="num ${cls(a.day_pnl)}">${smoney(a.day_pnl, 2)}</span><span class="mut">today</span></div>`;
  el.hidden = !bal && !bad.length;
  el.innerHTML = bal + (bad.length ? `<div class="sl-bad">${bad.join("")}</div>` : "");
  el.querySelectorAll("[data-go]").forEach(x => x.onclick = () => go(x.dataset.go));
}
/* Hold lives behind the status button with Pause and Flatten */
let STRIP = null, HOLD_DRAWN = null;
function opsHold(d){
  window.OPS_HOLD = !!d.hold; freshness();
  const box = $("#opsExtra"); if(!box || HOLD_DRAWN === !!d.hold) return;       // redraw only on a change, so a typed code stays
  HOLD_DRAWN = !!d.hold;
  box.innerHTML = d.hold
    ? `<div class="opsrow"><div><b>Account is on hold</b><small>No new trades until you release it with your authenticator code.</small></div><span class="lv-inline" style="margin:0"><input id="holdCode" inputmode="numeric" autocomplete="one-time-code" placeholder="Authenticator code" aria-label="Authenticator code"><button class="lv-btn pri" data-hold="off">Release</button></span><div class="lv-msg" id="ctlMsg"></div></div>`
    : `<div class="opsrow"><div><b>Hold account</b><small>Stops new trades until you release it with a code.</small></div><button class="btn" data-hold="on">Hold account</button><div class="lv-msg" id="ctlMsg"></div></div>`;
  wireHold();
}

window.OWN_STRIP = true;                                        // this line replaces the shared balance line
async function pollStrip(){ try{ const d = await J("api/live/desk"); if(page !== "desk") strip(d); }catch(e){} }
setInterval(() => { if(document.visibilityState === "visible" && page !== "desk") pollStrip(); }, 20000);
pollStrip();

/* ── new pages ── */
const PAGES = {
  desk: ["Live desk", "The account, every open trade, today so far and what comes next."],
  journal: ["Journal & review", "Tag, grade and annotate every live trade; see which habits make and cost money."],
  lcompare: ["Live vs paper", "The real account next to its paper books — by book, by instrument, over time."],
  risk: ["Risk", "Risk per trade for each book and the account limits, inside the ceilings set on the server."],
  members: ["Members", "Invites, approvals, copy switch and the audit log."],
  account: ["Account security", "Your sign-ins, password and sessions."]};
const main = $("#workspace");
for(const [p, [t, d]] of Object.entries(PAGES)){
  titles[p] = t; pageDescriptions[p] = d;
  main.insertAdjacentHTML("beforeend", `<section class="page" id="p-${p}"><div class="lv-grid" id="lv-${p}"><div class="lv-card">Loading…</div></div></section>`);
}
shortTitles.risk = "Risk"; shortTitles.desk = "Desk"; shortTitles.journal = "Journal"; shortTitles.lcompare = "Compare"; shortTitles.members = "Members"; shortTitles.account = "Security";
const sprite = document.querySelector("symbol#i-sun");                 /* a sliders icon for the Risk page */
if(sprite) sprite.insertAdjacentHTML("afterend", `<symbol id="i-dial" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></symbol>`);
const side = $("aside");
const firstLabel = side.querySelector(".nav-label");
firstLabel.insertAdjacentHTML("afterend", `<button class="nav" data-p="desk"><svg><use href="#i-target"/></svg>Live desk</button><button class="nav" data-p="risk"><svg><use href="#i-dial"/></svg>Risk</button>`);
HIST.splice(0, HIST.length, ["calendar", "Calendar"], ["trades", "Trades"], ["journal", "Review"], ["lcompare", "Live vs paper"]);
$$('[data-p="compare"]').forEach(b => b.dataset.p = "lcompare");
const mon = [...side.querySelectorAll(".nav-label")].pop();
mon.insertAdjacentHTML("beforebegin", `<div class="nav-label">LIVE</div><button class="nav" data-p="members"><svg><use href="#i-bot"/></svg>Members</button><button class="nav" data-p="account"><svg><use href="#i-sun"/></svg>Account security</button>`);
const sheet = $("#moreSheet");
sheet.insertAdjacentHTML("afterbegin", `<button data-p="analysis"><svg><use href="#i-ana"/></svg>Analysis</button><button data-p="members"><svg><use href="#i-bot"/></svg>Members</button><button data-p="account"><svg><use href="#i-sun"/></svg>Account security</button>`);
MORE.push("analysis", "members", "account");
const anTab = $('.tabbar [data-p="analysis"]');            /* Desk, History, Risk, Markets, More */
if(anTab){ anTab.dataset.p = "risk"; anTab.innerHTML = `<svg><use href="#i-dial"/></svg>Risk`; $('.tabbar [data-p="history"]').after(anTab); }
side.querySelectorAll('[data-p="home"]').forEach(b => b.remove());            /* the overview is part of the desk now */
const homeTab = $('.tabbar [data-p="home"]');
if(homeTab){ homeTab.dataset.p = "desk"; homeTab.lastChild.textContent = "Desk"; }
$$('[data-p="desk"],[data-p="risk"],[data-p="members"],[data-p="account"],#moreSheet [data-p="analysis"]').forEach(b => b.onclick = () => go(b.dataset.p));

let timer = null;
const _go = go;
go = function(p){
  if(p === "home") p = "desk";
  if(p === "history") p = histLast();
  _go(p);
  clearInterval(timer); timer = null;
  if(STRIP) strip(STRIP); else pollStrip();
  if(!PAGES[p]) return;
  const load = {desk: loadDesk, risk: loadRisk, journal: loadJournal, lcompare: loadCompare, members: loadMembers, account: loadAccount}[p];
  load();
  if(p === "desk" && DESK_BUILT && S) deskShared(S);
  if(p === "desk") timer = setInterval(() => {
    const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest("#lv-desk input");
    if(document.visibilityState === "visible" && page === "desk" && !typing) loadDesk(); }, 5000);
};
document.addEventListener("visibilitychange", () => { if(document.visibilityState === "visible" && page === "desk") loadDesk(); });

/* ════════════════ DESK (Dec 14 2026: cockpit, price rails, books, risk, full charts) ════════════════ */
let DESK = null, RISK = null, armed = {};
const HIDE = new Set(L.hide || []);
const BOOKS = [["gold_breakout", "Gold breakout", s => s.startsWith("gold_breakout")],
               ["h1_trend", "Gold H1 trend", s => s.includes("h1_vol_trend")],
               ["c10", "C10 afternoon", s => s.startsWith("c10_afternoon")],
               ["na_mom", "NDQ noise band", s => s.startsWith("na_mom")],
               ["playbook", "Playbook", s => s.includes("@pb-")]];
const bookOf = s => (BOOKS.find(b => b[2](String(s || ""))) || [null, "Other"]);
const stratLabel = s => { s = String(s || ""); const b = bookOf(s); if(b[0] && b[0] !== "playbook") return b[1];
  const m = s.match(/^([a-z0-9_]+):(\d+[mhd])@/); return m ? `${m[1]} ${m[2]}` : s.split("@")[0]; };
const symName = s => ({XAUUSD:"Gold", NDQ:"NDQ", US30:"US30", US2000:"US2000"})[s] || s;
async function loadDesk(){
  try{ [DESK, RISK] = await Promise.all([J("api/live/desk"), RISK && Date.now() - (RISK._t || 0) < 60000 ? RISK : J("api/live/risk").then(r => (r._t = Date.now(), r))]); }
  catch(e){ if(!DESK_BUILT) $("#lv-desk").innerHTML = `<div class="lv-card">Couldn't load the desk (${E(e.message)}).</div>`; else toast("Couldn't refresh the desk: " + e.message); return; }
  strip(DESK);
  const first = !DESK_BUILT;
  renderDesk();
  if(first && S && page === "desk"){ deskShared(S); if(typeof loadBiasGrid === "function") loadBiasGrid(false).then(() => S && bias(S)); }
}
function gauge(d){
  const a = d.account, cap = a.loss_cap || 0;
  if(!cap) return "";
  if(window.voltGauge && document.documentElement.dataset.skin === "volt"){
    /* Dec 16 2026 (ChatGPT desk proposal): share of the daily limit used if every stop is hit from here */
    const toStop = d.buffer ? d.buffer.to_stop_usd : 0, atStops = (a.day_pnl || 0) - toStop, room = d.buffer ? d.buffer.room_usd : cap + atStops;
    const unk = d.buffer && d.buffer.unknown;
    return `<div class="ck-vg">${voltGauge(Math.max(0, -atStops) / cap, unk ? {label:"Limit used at stops", status:"n", statusText:"A stop is missing"} : {label:"Limit used at stops"})}
      <div class="vrows"><div><span>Daily loss limit</span><b>${money(cap, 2)}</b></div><div><span>Day P&amp;L at stops</span><b class="${cls(atStops)}">${smoney(atStops, 2)}</b></div>
      <div class="tot"><span>Room at stops</span><b class="${room < 0 ? "down" : ""}">${smoney(room, 2)}</b></div></div></div>`;
  }
  // loss from the current price to each stop (day P&L already holds the open P&L) — the server's figure
  const open = d.buffer ? d.buffer.to_stop_usd : d.positions.reduce((s, p) => s + (p.to_stop_usd != null ? p.to_stop_usd : (p.risk_usd || 0)), 0);
  const pnl = a.day_pnl || 0, span = cap * 2;                       // the track runs −limit … +limit
  const x = v => Math.max(0, Math.min(100, 50 + 50 * v / cap));
  const now = x(pnl), worst = x(pnl - open);
  const over = pnl - open < -cap;
  return `<div class="lv-gauge" role="img" aria-label="Today ${smoney(pnl, 0)}; if every open trade stopped out ${smoney(pnl - open, 0)}; the account halts at −${money(cap, 0)}">
    <div class="trk"><span class="neg"></span><span class="pos"></span>
      <span class="risk" style="left:${worst}%;width:${Math.max(0, now - worst)}%"></span>
      <span class="zero"></span><span class="halt"></span><span class="me ${pnl >= 0 ? "u" : "d"}" style="left:${now}%"></span></div>
    <div class="lbl"><span>Halt −${money(cap, 0)}</span><span>0</span><span>+${money(cap, 0)}</span></div>
    <div class="cap ${over ? "hot" : ""}">${d.buffer && d.buffer.unknown ? `<b class="down">A stop is missing — the loss if stops are hit can't be worked out.</b> ` : ""}${open ? `If every stop is hit from here (−${money(open, 0)}), today ends at <b class="${cls(pnl - open)}">${smoney(pnl - open, 0)}</b>${over ? " — past the daily halt" : ""}.` : `Nothing at risk right now.`}</div></div>`;
}
/* Dec 21 2026 (Sam): the live desk and the overview are one page. The page is built once from fixed slots; each refresh
   repaints only the slots whose content changed, and never while a finger is down or an input has the cursor (the old
   desk rebuilt everything every 5 s, which could swallow a tap). The equity chart and the market-bias cards are the
   overview's own, moved here. */
let PRESS = 0, DESK_BUILT = false, FIRST_OPEN = false;
document.addEventListener("pointerdown", e => { if(e.target.closest && e.target.closest("#lv-desk")) PRESS = Date.now() + 4000; }, true);
["pointerup", "pointercancel"].forEach(t => document.addEventListener(t, () => { if(PRESS) PRESS = Date.now() + 350; }, true));
function buildDesk(){
  if(DESK_BUILT) return; DESK_BUILT = true;
  const el = $("#lv-desk"); el.classList.add("dk");
  el.innerHTML = `<div id="dkNews" class="dk-news"></div>` +
    `<div class="lv-card" id="dk-acct"></div>
     <div class="dk-col dk-a"><div class="lv-card dk-pos lv-postab" id="dk-pos"></div><div class="lv-card dk-day" id="dk-day"></div>
       <div class="dk-perf" id="dkPerf"></div><div class="dk-mkt" id="dkMkt"></div></div>
     <div class="dk-col dk-b">${["limit", "check", "books", "saw"].map(k => `<div class="lv-card dk-${k}" id="dk-${k}"></div>`).join("")}</div>`;
  const mv = (sel, to) => { const n = $(sel); if(n) $(to).appendChild(n); };
  $("#lv-desk").before($("#lookHost"));
  mv("#newsBanner", "#dkNews"); mv("#hero", "#dkPerf"); mv("#p-home .market-card", "#dkMkt");
}
/* the overview's own painters, now that its cards live on the desk */
const _renderLv = render;
render = function(s){ _renderLv(s); if(page === "desk") deskShared(s); };
function deskShared(s){ if(!s || !DESK_BUILT) return; try{ banner(s); hero(s); equity(s); bias(s); }catch(e){ console.warn("desk", e); } }
setInterval(() => { if(page === "desk" && document.visibilityState === "visible" && typeof loadBiasGrid === "function") loadBiasGrid(false).then(() => S && page === "desk" && bias(S)); }, 30000);

function slot(id, html){
  const el = $("#dk-" + id); if(!el || el._h === html) return false;
  const a = document.activeElement;
  if(a && a.tagName === "INPUT" && el.contains(a)) return false;
  el._h = html; el.innerHTML = html; return true;
}
const held = iso => { const m = Math.max(0, Math.round((new Date(DESK.now) - new Date(iso)) / 60000)); return m < 60 ? m + "m" : Math.floor(m / 60) + "h " + String(m % 60).padStart(2, "0") + "m"; };
const pipTxt = p => p.pips_now == null ? "" : `${p.pips_now > 0 ? "+" : p.pips_now < 0 ? "−" : ""}${fmt(Math.abs(p.pips_now), 1)} ${p.pip_word || "pips"}`;
const lotTxt = v => fmt(v, 2) + " lot";

/* the trading day as one line, 17:00 → 17:00 New York: sessions, every trade as a bar, where each open one must end,
   the news still to come, and a dot for each setup the bot looked at */
const dayPos = m => ((m - 1020 + 2880) % 1440) / 14.40;
const nyMin = iso => { const t = new Date(iso).toLocaleTimeString("en-GB", {timeZone:"America/New_York", hour:"2-digit", minute:"2-digit"}); return +t.slice(0, 2) * 60 + +t.slice(3, 5); };
function dayLine(d, pos, done){
  const now = dayPos(nyMin(d.now)), bars = [];
  const add = (t, open) => { const a = dayPos(nyMin(t.opened)), z = open ? now : dayPos(nyMin(t.closed)); bars.push({t, open, a: a > z ? 0 : a, z}); };
  (done || []).forEach(t => t.opened && add(t, false)); pos.forEach(p => p.opened && add(p, true));
  bars.sort((x, y) => x.a - y.a);
  const lanes = [];
  bars.forEach(b => { const end = b.open && b.t.deadline_min != null ? Math.max(b.z, dayPos(b.t.deadline_min)) : b.z;
    let k = lanes.findIndex(e => e <= b.a - .4); if(k < 0){ k = lanes.length; lanes.push(0); } lanes[k] = Math.max(end, b.a + 2); b.k = k; b.end = end; });
  const H = Math.max(1, lanes.length) * 16 + 8;
  const col = v => v == null || v === 0 ? "var(--muted)" : v > 0 ? "var(--up)" : "var(--down)";
  const bar = b => { const pnl = b.open ? b.t.unrealized : b.t.realized;
    const tt = `${symName(b.t.symbol)} ${String(b.t.side).toLowerCase()}, ${stratLabel(b.t.strategy)}: ${pnl == null ? "" : smoney(pnl, 2)}${b.open ? ", open" : ""}`;
    return `${b.open && b.end > b.z ? `<span class="to" style="left:${b.z}%;width:${b.end - b.z}%;top:${b.k * 16 + 9}px;--c:${col(pnl)}"></span>` : ""}<button class="tr${b.open ? " live" : ""}" data-day="${E(b.t.id)}" data-open="${b.open ? 1 : 0}" title="${E(tt)}" aria-label="${E(tt)}" style="left:${b.a}%;width:max(8px,${Math.max(0, b.z - b.a)}%);top:${b.k * 16 + 4}px;--c:${col(pnl)}"></button>`; };
  const start = new Date(new Date(d.now).getTime() - now * 14.4 * 60000);
  const dots = d.signals.filter(x => !HIDE.has(x.symbol) && x.ts && new Date(x.ts) >= start).map(x => `<i class="sg ${x.action === "taken" ? "u" : ""}" style="left:${dayPos(nyMin(x.ts))}%" title="${E(hm(x.ts) + " " + symName(x.symbol) + " " + stratLabel(x.strategy) + ": " + (x.action === "taken" ? "taken" : x.why || x.action))}"></i>`).join("");
  const news = (d.decisions || []).filter(x => x.kind === "news" || x.kind === "calendar").map(x => `<i class="nw" style="left:${dayPos(x.min)}%" title="${E(x.time + " " + x.text)}"></i>`).join("");
  const flat = String(d.flatten_at || "15:50"), fm = +flat.slice(0, 2) * 60 + +flat.slice(3, 5);
  const ses = [["Asia", 1140, 180], ["London", 180, 480], ["New York", 480, 1020]].map(([n, a, z]) => { const x = dayPos(a), y = n === "New York" ? 100 : dayPos(z);
    return `<span class="ss${now >= x && now < y ? " on" : ""}" style="left:${x}%;width:${y - x}%">${n}</span>`; }).join("");
  return `<div class="dl"><div class="dl-ss">${ses}</div><div class="dl-tr" style="height:${H}px">${bars.map(bar).join("")}
      <span class="fl" style="left:${dayPos(fm)}%" title="Everything closes at ${E(flat)}"></span><span class="nowl" style="left:${now}%"></span></div>
    <div class="dl-sg">${dots}${news}</div><div class="dl-ax num">${[["17:00", 1020], ["21:00", 1260], ["01:00", 60], ["05:00", 300], ["09:00", 540], ["13:00", 780]].map(([t, m]) => `<span style="left:${dayPos(m)}%">${t}</span>`).join("")}</div></div>`;
}
function renderDesk(){
  if(!DESK) return;
  buildDesk();
  if(PRESS && Date.now() < PRESS){ setTimeout(renderDesk, Math.max(60, PRESS - Date.now() + 20)); return; }
  PRESS = 0;
  const d = DESK, a = d.account, el = $("#lv-desk");
  const pos = d.positions.filter(p => !HIDE.has(p.symbol));
  const dayPct = a.day_start ? a.day_pnl / a.day_start : 0;
  const openPnl = pos.reduce((s, p) => s + (p.unrealized || 0), 0), b = d.buffer || {};
  const done = LV_CLOSED ? VT.today(LV_CLOSED, d.now).filter(t => !HIDE.has(t.symbol)) : null;
  const realized = done ? done.reduce((s, t) => s + (t.realized || 0), 0) : null;
  const state = d.hold ? ["hold", "On hold", "No new trades until you release it."]
    : !d.trading_enabled ? ["halt", "Entries off", d.halt_reason || "paused"] : ["on", "Trading", `Up to ${a.max_open} trades, flat at ${d.flatten_at}`];
  /* 1 · the account in one glance */
  const acct = $("#dk-acct"); acct.className = `lv-card lv-cockpit dk-acct st-${state[0]}`;
  if(slot("acct", `<div class="ak-l">${state[0] === "on" ? "" : `<div class="ak-st"><span class="ck-state"><i></i>${state[1]}</span><span class="mut">${E(state[2])}</span>${d.hold ? `<button class="lv-btn pri" data-ops>Release</button>` : ""}</div>`}
      <div class="big num">${money(a.equity, 2)}</div>
      <div class="num ck-day ${cls(a.day_pnl)}">${smoney(a.day_pnl, 2)} <span class="mut">today${a.day_start ? `, ${dayPct >= 0 ? "+" : "−"}${Math.abs(dayPct * 100).toFixed(2)}%` : ""}</span></div></div>
    <div class="ak-k"><div><span>Open P&amp;L</span><b class="num ${cls(openPnl)}">${pos.length ? smoney(openPnl, 2) : "$0"}</b><em>${pos.length ? pos.length + (pos.length > 1 ? " trades" : " trade") + " open" : "nothing open"}</em></div>
      <div><span>Closed today</span><b class="num ${cls(realized)}">${realized == null ? "…" : smoney(realized, 2)}</b><em>${done == null ? "" : done.length + (done.length === 1 ? " trade" : " trades")}</em></div>
      <div><span>If every stop is hit</span><b class="num ${b.to_stop_usd ? "down" : ""}">${b.unknown ? "unknown" : b.to_stop_usd ? "−" + money(b.to_stop_usd, 2) : "$0"}</b><em>${b.unknown ? "a stop is missing" : "from the price now"}</em></div></div>`)){ const r = acct.querySelector("[data-ops]"); if(r) r.onclick = () => $("#opsBtn").click(); }
  /* 2 · trades: the row is the summary, a tap opens everything about it in place */
  if(!FIRST_OPEN){ FIRST_OPEN = true; if(pos.length === 1) LV_OPEN.add(pos[0].id); }
  const warn = p => (p.hazards || []).find(h => h.level === "n");
  const emptyTxt = `<div class="vt-empty">${d.hold ? "Nothing open. Release the hold when you're ready to trade." : "Nothing open. New trades appear here the moment they fill."}</div>`;
  const keep = {}, det = [...el.querySelectorAll("#dk-pos details[open]")].map(x => x.dataset.id);
  el.querySelectorAll("#dk-pos input[data-keep]").forEach(i => keep[i.dataset.keep] = i.value);
  if(LV_TAB === "open") VT.pickOne(LV_OPEN, pos.map(p => p.id));
  const rows = LV_TAB === "open"
    ? (pos.length ? VT.cols(false) + pos.map(p => VT.row({id:p.id, symbol:p.symbol, side:p.side, strategy:p.strategy, label:symName(p.symbol),
        sub:`${stratLabel(p.strategy)}, ${lotTxt(p.lots)}${warn(p) ? " · ⚠ " + warn(p).text : ""}`, entry:p.entry, mark:p.last, spark:p.spark,
        pnl:p.unrealized, r:p.r_now, pips:pipTxt(p), biasHtml:VT.biasLine(p), body:LV_OPEN.has(p.id) ? posCard(p) : ""}, LV_OPEN.has(p.id), false)).join("") : emptyTxt)
    : (done == null ? `<div class="vt-empty">Loading…</div>` : done.length ? VT.cols(true) + done.map(t => VT.row({...VT.closedObj(t), label:symName(t.symbol), pips:t.pips == null ? "" : pipTxt({pips_now:t.pips, pip_word:/NDQ|US/.test(t.symbol) ? "pts" : "pips"}), sub:stratLabel(t.strategy) + (t.exit_reason ? ", " + String(t.exit_reason).replace(/_/g, " ") : "")}, false, true)).join("")
        : `<div class="vt-empty">No trades closed since the 17:00 New York roll.</div>`);
  if(slot("pos", VT.head(LV_TAB, pos.length, done ? done.length : null, `<button class="lv-link" data-go="trades">History</button>`) + rows)){
    el.querySelectorAll("#dk-pos input[data-keep]").forEach(i => { if(keep[i.dataset.keep] != null) i.value = keep[i.dataset.keep]; });
    det.forEach(id => { const x = el.querySelector(`#dk-pos details[data-id="${CSS.escape(id)}"]`); if(x) x.open = true; });
    wirePos();
  }
  VT.split($("#dk-pos"), LV_TAB === "open" ? pos.length : 0); VT.paint();
  /* 3 · how much of today's limit is spoken for */
  slot("limit", `<h3>Daily limit <span class="sp"></span><button class="lv-link" data-go="risk">Risk</button></h3>${gauge(d)}`);
  /* 4 · the day */
  const kindIcon = {exit: "⏱", flatten: "■", calendar: "!", news: "✦"};
  const dec = (d.decisions || []).slice(0, 4).map(x => `<div class="lv-row lv-dec k-${E(x.kind)}"><span class="num t">${E(x.time)}</span><i aria-hidden="true">${kindIcon[x.kind] || "·"}</i><span class="grow">${E(x.text)}</span></div>`).join("");
  if(slot("day", `<h3>Today <span class="sp"></span><span class="mut" style="font-weight:500;font-size:12px">New York time</span></h3>${dayLine(d, pos, done)}<div class="lv-list dl-next">${dec}</div>`))
    el.querySelectorAll("[data-day]").forEach(x => x.onclick = () => x.dataset.open === "1" ? toggleTrade(x.dataset.day, true) : openClosed(x.dataset.day));
  slot("check", `<h3>Before the next trade</h3>${checklist(d)}`);
  /* 5 · books, with the size each really trades */
  const books = (RISK ? RISK.items.filter(i => i.book) : []).map(i => {
    const bk = BOOKS.find(x => x[0] === i.key), mine = bk ? pos.filter(p => bk[2](p.strategy)) : [], n = i.next;
    const pct = `${(i.value * 100).toFixed(2)}%${i.capital_frac < 1 ? ` of ${Math.round(i.capital_frac * 100)}%` : ""}`;
    const size = i.lots > 0 ? `<b class="num">${lotTxt(i.lots)}</b>${i.key === "playbook" ? ` <span class="mut">gold, NDQ ${pct}</span>` : ""}` : `<span class="num">${pct}</span>`;
    return `<div class="dk-bk"><span><b>${E(bk ? bk[1] : i.label)}</b>${n && n.cut ? `<small class="warn">${n.lots > 0 ? "Would trade " + lotTxt(n.lots) + " now" : "Can't trade now"}: ${E(cutWhy(n.how))}</small>` : ""}</span>
      ${mine.length ? `<span class="lv-chip on" style="font-size:11px">${mine.length} open</span>` : ""}<span class="sz">${size}</span></div>`; }).join("");
  slot("books", `<h3>Size per trade <span class="sp"></span><button class="lv-link" data-go="risk">Change</button></h3><div>${books || `<div class="mut">—</div>`}</div>
    <div class="mut" style="font-size:12px;margin-top:10px">Members copying: ${d.members.copy_enabled ? `<b class="up">on</b>, ${d.members.linked} connected` : `off`}</div>`);
  slot("saw", `<h3>What the bot saw <span class="sp"></span><span class="mut" style="font-weight:500;font-size:12px">latest first</span></h3><div class="lv-list lv-tl">${
    d.signals.filter(s => !HIDE.has(s.symbol)).sort((x, y) => String(y.ts).localeCompare(String(x.ts))).slice(0, 8).map(s => `<div class="lv-row">
      <span class="lv-dot ${s.action === "taken" ? "u" : s.action === "rejected" ? "d" : ""}"></span><span class="num mut">${E(hm(s.ts))}</span><b>${E(symName(s.symbol))}</b>
      <span class="grow" title="${E(s.why || "")}"><span>${E(stratLabel(s.strategy))}</span> <span class="mut">${s.action === "taken" ? "taken, " + E(s.why || "") : E(s.why || s.action)}</span></span></div>`).join("") || `<div class="mut">No setups yet today.</div>`}</div>`);
  el.querySelectorAll("[data-go]").forEach(x => x.onclick = () => go(x.dataset.go));
  loadClosedLive(false);
}
const cutWhy = how => String(how || "").replace(/^fixed [\d.]+ lot,? ?/, "").replace("cut to the margin room", "not enough margin").replace(/^cut to the (\S+) risk ceiling/, "over the $1 risk ceiling");
function toggleTrade(id, show){
  if(LV_TAB !== "open"){ LV_TAB = "open"; }
  if(VT.wide()){ LV_OPEN.clear(); show = true; }
  const on = show || !LV_OPEN.has(id); on ? LV_OPEN.add(id) : LV_OPEN.delete(id);
  PRESS = 0; renderDesk();
  if(show){ const r = $(`#dk-pos [data-vt="${CSS.escape(id)}"]`); if(r) r.scrollIntoView({block:"nearest", behavior:"smooth"}); }
}
VT.repaint = () => { if(page === "desk" && DESK) renderDesk(); };
window.showOpenTrade = id => { const open = () => { toggleTrade(id, true); setTimeout(() => { const r = $(`#dk-pos [data-vt="${CSS.escape(id)}"] .vt-main`); if(r) r.scrollIntoView({block:"start"}); }, 400); }; go("desk"); if(DESK && DESK_BUILT) open(); else { let n = 0; const w = setInterval(() => { if((DESK && DESK_BUILT) || ++n > 40){ clearInterval(w); if(DESK) open(); } }, 200); } };
function openClosed(id){ const t = (LV_CLOSED || []).find(x => x.id === id); if(t) openTrade(t); }
function wirePos(){
  const el = $("#dk-pos");
  el.querySelectorAll("[data-vtab]").forEach(b => b.onclick = () => { LV_TAB = b.dataset.vtab; PRESS = 0; if(LV_TAB === "closed") loadClosedLive(true); renderDesk(); });
  el.querySelectorAll(".vt-row").forEach(r => r.querySelector(".vt-main").onclick = () => LV_TAB === "closed" ? openClosed(r.dataset.vt) : toggleTrade(r.dataset.vt));
  el.querySelectorAll(".vt-mc").forEach(b => b.onclick = () => openLiveChart(b.dataset.mini));
  wireCards();
}
let LV_TAB = "open", LV_CLOSED = null, LV_CL_AT = 0;
const LV_OPEN = new Set();
async function loadClosedLive(force){
  if(!force && Date.now() - LV_CL_AT < 60000) return;
  LV_CL_AT = Date.now();
  try{ LV_CLOSED = await J("api/trades?limit=60"); }catch(e){ LV_CLOSED = LV_CLOSED || []; }
  if(page === "desk" && DESK) renderDesk();
}
function rail(p){
  const L1 = p.side === "LONG", sgn = L1 ? 1 : -1;
  const T = p.target !== undefined ? p.target : p.target_1r;             // the real target from the server (null = none)
  const tgtOk = T != null;
  const pts = [p.stop, p.entry, p.last ?? p.entry].concat(tgtOk ? [T] : []).filter(v => v != null);
  let lo = Math.min(...pts), hi = Math.max(...pts); const pad = (hi - lo) * .08 || 1; lo -= pad; hi += pad;
  const x = v => ((v - lo) / (hi - lo)) * 100;
  const xs = v => L1 ? x(v) : 100 - x(v);                              // profit is always to the right
  const now = p.last ?? p.entry, a = xs(p.entry), b = xs(now);
  const f = fmt2(p.symbol);
  return `<div class="lv-rail" aria-hidden="true">
    <span class="fill ${(now - p.entry) * sgn >= 0 ? "u" : "d"}" style="left:${Math.min(a, b)}%;width:${Math.abs(b - a)}%"></span>
    <span class="tk stop" style="left:${xs(p.stop)}%"><em>Stop ${f(p.stop)}</em></span>
    <span class="tk entry" style="left:${a}%"><em class="${a > 82 ? "e" : a < 18 ? "s" : ""}">Entry ${f(p.entry)}</em></span>
    ${tgtOk ? `<span class="tk tgt" style="left:${xs(T)}%"><em>Target ${f(T)}</em></span>` : ""}
    <span class="now" style="left:${b}%"></span></div>`;
}
const fmt2 = sym => v => fmt(v, sym === "XAUUSD" ? 2 : 1);
function preview(p, f){
  /* preview only — never an order: banking a share of the position now locks its open P&L (equity doesn't move at
     that instant) and takes that share's loss-to-stop out of the "if every stop is hit" figure */
  const b = (DESK && DESK.buffer) || {}, cut = (p.to_stop_usd || 0) * f;
  if(b.unknown || b.room_usd == null) return `Banking ${f * 100}% removes about ${money(cut, 0)} of loss-to-stop.`;
  return `Banking ${f * 100}% now: loss if every stop is hit falls from ${money(b.to_stop_usd, 0)} to ${money(b.to_stop_usd - cut, 0)}; room before the daily limit goes from <b class="${cls(b.room_usd)}">${smoney(b.room_usd, 0)}</b> to <b class="${cls(b.room_usd + cut)}">${smoney(b.room_usd + cut, 0)}</b> (before spread and slippage).`;
}
const AV = {XAUUSD:["AU", "gold"], NDQ:["N", "ndq"], US30:["DJ", "dj"], US2000:["RT", "rt"], USDJPY:["¥", "jpy"]};
const avatar = s => { const a = AV[s] || [String(s).slice(0, 2), "x"]; return `<span class="lv-av av-${a[1]}" aria-hidden="true">${E(a[0])}</span>`; };
function sparkSvg(v, up){
  if(!v || v.length < 2) return "";
  const lo = Math.min(...v), hi = Math.max(...v), sp = (hi - lo) || 1, W = 96, H = 28;
  const pts = v.map((y, i) => `${(i / (v.length - 1) * W).toFixed(1)},${(H - 2 - (y - lo) / sp * (H - 4)).toFixed(1)}`).join(" ");
  const c = up ? "var(--up)" : "var(--down)";
  return `<svg class="lv-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><polyline points="0,${H} ${pts} ${W},${H}" fill="${c}" opacity=".12" stroke="none"/><polyline points="${pts}" fill="none" stroke="${c}" stroke-width="1.6" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}
function posCard(p){
  const k = id => armed[p.id + ":" + id], f = fmt2(p.symbol), w = p.pip_word || "pips";
  const beDone = (p.be - p.stop) * (p.side === "LONG" ? 1 : -1) <= 0;
  const cut = /cut to/.test(p.sizing || "");
  return `<div class="lv-pos" data-id="${E(p.id)}">
    <div class="pd-top"><div class="pd-pip"><b class="num ${cls(p.pips_now)}">${p.pips_now == null ? "—" : `${p.pips_now > 0 ? "+" : p.pips_now < 0 ? "−" : ""}${fmt(Math.abs(p.pips_now), 1)}`}</b><span class="mut">${w}</span></div>
      <div class="pd-meta mut">Opened ${E(hm(p.opened))}, held ${held(p.opened)}${p.mfe_r > 0 ? `<br>Best so far ${R(p.mfe_r)}` : ""}${p.partial_done ? `<br>Part already banked` : ""}</div></div>
    ${(p.hazards || []).length ? `<div class="lv-hz">${p.hazards.map(h => `<span class="hz-${E(h.level)}">${E(h.text)}</span>`).join("")}</div>` : ""}
    ${VT.mini(p).replace("</div>", rail(p) + "</div>")}
    ${VT.facts(p)}
    ${p.sizing ? `<div class="lv-plan ${cut ? "warn" : "mut"}">Size: ${E(lotTxt(p.lots))} (${E(p.sizing)})</div>` : ""}
    ${p.gain_atr && p.gain_atr.x > 0 ? `<div class="lv-plan"><b class="num">${p.gain_atr.x.toFixed(1)}×</b> <span class="mut">gold's 5-min range in profit, ${E(p.gain_atr.band)} by 08:30 NY in 2024–26</span></div>` : ""}
    ${p.plan ? `<div class="lv-plan mut">Exit: ${E(p.plan)}${p.target != null ? `, target ${E(p.target_how || "")}` : ""}. Closes by <b class="num">${E(p.deadline)}</b> NY (${E(p.deadline_why)}).</div>` : ""}
    ${p.pending_close ? `<div class="lv-msg down">Close pending at OANDA (${E(p.pending_close)}), retrying every bar</div>` : ""}
    <div class="lv-acts pd-acts">
      <button class="lv-btn" data-act="chart">Chart</button>
      <button class="lv-btn" data-act="breakeven" ${beDone ? "disabled" : ""} title="Moves the stop to ${E(f(p.be))}">Lock +0.1R</button>
      <button class="lv-btn ${k("partial0.5") ? "arm" : ""}" data-act="partial" data-frac="0.5">${k("partial0.5") ? "Tap again" : "Close half"}</button>
      <button class="lv-btn ${k("close") ? "arm" : "danger"}" data-act="close">${k("close") ? "Tap again" : "Close"}</button></div>
    ${[0.5, 0.25].filter(x => k("partial" + x)).map(x => `<div class="lv-preview">${preview(p, x)}</div>`).join("")}
    <details data-id="${E(p.id)}"><summary>Bank a quarter, move the stop, add a note</summary>
      <div class="lv-acts" style="margin-top:8px"><button class="lv-btn ${k("partial0.25") ? "arm" : ""}" data-act="partial" data-frac="0.25">${k("partial0.25") ? "Tap again to bank 25%" : "Bank 25%"}</button></div>
      <div class="lv-inline"><input data-keep="stop:${E(p.id)}" inputmode="decimal" placeholder="New stop (only toward profit)" aria-label="New stop price"><button class="lv-btn" data-act="stop">Move stop</button></div>
      <div class="lv-inline"><input data-keep="note:${E(p.id)}" placeholder="Note for the journal" aria-label="Trade note" value="${E(p.note || "")}"><button class="lv-btn" data-act="note">Save note</button></div></details>
    <div class="lv-msg" data-msg></div></div>`;
}
function checklist(d){
  const out = [];
  const row = (st, txt) => out.push(`<div class="${st}"><i>${st === "y" ? "✓" : st === "n" ? "✕" : "!"}</i><span>${txt}</span></div>`);
  if(d.hold) row("n", "Live account is on hold");
  row(d.trading_enabled ? "y" : "n", d.trading_enabled ? "Entries are on" : "Entries are off");
  const used = d.account.loss_cap ? d.account.loss_used / d.account.loss_cap : 0;
  row(used < .5 ? "y" : used < 1 ? "w" : "n", `Daily loss used ${(used * 100).toFixed(0)}% of the limit`);
  row(d.positions.length < d.account.max_open ? "y" : "n", `${d.positions.length} of ${d.account.max_open} positions open`);
  if(d.news_block) row("n", `News blackout: ${E(d.news_block.title)} (${E(d.news_block.phase)})`);
  else { const n = (d.news || [])[0];
    row(n && n.in_minutes < 60 ? "w" : "y", n ? `Next news: ${E(n.event)} in ${n.in_minutes >= 60 ? Math.floor(n.in_minutes / 60) + " h " : ""}${n.in_minutes % 60} min (${E(n.tier)})` : "No US news in the next 8 hours"); }
  for(const m of d.markets.filter(m => m.trade && !HIDE.has(m.symbol))){
    const b = m.bias || {};
    row(b.label && b.label !== "NEUTRAL" ? "y" : "w", `${E(symName(m.symbol))} bias ${E(b.label || "—")}`);
  }
  return `<div class="lv-check">${out.join("")}</div>`;
}
const MSGS = {};                              /* the server's answer to a tap, kept through the next refresh */
function wireHold(){
  $("#opsSheet").querySelectorAll("[data-hold]").forEach(b => b.onclick = async () => {
    const on = b.dataset.hold === "on", m = $("#ctlMsg");
    try{ await J("api/live/hold", {on, code: on ? "" : ($("#holdCode") || {}).value || ""}); if(document.activeElement) document.activeElement.blur(); PRESS = 0; $("#opsSheet").close();
      if(page === "desk") await loadDesk(); else await pollStrip(); toast(on ? "Live account on hold" : "Hold released, the live account can trade"); }
    catch(e){ m.textContent = e.message; m.className = "lv-msg down"; }
  });
}
function wireCards(){
  const el = $("#dk-pos"), redraw = () => { PRESS = 0; if(page === "desk") renderDesk(); };
  el.querySelectorAll(".lv-pos").forEach(card => {
    const id = card.dataset.id, m = card.querySelector("[data-msg]");
    const put = () => { const x = MSGS[id]; if(x && m){ m.textContent = x.t; m.className = "lv-msg " + (x.ok ? "up" : "down"); } };
    const say = (t, ok) => { MSGS[id] = {t, ok}; setTimeout(() => { if(MSGS[id] && MSGS[id].t === t) delete MSGS[id]; }, 8000); put(); };
    put();
    card.querySelectorAll("[data-act]").forEach(b => b.onclick = async () => {
      const act = b.dataset.act, key = id + ":" + act;
      if(act === "chart") return openLiveChart(id);
      if(act === "close" && !armed[key]){ armed[key] = true; redraw(); setTimeout(() => { delete armed[key]; redraw(); }, 4000); return; }
      const pkey = id + ":partial" + b.dataset.frac;
      if(act === "partial" && !armed[pkey]){ armed[pkey] = true; redraw(); setTimeout(() => { delete armed[pkey]; redraw(); }, 8000); return; }
      delete armed[pkey];
      delete armed[key];
      b.disabled = true;
      try{
        if(act === "note"){
          await J("api/trades/" + encodeURIComponent(id) + "/note", {note: card.querySelector('[data-keep^="note:"]').value});
          say("Note saved", true); b.disabled = false; return;
        }
        const body = {action: act, id};
        if(act === "stop"){ const v = parseFloat(card.querySelector('[data-keep^="stop:"]').value); if(!isFinite(v)){ say("Type a stop price first", false); b.disabled = false; return; } body.price = v; }
        if(act === "partial") body.frac = parseFloat(b.dataset.frac);
        const r = await J("api/live/manual", body);
        say(r.msg || (r.ok ? "Done" : "Not done"), r.ok);
        if(r.ok && act === "stop") card.querySelector('[data-keep^="stop:"]').value = "";
      }catch(e){ say(e.message, false); }
      b.disabled = false;
      setTimeout(loadDesk, 600);
    });
  });
}

/* ── full candle chart for any trade (open or closed): entry, the stop as it moved, target, range, exit ── */
let lvChart = null;
async function drawLiveChart(box, id, tf){
  box.innerHTML = `<div class="lv-chartbar"><div class="lv-seg" data-tfs></div><span class="mut" data-src style="font-size:12px"></span></div><div class="lv-tchart"><div class="mut" style="padding:18px">Loading candles…</div></div>
    <div class="lv-legend"><span><i style="background:var(--accent)"></i>Entry</span><span><i style="background:var(--down)"></i>Stop, as it moved</span><span><i style="background:var(--up)"></i>Target</span><span><i style="background:var(--warn)"></i>Range</span></div>`;
  let c; try{ c = await J(`api/live/chart/${encodeURIComponent(id)}${tf ? "?tf=" + tf : ""}`); }
  catch(e){ box.querySelector(".lv-tchart").innerHTML = `<div class="mut" style="padding:18px">Chart unavailable: ${E(e.message)}</div>`; return; }
  box.querySelector("[data-tfs]").innerHTML = c.tfs.map(m => `<button class="${m === c.tf ? "on" : ""}" data-tf="${m}">${m === 60 ? "1h" : m + "m"}</button>`).join("");
  box.querySelector("[data-src]").textContent = `Candles: ${c.source} · NY time`;
  box.querySelectorAll("[data-tf]").forEach(b => b.onclick = () => drawLiveChart(box, id, +b.dataset.tf));
  const el = box.querySelector(".lv-tchart");
  if(!c.bars.length){ el.innerHTML = `<div class="mut" style="padding:18px">No candles for this period (${E(c.source)}).</div>`; return; }
  const LW = await ensureLW(); el.innerHTML = "";
  if(lvChart){ try{ lvChart.remove(); }catch(e){} }
  const ch = lvChart = LW.createChart(el, {autoSize:true,
    layout:{background:{type:"solid", color:cssv("--card")}, textColor:cssv("--text-2"), fontFamily:getComputedStyle(document.body).fontFamily, attributionLogo:false},
    grid:{vertLines:{color:cssv("--line")}, horzLines:{color:cssv("--line")}}, rightPriceScale:{borderColor:cssv("--line")},
    timeScale:{borderColor:cssv("--line"), timeVisible:true, secondsVisible:false, tickMarkFormatter:t => nyHM(t * 1000)},
    localization:{timeFormatter:nyFull}, crosshair:{mode:0}});
  const t = c.trade, up = cssv("--up"), dn = cssv("--down"), Lg = String(t.side).toUpperCase().startsWith("L");
  const levels = [t.entry, c.target, ...(c.zone ? [c.zone.high, c.zone.low] : []), ...c.stops.map(s => s[1])].filter(v => v != null && isFinite(v));
  const k = ch.addSeries(LW.CandlestickSeries, {upColor:up, downColor:dn, borderVisible:false, wickUpColor:up, wickDownColor:dn, priceLineVisible:false,
    autoscaleInfoProvider:orig => { const r = orig(); if(!r || !levels.length) return r;
      r.priceRange.minValue = Math.min(r.priceRange.minValue, ...levels); r.priceRange.maxValue = Math.max(r.priceRange.maxValue, ...levels); return r; }});
  k.setData(c.bars.map(b => ({time:b[0], open:b[1], high:b[2], low:b[3], close:b[4]})));
  if(t.entry != null) k.createPriceLine({price:t.entry, color:cssv("--accent"), lineWidth:1, lineStyle:0, axisLabelVisible:true, title:"entry"});
  if(c.target != null) k.createPriceLine({price:c.target, color:up, lineWidth:1, lineStyle:2, axisLabelVisible:true, title:"target"});
  if(c.zone) for(const v of [c.zone.high, c.zone.low]) k.createPriceLine({price:v, color:cssv("--warn"), lineWidth:1, lineStyle:1, axisLabelVisible:false, title:""});
  if(c.stops.length){
    const first = c.bars[0][0], last = c.bars[c.bars.length - 1][0], pts = []; let prev = null;
    for(const [ts, v] of c.stops){ const tt = Math.max(first, Math.min(last, ts)); if(prev && tt <= prev.time) continue; pts.push(prev = {time:tt, value:v}); }
    ch.addSeries(LW.LineSeries, {color:dn, lineWidth:2, lineType:1, priceLineVisible:false, lastValueVisible:true, crosshairMarkerVisible:false, title:"stop"}).setData(pts);
  }
  const snap = ts => c.bars.reduce((a, b) => b[0] <= ts ? b[0] : a, c.bars[0][0]);
  LW.createSeriesMarkers(k, c.marks.filter(m => m.t >= c.bars[0][0]).map(m =>
    m.kind === "entry" ? {time:snap(m.t), position:Lg ? "belowBar" : "aboveBar", color:cssv("--accent"), shape:Lg ? "arrowUp" : "arrowDown", text:"In"}
    : m.kind === "exit" ? {time:snap(m.t), position:Lg ? "aboveBar" : "belowBar", color:(m.r ?? 0) >= 0 ? up : dn, shape:"circle", text:"Out " + (m.r != null ? R(m.r) : "")}
    : {time:snap(m.t), position:"aboveBar", color:cssv("--warn"), shape:"square", text:"Part"}).sort((a, b) => a.time - b.time));
  ch.timeScale().fitContent();
}
function openLiveChart(id){
  const p = (DESK && DESK.positions || []).find(x => x.id === id) || {};
  $("#drawer").innerHTML = `<div class="dh"><button class="btn" id="dclose" aria-label="Back">‹ Back</button>${p.side ? `<span class="side ${p.side[0]}">${p.side}</span>` : ""}<h2 style="margin:0">${E(symName(p.symbol || ""))}</h2>
    <span class="mut" style="font-size:13px">${E(stratLabel(p.strategy))}</span><span class="sp" style="flex:1"></span><b class="num ${cls(p.unrealized)}">${smoney(p.unrealized, 2)}</b></div>${p.id && window.VT ? VT.facts(p) : ""}<div id="lvChartBox"></div>`;
  const d = $("#drawer"); d.scrollTop = 0;
  if(!d.classList.contains("on")){ d.classList.add("on"); $("#scrim").classList.add("on"); document.body.classList.add("noscroll"); try{ history.pushState({drawer:1}, ""); }catch(e){} }
  $("#dclose").onclick = closeDrawer;
  drawLiveChart($("#lvChartBox"), id);
}
/* every trade opened anywhere in the dashboard gets the full chart under its header */
const _openTrade = openTrade;
openTrade = function(t){
  _openTrade(t);
  const hero = $("#drawer .hero");
  if(hero && t && t.id){ hero.insertAdjacentHTML("beforebegin", `<div id="lvChartBox" style="margin-bottom:14px"></div>`); drawLiveChart($("#lvChartBox"), t.id);
    const rp = $("#drawer #replay"); if(rp) rp.remove(); }     /* one chart: the live one (the practice replay chart was a second) */
};

/* ════════════════ RISK ════════════════ */
async function loadRisk(){
  try{ RISK = await J("api/live/risk"); RISK._t = Date.now(); }catch(e){ $("#lv-risk").innerHTML = `<div class="lv-card">${E(e.message)}</div>`; return; }
  const r = RISK, books = r.items.filter(i => i.book), lim = r.items.filter(i => !i.book);
  const open = new Set([...$("#lv-risk").querySelectorAll("details.lv-rk[open]")].map(x => x.dataset.key));   // stays open after a save
  const card = i => {
    const step = i.ceiling <= 0.05 ? 0.0025 : 0.005, usd = i.book ? i.risk_usd : i.usd;
    const fixed = i.lots > 0;
    const sub = fixed ? `Fixed <b>${fmt(i.lots, 2)} lot</b> ${i.key === "playbook" ? "per gold trade; NDQ trades use the % below" : "per trade; the % below is not used"}. Only the ${(i.ceiling * 100).toFixed(0)}% risk ceiling and the account's total margin limit can cut it.`
      : i.book ? `A full stop-out costs <b>${money(usd, 2)}</b> now${i.capital_frac < 1 ? `, sized on ${Math.round(i.capital_frac * 100)}% of the account` : ""}` : usd != null ? `${money(usd, 2)} at today's balance` : "";
    const nx = i.next;
    const lotRow = i.lots == null ? "" : `<div class="lv-lots" data-lots>
        ${nx && nx.cut ? `<div class="lk-cut">${nx.lots > 0 ? `Right now this would trade <b>${fmt(nx.lots, 2)} lot</b>, not ${fmt(nx.want, 2)}` : `Right now this can't trade at all`}: ${E(cutWhy(nx.how))}.</div>` : nx ? `<div class="lk-ok">Right now this would trade the full <b>${fmt(nx.lots, 2)} lot</b>.</div>` : ""}
        <span class="lv-inline" style="margin:0"><span class="mut" style="font-size:12.5px">${i.key === "playbook" ? "Gold lot size" : "Lot size"}</span>
        <input class="num" data-lot inputmode="decimal" value="${fixed ? i.lots : ""}" placeholder="by risk" aria-label="${E(i.label)} fixed lot size" style="width:84px;text-align:right">
        <button class="lv-btn" data-lotsave>Set lots</button>${fixed ? `<button class="lv-btn" data-lotclear>Size by risk %</button>` : ""}</span>
        <span class="mut" style="font-size:12px">Max ${fmt(i.lots_ceiling, 2)} lot, set on the server</span>
        <div class="lv-inline" data-lotcoderow hidden><input data-lotcode inputmode="numeric" autocomplete="one-time-code" placeholder="Authenticator code to raise"><button class="lv-btn pri" data-lotconfirm>Confirm</button></div>
        <div class="lv-msg" data-lm></div></div>`;
    const fill = Math.min(100, 100 * i.value / i.ceiling);
    const short = nx && nx.cut ? `<small class="down">${nx.lots > 0 ? `Would trade ${fmt(nx.lots, 2)} lot now` : "Can't trade right now"}</small>`
      : `<small class="mut">${fixed ? (i.key === "playbook" ? `Gold fixed at ${fmt(i.lots, 2)} lot` : "Fixed lot") : usd != null ? `${money(usd, 2)} at a full stop` : ""}</small>`;
    return `<details class="lv-rk${fixed ? " fixed" : ""}" data-key="${E(i.key)}"${open.has(i.key) ? " open" : ""}><summary class="rk-top"><span><b>${E(i.label)}</b>${short}</span>
      <span class="rk-v num" data-show>${fixed && i.key !== "playbook" ? lotTxt(i.lots) : (i.value * 100).toFixed(2) + "%"}</span></summary>
      ${lotRow}<p class="mut" style="font-size:12.5px;margin:10px 0 4px">${sub}</p>
      <input type="range" min="${step}" max="${i.ceiling}" step="${step}" value="${Math.min(i.value, i.ceiling)}" aria-label="${E(i.label)}" style="--f:${fill}%">
      <div class="rk-ft"><span class="mut">Ceiling ${(i.ceiling * 100).toFixed(0)}%, set on the server</span>
        <span class="lv-inline" style="margin:0"><input class="num" data-pct inputmode="decimal" value="${(i.value * 100).toFixed(2)}" aria-label="${E(i.label)} in percent" style="width:90px;text-align:right"><button class="lv-btn pri" data-save>Save</button></span></div>
      <div class="lv-inline" data-coderow hidden><input data-code inputmode="numeric" autocomplete="one-time-code" placeholder="Authenticator code to raise"><button class="lv-btn pri" data-confirm>Confirm</button></div>
      <div class="lv-msg" data-m></div></details>`;
  };
  const chips = (r.strategies || []).map(s => `<span class="lv-chip ${s.cells.length ? "on" : "off"}" title="${E(s.cells.join(", ") || "no cell in the live playbook: it won't trade")}">${E(symName(s.symbol))} ${E(s.setup)}${s.tf !== "any" ? " " + E(s.tf.replace("min", "m")) : ""}${s.cells.length ? "" : " · not trading"}</span>`).join("");
  let D = null; try{ D = await J("api/live/desk"); }catch(e){}
  $("#lv-risk").innerHTML = `<div class="lv-card s7"><h3>Lot size and risk per trade <span class="sp"></span><span class="mut num" style="font-weight:500;font-size:12px">balance ${money(r.equity, 2)}</span></h3>
      <p class="mut" style="font-size:12.5px;margin:-4px 0 4px">Applies to the next trade. Raising needs your authenticator code; lowering doesn't.</p>${books.map(card).join("")}</div>
    <div class="s5 lv-stack"><div class="lv-card"><h3>Account limits</h3>${lim.map(card).join("")}</div>
      <div class="lv-card"><h3>Playbook strategies on this account</h3><div class="lv-tags">${chips || `<span class="mut">No list: every playbook cell trades.</span>`}</div>
        <div class="mut" style="font-size:12px;margin-top:10px">Rule books: ${(r.rules || []).map(b => `${E(b.label)} <b class="${b.on ? "up" : "down"}">${b.on ? "on" : "off"}</b>`).join(" · ")}</div></div>
      <div class="lv-card"><h3>Recent changes</h3><div class="lv-list">${(r.history || []).slice().reverse().slice(0, 10).map(h => `<div class="lv-row"><span class="num mut">${new Date(h.ts * 1000).toLocaleDateString([], {month:"short", day:"numeric"})}</span>
        <span class="grow">${E((r.items.find(i => i.key === h.key) || {}).label || h.key)}: ${h.kind === "lots" ? `lots ${h.old ? fmt(h.old, 2) : "by risk"} → <b>${h.new ? fmt(h.new, 2) : "by risk"}</b>` : `${(h.old * 100).toFixed(2)}% → <b>${(h.new * 100).toFixed(2)}%</b>`}</span><span class="mut">${E(h.by)}</span></div>`).join("") || `<div class="mut">No changes yet.</div>`}</div></div></div>` + simCards(D);
  wireSim(D);
  $("#lv-risk").querySelectorAll(".lv-rk").forEach(el => {
    const rg = el.querySelector("input[type=range]"), box = el.querySelector("[data-pct]"), show = el.querySelector("[data-show]"), m = el.querySelector("[data-m]");
    const cur = r.items.find(i => i.key === el.dataset.key);
    const sync = v => { show.textContent = (v * 100).toFixed(2) + "%"; rg.style.setProperty("--f", Math.min(100, 100 * v / cur.ceiling) + "%"); };
    rg.oninput = () => { box.value = (rg.value * 100).toFixed(2); sync(+rg.value); };
    box.oninput = () => { const v = parseFloat(box.value) / 100; if(isFinite(v)){ rg.value = v; sync(v); } };
    const send = async code => {
      const v = parseFloat(box.value) / 100;
      try{ await J("api/live/risk", {key: cur.key, value: v, code}); m.textContent = `Saved: ${(v * 100).toFixed(2)}%. Applies to the next trade.`; m.className = "lv-msg up"; setTimeout(loadRisk, 900); }
      catch(e){ m.textContent = e.message; m.className = "lv-msg down"; }
    };
    el.querySelector("[data-save]").onclick = () => {
      const v = parseFloat(box.value) / 100;
      if(!isFinite(v) || v <= 0){ m.textContent = "Enter a percentage above 0."; m.className = "lv-msg down"; return; }
      if(v > cur.ceiling + 1e-9){ m.textContent = `The ceiling is ${(cur.ceiling * 100).toFixed(0)}%.`; m.className = "lv-msg down"; return; }
      if(v > cur.value + 1e-12){ el.querySelector("[data-coderow]").hidden = false; el.querySelector("[data-code]").focus(); return; }
      send("");
    };
    el.querySelector("[data-confirm]").onclick = () => send(el.querySelector("[data-code]").value);
    const lr = el.querySelector("[data-lots]");
    if(lr){
      const lm = lr.querySelector("[data-lm]"), say = (t, ok) => { lm.textContent = t; lm.className = "lv-msg " + (ok ? "up" : "down"); };
      const sendLots = async (v, code) => {
        try{ await J("api/live/risk", {key: cur.key, lots: v, code}); say(v > 0 ? `Saved: ${fmt(v, 2)} lot per trade. Applies to the next trade.` : "Saved: sized by risk % again.", true); setTimeout(loadRisk, 900); }
        catch(e){ say(e.message, false); }
      };
      const ask = v => {
        if(!isFinite(v) || v < 0){ say("Enter a lot size, e.g. 0.03 (0 = size by risk).", false); return; }
        if(v > cur.lots_ceiling + 1e-9){ say(`The maximum is ${fmt(cur.lots_ceiling, 2)} lot.`, false); return; }
        if(v > 0 && (!cur.lots || v > cur.lots + 1e-12)){ lr.querySelector("[data-lotcoderow]").hidden = false; lr.querySelector("[data-lotcode]").focus(); lr._v = v; return; }
        sendLots(v, "");
      };
      lr.querySelector("[data-lotsave]").onclick = () => { const t = lr.querySelector("[data-lot]").value.trim(); ask(t === "" ? 0 : parseFloat(t)); };
      const cl = lr.querySelector("[data-lotclear]"); if(cl) cl.onclick = () => sendLots(0, "");
      lr.querySelector("[data-lotconfirm]").onclick = () => sendLots(lr._v, lr.querySelector("[data-lotcode]").value);
    }
  });
}

/* ── risk simulator (Dec 16 2026, ChatGPT desk proposal): preview only — trims nothing, sends nothing ── */
const SIM = {sel: "all", pct: 25, reserve: 0};
function simCalc(D){
  const a = D.account, cap = a.loss_cap || 0, pos = D.positions.filter(p => !HIDE.has(p.symbol));
  const ts = p => p.to_stop_usd != null ? p.to_stop_usd : (p.risk_usd || 0);
  const total = pos.reduce((s, p) => s + ts(p), 0);
  const cut = pos.filter(p => SIM.sel === "all" || p.id === SIM.sel).reduce((s, p) => s + ts(p), 0) * SIM.pct / 100;
  const now = cap + (a.day_pnl || 0) - total - SIM.reserve, next = now + cut;
  return {cap, pos, ts, total, cut, now, next, atStops: (a.day_pnl || 0) - (total - cut) - SIM.reserve};
}
function simCards(D){
  if(!D || !D.account || !D.account.loss_cap) return "";
  const c = simCalc(D);
  const chip = (v, t) => `<button class="lv-seg ${SIM.sel === v ? "on" : ""}" data-sel="${E(v)}">${E(t)}</button>`;
  return `<div class="lv-card s7 lv-sim" id="simCard"><h3>Position size preview <span class="sp"></span><button class="lv-link" data-simreset>Reset</button></h3>
      <p class="mut" style="font-size:13px;margin:-2px 0 12px">See how trimming an open position changes the room left if every stop fills. A preview only — nothing is sent.</p>
      ${c.pos.length ? `<div class="lv-segs">${chip("all", "All positions")}${c.pos.map(p => chip(p.id, symName(p.symbol) + " " + p.side.toLowerCase() + " · " + stratLabel(p.strategy))).join("")}</div>
      <div class="sim-row"><span>Size reduction</span><b class="sim-big num" data-pctshow>${SIM.pct}%</b></div>
      <input type="range" min="0" max="100" step="5" value="${SIM.pct}" data-simpct aria-label="Size reduction" style="--f:${SIM.pct}%">
      <div class="sim-ticks mut num"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div>
      <div class="sim-row"><span>Cost reserve</span><span class="lv-segs" style="margin:0">${[0, 25, 50, 100].map(v => `<button class="lv-seg ${SIM.reserve === v ? "on" : ""}" data-res="${v}">$${v}</button>`).join("")}</span></div>
      <div class="sim-stats"><div><span>Current room</span><b class="num">${smoney(c.now, 2).replace(/^\+/, "")}</b></div><div><span>New room</span><b class="num acc">${smoney(c.next, 2).replace(/^\+/, "")}</b></div><div><span>Net change</span><b class="num ${c.cut > 0 ? "up" : ""}">${smoney(c.cut, 2)}</b></div></div>`
      : `<div class="lv-empty">No open trades — the room before the daily limit is the whole ${money(c.cap, 0)}.</div>`}</div>
    <div class="lv-card s5" id="simGauge"><h3>Projected risk <span class="sp"></span><span class="lv-chip" style="font-size:11px">Preview</span></h3>
      ${window.voltGauge ? voltGauge(Math.max(0, -c.atStops) / c.cap, {label:"Limit used at stops"}) : ""}
      <div class="vrows"><div><span>Daily loss limit</span><b>${money(c.cap, 2)}</b></div><div><span>Day P&amp;L at stops</span><b class="${cls(c.atStops)}">${smoney(c.atStops, 2)}</b></div>
      <div class="tot"><span>Room at stops</span><b class="${c.next < 0 ? "down" : "acc"}">${smoney(c.next, 2)}</b></div></div>
      <p class="mut" style="font-size:12px;margin:10px 0 0">Gaps and slippage can make a stop lose more than this.</p></div>
    ${c.pos.length ? `<div class="lv-card s12"><h3>Exposure by position</h3><div class="lv-expo">${c.pos.map(p => { const v = c.ts(p), cut = (SIM.sel === "all" || p.id === SIM.sel) ? v * SIM.pct / 100 : 0, mx = Math.max(1, ...c.pos.map(c.ts));
        return `<div class="ex">${avatar(p.symbol)}<span><b>${E(symName(p.symbol))}</b><small class="mut">${p.side === "LONG" ? "Long" : "Short"} · ${E(stratLabel(p.strategy))}</small></span>
          <span class="num"><small class="mut">To stop now</small>${money(v, 2)}</span><span class="num"><small class="mut">Preview</small><b>${money(v - cut, 2)}</b></span>
          <span class="bar"><i style="width:${((v - cut) / mx * 100).toFixed(1)}%"></i></span></div>`; }).join("")}</div></div>` : ""}`;
}
function wireSim(D){
  const root = $("#lv-risk"); if(!D || !root.querySelector("#simCard")) return;
  const redo = () => { const keep = document.activeElement && document.activeElement.dataset && "simpct" in document.activeElement.dataset;
    const html = simCards(D), tmp = document.createElement("div"); tmp.innerHTML = html;
    ["#simCard", "#simGauge"].forEach(id => { const o = root.querySelector(id), n = tmp.querySelector(id); if(o && n) o.replaceWith(n); });
    const ex = root.querySelector(".lv-expo"), nx = tmp.querySelector(".lv-expo"); if(ex && nx) ex.replaceWith(nx);
    wireSim(D); if(keep){ const r = root.querySelector("[data-simpct]"); r && r.focus(); } };
  root.querySelectorAll("[data-sel]").forEach(b => b.onclick = () => { SIM.sel = b.dataset.sel; redo(); });
  root.querySelectorAll("[data-res]").forEach(b => b.onclick = () => { SIM.reserve = +b.dataset.res; redo(); });
  const r = root.querySelector("[data-simpct]"); if(r) r.oninput = () => { SIM.pct = +r.value; redo(); };
  const rs = root.querySelector("[data-simreset]"); if(rs) rs.onclick = () => { SIM.sel = "all"; SIM.pct = 25; SIM.reserve = 0; redo(); };
}

/* ════════════════ JOURNAL & REVIEW ════════════════ */
let JR = null, jDays = 30, jOpen = null;
async function loadJournal(){
  try{ JR = await J("api/live/review?days=" + jDays); }catch(e){ $("#lv-journal").innerHTML = `<div class="lv-card">${E(e.message)}</div>`; return; }
  renderJournal();
}
function table(obj, label, sortByR){
  const rows = Object.entries(obj).sort((a, b) => sortByR ? a[1].r - b[1].r : 0);
  if(!rows.length) return `<div class="mut" style="font-size:13px">Nothing yet.</div>`;
  return `<table class="lv-tbl"><thead><tr><th>${label}</th><th>Trades</th><th>Win</th><th>Total R</th><th>Avg</th></tr></thead><tbody>${
    rows.map(([k, v]) => `<tr><td>${E(k)}</td><td class="num">${v.n}</td><td class="num">${Math.round(v.wins / v.n * 100)}%</td><td class="num ${cls(v.r)}">${R(v.r)}</td><td class="num ${cls(v.r)}">${R(v.r / v.n)}</td></tr>`).join("")}</tbody></table>`;
}
function renderJournal(){
  const d = JR, el = $("#lv-journal");
  const seg = `<div class="lv-seg">${[7, 30, 90].map(n => `<button data-days="${n}" class="${n === jDays ? "on" : ""}">${n} days</button>`).join("")}</div>`;
  const hours = Object.entries(d.by_hour).sort((a, b) => +a[0] - +b[0]);
  const worst = Object.entries(d.by_tag).filter(([, v]) => v.r < 0).sort((a, b) => a[1].r - b[1].r)[0];
  const insight = worst ? `Trades tagged <b>${E(worst[0])}</b> cost ${R(worst[1].r)} over ${worst[1].n} trades.` :
    d.reviewed ? "No losing habit stands out yet." : "Tag a few trades to see which habits make and cost money.";
  el.innerHTML = `<div class="lv-card"><h3>Review ${seg}</h3>
      <p style="font-size:13.5px;margin:12px 0 0"><b class="num">${d.reviewed} of ${d.n}</b> trades reviewed. ${insight}</p></div>
    <div class="lv-card s6"><h3>By habit (your tags)</h3>${table(d.by_tag, "Tag", true)}</div>
    <div class="lv-card s6"><h3>By setup</h3>${table(d.by_setup, "Setup", true)}</div>
    <div class="lv-card"><h3>By hour (NY)</h3>${hours.length ? `<table class="lv-tbl"><thead><tr><th>Hour</th><th>Trades</th><th>Total R</th></tr></thead><tbody>${hours.map(([h, v]) => `<tr><td>${String(h).padStart(2, "0")}:00</td><td class="num">${v.n}</td><td class="num ${cls(v.r)}">${R(v.r)}</td></tr>`).join("")}</tbody></table>` : `<div class="mut">Nothing yet.</div>`}</div>
    <div class="lv-card"><h3>Trades <span class="sp"></span><span class="mut" style="font-weight:500;font-size:12px">tap one to review it</span></h3><div class="lv-list">${
      d.trades.map(t => `<div class="lv-row" data-tid="${E(t.id)}" style="cursor:pointer"><span class="num mut">${E(md(t.closed))} ${E(hm(t.closed))}</span>
        <b>${E(t.symbol)}</b><span class="side ${String(t.side)[0]}">${E(t.side)}</span><span class="grow mut">${t.tags.length ? E(t.tags.join(", ")) : (t.note ? E(t.note) : "not reviewed")}</span>
        <b class="num ${cls(t.r)}">${R(t.r)}</b></div>${jOpen === t.id ? editor(t) : ""}`).join("") || `<div class="mut">No closed trades in this period.</div>`}</div></div>`;
  el.querySelectorAll("[data-days]").forEach(b => b.onclick = () => { jDays = +b.dataset.days; loadJournal(); });
  el.querySelectorAll("[data-tid]").forEach(r => r.onclick = () => { jOpen = jOpen === r.dataset.tid ? null : r.dataset.tid; renderJournal(); });
  wireEditor();
}
function editor(t){
  return `<div class="lv-card" data-ed="${E(t.id)}" style="margin:6px 0 10px;background:var(--card-2)">
    <div class="mut" style="font-size:12px;margin-bottom:8px">${E(t.strategy)} · exit ${E(t.exit || "")} · ${smoney(t.pnl, 0)}</div>
    <div class="lv-tags">${JR.tags.map(g => `<button type="button" data-tag="${E(g)}" aria-pressed="${t.tags.includes(g)}">${E(g)}</button>`).join("")}</div>
    <div class="lv-stars" style="margin-top:8px" aria-label="Grade">${[1,2,3,4,5].map(n => `<button type="button" data-g="${n}" class="${(t.grade||0) >= n ? "on" : ""}" aria-label="${n} of 5">★</button>`).join("")}</div>
    <div class="lv-inline"><input data-f="note" placeholder="What happened" value="${E(t.note)}"></div>
    <div class="lv-inline"><input data-f="lesson" placeholder="Lesson for next time" value="${E(t.lesson)}"></div>
    <div class="lv-acts" style="margin-top:8px"><button class="lv-btn pri" data-save>Save review</button><button class="lv-btn" data-chart>Open chart</button></div>
    <div class="lv-msg" data-m></div></div>`;
}
function wireEditor(){
  const ed = $("#lv-journal [data-ed]"); if(!ed) return;
  const t = JR.trades.find(x => x.id === ed.dataset.ed);
  let grade = t.grade || null;
  ed.onclick = e => e.stopPropagation();
  ed.querySelectorAll("[data-tag]").forEach(b => b.onclick = () => b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true"));
  ed.querySelectorAll("[data-g]").forEach(b => b.onclick = () => { grade = +b.dataset.g; ed.querySelectorAll("[data-g]").forEach(x => x.classList.toggle("on", +x.dataset.g <= grade)); });
  ed.querySelector("[data-save]").onclick = async () => {
    const body = {tags: [...ed.querySelectorAll('[data-tag][aria-pressed="true"]')].map(b => b.dataset.tag), grade,
      note: ed.querySelector('[data-f="note"]').value, lesson: ed.querySelector('[data-f="lesson"]').value};
    try{ await J("api/live/review/" + encodeURIComponent(t.id), body); Object.assign(t, body); ed.querySelector("[data-m]").textContent = "Saved"; ed.querySelector("[data-m]").className = "lv-msg up"; }
    catch(e){ ed.querySelector("[data-m]").textContent = e.message; ed.querySelector("[data-m]").className = "lv-msg down"; }
  };
  ed.querySelector("[data-chart]").onclick = async () => {
    try{ const rows = await J("api/trades?limit=1000"); const full = rows.find(x => x.id === t.id); if(full) openTrade(full); }catch(e){}
  };
}

/* ════════════════ COMPARE (live) ════════════════ */
let LC = null, lcRange = "month";
async function loadCompare(){
  try{ LC = await J("api/live/compare?range=" + lcRange); }catch(e){ $("#lv-lcompare").innerHTML = `<div class="lv-card">${E(e.message)}</div>`; return; }
  const el = $("#lv-lcompare"), d = LC;
  const name = b => b.book === "live" ? "Live account" : ModeName(b.mode || b.book);
  const seg = `<div class="lv-seg">${[["week","Week"],["month","Month"],["quarter","Quarter"],["all","All"]].map(([k, t]) => `<button data-r="${k}" class="${k === lcRange ? "on" : ""}">${t}</button>`).join("")}</div>`;
  const cards = d.books.map(b => `<div class="lv-book"><div class="nm"><i class="dot" style="background:${bookColor(b.book)}"></i>${E(name(b))}${b.paper ? `<span class="paper">PAPER</span>` : `<span class="real">REAL</span>`}</div>
    <div class="big num ${cls(b.sum_r)}">${R(b.sum_r)}</div>
    <div class="mut num" style="font-size:12px">${b.trades} trades · ${Math.round(b.win_rate * 100)}% win · avg ${R(b.avg_r)}</div>
    <div class="mut num" style="font-size:12px">best day ${R(b.best_day)} · worst ${R(b.worst_day)}</div></div>`).join("");
  el.innerHTML = `<div class="lv-card"><h3>Books ${seg}</h3><div class="lv-books">${cards}</div>
      <div class="mut" style="font-size:12px;margin-top:10px">Paper books trade the same prices with simulated fills (no slippage, no rejections), so the real account usually trails them a little. Under ~20 trades a lead is mostly luck.</div></div>
    <div class="lv-card"><h3>Cumulative R</h3>${curve(d.books, name)}</div>
    ${instrumentTable(d.books.map(b => ({...b, symbols: b.symbols})))}
    ${d.copies ? `<div class="lv-card"><h3>Members' copies</h3><div class="lv-kpis">
      <div class="lv-kpi"><div class="l">Copied</div><div class="v num">${d.copies.copied}</div></div>
      <div class="lv-kpi"><div class="l">Closed, total R</div><div class="v num ${cls(d.copies.sum_r)}">${R(d.copies.sum_r)}</div><div class="s">${d.copies.closed} trades, all members</div></div>
      <div class="lv-kpi"><div class="l">Skipped</div><div class="v num">${d.copies.skipped}</div><div class="s">limits, size, late</div></div>
      <div class="lv-kpi"><div class="l">Failed</div><div class="v num ${d.copies.failed ? "down" : ""}">${d.copies.failed}</div><div class="s">see Members</div></div></div></div>` : ""}`;
  el.querySelectorAll("[data-r]").forEach(b => b.onclick = () => { lcRange = b.dataset.r; loadCompare(); });
}
function curve(books, name){
  const all = books.flatMap(b => b.curve.map(c => c[0])); const days = [...new Set(all)].sort();
  if(days.length < 2) return `<div class="mut" style="font-size:13px">The curve appears after two trading days.</div>`;
  const W = 700, H = 200, P = 28, vals = books.flatMap(b => b.curve.map(c => c[1])).concat([0]);
  const lo = Math.min(...vals), hi = Math.max(...vals), sy = v => H - P - (v - lo) / ((hi - lo) || 1) * (H - 2 * P), sx = i => P + i / (days.length - 1) * (W - 2 * P);
  const lines = books.map(b => { const m = Object.fromEntries(b.curve); let last = 0;
    const pts = days.map((dd, i) => { if(m[dd] != null) last = m[dd]; return `${sx(i).toFixed(1)},${sy(last).toFixed(1)}`; });
    return `<polyline fill="none" stroke="${bookColor(b.book)}" stroke-width="${b.book === "live" ? 3 : 1.8}" ${b.book === "live" ? "" : 'stroke-dasharray="5 4"'} points="${pts.join(" ")}"><title>${E(name(b))}</title></polyline>`; }).join("");
  return `<svg class="lv-curve" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Cumulative R by book">
    <line x1="${P}" x2="${W - P}" y1="${sy(0)}" y2="${sy(0)}" stroke="var(--line-2)"/>${lines}</svg>
    <div class="mut" style="font-size:12px;display:flex;gap:12px;flex-wrap:wrap">${books.map(b => `<span><i class="dot" style="background:${bookColor(b.book)}"></i>${E(name(b))}</span>`).join("")}</div>`;
}

/* ════════════════ MEMBERS ════════════════ */
let MB = null, lastInvite = null;
async function loadMembers(){
  try{ MB = await J("api/live/members"); }catch(e){ $("#lv-members").innerHTML = `<div class="lv-card">${E(e.message)}</div>`; return; }
  let audit = []; try{ audit = (await J("api/live/audit?limit=60")).rows; }catch(e){}
  const el = $("#lv-members"), s = MB.settings;
  const users = MB.users.filter(u => u.role === "member");
  el.innerHTML = `<div class="lv-card"><h3>Copying onto members' accounts</h3>
      <div class="lv-switch"><div style="flex:1"><b>${s.copy_enabled ? "On" : "Off"} for everyone</b><small>Members' trades copy only when this is on, you approved them, and they switched it on themselves. Symbols: ${E((s.copy_symbols || []).join(", "))}. Member risk cap ${(s.max_member_risk_pct * 100).toFixed(2)}% / trade.</small></div>
        <button class="lv-btn ${s.copy_enabled ? "danger" : "pri"}" id="mbSwitch">${s.copy_enabled ? "Switch off" : "Switch on"}</button></div>
      <div class="lv-inline" id="mbCodeRow" hidden><input id="mbCode" inputmode="numeric" autocomplete="one-time-code" placeholder="Authenticator code to confirm"><button class="lv-btn pri" id="mbConfirm">Confirm</button></div>
      <div class="lv-msg" id="mbMsg"></div>
      <p class="mut" style="font-size:12px;margin:8px 0 0">Placing trades on other people's accounts may need registration with your securities regulator. Check before switching this on for anyone but yourself.</p></div>
    <div class="lv-card"><h3>Members <span class="sp"></span><button class="lv-btn" id="mbInvite">New invite</button></h3>
      ${lastInvite ? `<div class="lv-msg up">Invite for ${E(lastInvite.note || "a member")} — valid ${lastInvite.hours} h, shown once:</div><div class="lv-oncecode" id="mbLink">${E(location.origin + location.pathname.replace(/\/$/, "") + "/" + lastInvite.link)}</div><button class="lv-btn" id="mbCopy" style="margin-top:8px">Copy link</button>` : ""}
      <div class="lv-inline" id="mbNoteRow" hidden><input id="mbNote" placeholder="Who is it for? (only you see this)"><button class="lv-btn pri" id="mbMake">Create</button></div>
      <div style="overflow-x:auto;margin-top:10px"><table class="lv-tbl"><thead><tr><th>Member</th><th>Key</th><th>Their switch</th><th>Risk</th><th>Copied R</th><th>Approved</th></tr></thead><tbody>${
        users.map(u => { const m = u.member || {}; return `<tr><td><b>${E(u.name)}</b>${u.disabled ? ` <span class="mut">(disabled)</span>` : ""}${m.last_error ? `<div class="down" style="font-size:11.5px">${E(m.last_error)}</div>` : ""}</td>
          <td>${m.has_key ? `${E(m.environment)} ${E(m.token_mask)}` : `<span class="mut">none</span>`}</td><td>${m.copy_on ? "on" : "off"}</td>
          <td class="num">${((m.risk_pct || 0) * 100).toFixed(2)}%</td><td class="num ${cls(u.copies && u.copies.sum_r)}">${u.copies ? R(u.copies.sum_r) + ` <span class="mut">(${u.copies.trades})</span>` : "—"}</td>
          <td style="white-space:nowrap"><button class="lv-btn" data-appr="${u.id}" data-v="${m.approved ? 0 : 1}">${m.approved ? "Approved" : "Approve"}</button>
              <button class="lv-btn danger" data-dis="${u.id}" data-v="${u.disabled ? 0 : 1}">${u.disabled ? "Enable" : "Disable"}</button></td></tr>`; }).join("") ||
        `<tr><td colspan="6" class="mut">No members yet — create an invite.</td></tr>`}</tbody></table></div></div>
    <div class="lv-card"><h3>Audit log</h3><div class="lv-list">${audit.map(a => `<div class="lv-row"><span class="num mut">${new Date(a.ts * 1000).toLocaleString([], {month:"short", day:"numeric", hour:"2-digit", minute:"2-digit"})}</span><b>${E(a.name || "—")}</b><span class="grow mut">${E(a.action)} ${E(a.detail || "")}</span></div>`).join("")}</div></div>`;
  const msg = (t, ok) => { const m = $("#mbMsg"); m.textContent = t; m.className = "lv-msg " + (ok ? "up" : "down"); };
  $("#mbSwitch").onclick = () => { $("#mbCodeRow").hidden = false; $("#mbCode").focus(); };
  $("#mbConfirm").onclick = async () => {
    try{ await J("api/live/settings", {copy_enabled: !s.copy_enabled, code: $("#mbCode").value}); loadMembers(); }catch(e){ msg(e.message, false); } };
  $("#mbInvite").onclick = () => { $("#mbNoteRow").hidden = false; $("#mbNote").focus(); };
  $("#mbMake").onclick = async () => { try{ lastInvite = await J("api/live/invite", {note: $("#mbNote").value}); lastInvite.note = $("#mbNote").value; loadMembers(); }catch(e){ msg(e.message, false); } };
  if($("#mbCopy")) $("#mbCopy").onclick = () => { try{ navigator.clipboard.writeText($("#mbLink").textContent); $("#mbCopy").textContent = "Copied"; }catch(e){} };
  el.querySelectorAll("[data-appr]").forEach(b => b.onclick = async () => { try{ await J("api/live/members/" + b.dataset.appr, {approved: b.dataset.v === "1"}); }catch(e){ msg(e.message, false); } loadMembers(); });
  el.querySelectorAll("[data-dis]").forEach(b => b.onclick = async () => { try{ await J("api/live/members/" + b.dataset.dis, {disabled: b.dataset.v === "1"}); }catch(e){ msg(e.message, false); } loadMembers(); });
}

/* ════════════════ ACCOUNT SECURITY ════════════════ */
async function loadAccount(){
  let me = null; try{ me = await J("api/live/me"); }catch(e){}
  const el = $("#lv-account");
  el.innerHTML = `<div class="lv-card s6"><h3>Signed in as ${E(me ? me.user : L.user)}</h3><div class="lv-list">${(me ? me.sessions : []).map(s => `<div class="lv-row"><span class="grow">${E((s.ua || "").replace(/\).*$/, ")").slice(0, 60))}</span><span class="mut num">${E(s.ip || "")}</span><span class="mut">${ago(new Date(s.seen * 1000).toISOString())} ago</span></div>`).join("")}</div>
      <a class="lv-btn" href="logout" style="display:inline-flex;margin-top:12px;text-decoration:none">Sign out on this device</a></div>
    <div class="lv-card s6"><h3>Change password</h3>
      <div class="lv-inline"><input id="pwOld" type="password" autocomplete="current-password" placeholder="Current password"></div>
      <div class="lv-inline"><input id="pwNew" type="password" autocomplete="new-password" placeholder="New password (12+ characters)"></div>
      <button class="lv-btn pri" id="pwSave" style="margin-top:8px">Change password</button><div class="lv-msg" id="pwMsg"></div>
      <p class="mut" style="font-size:12px">Lost your phone? On the server: <code>./fx.sh live reset-2fa ${E(L.user || "name")}</code></p></div>`;
  $("#pwSave").onclick = async () => { const m = $("#pwMsg");
    try{ const r = await J("api/live/password", {old: $("#pwOld").value, new: $("#pwNew").value}); m.textContent = r.msg; m.className = "lv-msg up"; setTimeout(() => location.href = "./", 1500); }
    catch(e){ m.textContent = e.message; m.className = "lv-msg down"; } };
}

document.addEventListener("click", e => { if(e.target.closest("#symUnit button") && page === "lcompare") setTimeout(loadCompare, 0); });

/* land on the desk */
const h = location.hash.slice(1);
go(PAGES[h] || titles[h] ? h : "desk");
})();
