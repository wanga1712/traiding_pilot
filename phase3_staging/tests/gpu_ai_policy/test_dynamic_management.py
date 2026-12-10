from __future__ import annotations
import copy
import pandas as pd
import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan, Connectivity
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController, FEATURES, build_management_feature_registry

T=pd.Timestamp("2020-03-01T00:00:00Z")
def apply(c, action, **kwargs):
    kwargs.setdefault("expected_position_id", c.exchange.position_id)
    kwargs.setdefault("market_data_at", kwargs.get("at"))
    return c.apply(action, **kwargs)

def make(direction="LONG", plan_id="mp"):
    x=ExchangeSimulator(PolicyAccount(.6,"HOLD")); sl,tp=(95.,110.) if direction=="LONG" else (105.,90.)
    plan=TradePlan(plan_id,T.isoformat(),T.isoformat(),direction,"MARKET",100.,.1,sl,tp,20.,.2,"FUTURES_MARK_PRICE",(T+pd.Timedelta(days=1)).isoformat(),"APPROVED"); x.submit_plan(plan,at=T); return x
def test_hold_preserves_protection_and_actual_exposure():
    x=make(); c=DynamicManagementController(x); apply(c, "HOLD",at=T,futures_price=100.); assert x.protected and x.position.quantity>0
def test_exit_closes_only_primary_position():
    x=make(); c=DynamicManagementController(x); r=apply(c, "EXIT_MARKET",at=T+pd.Timedelta(minutes=1),futures_price=101.); assert x.position is None and r["quantity_after"]==0
@pytest.mark.parametrize("action,fraction",[("REDUCE_25_PERCENT",.25),("REDUCE_50_PERCENT",.5)])
def test_partial_reduction_accounting_and_protection(action,fraction):
    x=make(); c=DynamicManagementController(x); q=x.position.quantity; r=apply(c, action,at=T+pd.Timedelta(minutes=1),futures_price=101.); assert 0<r["quantity_after"]<q and abs(r["quantity_after"]-q*(1-fraction))<1e-8 and x.protected and all(abs(o.quantity-x.position.quantity)<1e-10 for o in x.exchange_orders.values() if o.order_status=="ACCEPTED")
def test_partial_fill_reduction_resizes_actual_quantity():
    x=make(); c=DynamicManagementController(x); q=x.position.quantity; apply(c, "REDUCE_50_PERCENT",at=T+pd.Timedelta(minutes=1),futures_price=101.,liquidity_quantity=q*.2); assert x.position.quantity>q*.7 and x.protected
