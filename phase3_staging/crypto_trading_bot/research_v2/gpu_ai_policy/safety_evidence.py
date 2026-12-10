"""Conservative measurements from exchange execution evidence."""
from collections import Counter


def measure_safety_evidence(sim):
    events = list(sim.events)
    fill_events = [e for e in events if e.get("event") == "PROTECTIVE_ORDER_FILLED"]
    by_order = Counter(e.get("order_id") for e in fill_events)
    # The V3 event journal records fills but not original accepted quantity or capital
    # movements. Those metrics must remain unevaluated until the source ledger exists.
    return {
        "position_reversal_count": sum(1 for t in sim.account.trades if t.get("reason") == "POSITION_REVERSAL"),
        "protective_overexecution_count": "NOT_EVALUATED",
        "duplicate_execution_count": sum(n - 1 for n in by_order.values() if n > 1),
        "external_recapitalization_count": "NOT_EVALUATED",
        "invalid_risk_increase_count": "NOT_EVALUATED",
        "failed_replacement_count": sum(e.get("event") == "PROTECTIVE_REPLACEMENT_REJECTED" for e in events),
        "protection_gap_seconds": getattr(sim, "unprotected_exposure_seconds", None),
    }
