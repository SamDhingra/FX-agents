"""Per-position extras for both dashboards (Dec 16 2026, Sam): the market bias next to each open trade, and the
trade's risk and target in dollars. Display only — nothing here gates or changes a trade."""
from __future__ import annotations

ENTRY_MODES = {"aligned": "with the bias", "in_doubt": "bias in doubt", "neutral_reduced": "neutral bias, reduced size",
               "reversal_exception": "reversal exception"}
_TF = (("d", "D"), ("h4", "4H"), ("h1", "1H"))


def bias(state, cfg, p) -> dict | None:
    """The symbol's current Daily/4H/1H bias read against this trade's side: with, against or neutral.
    `at_entry` is the bias rule's verdict when the trade opened (playbook trades); rule books record "n/a"."""
    b = (getattr(state, "bias", None) or {}).get(p.symbol)
    mode = str(getattr(p, "bias_mode", "") or "")
    at_entry = ENTRY_MODES.get(mode, mode.replace("_", " ")) if mode and mode != "n/a" else None
    if not b or b.get("score") is None:
        return {"label": None, "at_entry": at_entry} if at_entry else None
    score = float(b["score"])
    min_align = float((cfg.get("bias") or {}).get("min_align", 0.25))
    s = score * p.side
    rel = "with" if s >= min_align else "against" if s <= -min_align else "neutral"
    state_lbl = str(b.get("state") or b.get("label") or "")
    return {"label": str(b.get("label") or "").title(), "state": state_lbl.title(), "score": round(score, 2), "rel": rel,
            "tfs": [{"tf": n, "dir": int(b.get(k) or 0)} for k, n in _TF], "at_entry": at_entry,
            "updated": b.get("updated")}


def money(p, mult: float, target: float | None) -> dict:
    """Dollars for the units still open, from the average entry:
       risk_usd   — lost if the current stop is hit (0 once the stop is at or past entry)
       locked_usd — banked if the stop is hit, when the stop is in profit
       initial_risk_usd — what the trade risked when it opened (initial stop, initial size)
       target_usd — gained at the target (None when the trade has no fixed target)"""
    q, avg = float(p.open_qty), float(p.avg_entry or p.entry)
    at_stop = (float(p.stop) - avg) * p.side * q * mult if p.stop else None
    out = {"risk_usd": round(max(0.0, -at_stop), 2) if at_stop is not None else None,
           "locked_usd": round(at_stop, 2) if at_stop is not None and at_stop > 0 else 0.0,
           "initial_risk_usd": round(float(p.initial_qty) * float(p.risk_per_unit or 0) * mult, 2),
           "target_usd": round((float(target) - avg) * p.side * q * mult, 2) if target is not None else None}
    return out


def fixed_target(p) -> float | None:
    """The target still ahead, or None for books with no fixed target (built with rr 99)."""
    m = p.meta or {}
    if m.get("target"):
        return float(m["target"])
    if p.stage >= 1 and m.get("runner_target"):
        return float(m["runner_target"])
    if p.rr and p.rr < 50 and p.risk_per_unit:
        return p.entry + p.side * p.risk_per_unit * p.rr
    return None


def pips(cfg, p, target: float | None) -> dict:
    """Pips (gold, forex) or points (indices) for the detail view: open profit from the average entry, how far the
    price is from the stop and the target now, and the stop distance at entry."""
    from ..units import pip_size
    k, px = pip_size(cfg, p.symbol), p.last_price
    r = lambda v: round(float(v) / k, 1)                                          # noqa: E731
    avg = float(p.avg_entry or p.entry)
    return {"pip_word": "pts" if p.symbol in ("NDQ", "US30", "US2000", "SPX") else "pips",
            "pips_now": r((px - avg) * p.side) if px else None,
            "pips_to_stop": r((px - p.stop) * p.side) if px and p.stop else None,
            "pips_to_target": r((target - px) * p.side) if px and target is not None else None,
            "pips_risk": r(abs(p.entry - p.initial_stop)) if p.initial_stop else None}
