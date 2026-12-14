from __future__ import annotations
import copy
import pandas as pd
import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan, Connectivity, OrderStatus

T=pd.Timestamp('2020-03-01T00:00:00Z')
def make_plan(direction='LONG', *, sl=95., tp=110., qty=.1, plan_id='p1'):
    entry=100.
    return TradePlan(plan_id,T.isoformat(),T.isoformat(),direction,'MARKET',entry,qty,sl,tp,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=1)).isoformat(),'APPROVED')
def sim(direction='LONG', **kwargs):
    a=PolicyAccount(.6,'HOLD'); x=ExchangeSimulator(a); x.submit_plan(make_plan(direction,**kwargs),at=T); return x
def bar(x, minute, last, mark=None, **kw):
    mark=last if mark is None else mark
    return x.process_minute(at=T+pd.Timedelta(minutes=minute),futures_last={'FUTURES_LAST_PRICE':last},futures_mark={'FUTURES_MARK_PRICE':mark},**kw)

def test_01_long_stop_executes():
    x=sim(); tr=bar(x,1,94); assert tr['reason']=='STOP_LOSS' and x.position is None and tr['gross_pnl']<0

def test_02_short_stop_executes():
    x=sim('SHORT',sl=105,tp=90); tr=bar(x,1,106); assert tr['reason']=='STOP_LOSS' and x.position is None and tr['gross_pnl']<0

def test_03_long_take_profit_executes():
    x=sim(); tr=bar(x,1,111); assert tr['reason']=='TAKE_PROFIT' and tr['gross_pnl']>0

def test_04_short_take_profit_executes():
    x=sim('SHORT',sl=105,tp=90); tr=bar(x,1,89); assert tr['reason']=='TAKE_PROFIT' and tr['gross_pnl']>0

def test_05_stop_executes_when_ai_disabled():
    x=sim(); x.disable_model(T); assert bar(x,1,94)['reason']=='STOP_LOSS'

def test_06_tp_executes_when_ai_disabled():
    x=sim(); x.disable_model(T); assert bar(x,1,111)['reason']=='TAKE_PROFIT'

def test_07_stop_executes_when_client_disconnected():
    x=sim(); x.disconnect(T); assert bar(x,1,94)['reason']=='STOP_LOSS'

def test_08_tp_executes_when_client_disconnected():
    x=sim(); x.disconnect(T); assert bar(x,1,111)['reason']=='TAKE_PROFIT'

def test_09_gap_stop_fills_at_market_not_trigger():
    x=sim(); tr=bar(x,1,90); e=next(e for e in x.events if e['event']=='PROTECTIVE_ORDER_FILLED'); assert e['execution_price']<95 and e['execution_price']!=95 and e['slippage']>0

def test_10_sl_tp_same_minute_ambiguous_conservative_stop():
    x=sim(); sl=next(o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS'); tp=next(o for o in x.exchange_orders.values() if o.order_type=='TAKE_PROFIT'); sl.trigger_price=105; tp.trigger_price=95
    tr=bar(x,1,100); assert tr['reason']=='STOP_LOSS' and x.ambiguous_count==1

def test_11_liquidation_precedes_protection_when_both_touched():
    x=sim(); p=x.position; liq=p.liquidation_price(.004,.0005); tr=bar(x,1,liq-1); assert tr['reason']=='LIQUIDATED' and x.liquidation_count==1

def test_12_partial_entry_fill_protection_matches_actual_quantity():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); p=x.submit_plan(make_plan(qty=.2),at=T,filled_quantity=.1); assert abs(p.quantity-.1)<3e-5 and x.protected and all(o.quantity==p.quantity for o in x.exchange_orders.values())

def test_13_protection_rejection_detected():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.submit_plan(make_plan(),at=T,accept_protection=False); assert x.position is not None and not x.protected and sum(o.order_status=='REJECTED' for o in x.orders.values())==2

def test_14_ack_lost_between_entry_and_confirmation_unknown():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.submit_plan(make_plan(),at=T,lose_ack=True); assert x.connectivity==Connectivity.DISCONNECTED and x.protected and set(x.client_known.values())=={'UNKNOWN'}

