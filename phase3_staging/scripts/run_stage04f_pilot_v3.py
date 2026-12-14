"""Deterministic Stage 04F pilot; 2020 only, protected V3 exchange simulator."""
from __future__ import annotations
import copy, hashlib, json, os, time, resource
from pathlib import Path
import numpy as np
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy import historical_restore_scale as hrs
from crypto_trading_bot.research_v2.gpu_ai_policy.single_historical_proof import MARKET, FUNDING
from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import hourly_bars, build_market_features, portfolio_feature_row, PORTFOLIO_FEATURES
from crypto_trading_bot.research_v2.gpu_ai_policy.feature_causality import BASE_FEATURES
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state, serialize_execution_state, deserialize_execution_state, restore_execution_state, SCHEMA_VERSION, JOURNAL_FIELDS
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan, directional_downside_risk
from crypto_trading_bot.research_v2.gpu_ai_policy.action_feasibility import estimate_causal_liquidity_quantity

ROOT=Path(os.environ.get('STAGE04F_ARTIFACT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3'))
SPEC=Path('docs/research/stage04f_protected_trade_plan_dataset_v3')
ROOT.mkdir(parents=True,exist_ok=True)
HOURS=(24,72,168)
START=pd.Timestamp('2020-01-01T00:00:00Z'); SPLIT=pd.Timestamp('2020-07-01T00:00:00Z'); END=pd.Timestamp('2021-01-01T00:00:00Z')
def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''): h.update(b)
 return h.hexdigest()
def save(name,obj):
 (ROOT/name).write_text(json.dumps(obj,indent=2,sort_keys=True,default=str)+'\n')
def market_row(f,j):
 r=f.iloc[j]; return r