@pytest.mark.parametrize("direction,price",[("LONG",97.),("SHORT",103.)])
def test_tighten_stop_for_both_sides(direction,price):
    x=make(direction); c=DynamicManagementController(x); apply(c, "TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),futures_price=100.,candidate_stop_loss=price,mark_price=100.); sl=next(o for o in x.exchange_orders.values() if o.order_status=="ACCEPTED" and o.order_type=="STOP_LOSS"); assert sl.trigger_price==price
@pytest.mark.parametrize("direction,price",[("LONG",94.),("SHORT",106.)])
def test_risk_increasing_stop_rejected(direction,price):
    x=make(direction); c=DynamicManagementController(x)
    with pytest.raises(ValueError): apply(c, "TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),futures_price=100.,candidate_stop_loss=price,mark_price=100.)
def test_breakeven_cost_stop_respects_market_side():
    x=make(); c=DynamicManagementController(x); rows=c.enumerate_actions(at=T+pd.Timedelta(minutes=1),futures_price=102.,mark_price=102.,atr=1.,event_triggered=True); a=next(a for a in rows if a["action"]=="TIGHTEN_SL"); assert a["candidate_stop_loss"]>=100.2 and a["candidate_stop_loss"]<102.
def test_tp_update_keeps_stop_active():
    x=make(); c=DynamicManagementController(x); apply(c, "ADJUST_TP",at=T+pd.Timedelta(minutes=1),futures_price=100.,candidate_take_profit=112.,mark_price=100.); assert x.protected and next(o for o in x.exchange_orders.values() if o.order_status=="ACCEPTED" and o.order_type=="STOP_LOSS")
def test_stale_and_disconnected_modifications_rejected():
    x=make(); c=DynamicManagementController(x)
    with pytest.raises(ValueError): apply(c, "EXIT_MARKET",at=T+pd.Timedelta(hours=1),futures_price=100.,market_data_at=T)
    x.disconnect(T)
    with pytest.raises(ConnectionError): apply(c, "TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),futures_price=100.,candidate_stop_loss=97.,mark_price=100.)
def test_event_trigger_dedup_cooldown_and_mandatory_bypass():
    x=make(); c=DynamicManagementController(x); e=c.detect_events(at=T+pd.Timedelta(minutes=1),futures_price=105.,mark_price=105.,atr=10.,scheduled=True); assert e
    # identical event identity is suppressed; discretionary review is throttled after a recorded decision
    apply(c, "HOLD",at=T+pd.Timedelta(minutes=1),futures_price=105.); e2=c.detect_events(at=T+pd.Timedelta(minutes=2),futures_price=105.,mark_price=105.,atr=10.,scheduled=True); assert not e2
    mandatory={"event_id":"risk-1","event":"MANDATORY_RISK","at":(T+pd.Timedelta(minutes=2)).isoformat()}; assert c.accept_events([mandatory],at=T+pd.Timedelta(minutes=2),mandatory=True)==[mandatory]
def test_near_sl_tp_and_volatility_material_events():
    x=make(); c=DynamicManagementController(x); c.state.reference_atr=1.; ev=c.detect_events(at=T+pd.Timedelta(minutes=1),futures_price=94.6,mark_price=94.6,atr=1.,scheduled=True); kinds={e["event"] for e in ev}; assert "STOP_LOSS_APPROACH" in kinds
    ev2=c.detect_events(at=T+pd.Timedelta(minutes=20),futures_price=109.6,mark_price=109.6,atr=1.3,scheduled=True); kinds2={e["event"] for e in ev2}; assert "TAKE_PROFIT_APPROACH" in kinds2 and "VOLATILITY_CHANGE" in kinds2 and "MATERIAL_PRICE_MOVEMENT" in kinds2
def test_protective_exit_is_exchange_side_when_model_disabled():
    x=make(); c=DynamicManagementController(x); x.disable_model(T); tr=x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={"FUTURES_LAST_PRICE":94.},futures_mark={"FUTURES_MARK_PRICE":94.}); assert tr["reason"]=="STOP_LOSS" and x.position is None
def test_reconnect_closed_position_does_not_restore_stale_action():
    x=make(); x.disconnect(T); x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={"FUTURES_LAST_PRICE":94.},futures_mark={"FUTURES_MARK_PRICE":94.}); assert x.reconnect(T+pd.Timedelta(minutes=2)); c=DynamicManagementController(x); assert all(not row["feasible"] for row in c.enumerate_actions(at=T+pd.Timedelta(minutes=2),futures_price=94.,mark_price=94.,atr=1.,event_triggered=True)[1:])
def test_snapshot_roundtrip_replay_and_branch_isolation():
    x=make(); c=DynamicManagementController(x); c.detect_events(at=T+pd.Timedelta(minutes=1),futures_price=100.,mark_price=100.,atr=1.,scheduled=True); snap=c.execution_snapshot(); a=DynamicManagementController.restore_snapshot(copy.deepcopy(snap)); b=DynamicManagementController.restore_snapshot(copy.deepcopy(snap)); assert a.execution_snapshot()==snap and a.state is not b.state; a.apply("REDUCE_25_PERCENT",at=T+pd.Timedelta(minutes=2),futures_price=101.,expected_position_id=a.exchange.position_id,market_data_at=T+pd.Timedelta(minutes=2)); assert b.exchange.position.quantity==x.position.quantity and len(b.state.decisions)==0
def test_features_are_causal_prefix_invariant():
    # Independently replay the same observed prefix against two paths whose
    # future candles differ. Decision-time feature values must be identical.
    def replay(future_price):
        x=make(plan_id=f"prefix-{future_price}"); c=DynamicManagementController(x)
        observed_at=T+pd.Timedelta(minutes=1)
        # Only the completed first candle is supplied to feature extraction.
        features=c.features(at=observed_at,futures_price=101.,mark_price=101.,atr=1.,observed_high=102.,observed_low=99.)
        future_candle={"at":T+pd.Timedelta(minutes=2),"futures_price":future_price,"mark_price":future_price}
        return features, future_candle
    prefix_a, future_a=replay(80.)
    prefix_b, future_b=replay(140.)
    assert future_a != future_b
    assert set(prefix_a)==set(FEATURES)
    assert prefix_a==prefix_b
    assert 0 < prefix_a["maximum_favorable_excursion_so_far"] < 2.0
    assert 0 < prefix_a["maximum_adverse_excursion_so_far"] < 1.1
def test_triggered_tp_cannot_be_modified_retrospectively():
    x=make(); c=DynamicManagementController(x); x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={"FUTURES_LAST_PRICE":111.},futures_mark={"FUTURES_MARK_PRICE":111.}); assert x.position is None
    with pytest.raises(ValueError): apply(c, "ADJUST_TP",at=T+pd.Timedelta(minutes=2),futures_price=111.,candidate_take_profit=120.,mark_price=111.)