def test_15_partial_reduce_resizes_sibling():
    x=sim(); bar(x,1,100,liquidity_quantity=.04); assert x.position.quantity<.1 and all(o.quantity==x.position.quantity for o in x.exchange_orders.values() if o.order_status=='ACCEPTED')

def test_16_exit_cancels_sibling_order():
    x=sim(); bar(x,1,94); assert all(o.order_status in {'FILLED','CANCELLED'} for o in x.exchange_orders.values())

def test_17_reduce_only_does_not_reverse_position():
    x=sim(); bar(x,1,94,liquidity_quantity=1); assert x.position is None and x.account.futures.hedge is None

def test_18_tighten_long_stop():
    x=sim(); assert x.update_protection('TIGHTEN_SL',at=T+pd.Timedelta(minutes=1),price=97,mark_price=100); assert next(o for o in x.exchange_orders.values() if o.order_status=='ACCEPTED' and o.order_type=='STOP_LOSS').trigger_price==97

def test_19_tighten_short_stop():
    x=sim('SHORT',sl=105,tp=90); assert x.update_protection('TIGHTEN_SL',at=T+pd.Timedelta(minutes=1),price=103,mark_price=100)

def test_20_reject_risk_increasing_stop():
    x=sim(); before=len(x.events)
    with pytest.raises(ValueError): x.update_protection('TIGHTEN_SL',at=T,price=94,mark_price=100)
    assert len(x.events)==before

def test_21_failed_replacement_preserves_old_order():
    x=sim(); old=next(o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS'); assert not x.update_protection('TIGHTEN_SL',at=T,price=97,mark_price=100,accept=False); assert old.order_status=='ACCEPTED' and x.protected

def test_22_reconnect_reconciles_execution_history():
    x=sim(); x.disconnect(T); bar(x,1,94); assert x.reconnect(T+pd.Timedelta(minutes=2)); assert x.connectivity==Connectivity.CONNECTED and x.position is None

def test_23_duplicate_submission_is_idempotent():
    x=sim(); n=len(x.exchange_orders); free=x.account.futures.free_collateral; x.submit_plan(make_plan(),at=T); assert len(x.exchange_orders)==n and abs(x.position.quantity-.0999800039992)<1e-12 and x.account.futures.free_collateral==free

def test_24_snapshot_restore_active_protection():
    x=sim(); snap=x.execution_snapshot(); y=ExchangeSimulator.restore_snapshot(copy.deepcopy(x.account),snap); assert y.protected and y.execution_snapshot()==snap

def test_25_branch_execution_has_independent_orders():
    x=sim(); y=ExchangeSimulator.restore_snapshot(copy.deepcopy(x.account),x.execution_snapshot()); bar(x,1,94); assert y.position is not None and y.protected and x.position is None

def test_26_accounting_reconciles_stop():
    x=sim(); initial=x.account.futures.equity(x.position.average_entry); tr=bar(x,1,94); terminal=x.account.futures.equity(94); residual=initial+tr['gross_pnl']-tr['exit_fee']-terminal; assert abs(residual)<1e-8

def test_27_accounting_reconciles_take_profit():
    x=sim(); initial=x.account.futures.equity(x.position.average_entry); tr=bar(x,1,111); terminal=x.account.futures.equity(111); residual=initial+tr['gross_pnl']-tr['exit_fee']-terminal; assert abs(residual)<1e-8

def test_28_missing_trigger_source_is_unsupported():
    x=sim(); x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={'FUTURES_LAST_PRICE':94},futures_mark={}); assert x.unsupported and x.position is not None

def test_29_confirmation_state_distinguishes_exchange_acceptance_from_client_ack():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.submit_plan(make_plan(),at=T,lose_ack=True)
    assert x.protected and x.protection_confirmation_state=='UNKNOWN'
    assert x.reconnect(T+pd.Timedelta(minutes=1))
    assert x.protection_confirmation_state=='CONFIRMED'

