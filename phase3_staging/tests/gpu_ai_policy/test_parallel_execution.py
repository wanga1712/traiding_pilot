from __future__ import annotations
import json
from pathlib import Path
import pandas as pd
import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy.parallel_execution import run_jobs, deterministic_merge
from crypto_trading_bot.research_v2.gpu_ai_policy.stage03b_execution import load_inputs, restore_row, assert_independent, events_for, ROOT
from crypto_trading_bot.research_v2.gpu_ai_policy import historical_restore_scale as hrs
from crypto_trading_bot.research_v2.gpu_ai_policy.counterfactual_engine import execute_action_branch
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import restore_execution_state

def toy_worker(job):
    return {"state_id": str(job["state_id"]), "action": str(job["action"]), "horizon": int(job["horizon"]), "value": int(job["state_id"]) * 3 + int(job["horizon"])}

def test_parallel_sequential_equivalence_and_deterministic_merge(tmp_path):
    jobs=[{"state_id":str(i),"action":"HOLD","horizon":24} for i in range(12)]
    a=run_jobs(jobs,toy_worker,workers=1,input_hash="stable",checkpoint_path=tmp_path/"a.json")
    b=run_jobs(jobs,toy_worker,workers=2,input_hash="stable",checkpoint_path=tmp_path/"b.json")
    assert a==b
    assert deterministic_merge(a[:5],a[5:])==a

def test_checkpoint_resume_and_duplicate_prevention(tmp_path):
    jobs=[{"state_id":str(i),"action":"HOLD","horizon":24} for i in range(5)]
    path=tmp_path/"resume.json"
    first=run_jobs(jobs,toy_worker,workers=1,input_hash="same",checkpoint_path=path,max_new_jobs=2)
    resumed=run_jobs(jobs,toy_worker,workers=2,input_hash="same",checkpoint_path=path)
    assert len(first)==2 and len(resumed)==5
    assert len({(x["state_id"],x["action"],x["horizon"]) for x in resumed})==5
    with pytest.raises(ValueError,match="duplicate branch job"):
        run_jobs(jobs+[jobs[0]],toy_worker,workers=1,input_hash="same",checkpoint_path=tmp_path/"dup.json")

def test_checkpoint_rejects_changed_input_hash(tmp_path):
    jobs=[{"state_id":"1","action":"HOLD","horizon":24}]
    p=tmp_path/"x.json"
    run_jobs(jobs,toy_worker,workers=1,input_hash="old",checkpoint_path=p)
    with pytest.raises(ValueError,match="mismatch"):
        run_jobs(jobs,toy_worker,workers=1,input_hash="new",checkpoint_path=p)

def test_hedged_snapshot_restore_and_nested_branch_independence():
    load_inputs()
    rows=pd.read_parquet(ROOT/"hedged_state_snapshots_v2.parquet")
    assert len(rows)>0
    row=rows.iloc[0]
    snap=restore_row(row)
    assert assert_independent(snap) is True


def test_hedged_branch_uses_independent_accounts_and_compares_real_events():
    load_inputs()
    row=pd.read_parquet(ROOT/"hedged_state_snapshots_v2.parquet").iloc[0]
    snap=restore_row(row)
    events=events_for(row, hours=24)
    assert len(events)>0
    left_account,left_context=restore_execution_state(snap)
    right_account,right_context=restore_execution_state(snap)
    assert left_account is not right_account
    assert left_account.futures.primary is not right_account.futures.primary
    assert left_account.futures.hedge is not right_account.futures.hedge
    assert left_account.futures.primary.metadata is not right_account.futures.primary.metadata
    assert left_account.futures.hedge.metadata is not right_account.futures.hedge.metadata
    left=execute_action_branch(snap,left_context,events,"HOLD")
    right=execute_action_branch(snap,right_context,events,"HOLD")
    assert left["account"] is not right["account"]
    assert left["execution_context"] is not right["execution_context"]
    comparison=hrs._compare(left["traces"],right["traces"])
    assert comparison["actual_comparison_count"]>0
    assert comparison["mismatch_count"]==0
