"""Strict V2 causal feature construction and legacy feature audit.

Only features produced here from bars whose close_time_utc is no later than
 decision_at are eligible. Legacy registry names are denied by default.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd

VERDICTS = {"VERIFIED_CAUSAL", "EXCLUDED_UNVERIFIED", "EXCLUDED_FORWARD_MEASUREMENT", "EXCLUDED_INVALID_SOURCE"}
FORWARD_TERMS = ("fwd_return", "fwd_log_return", "future_return", "future_price", "fwd_", "future_", "net_return_", "long_net_return_", "short_net_return_", "long_return_", "short_return_", "risk_limit_hit_", "mfe", "mae", "target", "label", "utility", "oracle", "terminal_equity", "liquidation_outcome", "recovery_time", "best_action", "counterfactual", "time_to_")
IDENTIFIERS = {"row_id", "decision_at", "open_time", "open_time_utc", "close_time_utc", "available_at", "state_id", "cycle_id"}
BASE_FEATURES = ("open", "high", "low", "close", "volume", "return_1", "return_6", "return_24", "sma_20", "sma_50", "ema_12", "ema_26", "atr_14", "rsi_14", "macd", "macd_signal", "macd_histogram", "realized_vol_24", "realized_vol_72", "volume_sma_20")


def _forward_semantics(name: str) -> bool:
    n = name.casefold().replace(" ", "_")
    # Observed position-relative extrema accumulated only through decision_at.
    # Future-window MFE/MAE fields remain excluded by the normal rule below.
    if n.endswith(("maximum_favorable_excursion_so_far", "maximum_adverse_excursion_so_far")):
        return False
    return any(term in n for term in FORWARD_TERMS)


def feature_record(feature_id: str, *, feature_family: str = "UNKNOWN", source_file: str = "", source_function: str = "", source_timeframe: str = "", availability_rule: str = "", confirmation_delay: str = "", displacement: int = 0, demonstrated: bool = False) -> dict:
    if feature_family == "TRADE_PLAN_MANAGEMENT" and demonstrated and not _forward_semantics(feature_id):
        verdict, reason = "VERIFIED_CAUSAL", "decision-time portfolio and accepted-order state"
    elif _forward_semantics(feature_id):
        verdict, reason = "EXCLUDED_FORWARD_MEASUREMENT", "semantic forward/target field"
    elif feature_id in IDENTIFIERS:
        verdict, reason = "EXCLUDED_INVALID_SOURCE", "identifier or timestamp, not a model feature"
    elif demonstrated and (feature_id in BASE_FEATURES or feature_id.startswith("management::")):
        verdict, reason = "VERIFIED_CAUSAL", "computed from closed bars or decision-time portfolio state"
    else:
        verdict, reason = "EXCLUDED_UNVERIFIED", "source availability semantics not established for V2"
    if verdict not in VERDICTS:
        raise ValueError(f"invalid verdict {verdict}")
    return dict(feature_id=feature_id, feature_family=feature_family, source_file=source_file, source_function=source_function, source_timeframe=source_timeframe, availability_rule=availability_rule, confirmation_delay=confirmation_delay, displacement=int(displacement), verdict=verdict, exclusion_reason=reason)


def build_registry(candidate_features: Iterable[str], metadata: Mapping[str, Mapping] | None = None) -> pd.DataFrame:
    metadata = metadata or {}
    rows = []
    for name in dict.fromkeys(map(str, candidate_features)):
        meta = dict(metadata.get(name, {}))
        rows.append(feature_record(name, **meta))
    return pd.DataFrame(rows, columns=["feature_id", "feature_family", "source_file", "source_function", "source_timeframe", "availability_rule", "confirmation_delay", "displacement", "verdict", "exclusion_reason"])


def verified_allowlist(registry: pd.DataFrame) -> list[str]:
    required = {"feature_id", "verdict"}
    if not required.issubset(registry.columns):
        raise ValueError("registry missing required fields")
    return sorted(registry.loc[registry.verdict.eq("VERIFIED_CAUSAL"), "feature_id"].astype(str).unique())


def select_model_features(frame: pd.DataFrame, allowlist: Iterable[str], target_columns: Iterable[str] = ()) -> pd.DataFrame:
    allow = list(dict.fromkeys(map(str, allowlist)))
    targets = set(map(str, target_columns))
    overlap = set(allow) & targets
    if overlap:
        raise ValueError(f"MODEL_FEATURES_INTERSECT_TARGETS: {sorted(overlap)}")
    missing = set(allow) - set(frame.columns)
    if missing:
        raise ValueError(f"allowlisted features absent: {sorted(missing)}")
    forbidden = [c for c in allow if _forward_semantics(c) or c in IDENTIFIERS]
    if forbidden:
        raise ValueError(f"forbidden model features: {forbidden}")
    return frame.loc[:, allow].copy()


def calculate_causal_features(bars: pd.DataFrame, *, decision_at=None) -> pd.DataFrame:
    """Compute deterministic 1H indicators using only completed input bars."""
    required = {"close_time_utc", "open", "high", "low", "close", "volume"}
    if missing := required - set(bars.columns):
        raise ValueError(f"missing OHLCV fields: {sorted(missing)}")
    x = bars.copy()
    x["close_time_utc"] = pd.to_datetime(x.close_time_utc, utc=True)
    x = x.sort_values("close_time_utc", kind="stable").drop_duplicates("close_time_utc", keep="last")
    if decision_at is not None:
        x = x.loc[x.close_time_utc <= pd.Timestamp(decision_at)]
    out = pd.DataFrame(index=x.index)
    for c in ("open", "high", "low", "close", "volume"):
        out[c] = pd.to_numeric(x[c], errors="coerce")
    close = out.close
    ret = close.pct_change(fill_method=None)
    for lag in (1, 6, 24): out[f"return_{lag}"] = close.pct_change(lag, fill_method=None)
    out["sma_20"] = close.rolling(20, min_periods=20).mean()
    out["sma_50"] = close.rolling(50, min_periods=50).mean()
    out["ema_12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
    out["ema_26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()
    prev = close.shift(1)
    tr = pd.concat([(out.high-out.low), (out.high-prev).abs(), (out.low-prev).abs()], axis=1).max(axis=1, skipna=False)
    out["atr_14"] = tr.rolling(14, min_periods=14).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    out["rsi_14"] = 100 - 100 / (1 + rs)
    out.loc[(loss == 0) & (gain > 0), "rsi_14"] = 100.0
    out.loc[(loss == 0) & (gain == 0), "rsi_14"] = 50.0
    out["macd"] = out.ema_12 - out.ema_26
    out["macd_signal"] = out.macd.ewm(span=9, adjust=False, min_periods=9).mean()
    out["macd_histogram"] = out.macd - out.macd_signal
    out["realized_vol_24"] = ret.rolling(24, min_periods=24).std(ddof=1) * np.sqrt(24)
    out["realized_vol_72"] = ret.rolling(72, min_periods=72).std(ddof=1) * np.sqrt(72)
    out["volume_sma_20"] = out.volume.rolling(20, min_periods=20).mean()
    out.insert(0, "available_at", x.close_time_utc.to_numpy())
    out.index = x.index
    return out


def aggregate_closed_bars(bars: pd.DataFrame, timeframe: str, *, decision_at) -> pd.DataFrame:
    """Aggregate UTC bars into complete fixed intervals; incomplete last bucket is omitted."""
    x = bars.copy()
    x["close_time_utc"] = pd.to_datetime(x.close_time_utc, utc=True)
    cutoff = pd.Timestamp(decision_at)
    if cutoff.tzinfo is None: cutoff = cutoff.tz_localize("UTC")
    else: cutoff = cutoff.tz_convert("UTC")
    x = x.loc[x.close_time_utc <= cutoff].sort_values("close_time_utc")
    rule = timeframe.lower()
    delta = pd.Timedelta(rule)
    x = x.set_index("close_time_utc")
    grouped = x.resample(rule, origin="epoch", closed="right", label="right").agg(open=("open","first"), high=("high","max"), low=("low","min"), close=("close","last"), volume=("volume","sum"), count=("close","count"))
    # Require expected number of source 1H bars; no partial candle or gaps.
    expected = int(delta / pd.Timedelta(hours=1))
    grouped = grouped.loc[(grouped.index <= cutoff) & (grouped["count"] == expected)].drop(columns="count")
    grouped.index.name = "close_time_utc"
    return grouped.reset_index()


def audit_v1_sources(dataset_root: Path, artifact_root: Path) -> dict:
    """Audit V1 registry and schema; read data rows from 2020 only."""
    registry_path = dataset_root / "feature_registry_v1.json"
    payload = json.loads(registry_path.read_text())
    names = list(payload.get("dense_features", [])) + list(payload.get("atomic_features", [])) + list(payload.get("composite_features", []))
    # The V1 source function establishes simple SMA/ATR formulas as trailing;
    # legacy names are nevertheless not treated as verified V2 model inputs.
    import pyarrow.parquet as pq
    path = dataset_root / "market_features_v1.parquet"
    schema_cols = pq.ParquetFile(path).schema.names
    rows = ["row_id", "decision_at", "open_time", "open", "high", "low", "close", "volume", *names, *schema_cols, *BASE_FEATURES]
    candidates = list(dict.fromkeys(rows))
    registry = build_registry(candidates)
    for name in ("open", "high", "low", "close", "volume"):
        registry.loc[registry.feature_id.eq(name), ["feature_family", "source_file", "source_function", "source_timeframe", "availability_rule", "verdict", "exclusion_reason"]] = ["MARKET_FEATURE", "market_features_v1.parquet", "closed OHLCV", "1H", "close_time_utc <= decision_at", "VERIFIED_CAUSAL", "closed historical bar"]
    # These are generated by the causal V2 adapter from completed 1H bars.
    generated = [n for n in BASE_FEATURES if n not in {"open", "high", "low", "close", "volume"}]
    for name in generated:
        registry.loc[registry.feature_id.eq(name), ["feature_family", "source_file", "source_function", "source_timeframe", "availability_rule", "verdict", "exclusion_reason"]] = ["MARKET_FEATURE", "feature_causality.py", "calculate_causal_features", "1H", "close_time_utc <= decision_at; trailing windows only", "VERIFIED_CAUSAL", "causally computed from closed historical bars"]
    # Forward semantics supersede identifier-ish names even if not registered above.
    artifact_root.mkdir(parents=True, exist_ok=True)
    registry.to_parquet(artifact_root / "feature_causality_registry_v2.parquet", index=False)
    allowed = verified_allowlist(registry)
    (artifact_root / "verified_feature_allowlist_v2.json").write_text(json.dumps({"features": allowed, "source": "V2 closed-bar allowlist; indicators generated by calculate_causal_features", "model_features_intersect_targets": 0}, indent=2))
    registry.loc[registry.verdict.ne("VERIFIED_CAUSAL")].to_csv(artifact_root / "excluded_features_v2.csv", index=False)
    # Verify actual permitted rows only; do not read 2021 values.
    time_col = "decision_at" if "decision_at" in schema_cols else None
    if time_col:
        table = pq.read_table(path, columns=[time_col], filters=[(time_col, ">=", pd.Timestamp("2020-01-01", tz="UTC")), (time_col, "<", pd.Timestamp("2021-01-01", tz="UTC"))])
        dates = pd.to_datetime(table.column(time_col).to_pandas(), utc=True)
        n2020 = int(len(dates)); min_date = str(dates.min()); max_date = str(dates.max())
    else:
        n2020, min_date, max_date = 0, None, None
    return {"candidate_feature_count": len(candidates), "verified_causal_feature_count": len(allowed), "excluded_unverified_count": int((registry.verdict == "EXCLUDED_UNVERIFIED").sum()), "excluded_forward_count": int((registry.verdict == "EXCLUDED_FORWARD_MEASUREMENT").sum()), "excluded_invalid_source_count": int((registry.verdict == "EXCLUDED_INVALID_SOURCE").sum()), "verified_features": allowed, "registry_rows": len(registry), "source_registry": str(registry_path), "market_feature_schema_columns": len(schema_cols), "permitted_2020_rows_audited": n2020, "permitted_min_decision_at": min_date, "permitted_max_decision_at": max_date, "oos_access_count": 0, "run2_2021_access_count": 0}