def test_30_unprotected_exposure_and_marked_loss_are_measured():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.submit_plan(make_plan(),at=T,accept_protection=False)
    bar(x,1,90,mark=90); bar(x,3,90,mark=90)
    assert x.unprotected_exposure_seconds==120
    assert x.maximum_unprotected_notional>0 and x.resulting_unprotected_loss>0
    assert x.protection_confirmation_state=='REJECTED'


def test_relative_plan_is_decision_time_fixed_but_protection_uses_actual_fill():
    plan=make_plan(plan_id='causal-relative')
    plan=TradePlan(**{**plan.__dict__,
        'decision_reference_price':100.,
        'stop_distance_atr':1.,
        'take_profit_distance_atr':2.,
        'decision_time_atr':5.})
    frozen=(plan.initial_stop_loss,plan.initial_take_profit,plan.stop_distance_atr,plan.take_profit_distance_atr,plan.decision_time_atr)
    a=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    b=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    a.submit_plan(plan,at=T,entry_fill=100.)
    b.submit_plan(plan,at=T,entry_fill=102.)
    assert frozen==(plan.initial_stop_loss,plan.initial_take_profit,plan.stop_distance_atr,plan.take_profit_distance_atr,plan.decision_time_atr)
    sl_a=next(o.trigger_price for o in a.exchange_orders.values() if o.order_type=='STOP_LOSS')
    sl_b=next(o.trigger_price for o in b.exchange_orders.values() if o.order_type=='STOP_LOSS')
    tp_a=next(o.trigger_price for o in a.exchange_orders.values() if o.order_type=='TAKE_PROFIT')
    tp_b=next(o.trigger_price for o in b.exchange_orders.values() if o.order_type=='TAKE_PROFIT')
    assert sl_a==pytest.approx(a.position.average_entry-5.)
    assert tp_a==pytest.approx(a.position.average_entry+10.)
    assert sl_b==pytest.approx(b.position.average_entry-5.)
    assert tp_b==pytest.approx(b.position.average_entry+10.)
    assert sl_a!=sl_b and tp_a!=tp_b

def test_trade_plan_rejects_submission_before_available_at():
    plan=make_plan()
    plan=TradePlan(**{**plan.__dict__,'available_at':(T+pd.Timedelta(minutes=1)).isoformat()})
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    with pytest.raises(ValueError,match='not available'):
        x.submit_plan(plan,at=T)
    assert x.position is None and not x.orders

def test_trade_plan_rejects_submission_after_expiration():
    plan=make_plan()
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    with pytest.raises(ValueError,match='expired'):
        x.submit_plan(plan,at=T+pd.Timedelta(hours=2))
    assert x.position is None and not x.orders

def test_actual_fill_risk_rejection_has_reconciled_capital_ledger():
    from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
    plan=make_plan(plan_id='fill-risk-reject',qty=1.)
    plan=TradePlan(**{**plan.__dict__,
        'maximum_planned_loss_usdt':.17,
        'decision_reference_price':100.,
        'stop_distance_atr':.01,
        'take_profit_distance_atr':.02,
        'decision_time_atr':1.})
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    with pytest.raises(ValueError,match='actual fill exceeds'):
        x.submit_plan(plan,at=T,entry_fill=200.)
    measured=measure_safety_evidence(x)
    assert measured['capital_ledger_coverage']=='PASS'
    assert measured['unexplained_capital_delta_count']==0
    assert measured['external_recapitalization_count']==0
    entry=next(e for e in x.execution_ledger if e['event_type']=='ENTRY_FILLED')
    unwind=next(e for e in x.execution_ledger if e['event_type']=='ENTRY_UNWIND_FILLED')
    assert entry['executed_quantity']>0 and unwind['executed_quantity']>0
    assert entry['execution_id'] and unwind['execution_id'] and entry['execution_id']!=unwind['execution_id']
    assert entry['fee']>0 and unwind['fee']>0 and 'realized_pnl' in unwind
    assert x.position is None
    assert abs(x.execution_ledger[-1]['capital_delta_residual'])<1e-8



