from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state, execution_state_sha256
from crypto_trading_bot.research_v2.gpu_ai_policy.counterfactual_engine import action_feasibility_for_snapshot

def test_feasibility_restores_independent_snapshot():
    a=PolicyAccount(.60,"HOLD")
    ctx={"spot_mark":100.,"futures_mark":100.}
    snap=capture_execution_state(a,ctx)
    before=execution_state_sha256(snap)
    rows=action_feasibility_for_snapshot(snap,ctx,{"futures_open":100.,"spot_open":100.,"volume":100000.})
    assert rows and execution_state_sha256(snap)==before
    assert rows[0]["action"]=="SKIP"

from crypto_trading_bot.research_v2.gpu_ai_policy.counterfactual_engine import candidate_execution_status

def test_candidate_execution_status_uses_first_event_only():
    # Later branch orders are intentionally irrelevant to this first-event check.
    assert candidate_execution_status('OPEN_LONG', [{'executed': False, 'reason': 'MIN_NOTIONAL'}]) == ('REJECTED', None)
    assert candidate_execution_status('OPEN_LONG', []) == ('NO_FILL', None)
    assert candidate_execution_status('OPEN_LONG', [{'executed': True}]) == ('EXECUTED', 'OPEN_LONG')
    assert candidate_execution_status('SKIP', []) == ('EXECUTED', 'SKIP')
    assert candidate_execution_status('HOLD', []) == ('EXECUTED', 'HOLD')
