"""One numpy value must never turn a dashboard endpoint into a 500 (seen live Dec 4 2026: 'Object of type bool is
not JSON serializable')."""
import json

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fxagents.dashboard.jsonsafe import JSONResponse, dumps


def test_numpy_values_round_trip():
    payload = {"b": np.bool_(True), "f": np.bool_(False), "i": np.int64(3), "x": np.float64(1.5), "nan": float("nan"),
               "npnan": np.float64("nan"), "arr": np.array([1, 2]), "ts": pd.Timestamp("2026-12-04 09:30", tz="UTC"),
               "nat": pd.NaT, "nested": [{"ok": np.bool_(True)}]}
    out = json.loads(dumps(payload))
    assert out["b"] is True and out["f"] is False          # real booleans, not the truthy string "False"
    assert out["i"] == 3 and out["x"] == 1.5 and out["arr"] == [1, 2]
    assert out["nan"] is None and out["npnan"] is None and out["nat"] is None
    assert out["ts"].startswith("2026-12-04T09:30") and out["nested"][0]["ok"] is True


def test_endpoint_returns_200_with_numpy_bool():
    app = FastAPI()

    @app.get("/x")
    def x():
        return JSONResponse({"suspended": np.bool_(False), "n": np.int64(2)})

    r = TestClient(app).get("/x")
    assert r.status_code == 200 and r.json() == {"suspended": False, "n": 2}
