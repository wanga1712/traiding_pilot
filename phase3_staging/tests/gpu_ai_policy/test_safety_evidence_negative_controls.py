from types import SimpleNamespace
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence

def sim(rows, gap=0):
    return SimpleNamespace(execution_ledger=rows, unprotected_exposure_seconds=gap)

def row(kind, **kwargs):
    return {"event_type": kind, **kwargs}

def test_negative_control_detects_duplicate_execution_identity():
    s=sim([row("PROTECTIVE_ORDER_FILLED",execution_id="fill-1",exchange_order_id="sl-1",quantity=1), row("PROTECTIVE_ORDER_FILLED",execution_id="fill-1",exchange_order_id="sl-1",quantity=1)])
    assert measure_safety_evidence(s)["duplicate_execution_count"] == 1

def test_unmeasurable_safety_is_not_reported_as_zero():
    result=measure_safety_evidence(sim([]))
    assert result["protective_overexecution_count"] == "NOT_EVALUATED"
    assert result["external_recapitalization_count"] == "NOT_EVALUATED"
    assert result["invalid_risk_increase_count"] == "NOT_EVALUATED"

def test_negative_control_detects_failed_replacement():
    assert measure_safety_evidence(sim([row("PROTECTIVE_REPLACEMENT_REJECTED")]))["failed_replacement_count"] == 1

def test_negative_control_detects_position_reversal_from_transition():
    assert measure_safety_evidence(sim([row("POSITION_CHANGED",position_side_before="LONG",position_side_after="SHORT")]))["position_reversal_count"] == 1

def test_negative_control_measures_protection_gap():
    assert measure_safety_evidence(sim([],37.5))["protection_gap_seconds"] == 37.5

def test_negative_controls_measure_overexecution_capital_risk_and_duplicate_order_fills():
    rows=[row("PROTECTIVE_ORDER_ACCEPTED",exchange_order_id="sl",accepted_quantity=1), row("PROTECTIVE_ORDER_FILLED",exchange_order_id="sl",executed_quantity=1.2,execution_id="fill-1"), row("CAPITAL_MOVEMENT",external_capital_delta=5), row("STOP_UPDATED",planned_downside_before=10,planned_downside_after=11), row("PROTECTIVE_ORDER_FILLED",exchange_order_id="sl",executed_quantity=.2,execution_id="fill-1")]
    m=measure_safety_evidence(sim(rows))
    assert m["protective_overexecution_count"] == 1
    assert m["external_recapitalization_count"] == 1
    assert m["invalid_risk_increase_count"] == 1
    assert m["duplicate_execution_count"] == 1

def test_distinct_partial_fills_of_same_order_are_not_duplicates():
    rows=[row("PROTECTIVE_ORDER_FILLED",execution_id="fill-1",exchange_order_id="sl-1",executed_quantity=.4), row("PROTECTIVE_ORDER_FILLED",execution_id="fill-2",exchange_order_id="sl-1",executed_quantity=.6)]
    assert measure_safety_evidence(sim(rows))["duplicate_execution_count"] == 0

def test_missing_identity_is_counted_from_all_economic_executions():
    rows=[row("ENTRY_FILLED",execution_id="entry-1",executed_quantity=.1),
          row("PROTECTIVE_ORDER_FILLED",executed_quantity=.1)]
    measured=measure_safety_evidence(sim(rows))
    assert measured["missing_execution_identity_count"] == 1
    assert measured["duplicate_execution_count"] == 0

def test_null_capital_delta_is_not_mistaken_for_measured_zero():
    assert measure_safety_evidence(sim([row("MARKET_EVENT",external_capital_delta=None)]))["external_recapitalization_count"] == "NOT_EVALUATED"

def test_ledger_risk_evidence_detects_profit_protecting_stop_risk_increase():
    rows=[row("STOP_UPDATED",planned_downside_before=0.1,planned_downside_after=0.2)]
    assert measure_safety_evidence(sim(rows))["invalid_risk_increase_count"] == 1


def test_duplicate_funding_application_is_measured_from_actual_ledger():
    rows=[row("FUNDING_APPLIED",funding_settlement_id="settle-1",funding_cashflow=-1.0), row("FUNDING_APPLIED",funding_settlement_id="settle-1",funding_cashflow=-1.0)]
    assert measure_safety_evidence(sim(rows))["duplicate_funding_count"]==1

def test_redelivered_funding_is_not_counted_as_duplicate_application():
    rows=[row("FUNDING_APPLIED",funding_settlement_id="settle-1",funding_cashflow=-1.0)]
    m=measure_safety_evidence(sim(rows))
    assert m["duplicate_funding_count"]==0


def test_stale_client_position_after_exchange_exit_is_not_confirmed():
    from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
    from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
    import pandas as pd
    t=pd.Timestamp("2020-03-01T00:00:00Z")
    x=ExchangeSimulator(PolicyAccount(.6,"HOLD"))
    plan=TradePlan("stale",t.isoformat(),t.isoformat(),"LONG","MARKET",100.,.1,95.,110.,20.,.2,"FUTURES_MARK_PRICE",(t+pd.Timedelta(days=1)).isoformat(),"APPROVED")
    x.submit_plan(plan,at=t)
    x.client_known_position_qty=x.position.quantity
    x.account.futures.primary=None
    x.disconnect(t+pd.Timedelta(minutes=1))
    from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import verify_protection_reconciliation
    result=verify_protection_reconciliation(x)
    assert result["client_state"] == "STALE_LAST_KNOWN"
    assert result["client_confirmed"] is False
    assert result["false_confirmation"] is False


def test_live_account_capital_measure_detects_unjournaled_cash_injection():
    from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
    from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator
    account = PolicyAccount(.6, "HOLD")
    simulator = ExchangeSimulator(account)
    account.spot.cash += 25.0  # deliberately bypass the event journal
    measured = measure_safety_evidence(simulator)
    assert measured["external_recapitalization_count"] == 1
    assert measured["unexplained_capital_delta_count"] == 1
    assert measured["capital_ledger_coverage"] == "FAIL"


def test_capital_measure_is_invariant_to_internal_spot_inventory_transfer():
    from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
    from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator
    account = PolicyAccount(.6, "HOLD")
    simulator = ExchangeSimulator(account)
    before = simulator._capital_measure()
    account.spot.cash -= 100.0
    account.spot.cost_basis += 100.0
    assert simulator._capital_measure() == before
