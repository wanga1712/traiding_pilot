"""Frozen discretionary response validity contract for Stage 04E verification."""
from dataclasses import dataclass
import pandas as pd
from .protective_orders import Connectivity
@dataclass(frozen=True)
class ManagementRequest:
    requested_at: str
    expires_at: str
    market_data_at: str
    position_id: str
    plan_id: str
    protection_order_ids: tuple[str,...]
    stop_price: float
    risk_budget: float
    action: str='REDUCE_25_PERCENT'
def make_request(exchange,at):
    orders=tuple(sorted(o.order_id for o in exchange.exchange_orders.values() if o.order_status in {'ACCEPTED','TRIGGERED','PARTIALLY_FILLED'}))
    stop=next(o.trigger_price for o in exchange.exchange_orders.values() if o.order_type=='STOP_LOSS' and o.order_status in {'ACCEPTED','TRIGGERED','PARTIALLY_FILLED'})
    t=pd.Timestamp(at)
    return ManagementRequest(t.isoformat(),(t+pd.Timedelta(seconds=120)).isoformat(),t.isoformat(),exchange.position_id,exchange.trade_plan.plan_id,orders,float(stop),float(exchange.trade_plan.maximum_planned_loss_usdt))
def validate_request(exchange,request,at):
    t=pd.Timestamp(at)
    if t<pd.Timestamp(request.requested_at) or t>pd.Timestamp(request.expires_at):return 'EXPIRED_RESPONSE'
    observation=pd.Timestamp(request.market_data_at)
    if observation>t:return 'FUTURE_MARKET_OBSERVATION'
    if t-observation>pd.Timedelta(minutes=2):return 'STALE_MARKET_OBSERVATION'
    if not exchange.model_enabled:return 'MODEL_DISABLED'
    if exchange.position is None:return 'CLOSED_POSITION'
    if exchange.position_id!=request.position_id:return 'PREVIOUS_POSITION'
    if exchange.trade_plan is None or exchange.trade_plan.plan_id!=request.plan_id:return 'PREVIOUS_PLAN'
    if exchange.connectivity!=Connectivity.CONNECTED or exchange.position_reconciliation_state!='RECONCILED':return 'UNRESOLVED_RECONCILIATION'
    if exchange.protection_confirmation_state!='CONFIRMED':return 'UNCONFIRMED_PROTECTION'
    active=tuple(sorted(o.order_id for o in exchange.exchange_orders.values() if o.order_status in {'ACCEPTED','TRIGGERED','PARTIALLY_FILLED'}))
    if active!=request.protection_order_ids:return 'INVALIDATED_PROTECTION'
    stop=next((o.trigger_price for o in exchange.exchange_orders.values() if o.order_type=='STOP_LOSS' and o.order_status in {'ACCEPTED','TRIGGERED','PARTIALLY_FILLED'}),None)
    if stop is None or float(stop)!=request.stop_price:return 'INVALIDATED_PROTECTION'
    if float(exchange.trade_plan.maximum_planned_loss_usdt)>request.risk_budget:return 'INCREASED_RISK_BUDGET'
    return 'VALID'
