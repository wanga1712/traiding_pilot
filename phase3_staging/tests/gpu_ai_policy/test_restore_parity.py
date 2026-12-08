import pytest
from crypto_trading_bot.research_v2.capital_growth.accounting import Position
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state, restore_execution_state
from crypto_trading_bot.research_v2.gpu_ai_policy.restore_parity import compare_accounts

def accounts():
    original=PolicyAccount(0.6,"HOLD"); snapshot=capture_execution_state(original); restored,_=restore_execution_state(snapshot)
    trace=[{"event":"same-market-step"}]
    return original,restored,trace

def compare(a,b,trace):
    return compare_accounts(a,b,market_futures=2000.0,market_spot=2000.0,reference_trace=trace,restored_trace=trace)

def test_original_and_restored_accounts_are_independent():
    original,restored,_=accounts()
    assert original is not restored and original.spot is not restored.spot and original.futures is not restored.futures
    original.futures.primary=Position("PRIMARY",1,None,.01,2.0,2000.0,metadata={"nested":{"x":1}})
    restored,_=restore_execution_state(capture_execution_state(original))
    assert original.futures.primary is not restored.futures.primary
    assert original.futures.primary.metadata is not restored.futures.primary.metadata
    assert original.futures.primary.metadata["nested"] is not restored.futures.primary.metadata["nested"]

def test_one_usdt_collateral_mutation_is_measured_as_parity_error():
    original,restored,trace=accounts(); restored.futures.free_collateral+=1.0
    result=compare(original,restored,trace)
    assert result["status"]=="PARITY_FAIL"
    assert result["max_errors"]["equity"]==pytest.approx(1.0,abs=1e-8)

def test_same_account_in_both_paths_is_rejected():
    original,_,trace=accounts()
    result=compare(original,original,trace)
    assert result["status"]=="REJECT_SHARED_ACCOUNT" and result["comparison_count"]==0
