# The live site (real money)

The live site is a separate copy of the bot. It trades your live OANDA account and has its own sign-ins, data
folder and address. The practice bot and its dashboard stay exactly as they are.

## What runs where

| | Practice (`~/fx-agents`, branch `main`) | Live (`~/fx-live`, branch `live`) |
|---|---|---|
| Account | OANDA practice | OANDA **live** |
| Real orders | — | **Gold + NDQ** (Dec 14 2026): gold breakout, gold H1 trend, C10 and (Dec 16) Gemini's S1 NDQ noise-band momentum on the whole account; five playbook strategies (NDQ trend_breakout, zone_confluence; gold smc_mss 5m, smc_bos_retest 15m, dtfx_close_fib 3m), bias-aligned, on half the account; all hours except gold smc_mss 5m (Dec 21 2026: the London and New York sessions only, 02:00–15:50 NY). NDQ smc_mss dropped Dec 21 2026 (too few trades). US30/US2000 never traded, not shown |
| Paper books | all of them | Playbook all hours (every cell, for comparison) |
| Playbook (paper book) | re-selected automatically | **frozen**: changes only with `./fx.sh live promote-playbook` |
| Risk | 0.5% per trade, 3 open | set per book on the **Risk** page (start 3% rule books / 1% playbook), inside `live_app.ceilings` (20% / 5%); 5 open, 3 per symbol; −10% day and −35% drawdown halt (both on the Risk page) |
| Sign-in | dashboard token | user name + password + **authenticator code** |
| Backtests, Backtester | yes | removed (their endpoints answer 404) |
| Data | `data/` | `data_live/` (journal, users, members; nothing shared) |
| Secrets | `.env` | `.env.live` (live OANDA key, `LIVE_VAULT_KEY`) |

## The owner page (Dec 14 2026)

The owner sees the full dashboard, the same one as practice, with the live pages added:
- **Live desk:**
  - The cockpit: balance, today's money, and the day gauge. The gauge shows today's P&L, the open risk if every stop
    is hit, and the halt line.
  - Pause, Hold and Flatten open from the status button at the top of every page (Dec 25 2026).
  - Open trades with a price rail (stop, entry, now, target), Chart, Stop to break-even and Close. Partial closes,
    stop moves and notes fold away under each trade.
  - The pre-trade checklist, the books trading the account, what the bot saw, and markets.
- **Risk** (its own tab on phones): each book is one line that opens to edit. Risk per trade for each book and the account limits. Raising needs an authenticator code. Each rule book
  can also trade a fixed **lot size** instead (gold breakout and gold H1 trend start at 0.03 lot = 3 oz, Dec 16 2026);
  a new or larger lot needs the code, a fixed lot is cut only by the book's risk ceiling and the total margin limit (the page shows what it would really
  trade now, and why), playbook gold trades can have a fixed lot too (Dec 21 2026), and
  `live_app.ceilings.lots` (0.10) is the most it can be. "Size by risk %" goes back to the percentage. The ceilings in
  `config.live.yaml` can only be changed on the server. The page also shows which listed playbook strategies have a
  cell (strategies in `playbook.pinned` always do).

- **History** (Dec 25 2026): Calendar, Trades, Review and Live vs paper under one tab.
- **Recap card:** from 17:00 New York until 08:00 (all weekend after a Friday), with one-tap tags that count in Review.
- **Alerts that open the trade:** set `DASHBOARD_URL=https://live.<your-domain>` in `.env.live`. The link carries only
  the trade's id, and you still have to be signed in to see it. With ntfy.sh, that service sees the address.

Every trade opened anywhere in the dashboard gets a full candle chart: entry, the stop as it moved, target, range and
exit. Candles older than the bot's memory come from OANDA's history.

## Hold (the live account starts on hold)

`./fx.sh live setup` creates `data_live/HOLD`. While that file exists, the **live account opens no new trades**:
- the hold survives restarts and new trading days, unlike Pause, which clears the next trading day;
- open trades are still managed and closed as usual;
- paper books keep trading.

To release it, either:
- tap the status button, enter your authenticator code and press **Release**, or
- run `./fx.sh live release` on the server.

To put the hold back, either:
- tap the status button and press **Hold account**, or
- run `./fx.sh live hold`.

## Promoting code to live

The `live` branch only receives what you choose. Nothing reaches it automatically.

