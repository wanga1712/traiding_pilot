from __future__ import annotations
import json
import pandas as pd
import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy import stage04b_full_dataset as builder

@pytest.fixture(scope="module")
def smoke_result():
    return builder.run_smoke()

def test_restored_snapshot_to_dataset_rows_smoke(smoke_result):
    report = smoke_result
    assert report["status"] == "PASS"
    assert report["states"] == 16
    assert report["category_counts"] == {"FLAT": 4, "PRIMARY_LONG": 4, "PRIMARY_SHORT": 4, "HEDGED": 4}
    assert report["feature_rows"] == 16
    assert report["feature_join_unique"] is True
    assert report["feature_forward_join_count"] == 0
    assert report["feasible_actions"] > 0
    assert report["branches"] == report["feasible_actions"] * 3
    assert report["outcomes_by_horizon"] == {"24": report["feasible_actions"], "72": report["feasible_actions"], "168": report["feasible_actions"]}

    root = builder.ART
    outcomes = pd.read_parquet(root / "stage04b_smoke_outcomes_v2.parquet")
    feasibility = pd.read_parquet(root / "stage04b_smoke_feasibility_v2.parquet")
    features = pd.read_parquet(root / "stage04b_smoke_features_v2.parquet")
    assert len(features) == 16 and features.state_id.nunique() == 16
    assert set(features.market_join_status.dropna()) <= {"MATCHED", "MATCHED_STALE"}
    assert not outcomes.duplicated(["state_id", "action", "horizon"]).any()
    assert set(outcomes.horizon.unique()) == {24, 72, 168}
    assert outcomes.groupby("horizon").size().to_dict() == {24: report["feasible_actions"], 72: report["feasible_actions"], 168: report["feasible_actions"]}
    assert (pd.to_numeric(outcomes.accounting_residual_usdt).abs() <= builder.hrs.ABS_TOL).all()
    assert ((outcomes.action_value_bps - 10000 * (outcomes.terminal_equity - outcomes.initial_equity) / outcomes.initial_equity).abs() <= 1e-8).all()
    assert feasibility.groupby("state_category").state_id.nunique().to_dict() == report["category_counts"]

    checkpoint = root / f"stage04b_smoke_{report['checkpoint_input_hash'][:16]}.jsonl"
    meta = json.loads(checkpoint.with_suffix(checkpoint.suffix + ".meta.json").read_text())
    assert meta["input_hash"] == report["checkpoint_input_hash"]
    checkpoint_rows = [json.loads(line) for line in checkpoint.read_text().splitlines() if line.strip()]
    assert len(checkpoint_rows) == report["branches"]
    assert len({(r["state_id"], r["action"], r["horizon"]) for r in checkpoint_rows}) == report["branches"]

def test_horizon_terminal_settlement_does_not_leak_between_branches(smoke_result):
    outcomes = pd.read_parquet(builder.ART / "stage04b_smoke_outcomes_v2.parquet")
    candidates = outcomes[(outcomes.category == "FLAT") & outcomes.action.isin(["OPEN_LONG", "OPEN_SHORT"])]
    assert not candidates.empty
    row = candidates.sort_values(["state_id", "action", "horizon"]).iloc[0]
    key = {"state_id": row.state_id, "action": row.action}
    original_snapshot = builder._SNAPS[key["state_id"]][0]
    before_hash = builder.execution_state_sha256(original_snapshot)

    h168_before = builder.worker({**key, "horizon": 168})
    h24 = builder.worker({**key, "horizon": 24})
    h168_after = builder.worker({**key, "horizon": 168})
    fields = ["initial_equity", "terminal_equity", "gross_pnl", "net_pnl", "action_value_bps", "entry_fees", "exit_fees", "signed_funding_cashflow", "terminal_reason", "accounting_residual_usdt"]
    assert {name: h168_before[name] for name in fields} == {name: h168_after[name] for name in fields}
    assert h24["horizon"] == 24 and h168_after["horizon"] == 168
    assert builder.execution_state_sha256(original_snapshot) == before_hash
