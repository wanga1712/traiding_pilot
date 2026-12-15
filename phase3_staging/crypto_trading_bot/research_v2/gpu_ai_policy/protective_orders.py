from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from hashlib import sha256
from typing import Any, Mapping
import json
import math
import copy
import pandas as pd

from .backtest import PolicyAccount
from .config import TAKER_FEE_PER_SIDE, SLIPPAGE_PER_SIDE, ExecutionCostConfig, FROZEN_EXECUTION_COSTS
from .portfolio_snapshot import capture_execution_state, restore_execution_state, JOURNAL_FIELDS

def directional_downside_risk(entry: float, stop: float, side: int, quantity: float, execution_config: ExecutionCostConfig) -> float:
    """Remaining downside to the stop plus round-trip costs; profit-locking stops add costs only."""
    downside=max(0.0,(float(entry)-float(stop))*int(side))*float(quantity)
    costs=float(entry)*float(quantity)*2*(execution_config.taker_fee_per_side+execution_config.slippage_per_side)
    return downside+costs

class Connectivity(StrEnum):
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    RECONNECTING = "RECONNECTING"
    RECONCILING = "RECONCILING"

class OrderStatus(StrEnum):
    PENDING_SUBMISSION = "PENDING_SUBMISSION"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    TRIGGERED = "TRIGGERED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"

@dataclass(frozen=True)
class TradePlan:
    plan_id: str
    decision_at: str
    available_at: str
    direction: str
    entry_order_type: str
    entry_price: float | None
    requested_quantity: float
    initial_stop_loss: float | None
    initial_take_profit: float | None
    maximum_planned_loss_usdt: float
    maximum_planned_loss_fraction: float
    trigger_price_type: str
    plan_expiration_at: str
    risk_validation_status: str
    schema_version: str = "trade_plan.v3"
    decision_reference_price: float | None = None
    stop_distance_atr: float | None = None
    take_profit_distance_atr: float | None = None
    decision_time_atr: float | None = None

    @property
    def relative_protection(self) -> bool:
        return all(v is not None for v in (self.stop_distance_atr, self.take_profit_distance_atr, self.decision_time_atr))

    def validate(self, execution_config: ExecutionCostConfig = FROZEN_EXECUTION_COSTS) -> None:
        if self.direction not in {"LONG", "SHORT", "WAIT"}:
            raise ValueError("unsupported direction")
        if self.direction == "WAIT":
            if self.requested_quantity != 0:
                raise ValueError("WAIT plan cannot request a position")
            return
        if self.risk_validation_status != "APPROVED":
            raise ValueError("trade plan must pass risk validation before submission")
        if not math.isfinite(self.maximum_planned_loss_usdt) or self.maximum_planned_loss_usdt <= 0:
            raise ValueError("maximum planned loss must be positive and finite")
        if not math.isfinite(self.maximum_planned_loss_fraction) or not 0 < self.maximum_planned_loss_fraction <= 1:
            raise ValueError("maximum planned loss fraction must be in (0, 1]")
        if pd.Timestamp(self.available_at) < pd.Timestamp(self.decision_at) or pd.Timestamp(self.plan_expiration_at) < pd.Timestamp(self.available_at):
            raise ValueError("invalid decision, availability, or expiration ordering")
        if self.entry_price is None or self.initial_stop_loss is None or self.initial_take_profit is None:
            raise ValueError("entry and both protection levels are required")
        if min(self.entry_price, self.initial_stop_loss, self.initial_take_profit, self.requested_quantity) <= 0:
            raise ValueError("prices and quantity must be positive")
        reference = self.decision_reference_price if self.decision_reference_price is not None else self.entry_price
        if self.relative_protection:
            if min(self.stop_distance_atr, self.take_profit_distance_atr, self.decision_time_atr) <= 0:
                raise ValueError("relative protection distances and decision ATR must be positive")
            stop_distance = self.stop_distance_atr * self.decision_time_atr
            tp_distance = self.take_profit_distance_atr * self.decision_time_atr
            stop = reference - stop_distance if self.direction == "LONG" else reference + stop_distance
            tp = reference + tp_distance if self.direction == "LONG" else reference - tp_distance
        else:
            stop, tp = self.initial_stop_loss, self.initial_take_profit
        ordered = stop < reference < tp if self.direction == "LONG" else tp < reference < stop
        if not ordered:
            raise ValueError("protective prices violate direction ordering")
        risk = directional_downside_risk(reference, stop, 1 if self.direction == "LONG" else -1, self.requested_quantity, execution_config)
        if risk > self.maximum_planned_loss_usdt + 1e-10:
            raise ValueError("planned stop exceeds approved risk budget")
        if self.trigger_price_type not in {"SPOT_PRICE", "FUTURES_LAST_PRICE", "FUTURES_MARK_PRICE", "INDEX_PRICE"}:
            raise ValueError("unsupported trigger source")

@dataclass
class ProtectiveOrder:
    order_id: str
    client_order_id: str
    plan_id: str
    position_id: str
    cycle_id: str
    order_type: str
    position_side: str
    close_side: str
    quantity: float
    trigger_price: float
    trigger_price_type: str
    reduce_only: bool
    created_at: str
    accepted_at: str | None = None
    triggered_at: str | None = None
    executed_at: str | None = None
    order_status: str = OrderStatus.PENDING_SUBMISSION.value
    requested_stop_price: float | None = None
    replacement_of: str | None = None
    triggered_quantity: float = 0.0
    executed_quantity: float = 0.0
    remaining_quantity: float | None = None
    triggered_execution_price: float | None = None

    def __post_init__(self):
        if self.order_type not in {"STOP_LOSS", "TAKE_PROFIT"}: raise ValueError("invalid protective order type")
        if not self.reduce_only: raise ValueError("protective orders must be reduce-only")
        if self.quantity <= 0 or self.trigger_price <= 0: raise ValueError("invalid protective order size/price")
        if self.remaining_quantity is None: self.remaining_quantity = float(self.quantity)

