"""Owner risk controls (Dec 14 2026): per-book risk per trade and the account limits, changed from the dashboard
without a restart, inside ceilings that only the config file sets.

- Values live in the running config dicts (the traders read them at every trade), and are saved to
  <data dir>/risk_controls.json so a restart keeps them.
- A ceiling comes from `live_app.ceilings` (config file on the server). The dashboard can never go above it.
- Raising a value needs a fresh authenticator code on the live site (the web layer checks it); lowering does not.
- The playbook book can be sized on a fraction of the account (`risk.main_capital_frac`, e.g. 0.5 = "half the money").
"""
from __future__ import annotations

import json
import time
from pathlib import Path

# key → (label, config section, field, ceiling group)
ITEMS: dict[str, tuple[str, str, str, str]] = {
    "gold_breakout": ("Gold overnight breakout", "gold_breakout_account", "risk_pct", "rules"),
    "h1_trend": ("Gold H1 trend", "h1_trend_account", "risk_pct", "rules"),
    "c10": ("C10 afternoon (NDQ)", "c10_account", "risk_pct", "rules"),
    "na_mom": ("NDQ noise-band momentum (S1)", "na_mom_account", "risk_pct", "rules"),
    "playbook": ("Playbook strategies", "risk", "risk_per_trade_pct", "playbook"),
    "daily_loss_limit_pct": ("Daily loss limit (halt for the day)", "risk", "daily_loss_limit_pct", "daily_loss_limit_pct"),
    "max_drawdown_pct": ("Drawdown halt (from the peak)", "risk", "max_drawdown_pct", "max_drawdown_pct"),
    "max_margin_pct_per_position": ("Margin per position", "risk", "max_margin_pct_per_position", "max_margin_pct_per_position"),
    "max_margin_pct_total": ("Margin, all positions", "risk", "max_margin_pct_total", "max_margin_pct_total"),
}
BOOK_KEYS = ("gold_breakout", "h1_trend", "c10", "na_mom", "playbook")
DEFAULT_CEILINGS = {"rules": 0.02, "playbook": 0.01, "daily_loss_limit_pct": 0.05, "max_drawdown_pct": 0.10,
                    "max_margin_pct_per_position": 0.25, "max_margin_pct_total": 0.60, "lots": 0.05}
# Dec 16 2026 (Sam): a fixed lot size per rule book on the account, instead of sizing by risk. 0 = by risk.
# The trader still cuts a fixed lot to the book's risk ceiling and the margin budgets (agents/trading.book_qty).
# Dec 21 2026 (Sam): the playbook's GOLD trades too (its NDQ trades stay sized by risk).
LOT_KEYS = ("gold_breakout", "h1_trend", "c10", "na_mom", "playbook")


def _lot_at(cfg, key: str) -> tuple[str, str, str]:
    """(config section, field, instrument) of a book's fixed lot."""
    if key == "playbook":
        return "risk", "playbook_gold_lots", "XAUUSD"
    sec = ITEMS[key][1]
    default = "XAUUSD" if key in ("gold_breakout", "h1_trend") else "NDQ"
    return sec, "lots", ((cfg.get(sec) or {}).get("symbols") or [default])[0]


def _put_lots(cfg, key: str, v: float) -> None:
    sec, fld, _ = _lot_at(cfg, key)
    cfg.setdefault(sec, {})[fld] = v


def file(cfg) -> Path:
    return Path(cfg["storage"]["db_path"]).parent / "risk_controls.json"


def ceilings(cfg) -> dict:
    c = dict(DEFAULT_CEILINGS)
    c.update({k: float(v) for k, v in ((cfg.get("live_app") or {}).get("ceilings") or {}).items()})
    return c


def ceiling(cfg, key: str) -> float:
    return float(ceilings(cfg)[ITEMS[key][3]])


def get(cfg, key: str) -> float:
    _, sec, fld, _ = ITEMS[key]
    return float((cfg.get(sec) or {}).get(fld, 0.0) or 0.0)


def _put(cfg, key: str, value: float) -> None:
    _, sec, fld, _ = ITEMS[key]
    cfg.setdefault(sec, {})[fld] = float(value)


def _read(cfg) -> dict:
    p = file(cfg)
    try:
        return json.loads(p.read_text()) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def load(cfg) -> dict:
    """At start-up: put the saved values back into the config (each clamped to its ceiling). Returns what was applied."""
    saved = (_read(cfg).get("values") or {})
    applied = {}
    for k, v in saved.items():
        if k in ITEMS:
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            v = min(max(v, 0.0), ceiling(cfg, k))
            _put(cfg, k, v)
            applied[k] = v
    for k, v in (_read(cfg).get("lots") or {}).items():
        if k in LOT_KEYS:
            try:
                v = min(max(float(v), 0.0), ceilings(cfg)["lots"])
            except (TypeError, ValueError):
                continue
            _put_lots(cfg, k, v)
            applied[k + ":lots"] = v
    return applied


