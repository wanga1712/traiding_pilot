"""Independent counterfactual branches over the repaired minute simulator."""
from __future__ import annotations
import copy
from .portfolio_snapshot import deserialize_execution_state, serialize_execution_state, restore_execution_state, execution_state_sha256
from .single_historical_proof import _advance
from .historical_restore_scale import _journal_delta, _advance_trace, HORIZON_MINUTES
from .action_feasibility import enumerate_action_feasibility
from .action_outcomes import derive_branch_outcome, action_value_bps, incremental_action_value

def candidate_execution_status(action, first_execution_orders):
    """Classify the candidate from its first execution event only."""
    if action in ('SKIP', 'HOLD'):
        return 'EXECUTED', action
    fills = [order for order in first_execution_orders if order.get('executed')]
    if fills:
        return 'EXECUTED', action
    if first_execution_orders:
        return 'REJECTED', None
    return 'NO_FILL', None

def execute_action_branch(snapshot, decision_context, market_events, action, *, require_complete=True, horizon_hours=24):
    """Restore a distinct account and execute action plus frozen continuation."""
    if not market_events:
        raise ValueError("empty measurement window")
    original_hash = execution_state_sha256(snapshot)
    prefixes = {k: [None] * snapshot["output_journal"][k] for k in snapshot["output_journal"]}
    account, context = restore_execution_state(deserialize_execution_state(serialize_execution_state(snapshot)), journal_prefixes=prefixes)
    if context is decision_context:
        raise AssertionError("restored execution context is shared")
    initial_marks = {"spot": float(decision_context["spot_mark"]), "mark": float(decision_context["futures_mark"])}
    initial_equity = float(account.equity(initial_marks["mark"], initial_marks["spot"]))
    traces, requested, executed = [], action, None
    pending_mandatory = False
    terminal_reason = "HORIZON_TERMINAL_CLOSE"
    for j, event in enumerate(market_events):
        # Candidate is applied on the first next-bar open. Mandatory protection
        # detected on a previous close executes at this next permissible open.
        if j == 0:
            current = action
        elif pending_mandatory:
            current = "EXIT" if (account.futures.primary is not None or account.futures.hedge is not None) else "SKIP"
            pending_mandatory = False
        elif j == len(market_events) - 1:
            current = "EXIT" if (account.futures.primary is not None or account.futures.hedge is not None) else "SKIP"
        else:
            current = "SKIP"
        before = {k: len(getattr(account, k)) for k in ("order_trace","order_rejections","lifecycle_events","trades","decisions","action_trace")}
        trace = _advance(account, context, event, current)
        trace["action_executed"] = current
        trace["spot_quantity"] = account.spot.eth
        trace["spot_cash"] = account.spot.cash
        trace["spot_mark"] = float(event["spot_close"])
        trace["spot_equity"] = account.spot.equity(float(event["spot_close"]))
        trace["futures_equity"] = account.futures.equity(float(event["mark_close"]))
        trace["primary_side"] = None if account.futures.primary is None else account.futures.primary.side
        trace["hedge_side"] = None if account.futures.hedge is None else account.futures.hedge.side
        trace["hedge_unrealized"] = 0.0 if account.futures.hedge is None else account.futures.hedge.unrealized(float(event["mark_close"]))
        trace["spot_slippage"] = account.spot_slippage
        trace["risk_cycle_started_at"] = None if account.risk_cycle_started_at is None else str(account.risk_cycle_started_at)
        trace["journal_delta"] = _journal_delta(account, before)
        trace["next_action"] = "EXIT" if pending_mandatory else "SKIP"
        traces.append(trace)
        executed = current if executed is None else executed
        pending_mandatory = trace.get("forced_reason") in ("RISK_DRAWDOWN_LIMIT","LIQUIDATION_BUFFER_LIMIT") and (account.futures.primary is not None or account.futures.hedge is not None)
        if trace.get("forced_reason") == "LIQUIDATION_EVENT":
            # liquidator already closed exposure under canonical simulator rules.
            pending_mandatory = False
    expected_minutes = int(horizon_hours) * 60
    if int(horizon_hours) not in (24, 72, 168):
        raise ValueError("horizon_hours must be 24, 72, or 168")
    if require_complete and len(traces) != expected_minutes:
        raise ValueError(f"incomplete {horizon_hours}-hour window: {len(traces)}")
    if execution_state_sha256(snapshot) != original_hash:
        raise AssertionError("original snapshot mutated by branch")
    # Candidate execution status is determined only by the first permissible
    # execution event. Later risk or terminal orders cannot validate/reclassify it.
    first_orders = traces[0].get('orders', [])
    status, executed_action = candidate_execution_status(action, first_orders)
    outcome = derive_branch_outcome(snapshot, initial_marks, traces[-1], traces, account, requested, executed_action, status, terminal_reason)
    return {"traces": traces, "account": account, "execution_context": context, "outcome": outcome, "snapshot_hash_unchanged": True, "actual_comparison_count": len(traces)}

def action_feasibility_for_snapshot(snapshot, context, event):
    prefixes = {k: [None] * snapshot["output_journal"][k] for k in snapshot["output_journal"]}
    account, _ = restore_execution_state(deserialize_execution_state(serialize_execution_state(snapshot)), journal_prefixes=prefixes)
    return enumerate_action_feasibility(account, context, event)

