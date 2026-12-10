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

def enumerate_action_feasibility(account, context, event=None, *, min_notional=5.0):
    """Return feasibility from the causal decision-time account and context.

    ``event`` is retained for call compatibility but deliberately ignored: its
    execution-bar liquidity and prices are future outcomes, not feasibility inputs.
    """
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
    mark = float(context["futures_mark"])
    for action in actions:
        feasible, reason = True, None
        if forced and action not in ("EXIT", "HOLD"):
            feasible, reason = False, "MANDATORY_RISK_EXIT"
        elif action == "OPEN_LONG" or action == "OPEN_SHORT":
            if account.futures.free_collateral <= 0:
                feasible, reason = False, "INSUFFICIENT_COLLATERAL"
            else:
                sized, report = account._risk_sized_margin(1 if action == "OPEN_LONG" else -1, account.futures.free_collateral, mark)
                if not report.get("passes", False) or sized <= 0:
                    feasible, reason = False, "RISK_BUDGET"
                elif sized * 10.0 < min_notional:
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
                if not report.get("passes", False) or sized <= 0:
                    feasible, reason = False, "RISK_BUDGET"
                elif sized * 10.0 < min_notional:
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



def estimate_causal_liquidity_quantity(previous_completed_futures_volume, participation_rate: float = 0.01) -> float:
    """Frozen execution proxy: 1% of the prior completed USD-M kline base volume.

    This is not order-book liquidity and must only bound execution quantity; it
    is never an input to retrospective decision-time feasibility.
    """
    import math
    rate = float(participation_rate)
    if not math.isfinite(rate) or rate < 0 or rate > 1:
        raise ValueError("participation_rate must be finite and between 0 and 1")
    if previous_completed_futures_volume is None:
        return 0.0
    volume = float(previous_completed_futures_volume)
    if not math.isfinite(volume) or volume <= 0:
        return 0.0
    return volume * rate
