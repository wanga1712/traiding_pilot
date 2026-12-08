from __future__ import annotations
from .portfolio_snapshot import ABS_TOLERANCE_USDT

def compare_accounts(reference, restored, *, market_futures, market_spot, reference_trace, restored_trace, tolerance=ABS_TOLERANCE_USDT):
    if reference is restored or reference.spot is restored.spot or reference.futures is restored.futures:
        return {"status":"REJECT_SHARED_ACCOUNT","comparison_count":0,"failures":[{"field":"identity"}]}
    if not reference_trace or not restored_trace:
        return {"status":"NOT_EVALUATED","comparison_count":0,"failures":[]}
    def pos(account, role, field):
        value=getattr(account.futures,role)
        return None if value is None else getattr(value,field)
    values={"spot_cash":(reference.spot.cash,restored.spot.cash,"cash"),"spot_quantity":(reference.spot.eth,restored.spot.eth,"quantity"),"free_collateral":(reference.futures.free_collateral,restored.futures.free_collateral,"collateral"),"used_margin":(reference.futures.margin_used(),restored.futures.margin_used(),"margin"),"primary_quantity":(pos(reference,"primary","quantity"),pos(restored,"primary","quantity"),"quantity"),"primary_entry":(pos(reference,"primary","average_entry"),pos(restored,"primary","average_entry"),"entry"),"hedge_quantity":(pos(reference,"hedge","quantity"),pos(restored,"hedge","quantity"),"quantity"),"hedge_entry":(pos(reference,"hedge","average_entry"),pos(restored,"hedge","average_entry"),"entry"),"fees":(reference.futures.entry_fees+reference.futures.exit_fees+reference.futures.liquidation_fees,restored.futures.entry_fees+restored.futures.exit_fees+restored.futures.liquidation_fees,"fee"),"funding":(reference.futures.funding_costs,restored.futures.funding_costs,"funding"),"equity":(reference.equity(market_futures,market_spot),restored.equity(market_futures,market_spot),"equity")}
    maxima={k:0.0 for k in ("equity","collateral","margin","quantity","fee","funding")}; failures=[]
    for name,(expected,actual,category) in values.items():
        if expected is None or actual is None:
            if expected is not actual: failures.append({"field":name,"expected":expected,"actual":actual})
            continue
        error=abs(float(expected)-float(actual))
        key=category if category in maxima else None
        if key: maxima[key]=max(maxima[key],error)
        if error>tolerance: failures.append({"field":name,"expected":expected,"actual":actual,"error":error})
    if len(reference_trace)!=len(restored_trace): failures.append({"field":"trace_length","expected":len(reference_trace),"actual":len(restored_trace)})
    for i,(expected,actual) in enumerate(zip(reference_trace,restored_trace)):
        if expected!=actual: failures.append({"index":i,"field":"trace_event","expected":expected,"actual":actual})
    for name in ("cycle_id","risk_cycle_id","lifecycle_state","liquidation_count"):
        if getattr(reference,name)!=getattr(restored,name): failures.append({"field":name,"expected":getattr(reference,name),"actual":getattr(restored,name)})
    count=min(len(reference_trace),len(restored_trace))
    if count==0: return {"status":"NOT_EVALUATED","comparison_count":0,"max_errors":maxima,"failures":failures}
    return {"status":"PARITY_FAIL" if failures else "PASS","comparison_count":count,"max_errors":maxima,"failures":failures}