def run():
 began=time.monotonic()
 f,funding,_=hrs._load()
 assert f.open_time.min()>=START and f.open_time.max()<END
 hourly=hourly_bars(f.rename(columns={'spot_open':'open','spot_close':'close'}))
 market=build_market_features(hourly).set_index('decision_at')
 market_cols=list(BASE_FEATURES)+[f'{tf}_{c}' for tf in ('4h','1d') for c in BASE_FEATURES]
 assert all(c in market for c in market_cols),set(market_cols)-set(market)
 # Pilot states are chosen by timestamp, feature readiness, and complete market windows only.
 ts=f.open_time
 by_time={t:i for i,t in enumerate(ts)}
 states=[]; exclusions={}
 full_mode=os.environ.get('STAGE04F_MODE')=='FULL'
 if full_mode:
  prepared=pd.read_parquet(ROOT/'entry_states_v3.parquet')
  prepared_features=pd.read_parquet(ROOT/'entry_features_v3.parquet').set_index('state_id')
  max_states=int(os.environ.get('STAGE04F_MAX_STATES','0'))
  for row in prepared.itertuples(index=False):
   if os.environ.get('STAGE04F_ALLOCATION') and abs(float(row.allocation_spot_fraction)-float(os.environ['STAGE04F_ALLOCATION']))>1e-10: continue
   if max_states and len(states)>=max_states: break
   dt=pd.Timestamp(row.decision_at); i=int(row.index)+1
   if i+168*60>len(f) or ts.iloc[i+168*60-1]!=dt+pd.Timedelta(minutes=168*60-1): exclusions['INCOMPLETE_168H_WINDOW']=exclusions.get('INCOMPLETE_168H_WINDOW',0)+1; continue
   raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),'execution_context':json.loads(row.serialized_execution_context),'output_journal':{name:0 for name in JOURNAL_FIELDS}}
   account,_=restore_execution_state(deserialize_execution_state(json.dumps(raw,sort_keys=True)))
   feature=prepared_features.loc[row.state_id]
   if not np.isfinite(feature[market_cols].to_numpy(dtype=float)).all(): raise AssertionError('nonfinite market feature')
   states.append({'decision_group_id':row.state_id,'decision_at':dt,'available_at':pd.Timestamp(row.available_at),'market_cursor':i,'split':row.split,'spot_fraction':float(row.allocation_spot_fraction),'account':account,'market_features':feature[market_cols].to_dict(),'portfolio_features':feature[list(PORTFOLIO_FEATURES)].to_dict(),'initial_equity':account.equity(float(f.iloc[i-1].mark_close),float(f.iloc[i-1].spot_close))})
  print('FULL_STATES',len(states),exclusions,flush=True)
 else:
  for split,low,high in [('TRAIN',START+pd.Timedelta(days=60),SPLIT-pd.Timedelta(hours=168)),('DEVELOPMENT_VALIDATION',SPLIT+pd.Timedelta(hours=24),END-pd.Timedelta(hours=168))]:
   chosen=None
   for dt in market.index[(market.index>=low)&(market.index<high)]:
    if dt not in by_time: continue
    i=by_time[dt]; j=i+168*60-1
    if j>=len(f) or ts.iloc[j]!=dt+pd.Timedelta(minutes=168*60-1): exclusions['INCOMPLETE_WINDOW']=exclusions.get('INCOMPLETE_WINDOW',0)+1; continue
    feat=market.loc[dt,market_cols]
    if not np.isfinite(feat.to_numpy(dtype=float)).all() or float(feat['atr_14'])<=0: exclusions['FEATURE_WARMUP']=exclusions.get('FEATURE_WARMUP',0)+1; continue
    chosen=(dt,i,feat); break
   if chosen is None: raise RuntimeError(f'no eligible {split} pilot state')
   for frac in (.60,.40):
    if os.environ.get('STAGE04F_PILOT_ALLOCATION') and abs(frac-float(os.environ['STAGE04F_PILOT_ALLOCATION']))>1e-10: continue
    dt,i,feat=chosen; a=hrs._new_account(f.iloc[0],frac); e=hrs._event(next(f.iloc[i-1:i].itertuples(index=False)),i-1,funding); ctx=hrs._context(e,i-1,frac)
    snap=capture_execution_state(a,ctx); payload=json.loads(serialize_execution_state(snap))
    prow=portfolio_feature_row({'serialized_account_state':json.dumps(payload['account_state']),'serialized_execution_context':json.dumps(payload['execution_context']),'decision_at':dt})
    sid=f'pilot-{split}-{int(frac*100)}-{i}'
    states.append({'decision_group_id':sid,'decision_at':dt,'available_at':dt,'market_cursor':i,'split':split,'spot_fraction':frac,'account':a,'market_features':feat.to_dict(),'portfolio_features':prow,'initial_equity':a.equity(float(f.iloc[i-1].mark_close),float(f.iloc[i-1].spot_close))})
 if not full_mode: print('PILOT_STATES',[(s['decision_group_id'],str(s['decision_at'])) for s in states],flush=True)
 out=[]; candidates=[]; accounting=[]; branch_seconds=[]
 for s in states:
  if full_mode and (ROOT/'checkpoints'/f"{s['decision_group_id']}.parquet").exists(): continue
  group_out_start=len(out); group_candidate_start=len(candidates); group_accounting_start=len(accounting)
  i=s['market_cursor']; dt=s['decision_at']; ref=float(f.iloc[i-1].futures_close); atr=float(s['market_features']['atr_14']); eq=s['initial_equity']; base=s['account']
  baseline={h:float(base.equity(float(f.iloc[i+h*60-1].mark_close),float(f.iloc[i+h*60-1].spot_close))) for h in HOURS}
  group=[('WAIT',None,None)]+[(direction,sl,tp) for direction in ('LONG','SHORT') for sl in (1.,2.,3.) for tp in (1.,2.,3.)]
  for direction,sl,tp_r in group:
   started=time.monotonic(); cid=f"{s['decision_group_id']}:{direction}:{sl}:{tp_r}"
   candidate={'decision_group_id':s['decision_group_id'],'candidate_id':cid,'direction':direction,'stop_distance_atr':sl,'take_profit_r':tp_r,'planned_at':dt,'execution_at':dt,'reference_price':ref,'atr':atr}
   candidates.append(candidate)
   if direction=='WAIT':
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':'NO_ACTION_REQUIRED','initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':0.,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   side=1 if direction=='LONG' else -1; stop=ref-side*sl*atr; tp=ref+side*sl*tp_r*atr
   # Frozen risk engine caps margin; the candidate-specific stop then caps quantity.
   allowed_margin,_=base._risk_sized_margin(side,base.futures.free_collateral,ref)
   max_qty=max(0.,float(allowed_margin)*10/ref)
   budget=.05*eq
   stop_qty=budget/(sl*atr+2*ref*(.0005+.0002))*.999
   qty=min(max_qty,stop_qty)
   candidate['requested_quantity']=qty; candidate['planned_risk_budget']=budget
   reason=None
   if qty<=0 or stop<=0 or tp<=0: reason='INFEASIBLE_RISK_OR_PRICE'
   if reason is None:
    plan=TradePlan(cid,dt.isoformat(),dt.isoformat(),direction,'MARKET',ref,qty,stop,tp,budget,.05,'FUTURES_MARK_PRICE',(dt+pd.Timedelta(minutes=2)).isoformat(),'APPROVED',decision_reference_price=ref,stop_distance_atr=sl,take_profit_distance_atr=sl*tp_r,decision_time_atr=atr)
    try: plan.validate()
    except Exception as x: reason=f'PLAN_VALIDATION:{type(x).__name__}:{x}'
   if reason:
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':'REJECTED','rejection_reason':reason,'initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':budget,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   sim=ExchangeSimulator(copy.deepcopy(base)); fill=float(f.iloc[i].futures_open); liquidity=estimate_causal_liquidity_quantity(float(f.iloc[i-1].volume)); actual_qty=min(qty,liquidity)
   if actual_qty<=0: status='NO_FILL'; sim=None
   else:
    try: sim.submit_plan(plan,at=dt,entry_fill=fill,filled_quantity=actual_qty); status='EXECUTED' if actual_qty>=qty-1e-10 else 'PARTIALLY_EXECUTED'
    except Exception as x: status='REJECTED'; reason=f'ENTRY:{type(x).__name__}:{x}'; sim=None
   if sim is None:
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':status,'rejection_reason':reason,'initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':budget,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   path=[]; replayed=0
   end=i+168*60
   for k in range(i,end):
    r=f.iloc[k]; at=pd.Timestamp(r.open_time)+pd.Timedelta(minutes=1)
    if sim.position is not None:
     prev=float(f.iloc[k-1].volume) if k>0 else 0.
     sim.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':float(r.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(r.mark_close)},spot={'SPOT_PRICE':float(r.spot_close)},funding_rate=float(funding.get(at,0.)),funding_settlement_id=f'binance-usdm-ethusdt:{at.isoformat()}' if at in funding else None,market_event_id=f'binance-usdm-ethusdt-1m:{at.isoformat()}',futures_last_open=float(r.futures_open),futures_last_high=float(r.futures_high),futures_last_low=float(r.futures_low),futures_mark_high=float(r.mark_high),futures_mark_low=float(r.mark_low),liquidity_quantity=estimate_causal_liquidity_quantity(prev))
     replayed+=1
    path.append(float(sim.account.equity(float(r.mark_close),float(r.spot_close))))
    if sim.position is None:
     tail=f.iloc[k+1:end].spot_close.to_numpy(dtype=float)
     fixed=float(sim.account.spot.cash+sim.account.futures.free_collateral)
     path.extend((fixed+float(sim.account.spot.eth)*tail).tolist())
     break
   vals=np.asarray(path,dtype=float)
   if len(vals)!=168*60: raise AssertionError('incomplete valuation path')
   peaks=np.maximum.accumulate(np.r_[eq,vals])[1:]
   ledger=sim.execution_ledger; entry_fee=sum(float(x.get('fee') or 0.) for x in ledger if x.get('event_type') in ('ENTRY_FILLED','ENTRY_PARTIALLY_FILLED'))
   exit_fee=sum(float(x.get('fee') or 0.) for x in ledger if x.get('event_type') in ('PROTECTIVE_ORDER_FILLED','LIQUIDATION_EXECUTED','MANAGEMENT_REDUCTION_FILLED'))
   fund=sum(float(x.get('funding_cashflow') or 0.) for x in ledger if x.get('event_type')=='FUNDING_APPLIED')
   residual=max((abs(float(x.get('capital_delta_residual') or 0.)) for x in ledger),default=0.)
   protection=[x for x in ledger if x.get('event_type')=='PROTECTIVE_ORDER_FILLED']
   accounting.append({'candidate_id':cid,'residual':residual,'execution_count':sum(bool(x.get('execution_id')) for x in ledger),'replayed_minutes':replayed})
   event_times={x['event_id']:pd.Timestamp(x['time']) for x in sim.events}
   for h in HOURS:
    endpoint=dt+pd.Timedelta(hours=h)
    subset=[x for x in ledger if event_times.get(x.get('event_id'),pd.Timestamp.max.tz_localize('UTC'))<=endpoint]
    terminal=path[h*60-1]; hvals=vals[:h*60]; hpeaks=np.maximum.accumulate(np.r_[eq,hvals])[1:]
    hentry=sum(float(x.get('fee') or 0.) for x in subset if x.get('event_type') in ('ENTRY_FILLED','ENTRY_PARTIALLY_FILLED'))
    hexit=sum(float(x.get('fee') or 0.) for x in subset if x.get('event_type') in ('PROTECTIVE_ORDER_FILLED','LIQUIDATION_EXECUTED','MANAGEMENT_REDUCTION_FILLED'))
    hfund=sum(float(x.get('funding_cashflow') or 0.) for x in subset if x.get('event_type')=='FUNDING_APPLIED')
    hprotection=[x for x in subset if x.get('event_type')=='PROTECTIVE_ORDER_FILLED']
    out.append({**candidate,'horizon_hours':h,'execution_status':status,'initial_equity':eq,'terminal_equity':terminal,'baseline_terminal_equity':baseline[h],'action_value_bps':10000*(terminal-baseline[h])/eq,'net_pnl':terminal-eq,'gross_pnl':terminal-eq+hentry+hexit-hfund,'entry_fees':hentry,'exit_fees':hexit,'funding_cashflows':hfund,'planned_risk_budget':budget,'actual_loss':max(0.,eq-terminal),'risk_budget_overrun':max(0.,eq-terminal-budget),'liquidation':any(x.get('event_type')=='LIQUIDATION_EXECUTED' for x in subset),'accounting_residual_usdt':residual,'maximum_drawdown':float(np.max((hpeaks-hvals)/hpeaks)),'protective_execution_reason':None if not hprotection else hprotection[0].get('order_type'),'replayed_minutes':min(replayed,h*60)})
   branch_seconds.append(time.monotonic()-started)
  if full_mode:
   checkpoint=ROOT/'checkpoints'; checkpoint.mkdir(exist_ok=True)
   tmp=checkpoint/f"{s['decision_group_id']}.partial.parquet"; dest=checkpoint/f"{s['decision_group_id']}.parquet"
   pd.DataFrame(out[group_out_start:]).to_parquet(tmp,index=False); tmp.replace(dest)
   del out[group_out_start:]; del candidates[group_candidate_start:]; del accounting[group_accounting_start:]
  print('GROUP_DONE',s['decision_group_id'],round(time.monotonic()-began,2),flush=True)
 if full_mode:
  save('generation_progress_v3.json',{'scope':'FULL_IN_PROGRESS','eligible_states':len(states),'completed_checkpoints':len(list((ROOT/'checkpoints').glob('*.parquet'))),'exclusions':exclusions,'elapsed_seconds':time.monotonic()-began,'peak_self_rss_gib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024/1024})
  return
 # A pilot is separate from the full dataset and never labeled as complete evidence.
 pd.DataFrame([{k:v for k,v in s.items() if k not in ('account','market_features','portfolio_features')} for s in states]).to_parquet(ROOT/'pilot_entry_states_v3.parquet',index=False)
 pd.DataFrame(candidates).to_parquet(ROOT/'pilot_trade_plan_candidates_v3.parquet',index=False)
 pd.DataFrame(out).to_parquet(ROOT/'pilot_trade_plan_outcomes_v3.parquet',index=False)
 save('pilot_verification_v3.json',{'stage':'04F','scope':'PILOT_ONLY','states':len(states),'candidates':len(candidates),'outcomes':len(out),'branches_executed':len(accounting),'train_states':sum(s['split']=='TRAIN' for s in states),'validation_states':sum(s['split']=='DEVELOPMENT_VALIDATION' for s in states),'max_accounting_residual':max((x['residual'] for x in accounting),default=None),'elapsed_seconds':time.monotonic()-began,'replayed_minutes':sum(x['replayed_minutes'] for x in accounting),'peak_self_rss_gib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024/1024,'source_market_sha256':sha(MARKET),'source_funding_sha256':sha(FUNDING),'spec_sha256':sha(SPEC/'dataset_specification_v3.json'),'exclusions':exclusions,'branch_seconds':branch_seconds})
 print('PILOT_COMPLETE',len(out),round(time.monotonic()-began,2),flush=True)
if __name__=='__main__': run()
