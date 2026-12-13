from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from typing import Any, Mapping

import pandas as pd

from .protective_orders import Connectivity, ExchangeSimulator, OrderStatus, directional_downside_risk
from .feature_causality import feature_record
from .config import ExecutionCostConfig, FROZEN_EXECUTION_COSTS

ACTIONS = ("HOLD", "EXIT_MARKET", "REDUCE_25_PERCENT", "REDUCE_50_PERCENT", "TIGHTEN_SL", "ADJUST_TP")
EVENTS = ("SCHEDULED_HOURLY_REVIEW", "STOP_LOSS_APPROACH", "TAKE_PROFIT_APPROACH", "VOLATILITY_CHANGE", "PROFIT_GIVEBACK", "MATERIAL_PRICE_MOVEMENT", "POSITION_STATE_CHANGED", "PROTECTION_STATE_CHANGED", "CONNECTIVITY_RESTORED")
FEATURES = ("entry_price", "current_futures_price", "current_mark_price", "initial_stop_loss", "current_stop_loss", "initial_take_profit", "current_take_profit", "distance_to_stop_loss", "distance_to_take_profit", "distance_to_stop_loss_atr", "distance_to_take_profit_atr", "initial_planned_loss", "remaining_planned_loss", "current_unrealized_pnl", "current_unrealized_pnl_fraction", "realized_position_pnl", "holding_duration", "maximum_favorable_excursion_so_far", "maximum_adverse_excursion_so_far", "profit_giveback_so_far", "current_reward_to_risk_ratio", "stop_loss_update_count", "take_profit_update_count", "position_reduction_count", "time_since_last_management_decision", "protection_status", "connectivity_status")

def build_management_feature_registry() -> pd.DataFrame:
    """Registry for decision-time management state, separate from V2's 81 model inputs."""
    rows = [feature_record(
        name,
        feature_family="TRADE_PLAN_MANAGEMENT",
        source_file="dynamic_management.py",
        source_function="DynamicManagementController.features",
        source_timeframe="event_time",
        availability_rule="position, accepted protective orders, and completed market observations available_at <= decision_at",
        confirmation_delay="0; event data must be complete through decision_at",
        demonstrated=True,
    ) for name in FEATURES]
    return pd.DataFrame(rows)


@dataclass
class ManagementState:
    last_event_by_type: dict[str, str] = field(default_factory=dict)
    seen_event_ids: set[str] = field(default_factory=set)
    last_decision_at: str | None = None
    last_evaluation_price: float | None = None
    reference_atr: float | None = None
    max_favorable: float = 0.0
    max_adverse: float = 0.0
    max_unrealized_pnl: float = 0.0
    stop_updates: int = 0
    tp_updates: int = 0
    reductions: int = 0
    realized_pnl: float = 0.0
    original_quantity: float = 0.0
    generated_events: list[dict[str, Any]] = field(default_factory=list)
    suppressed_events: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)

    def snapshot(self) -> dict[str, Any]:
        return {"schema_version":"DYNAMIC_MANAGEMENT_STATE_V3", **{k:deepcopy(v) for k,v in vars(self).items()}}
    @classmethod
    def restore(cls, snap: Mapping[str, Any]) -> "ManagementState":
        if snap.get("schema_version") != "DYNAMIC_MANAGEMENT_STATE_V3": raise ValueError("unsupported management state")
        allowed={"schema_version", *cls.__dataclass_fields__.keys()}
        if set(snap)!=allowed: raise ValueError("management state schema mismatch")
        d={k:deepcopy(v) for k,v in snap.items() if k!="schema_version"}
        d["seen_event_ids"]=set(d["seen_event_ids"])
        return cls(**d)

@dataclass(frozen=True)
class ManagementAction:
    action: str
    candidate_stop_loss: float | None = None
    candidate_take_profit: float | None = None