def test_new_incompatible_plan_cannot_replace_open_primary():
    x=sim()
    other=make_plan(plan_id='different')
    qty=x.position.quantity; free=x.account.futures.free_collateral
    with pytest.raises(RuntimeError,match='open PRIMARY'):
        x.submit_plan(other,at=T)
    assert x.position.quantity==qty and x.account.futures.free_collateral==free
    assert len([e for e in x.events if e['event']=='ENTRY_FILLED'])==1

def test_previous_plan_retry_after_newer_plan_does_not_reopen():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    first=make_plan(plan_id='first')
    x.submit_plan(first,at=T)
    bar(x,1,94)
    newer=make_plan(plan_id='newer')
    x.submit_plan(newer,at=T+pd.Timedelta(minutes=2))
    q=x.position.quantity; free=x.account.futures.free_collateral
    assert x.submit_plan(first,at=T+pd.Timedelta(minutes=3)) is None
    assert x.trade_plan.plan_id=='newer' and x.position.quantity==q
    assert x.account.futures.free_collateral==free
    assert len([e for e in x.events if e['event']=='ENTRY_FILLED'])==2

def test_same_plan_retry_after_protective_exit_is_suppressed():
    x=sim()
    bar(x,1,94)
    assert x.position is None
    free=x.account.futures.free_collateral
    assert x.submit_plan(make_plan(),at=T+pd.Timedelta(minutes=2)) is None
    assert x.position is None and x.account.futures.free_collateral==free
    assert len([e for e in x.events if e['event']=='ENTRY_FILLED'])==1

def test_lost_ack_retry_after_reconnect_is_suppressed():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    p=make_plan()
    x.submit_plan(p,at=T,lose_ack=True)
    qty=x.position.quantity; free=x.account.futures.free_collateral
    assert x.reconnect(T+pd.Timedelta(minutes=1))
    assert x.submit_plan(p,at=T+pd.Timedelta(minutes=2)) is x.position
    assert x.position.quantity==qty and x.account.futures.free_collateral==free
    assert len([e for e in x.events if e['event']=='ENTRY_FILLED'])==1

def test_partial_entry_retry_preserves_actual_exposure():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    p=make_plan(qty=.2)
    x.submit_plan(p,at=T,filled_quantity=.1)
    qty=x.position.quantity; free=x.account.futures.free_collateral
    x.submit_plan(p,at=T)
    assert x.position.quantity==qty and x.account.futures.free_collateral==free
    assert len([e for e in x.events if e['event']=='ENTRY_PARTIALLY_FILLED'])==1

def test_reused_plan_identity_with_changed_payload_is_rejected():
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    x.submit_plan(make_plan(),at=T)
    changed=make_plan()
    changed=TradePlan(**{**changed.__dict__,'requested_quantity':.05})
    with pytest.raises(ValueError,match='different plan content'):
        x.submit_plan(changed,at=T+pd.Timedelta(minutes=1))
    assert len([e for e in x.events if e['event']=='ENTRY_FILLED'])==1


def test_v3_snapshot_preserves_mutable_execution_state_and_continuation():
    x=sim(); x.disable_model(T); x.disconnect(T)
    x.unsupported=True; x.ambiguous_count=3; x.liquidation_count=2
    x.position_reconciliation_state="UNKNOWN"
    x.plan_identity_records["prior-plan"]="abc123"
    snap=x.execution_snapshot()
    y=ExchangeSimulator.restore_snapshot(None,copy.deepcopy(snap))
    assert y.execution_snapshot()==snap
    # Exchange-side protective execution continues identically without a client.
    tx=bar(x,1,94); ty=bar(y,1,94)
    assert tx==ty and x.account.trades==y.account.trades
    assert x.events==y.events and x.position is y.position is None

def test_v3_restore_rejects_unrelated_external_account():
    x=sim(); snap=x.execution_snapshot()
    unrelated=PolicyAccount(.4,"HOLD")
    with pytest.raises(ValueError,match="does not match snapshot"):
        ExchangeSimulator.restore_snapshot(unrelated,snap)

def test_v3_snapshot_deep_copies_mutable_event_and_order_state():
    x=sim(); before_events=copy.deepcopy(x.events); before_client=copy.deepcopy(x.client_known); snap=x.execution_snapshot()
    snap["events"].append({"event":"mutated"})
    snap["client_known_order_state"].clear()
    snap["protective_orders"][0]["quantity"]=999
    assert x.events==before_events and x.client_known==before_client and all(o.quantity!=999 for o in x.orders.values())