@dataclass
class ExchangeSimulator:
    account: PolicyAccount
    execution_config: ExecutionCostConfig = field(default_factory=lambda: FROZEN_EXECUTION_COSTS)
    connectivity: Connectivity = Connectivity.CONNECTED
    model_enabled: bool = True
    trade_plan: TradePlan | None = None
    orders: dict[str, ProtectiveOrder] = field(default_factory=dict)
    exchange_orders: dict[str, ProtectiveOrder] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    client_known: dict[str, str] = field(default_factory=dict)
    last_event_id: str | None = None
    unsupported: bool = False
    ambiguous_count: int = 0
    liquidation_count: int = 0
    unprotected_exposure_seconds: float = 0.0
    unknown_protection_seconds: float = 0.0
    _seen_client_ids: set[str] = field(default_factory=set)
    position_reconciliation_state: str = "RECONCILED"
    last_market_at: str | None = None
    client_known_position_qty: float = 0.0
    client_known_position_id: str | None = None
    maximum_unprotected_notional: float = 0.0
    resulting_unprotected_loss: float = 0.0
    plan_identity_records: dict[str, str] = field(default_factory=dict)
    execution_ledger: list[dict[str, Any]] = field(default_factory=list)
    processed_market_event_ids: set[str] = field(default_factory=set)
    processed_market_payloads: dict[str, str] = field(default_factory=dict)
    processed_funding_settlement_ids: set[str] = field(default_factory=set)
    processed_funding_payloads: dict[str, str] = field(default_factory=dict)
    duplicate_funding_delivery_count: int = 0
    _execution_sequence: int = 0
    _ledger_state: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def _time(t) -> str: return pd.Timestamp(t).tz_convert("UTC").isoformat() if pd.Timestamp(t).tzinfo else pd.Timestamp(t).tz_localize("UTC").isoformat()

    def _ledger_downside(self):
        p=self.position
        if p is None or self.trade_plan is None:
            return 0.0
        active=[o for o in self.exchange_orders.values() if o.order_type=="STOP_LOSS" and o.order_status in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value} and o.position_id==self.position_id]
        if not active:
            return None
        stop=active[-1].trigger_price
        return directional_downside_risk(p.average_entry,stop,p.side,min(float(p.quantity),float(active[-1].remaining_quantity or 0.0)),self.execution_config)

    def _capital_measure(self):
        """Contributed capital plus realized cash flows, valued at inventory cost."""
        # Spot purchases move value from cash to cost basis; futures margin
        # reservation moves value from free collateral to position margin. Both
        # are internal transfers and therefore cancel in this conservation view.
        futures = self.account.futures
        return (float(getattr(self.account.spot, "cash", 0.0))
                + float(getattr(self.account.spot, "cost_basis", 0.0))
                + float(getattr(futures, "free_collateral", 0.0))
                + float(futures.margin_used()))

    def __post_init__(self):
        if not self._ledger_state:
            p=self.position; qty=0.0 if p is None else float(p.quantity)
            side="FLAT" if p is None else ("LONG" if p.side>0 else "SHORT")
            active=[o for o in self.exchange_orders.values() if o.order_type=="STOP_LOSS" and o.order_status in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value}]
            capital=self._capital_measure()
            self._ledger_state={"side":side,"qty":qty,"collateral":float(getattr(self.account.futures,"free_collateral",0.0)),"margin":float(self.account.futures.margin_used()),"capital":capital,"initial_capital":capital,"stop":None if not active else float(active[-1].trigger_price),"downside":self._ledger_downside()}
            # Record the baseline once, at simulator initialization. Subsequent
            # rows reference this value without adding another capitalization event.
            if not self.execution_ledger:
                baseline_id=sha256(f"INITIAL_CAPITAL|{self.account.cycle_id}|{capital:.16g}".encode()).hexdigest()[:20]
                self.execution_ledger.append({"event_id":baseline_id,"market_event_id":None,"execution_id":None,"client_order_id":None,"exchange_order_id":None,"plan_id":None if self.trade_plan is None else self.trade_plan.plan_id,"position_id":self.position_id,"cycle_id":str(self.account.cycle_id),"event_type":"INITIAL_CAPITAL_RECORDED","position_side_before":side,"position_side_after":side,"position_quantity_before":qty,"position_quantity_after":qty,"requested_quantity":None,"accepted_quantity":None,"executed_quantity":0.0,"remaining_order_quantity":None,"stop_price_before":None if not active else float(active[-1].trigger_price),"stop_price_after":None if not active else float(active[-1].trigger_price),"approved_risk_budget":None if self.trade_plan is None else self.trade_plan.maximum_planned_loss_usdt,"planned_downside_before":self._ledger_downside(),"planned_downside_after":self._ledger_downside(),"free_collateral_before":float(getattr(self.account.futures,"free_collateral",0.0)),"free_collateral_after":float(getattr(self.account.futures,"free_collateral",0.0)),"used_margin_before":float(self.account.futures.margin_used()),"used_margin_after":float(self.account.futures.margin_used()),"initial_capital":capital,"capital_before":capital,"capital_after":capital,"actual_capital_delta":0.0,"expected_capital_delta":0.0,"capital_delta_residual":0.0,"external_capital_delta":None,"capital_movement_type":"INITIAL_CAPITAL","execution_price":None,"fee":None,"slippage":None,"funding_cashflow":None,"funding_settlement_id":None})


    def _allocate_execution_id(self, kind, t, identity, quantity, price):
        """Allocate immutable identity exactly at an economic execution boundary."""
        self._execution_sequence += 1
        material = f"{kind}|{identity}|{self._time(t)}|{self._execution_sequence}|{float(quantity):.16g}|{float(price):.16g}"
        return sha256(material.encode()).hexdigest()[:24]

    def _event(self, t, kind, **data):
        eid = sha256(f"{self._time(t)}|{len(self.events)}|{kind}|{data.get('execution_id','')}".encode()).hexdigest()[:20]
        self.last_event_id = eid
        event={"event_id":eid,"time":self._time(t),"event":kind,**data}
        self.events.append(event)
        # Capture state at the mutation boundary; these are source observations, not
        # metrics reconstructed after a branch has completed.
        p=self.position; qty=0.0 if p is None else float(p.quantity)
        side="FLAT" if p is None else ("LONG" if p.side>0 else "SHORT")
        collateral=float(getattr(self.account.futures,"free_collateral",0.0))
        margin=float(self.account.futures.margin_used())
        capital=self._capital_measure()
        active=[o for o in self.exchange_orders.values() if o.order_type=="STOP_LOSS" and o.order_status in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value}]
        stop=None if not active else float(active[-1].trigger_price)
        previous=self._ledger_state or {"side":"FLAT","qty":0.0,"collateral":collateral,"margin":margin,"capital":capital,"initial_capital":capital,"stop":None,"downside":0.0}
        execution_id=data.get("execution_id")
        actual_delta=capital-float(previous.get("capital",capital))
        expected_delta=float(data.get("expected_capital_delta",data.get("funding_cashflow",0.0) if kind=="FUNDING_APPLIED" else 0.0))
        self.execution_ledger.append({"event_id":eid,"market_event_id":getattr(self,"_active_market_event_id",None),"execution_id":execution_id,"client_order_id":data.get("order_id"),"exchange_order_id":data.get("exchange_order_id",data.get("order_id")),"plan_id":data.get("plan_id",None if self.trade_plan is None else self.trade_plan.plan_id),"position_id":data.get("position_id",self.position_id),"cycle_id":str(getattr(self.account,"cycle_id","")),"event_type":kind,"order_type":data.get("order_type"),"execution_timestamp":self._time(t) if execution_id else None,"connectivity_at_execution":getattr(self,"connectivity",None).value if execution_id and getattr(self,"connectivity",None) is not None else None,"position_side_before":previous["side"],"position_side_after":side,"position_quantity_before":previous["qty"],"position_quantity_after":qty,"requested_quantity":data.get("requested_quantity"),"accepted_quantity":data.get("accepted_quantity"),"executed_quantity":data.get("executed_quantity",data.get("quantity",0.0) if execution_id else 0.0),"remaining_order_quantity":data.get("remaining_quantity"),"stop_price_before":previous["stop"],"stop_price_after":stop,"approved_risk_budget":None if self.trade_plan is None else self.trade_plan.maximum_planned_loss_usdt,"planned_downside_before":previous.get("downside"),"planned_downside_after":self._ledger_downside(),"free_collateral_before":previous["collateral"],"free_collateral_after":collateral,"used_margin_before":previous["margin"],"used_margin_after":margin,"initial_capital":previous.get("initial_capital",capital),"capital_before":previous.get("capital",capital),"capital_after":capital,"actual_capital_delta":actual_delta,"expected_capital_delta":expected_delta,"capital_delta_residual":actual_delta-expected_delta,"external_capital_delta":data.get("external_capital_delta"),"capital_movement_type":data.get("capital_movement_type","INTERNAL_OR_TRADING_FLOW"),"execution_price":data.get("execution_price",data.get("price")),"fee":data.get("fee"),"slippage":data.get("slippage"),"realized_pnl":data.get("realized_pnl"),"funding_cashflow":data.get("funding_cashflow"),"funding_settlement_id":data.get("settlement_id")})
        self._ledger_state={"side":side,"qty":qty,"collateral":collateral,"margin":margin,"capital":capital,"initial_capital":previous.get("initial_capital",capital),"stop":stop,"downside":self._ledger_downside()}

    @property
    def position(self): return self.account.futures.primary
    @property
    def protected(self) -> bool:
        p=self.position
        if p is None: return True
        active=[o for o in self.exchange_orders.values() if o.order_status in {OrderStatus.ACCEPTED.value, OrderStatus.TRIGGERED.value, OrderStatus.PARTIALLY_FILLED.value} and o.position_id==self.position_id]
        # A triggered order protects only its still-executable remainder. The
        # already-filled portion must not be counted again against the open lot.
        return all(any(o.order_type==kind and abs(float(o.remaining_quantity or 0.0)-p.quantity)<=1e-10 for o in active) for kind in ("STOP_LOSS","TAKE_PROFIT"))

    @property
    def protection_confirmation_state(self) -> str:
        # Client view derives only from acknowledgments already received.
        if self.position is None:
            return "NO_OPEN_POSITION" if self.client_known_position_qty <= 1e-12 else "UNKNOWN"
        orders=[o for o in self.orders.values() if o.position_id==self.position_id and o.order_type in {"STOP_LOSS","TAKE_PROFIT"}]
        known=[self.client_known.get(o.order_id, OrderStatus.UNKNOWN.value) for o in orders]
        if any(v==OrderStatus.REJECTED.value for v in known): return "REJECTED"
        accepted=[o for o,v in zip(orders,known) if v in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value}]
        if any(v in {OrderStatus.UNKNOWN.value,OrderStatus.PENDING_SUBMISSION.value,OrderStatus.SUBMITTED.value} for v in known): return "UNKNOWN"
        required={"STOP_LOSS","TAKE_PROFIT"}
        if {o.order_type for o in accepted} != required: return "UNKNOWN"
        if any(abs(float(o.remaining_quantity or 0.0)-self.client_known_position_qty)>1e-10 for o in accepted): return "UNKNOWN"
        return "CONFIRMED"
    @property
    def position_id(self):
        p=self.position
        return None if p is None else str(p.metadata.get("position_id", f"{p.role}:{p.entry_time.isoformat()}:{p.side}"))

    def submit_plan(self, plan: TradePlan, *, at, entry_fill: float | None = None, filled_quantity: float | None = None, accept_protection=True, lose_ack=False):
        if self.connectivity != Connectivity.CONNECTED: raise ConnectionError("client cannot submit while not connected")
        if not self.model_enabled: raise RuntimeError("model decision engine disabled")
        plan.validate(self.execution_config)
        identity=sha256(json.dumps(asdict(plan),sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
        prior=self.plan_identity_records.get(plan.plan_id)
        if prior is not None:
            if prior != identity:
                raise ValueError("plan_id was previously used with different plan content")
            if self.trade_plan is not None and self.trade_plan.plan_id == plan.plan_id and self.position is not None:
                return self.position
            self._event(at,"ENTRY_RETRY_SUPPRESSED",plan_id=plan.plan_id)
            return None
        if self.position is not None:
            raise RuntimeError("cannot replace an open PRIMARY position with a new plan")
        submitted_at = pd.Timestamp(at)
        if submitted_at < pd.Timestamp(plan.available_at):
            raise ValueError("trade plan is not available at submission time")
        if submitted_at > pd.Timestamp(plan.plan_expiration_at):
            raise ValueError("trade plan expired before entry submission")
        fill=float(entry_fill if entry_fill is not None else plan.entry_price)
        qty=float(filled_quantity if filled_quantity is not None else plan.requested_quantity)
        if qty <= 0 or qty > plan.requested_quantity + 1e-10:
            raise ValueError("invalid actual fill quantity")
        self.plan_identity_records[plan.plan_id]=identity
        self.trade_plan=plan; self._event(at,"TRADE_PLAN_CREATED",plan_id=plan.plan_id)
        self._event(at,"RISK_VALIDATED",status=plan.risk_validation_status)
        if plan.direction=="WAIT": return None
        submitted_at = pd.Timestamp(at)
        if submitted_at < pd.Timestamp(plan.available_at):
            raise ValueError("trade plan is not available at submission time")
        if submitted_at > pd.Timestamp(plan.plan_expiration_at):
            raise ValueError("trade plan expired before entry submission")
        fill=float(entry_fill if entry_fill is not None else plan.entry_price)
        qty=float(filled_quantity if filled_quantity is not None else plan.requested_quantity)
        if qty <= 0 or qty > plan.requested_quantity + 1e-10:
            raise ValueError("invalid actual fill quantity")
        pre_entry_equity=self.account.equity(fill)
        approved_loss=min(plan.maximum_planned_loss_usdt,pre_entry_equity*plan.maximum_planned_loss_fraction)
        side=1 if plan.direction=="LONG" else -1
        self._event(at,"ENTRY_SUBMITTED",quantity=qty)
        pos=self.account.futures.open_position("PRIMARY",side=side,time=pd.Timestamp(at),price=fill,margin=fill*qty/10,slippage=self.execution_config.slippage_per_side,fee_rate=self.execution_config.taker_fee_per_side,leverage=10,min_notional=0)
        pos.metadata["position_id"]=f"{plan.plan_id}:position:1"
        # Record the entry mutation immediately, including fills later unwound by
        # the actual-fill risk gate. This preserves fees and execution identity.
        entry_kind="ENTRY_PARTIALLY_FILLED" if qty+1e-10<plan.requested_quantity else "ENTRY_FILLED"
        entry_execution_id=self._allocate_execution_id(entry_kind,at,plan.plan_id,pos.quantity,fill)
        self._event(at,entry_kind,execution_id=entry_execution_id,position_id=pos.metadata["position_id"],requested_quantity=plan.requested_quantity,accepted_quantity=qty,quantity=pos.quantity,executed_quantity=pos.quantity,remaining_quantity=max(0.0,plan.requested_quantity-qty),execution_price=fill,fee=pos.entry_fees,expected_capital_delta=-float(pos.entry_fees),capital_movement_type="ENTRY_FEE")
        # Validate actual fill and all costs against the approved max loss before protection is treated as valid.
        if plan.relative_protection:
            stop_distance = plan.stop_distance_atr * plan.decision_time_atr
            tp_distance = plan.take_profit_distance_atr * plan.decision_time_atr
            actual_stop = pos.average_entry - stop_distance if side > 0 else pos.average_entry + stop_distance
            actual_tp = pos.average_entry + tp_distance if side > 0 else pos.average_entry - tp_distance
        else:
            actual_stop, actual_tp = float(plan.initial_stop_loss), float(plan.initial_take_profit)
        loss=directional_downside_risk(pos.average_entry,actual_stop,side,pos.quantity,self.execution_config)
        if loss > approved_loss+1e-10:
            entry_fee=float(pos.entry_fees)
            rejected_trade=self.account.futures.close_position("PRIMARY",time=pd.Timestamp(at),price=fill,slippage=self.execution_config.slippage_per_side,fee_rate=self.execution_config.taker_fee_per_side,reason="RISK_FILL_REJECTED")
            unwind_id=self._allocate_execution_id("ENTRY_UNWIND_FILLED",at,plan.plan_id,qty,float(rejected_trade["exit_fill"]))
            self._event(at,"ENTRY_UNWIND_FILLED",execution_id=unwind_id,position_id=pos.metadata["position_id"],order_type="RISK_REJECT_UNWIND",quantity=qty,executed_quantity=qty,execution_price=float(rejected_trade["exit_fill"]),fee=float(rejected_trade["exit_fee"]),slippage=float(rejected_trade.get("slippage",0.0)),realized_pnl=float(rejected_trade["gross_pnl"]),expected_capital_delta=float(rejected_trade["gross_pnl"])-float(rejected_trade["exit_fee"]),capital_movement_type="RISK_REJECTED_ENTRY_UNWIND")
            self._event(at,"ENTRY_REJECTED",reason="ACTUAL_FILL_RISK",capital_movement_type="RISK_REJECTED_ENTRY_UNWIND")

            raise ValueError("actual fill exceeds approved risk budget")
        self.client_known_position_qty=pos.quantity
        self.client_known_position_id=self.position_id
        self._event(at,"PROTECTION_PENDING",quantity=pos.quantity)
        for kind,price,source in (("STOP_LOSS",actual_stop,"FUTURES_MARK_PRICE"),("TAKE_PROFIT",actual_tp,"FUTURES_LAST_PRICE")):
            client_id=f"{plan.plan_id}:{pos.metadata['position_id']}:{kind}:1"
            if client_id in self._seen_client_ids: continue
            self._seen_client_ids.add(client_id)
            order=ProtectiveOrder(client_id,client_id,plan.plan_id,pos.metadata["position_id"],str(self.account.cycle_id),kind,plan.direction,"SELL" if side>0 else "BUY",pos.quantity,price,source,True,self._time(at),requested_stop_price=price)
            order.order_status=OrderStatus.SUBMITTED.value; self.orders[order.order_id]=copy.deepcopy(order)
            if accept_protection:
                order.order_status=OrderStatus.ACCEPTED.value; order.accepted_at=self._time(at); self.exchange_orders[order.order_id]=copy.deepcopy(order)
                self.orders[order.order_id].order_status=OrderStatus.ACCEPTED.value
                self.orders[order.order_id].accepted_at=order.accepted_at
                self.client_known[order.order_id]=OrderStatus.UNKNOWN.value if lose_ack else OrderStatus.ACCEPTED.value
                self._event(at,"PROTECTIVE_ORDER_ACCEPTED",order_id=order.order_id,order_type=kind,quantity=order.quantity,accepted_quantity=order.quantity)
            else:
                order.order_status=OrderStatus.REJECTED.value; self.orders[order.order_id].order_status=OrderStatus.REJECTED.value; self.client_known[order.order_id]=OrderStatus.REJECTED.value
                self._event(at,"PROTECTIVE_ORDER_REJECTED",order_id=order.order_id,order_type=kind)
        if lose_ack:
            self.connectivity=Connectivity.DISCONNECTED
            for o in self.orders.values():
                if o.order_status==OrderStatus.ACCEPTED.value: self.client_known[o.order_id]=OrderStatus.UNKNOWN.value
            self._event(at,"CONNECTION_LOST",phase="PROTECTION_CONFIRMATION")
        if self.protected:
            self._event(at,"PROTECTED_POSITION",quantity=pos.quantity)
        return pos

    def disconnect(self, at):
        self.connectivity=Connectivity.DISCONNECTED; self.position_reconciliation_state="PENDING"; self._event(at,"CONNECTION_LOST")
    def disable_model(self, at): self.model_enabled=False; self._event(at,"MODEL_DISABLED")
    def reconnect(self, at, *, reconciliation_ok=True):
        self.connectivity=Connectivity.RECONNECTING; self.position_reconciliation_state="PENDING"; self._event(at,"RECONNECTING")
        self.connectivity=Connectivity.RECONCILING; self._event(at,"RECONCILING")
        if not reconciliation_ok: return False
        exchange_qty=0.0 if self.position is None else float(self.position.quantity)
        position_id=self.position_id
        accepted=[o for o in self.exchange_orders.values() if o.order_status in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value} and o.position_id==position_id]
        pending=[o for o in self.orders.values() if o.order_status in {OrderStatus.PENDING_SUBMISSION.value,OrderStatus.SUBMITTED.value,OrderStatus.UNKNOWN.value}]
        if exchange_qty > 1e-12:
            types={o.order_type for o in accepted}
            if types != {"STOP_LOSS","TAKE_PROFIT"} or any(abs(float(o.remaining_quantity or 0.0)-exchange_qty)>1e-10 for o in accepted):
                self._event(at,"RECONCILIATION_MISMATCH",exchange_qty=exchange_qty,reason="POSITION_OR_PROTECTION")
                self.position_reconciliation_state="UNRESOLVED"; return False
        elif accepted:
            self._event(at,"RECONCILIATION_MISMATCH",exchange_qty=exchange_qty,reason="ORDERS_WITHOUT_POSITION")
            self.position_reconciliation_state="UNRESOLVED"; return False
        # Open, non-rejected requests are unresolved; query/reconciliation must settle them first.
        if pending:
            self._event(at,"RECONCILIATION_MISMATCH",reason="PENDING_REQUESTS",order_ids=[o.order_id for o in pending])
            self.position_reconciliation_state="UNRESOLVED"; return False
        self.orders=copy.deepcopy(self.exchange_orders)
        self.client_known={oid:o.order_status for oid,o in self.exchange_orders.items()}
        self.client_known_position_qty=exchange_qty
        self.client_known_position_id=self.position_id
        self._event(at,"POSITION_RECONCILED",position_id=position_id,position_qty=exchange_qty,accepted_orders=len(accepted))
        self.position_reconciliation_state="RECONCILED"; self.connectivity=Connectivity.CONNECTED
        if exchange_qty and self.protection_confirmation_state!="CONFIRMED":
            self.position_reconciliation_state="UNRESOLVED"; self.connectivity=Connectivity.RECONCILING
            self._event(at,"RECONCILIATION_MISMATCH",reason="CLIENT_PROTECTION_NOT_CONFIRMED"); return False
        return True

    def process_minute(self, *, at, futures_last: Mapping[str,float], futures_mark: Mapping[str,float], spot: Mapping[str,float]|None=None, index: Mapping[str,float]|None=None, funding_rate: float=0.0, funding_settlement_id: str|None=None, market_event_id: str|None=None, liquidity_quantity: float|None=None, ai_enabled: bool|None=None, futures_last_open: float|None=None, futures_last_high: float|None=None, futures_last_low: float|None=None, futures_mark_high: float|None=None, futures_mark_low: float|None=None):
        """Independent exchange clock: accepted orders/funding/liquidation progress without client/model."""
        if ai_enabled is not None: self.model_enabled=ai_enabled
        t=pd.Timestamp(at)
        event_id=str(market_event_id or f"market:{self._time(t)}")
        payload=sha256(json.dumps({"last":dict(futures_last),"mark":dict(futures_mark),"spot":dict(spot or {}),"index":dict(index or {}),"funding_rate":float(funding_rate),"last_open":futures_last_open,"last_high":futures_last_high,"last_low":futures_last_low,"mark_high":futures_mark_high,"mark_low":futures_mark_low,"liquidity":liquidity_quantity},sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
        if event_id in self.processed_market_event_ids:
            if self.processed_market_payloads.get(event_id)!=payload:
                raise ValueError(f"conflicting duplicate market event payload: {event_id}")
            return None
        if self.last_market_at is not None and t < pd.Timestamp(self.last_market_at):
            raise ValueError("out-of-order market event")
        # Reject a conflicting settlement before committing this market event.
        settlement_id=str(funding_settlement_id or f"funding:{self._time(t)}")
        if funding_rate:
            funding_payload=sha256(json.dumps({"rate":float(funding_rate),"mark":float(futures_mark.get("FUTURES_MARK_PRICE", 0.0))},sort_keys=True,separators=(",",":")).encode()).hexdigest()
            prior_funding_payload=self.processed_funding_payloads.get(settlement_id)
            if prior_funding_payload is not None and prior_funding_payload!=funding_payload:
                raise ValueError(f"conflicting duplicate funding settlement payload: {settlement_id}")
        self.processed_market_event_ids.add(event_id); self.processed_market_payloads[event_id]=payload; self._active_market_event_id=event_id
        self._event(t,"MARKET_EVENT",market_event_id=event_id)
        pos=self.position
        if pos is not None and self.last_market_at is not None:
            elapsed=max(0.0,(t-pd.Timestamp(self.last_market_at)).total_seconds())
            if not self.protected:
                mark_now = float(futures_mark.get("FUTURES_MARK_PRICE", pos.average_entry))
                self.resulting_unprotected_loss = max(self.resulting_unprotected_loss, max(0.0, -float(pos.unrealized(mark_now))))
                self.unprotected_exposure_seconds+=elapsed
                self.maximum_unprotected_notional=max(self.maximum_unprotected_notional,pos.notional(float(futures_mark.get("FUTURES_MARK_PRICE",pos.average_entry))))
            if any(state==OrderStatus.UNKNOWN.value for state in self.client_known.values()):
                self.unknown_protection_seconds+=elapsed
        self.last_market_at=self._time(t)
        if pos is None: return None
        if "FUTURES_MARK_PRICE" not in futures_mark or "FUTURES_LAST_PRICE" not in futures_last:
            self.unsupported=True; self._event(t,"SCENARIO_UNSUPPORTED",reason="TRIGGER_SOURCE_UNAVAILABLE"); return None
        m=futures_mark["FUTURES_MARK_PRICE"]; last=futures_last["FUTURES_LAST_PRICE"]
        self._last_mark_price=float(m); self._last_futures_last_price=float(last)
        funding_payload=sha256(json.dumps({"rate":float(funding_rate),"mark":float(m)},sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if funding_rate:
            if settlement_id in self.processed_funding_settlement_ids:
                self.duplicate_funding_delivery_count+=1
            else:
                cash_before=float(self.account.futures.free_collateral)
                self.account.futures.apply_funding(m,funding_rate)
                cash_after=float(self.account.futures.free_collateral)
                self.processed_funding_settlement_ids.add(settlement_id)
                self.processed_funding_payloads[settlement_id]=funding_payload
                self._event(t,"FUNDING_APPLIED",settlement_id=settlement_id,rate=funding_rate,funding_cashflow=cash_after-cash_before)
        liq=pos.liquidation_price(0.004,self.execution_config.taker_fee_per_side)
        mark_low=m if futures_mark_low is None else float(futures_mark_low)
        mark_high=m if futures_mark_high is None else float(futures_mark_high)
        last_open=last if futures_last_open is None else float(futures_last_open)
        last_low=last if futures_last_low is None else float(futures_last_low)
        last_high=last if futures_last_high is None else float(futures_last_high)
        liq_touched=(pos.side>0 and mark_low<=liq) or (pos.side<0 and mark_high>=liq)
        active=[o for o in self.exchange_orders.values() if o.order_status in {OrderStatus.ACCEPTED.value, OrderStatus.TRIGGERED.value, OrderStatus.PARTIALLY_FILLED.value} and o.position_id==self.position_id]
        triggered=[]
        for o in active:
            if o.order_status in {OrderStatus.TRIGGERED.value, OrderStatus.PARTIALLY_FILLED.value} and o.triggered_at is not None:
                triggered.append((o, float(last_open)))
                continue
            if o.trigger_price_type=="FUTURES_MARK_PRICE":
                px=m; source_low=mark_low; source_high=mark_high
            elif o.trigger_price_type=="FUTURES_LAST_PRICE":
                px=last; source_low=last_low; source_high=last_high
            else:
                px=None; source_low=source_high=None
            if px is None: self.unsupported=True; continue
            hit=(source_low<=o.trigger_price if o.order_type=="STOP_LOSS" and pos.side>0 else source_high>=o.trigger_price if o.order_type=="STOP_LOSS" else source_high>=o.trigger_price if pos.side>0 else source_low<=o.trigger_price)
            if hit:
                # Trigger source is distinct from execution source. A stop market order
                # executes on futures-last: an opening gap gets the open; otherwise use
                # the adverse extreme of the permitted minute path as the conservative
                # executable bound. OHLC cannot identify intraminute ordering.
                if o.order_type=="STOP_LOSS":
                    if (pos.side>0 and last_open<=o.trigger_price) or (pos.side<0 and last_open>=o.trigger_price):
                        execution=last_open
                    else:
                        execution=last_low if pos.side>0 else last_high
                else:
                    execution=(max(last_open,o.trigger_price) if pos.side>0 else min(last_open,o.trigger_price))
                triggered.append((o,float(execution)))
        if liq_touched and triggered:
            self.ambiguous_count+=1; self._event(t,"AMBIGUOUS_LIQUIDATION_PROTECTION",primary="LIQUIDATION_FIRST")
        if liq_touched:
            liquidated_position_id=self.position_id
            trade=self.account.futures.liquidate("PRIMARY",time=t,liquidation_price=liq,liquidation_fee_rate=0.0005)
            self.account.trades.append(trade); self.liquidation_count+=1
            liq_execution_id=self._allocate_execution_id("LIQUIDATION_EXECUTED",t,liquidated_position_id,trade["quantity"],trade["exit_fill"])
            self._event(t,"LIQUIDATION_EXECUTED",execution_id=liq_execution_id,position_id=liquidated_position_id,requested_quantity=trade["quantity"],accepted_quantity=trade["quantity"],executed_quantity=trade["quantity"],quantity=trade["quantity"],execution_price=trade["exit_fill"],fee=trade["exit_fee"],loss=max(0,-trade["net_pnl"]),expected_capital_delta=max(0.0,float(trade["margin"])+float(trade["gross_pnl"])-float(trade["exit_fee"]))-float(trade["margin"]),capital_movement_type="LIQUIDATION_WITH_ISOLATED_DEFICIT" if trade.get("isolated_deficit",0)>0 else "LIQUIDATION_REALIZED_PNL")
            self._cancel_siblings(t)
            # Deliver liquidation and order cancellation to a connected client,
            # just as for a protective exit. An absent client retains last-known state.
            if self.connectivity==Connectivity.CONNECTED:
                self.client_known_position_qty=0.0
                self.client_known_position_id=None
                for oid, ex_order in self.exchange_orders.items():
                    if oid in self.orders:
                        self.orders[oid]=copy.deepcopy(ex_order)
                        self.client_known[oid]=ex_order.order_status
            return trade
        sl=[x for x in triggered if x[0].order_type=="STOP_LOSS"]; tp=[x for x in triggered if x[0].order_type=="TAKE_PROFIT"]
        if sl and tp:
            self.ambiguous_count+=1; self._event(t,"AMBIGUOUS_INTRABAR",primary="STOP_LOSS_FIRST",alternatives=["STOP_LOSS","TAKE_PROFIT"])
        if not triggered: return None
        # Select a previously triggered order first, otherwise use frozen SL-first
        # ambiguity convention. Only one reduce-only order executes per market event.
        order,execution=sorted(triggered,key=lambda x: (x[0].triggered_at is None, x[0].order_type!="STOP_LOSS",x[0].order_id))[0]
        if order.triggered_at is None:
            order.order_status=OrderStatus.TRIGGERED.value; order.triggered_at=self._time(t); order.triggered_quantity=float(order.remaining_quantity or 0.0); order.triggered_execution_price=float(execution); self._event(t,"PROTECTIVE_ORDER_TRIGGERED",order_id=order.order_id,trigger_price=order.trigger_price,quantity=order.triggered_quantity)
        # Stop gap uses the actual first eligible futures-last open; other intrabar
        # stops use the conservative adverse executable extreme, never the stop price by fiat.
        if liquidity_quantity is not None and liquidity_quantity<=0:
            self._event(t,"PROTECTIVE_FILL_DEFERRED",reason="NO_LIQUIDITY",remaining_quantity=order.remaining_quantity); return None
        quantity=min(float(order.remaining_quantity or 0.0),pos.quantity,liquidity_quantity if liquidity_quantity is not None else pos.quantity)
        if quantity<=1e-12:
            self._cancel_siblings(t); return None
        fraction=quantity/pos.quantity
        execution_id=self._allocate_execution_id("PROTECTIVE_ORDER_FILLED",t,order.order_id,quantity,execution)
        trade=self.account.futures.reduce_position("PRIMARY",time=t,price=execution,fraction=fraction,slippage=self.execution_config.slippage_per_side,fee_rate=self.execution_config.taker_fee_per_side,reason=order.order_type)
        self.account.trades.append(trade); order.executed_quantity+=float(trade["quantity"]); order.remaining_quantity=max(0.0,float(order.remaining_quantity or 0.0)-float(trade["quantity"])); order.order_status=OrderStatus.FILLED.value if order.remaining_quantity<=1e-10 or self.position is None else OrderStatus.PARTIALLY_FILLED.value; order.executed_at=self._time(t)
        self._event(t,"PROTECTIVE_ORDER_FILLED",execution_id=execution_id,order_id=order.order_id,exchange_order_id=order.order_id,position_id=order.position_id,order_type=order.order_type,requested_quantity=order.quantity,accepted_quantity=order.quantity,executed_quantity=trade["quantity"],remaining_quantity=order.remaining_quantity,execution_price=trade["exit_fill"],quantity=trade["quantity"],fee=trade["exit_fee"],slippage=abs(execution-trade["exit_fill"]),realized_loss=max(0,-trade["net_pnl"]),expected_capital_delta=float(trade["gross_pnl"])-float(trade["exit_fee"]),capital_movement_type="REALIZED_TRADE_PNL_AND_EXIT_FEE")
        if self.position is None: self._cancel_siblings(t)
        else: self._resize_orders(t)
        if self.connectivity==Connectivity.CONNECTED:
            for oid, ex_order in self.exchange_orders.items():
                if oid in self.orders:
                    self.orders[oid]=copy.deepcopy(ex_order)
                    self.client_known[oid]=ex_order.order_status
        if self.connectivity==Connectivity.CONNECTED:
            self.client_known_position_qty=0.0 if self.position is None else self.position.quantity
            self.client_known_position_id=self.position_id if self.position is not None else None
            self.client_known[order.order_id]=order.order_status
        if not self.protected and self.position is None:
            self.resulting_unprotected_loss=max(0.0,-float(trade.get("net_pnl",0.0)))
        return trade

    def _cancel_siblings(self,t):
        for o in self.exchange_orders.values():
            if o.order_status in {OrderStatus.ACCEPTED.value,OrderStatus.TRIGGERED.value,OrderStatus.PARTIALLY_FILLED.value}:
                o.order_status=OrderStatus.CANCELLED.value; self._event(t,"SIBLING_ORDER_CANCELLED",order_id=o.order_id)
    def _resize_orders(self,t):
        qty=0 if self.position is None else self.position.quantity
        # Resize confirmed sibling protection to the actual remaining exposure.
        # Preserve triggered quantity/history; only reduce executable remainder.
        for orders in (self.exchange_orders, self.orders):
            for o in orders.values():
                if o.position_id != self.position_id or o.order_status not in {OrderStatus.ACCEPTED.value, OrderStatus.TRIGGERED.value, OrderStatus.PARTIALLY_FILLED.value}:
                    continue
                if o.order_status == OrderStatus.ACCEPTED.value:
                    o.quantity=qty; o.remaining_quantity=qty
                else:
                    o.remaining_quantity=min(float(o.remaining_quantity or 0.0),qty)
                    if o.remaining_quantity<=1e-10:
                        o.order_status=OrderStatus.FILLED.value
                    else:
                        o.order_status=OrderStatus.PARTIALLY_FILLED.value

    def update_protection(self, action: str, *, at, price: float, mark_price: float | None = None, futures_last_price: float | None = None, accept=True, atomic=True):
        if self.connectivity!=Connectivity.CONNECTED: raise ConnectionError("cannot replace protection while disconnected")
        if action not in {"TIGHTEN_SL","UPDATE_TP"}: raise ValueError("unsupported protective update")
        if not self.protected: raise RuntimeError("existing protection is not confirmed")
        p=self.position; sl=next(o for o in self.exchange_orders.values() if o.order_status==OrderStatus.ACCEPTED.value and o.order_type=="STOP_LOSS"); tp=next(o for o in self.exchange_orders.values() if o.order_status==OrderStatus.ACCEPTED.value and o.order_type=="TAKE_PROFIT")
        if action=="TIGHTEN_SL":
            current_mark = mark_price if mark_price is not None else getattr(self,"_last_mark_price",None)
            if (p.side>0 and price<sl.trigger_price) or (p.side<0 and price>sl.trigger_price): raise ValueError("stop modification increases risk")
            if current_mark is None or not math.isfinite(float(current_mark)) or float(current_mark) <= 0:
                raise ValueError("current MARK_PRICE is required for stop replacement")
            if (p.side>0 and price>=current_mark) or (p.side<0 and price<=current_mark):
                raise ValueError("stop must remain on the protective side of current mark")
            risk=directional_downside_risk(p.average_entry,price,p.side,p.quantity,self.execution_config)
            if risk > self.trade_plan.maximum_planned_loss_usdt+1e-10: raise ValueError("updated SL exceeds risk budget")
            old=sl
        else:
            current_last = futures_last_price if futures_last_price is not None else getattr(self,"_last_futures_last_price",None)
            if current_last is None or not math.isfinite(float(current_last)) or float(current_last) <= 0:
                raise ValueError("current FUTURES_LAST_PRICE is required for take-profit replacement")
            if (p.side>0 and price<=current_last) or (p.side<0 and price>=current_last):
                raise ValueError("take-profit cannot be modified after its trigger market crossed")
            old=tp
        seq=sum(o.plan_id==sl.plan_id and o.order_type==old.order_type for o in self.orders.values())+1
        cid=f"{self.trade_plan.plan_id}:{self.position_id}:{old.order_type}:{seq}"
        new=ProtectiveOrder(cid,cid,old.plan_id,old.position_id,old.cycle_id,old.order_type,old.position_side,old.close_side, self.position.quantity,float(price),old.trigger_price_type,True,self._time(at),requested_stop_price=float(price),replacement_of=old.order_id)
        new.order_status=OrderStatus.SUBMITTED.value; self.orders[cid]=copy.deepcopy(new); self._event(at,"PROTECTIVE_REPLACEMENT_SUBMITTED",order_id=cid,replaces=old.order_id)
        if not accept:
            new.order_status=OrderStatus.REJECTED.value; self.orders[cid].order_status=OrderStatus.REJECTED.value; self.client_known[cid]=OrderStatus.REJECTED.value; self._event(at,"PROTECTIVE_REPLACEMENT_REJECTED",order_id=cid); return False
        new.order_status=OrderStatus.ACCEPTED.value; new.accepted_at=self._time(at); self.exchange_orders[cid]=copy.deepcopy(new); self.orders[cid]=copy.deepcopy(new); self.client_known[cid]=new.order_status
        self._event(at,"PROTECTIVE_REPLACEMENT_ACCEPTED",order_id=cid,accepted_quantity=new.quantity)
        old.order_status=OrderStatus.CANCELLED.value; self.orders[old.order_id].order_status=OrderStatus.CANCELLED.value; self.client_known[old.order_id]=OrderStatus.CANCELLED.value; self._event(at,"PREDECESSOR_PROTECTION_CANCELLED",order_id=old.order_id)
        return True

    def execution_snapshot(self):
        """Capture all mutable simulator state needed for deterministic continuation."""
        journal = {name: copy.deepcopy(getattr(self.account, name)) for name in sorted(JOURNAL_FIELDS)}
        state = {
            "schema_version": "PORTFOLIO_EXECUTION_STATE_V3",
            "execution_config": {"taker_fee_per_side": self.execution_config.taker_fee_per_side,
                                 "slippage_per_side": self.execution_config.slippage_per_side},
            "portfolio_execution_state": capture_execution_state(self.account),
            "account_output_journals": journal,
            "active_trade_plan": None if self.trade_plan is None else asdict(self.trade_plan),
            "protective_orders": [copy.deepcopy(asdict(x)) for x in self.orders.values()],
            "exchange_orders": [copy.deepcopy(asdict(x)) for x in self.exchange_orders.values()],
            "exchange_confirmed_order_state": {k: v.order_status for k, v in self.exchange_orders.items()},
            "client_known_order_state": copy.deepcopy(self.client_known),
            "connectivity_state": self.connectivity.value,
            "model_enabled": self.model_enabled,
            "unsupported": self.unsupported,
            "ambiguous_count": self.ambiguous_count,
            "liquidation_count": self.liquidation_count,
            "last_processed_event_id": self.last_event_id,
            "position_reconciliation_state": self.position_reconciliation_state,
            "last_market_at": self.last_market_at,
            "client_known_position_qty": self.client_known_position_qty,
            "client_known_position_id": self.client_known_position_id,
            "unprotected_exposure_seconds": self.unprotected_exposure_seconds,
            "unknown_protection_seconds": self.unknown_protection_seconds,
            "maximum_unprotected_notional": self.maximum_unprotected_notional,
            "resulting_unprotected_loss": self.resulting_unprotected_loss,
            "events": copy.deepcopy(self.events),
            "seen_client_order_ids": sorted(self._seen_client_ids),
            "plan_identity_records": copy.deepcopy(self.plan_identity_records),
            "last_mark_price": getattr(self,"_last_mark_price",None),
            "last_futures_last_price": getattr(self,"_last_futures_last_price",None),
            "execution_ledger": copy.deepcopy(self.execution_ledger),
            "processed_market_event_ids": sorted(self.processed_market_event_ids),
            "processed_market_payloads": copy.deepcopy(self.processed_market_payloads),
            "processed_funding_settlement_ids": sorted(self.processed_funding_settlement_ids),
            "processed_funding_payloads": copy.deepcopy(self.processed_funding_payloads),
            "duplicate_funding_delivery_count": self.duplicate_funding_delivery_count,
            "execution_sequence": self._execution_sequence,
            "ledger_state": copy.deepcopy(self._ledger_state),
        }
        return state

    @classmethod
    def restore_snapshot(cls, account: PolicyAccount | None, snapshot: Mapping[str, Any]):
        if snapshot.get("schema_version") != "PORTFOLIO_EXECUTION_STATE_V3":
            raise ValueError("unsupported V3 snapshot")
        required={"schema_version","execution_config","portfolio_execution_state","account_output_journals","active_trade_plan","protective_orders","exchange_orders","exchange_confirmed_order_state","client_known_order_state","connectivity_state","model_enabled","unsupported","ambiguous_count","liquidation_count","last_processed_event_id","position_reconciliation_state","last_market_at","client_known_position_qty","client_known_position_id","unprotected_exposure_seconds","unknown_protection_seconds","maximum_unprotected_notional","resulting_unprotected_loss","events","seen_client_order_ids","plan_identity_records","last_mark_price","last_futures_last_price","execution_ledger","processed_market_event_ids","processed_market_payloads","processed_funding_settlement_ids","processed_funding_payloads","duplicate_funding_delivery_count","execution_sequence","ledger_state"}
        if set(snapshot)!=required: raise ValueError(f"V3 snapshot field coverage mismatch: missing={sorted(required-set(snapshot))}, extra={sorted(set(snapshot)-required)}")
        payload = snapshot["portfolio_execution_state"]
        journals = snapshot.get("account_output_journals")
        if journals is None:
            if any(payload["output_journal"].values()):
                raise ValueError("snapshot omits output journals required for complete V3 restore")
            journals = {name: [] for name in JOURNAL_FIELDS}
        if set(journals) != JOURNAL_FIELDS or any(len(journals[n]) != payload["output_journal"][n] for n in JOURNAL_FIELDS):
            raise ValueError("snapshot output journal coverage or offsets mismatch")
        restored, _ = restore_execution_state(payload, journal_prefixes=copy.deepcopy(journals))
        if account is not None:
            supplied = capture_execution_state(account)
            if supplied["account_state"] != payload["account_state"]:
                raise ValueError("external account state does not match snapshot")
            for name in JOURNAL_FIELDS:
                if list(getattr(account, name)) != journals[name]:
                    raise ValueError(f"external account journal does not match snapshot: {name}")
        cfg = ExecutionCostConfig(**snapshot["execution_config"])
        sim = cls(account=restored, execution_config=cfg,
                  connectivity=Connectivity(snapshot["connectivity_state"]),
                  model_enabled=snapshot["model_enabled"],
                  last_event_id=snapshot.get("last_processed_event_id"),
                  position_reconciliation_state=snapshot["position_reconciliation_state"],
                  last_market_at=snapshot.get("last_market_at"),
                  client_known_position_qty=snapshot["client_known_position_qty"],
                  client_known_position_id=snapshot["client_known_position_id"],
                  unprotected_exposure_seconds=snapshot.get("unprotected_exposure_seconds", 0.0),
                  unknown_protection_seconds=snapshot.get("unknown_protection_seconds", 0.0),
                  maximum_unprotected_notional=snapshot.get("maximum_unprotected_notional", 0.0),
                  resulting_unprotected_loss=snapshot.get("resulting_unprotected_loss", 0.0),
                  duplicate_funding_delivery_count=int(snapshot["duplicate_funding_delivery_count"]),
                  unsupported=snapshot["unsupported"],
                  ambiguous_count=snapshot["ambiguous_count"],
                  liquidation_count=snapshot["liquidation_count"],
                  plan_identity_records=copy.deepcopy(snapshot["plan_identity_records"]), execution_ledger=copy.deepcopy(snapshot["execution_ledger"]), processed_market_event_ids=set(snapshot["processed_market_event_ids"]), processed_market_payloads=copy.deepcopy(snapshot["processed_market_payloads"]), processed_funding_settlement_ids=set(snapshot["processed_funding_settlement_ids"]), processed_funding_payloads=copy.deepcopy(snapshot["processed_funding_payloads"]), _execution_sequence=int(snapshot["execution_sequence"]), _ledger_state=copy.deepcopy(snapshot["ledger_state"]))
        sim.trade_plan = None if snapshot.get("active_trade_plan") is None else TradePlan(**snapshot["active_trade_plan"])
        sim.orders = {raw["order_id"]: ProtectiveOrder(**copy.deepcopy(raw)) for raw in snapshot["protective_orders"]}
        sim.exchange_orders = {raw["order_id"]: ProtectiveOrder(**copy.deepcopy(raw)) for raw in snapshot["exchange_orders"]}
        sim.client_known = copy.deepcopy(snapshot["client_known_order_state"])
        sim.events = copy.deepcopy(snapshot["events"])
        sim._seen_client_ids = set(snapshot["seen_client_order_ids"])
        sim._last_mark_price=snapshot.get("last_mark_price")
        sim._last_futures_last_price=snapshot.get("last_futures_last_price")
        return sim
