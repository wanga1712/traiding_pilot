"""Regression for the representative pilot's six connected liquidation claims."""
import pytest
from test_stage04e_connectivity_resilience import make_sim, event, T
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import verify_protection_reconciliation

@pytest.mark.parametrize("connected", [True, False])
def test_liquidation_delivery_preserves_exchange_economics(connected):
    x=make_sim()
    old_qty=x.client_known_position_qty
    if not connected:
        x.disconnect(T)
    trade=event(x,1,1.0)
    assert trade is not None and x.position is None and x.liquidation_count==1
    executions=[e for e in x.execution_ledger if e.get("event_type")=="LIQUIDATION_EXECUTED"]
    assert len(executions)==1 and executions[0]["execution_id"]
    assert all(o.order_status=="CANCELLED" for o in x.exchange_orders.values())
    assert not verify_protection_reconciliation(x)["false_confirmation"]
    if connected:
        assert x.client_known_position_qty==0 and x.client_known_position_id is None
        assert all(o.order_status=="CANCELLED" for o in x.orders.values())
    else:
        assert x.client_known_position_qty==old_qty
        assert verify_protection_reconciliation(x)["state_freshness"]=="STALE_LAST_KNOWN"
        capital=x._capital_measure()
        x.reconnect(T)
        assert x.client_known_position_qty==0 and x._capital_measure()==capital
    n=len(executions)
    event(x,2,1.0)
    assert sum(e.get("event_type")=="LIQUIDATION_EXECUTED" for e in x.execution_ledger)==n
