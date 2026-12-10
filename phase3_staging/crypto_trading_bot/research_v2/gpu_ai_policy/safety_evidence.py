"""Safety measurements derived from mutation-boundary execution ledger."""
from collections import Counter

def measure_safety_evidence(sim):
    rows=list(sim.execution_ledger)
    executions=[r for r in rows if r.get("execution_id") and (r.get("executed_quantity", 0) or r.get("event_type") in {"PROTECTIVE_ORDER_FILLED","MANAGEMENT_REDUCTION_FILLED","LIQUIDATION_EXECUTED","ENTRY_FILLED","ENTRY_PARTIALLY_FILLED"})]
    counts=Counter(r["execution_id"] for r in executions)
    reversal=sum(1 for r in rows if r.get("position_side_before") not in (None,"FLAT") and r.get("position_side_after") not in (None,"FLAT",r.get("position_side_before")))
    overexec=0
    totals=Counter()
    accepted={}
    for r in rows:
        oid=r.get("exchange_order_id")
        if r.get("event_type") in {"PROTECTIVE_ORDER_ACCEPTED","PROTECTIVE_REPLACEMENT_ACCEPTED"} and oid:
            accepted[oid]=float(r.get("accepted_quantity") or 0)
        if r.get("event_type")=="PROTECTIVE_ORDER_FILLED" and oid:
            totals[oid]+=float(r.get("executed_quantity") or 0)
    for oid,q in totals.items():
        if q>accepted.get(oid,0)+1e-10: overexec+=1
    capital=[r for r in rows if r.get("external_capital_delta") is not None and abs(float(r["external_capital_delta"]))>1e-12]
    risk=sum(1 for r in rows if r.get("planned_downside_before") is not None and r.get("planned_downside_after") is not None and float(r["planned_downside_after"])>float(r["planned_downside_before"])+1e-10)
    duplicate=sum(n-1 for n in counts.values() if n>1)
    replacements=sum(r.get("event_type")=="PROTECTIVE_REPLACEMENT_REJECTED" for r in rows)
    gap=getattr(sim,"unprotected_exposure_seconds",None)
    has_order=any(r.get("exchange_order_id") for r in rows)
    has_capital=any(r.get("external_capital_delta") is not None for r in rows)
    has_risk=any(r.get("planned_downside_before") is not None and r.get("planned_downside_after") is not None for r in rows)
    has_positions=any(r.get("position_side_before") is not None and r.get("position_side_after") is not None for r in rows)
    has_executions=bool(executions)
    return {"position_reversal_count":reversal if has_positions else "NOT_EVALUATED","protective_overexecution_count":overexec if has_order else "NOT_EVALUATED","duplicate_execution_count":duplicate if has_executions else "NOT_EVALUATED","external_recapitalization_count":len(capital) if has_capital else "NOT_EVALUATED","invalid_risk_increase_count":risk if has_risk else "NOT_EVALUATED","failed_replacement_count":replacements if any("REPLACEMENT" in str(r.get("event_type","")) for r in rows) else "NOT_EVALUATED","protection_gap_seconds":gap if gap is not None else "NOT_EVALUATED","measurement_source":"execution_ledger","ledger_rows":len(rows)}