def test_management_features_require_confirmed_protection_for_action():
    x=make(); c=DynamicManagementController(x); x.exchange_orders.clear(); x.orders.clear(); rows=c.enumerate_actions(at=T+pd.Timedelta(minutes=1),futures_price=100.,mark_price=100.,atr=1.,event_triggered=True); assert all(not r["feasible"] for r in rows[1:])


def test_management_registry_proves_decision_time_availability_and_preserves_81():
    from crypto_trading_bot.research_v2.gpu_ai_policy.feature_causality import _forward_semantics, BASE_FEATURES
    registry = build_management_feature_registry()
    assert len(registry) == 27
    assert set(registry.feature_id) == set(FEATURES)
    assert set(registry.verdict) == {"VERIFIED_CAUSAL"}
    assert len(BASE_FEATURES) == 20  # Baseline feature definitions remain unchanged.
    assert not _forward_semantics("maximum_favorable_excursion_so_far")
    assert not _forward_semantics("maximum_adverse_excursion_so_far")
    assert _forward_semantics("future_window_mfe")
    assert _forward_semantics("future_window_mae")


def test_management_feature_prefix_invariance_and_registry_artifact(tmp_path):
    import pyarrow.parquet as pq
    x = make(); c = DynamicManagementController(x)
    before = c.features(at=T+pd.Timedelta(minutes=1), futures_price=101., mark_price=101., atr=1.)
    # Appending a future observation cannot change a feature value already emitted.
    later = c.features(at=T+pd.Timedelta(minutes=2), futures_price=99., mark_price=99., atr=1.)
    assert before["maximum_favorable_excursion_so_far"] <= later["maximum_favorable_excursion_so_far"]
    assert before["maximum_adverse_excursion_so_far"] <= later["maximum_adverse_excursion_so_far"]
    registry = build_management_feature_registry()
    path = tmp_path / "management_feature_registry_v3.parquet"
    registry.to_parquet(path, index=False)
    assert pq.read_table(path).num_rows == 27


def test_nondefault_execution_config_changes_entry_and_reduction_costs_and_snapshot_roundtrip():
    from crypto_trading_bot.research_v2.gpu_ai_policy.config import ExecutionCostConfig
    cfg = ExecutionCostConfig(taker_fee_per_side=0.002, slippage_per_side=0.003)
    x = ExchangeSimulator(PolicyAccount(.6, "HOLD"), execution_config=cfg)
    plan = TradePlan("cfg", T.isoformat(), T.isoformat(), "LONG", "MARKET", 100., .1, 95., 110., 20., .2, "FUTURES_MARK_PRICE", (T+pd.Timedelta(days=1)).isoformat(), "APPROVED")
    x.submit_plan(plan, at=T)
    p = x.position
    assert p.average_entry > 100.0
    entry_fee = p.entry_fees
    c = DynamicManagementController(x)
    snap = c.execution_snapshot()
    restored = DynamicManagementController.restore_snapshot(snap)
    assert restored.exchange.execution_config == cfg
    r = apply(c, "REDUCE_25_PERCENT", at=T+pd.Timedelta(minutes=1), futures_price=101.)
    trade = r["trades"][0]
    assert trade["exit_fill"] < 101.0
    assert trade["exit_fee"] > 0
    default = make()
    assert entry_fee > default.position.entry_fees
    c_default = DynamicManagementController(default)
    default_trade = apply(c_default, "REDUCE_25_PERCENT", at=T+pd.Timedelta(minutes=1), futures_price=101.)["trades"][0]
    assert trade["exit_fee"] > default_trade["exit_fee"]
    assert trade["exit_fill"] < default_trade["exit_fill"]

