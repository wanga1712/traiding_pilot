from __future__ import annotations

import hashlib
import json
import math
from dataclasses import fields, is_dataclass
from typing import Any, Mapping

import pandas as pd

from crypto_trading_bot.research_v2.capital_growth.accounting import (
    FuturesAccount, Position, SpotAccount,
)
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount

SCHEMA_VERSION = "PORTFOLIO_EXECUTION_STATE_V2"
ABS_TOLERANCE_USDT = 1e-8
ACCOUNT_SCALARS = {
    "spot_fraction", "spot_mode", "peak_futures_equity", "liquidation_count",
    "averaging_count", "hedge_count", "hedge_signal_count", "hedge_proposed_count",
    "hedge_approved_count", "hedge_rejected_count", "hedge_filled_count",
    "hedge_closed_count", "primary_cycle_count", "executed_order_count",
    "total_notional_turnover", "spot_slippage", "spot_trade_count", "lifecycle_state",
    "cycle_id", "risk_cycle_id", "risk_baseline_equity", "risk_peak_futures_equity",
    "risk_cycle_started_at",
}
JOURNAL_FIELDS = {
    "order_rejections", "order_trace", "lifecycle_events", "trades", "decisions",
    "equity_rows", "qwen_events", "market_events", "action_trace",
}
CONTEXT_FIELDS = {
    "pending_action", "pending_action_reason", "pending_decision_at",
    "pending_decision_price", "pending_trace_index", "decision_index",
    "current_market_timestamp", "last_funding_timestamp", "market_cursor",
    "spot_mark", "futures_mark", "execution_phase", "execution_config",
    "controller_state", "mandatory_risk_exit", "event_monitor_state",
}


def _timestamp(value: Any) -> str | None:
    if value is None:
        return None
    t = pd.Timestamp(value)
    if pd.isna(t):
        return None
    if t.tzinfo is None:
        t = t.tz_localize("UTC")
    else:
        t = t.tz_convert("UTC")
    return t.isoformat()


def _encode(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, (float,)):
        if not math.isfinite(value):
            raise ValueError("non-finite value in execution state")
        return value
    if isinstance(value, pd.Timestamp):
        return {"__utc_timestamp__": _timestamp(value)}
    if isinstance(value, Mapping):
        return {str(k): _encode(v) for k, v in sorted(value.items(), key=lambda x: str(x[0]))}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    if hasattr(value, "item"):
        return _encode(value.item())
    raise TypeError(f"unsupported execution-state value: {type(value).__name__}")


