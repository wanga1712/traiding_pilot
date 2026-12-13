"""Executed delayed management responses under frozen validity rules."""
import json
from dataclasses import replace
from pathlib import Path
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator,TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController
from crypto_trading_bot.research_v2.gpu_ai_policy.stale_requests import make_request,validate_request
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
T=pd.Timestamp('2020-03-01T00:00:00Z')
ART=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04e_connectivity_resilience_revision2_v3')
def make():
 p=TradePlan('stale-plan',T.isoformat(),T.isoformat(),'LONG','MARKET',100.,.1,95.,110.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
 x=ExchangeSimulator(PolicyAccount(.6,'HOLD'));x.submit_plan(p,at=T);return x
def run_case(kind,delay):
 x=make();request=make_request(x,T);at=T+pd.Timedelta(seconds=delay)
 if kind=='stale_market':request=replace(request,market_data_at=(T-pd.Timedelta(minutes=3)).isoformat(),expires_at=(T+pd.Timedelta(minutes=20)).isoformat())
 if kind=='previous_position':request=replace(request,position_id='old-position')
 if kind=='previous_plan':request=replace(request,plan_id='old-plan')
 if kind=='invalidated_protection':
  x.update_protection('TIGHTEN_SL',at=T+pd.Timedelta(seconds=1),price=96.,mark_price=100.,futures_last_price=100.)
 if kind=='unresolved_reconciliation':x.disconnect(T+pd.Timedelta(seconds=1))
 if kind=='closed_position':
  x.process_minute(at=T+pd.Timedelta(seconds=1),futures_last={'FUTURES_LAST_PRICE':94.},futures_mark={'FUTURES_MARK_PRICE':94.},market_event_id='closed-'+str(delay))
 if kind=='expired':request=replace(request,expires_at=(T+pd.Timedelta(seconds=4)).isoformat())
 reason=validate_request(x,request,at)
 before=len([e for e in x.execution_ledger if e['event_type']=='MANAGEMENT_REDUCTION_FILLED'])
 executed=False;error=None
 if reason=='VALID':
  try:
   x.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':100.},futures_mark={'FUTURES_MARK_PRICE':100.},market_event_id='response-'+kind+str(delay))
   result=DynamicManagementController(x).apply('REDUCE_25_PERCENT',at=at,futures_price=100.,mark_price=100.,market_data_at=at,expected_position_id=request.position_id)
   executed=bool(result['executed'])
  except Exception as exc:error=type(exc).__name__+':'+str(exc)
 after=len([e for e in x.execution_ledger if e['event_type']=='MANAGEMENT_REDUCTION_FILLED'])
 safety=measure_safety_evidence(x)
 expected_valid=kind=='valid' and delay<=120
 passed=(reason=='VALID')==expected_valid and (after-before==1 if expected_valid else after-before==0) and (executed==expected_valid) and safety['accounting_residual_abs_usdt']<=1e-8
 return {'case_id':kind+'_'+str(delay),'classification':'CONTROLLED_FAULT_INJECTION','delay_seconds':delay,'request_validity':reason,'attempted_submissions':int(reason=='VALID'),'rejections':int(reason!='VALID'),'executions':after-before,'executed':executed,'error':error,'actual_executed_events':[e['event_type'] for e in x.execution_ledger],'accounting_residual':safety['accounting_residual_abs_usdt'],'passed':passed}
CASES=[('valid',5),('valid',30),('valid',120),('valid',900),('expired',5),('stale_market',120),('closed_position',30),('previous_position',30),('previous_plan',30),('invalidated_protection',30),('unresolved_reconciliation',30)]
if __name__=='__main__':
 cases=[run_case(*c) for c in CASES]
 (ART/'stale_response_results_v3.json').write_text(json.dumps({'classification':'CONTROLLED_FAULT_INJECTION','validity_contract':{'ttl_seconds':120,'market_max_age_seconds':120,'position_plan_and_protection_binding':True},'cases':cases,'passed':sum(c['passed'] for c in cases)},indent=2))
 print({'cases':len(cases),'passed':sum(c['passed'] for c in cases),'failed':[c['case_id'] for c in cases if not c['passed']]})
 assert all(c['passed'] for c in cases)