class DynamicManagementController:
    """Decision-causal management controller; exchange order processing stays in Stage04C."""
    def __init__(self, exchange: ExchangeSimulator, state: ManagementState | None = None, execution_config: ExecutionCostConfig | None = None):
        self.exchange=exchange; self.state=state or ManagementState()
        self.execution_config=execution_config or exchange.execution_config
        if self.execution_config != exchange.execution_config:
            raise ValueError("management and exchange execution configurations must match")
        if exchange.position is not None and not self.state.original_quantity: self.state.original_quantity=exchange.position.quantity

    def _orders(self):
        # Feature extraction sees only protective orders acknowledged to the client.
        if self.exchange.connectivity!=Connectivity.CONNECTED or self.exchange.position_reconciliation_state!="RECONCILED": return None,None
        active=[o for o in self.exchange.orders.values() if o.order_status==OrderStatus.ACCEPTED.value and self.exchange.client_known.get(o.order_id)==OrderStatus.ACCEPTED.value and o.position_id==self.exchange.position_id]
        return next((o for o in active if o.order_type=="STOP_LOSS"),None), next((o for o in active if o.order_type=="TAKE_PROFIT"),None)

    def features(self, *, at, futures_price: float, mark_price: float, atr: float, observed_high: float | None = None, observed_low: float | None = None) -> dict[str, Any]:
        p=self.exchange.position; plan=self.exchange.trade_plan
        if self.exchange.connectivity!=Connectivity.CONNECTED or self.exchange.position_reconciliation_state!="RECONCILED":
            raise RuntimeError("client state is not reconciled for discretionary feature extraction")
        if p is None or plan is None or abs(float(p.quantity)-self.exchange.client_known_position_qty)>1e-10:
            raise ValueError("management features require a client-known open planned position")
        if atr<=0 or not all(math.isfinite(x) for x in (futures_price,mark_price,atr)): raise ValueError("stale or invalid price/ATR")
        sl,tp=self._orders()
        prot=self.exchange.protection_confirmation_state
        side=p.side; entry=float(p.average_entry); qty=float(p.quantity)
        unreal=float(p.unrealized(futures_price)); stop=math.nan if sl is None else float(sl.trigger_price); target=math.nan if tp is None else float(tp.trigger_price)
        hi=float(futures_price if observed_high is None else observed_high); lo=float(futures_price if observed_low is None else observed_low)
        if hi < lo or lo <= 0 or not math.isfinite(hi+lo): raise ValueError("invalid completed-candle excursion prices")
        favorable=max(0.0,((hi if side>0 else lo)-entry)*side); adverse=max(0.0,(entry-(lo if side>0 else hi))*side)
        best_unrealized=max(0.0,(hi-entry)*qty) if side>0 else max(0.0,(entry-lo)*qty)
        self.state.max_favorable=max(self.state.max_favorable,favorable); self.state.max_adverse=max(self.state.max_adverse,adverse); self.state.max_unrealized_pnl=max(self.state.max_unrealized_pnl,best_unrealized)
        held=max(0.0,(pd.Timestamp(at)-pd.Timestamp(p.entry_time)).total_seconds()/3600)
        last_decision=None if self.state.last_decision_at is None else pd.Timestamp(self.state.last_decision_at)
        since=math.inf if last_decision is None else max(0.0,(pd.Timestamp(at)-last_decision).total_seconds()/60)
        remaining_downside=0.0 if math.isnan(stop) else max(0.0,(float(mark_price)-stop)*qty*side)
        remain_loss=remaining_downside+float(mark_price)*qty*2*(self.execution_config.taker_fee_per_side+self.execution_config.slippage_per_side)
        initial_risk=max(1e-12,abs(entry-float(plan.initial_stop_loss))*float(self.state.original_quantity or qty)+entry*float(self.state.original_quantity or qty)*2*(self.execution_config.taker_fee_per_side+self.execution_config.slippage_per_side))
        sl_distance=(float(mark_price)-stop)*side if not math.isnan(stop) else math.nan
        tp_distance=(target-float(futures_price))*side if not math.isnan(target) else math.nan
        return {"entry_price":entry,"current_futures_price":float(futures_price),"current_mark_price":float(mark_price),"initial_stop_loss":float(plan.initial_stop_loss),"current_stop_loss":stop,"initial_take_profit":float(plan.initial_take_profit),"current_take_profit":target,"distance_to_stop_loss":sl_distance,"distance_to_take_profit":tp_distance,"distance_to_stop_loss_atr":sl_distance/atr,"distance_to_take_profit_atr":tp_distance/atr,"initial_planned_loss":initial_risk,"remaining_planned_loss":remain_loss,"current_unrealized_pnl":unreal,"current_unrealized_pnl_fraction":unreal/max(1e-12,entry*qty),"realized_position_pnl":self.state.realized_pnl,"holding_duration":held,"maximum_favorable_excursion_so_far":self.state.max_favorable,"maximum_adverse_excursion_so_far":self.state.max_adverse,"profit_giveback_so_far":max(0.0,self.state.max_unrealized_pnl-unreal),"current_reward_to_risk_ratio":unreal/max(1e-12,remain_loss),"stop_loss_update_count":self.state.stop_updates,"take_profit_update_count":self.state.tp_updates,"position_reduction_count":self.state.reductions,"time_since_last_management_decision":since,"protection_status":prot,"connectivity_status":self.exchange.connectivity.value}

    def detect_events(self, *, at, futures_price: float, mark_price: float, atr: float, observed_high: float | None = None, observed_low: float | None = None, scheduled=False, position_state_changed=False, protection_state_changed=False, connectivity_restored=False) -> list[dict[str, Any]]:
        f=self.features(at=at,futures_price=futures_price,mark_price=mark_price,atr=atr,observed_high=observed_high,observed_low=observed_low); generated=[]
        def add(kind, detail=None):
            ts=pd.Timestamp(at).isoformat(); raw=f"{getattr(self.exchange.trade_plan, 'plan_id', self.exchange.position_id)}|{self.exchange.position_id}|{ts}|{kind}|{detail or ''}"; eid=sha256(raw.encode()).hexdigest()[:24]
            if eid not in self.state.seen_event_ids:
                e={"event_id":eid,"event":kind,"at":ts,"detail":detail}; self.state.generated_events.append(e); generated.append(e)
            else: self.state.suppressed_events.append({"event_id":eid,"event":kind,"reason":"DUPLICATE"})
        if scheduled: add("SCHEDULED_HOURLY_REVIEW")
        if f["distance_to_stop_loss_atr"]<=0.5: add("STOP_LOSS_APPROACH")
        if f["distance_to_take_profit_atr"]<=0.5: add("TAKE_PROFIT_APPROACH")
        previous_atr=self.state.reference_atr
        if previous_atr and abs(atr/previous_atr-1)>=0.25: add("VOLATILITY_CHANGE")
        if self.state.last_evaluation_price and abs(futures_price-self.state.last_evaluation_price)>=atr: add("MATERIAL_PRICE_MOVEMENT")
        if f["profit_giveback_so_far"]>0: add("PROFIT_GIVEBACK")
        if position_state_changed: add("POSITION_STATE_CHANGED")
        if protection_state_changed: add("PROTECTION_STATE_CHANGED")
        if connectivity_restored: add("CONNECTIVITY_RESTORED")
        for e in generated: self.state.seen_event_ids.add(e["event_id"]); self.state.last_event_by_type[e["event"]]=e["event_id"]
        accepted=self.accept_events(generated, at=at)
        # Event references are anchored to the last accepted review, not every
        # incoming candle. This preserves cumulative price and volatility changes.
        if accepted or self.state.last_evaluation_price is None:
            self.state.last_evaluation_price=float(futures_price)
            self.state.reference_atr=float(atr)
        return accepted

    def accept_events(self, events: list[dict[str, Any]], *, at, mandatory=False) -> list[dict[str, Any]]:
        accepted=[]; now=pd.Timestamp(at); last=None if self.state.last_decision_at is None else pd.Timestamp(self.state.last_decision_at)
        for e in events:
            if self.exchange.position is None: self.state.suppressed_events.append({**e,"reason":"POSITION_CLOSED"}); continue
            if not self.exchange.model_enabled or self.exchange.connectivity!=Connectivity.CONNECTED or self.exchange.position_reconciliation_state!="RECONCILED": self.state.suppressed_events.append({**e,"reason":"CLIENT_UNAVAILABLE"}); continue
            if not mandatory and last is not None and (now-last).total_seconds()<900: self.state.suppressed_events.append({**e,"reason":"COOLDOWN"}); continue
            accepted.append(e)
        return accepted

    def enumerate_actions(self, *, at, futures_price: float, mark_price: float, atr: float, market_data_at=None, event_triggered=False) -> list[dict[str, Any]]:
        if not event_triggered: return [{"action":"HOLD","feasible":True,"reason":"BASELINE"}]
        p=self.exchange.position
        if p is None: return [{"action":a,"feasible":False,"reason":"NO_OPEN_POSITION"} for a in ACTIONS]
        if market_data_at is not None and pd.Timestamp(at)-pd.Timestamp(market_data_at)>pd.Timedelta(minutes=2): return [{"action":a,"feasible":False,"reason":"STALE_MARKET_DATA"} for a in ACTIONS]
        unavailable=self.exchange.connectivity!=Connectivity.CONNECTED or self.exchange.position_reconciliation_state!="RECONCILED"
        if not self.exchange.model_enabled: unavailable=True
        if self.exchange.protection_confirmation_state!="CONFIRMED": unavailable=True
        if futures_price<=0 or mark_price<=0 or atr<=0: unavailable=True
        rows=[{"action":"HOLD","feasible":True,"reason":"BASELINE"}]
        if unavailable:
            return rows + [{"action":a,"feasible":False,"reason":"PROTECTION_OR_CLIENT_STATE_UNAVAILABLE"} for a in ACTIONS[1:]]
        for a in ACTIONS[1:]:
            feasible=not unavailable; reason="FEASIBLE" if feasible else "PROTECTION_OR_CLIENT_STATE_UNAVAILABLE"; params={}
            if a in {"REDUCE_25_PERCENT","REDUCE_50_PERCENT"} and p.quantity<=0: feasible=False; reason="NO_REMAINING_QUANTITY"
            if a=="TIGHTEN_SL":
                sl,_=self._orders(); side=p.side
                round_trip_cost=2*(self.execution_config.taker_fee_per_side+self.execution_config.slippage_per_side)
                breakeven=p.average_entry*(1+(1 if side>0 else -1)*round_trip_cost)
                trail=(mark_price-1.5*atr) if side>0 else (mark_price+1.5*atr)
                candidate=max(sl.trigger_price,breakeven,trail) if side>0 else min(sl.trigger_price,breakeven,trail)
                valid=candidate<mark_price if side>0 else candidate>mark_price
                risk=directional_downside_risk(p.average_entry,candidate,side,p.quantity,self.execution_config)
                feasible=feasible and valid and risk<=self.exchange.trade_plan.maximum_planned_loss_usdt+1e-10; reason="FEASIBLE" if feasible else "INVALID_SIDE_OR_RISK"; params["candidate_stop_loss"]=candidate
            if a=="ADJUST_TP":
                _,tp=self._orders(); candidate=(p.average_entry+(1 if p.side>0 else -1)*2*atr)
                if (p.side>0 and candidate<=futures_price) or (p.side<0 and candidate>=futures_price): candidate=(p.average_entry+(1 if p.side>0 else -1)*3*atr)
                feasible=feasible and ((candidate>futures_price) if p.side>0 else (candidate<futures_price)); reason="FEASIBLE" if feasible else "TP_ALREADY_TRIGGERED_OR_INVALID"; params["candidate_take_profit"]=candidate
            rows.append({"action":a,"feasible":feasible,"reason":reason,**params})
        return rows

    def submit_request(self, request, *, at, futures_price: float, mark_price: float | None=None, liquidity_quantity: float | None=None):
        """Canonical submission boundary for delayed discretionary client requests."""
        return self.apply(request.action,at=at,futures_price=futures_price,mark_price=mark_price,
                          liquidity_quantity=liquidity_quantity,market_data_at=request.market_data_at,
                          expected_position_id=request.position_id,request=request)

    def apply(self, action: str, *, at, futures_price: float, liquidity_quantity: float | None=None, candidate_stop_loss: float | None=None, candidate_take_profit: float | None=None, market_data_at=None, mark_price: float | None=None, expected_position_id: str | None=None, recovery_authorized: bool=False, request=None) -> dict[str, Any]:
        if request is not None and not recovery_authorized:
            from .stale_requests import validate_request
            reason=validate_request(self.exchange,request,at)
            if reason!="VALID": raise ValueError(f"management request rejected: {reason}")
            if action!=request.action: raise ValueError("management action differs from request")
            if expected_position_id!=request.position_id or pd.Timestamp(market_data_at)!=pd.Timestamp(request.market_data_at):
                raise ValueError("submission context differs from request")
        if action not in ACTIONS: raise ValueError("unsupported management action")
        if action!="HOLD":
            if not self.exchange.model_enabled and not recovery_authorized: raise RuntimeError("model decision engine disabled")
            if recovery_authorized and action not in {"EXIT_MARKET","REDUCE_25_PERCENT","REDUCE_50_PERCENT"}: raise RuntimeError("recovery authorization permits risk-reducing recovery commands only")
            if self.exchange.position is None: raise ValueError("position is closed")
            if expected_position_id is None or expected_position_id!=self.exchange.position_id: raise ValueError("missing or stale position identity")
            if market_data_at is None: raise ValueError("market_data_at is required for discretionary submission")
            if self.exchange.connectivity!=Connectivity.CONNECTED or self.exchange.position_reconciliation_state!="RECONCILED": raise ConnectionError("management submission unavailable")
            if self.exchange.protection_confirmation_state!="CONFIRMED": raise RuntimeError("client has not confirmed protection")
            if market_data_at is not None:
                age=pd.Timestamp(at)-pd.Timestamp(market_data_at)
                if age< pd.Timedelta(0) or age>pd.Timedelta(minutes=2): raise ValueError("stale or future market data")
            if not math.isfinite(float(futures_price)) or futures_price<=0: raise ValueError("invalid execution-time futures price")
            p=self.exchange.position
            sl,tp=self._orders()
            if sl is None or tp is None: raise RuntimeError("client has no confirmed protective orders")
            mark=float(mark_price) if mark_price is not None else getattr(self.exchange,"_last_mark_price",None)
            last=float(futures_price)
            if action=="TIGHTEN_SL":
                if candidate_stop_loss is None: raise ValueError("candidate_stop_loss required")
                if mark is None or not math.isfinite(float(mark)) or float(mark)<=0: raise ValueError("current MARK_PRICE required")
                source=float(mark)
                if (p.side>0 and float(candidate_stop_loss)>=source) or (p.side<0 and float(candidate_stop_loss)<=source): raise ValueError("stop is not valid against current MARK_PRICE")
                if (p.side>0 and source<=sl.trigger_price) or (p.side<0 and source>=sl.trigger_price): raise RuntimeError("stop has already triggered")
            if action=="ADJUST_TP":
                if candidate_take_profit is None: raise ValueError("candidate_take_profit required")
                source=last
                if (p.side>0 and float(candidate_take_profit)<=source) or (p.side<0 and float(candidate_take_profit)>=source): raise ValueError("take-profit is not valid against current FUTURES_LAST_PRICE")
                if (p.side>0 and source>=tp.trigger_price) or (p.side<0 and source<=tp.trigger_price): raise RuntimeError("take-profit has already triggered")
        before=0.0 if self.exchange.position is None else self.exchange.position.quantity; trades=[]
        if action=="EXIT_MARKET" or action in {"REDUCE_25_PERCENT","REDUCE_50_PERCENT"}:
            p=self.exchange.position; fraction=1.0 if action=="EXIT_MARKET" else (0.25 if action=="REDUCE_25_PERCENT" else 0.5)
            requested=p.quantity*fraction; avail=requested if liquidity_quantity is None else max(0.0,min(requested,float(liquidity_quantity)))
            if avail>0:
                trade=self.exchange.account.futures.reduce_position("PRIMARY",time=pd.Timestamp(at),price=float(futures_price),fraction=avail/p.quantity,slippage=self.execution_config.slippage_per_side,fee_rate=self.execution_config.taker_fee_per_side,reason=f"MANAGEMENT_{action}"); self.exchange.account.trades.append(trade); execution_id=self.exchange._allocate_execution_id("MANAGEMENT_REDUCTION_FILLED",at,self.exchange.position_id,trade["quantity"],trade["exit_fill"]); self.exchange._event(at,"MANAGEMENT_REDUCTION_FILLED",execution_id=execution_id,position_id=self.exchange.position_id,action=action,requested_quantity=requested,accepted_quantity=avail,quantity=trade["quantity"],executed_quantity=trade["quantity"],remaining_quantity=max(0.0,requested-float(trade["quantity"])),execution_price=trade["exit_fill"],fee=trade["exit_fee"],expected_capital_delta=float(trade["gross_pnl"])-float(trade["exit_fee"]),capital_movement_type="REALIZED_TRADE_PNL_AND_EXIT_FEE"); trades.append(trade)
                if self.exchange.position is None: self.exchange._cancel_siblings(at)
                else: self.exchange._resize_orders(at)
                if self.exchange.connectivity==Connectivity.CONNECTED:
                    self.exchange.client_known_position_qty=0.0 if self.exchange.position is None else self.exchange.position.quantity
                    self.exchange.client_known={oid:o.order_status for oid,o in self.exchange.orders.items()}
                self.state.realized_pnl+=float(trade["net_pnl"]); self.state.reductions+=int(action!="EXIT_MARKET")
        elif action=="TIGHTEN_SL":
            ok=self.exchange.update_protection("TIGHTEN_SL",at=at,price=float(candidate_stop_loss),mark_price=mark,futures_last_price=float(futures_price)); self.state.stop_updates+=int(ok)
        elif action=="ADJUST_TP":
            ok=self.exchange.update_protection("UPDATE_TP",at=at,price=float(candidate_take_profit),mark_price=mark,futures_last_price=float(futures_price)); self.state.tp_updates+=int(ok)
        else:
            ok=True
        if action == "HOLD":
            status="NO_ACTION_REQUIRED"
        elif action in {"EXIT_MARKET","REDUCE_25_PERCENT","REDUCE_50_PERCENT"}:
            ok=bool(trades)
            executed_quantity=sum(float(t.get("quantity", 0.0)) for t in trades)
            status=("NO_FILL" if not trades else "EXECUTED" if executed_quantity >= requested-1e-10 else "PARTIALLY_EXECUTED")
        else:
            status="EXECUTED" if ok else "REJECTED"
        self.state.last_decision_at=pd.Timestamp(at).isoformat(); rec={"at":self.state.last_decision_at,"action":action,"quantity_before":before,"quantity_after":0.0 if self.exchange.position is None else self.exchange.position.quantity,"trades":trades,"executed":bool(ok),"execution_status":status}; self.state.decisions.append(rec); return rec

    def execution_snapshot(self) -> dict[str, Any]:
        return {"schema_version":"DYNAMIC_MANAGEMENT_EXECUTION_SNAPSHOT_V3","exchange_snapshot":self.exchange.execution_snapshot(),"management_state":self.state.snapshot()}
    @classmethod
    def restore_snapshot(cls, snapshot: Mapping[str,Any]) -> "DynamicManagementController":
        if snapshot.get("schema_version")!="DYNAMIC_MANAGEMENT_EXECUTION_SNAPSHOT_V3": raise ValueError("unsupported dynamic management snapshot")
        return cls(ExchangeSimulator.restore_snapshot(None,snapshot["exchange_snapshot"]),ManagementState.restore(snapshot["management_state"]))