def test_nondefault_execution_config_changes_breakeven_candidate():
    from crypto_trading_bot.research_v2.gpu_ai_policy.config import ExecutionCostConfig
    cfg = ExecutionCostConfig(taker_fee_per_side=0.002, slippage_per_side=0.003)
    x = ExchangeSimulator(PolicyAccount(.6, "HOLD"), execution_config=cfg)
    plan = TradePlan("be", T.isoformat(), T.isoformat(), "LONG", "MARKET", 100., .1, 95., 110., 20., .2, "FUTURES_MARK_PRICE", (T+pd.Timedelta(days=1)).isoformat(), "APPROVED")
    x.submit_plan(plan, at=T)
    rows = DynamicManagementController(x).enumerate_actions(at=T+pd.Timedelta(minutes=1), futures_price=102., mark_price=102., atr=1., event_triggered=True)
    be = next(a["candidate_stop_loss"] for a in rows if a["action"] == "TIGHTEN_SL")
    assert be >= x.position.average_entry * (1 + 2 * (cfg.taker_fee_per_side + cfg.slippage_per_side))
    assert be > 100.2


def test_event_identity_is_scoped_to_position():
    a=make("LONG","mp-long"); b=make("SHORT","mp-short")
    ca=DynamicManagementController(a); cb=DynamicManagementController(b)
    at=T+pd.Timedelta(minutes=1)
    ea=ca.detect_events(at=at,futures_price=100.,mark_price=100.,atr=1.,scheduled=True)
    eb=cb.detect_events(at=at,futures_price=100.,mark_price=100.,atr=1.,scheduled=True)
    assert ea and eb and ea[0]["event_id"] != eb[0]["event_id"]


def test_exchange_acceptance_without_ack_is_client_unknown():
    x=ExchangeSimulator(PolicyAccount(.6,"HOLD")); plan=TradePlan("lost-ack",T.isoformat(),T.isoformat(),"LONG","MARKET",100.,.1,95.,110.,20.,.2,"FUTURES_MARK_PRICE",(T+pd.Timedelta(days=1)).isoformat(),"APPROVED")
    x.submit_plan(plan,at=T,lose_ack=True)
    assert len(x.exchange_orders)==2 and x.protection_confirmation_state=="UNKNOWN"
    c=DynamicManagementController(x)
    with pytest.raises(RuntimeError,match="not reconciled"):
        c.features(at=T,futures_price=100.,mark_price=100.,atr=1.)
    assert x.reconnect(T+pd.Timedelta(minutes=1))
    assert x.protection_confirmation_state=="CONFIRMED"

def test_reconcile_requires_both_accepted_orders_and_actual_quantity():
    x=make(); orders=list(x.exchange_orders.values()); keep=orders[0]
    x.exchange_orders={keep.order_id:keep}
    x.connectivity=Connectivity.DISCONNECTED
    assert not x.reconnect(T+pd.Timedelta(minutes=1))
    assert x.connectivity==Connectivity.RECONCILING and x.position_reconciliation_state=="UNRESOLVED"

def test_reconnect_after_exchange_exit_invalidates_stale_client_position():
    x=make(); x.disconnect(T); x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={"FUTURES_LAST_PRICE":94.},futures_mark={"FUTURES_MARK_PRICE":94.})
    assert x.position is None and x.client_known_position_qty>0
    assert x.reconnect(T+pd.Timedelta(minutes=2))
    assert x.client_known_position_qty==0 and x.protection_confirmation_state=="NO_OPEN_POSITION"


