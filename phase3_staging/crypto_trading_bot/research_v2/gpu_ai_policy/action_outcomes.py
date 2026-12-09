"""Accounting and action-value calculations for counterfactual branches."""
from __future__ import annotations

def action_value_bps(initial_total_equity, terminal_total_equity):
    initial = float(initial_total_equity)
    if initial <= 0:
        raise ValueError("action value requires positive initial equity")
    return 10000.0 * (float(terminal_total_equity) - initial) / initial

def incremental_action_value(candidate_bps, reference_bps):
    return float(candidate_bps) - float(reference_bps)

def reconcile_branch(*, initial_equity, gross_market_pnl, execution_fees, signed_funding_cashflow, isolated_deficit_adjustment, terminal_equity):
    """Slippage is memo-only: simulator fills already include it."""
    residual = float(initial_equity) + float(gross_market_pnl) - float(execution_fees) + float(signed_funding_cashflow) + float(isolated_deficit_adjustment) - float(terminal_equity)
    return {
        "initial_equity": float(initial_equity), "gross_market_pnl": float(gross_market_pnl),
        "execution_fees": float(execution_fees), "signed_funding_cashflow": float(signed_funding_cashflow),
        "isolated_deficit_adjustment": float(isolated_deficit_adjustment),
        "terminal_equity": float(terminal_equity), "residual_usdt": residual,
        "component_count": 6,
    }

def initial_total_equity_from_snapshot(initial_snapshot, initial_marks):
    """Reconstruct portfolio equity using simulator collateral semantics.

    Futures free collateral excludes isolated margin allocated to open positions;
    that margin remains part of account equity and must be included exactly once.
    """
    start = initial_snapshot["account_state"]
    spot = start["spot"]
    futures = start["futures"]
    spot_equity = float(spot["cash"]) + float(spot["eth"]) * float(initial_marks["spot"])
    positions = [futures.get("primary"), futures.get("hedge")]
    used_margin = sum(0.0 if p is None else float(p["margin"]) for p in positions)
    unrealized = sum(
        0.0 if p is None else float(p["side"])
        * (float(initial_marks["mark"]) - float(p["average_entry"]))
        * float(p["quantity"])
        for p in positions
    )
    return spot_equity + float(futures["free_collateral"]) + used_margin + unrealized

def derive_branch_outcome(initial_snapshot, initial_marks, terminal_trace, branch_traces, terminal_account, requested_action, executed_action, execution_status, terminal_reason):
    from .historical_restore_scale import _accounting
    start = initial_snapshot["account_state"]
    initial_equity = initial_total_equity_from_snapshot(initial_snapshot, initial_marks)
    accounting = _accounting(initial_snapshot, branch_traces, initial_equity, initial_marks["mark"], initial_marks["spot"], expected_minutes=len(branch_traces))
    terminal_equity = float(terminal_trace["equity"])
    return {"initial_total_equity": initial_equity, "terminal_total_equity": terminal_equity,
        "initial_spot_equity": float(start["spot"]["cash"]) + float(start["spot"]["eth"]) * float(initial_marks["spot"]),
        "terminal_spot_equity": float(terminal_trace["spot_equity"]),
        "initial_futures_equity": initial_equity - (float(start["spot"]["cash"]) + float(start["spot"]["eth"]) * float(initial_marks["spot"])),
        "terminal_futures_equity": float(terminal_trace["futures_equity"]),
        "gross_pnl": accounting["gross_market_pnl"], "net_pnl": terminal_equity-initial_equity,
        "primary_pnl": None, "hedge_pnl": None,
        "entry_fees": float(terminal_account.futures.entry_fees)-float(start["futures"]["entry_fees"]),
        "exit_fees": float(terminal_account.futures.exit_fees)-float(start["futures"]["exit_fees"]),
        "liquidation_fees": float(terminal_account.futures.liquidation_fees)-float(start["futures"]["liquidation_fees"]),
        "slippage": accounting["slippage_included_in_fills_memo"],
        "signed_funding_cashflow": accounting["signed_funding_cashflow"],
        "isolated_deficit_adjustment": accounting["isolated_deficit_adjustment"],
        "maximum_drawdown": max((max(0.0, (initial_equity-float(x["equity"]))/initial_equity) for x in branch_traces), default=0.0),
        "minimum_equity": min([initial_equity]+[float(x["equity"]) for x in branch_traces]),
        "maximum_favorable_excursion": None, "maximum_adverse_excursion": None,
        "liquidation_count": sum(1 for x in branch_traces if x.get("forced_reason")=="LIQUIDATION_EVENT"),
        "mandatory_risk_exit_count": sum(1 for x in branch_traces if x.get("forced_reason") in ("RISK_DRAWDOWN_LIMIT","LIQUIDATION_BUFFER_LIMIT")),
        "requested_action": requested_action, "executed_action": executed_action, "execution_status": execution_status,
        "terminal_reason": terminal_reason, "action_value_bps": action_value_bps(initial_equity, terminal_equity),
        "accounting": accounting}
