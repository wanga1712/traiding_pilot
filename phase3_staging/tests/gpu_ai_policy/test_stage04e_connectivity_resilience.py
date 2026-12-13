from __future__ import annotations
import json
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan, Connectivity
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import verify_protection_reconciliation

T = pd.Timestamp('2020-03-01T00:00:00Z')
def make_sim(*, lose_ack=False):
    p=TradePlan('stage04e-plan',T.isoformat(),T.isoformat(),'LONG','MARKET',100.,.1,95.,110.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    x.submit_plan(p,at=T,lose_ack=lose_ack)
    return x
def event(x, minute, price, **kw):
    return x.process_minute(at=T+pd.Timedelta(minutes=minute),futures_last={'FUTURES_LAST_PRICE':price},futures_mark={'FUTURES_MARK_PRICE':price},market_event_id=kw.pop('market_event_id',f'e-{minute}'),**kw)

def test_stage04e_accepted_exchange_stop_executes_without_client_or_ai():
    x=make_sim(); x.disable_model(T); x.disconnect(T)
    r=event(x,1,94)
    assert r['reason']=='STOP_LOSS' and x.position is None

def test_stage04e_unknown_lost_ack_is_not_false_confirmed_then_reconciles():
    x=make_sim(lose_ack=True)
    assert x.connectivity==Connectivity.DISCONNECTED
    claim=verify_protection_reconciliation(x)
    assert claim['exchange_protected'] is True and claim['client_confirmed'] is False
    assert x.reconnect(T+pd.Timedelta(minutes=1))
    assert verify_protection_reconciliation(x)['client_confirmed'] is True

def test_stage04e_duplicate_market_delivery_does_not_repeat_economics():
    x=make_sim()
    kw={'market_event_id':'stable-1','funding_settlement_id':'fund-1','funding_rate':.001}
    event(x,1,100,**kw)
    cash=x.account.futures.free_collateral
    n=len(x.execution_ledger)
    event(x,1,100,**kw)
    assert x.account.futures.free_collateral==cash
    assert len(x.execution_ledger)==n

def test_stage04e_conflicting_market_redelivery_is_not_reapplied():
    x=make_sim()
    event(x,1,100,market_event_id='stable-1')
    n=len(x.execution_ledger)
    try:
        event(x,1,99,market_event_id='stable-1')
    except (ValueError,RuntimeError):
        pass
    assert len(x.execution_ledger)==n

def test_stage04e_funding_settlement_replay_after_json_restart():
    x=make_sim()
    event(x,1,100,market_event_id='m1',funding_settlement_id='f1',funding_rate=.001)
    y=ExchangeSimulator.restore_snapshot(None,json.loads(json.dumps(x.execution_snapshot())))
    n=len(y.execution_ledger); cash=y.account.futures.free_collateral
    event(y,2,100,market_event_id='m2',funding_settlement_id='f1',funding_rate=.001)
    assert sum(e.get('funding_settlement_id')=='f1' and e.get('event_type')=='FUNDING_APPLIED' for e in y.execution_ledger)==1
    assert y.account.futures.free_collateral==cash
    assert y.duplicate_funding_delivery_count==1

def test_stage04e_serialized_restart_continues_same_economics_independently():
    original=make_sim(); restored=ExchangeSimulator.restore_snapshot(None,json.loads(json.dumps(original.execution_snapshot())))
    event(original,1,94); event(restored,1,94)
    assert original.position is None and restored.position is None
    assert original.account.futures.free_collateral==restored.account.futures.free_collateral
    assert original.execution_ledger==restored.execution_ledger
    restored.events.clear()
    assert original.events

def test_stage04e_partial_fills_have_distinct_stable_execution_ids():
    x=make_sim()
    first=event(x,1,94,liquidity_quantity=.04)
    second=event(x,2,94,liquidity_quantity=.04)
    fills=[e for e in x.execution_ledger if e.get('event_type')=='PROTECTIVE_ORDER_FILLED']
    ids=[e.get('execution_id') for e in fills]
    assert first is not None and second is not None
    assert len(fills)==2
    assert fills[0]['executed_quantity'] > 0 and fills[1]['executed_quantity'] > 0
    assert len(ids)==len(set(ids)) and all(ids)
    entry_qty=next(float(e['executed_quantity']) for e in x.execution_ledger if e.get('event_type')=='ENTRY_FILLED')
    remaining=entry_qty-sum(float(e['executed_quantity']) for e in fills)
    assert abs(x.position.quantity-remaining)<1e-10 and remaining>0
    active=[o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS' and o.order_status in {'ACCEPTED','TRIGGERED','PARTIALLY_FILLED'}]
    assert active and all(abs(o.remaining_quantity-remaining)<1e-10 for o in active)
    assert abs(x._capital_measure()-x.execution_ledger[-1]['capital_after'])<1e-10



def test_stage04e_false_confirmation_negative_controls_detect_wrong_client_quantity_and_order_identity():
    x=make_sim()
    x.client_known_position_qty += .01
    report=verify_protection_reconciliation(x)
    assert report['client_current_confirmation_claim'] is True
    assert report['false_confirmation'] is True
    x=make_sim()
    sl=next(o for o in x.orders.values() if o.order_type=='STOP_LOSS')
    sl.position_id='stale-client-position'
    report=verify_protection_reconciliation(x)
    assert report['client_current_confirmation_claim'] is True
    assert report['false_confirmation'] is True

def test_stage04e_rejected_protection_is_unprotected_without_false_client_claim():
    p=TradePlan('rejected-protection',T.isoformat(),T.isoformat(),'LONG','MARKET',100.,.1,95.,110.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    x.submit_plan(p,at=T,accept_protection=False)
    report=verify_protection_reconciliation(x)
    assert report['exchange_protected'] is False
    assert report['client_current_confirmation_claim'] is False
    assert report['false_confirmation'] is False


def test_stage04e_stale_last_known_state_is_not_false_current_confirmation():
    x=make_sim()
    x.disconnect(T)
    report=verify_protection_reconciliation(x)
    assert report['state_freshness']=='STALE_LAST_KNOWN'
    assert report['client_current_confirmation_claim'] is False
    assert report['false_confirmation'] is False