def _decode(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) == {"__utc_timestamp__"}:
            return pd.Timestamp(value["__utc_timestamp__"])
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _position_payload(p: Position | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {f.name: _encode(getattr(p, f.name)) for f in fields(Position)}


def _position_restore(raw: dict[str, Any] | None) -> Position | None:
    if raw is None:
        return None
    _strict_keys(raw, {f.name for f in fields(Position)}, "position")
    data = {k: _decode(v) for k, v in raw.items()}
    return Position(**data)


def _strict_keys(value: Mapping[str, Any], expected: set[str], label: str) -> None:
    actual = set(value)
    if actual != expected:
        raise ValueError(f"{label} schema mismatch; missing={sorted(expected-actual)}, unknown={sorted(actual-expected)}")


def field_coverage() -> dict[str, Any]:
    classes = (PolicyAccount, SpotAccount, FuturesAccount, Position)
    result = {}
    for cls in classes:
        rows = []
        for f in fields(cls):
            if cls is PolicyAccount and f.name in JOURNAL_FIELDS:
                status, why = "OUTPUT_ONLY", "append-only output journal; offsets retained"
            elif cls is PolicyAccount and f.name in {"spot", "futures"}:
                status, why = "SERIALIZED", "nested economic account"
            else:
                status, why = "SERIALIZED", "explicitly encoded dataclass field"
            rows.append({"field": f.name, "classification": status, "justification": why})
        result[cls.__name__] = rows
    return result


def validate_execution_state(snapshot: Mapping[str, Any]) -> None:
    _strict_keys(snapshot, {"schema_version", "account_state", "execution_context", "output_journal"}, "snapshot")
    if snapshot["schema_version"] != SCHEMA_VERSION:
        raise ValueError("unsupported snapshot schema version")
    a = snapshot["account_state"]
    _strict_keys(a, {"scalars", "spot", "futures"}, "account_state")
    _strict_keys(a["scalars"], ACCOUNT_SCALARS, "account scalars")
    _strict_keys(a["spot"], {f.name for f in fields(SpotAccount)}, "spot")
    _strict_keys(a["futures"], {f.name for f in fields(FuturesAccount)}, "futures")
    _strict_keys(snapshot["execution_context"], CONTEXT_FIELDS, "execution_context")
    _strict_keys(snapshot["output_journal"], JOURNAL_FIELDS, "output_journal")
    for name, count in snapshot["output_journal"].items():
        if not isinstance(count, int) or count < 0:
            raise ValueError(f"invalid journal offset {name}")


def capture_execution_state(account: PolicyAccount, execution_context: Mapping[str, Any] | None = None) -> dict[str, Any]:
    actual = {f.name for f in fields(PolicyAccount)}
    known = ACCOUNT_SCALARS | JOURNAL_FIELDS | {"spot", "futures"}
    if actual != known:
        raise ValueError(f"PolicyAccount field coverage changed: unclassified={sorted(actual-known)}, stale={sorted(known-actual)}")
    ctx = dict(execution_context or {})
    unknown = set(ctx) - CONTEXT_FIELDS
    if unknown:
        raise ValueError(f"unclassified execution context fields: {sorted(unknown)}")
    ctx = {name: _encode(ctx.get(name)) for name in sorted(CONTEXT_FIELDS)}
    raw = {
        "schema_version": SCHEMA_VERSION,
        "account_state": {
            "scalars": {name: _encode(getattr(account, name)) for name in sorted(ACCOUNT_SCALARS)},
            "spot": {f.name: _encode(getattr(account.spot, f.name)) for f in fields(SpotAccount)},
            "futures": {
                **{f.name: _encode(getattr(account.futures, f.name)) for f in fields(FuturesAccount) if f.name not in {"primary", "hedge"}},
                "primary": _position_payload(account.futures.primary),
                "hedge": _position_payload(account.futures.hedge),
            },
        },
        "execution_context": ctx,
        "output_journal": {name: len(getattr(account, name)) for name in sorted(JOURNAL_FIELDS)},
    }
    validate_execution_state(raw)
    return raw


def serialize_execution_state(snapshot: Mapping[str, Any]) -> bytes:
    validate_execution_state(snapshot)
    return json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def deserialize_execution_state(data: bytes | str) -> dict[str, Any]:
    value = json.loads(data)
    validate_execution_state(value)
    return value


def execution_state_sha256(snapshot: Mapping[str, Any]) -> str:
    return hashlib.sha256(serialize_execution_state(snapshot)).hexdigest()


def restore_execution_state(snapshot: Mapping[str, Any], *, journal_prefixes: Mapping[str, list] | None = None) -> tuple[PolicyAccount, dict[str, Any]]:
    validate_execution_state(snapshot)
    a = snapshot["account_state"]
    account = object.__new__(PolicyAccount)  # bypass capital-initializing __post_init__
    for k, v in a["scalars"].items():
        setattr(account, k, _decode(v))
    account.spot = SpotAccount(**{k: _decode(v) for k, v in a["spot"].items()})
    f = {k: _decode(v) for k, v in a["futures"].items() if k not in {"primary", "hedge"}}
    f["primary"] = _position_restore(a["futures"]["primary"])
    f["hedge"] = _position_restore(a["futures"]["hedge"])
    account.futures = FuturesAccount(**f)
    offsets = snapshot["output_journal"]
    prefixes = journal_prefixes or {}
    for name in JOURNAL_FIELDS:
        prefix = prefixes.get(name, [])
        if len(prefix) != offsets[name]:
            if offsets[name] != 0:
                raise ValueError(f"journal prefix required for {name} offset {offsets[name]}")
        setattr(account, name, list(prefix))
    context = {k: _decode(v) for k, v in snapshot["execution_context"].items()}
    return account, context


def clone_execution_state(snapshot: Mapping[str, Any], *, journal_prefixes: Mapping[str, list] | None = None) -> tuple[PolicyAccount, dict[str, Any]]:
    return restore_execution_state(deserialize_execution_state(serialize_execution_state(snapshot)), journal_prefixes=journal_prefixes)