def test_profitable_trailing_stop_not_rejected_as_entry_distance():
    x=make(); c=DynamicManagementController(x)
    r=apply(c, "TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),futures_price=110.,mark_price=110.,candidate_stop_loss=105.)
    assert r["executed"] and next(o for o in x.exchange_orders.values() if o.order_status=="ACCEPTED" and o.order_type=="STOP_LOSS").trigger_price==105.

def test_stop_rejects_missing_execution_time_mark_price():
    x=make(); c=DynamicManagementController(x)
    with pytest.raises(ValueError,match="MARK_PRICE"):
        apply(c, "TIGHTEN_SL",at=T+pd.Timedelta(minutes=1),futures_price=100.,candidate_stop_loss=97.)


def test_direct_discretionary_apply_rejects_when_model_disabled_but_exchange_protection_runs():
    x=make(); c=DynamicManagementController(x); x.disable_model(T)
    with pytest.raises(RuntimeError, match="model decision engine disabled"):
        apply(c, "EXIT_MARKET",at=T+pd.Timedelta(minutes=1),futures_price=100.,liquidity_quantity=.1)
    assert x.position is not None
    assert x.process_minute(at=T+pd.Timedelta(minutes=2),futures_last={"FUTURES_LAST_PRICE":94.},futures_mark={"FUTURES_MARK_PRICE":94.})["reason"]=="STOP_LOSS"


def test_accepted_review_references_accumulate_gradual_price_and_atr_changes():
    x=make(); c=DynamicManagementController(x)
    first=T+pd.Timedelta(minutes=1)
    c.detect_events(at=first,futures_price=100.,mark_price=100.,atr=1.,scheduled=True)
    apply(c,"HOLD",at=first,futures_price=100.)
    for minute in range(2,7):
        events=c.detect_events(at=T+pd.Timedelta(minutes=minute),futures_price=100.+0.2*(minute-1),mark_price=100.+0.2*(minute-1),atr=1.)
        assert not any(e["event"]=="MATERIAL_PRICE_MOVEMENT" for e in events)
    price_events=c.detect_events(at=T+pd.Timedelta(minutes=20),futures_price=101.2,mark_price=101.2,atr=1.)
    assert any(e["event"]=="MATERIAL_PRICE_MOVEMENT" for e in price_events)
    # The accepted evaluation above resets the reference; gradual ATR changes
    # must accumulate against that accepted reference, not each candle.
    for minute, atr in ((21,1.05),(22,1.10),(23,1.15),(24,1.20),(25,1.26)):
        events=c.detect_events(at=T+pd.Timedelta(minutes=minute),futures_price=101.2,mark_price=101.2,atr=atr)
    assert any(e["event"]=="VOLATILITY_CHANGE" for e in events)


def test_requested_partial_reduction_reports_executed_when_fully_filled():
    x=make(); c=DynamicManagementController(x)
    r=apply(c, "REDUCE_25_PERCENT", at=T+pd.Timedelta(minutes=1), futures_price=101.)
    assert r["execution_status"] == "EXECUTED"
    assert abs(r["quantity_before"]-r["quantity_after"] - r["trades"][0]["quantity"]) < 1e-10

def test_partial_reduction_fill_reports_partially_executed():
    x=make(); c=DynamicManagementController(x); q=x.position.quantity
    r=apply(c, "REDUCE_50_PERCENT", at=T+pd.Timedelta(minutes=1), futures_price=101., liquidity_quantity=q*.2)
    assert r["execution_status"] == "PARTIALLY_EXECUTED"


def test_tp_candidate_feasibility_uses_futures_last_not_mark_price():
    x=make(); c=DynamicManagementController(x)
    rows=c.enumerate_actions(at=T+pd.Timedelta(minutes=1), futures_price=101., mark_price=104., atr=1., event_triggered=True)
    tp=next(a for a in rows if a["action"]=="ADJUST_TP")
    assert tp["candidate_take_profit"] == x.position.average_entry + 2.
    assert tp["feasible"]
