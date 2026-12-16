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

LIQUIDITY_CACHE=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet')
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

def file_sha(path):
 return sha(path) if Path(path).exists() else None

def checkpoint_identity(state):
 manifest=json.loads((ROOT/'prepared_state_manifest_v3.json').read_text())
 snap=manifest['compatibility']['initial_snapshot_hashes'].get(state['decision_group_id'])
 if not snap: raise ValueError(f'prepared snapshot identity missing: {state["decision_group_id"]}')
 return {'market_source_sha256':file_sha(MARKET),'funding_source_sha256':file_sha(FUNDING),'liquidity_cache_sha256':file_sha(LIQUIDITY_CACHE),'specification_sha256':file_sha(SPEC/'dataset_specification_v3.json'),'feature_registry_sha256':file_sha(SPEC/'feature_registry_v3.json'),'simulator_source_sha256':file_sha(Path('phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py')),'generator_source_sha256':file_sha(__file__),'initial_snapshot_sha256':snap,'decision_group_id':state['decision_group_id']}

def validate_outcome_keys(frame):
 required={'decision_group_id','candidate_id','horizon_hours'}
 if not required.issubset(frame): raise ValueError('checkpoint missing candidate/horizon keys')
 if frame.duplicated(['decision_group_id','candidate_id','horizon_hours']).any(): raise ValueError('duplicate checkpoint candidate/horizon keys')
 if set(frame.horizon_hours.astype(int))!={24,72,168}: raise ValueError('incomplete checkpoint horizons')
 if frame.candidate_id.nunique()!=19: raise ValueError('incomplete checkpoint candidate set')

def attach_verified_futures_liquidity(minutes,cache_frame=None):
 cache=(pd.read_parquet(LIQUIDITY_CACHE,columns=['open_time','futures_volume','liquidity_reference_futures_volume']) if cache_frame is None else cache_frame.copy())
 required={'open_time','futures_volume','liquidity_reference_futures_volume'}
 if not required.issubset(cache.columns): raise ValueError(f'liquidity source missing {sorted(required-set(cache.columns))}')
 cache['open_time']=pd.to_datetime(cache.open_time,utc=True)
 x=minutes.copy(); x['open_time']=pd.to_datetime(x.open_time,utc=True)
 x=minutes.drop(columns=["futures_volume","liquidity_reference_futures_volume"],errors="ignore")
 merged=x.merge(cache,on='open_time',how='left',validate='one_to_one',indicator=True,sort=False)
 if len(merged)!=len(x) or not merged._merge.eq('both').all(): raise ValueError('verified futures-liquidity timestamps do not align exactly')
 merged=merged.drop(columns='_merge')
 expected=merged.futures_volume.shift(1); valid=expected.notna()
 if not np.allclose(merged.loc[valid,'liquidity_reference_futures_volume'],expected[valid],rtol=0,atol=0): raise ValueError('liquidity reference is not exactly prior completed futures volume')
 merged['volume']=merged['futures_volume']
 return merged

def candidate_parameters(account,equity,reference,atr,direction,sl_atr,tp_r):
 side=1 if direction=='LONG' else -1
 stop=reference-side*sl_atr*atr; take=reference+side*sl_atr*tp_r*atr
 allowed,_=account._risk_sized_margin(side,account.futures.free_collateral,reference)
 max_qty=max(0.,float(allowed)*10/reference); budget=.05*equity
 qty=min(max_qty,budget/(sl_atr*atr+2*reference*(.0005+.0002))*.999)
 feasible=bool(qty>0 and stop>0 and take>0 and np.isfinite([qty,stop,take,budget]).all())
 return {'side':side,'stop':stop,'take_profit':take,'quantity':qty,'planned_risk_budget':budget,'feasible':feasible}

