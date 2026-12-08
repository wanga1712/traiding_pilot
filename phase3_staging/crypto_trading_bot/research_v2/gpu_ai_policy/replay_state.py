"""Bounded replay helpers; callers must pass a source already resolved by manifest."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

DEVELOPMENT_START = pd.Timestamp("2020-01-01T00:00:00Z")
DEVELOPMENT_END = pd.Timestamp("2021-01-01T00:00:00Z")
TIME_COLUMNS = ("decision_at", "open_time", "timestamp", "time")


def development_filter(frame: pd.DataFrame, *, time_column: str | None = None) -> pd.DataFrame:
    """Apply the permitted interval before returning/materializing replay rows."""
    column = time_column or next((x for x in TIME_COLUMNS if x in frame.columns), None)
    if column is None:
        raise ValueError("no recognized market-time column")
    ts = pd.to_datetime(frame[column], utc=True, errors="raise")
    return frame.loc[(ts >= DEVELOPMENT_START) & (ts < DEVELOPMENT_END)].copy()


def read_development_parquet(path: str | Path, *, time_column: str) -> pd.DataFrame:
    """Use parquet predicate pushdown; reject schemas without the time column."""
    import pyarrow.dataset as ds
    dataset = ds.dataset(str(path), format="parquet")
    if time_column not in dataset.schema.names:
        raise ValueError(f"missing time column {time_column}")
    # Predicate executes in parquet scanner before pandas row materialization.
    table = dataset.to_table(filter=(ds.field(time_column) >= DEVELOPMENT_START.to_pydatetime()) & (ds.field(time_column) < DEVELOPMENT_END.to_pydatetime()))
    result = table.to_pandas()
    if not result.empty:
        filtered = development_filter(result, time_column=time_column)
        if len(filtered) != len(result):
            raise AssertionError("scanner returned rows outside DEVELOPMENT boundary")
        return filtered
    return result


def deterministic_sample_indices(count: int, maximum: int = 256) -> list[int]:
    if count < 0 or maximum <= 0:
        raise ValueError("invalid sample size")
    if count <= maximum:
        return list(range(count))
    # Fixed evenly spaced indices, independent of outcomes.
    return sorted(set((i * (count - 1)) // (maximum - 1) for i in range(maximum)))


def assert_development_only(timestamps: Iterable[object]) -> None:
    ts = pd.to_datetime(list(timestamps), utc=True, errors="raise")
    if len(ts) and ((ts < DEVELOPMENT_START).any() or (ts >= DEVELOPMENT_END).any()):
        raise ValueError("replay timestamp outside authorized DEVELOPMENT interval")