- **Promote everything from main:** `git checkout live && git merge --ff-only main && git push`
- **Promote one change:** `git checkout live && git cherry-pick <commit> && git push`
- **Deploy on the server:** `cd ~/fx-live && ./fx.sh live update`

`config.live.yaml` is the place for live-only settings. Change it on the `live` branch.

## First-time setup (server)

```
cd ~ && git clone -b live https://github.com/SamDhingra/FX-agents.git fx-live && cd fx-live
./fx.sh live setup                     # makes .env.live (chmod 600), the vault key, data_live/
nano .env.live                         # your LIVE OANDA token + account id
./fx.sh live promote-playbook          # copies ~/fx-agents/data/playbook.json after showing what changes
./fx.sh live up                        # builds and starts the live container
./fx.sh live add-owner sam             # your password + the authenticator key (shown once)
```

Then, in the Cloudflare Zero Trust dashboard (Networks, Tunnels, your tunnel, Public hostnames), add
`live.<your-domain>` with service `http://fxlive:8088`. Put a Cloudflare Access policy on it, like the practice site.
Members get through Access too, so add their e-mails to it.

**Back up the vault key.** Keep `LIVE_VAULT_KEY` from `.env.live` in your password manager. Without it, the stored
member keys and authenticator secrets can't be read.

## Security

- **Sign-in.** Password (scrypt) plus a 6-digit authenticator code, and each code works only once. Five failures lock
  that name and address for 15 minutes.
- **Sessions.** A random cookie (HttpOnly, Secure, SameSite=Lax, 30 days). Only its hash is stored.
- **Requests that change something** need an `x-fx` header, which cross-site forms can't send, and a same-host Origin.
  Every one is written to the audit log (Members page).
- **Turning member copying on or off** and changing the member risk cap need a fresh authenticator code.
- **Member OANDA keys** are checked once with OANDA, then stored encrypted (Fernet, key in `.env.live` only). Only the
  last 4 characters are ever shown. Keys are never logged, never sent to a page, and never put in a prompt.
- **Members** see only their own account, their own copies, and the bot's trades in R. They never see your balance or
  your controls.
- **The broker route.** Every order, including your one-tap controls, goes through the Risk agent and position manager,
  as before. Stops only move toward profit.

## Members and copying

1. **Invite.** Members, New invite. You get a one-time link, valid 72 h. Send it privately.
2. **Join.** The member opens it, picks a user name and password, and adds the authenticator key.
3. **Connect.** The member adds their OANDA account id and API token in Settings.
4. **Limits.** The member sets their risk per trade (at most your cap, 1% by default), maximum units and daily loss
   limit.
5. **Consent.** The member ticks the risk statement and switches copying on.
6. **You approve** them, and switch copying on for everyone (authenticator code).

**What gets copied:**
- **Entries:** NDQ entries less than 60 s old, sized from the member's own balance.
- **Stop moves:** the member's stop moves to the same price as yours.
- **Partials:** the same share is closed on the member's account.
- **Closes:** when your trade closes, theirs closes.
- **Not copied:** your pyramid adds.

Members are flattened at 15:50 like you. A member's failure (key revoked, size too small, their own loss limit
reached) is recorded on the Members page and never affects your account or another member.

**Regulation.** Placing trades on other people's accounts may need registration with your securities regulator. In
Canada that's your provincial commission, even for friends and family. Check before switching copying on for anyone
but yourself.

## Live pages (owner)

- **Live desk:**
  - account, today's result and the daily-loss bar
  - Pause entries / Resume / Flatten all (tap twice)
  - each open trade: Close (tap twice), Stop to break-even, Bank 50% / 25%, Move stop, Note
  - before-the-next-trade checklist
  - the bot's latest setups and why it took or skipped them
  - markets: NDQ trading, gold and US30 view-only
- **Journal & review:** tag each trade (followed plan, early entry, moved stop, FOMO …), grade it 1–5 and write the
  lesson. Shows results by habit, by setup and by hour.
- **Compare (live):** the live account next to its paper books, with cumulative R, every book × every instrument, and
  members' copies.
- **Members:** invites, approvals, the copy switch, the audit log.
- **Account security:** sessions, password.
- **Everything else** from the practice dashboard (Overview, Results, Trades, Bias, Playbook, Strategies, News, Agents,
  Time machine) works as before, on live data.
