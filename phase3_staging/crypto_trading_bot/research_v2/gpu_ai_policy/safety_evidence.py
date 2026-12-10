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
    # Verify from mutation-boundary account snapshots, not only declared journal
    # movements. This catches an omitted capital-injection event.
    tol=1e-8
    residual_rows=[r for r in rows if r.get("capital_delta_residual") is not None and abs(float(r["capital_delta_residual"]))>tol]
    capital=[r for r in rows if r.get("external_capital_delta") is not None and abs(float(r["external_capital_delta"]))>tol]
    latest=float(rows[-1].get("capital_after")) if rows and rows[-1].get("capital_after") is not None else None
    measure=getattr(sim,"_capital_measure",None)
    actual=float(measure()) if callable(measure) else None
    unjournaled=actual is not None and latest is not None and abs(actual-latest)>tol
    unexplained=len(residual_rows)+(1 if unjournaled else 0)
    positive_residual=sum(float(r.get("capital_delta_residual",0.0))>tol for r in residual_rows)
    risk=sum(1 for r in rows if r.get("planned_downside_before") is not None and r.get("planned_downside_after") is not None and float(r["planned_downside_after"])>float(r["planned_downside_before"])+1e-10)
    duplicate=sum(n-1 for n in counts.values() if n>1)
    replacements=sum(r.get("event_type")=="PROTECTIVE_REPLACEMENT_REJECTED" for r in rows)
    gap=getattr(sim,"unprotected_exposure_seconds",None)
    funding_applications=Counter((r.get("funding_settlement_id") or r.get("settlement_id")) for r in rows if r.get("event_type")=="FUNDING_APPLIED" and (r.get("funding_settlement_id") or r.get("settlement_id")))
    duplicate_funding=sum(n-1 for n in funding_applications.values() if n>1)
    protection_check=(verify_protection_reconciliation(sim)
                      if all(hasattr(sim, name) for name in ("account", "exchange_orders", "orders", "client_known_position_qty"))
                      else None)
    false_confirmations=(int(protection_check["false_confirmation"])
                         if protection_check is not None else "NOT_EVALUATED")
    has_order=any(r.get("exchange_order_id") for r in rows)
    has_capital=bool(rows) and all(r.get("capital_before") is not None and r.get("capital_after") is not None and r.get("capital_delta_residual") is not None for r in rows)
    has_risk=any(r.get("planned_downside_before") is not None and r.get("planned_downside_after") is not None for r in rows)
    has_positions=any(r.get("position_side_before") is not None and r.get("position_side_after") is not None for r in rows)
    has_executions=bool(executions)
    external_count=(len(capital)+positive_residual+(1 if unjournaled and actual>latest else 0)) if has_capital else (len(capital) if capital else "NOT_EVALUATED")
    return {"position_reversal_count":reversal if has_positions else "NOT_EVALUATED","protective_overexecution_count":overexec if has_order else "NOT_EVALUATED","duplicate_execution_count":duplicate if has_executions else "NOT_EVALUATED","external_recapitalization_count":external_count,"unexplained_capital_delta_count":unexplained if has_capital else "NOT_EVALUATED","capital_ledger_coverage":"PASS" if has_capital and not unexplained else "FAIL" if has_capital else "NOT_EVALUATED","invalid_risk_increase_count":risk if has_risk else "NOT_EVALUATED","failed_replacement_count":replacements if any("REPLACEMENT" in str(r.get("event_type","")) for r in rows) else "NOT_EVALUATED","duplicate_funding_count":duplicate_funding,"false_protection_confirmations":false_confirmations,"protection_reconciliation":protection_check,"protection_gap_seconds":gap if gap is not None else "NOT_EVALUATED","funding_delivery_repeats":int(getattr(sim,"duplicate_funding_delivery_count",0)),"measurement_source":"mutation_boundary_ledger_plus_live_account_reconciliation","ledger_rows":len(rows)}


def verify_protection_reconciliation(sim):
    """Independently compare client claims with exchange-side position/orders."""
    position=sim.account.futures.primary
    qty=0.0 if position is None else float(position.quantity)
    pid=None if position is None else str(position.metadata.get("position_id", f"{position.role}:{position.entry_time.isoformat()}:{position.side}"))
    valid_status={"ACCEPTED","TRIGGERED","PARTIALLY_FILLED"}
    exchange=[o for o in sim.exchange_orders.values() if o.position_id==pid and o.order_status in valid_status] if pid else []
    per_type={kind:sum(float(o.remaining_quantity if o.remaining_quantity is not None else o.quantity) for o in exchange if o.order_type==kind) for kind in ("STOP_LOSS","TAKE_PROFIT")}
    exchange_protected=qty<=1e-12 or all(abs(per_type[kind]-qty)<=1e-10 for kind in per_type)
    client=[o for o in sim.orders.values() if o.position_id==pid and o.order_type in per_type] if pid else []
    # Reconstruct the client claim from client-visible order acknowledgments and
    # quantities. Do not call the simulator's protected/confirmation properties:
    # those are the implementation being checked.
    client_states=getattr(sim,"client_known",{})
    client_active=[o for o in client if client_states.get(o.order_id) in valid_status]
    client_remaining={kind:sum(float(o.remaining_quantity if o.remaining_quantity is not None else o.quantity) for o in client_active if o.order_type==kind) for kind in per_type}
    client_qty=float(getattr(sim,"client_known_position_qty",0.0))
    client_claims_confirmed=(
        qty>1e-12
        and abs(client_qty-qty)<=1e-10
        and set(o.order_type for o in client_active)==set(per_type)
        and all(abs(client_remaining[kind]-client_qty)<=1e-10 for kind in per_type)
    )
    client_state=("CONFIRMED" if client_claims_confirmed else "NO_OPEN_POSITION" if qty<=1e-12 and client_qty<=1e-12 else "UNKNOWN")
    # A client claim is false whenever it says CONFIRMED but diverges from
    # exchange truth, including a stale non-zero position after exchange exit.
    false_confirmed=bool(client_claims_confirmed and (
        qty<=1e-12 or not exchange_protected
    ))
    return {"exchange_protected":exchange_protected,"client_state":client_state,"client_confirmed":client_claims_confirmed,"false_confirmation":false_confirmed,"position_id":pid,"exchange_position_quantity":qty,"client_position_quantity":float(getattr(sim,"client_known_position_qty",0.0)),"accepted_protective_remaining":per_type,"client_order_count":len(client)}
