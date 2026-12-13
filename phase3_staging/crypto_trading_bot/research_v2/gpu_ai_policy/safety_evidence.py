"""Safety measurements derived from mutation-boundary execution ledger."""
from collections import Counter

def measure_safety_evidence(sim):
    rows=list(sim.execution_ledger)
    economic_types={"PROTECTIVE_ORDER_FILLED","MANAGEMENT_REDUCTION_FILLED","LIQUIDATION_EXECUTED","ENTRY_FILLED","ENTRY_PARTIALLY_FILLED"}
    executions=[r for r in rows if r.get("event_type") in economic_types]
    missing_identity=sum(not isinstance(r.get("execution_id"),str) or not r.get("execution_id").strip() for r in executions)
    counts=Counter(r["execution_id"] for r in executions if r.get("execution_id"))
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
    max_residual=max([abs(float(r["capital_delta_residual"])) for r in rows if r.get("capital_delta_residual") is not None]+([abs(actual-latest)] if actual is not None and latest is not None else [0.0]))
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
    return {"position_reversal_count":reversal if has_positions else "NOT_EVALUATED","protective_overexecution_count":overexec if has_order else "NOT_EVALUATED","duplicate_execution_count":duplicate if has_executions else "NOT_EVALUATED","missing_execution_identity_count":missing_identity,"accounting_residual_abs_usdt":max_residual if has_capital else "NOT_EVALUATED","external_recapitalization_count":external_count,"unexplained_capital_delta_count":unexplained if has_capital else "NOT_EVALUATED","capital_ledger_coverage":"PASS" if has_capital and not unexplained else "FAIL" if has_capital else "NOT_EVALUATED","invalid_risk_increase_count":risk if has_risk else "NOT_EVALUATED","failed_replacement_count":replacements if any("REPLACEMENT" in str(r.get("event_type","")) for r in rows) else "NOT_EVALUATED","duplicate_funding_count":duplicate_funding,"false_protection_confirmations":false_confirmations,"protection_reconciliation":protection_check,"protection_gap_seconds":gap if gap is not None else "NOT_EVALUATED","funding_delivery_repeats":int(getattr(sim,"duplicate_funding_delivery_count",0)),"measurement_source":"mutation_boundary_ledger_plus_live_account_reconciliation","ledger_rows":len(rows)}


def verify_protection_reconciliation(sim):
    """Compare client-only knowledge with independently observed exchange truth."""
    from datetime import datetime, timezone
    position=sim.account.futures.primary
    exchange_qty=0.0 if position is None else float(position.quantity)
    exchange_pid=None if position is None else str(position.metadata.get("position_id", f"{position.role}:{position.entry_time.isoformat()}:{position.side}"))
    valid={"ACCEPTED","TRIGGERED","PARTIALLY_FILLED"}
    exchange=[o for o in sim.exchange_orders.values() if o.position_id==exchange_pid and o.order_status in valid] if exchange_pid else []
    kinds=("STOP_LOSS","TAKE_PROFIT")
    exchange_remaining={k:sum(float(o.remaining_quantity if o.remaining_quantity is not None else o.quantity) for o in exchange if o.order_type==k) for k in kinds}
    exchange_protected=exchange_qty<=1e-12 or all(abs(exchange_remaining[k]-exchange_qty)<=1e-10 for k in kinds)

    # Do not use exchange_pid/quantity to reconstruct what the client knows.
    client_pid=getattr(sim,"client_known_position_id",None)
    client_qty=float(getattr(sim,"client_known_position_qty",0.0))
    client_orders=[o for o in sim.orders.values() if o.position_id==client_pid and o.order_type in kinds] if client_pid else []
    known=getattr(sim,"client_known",{})
    client_active=[o for o in client_orders if known.get(o.order_id) in valid]
    client_remaining={k:sum(float(o.remaining_quantity if o.remaining_quantity is not None else o.quantity) for o in client_active if o.order_type==k) for k in kinds}
    client_claim=bool(client_pid and client_qty>1e-12 and all(abs(client_remaining[k]-client_qty)<=1e-10 for k in kinds))
    connected=getattr(getattr(sim,"connectivity",None),"value",None)=="CONNECTED"
    reconciled=getattr(sim,"position_reconciliation_state",None)=="RECONCILED"
    # A reconciled, connected client with a non-flat local position is
    # asserting that its position/protection view is current. Evaluate that
    # assertion independently of exchange state, then compare it to exchange
    # truth. This catches wrong client quantities and stale order identities.
    current_assertion=bool(connected and reconciled and client_pid and client_qty>1e-12 and client_active)
    def order_record(order, status):
        return {"position_id":order.position_id,"order_id":order.order_id,
                "order_type":order.order_type,"trigger_price":float(order.trigger_price),
                "remaining_quantity":float(order.remaining_quantity if order.remaining_quantity is not None else order.quantity),
                "order_status":status}
    client_order_records=sorted((order_record(o,known.get(o.order_id)) for o in client_active),key=lambda r:r["order_id"])
    exchange_order_records=sorted((order_record(o,o.order_status) for o in exchange if o.order_type in kinds),key=lambda r:r["order_id"])
    order_identity_match=(len(client_order_records)==len(exchange_order_records) and
                          all(c["position_id"]==e["position_id"] and c["order_id"]==e["order_id"] and
                              c["order_type"]==e["order_type"] and
                              abs(c["trigger_price"]-e["trigger_price"])<=1e-10 and
                              abs(c["remaining_quantity"]-e["remaining_quantity"])<=1e-10 and
                              c["order_status"]==e["order_status"]
                              for c,e in zip(client_order_records,exchange_order_records)))
    false_confirmed=bool(current_assertion and (
        not client_claim or exchange_pid!=client_pid
        or abs(exchange_qty-client_qty)>1e-10 or not exchange_protected or not order_identity_match
    ))
    current_claim=bool(current_assertion and client_claim and not false_confirmed)
    state_freshness="CURRENT" if connected and reconciled else "STALE_LAST_KNOWN" if client_pid or client_qty else "NO_CLIENT_STATE"
    ack_times=[o.accepted_at for o in client_active if getattr(o,"accepted_at",None)]
    ack=max(ack_times) if ack_times else None
    if client_claim and not current_claim: client_state="STALE_LAST_KNOWN"
    elif current_claim and not false_confirmed: client_state="CONFIRMED"
    elif not client_pid and client_qty<=1e-12: client_state="NO_OPEN_POSITION"
    else: client_state="UNKNOWN"
    return {"exchange_protected":exchange_protected,"client_state":client_state,"client_confirmed":current_claim,"client_current_confirmation_claim":current_assertion,"false_confirmation":false_confirmed,"last_known_client_state":{"position_id":client_pid,"quantity":client_qty,"orders":{k:client_remaining[k] for k in kinds},"order_details":client_order_records},"actual_exchange_state":{"position_id":exchange_pid,"quantity":exchange_qty,"orders":exchange_remaining,"order_details":exchange_order_records,"protected":exchange_protected},"acknowledgment_timestamp":ack,"state_freshness":state_freshness,"position_id":exchange_pid,"exchange_position_quantity":exchange_qty,"client_position_quantity":client_qty,"accepted_protective_remaining":exchange_remaining,"client_order_count":len(client_orders)}
