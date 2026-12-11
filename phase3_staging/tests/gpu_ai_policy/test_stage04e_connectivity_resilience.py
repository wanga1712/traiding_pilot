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
    event(x,1,100,liquidity_quantity=.04)
    event(x,2,100,liquidity_quantity=.04)
    ids=[e['execution_id'] for e in x.execution_ledger if e.get('execution_id')]
    assert len(ids)==len(set(ids))

