"""US holiday early closes for the instruments the bot trades (Dec 16 2026, after ChatGPT's review found C10 entries on
half days that could not reach 15:45 — the market had stopped at 13:15 and reopened after the holiday).

Times are New York. "index" = the US index CFDs (NDQ, US30, US2000, US500; they follow CME equity futures), "gold" =
XAUUSD (CME metals). A date missing here is a normal session. `None` = no trading that day at all.

Sources (checked Dec 16 2026): CME Group holiday calendar (cmegroup.com/tools-information/holiday-calendar), OANDA's
"Trading hours during the holiday season 2026/2027" notice (24 Dec 2026: US indices to 13:14 ET, gold to 13:44 ET).
Update this table before VALID_UNTIL; after it, `stale()` is true and the session supervisor warns once a day.
"""
from __future__ import annotations

import pandas as pd

VALID_UNTIL = "2027-12-31"
SOURCE = "CME Group holiday calendar + OANDA holiday notice, checked 2026-12-16"
INDEX = ("NDQ", "US30", "US2000", "US500")

_EARLY = {          # date: (index stops, gold stops) | None (closed)
    "2026-12-24": ("13:15", "13:45"),          # Christmas Eve
    "2026-12-25": None,
    "2027-01-01": None,
    "2027-01-18": ("13:00", "14:30"),          # MLK Day: halt, reopen 18:00
    "2027-02-15": ("13:00", "14:30"),          # Presidents Day
    "2027-03-26": None,                        # Good Friday
    "2027-05-31": ("13:00", "14:30"),          # Memorial Day
    "2027-06-18": ("13:00", "13:00"),          # Juneteenth (observed): closed until Sunday
    "2027-07-05": ("13:00", "14:30"),          # Independence Day (observed)
    "2027-09-06": ("13:00", "14:30"),          # Labor Day
    "2027-11-25": ("13:00", "14:30"),          # Thanksgiving
    "2027-11-26": ("13:15", "13:45"),          # day after Thanksgiving: closed until Sunday
    "2027-12-24": None,                        # Christmas (observed)
}


def _min(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _day(day) -> str:
    return str(pd.Timestamp(day).date())


def close_minute(day, sym: str | None = None) -> int | None:
    """Minutes after NY midnight when `sym` stops trading on `day` (0 = closed all day), or None for a normal day.
    sym None = the earliest stop among the traded instruments."""
    e = _EARLY.get(_day(day), "normal")
    if e == "normal":
        return None
    if e is None:
        return 0
    idx, gold = _min(e[0]), _min(e[1])
    if sym is None:
        return min(idx, gold)
    return gold if sym == "XAUUSD" else idx


def window_block(now: pd.Timestamp, sym: str, exit_minute: int, tz: str = "America/New_York") -> str:
    """Why a fixed-window rule must not enter now (its exit at `exit_minute` NY can't happen on this day), or ""."""
    t = pd.Timestamp(now).tz_convert(tz)
    c = close_minute(t.date(), sym)
    if c is not None and c <= exit_minute:
        return (f"early close: {sym} stops at {c // 60}:{c % 60:02d} today, before this rule's "
                f"{exit_minute // 60}:{exit_minute % 60:02d} exit")
    return ""


def stale(day) -> bool:
    return _day(day) > VALID_UNTIL
