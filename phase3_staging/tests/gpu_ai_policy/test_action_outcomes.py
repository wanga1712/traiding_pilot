import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy.action_outcomes import action_value_bps, incremental_action_value, reconcile_branch

def test_action_value_arithmetic():
    assert action_value_bps(100,101)==100
    assert incremental_action_value(100,25)==75

def test_nonpositive_equity_rejected():
    with pytest.raises(ValueError): action_value_bps(0,1)

def test_reconciliation_components():
    r=reconcile_branch(initial_equity=100,gross_market_pnl=2,execution_fees=1,signed_funding_cashflow=-.5,isolated_deficit_adjustment=0,terminal_equity=100.5)
    assert r["component_count"]>0 and abs(r["residual_usdt"])<1e-12


def test_initial_equity_includes_margin_allocated_to_open_position():
    from crypto_trading_bot.research_v2.gpu_ai_policy.action_outcomes import initial_total_equity_from_snapshot
    snap = {"account_state": {
        "spot": {"cash": 0.0, "eth": 0.5},
        "futures": {
            "free_collateral": 38.0,
            "primary": {"side": -1, "average_entry": 126.0, "quantity": 0.16, "margin": 2.0},
            "hedge": None,
        },
    }}
    # Spot=63.46, collateral=38, held margin=2, unrealized=-0.16.
    assert initial_total_equity_from_snapshot(snap, {"spot": 126.92, "mark": 127.0}) == pytest.approx(103.30)