def test_triggered_stop_remains_executable_after_zero_liquidity_and_reversal():
    x=sim(); bar(x,1,94,liquidity_quantity=0)
    sl=next(o for o in x.exchange_orders.values() if o.order_type=="STOP_LOSS")
    assert sl.order_status==OrderStatus.TRIGGERED.value and sl.triggered_quantity>0 and sl.executed_quantity==0 and sl.remaining_quantity==pytest.approx(sl.quantity)
    tr=bar(x,2,100,liquidity_quantity=.1)
    assert tr["reason"]=="STOP_LOSS" and x.position is None and sl.order_status==OrderStatus.FILLED.value and sl.executed_quantity>0 and sl.remaining_quantity==pytest.approx(0)

def test_partial_protective_fill_tracks_remaining_and_resizes_sibling():
    x=sim(); initial=x.position.quantity; tr=bar(x,1,94,liquidity_quantity=.04)
    sl=next(o for o in x.exchange_orders.values() if o.order_type=="STOP_LOSS")
    tp=next(o for o in x.exchange_orders.values() if o.order_type=="TAKE_PROFIT")
    assert tr["reason"]=="STOP_LOSS" and 0<tr["quantity"]<initial
    assert sl.order_status==OrderStatus.PARTIALLY_FILLED.value
    assert sl.executed_quantity==pytest.approx(tr["quantity"]) and sl.remaining_quantity==pytest.approx(x.position.quantity)
    assert tp.order_status==OrderStatus.ACCEPTED.value and tp.quantity==pytest.approx(x.position.quantity)
    bar(x,2,100,liquidity_quantity=1)
    assert x.position is None and sl.order_status==OrderStatus.FILLED.value and tp.order_status==OrderStatus.CANCELLED.value
    assert sl.executed_quantity<=initial+1e-10

def test_triggered_partial_order_does_not_repeat_after_sibling_exit():
    x=sim(); bar(x,1,94,liquidity_quantity=.04)
    sl=next(o for o in x.exchange_orders.values() if o.order_type=="STOP_LOSS")
    qty=sl.executed_quantity
    # The already accepted sibling cannot execute enough exposure twice; the triggered stop wins on next event.
    bar(x,2,100,liquidity_quantity=1)
    assert x.position is None and sl.executed_quantity>=qty and sl.remaining_quantity==pytest.approx(0)
    assert all(o.order_status in {OrderStatus.FILLED.value,OrderStatus.CANCELLED.value} for o in x.exchange_orders.values())