def run():
 began=time.monotonic()
 f,funding,_=hrs._load()
 f=attach_verified_futures_liquidity(f)
 assert f.open_time.min()>=START and f.open_time.max()<END
 hourly=hourly_bars(f)
 market=build_market_features(hourly).set_index('decision_at')
 market_cols=list(BASE_FEATURES)+[f'{tf}_{c}' for tf in ('4h','1d') for c in BASE_FEATURES]
 assert all(c in market for c in market_cols),set(market_cols)-set(market)
 # Pilot states are chosen by timestamp, feature readiness, and complete market windows only.
 ts=f.open_time
 by_time={t:i for i,t in enumerate(ts)}
 states=[]; exclusions={}
 run_mode=os.environ.get('STAGE04F_MODE','PILOT')
 management_enumeration=run_mode=='MANAGEMENT_ENUMERATION'
 full_mode=run_mode in {'FULL','MANAGEMENT_ENUMERATION'}
 if True:  # pilot and full execution share restored historical states
  state_manifest_path=ROOT/'prepared_state_manifest_v3.json'
  if not state_manifest_path.exists(): raise ValueError('prepared states have no compatibility manifest')
  state_manifest=json.loads(state_manifest_path.read_text()); comp=state_manifest.get('compatibility',{})
  from crypto_trading_bot.research_v2.gpu_ai_policy.single_historical_proof import MARKET,FUNDING
  checks={'market_source_sha256':file_sha(MARKET),'funding_source_sha256':file_sha(FUNDING),'liquidity_cache_sha256':file_sha(LIQUIDITY_CACHE),'feature_registry_sha256':file_sha(SPEC/'feature_registry_v3.json'),'dataset_specification_sha256':file_sha(SPEC/'dataset_specification_v3.json'),'simulator_source_sha256':file_sha(Path('phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py')),'generator_source_sha256':file_sha(__file__),'state_preparation_source_sha256':file_sha(Path('phase3_staging/scripts/prepare_stage04f_states_v3.py'))}
  for name,value in checks.items():
   if management_enumeration and name=='generator_source_sha256': continue
   if management_enumeration and name=='feature_registry_sha256' and comp.get(name)!=value:
    accepted=json.loads((ROOT/'full_entry_dataset_manifest_v3.json').read_text())
    registry=json.loads((SPEC/'feature_registry_v3.json').read_text())
    semantics=registry.get('management_feature_semantics',{}).get('time_since_last_management_decision',{})
    if (accepted.get('status')=='PASS' and accepted.get('post_fix_feature_mismatches')==0
        and accepted.get('source_hashes',{}).get('feature_registry')==comp.get(name)
        and semantics=={'unit':'minutes','absent_history':'null in model input','internal_controller_semantics':'unchanged; positive infinity when no prior decision'}):
     continue
   if comp.get(name)!=value: raise ValueError(f'incompatible prepared-state cache: {name}')
  if comp.get('entry_states_sha256')!=file_sha(ROOT/'entry_states_v3.parquet') or comp.get('entry_features_sha256')!=file_sha(ROOT/'entry_features_v3.parquet'): raise ValueError('prepared feature/state artifact hash mismatch')
  prepared=pd.read_parquet(ROOT/'entry_states_v3.parquet')
  prepared_features=pd.read_parquet(ROOT/'entry_features_v3.parquet').set_index('state_id')
  if len(prepared)!=state_manifest.get('state_count') or prepared.state_id.duplicated().any(): raise ValueError('prepared-state count/key mismatch')
  max_states=int(os.environ.get('STAGE04F_MAX_STATES','0'))
  pilot_targets={('TRAIN',.60),('TRAIN',.40),('DEVELOPMENT_VALIDATION',.60),('DEVELOPMENT_VALIDATION',.40)}
  pilot_selected=set()
  requested_ids=set(filter(None,os.environ.get('STAGE04F_STATE_IDS','').split(',')))
  for row in prepared.itertuples(index=False):
   if requested_ids and row.state_id not in requested_ids: continue
   key=(row.split,round(float(row.allocation_spot_fraction),2))
   if not full_mode and (key not in pilot_targets or key in pilot_selected): continue
   if os.environ.get('STAGE04F_ALLOCATION') and abs(float(row.allocation_spot_fraction)-float(os.environ['STAGE04F_ALLOCATION']))>1e-10: continue
   if max_states and len(states)>=max_states: break
   dt=pd.Timestamp(row.decision_at); i=int(row.index)+1
   if i+168*60>len(f) or ts.iloc[i+168*60-1]!=dt+pd.Timedelta(minutes=168*60-1): exclusions['INCOMPLETE_168H_WINDOW']=exclusions.get('INCOMPLETE_168H_WINDOW',0)+1; continue
   raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),'execution_context':json.loads(row.serialized_execution_context),'output_journal':{name:0 for name in JOURNAL_FIELDS}}
   account,_=restore_execution_state(deserialize_execution_state(json.dumps(raw,sort_keys=True)))
   feature=prepared_features.loc[row.state_id]
   if not np.isfinite(feature[market_cols].to_numpy(dtype=float)).all(): raise AssertionError('nonfinite market feature')
   states.append({'decision_group_id':row.state_id,'decision_at':dt,'available_at':pd.Timestamp(row.available_at),'market_cursor':i,'split':row.split,'spot_fraction':float(row.allocation_spot_fraction),'account':account,'market_features':feature[market_cols].to_dict(),'portfolio_features':feature[list(PORTFOLIO_FEATURES)].to_dict(),'initial_equity':account.equity(float(f.iloc[i-1].mark_close),float(f.iloc[i-1].spot_close))})
   pilot_selected.add(key)
   if not full_mode and len(pilot_selected)==len(pilot_targets): break
  if not states: raise RuntimeError('no eligible prepared historical states')
  print('FULL_STATES',len(states),exclusions,flush=True)
 if not full_mode: print('PILOT_STATES',[(s['decision_group_id'],str(s['decision_at'])) for s in states],flush=True)
 out=[]; candidates=[]; accounting=[]; branch_seconds=[]
 for s in states:
  checkpoint=ROOT/'checkpoints'/f"{s['decision_group_id']}.parquet"
  checkpoint_meta=checkpoint.with_suffix('.json')
  if full_mode and checkpoint.exists():
   if not checkpoint_meta.exists(): raise ValueError(f'incompatible checkpoint missing metadata: {checkpoint.name}')
   meta=json.loads(checkpoint_meta.read_text())
   expected_meta=checkpoint_identity(s)
   if meta.get('identity')!=expected_meta: raise ValueError(f'incompatible checkpoint identity: {checkpoint.name}')
   prior=pd.read_parquet(checkpoint)
   validate_outcome_keys(prior)
   if len(prior)!=57 or meta.get('row_count')!=len(prior): raise ValueError(f'incomplete checkpoint: {checkpoint.name}')
   keys=prior[['candidate_id','horizon_hours']].sort_values(['candidate_id','horizon_hours'])
   key_hash=hashlib.sha256(pd.util.hash_pandas_object(keys,index=False).values.tobytes()).hexdigest()
   if meta.get('candidate_horizon_keys_sha256')!=key_hash: raise ValueError(f'corrupt checkpoint keys: {checkpoint.name}')
   continue
  group_out_start=len(out); group_candidate_start=len(candidates); group_accounting_start=len(accounting)
  i=s['market_cursor']; dt=s['decision_at']; ref=float(f.iloc[i-1].futures_close); atr=float(s['market_features']['atr_14']); eq=s['initial_equity']; base=s['account']
  baseline={} if management_enumeration else {h:float(base.equity(float(f.iloc[i+h*60-1].mark_close),float(f.iloc[i+h*60-1].spot_close))) for h in HOURS}
  group=[('WAIT',None,None)]+[(direction,sl,tp) for direction in ('LONG','SHORT') for sl in (1.,2.,3.) for tp in (1.,2.,3.)]
  if management_enumeration and os.environ.get('STAGE04F_MANAGEMENT_MAX_CANDIDATES'): group=group[:int(os.environ['STAGE04F_MANAGEMENT_MAX_CANDIDATES'])]
  for direction,sl,tp_r in group:
   started=time.monotonic(); cid=f"{s['decision_group_id']}:{direction}:{sl}:{tp_r}"
   candidate={'decision_group_id':s['decision_group_id'],'candidate_id':cid,'direction':direction,'stop_distance_atr':sl,'take_profit_r':tp_r,'planned_at':dt,'execution_at':dt,'reference_price':ref,'atr':atr}
   candidates.append(candidate)
   if direction=='WAIT':
    if management_enumeration: continue
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':'NO_ACTION_REQUIRED','initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':0.,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   params=candidate_parameters(base,eq,ref,atr,direction,sl,tp_r)
   side=params['side']; stop=params['stop']; tp=params['take_profit']; budget=params['planned_risk_budget']; qty=params['quantity']
   candidate['requested_quantity']=qty; candidate['planned_risk_budget']=budget
   reason=None
   if qty<=0 or stop<=0 or tp<=0: reason='INFEASIBLE_RISK_OR_PRICE'
   if reason is None:
    plan=TradePlan(cid,dt.isoformat(),dt.isoformat(),direction,'MARKET',ref,qty,stop,tp,budget,.05,'FUTURES_MARK_PRICE',(dt+pd.Timedelta(minutes=2)).isoformat(),'APPROVED',decision_reference_price=ref,stop_distance_atr=sl,take_profit_distance_atr=sl*tp_r,decision_time_atr=atr)
    try: plan.validate()
    except Exception as x: reason=f'PLAN_VALIDATION:{type(x).__name__}:{x}'
   if reason:
    if management_enumeration: continue
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':'REJECTED','rejection_reason':reason,'initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':budget,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   sim=ExchangeSimulator(copy.deepcopy(base)); fill=float(f.iloc[i].futures_open); liquidity=estimate_causal_liquidity_quantity(float(f.iloc[i].liquidity_reference_futures_volume)); actual_qty=min(qty,liquidity)
   if actual_qty<=0: status='NO_FILL'; sim=None
   else:
    if management_enumeration: sim.account.begin_risk_cycle(dt,fill,float(f.iloc[i].spot_open))
    try: sim.submit_plan(plan,at=dt,entry_fill=fill,filled_quantity=actual_qty); status='EXECUTED' if actual_qty>=qty-1e-10 else 'PARTIALLY_EXECUTED'
    except Exception as x:
     reason=f'ENTRY:{type(x).__name__}:{x}'
     mutated=bool(sim.execution_ledger) and any(e.get('event_type')=='ENTRY_REJECTED' for e in sim.execution_ledger)
     status='FILLED_THEN_RISK_REJECTED' if mutated else 'REJECTED_BEFORE_EXECUTION'
     if not mutated: sim=None
   if sim is None:
    if management_enumeration: continue
    for h in HOURS: out.append({**candidate,'horizon_hours':h,'execution_status':status,'rejection_reason':reason,'initial_equity':eq,'terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'net_pnl':baseline[h]-eq,'entry_fees':0.,'exit_fees':0.,'funding_cashflows':0.,'planned_risk_budget':budget,'accounting_residual_usdt':0.,'protective_execution_reason':None})
    continue
   if status=='FILLED_THEN_RISK_REJECTED':
    if management_enumeration: continue
    ledger=sim.execution_ledger; residual=max((abs(float(x.get('capital_delta_residual') or 0.)) for x in ledger),default=0.)
    for h in HOURS:
     r=f.iloc[i+h*60-1]; terminal=sim.account.equity(float(r.mark_close),float(r.spot_close))
     spot_value=float(sim.account.spot.cash+sim.account.spot.eth*float(r.spot_close))
     initial_spot=float(base.spot.cash+base.spot.eth*float(f.iloc[i-1].spot_close))
     initial_futures=float(base.futures.equity(float(f.iloc[i-1].mark_close)))
     futures_net=float(sim.account.futures.equity(float(r.mark_close))-initial_futures)
     ef=sum(float(x.get('fee') or 0.) for x in ledger if x.get('event_type') in ('ENTRY_FILLED','ENTRY_PARTIALLY_FILLED'))
     xf=sum(float(x.get('fee') or 0.) for x in ledger if x.get('event_type')=='ENTRY_UNWIND_FILLED')
     gross=futures_net+ef+xf
     out.append({**candidate,'horizon_hours':h,'execution_status':status,'rejection_reason':reason,'initial_equity':eq,'terminal_equity':terminal,'baseline_terminal_equity':baseline[h],'action_value_bps':10000*(terminal-baseline[h])/eq,'net_pnl':terminal-eq,'gross_pnl':gross,'entry_fees':ef,'exit_fees':xf,'funding_cashflows':0.,'planned_risk_budget':budget,'total_portfolio_net_pnl':terminal-eq,'futures_trade_net_pnl':futures_net,'spot_valuation_change':spot_value-initial_spot,'planned_futures_risk':budget,'actual_futures_loss':max(0.,-futures_net),'actual_loss':max(0.,-futures_net),'risk_budget_overrun':max(0.,-futures_net-budget),'position_open_at_horizon':False,'accounting_residual_usdt':residual,'protective_execution_reason':None,'actual_fill_unwound':True})
    continue
   if management_enumeration:
    sim._dm.state.original_quantity=float(sim.position.quantity)
    enum_end=i+168*60
    for enum_k in range(i,enum_end):
     enum_r=f.iloc[enum_k]; enum_at=pd.Timestamp(enum_r.open_time)+pd.Timedelta(minutes=1)
     enum_prev=float(enum_r.liquidity_reference_futures_volume) if pd.notna(enum_r.liquidity_reference_futures_volume) else 0.
     sim.process_minute(at=enum_at,futures_last={'FUTURES_LAST_PRICE':float(enum_r.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(enum_r.mark_close)},spot={'SPOT_PRICE':float(enum_r.spot_close)},funding_rate=float(funding.get(enum_at,0.)),funding_settlement_id=f'binance-usdm-ethusdt:{enum_at.isoformat()}' if enum_at in funding else None,market_event_id=f'binance-usdm-ethusdt-1m:{enum_at.isoformat()}',futures_last_open=float(enum_r.futures_open),futures_last_high=float(enum_r.futures_high),futures_last_low=float(enum_r.futures_low),futures_mark_high=float(enum_r.mark_high),futures_mark_low=float(enum_r.mark_low),liquidity_quantity=estimate_causal_liquidity_quantity(enum_prev))
     if sim.position is not None:
      sim.account.risk_metrics(float(enum_r.mark_close),float(enum_r.spot_close))
     elif enum_k>i:
      break
    continue
   path=[]; open_path=[]; replayed=0
   end=i+168*60
   for k in range(i,end):
    r=f.iloc[k]; at=pd.Timestamp(r.open_time)+pd.Timedelta(minutes=1)
    if sim.position is not None:
     prev=float(r.liquidity_reference_futures_volume) if pd.notna(r.liquidity_reference_futures_volume) else 0.
     sim.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':float(r.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(r.mark_close)},spot={'SPOT_PRICE':float(r.spot_close)},funding_rate=float(funding.get(at,0.)),funding_settlement_id=f'binance-usdm-ethusdt:{at.isoformat()}' if at in funding else None,market_event_id=f'binance-usdm-ethusdt-1m:{at.isoformat()}',futures_last_open=float(r.futures_open),futures_last_high=float(r.futures_high),futures_last_low=float(r.futures_low),futures_mark_high=float(r.mark_high),futures_mark_low=float(r.mark_low),liquidity_quantity=estimate_causal_liquidity_quantity(prev))
     replayed+=1
    path.append(float(sim.account.equity(float(r.mark_close),float(r.spot_close))))
    open_path.append(sim.position is not None)
    if sim.position is None:
     tail=f.iloc[k+1:end].spot_close.to_numpy(dtype=float)
     fixed=float(sim.account.spot.cash+sim.account.futures.free_collateral)
     path.extend((fixed+float(sim.account.spot.eth)*tail).tolist())
     open_path.extend([False]*len(tail))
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
    horizon_row=f.iloc[i+h*60-1]; spot_value=float(base.spot.cash+base.spot.eth*float(horizon_row.spot_close)); initial_spot=float(base.spot.cash+base.spot.eth*float(f.iloc[i-1].spot_close)); initial_futures=float(base.futures.equity(float(f.iloc[i-1].mark_close))); horizon_futures=terminal-spot_value; futures_net=horizon_futures-initial_futures; actual_futures_loss=max(0.,-futures_net)
    hentry=sum(float(x.get('fee') or 0.) for x in subset if x.get('event_type') in ('ENTRY_FILLED','ENTRY_PARTIALLY_FILLED'))
    hexit=sum(float(x.get('fee') or 0.) for x in subset if x.get('event_type') in ('PROTECTIVE_ORDER_FILLED','LIQUIDATION_EXECUTED','MANAGEMENT_REDUCTION_FILLED'))
    hfund=sum(float(x.get('funding_cashflow') or 0.) for x in subset if x.get('event_type')=='FUNDING_APPLIED')
    hprotection=[x for x in subset if x.get('event_type')=='PROTECTIVE_ORDER_FILLED']
    out.append({**candidate,'horizon_hours':h,'execution_status':status,'initial_equity':eq,'terminal_equity':terminal,'baseline_terminal_equity':baseline[h],'action_value_bps':10000*(terminal-baseline[h])/eq,'net_pnl':terminal-eq,'gross_pnl':terminal-eq+hentry+hexit-hfund,'entry_fees':hentry,'exit_fees':hexit,'funding_cashflows':hfund,'planned_risk_budget':budget,'total_portfolio_net_pnl':terminal-eq,'futures_trade_net_pnl':futures_net,'spot_valuation_change':spot_value-initial_spot,'planned_futures_risk':budget,'actual_futures_loss':actual_futures_loss,'actual_loss':actual_futures_loss,'risk_budget_overrun':max(0.,actual_futures_loss-budget),'position_open_at_horizon':bool(open_path[h*60-1]),'liquidation':any(x.get('event_type')=='LIQUIDATION_EXECUTED' for x in subset),'accounting_residual_usdt':residual,'maximum_drawdown':float(np.max((hpeaks-hvals)/hpeaks)),'protective_execution_reason':None if not hprotection else hprotection[0].get('order_type'),'replayed_minutes':min(replayed,h*60)})
   branch_seconds.append(time.monotonic()-started)
  if full_mode and not management_enumeration:
   checkpoint=ROOT/'checkpoints'; checkpoint.mkdir(exist_ok=True)
   tmp=checkpoint/f"{s['decision_group_id']}.partial.parquet"; dest=checkpoint/f"{s['decision_group_id']}.parquet"
   group_frame=pd.DataFrame(out[group_out_start:]); validate_outcome_keys(group_frame)
   group_frame.to_parquet(tmp,index=False); tmp.replace(dest)
   meta_tmp=checkpoint/f"{s['decision_group_id']}.partial.json"; meta_tmp.write_text(json.dumps({'identity':checkpoint_identity(s),'row_count':len(group_frame),'candidate_horizon_keys_sha256':hashlib.sha256(pd.util.hash_pandas_object(group_frame[['candidate_id','horizon_hours']].sort_values(['candidate_id','horizon_hours']),index=False).values.tobytes()).hexdigest()},sort_keys=True,indent=2)+'\n'); meta_tmp.replace(checkpoint/f"{s['decision_group_id']}.json")
   del out[group_out_start:]; del candidates[group_candidate_start:]; del accounting[group_accounting_start:]
  elif management_enumeration:
   del out[group_out_start:]; del candidates[group_candidate_start:]; del accounting[group_accounting_start:]
  print('GROUP_DONE',s['decision_group_id'],round(time.monotonic()-began,2),flush=True)
  stop_after=int(os.environ.get('STAGE04F_STOP_AFTER_GROUPS','0'))
  if full_mode and stop_after and len(list((ROOT/'checkpoints').glob('*.parquet')))>=stop_after: break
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
