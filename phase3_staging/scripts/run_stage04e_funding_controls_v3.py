"""Executed synthetic funding sign, duplicate, restart, and outage cases."""
import json
from pathlib import Path
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.client_restart import serialize_client,restore_client
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
T=pd.Timestamp('2020-03-01T00:00:00Z')
ART=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04e_connectivity_resilience_revision2_v3')
def run_case(side,rate,mode):
    p=TradePlan('fund-'+side+str(rate)+mode,T.isoformat(),T.isoformat(),side,'MARKET',100.,.1,95. if side=='LONG' else 105.,110. if side=='LONG' else 90.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'));x.submit_plan(p,at=T)
    if mode in ('disconnected','restart','duplicate_restart'): x.disconnect(T)
    client=json.loads(json.dumps(serialize_client(x))) if mode in ('restart','duplicate_restart') else None
    before=float(x.account.futures.free_collateral)
    at=T+pd.Timedelta(minutes=1); event='fund-control-'+side+str(rate)
    kw={'at':at,'futures_last':{'FUTURES_LAST_PRICE':100.},'futures_mark':{'FUTURES_MARK_PRICE':100.},'market_event_id':event,'funding_settlement_id':'settle-'+side+str(rate),'funding_rate':rate}
    x.process_minute(**kw)
    after=float(x.account.futures.free_collateral)
    if mode=='duplicate': x.process_minute(**{**kw,'at':at+pd.Timedelta(minutes=1),'market_event_id':event+'-redelivery'})
    if mode in ('restart','duplicate_restart'):
        restore_client(x,client);x.reconnect(at+pd.Timedelta(seconds=1))
        if mode=='duplicate_restart':x.process_minute(**{**kw,'at':at+pd.Timedelta(minutes=1),'market_event_id':event+'-redelivery'})
    settlements=[e for e in x.execution_ledger if e['event_type']=='FUNDING_APPLIED']
    cash=sum(float(e['funding_cashflow']) for e in settlements)
    expected_sign=-1 if side=='LONG' else 1
    expected_sign*=1 if rate>0 else -1
    safety=measure_safety_evidence(x)
    passed=len(settlements)==1 and (cash*expected_sign)>0 and abs(after-before-cash)<1e-10 and safety['duplicate_funding_count']==0 and safety['accounting_residual_abs_usdt']<=1e-8
    return {'case_id':side+'_'+('POSITIVE' if rate>0 else 'NEGATIVE')+'_'+mode,'classification':'CONTROLLED_FAULT_INJECTION','passed':passed,'signed_funding_cashflow':cash,'collateral_delta':after-before,'funding_execution_count':len(settlements),'duplicate_delivery_count':x.duplicate_funding_delivery_count,'connectivity_at_execution':settlements[0].get('connectivity_at_execution'),'accounting_residual':safety['accounting_residual_abs_usdt'],'actual_executed_events':[e['event_type'] for e in x.execution_ledger]}
if __name__=='__main__':
    cases=[run_case('LONG',.001,'disconnected'),run_case('SHORT',.001,'normal'),run_case('LONG',-.001,'normal'),run_case('SHORT',-.001,'normal'),run_case('LONG',.001,'duplicate'),run_case('SHORT',.001,'duplicate_restart'),run_case('SHORT',-.001,'restart')]
    (ART/'funding_controls_v3.json').write_text(json.dumps({'classification':'CONTROLLED_FAULT_INJECTION','cases':cases,'passed':sum(c['passed'] for c in cases)},indent=2))
    print({'cases':len(cases),'passed':sum(c['passed'] for c in cases)})
    assert all(c['passed'] for c in cases)