def get_lots(cfg, key: str) -> float:
    try:
        sec, fld, _ = _lot_at(cfg, key)
        return max(0.0, float((cfg.get(sec) or {}).get(fld) or 0))
    except (TypeError, ValueError):
        return 0.0


def check_lots(cfg, key: str, value) -> float:
    """A lot size as a number (0 = size by risk), or ValueError with a plain reason."""
    if key not in LOT_KEYS:
        raise ValueError(f"no lot size for {key!r}")
    try:
        v = round(float(value), 4)
    except (TypeError, ValueError):
        raise ValueError("not a number") from None
    if v < 0:
        raise ValueError("can't be below 0 (0 = size by risk)")
    top = ceilings(cfg)["lots"]
    if v > top + 1e-12:
        raise ValueError(f"above the lot ceiling {top:g} (set in the config file on the server)")
    sym = _lot_at(cfg, key)[2]
    if v > 0 and "margin_rate" in (cfg["instruments"].get(sym) or {}):   # the broker's real unit steps are known:
        # a size it can't fill would block every trade of the book
        least, step = lot_steps(cfg, sym)
        if v < least - 1e-9:
            raise ValueError(f"{sym} trades in steps of {step:g} lot here; the smallest is {least:g}")
        if abs(v / step - round(v / step)) > 1e-6:
            raise ValueError(f"{sym} trades in steps of {step:g} lot here")
    return v


def lot_steps(cfg, sym: str) -> tuple[float, float]:
    """(smallest, step) lot size the broker fills on this instrument."""
    from .agents.trading import qty_rules
    from .units import lot_units
    ic = cfg["instruments"].get(sym) or {}
    step, least = qty_rules(ic)
    k = float(ic.get("multiplier", 1) or 1) / lot_units(cfg, sym)
    return round(least * k, 6), round(step * k, 6)


def lots_increase(cfg, key: str, value) -> bool:
    """Any fixed lot that is new or larger needs the authenticator code; going back to risk sizing (0) or smaller
    does not."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return False
    old = get_lots(cfg, key)
    return v > 0 and (old == 0 or v > old + 1e-12)


def set_lots(cfg, key: str, value, by: str) -> dict:
    v = check_lots(cfg, key, value)
    old = get_lots(cfg, key)
    _put_lots(cfg, key, v)
    data = _read(cfg)
    data.setdefault("lots", {})[key] = v
    data.setdefault("history", []).append({"ts": time.time(), "key": key, "kind": "lots", "old": old, "new": v, "by": by})
    data["history"] = data["history"][-200:]
    _write(cfg, data)
    return {"key": key, "old": old, "new": v}


def _write(cfg, data: dict) -> None:
    p = file(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(p)


def capital_frac(cfg) -> float:
    return float((cfg.get("risk") or {}).get("main_capital_frac", 1.0) or 1.0)


def view(cfg, equity: float | None = None) -> dict:
    """Everything the dashboard shows: value, ceiling, what one full stop-out costs now, the change history."""
    eq = float(equity or 0)
    rows = []
    for k, (label, sec, fld, grp) in ITEMS.items():
        v = get(cfg, k)
        row = {"key": k, "label": label, "value": v, "ceiling": ceiling(cfg, k), "book": k in BOOK_KEYS}
        if k in BOOK_KEYS:
            frac = capital_frac(cfg) if k == "playbook" else 1.0
            row["capital_frac"] = frac
            row["enabled"] = bool((cfg.get(sec) or {}).get("enabled", True)) if sec != "risk" else True
            row["risk_usd"] = round(eq * frac * v, 2) if eq else None
            if k in LOT_KEYS:
                row["lots"], row["lots_ceiling"] = get_lots(cfg, k), ceilings(cfg)["lots"]
                row["lots_symbol"] = _lot_at(cfg, k)[2]
        elif eq:
            row["usd"] = round(eq * v, 2)
        rows.append(row)
    return {"items": rows, "history": (_read(cfg).get("history") or [])[-30:]}


def check(cfg, key: str, value) -> float:
    """The value as a number, or ValueError with a plain reason (checked before asking for a code)."""
    if key not in ITEMS:
        raise ValueError(f"unknown setting {key!r}")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError("not a number") from None
    if not (v > 0):
        raise ValueError("must be above 0")
    top = ceiling(cfg, key)
    if v > top + 1e-12:
        raise ValueError(f"above the ceiling {top:.2%} (set in the config file on the server)")
    return v


def set_value(cfg, key: str, value, by: str) -> dict:
    """Validate and apply one change. Raises ValueError with a plain reason."""
    v = check(cfg, key, value)
    old = get(cfg, key)
    _put(cfg, key, v)
    data = _read(cfg)
    data.setdefault("values", {})[key] = v
    data.setdefault("history", []).append({"ts": time.time(), "key": key, "old": old, "new": v, "by": by})
    data["history"] = data["history"][-200:]
    _write(cfg, data)
    return {"key": key, "old": old, "new": v}


def is_increase(cfg, key: str, value) -> bool:
    try:
        return float(value) > get(cfg, key) + 1e-12
    except (TypeError, ValueError):
        return False