def test_profitable_long_trailing_stop_uses_directional_downside_risk():
    x=sim(); assert x.update_protection("TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),price=105,mark_price=110)
    sl=next(o for o in x.exchange_orders.values() if o.order_status=="ACCEPTED" and o.order_type=="STOP_LOSS")
    assert sl.trigger_price==105

def test_stop_replacement_requires_genuine_current_mark_price():
    x=sim()
    with pytest.raises(ValueError,match="MARK_PRICE"):
        x.update_protection("TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),price=97)


def test_partial_protective_stop_fill_preserves_triggered_remaining_quantity():
    x=sim(); tr=bar(x,1,94,liquidity_quantity=.04)
    stop=next(o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS')
    assert tr['reason']=='STOP_LOSS'
    assert stop.order_status==OrderStatus.PARTIALLY_FILLED.value
    assert stop.triggered_quantity==pytest.approx(.09998000399920016)
    assert stop.executed_quantity==pytest.approx(.04)
    assert stop.remaining_quantity==pytest.approx(stop.triggered_quantity-.04)
    assert x.position is not None and x.position.quantity==pytest.approx(stop.remaining_quantity)
    assert x.protected
    sibling_tp=next(o for o in x.exchange_orders.values() if o.order_type=="TAKE_PROFIT" and o.order_status==OrderStatus.ACCEPTED.value)
    assert sibling_tp.quantity==pytest.approx(x.position.quantity)
    assert sibling_tp.remaining_quantity==pytest.approx(x.position.quantity)

def test_funding_settlement_is_idempotent_and_conflicts_are_rejected():
    x=sim(); bar(x,1,100,funding_rate=.001,funding_settlement_id='binance:2020-03-01T00:00:00Z')
    before=x.account.futures.free_collateral
    bar(x,2,100,funding_rate=.001,funding_settlement_id='binance:2020-03-01T00:00:00Z')
    assert x.account.futures.free_collateral==before
    assert x.duplicate_funding_delivery_count==1
    event_count=len(x.events); market_ids=set(x.processed_market_event_ids)
    with pytest.raises(ValueError,match='conflicting duplicate funding'):
        bar(x,3,101,funding_rate=.002,funding_settlement_id='binance:2020-03-01T00:00:00Z')
    assert len(x.events)==event_count
    assert x.processed_market_event_ids==market_ids

def test_funding_idempotency_survives_serialized_snapshot_restore():
    x=sim(); bar(x,1,100,funding_rate=-.001,funding_settlement_id='funding-1')
    before=x.account.futures.free_collateral
    snap=x.execution_snapshot(); y=ExchangeSimulator.restore_snapshot(None,snap)
    bar(y,2,100,funding_rate=-.001,funding_settlement_id='funding-1')
    assert y.account.futures.free_collateral==before
    assert y.duplicate_funding_delivery_count==1
    assert y.processed_funding_payloads==x.processed_funding_payloads


def test_negative_control_detects_unjournaled_capital_injection_on_live_simulator():
    from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
    x=sim()
    x.account.spot.cash += 10.0  # Deliberately omit the capital movement journal event.
    result=measure_safety_evidence(x)
    assert result["unexplained_capital_delta_count"] >= 1
    assert result["external_recapitalization_count"] >= 1
    assert result["capital_ledger_coverage"] == "FAIL"


def test_negative_control_detects_false_client_protection_claim_on_live_simulator():
    from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import verify_protection_reconciliation
    x=sim()
    tp=next(o for o in x.exchange_orders.values() if o.order_type=="TAKE_PROFIT")
    del x.exchange_orders[tp.order_id]  # Client still claims both acknowledged orders exist.
    result=verify_protection_reconciliation(x)
    assert result["client_current_confirmation_claim"] is True
    assert result["client_confirmed"] is False
    assert result["exchange_protected"] is False
    assert result["false_confirmation"] is True

def test_market_event_replay_is_economically_idempotent_after_restore():
    x=sim(); bar(x,1,100,funding_rate=.001,funding_settlement_id="funding-stable",market_event_id="market-stable")
    snap=x.execution_snapshot(); y=ExchangeSimulator.restore_snapshot(None,copy.deepcopy(snap))
    before=(y.account.futures.free_collateral,len(y.events),len(y.execution_ledger),y.last_market_at)
    assert bar(y,1,100,funding_rate=.001,funding_settlement_id="funding-stable",market_event_id="market-stable") is None
    assert (y.account.futures.free_collateral,len(y.events),len(y.execution_ledger),y.last_market_at)==before

def test_conflicting_market_event_payload_is_rejected_without_mutation():
    x=sim(); bar(x,1,100,market_event_id="market-stable")
    before=(x.account.futures.free_collateral,len(x.events),len(x.execution_ledger))
    with pytest.raises(ValueError,match="conflicting duplicate market event payload"):
        bar(x,1,101,market_event_id="market-stable")
    assert (x.account.futures.free_collateral,len(x.events),len(x.execution_ledger))==before

def test_legitimate_partial_protective_fills_have_distinct_execution_ids():
    x=sim(); bar(x,1,94,liquidity_quantity=.04); bar(x,2,100,liquidity_quantity=.02)
    fills=[e for e in x.execution_ledger if e.get("event_type")=="PROTECTIVE_ORDER_FILLED"]
    ids=[e.get("execution_id") for e in fills]
    assert len(fills)==2 and all(ids) and len(set(ids))==2
    assert sum(float(e["executed_quantity"]) for e in fills)==pytest.approx(.06)

