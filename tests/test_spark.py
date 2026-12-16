"""Dec 16 2026: the trend line in the Volt positions tables."""
from types import SimpleNamespace

import numpy as np
import pandas as pd

from fxagents.dashboard.spark import price_path


class Store:
    def __init__(self, df):
        self.df = df

    def m1(self, sym):
        return self.df


def _m1(n=300):
    idx = pd.date_range("2026-12-17 14:00", periods=n, freq="1min", tz="UTC")
    return pd.DataFrame({"close": np.arange(n, dtype=float) + 100}, index=idx)


def test_path_starts_at_entry_and_ends_at_last_close():
    df = _m1()
    v = price_path(Store(df), "NDQ", pd.Timestamp("2026-12-17 15:00", tz="UTC"), n=48)
    assert len(v) == 48 and v[0] == 160.0 and v[-1] == 399.0
    assert v == sorted(v)


def test_short_path_kept_whole_and_problems_give_empty():
    df = _m1(20)
    assert price_path(Store(df), "NDQ", pd.Timestamp("2026-12-17 14:10", tz="UTC")) == [float(x) for x in range(110, 120)]
    assert price_path(Store(None), "NDQ", None) == []
    assert price_path(SimpleNamespace(), "NDQ", None) == []          # no m1() at all
    assert price_path(Store(df.iloc[:0]), "NDQ", None) == []
