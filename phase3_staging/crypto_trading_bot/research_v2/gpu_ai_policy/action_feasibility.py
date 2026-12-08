"""Decision-time feasibility rules for V2 counterfactual actions."""
from __future__ import annotations

ACTIONS_BY_STATE = {
    "FLAT": ("SKIP", "OPEN_LONG", "OPEN_SHORT"),
    "PRIMARY_LONG": ("HOLD", "EXIT", "REDUCE_POSITION", "OPEN_HEDGE"),
    "PRIMARY_SHORT": ("HOLD", "EXIT", "REDUCE_POSITION", "OPEN_HEDGE"),
    "PRIMARY_OPEN": ("HOLD", "EXIT", "REDUCE_POSITION", "OPEN_HEDGE"),
    "HEDGED": ("HOLD", "EXIT", "REDUCE_POSITION", "CLOSE_HEDGE"),
    "HEDGE_ONLY": ("HOLD", "EXIT", "CLOSE_HEDGE"),
}

def enumerate_action_feasibility(account, context, event, *, min_notional=5.0):
    """Return all state-appropriate actions with decision-time feasibility."""
    primary, hedge = account.futures.primary, account.futures.hedge
    if primary is None:
        category = "HEDGE_ONLY" if hedge is not None else "FLAT"
    elif hedge is not None:
        category = "HEDGED"
    else:
        category = "PRIMARY_LONG" if primary.side > 0 else "PRIMARY_SHORT"
    actions = ACTIONS_BY_STATE[category]
    forced = context.get("mandatory_risk_exit")
    rows = []
    mark = float(event["futures_open"])
    spot = float(event["spot_open"])
    volume = float(event["volume"])
    for action in actions:
        feasible, reason = True, None
        if forced and action not in ("EXIT", "HOLD"):
            feasible, reason = False, "MANDATORY_RISK_EXIT"
        elif action == "OPEN_LONG" or action == "OPEN_SHORT":
            if account.futures.free_collateral <= 0:
                feasible, reason = False, "INSUFFICIENT_COLLATERAL"
            else:
                sized, report = account._risk_sized_margin(1 if action == "OPEN_LONG" else -1, account.futures.free_collateral, mark)
                capacity = min(1000.0, max(0.0, volume) * mark * 0.001)
                if not report.get("passes", False) or sized <= 0:
                    feasible, reason = False, "RISK_BUDGET"
                elif min(sized * 10.0, capacity) < min_notional:
                    feasible, reason = False, "MINIMUM_NOTIONAL_OR_LIQUIDITY"
        elif action == "OPEN_HEDGE":
            if primary is None:
                feasible, reason = False, "NO_PRIMARY"
            elif hedge is not None:
                feasible, reason = False, "HEDGE_ALREADY_OPEN"
            elif account.futures.free_collateral <= 0:
                feasible, reason = False, "INSUFFICIENT_COLLATERAL"
            else:
                desired = min(20.0, primary.margin, account.futures.free_collateral)
                sized, report = account._risk_sized_margin(-primary.side, desired, mark)
                capacity = min(1000.0, max(0.0, volume) * mark * 0.001)
                if not report.get("passes", False) or sized <= 0:
                    feasible, reason = False, "RISK_BUDGET"
                elif min(sized * 10.0, capacity) < min_notional:
                    feasible, reason = False, "MINIMUM_NOTIONAL_OR_LIQUIDITY"
        elif action == "REDUCE_POSITION" and primary is None:
            feasible, reason = False, "NO_PRIMARY"
        elif action == "CLOSE_HEDGE" and hedge is None:
            feasible, reason = False, "NO_HEDGE"
        elif action == "EXIT" and primary is None and hedge is None:
            feasible, reason = False, "NO_FUTURES_EXPOSURE"
        # HOLD is always decision-feasible; a later execution rejection remains an outcome.
        rows.append({"action": action, "feasible_at_decision": bool(feasible), "infeasibility_reason": reason, "state_category": category})
    return rows

