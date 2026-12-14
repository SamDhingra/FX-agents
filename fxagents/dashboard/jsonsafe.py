"""JSON for the dashboard APIs that never fails on numpy / pandas values.

Starlette's JSONResponse uses plain json.dumps, which raises on numpy bools and numbers ("Object of type bool is not
JSON serializable"). One numpy value anywhere in a payload then turns the whole endpoint into a 500. Everything the
dashboard returns goes through this encoder instead, so a numpy bool stays a JSON bool (not the string "False", which
JavaScript treats as true)."""
from __future__ import annotations

import datetime as dt
import json
import math

import numpy as np
import pandas as pd
from fastapi.responses import JSONResponse as _JSONResponse


def enc(o):
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        v = float(o)
        return v if math.isfinite(v) else None
    if isinstance(o, np.ndarray):
        return o.tolist()
    if o is pd.NaT:
        return None
    if isinstance(o, (pd.Timestamp, dt.datetime, dt.date)):
        return o.isoformat()
    return str(o)


def _clean(o):
    """NaN / inf floats become null (strict JSON), recursively."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def dumps(o) -> str:
    return json.dumps(_clean(o), default=enc, ensure_ascii=False, separators=(",", ":"))


class JSONResponse(_JSONResponse):
    def render(self, content) -> bytes:
        return dumps(content).encode("utf-8")
