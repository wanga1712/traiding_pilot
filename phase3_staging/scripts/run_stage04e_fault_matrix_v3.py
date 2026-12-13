"""Frozen 26-case controlled fault matrix with executed simulator events."""
import json
from pathlib import Path
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence, verify_protection_reconciliation
from run_stage04e_client_restart_v3 import run_case as restart_case
T=pd.Timestamp('2020-03-01T00:00:00Z')
ART=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04e_connectivity_resilience_revision2_v3')
def plan(cid,side='LONG'):
    return TradePlan('fault-'+str(cid),T.isoformat(),T.isoformat(),side,'MARKET',100.,.1,95. if side=='LONG' else 105.,110. if side=='LONG' else 90.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
def make(cid,side='LONG',**kw):
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.submit_plan(plan(cid,side),at=T,**kw); return x
def tick(x,n,last,mark=None,**kw):
    return x.process_minute(at=T+pd.Timedelta(minutes=n),futures_last={'FUTURES_LAST_PRICE':last},futures_mark={'FUTURES_MARK_PRICE':last if mark is None else mark},market_event_id=kw.pop('market_event_id',f'fault-{n}'),**kw)
def rejected(fn):
    try: fn()
    except (ValueError,RuntimeError,ConnectionError): return True
    return False
def filled(x,order_type):
    return any(e.get('event_type')=='PROTECTIVE_ORDER_FILLED' and e.get('order_type')==order_type and float(e.get('executed_quantity') or 0)>0 for e in x.execution_ledger)
def execute(cid):
    expected=''; observed=''; x=None; ok=False
    try:
        if cid==1:
            x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.disconnect(T); ok=rejected(lambda:x.submit_plan(plan(cid),at=T)) and x.position is None; expected='entry submission rejected while disconnected'
        elif cid==2:
            x=ExchangeSimulator(PolicyAccount(.6,'HOLD')); x.disconnect(T); tick(x,1,100); ok=x.position is None and not any(e['event_type'].startswith('ENTRY_') for e in x.execution_ledger); expected='unreceived entry creates no exposure'
        elif cid==3:
            x=make(cid,lose_ack=True); ok=x.position is not None and x.protected and not verify_protection_reconciliation(x)['client_confirmed']; expected='filled entry and protection survive lost acknowledgment'
        elif cid==4:
            x=make(cid,filled_quantity=.05); x.disconnect(T); tick(x,1,100); ok=x.position is not None and x.protected and any(e['event_type']=='ENTRY_PARTIALLY_FILLED' for e in x.execution_ledger); expected='partial actual exposure protected'
        elif cid==5:
            x=make(cid,accept_protection=False); ok=x.position is not None and not x.protected and x.protection_confirmation_state=='REJECTED'; expected='unprotected exposure detected'
        elif cid==6:
            x=make(cid,lose_ack=True); ok=x.protected and x.reconnect(T+pd.Timedelta(minutes=1)) and verify_protection_reconciliation(x)['client_confirmed']; expected='accepted protection reconciles after lost acknowledgment'
        elif cid in (7,8,9,10):
            side='LONG' if cid in (7,9) else 'SHORT'; x=make(cid,side); x.disconnect(T)
            typ='STOP_LOSS' if cid in (7,8) else 'TAKE_PROFIT'; px={7:94,8:106,9:111,10:89}[cid]; tick(x,1,px)
            ok=x.position is None and filled(x,typ); expected=typ+' executes exchange-side while disconnected'
        elif cid==11:
            x=make(cid); x.disconnect(T); tick(x,1,94,liquidity_quantity=.04); tick(x,2,94,liquidity_quantity=.04)
            fills=[e for e in x.execution_ledger if e['event_type']=='PROTECTIVE_ORDER_FILLED']
            ok=len(fills)==2 and all(float(e['executed_quantity'])>0 for e in fills) and len({e['execution_id'] for e in fills})==2 and x.position is not None and x.protected; expected='two distinct partial protective executions with remaining protection'
        elif cid==12:
            x=make(cid); old=next(o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS'); ok=not x.update_protection('TIGHTEN_SL',at=T+pd.Timedelta(minutes=1),price=97,mark_price=100,accept=False) and old.order_status=='ACCEPTED' and x.protected; expected='failed replacement preserves accepted stop'
        elif cid==13:
            x=make(cid); x.disconnect(T); c=DynamicManagementController(x); ok=rejected(lambda:c.apply('REDUCE_25_PERCENT',at=T+pd.Timedelta(minutes=1),futures_price=100,mark_price=100,market_data_at=T+pd.Timedelta(minutes=1),expected_position_id=x.position_id)) and x.position is not None and x.protected; expected='disconnected reduction rejected without altering protection'
        elif cid==14:
            x=make(cid); x.disconnect(T); tick(x,1,100,funding_settlement_id='f14',funding_rate=.001); ok=any(e['event_type']=='FUNDING_APPLIED' and e.get('funding_cashflow') is not None for e in x.execution_ledger); expected='funding settles during outage'
        elif cid==15:
            x=make(cid); tick(x,1,100,funding_settlement_id='f15',funding_rate=.001); before=sum(e['event_type']=='FUNDING_APPLIED' for e in x.execution_ledger); tick(x,2,100,funding_settlement_id='f15',funding_rate=.001); ok=before==1 and sum(e['event_type']=='FUNDING_APPLIED' for e in x.execution_ledger)==1 and x.duplicate_funding_delivery_count==1; expected='duplicate settlement is idempotent'
        elif cid==16:
            x=make(cid); x.disconnect(T); tick(x,1,94); ok=x.reconnect(T+pd.Timedelta(minutes=2)) and x.position is None; expected='closed exchange position reconciles flat'
        elif cid==17:
            x=make(cid); x.disconnect(T); liq=x.position.liquidation_price(.004,.0005); tick(x,1,liq-1); ok=x.liquidation_count==1 and x.position is None and x.reconnect(T+pd.Timedelta(minutes=2)); expected='liquidation reconciles flat'
        elif cid==18:
            x=make(cid,accept_protection=False); x.disconnect(T); ok=not x.reconnect(T+pd.Timedelta(minutes=1)) and x.position_reconciliation_state=='UNRESOLVED'; expected='missing protection blocks reconciliation'
        elif cid==19:
            x=make(cid); tick(x,1,94); ok=x.position is None and x.submit_plan(plan(cid),at=T+pd.Timedelta(minutes=2)) is None and x.position is None; expected='closed-position retry does not reopen'
        elif cid==20:
            x=make(cid); p=plan(cid); changed=TradePlan(**{**p.__dict__,'requested_quantity':.12}); ok=rejected(lambda:x.submit_plan(changed,at=T+pd.Timedelta(minutes=1))) and x.position is not None; expected='previous plan identity with changed payload rejected'
        elif cid==21:
            x=make(cid); tick(x,1,100,market_event_id='dup21'); before=len(x.execution_ledger); tick(x,1,100,market_event_id='dup21'); ok=len(x.execution_ledger)==before; expected='duplicate market delivery idempotent'
        elif cid==22:
            x=make(cid); tick(x,1,100,market_event_id='dup22'); before=len(x.execution_ledger); ok=rejected(lambda:tick(x,1,99,market_event_id='dup22')) and len(x.execution_ledger)==before; expected='conflicting duplicate rejected'
        elif cid==23:
            x=make(cid); tick(x,2,100); before=len(x.execution_ledger); ok=rejected(lambda:tick(x,1,100)) and len(x.execution_ledger)==before; expected='out-of-order event rejected'
        elif cid==24:
            x=make(cid); x.disconnect(T); tick(x,1,94); ok=x.position is None and x.client_known_position_qty>0 and x.reconnect(T+pd.Timedelta(minutes=2)); expected='exchange exit without client observation later reconciles'
        elif cid==25:
            x=make(cid); x.process_minute(at=T+pd.Timedelta(minutes=1),futures_last={'FUTURES_LAST_PRICE':94},futures_mark={},market_event_id='missing-mark'); ok=x.unsupported and x.position is not None and not filled(x,'STOP_LOSS'); expected='missing required mark source explicitly unsupported'
        elif cid==26:
            r=restart_case('fully_closed'); return {'case_id':26,'classification':'CONTROLLED_FAULT_INJECTION','initial_state':'protected open LONG','injected_fault':'independent client restart','actual_executed_events':r['missed_event_types'],'expected_behavior':'current exchange reconciled after client-only restore','observed_behavior':r['reconciled'],'measured_safety_invariants':r['safety'],'accounting_residual':r['safety']['accounting_residual_abs_usdt'],'status':'PASS' if r['pass'] else 'FAIL'},r['missed_exchange_ledger']
        safety=measure_safety_evidence(x)
        observed={'position_quantity':None if x.position is None else x.position.quantity,'protected':x.protected,'connectivity':x.connectivity.value,'reconciliation':x.position_reconciliation_state,'event_count':len(x.events)}
        if safety['missing_execution_identity_count']!=0 or safety['accounting_residual_abs_usdt']=='NOT_EVALUATED' or safety['accounting_residual_abs_usdt']>1e-8: ok=False
        rows=[{**e,'case_id':cid,'classification':'CONTROLLED_FAULT_INJECTION'} for e in x.execution_ledger]
        if not x.events: ok=False
        return {'case_id':cid,'classification':'CONTROLLED_FAULT_INJECTION','initial_state':'fresh simulator' if cid<=2 else 'protected position unless fault states otherwise','injected_fault':f'frozen_fault_{cid:02d}','actual_executed_events':[e['event'] for e in x.events],'expected_behavior':expected,'observed_behavior':observed,'measured_safety_invariants':safety,'accounting_residual':safety['accounting_residual_abs_usdt'],'status':'PASS' if ok else 'FAIL'},rows
    except Exception as exc:
        return {'case_id':cid,'classification':'CONTROLLED_FAULT_INJECTION','initial_state':'case setup','injected_fault':f'frozen_fault_{cid:02d}','actual_executed_events':[] if x is None else [e['event'] for e in x.events],'expected_behavior':expected,'observed_behavior':repr(exc),'measured_safety_invariants':{},'accounting_residual':'NOT_EVALUATED','status':'FAIL'},[]
if __name__=='__main__':
    cases=[]; ledger=[]
    for i in range(1,27):
        case,rows=execute(i); cases.append(case); ledger.extend(rows)
    ART.mkdir(parents=True,exist_ok=True)
    (ART/'controlled_fault_matrix_v3.json').write_text(json.dumps({'classification':'CONTROLLED_FAULT_INJECTION','cases':cases,'passed':sum(c['status']=='PASS' for c in cases),'failed':sum(c['status']=='FAIL' for c in cases)},indent=2,default=str))
    pd.DataFrame(ledger).to_parquet(ART/'controlled_fault_execution_ledger_v3.parquet',index=False)
    print(json.dumps({'passed':sum(c['status']=='PASS' for c in cases),'failed_cases':[c['case_id'] for c in cases if c['status']=='FAIL']}))
    assert all(c['status']=='PASS' for c in cases)
