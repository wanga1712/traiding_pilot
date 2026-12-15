from __future__ import annotations
import hashlib, json, os, time
from pathlib import Path
import numpy as np
import pandas as pd
from . import historical_restore_scale as hrs
from .single_historical_proof import _add_indicators, _choose, _advance, MARKET, FUNDING
from .portfolio_snapshot import (capture_execution_state, serialize_execution_state, deserialize_execution_state,
    restore_execution_state, execution_state_sha256, SCHEMA_VERSION, JOURNAL_FIELDS)
from .counterfactual_engine import execute_action_branch, action_feasibility_for_snapshot
from .causal_feature_dataset import (load_2020_minutes, hourly_bars, build_market_features,
    build_portfolio_features_from_frame, causal_state_market_join, PORTFOLIO_FEATURES)
from .action_outcomes import incremental_action_value
from .parallel_execution import run_jobs

ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
ART=ROOT/'stage04b_full_dataset_v2'
PYTHON='/var/tmp/traiding_pilot_ui_workspace/.venv_bakeoff/bin/python'
ALLOCATIONS=(.60,.40); HORIZONS=(24,72,168)
TRAIN_END=pd.Timestamp('2020-07-01T00:00:00Z'); END=pd.Timestamp('2021-01-01T00:00:00Z')
SPEC={'stage':'04B-FULL-COUNTERFACTUAL-TRAINING-DATASET','controller':'SMA_BASELINE','decision_clock':'1H','allocations':[{'spot':.60,'futures':.40},{'spot':.40,'futures':.60}], 'horizons_hours':[24,72,168], 'primary_horizon_hours':24,'train':['2020-01-01T00:00:00Z','2020-07-01T00:00:00Z'],'validation':['2020-07-01T00:00:00Z','2021-01-01T00:00:00Z'],'purge_hours':168,'embargo_hours':24,'workers':2,'actions':'all decision-feasible actions enumerated at decision time','universe':'all hourly SMA_BASELINE portfolio states for both allocations with contiguous 168h input windows, after split hygiene'}

def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def digest_obj(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
def write_json(name,obj): (ART/name).write_text(json.dumps(obj,indent=2,sort_keys=True,default=str))

def _snapshot_json(snapshot):
 # serialize_execution_state returns validated UTF-8 bytes, not a mapping.
 return json.loads(serialize_execution_state(snapshot).decode('utf-8'))

def _restore_artifact_row(row):
 # Stage 03 artifacts retain economic account/context state but omit output journals.
 raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),
      'execution_context':json.loads(row.serialized_execution_context),
      'output_journal':{name:0 for name in JOURNAL_FIELDS}}
 snap=deserialize_execution_state(json.dumps(raw,sort_keys=True))
 account,context=restore_execution_state(snap)
 cursor=int(row.market_cursor)
 if int(context['market_cursor'])!=cursor or int(context['decision_index'])!=cursor:
  raise ValueError(f'artifact cursor mismatch for {row.state_id}')
 if pd.Timestamp(row.decision_at)!=pd.Timestamp(context['current_market_timestamp']):
  raise ValueError(f'artifact decision timestamp mismatch for {row.state_id}')
 return snap,context,account

def prep_states():
 f, funding, _=hrs._load()
 # Longest full 168h window must lie entirely inside 2020; minute data outside 2020 is discarded by _load.
 n=len(f); ts=pd.to_datetime(f.open_time,utc=True)
 contiguous=np.zeros(n,dtype=bool)
 if n>10080:
  bad=ts.diff().iloc[1:].to_numpy()!=np.timedelta64(60,'s'); miss=np.zeros(n,dtype=np.int32); miss[1:]=bad.astype(np.int32); csum=np.r_[0,np.cumsum(miss)]
  idx=np.arange(n-10080)
  contiguous[idx]=((csum[idx+10081]-csum[idx+1])==0)&(pd.to_datetime(f.decision_at.iloc[idx+10080],utc=True).astype('int64').to_numpy()<END.value)
 # Both canonical baseline allocations are simulated over identical observations.
 candidates=[]
 for spot_fraction in ALLOCATIONS:
  acct=hrs._new_account(f.iloc[0],spot_fraction); pending='SKIP'; label=int(spot_fraction*100)
  for i,row in enumerate(f.itertuples(index=False)):
   e=hrs._event(row,i,funding); ctx=hrs._context(e,i,spot_fraction)
   _advance(acct,ctx,e,pending)
   if pd.Timestamp(e['decision_at']).minute==0:
    dt=pd.Timestamp(e['decision_at'])
    if contiguous[i]:
     # Exclude 168h before split and 24h after split; validation leaves the 168h outcome tail inside 2020.
     split='TRAIN' if dt<TRAIN_END else 'DEVELOPMENT_VALIDATION'
     eligible=(dt>=pd.Timestamp('2020-01-01T00:00:00Z') and
       ((split=='TRAIN' and dt+pd.Timedelta(hours=168)<=TRAIN_END) or
        (split=='DEVELOPMENT_VALIDATION' and dt>=TRAIN_END+pd.Timedelta(hours=24) and dt+pd.Timedelta(hours=168)<END)))
     if eligible:
      state=hrs._state_row(acct,e,i,True); state_id=f'sma2020-{label}-{i:06d}'
      snap,ctx0=hrs._pre_snapshot(acct,e,i); ctx0['execution_config']['spot_fraction']=spot_fraction
      # Keep the serialized client/execution context aligned with the actual account allocation.
      snap['execution_context']['execution_config']['spot_fraction']=spot_fraction
      payload=_snapshot_json(snap)
      candidates.append({**state,'state_id':state_id,'allocation_spot_fraction':spot_fraction,'split':split,'available_at':dt,
        'serialized_account_state':json.dumps(payload['account_state'],sort_keys=True,default=str),
        'serialized_execution_context':json.dumps(payload['execution_context'],sort_keys=True,default=str),
        'snapshot':snap,'context':ctx0})
    pending=_choose(acct,ctx,e)
   else: pending='SKIP'
 # Re-run only the 2020 minute stream for the second allocation above. Clear nested objects after feature rows materialize.
 states=pd.DataFrame([{k:v for k,v in x.items() if k not in ('snapshot','context')} for x in candidates])
 if states.empty: raise RuntimeError('no eligible complete-window states')
 states['decision_at']=pd.to_datetime(states.decision_at,utc=True); states['available_at']=states.decision_at
 portfolio=build_portfolio_features_from_frame(states)
 minute=load_2020_minutes(MARKET); market=build_market_features(hourly_bars(minute)); market=market[(market.decision_at>=pd.Timestamp('2020-01-01',tz='UTC'))&(market.decision_at<END)].reset_index(drop=True)
 feature_cols=[x for x in market.columns if x not in ('market_row_id','decision_at','available_at')]
 joined, forward=causal_state_market_join(portfolio,market,feature_cols)
 if forward: raise AssertionError('forward feature availability')
 feature_view=joined[['state_id','decision_at','available_at',*PORTFOLIO_FEATURES,*feature_cols,'market_row_id','market_feature_at','market_feature_available_at_original','market_staleness_seconds','market_join_status']].copy()
 # Preserve snapshots in process memory keyed by state id for execution workers.
 snaps={x['state_id']:(x['snapshot'],x['context']) for x in candidates}
 states.to_parquet(ART/'states_v2.parquet',index=False); portfolio.to_parquet(ART/'portfolio_features_v2.parquet',index=False); feature_view.to_parquet(ART/'_state_model_features_v2.parquet',index=False)
 feas=[]; jobs=[]
 for x in candidates:
  rows=action_feasibility_for_snapshot(x['snapshot'],x['context'],None)
  for r in rows:
   feas.append({'state_id':x['state_id'],'decision_at':x['decision_at'],'allocation_spot_fraction':x['allocation_spot_fraction'],'split':x['split'],**r})
   if r['feasible_at_decision']:
    for hz in HORIZONS: jobs.append({'state_id':x['state_id'],'action':r['action'],'horizon':hz})
 feasdf=pd.DataFrame(feas); feasdf.to_parquet(ART/'state_action_feasibility_v2.parquet',index=False)
 return candidates,snaps,states,portfolio,feature_view,feasdf,jobs,market,feature_cols

# Forked workers inherit globals read-only; each receives only deterministic key.
_SNAPS={}; _FRAME=None; _FUNDING=None
def worker(job):
 sid=job['state_id']; snap,ctx=_SNAPS[sid]; hz=int(job['horizon']); start=int(snap['execution_context']['market_cursor']); end=start+hz*60
 events=[]
 for i in range(start+1,end+1):
  e=_FRAME.iloc[i].to_dict(); e['_cursor']=int(i); e['funding_rate']=_FUNDING.get(pd.Timestamp(e['open_time'])); events.append(e)
 result=execute_action_branch(snap,ctx,events,job['action'],horizon_hours=hz)
 out=result['outcome']; accounting=out['accounting']
 return {'state_id':sid,'action':job['action'],'horizon':hz,'requested_action':out['requested_action'],'executed_action':out['executed_action'],'execution_status':out['execution_status'],'initial_equity':out['initial_total_equity'],'terminal_equity':out['terminal_total_equity'],'gross_pnl':out['gross_pnl'],'net_pnl':out['net_pnl'],'action_value_bps':out['action_value_bps'],'entry_fees':out['entry_fees'],'exit_fees':out['exit_fees'],'liquidation_fees':out['liquidation_fees'],'signed_funding_cashflow':out['signed_funding_cashflow'],'isolated_deficit_adjustment':out['isolated_deficit_adjustment'],'maximum_drawdown':out['maximum_drawdown'],'minimum_equity':out['minimum_equity'],'liquidation_count':out['liquidation_count'],'mandatory_risk_exit_count':out['mandatory_risk_exit_count'],'terminal_reason':out['terminal_reason'],'accounting_residual_usdt':accounting['residual_usdt'],'accounting_json':json.dumps(accounting,sort_keys=True,default=str),'trace_count':result['actual_comparison_count']}

def prepare_smoke_states():
 """Select exactly four 2020 artifact states from each required category."""
 hist=pd.read_parquet(ROOT/'historical_state_snapshots_v2.parquet')
 hedge=pd.read_parquet(ROOT/'hedged_state_snapshots_v2.parquet')
 hist=hist.copy(); hist['state_category']=hist.category
 rows=pd.concat([hist,hedge],ignore_index=True,sort=False)
 rows['state_id']=rows.state_id.astype(str)
 chosen=[]
 for category in ('FLAT','PRIMARY_LONG','PRIMARY_SHORT','HEDGED'):
  candidates=rows[rows.state_category.eq(category)].sort_values(['decision_at','state_id'])
  if len(candidates)<4: raise RuntimeError(f'not enough verified 2020 {category} snapshots: {len(candidates)}')
  candidates=candidates[pd.to_datetime(candidates.decision_at,utc=True)<pd.Timestamp('2020-12-24T00:00:00Z')]
  indexes=np.linspace(0,len(candidates)-1,4,dtype=int)
  chosen.extend(candidates.iloc[indexes].to_dict('records'))
 states=[]; snapshots={}; contexts={}
 for row in chosen:
  class R: pass
  r=R()
  for k,v in row.items(): setattr(r,k,v)
  snap,ctx,account=_restore_artifact_row(r)
  category='HEDGED' if account.futures.primary is not None and account.futures.hedge is not None else ('FLAT' if account.futures.primary is None else ('PRIMARY_LONG' if account.futures.primary.side>0 else 'PRIMARY_SHORT'))
  if category!=row['state_category']: raise ValueError(f'snapshot category mismatch for {row["state_id"]}: {category} vs {row["state_category"]}')
  decision=pd.Timestamp(row['decision_at'])
  states.append({**row,'category':category,'decision_at':decision,'available_at':decision,
    'allocation_spot_fraction':float(ctx['execution_config']['spot_fraction']),
    'split':'TRAIN' if decision<pd.Timestamp('2020-07-01T00:00:00Z') else 'DEVELOPMENT_VALIDATION',
    'serialized_account_state':json.dumps(snap['account_state'],sort_keys=True),
    'serialized_execution_context':json.dumps(snap['execution_context'],sort_keys=True)})
  snapshots[row['state_id']]=snap; contexts[row['state_id']]=ctx
 states=pd.DataFrame(states)
 portfolio=build_portfolio_features_from_frame(states)
 minute=load_2020_minutes(MARKET); market=build_market_features(hourly_bars(minute))
 market=market[(market.decision_at>=pd.Timestamp('2020-01-01',tz='UTC'))&(market.decision_at<pd.Timestamp('2021-01-01',tz='UTC'))].reset_index(drop=True)
 feature_cols=[x for x in market.columns if x not in ('market_row_id','decision_at','available_at')]
 joined,forward=causal_state_market_join(portfolio,market,feature_cols)
 if forward: raise AssertionError('forward feature availability in smoke join')
 feas=[]; jobs=[]
 frame,funding,_=hrs._load()
 for row in states.to_dict('records'):
  sid=row['state_id']; snap=snapshots[sid]; ctx=contexts[sid]
  start=int(ctx['market_cursor']); event=hrs._event(next(frame.iloc[[start+1]].itertuples(index=False)),start+1,funding)
  base=action_feasibility_for_snapshot(snap,ctx,None)
  future=action_feasibility_for_snapshot(snap,ctx,event)
  if base!=future: raise AssertionError('decision feasibility changed with future execution-bar data')
  for item in base:
   feas.append({'state_id':sid,'decision_at':row['decision_at'],'state_category':row['category'],**item})
   if item['feasible_at_decision']:
    for hz in HORIZONS: jobs.append({'state_id':sid,'action':item['action'],'horizon':hz})
 return states,portfolio,joined,pd.DataFrame(feas),jobs,snapshots,contexts,frame,funding

def run_smoke():
 """Run the explicitly limited 16-state, three-horizon integration smoke."""
 ART.mkdir(parents=True,exist_ok=True); t0=time.time()
 states,portfolio,features,feas,jobs,snapshots,contexts,frame,funding=prepare_smoke_states()
 global _SNAPS,_FRAME,_FUNDING
 _SNAPS={sid:(snapshots[sid],contexts[sid]) for sid in snapshots}; _FRAME=frame; _FUNDING=funding
 code_dir=Path(__file__).parent
 source_names=('stage04b_full_dataset.py','counterfactual_engine.py','historical_restore_scale.py','single_historical_proof.py','action_feasibility.py','action_outcomes.py','portfolio_snapshot.py','replay_state.py','feature_causality.py','causal_feature_dataset.py','parallel_execution.py')
 source_hashes={name:sha(code_dir/name) for name in source_names}
 smoke_spec={'stage':'04B-DATASET-BUILDER-REPAIR-SMOKE','categories':['FLAT','PRIMARY_LONG','PRIMARY_SHORT','HEDGED'],'states_per_category':4,'horizons_hours':list(HORIZONS),'workers':2,'feasible_actions':'all'}
 ih=digest_obj({'git_head':__import__('subprocess').check_output(['git','rev-parse','HEAD'],cwd=Path(__file__).parents[4]).decode().strip(),'spec':smoke_spec,'spec_sha256':digest_obj(smoke_spec),'source_sha256':source_hashes,'input_sha256':{'historical_snapshots':sha(ROOT/'historical_state_snapshots_v2.parquet'),'hedged_snapshots':sha(ROOT/'hedged_state_snapshots_v2.parquet'),'market':hrs._hash(MARKET),'funding':hrs._hash(FUNDING)},'state_features_sha256':digest_obj(features.to_dict('records')),'feasibility_sha256':digest_obj(feas.to_dict('records')),'jobs_sha256':digest_obj(jobs)})
 outcomes=run_jobs(jobs,worker,workers=2,checkpoint_path=ART/f'stage04b_smoke_{ih[:16]}.jsonl',input_hash=ih,progress_path=ART/'stage04b_smoke_progress.json')
 out=pd.DataFrame(outcomes).merge(states[['state_id','decision_at','category']],on='state_id',validate='many_to_one')
 if out.duplicated(['state_id','action','horizon']).any(): raise AssertionError('duplicate smoke branch keys')
 if len(out)!=len(jobs): raise AssertionError(f'missing smoke outcomes: {len(out)} / {len(jobs)}')
 if (pd.to_numeric(out.accounting_residual_usdt).abs()>hrs.ABS_TOL).any(): raise AssertionError('smoke branch accounting does not reconcile')
 if not np.allclose(out.action_value_bps,10000*(out.terminal_equity-out.initial_equity)/out.initial_equity,rtol=0,atol=1e-8): raise AssertionError('target arithmetic mismatch')
 out.to_parquet(ART/'stage04b_smoke_outcomes_v2.parquet',index=False)
 features.to_parquet(ART/'stage04b_smoke_features_v2.parquet',index=False)
 feas.to_parquet(ART/'stage04b_smoke_feasibility_v2.parquet',index=False)
 report={'states':len(states),'category_counts':states.category.value_counts().to_dict(),'feasible_actions':int(feas.feasible_at_decision.sum()),'branches':len(out),'outcomes_by_horizon':{str(h):int((out.horizon==h).sum()) for h in HORIZONS},'feature_rows':len(features),'feature_join_unique':not features.state_id.duplicated().any(),'feature_forward_join_count':0,'accounting_failures':0,'duplicate_branch_keys':0,'checkpoint_input_hash':ih,'runtime_seconds':time.time()-t0,'status':'PASS','sample_state_ids':states.state_id.tolist()}
 (ART/'stage04b_smoke_report_v2.json').write_text(json.dumps(report,indent=2,sort_keys=True,default=str))
 return report

def run():
 ART.mkdir(parents=True,exist_ok=True); t0=time.time()
 candidates,snaps,states,portfolio,feature_view,feasdf,jobs,market,feature_cols=prep_states()
 global _SNAPS,_FRAME,_FUNDING
 _SNAPS=snaps; _FRAME,_FUNDING,_=hrs._load()
 input_parts={'git_head':__import__('subprocess').check_output(['git','rev-parse','HEAD'],cwd=Path(__file__).parents[4]).decode().strip(),'source_files':{},'market_input_sha256':hrs._hash(MARKET),'funding_input_sha256':hrs._hash(FUNDING),'spec':SPEC,'spec_sha256':digest_obj(SPEC),'state_input_sha256':digest_obj(states[['state_id','decision_at','split','allocation_spot_fraction','serialized_account_state','serialized_execution_context']].to_dict('records')),'feature_sha256':digest_obj(feature_view.to_dict('records')),'feasibility_sha256':digest_obj(feasdf.to_dict('records')),'jobs_sha256':digest_obj(jobs)}
 code_dir=Path(__file__).parent
 for name in ('stage04b_full_dataset.py','counterfactual_engine.py','historical_restore_scale.py','single_historical_proof.py','action_feasibility.py','action_outcomes.py','causal_feature_dataset.py','parallel_execution.py'):
  input_parts['source_files'][name]=sha(code_dir/name)
 input_hash=digest_obj(input_parts); write_json('stage04b_spec_v2.json',SPEC)
 ck=ART/f'stage04b_outcomes_{input_hash[:16]}.jsonl'
 outcomes=run_jobs(jobs,worker,workers=2,checkpoint_path=ck,input_hash=input_hash,progress_path=ART/'build_progress_v2.json')
 out=pd.DataFrame(outcomes)
 state_meta=states[['state_id','decision_at','allocation_spot_fraction','split','category']]
 out=out.merge(state_meta,on='state_id',how='left',validate='many_to_one')
 out.to_parquet(ART/'state_action_outcomes_v2.parquet',index=False)
 # Same-state baseline labels: SKIP for entry states and HOLD for management states, independently for each horizon.
 references=out[((out.action=='SKIP')&(out.category=='FLAT'))|((out.action=='HOLD')&(out.category!='FLAT'))][['state_id','horizon','action_value_bps']].rename(columns={'action_value_bps':'reference_action_value_bps'})
 out=out.merge(references,on=['state_id','horizon'],how='left',validate='many_to_one')
 out['incremental_action_value_bps']=out.action_value_bps-out.reference_action_value_bps
 base=out[out.horizon.eq(24)].merge(feature_view,on=['state_id','decision_at'],how='left',validate='many_to_one')
 base['allocation_spot_fraction']=base.allocation_spot_fraction_x
 base=base.drop(columns=['allocation_spot_fraction_x','allocation_spot_fraction_y'],errors='ignore')
 entry=base[base.category.eq('FLAT') & base.action.isin(['OPEN_LONG','OPEN_SHORT'])].copy()
 management=base[(base.category!='FLAT') & base.action.isin(['HOLD','EXIT','REDUCE_POSITION','OPEN_HEDGE','CLOSE_HEDGE'])].copy()
 entry.to_parquet(ART/'entry_training_dataset_v2.parquet',index=False); management.to_parquet(ART/'management_training_dataset_v2.parquet',index=False)
 # Coverage counts retain feasible and infeasible action intents and branch counts.
 coverage=feasdf.groupby(['allocation_spot_fraction','split','state_category','action','feasible_at_decision'],dropna=False).size().rename('state_action_count').reset_index()
 done=out.groupby(['horizon','action'],dropna=False).size().rename('completed_branch_count').reset_index(); coverage=coverage.merge(done,on='action',how='left'); coverage['completed_branch_count']=coverage.completed_branch_count.fillna(0).astype(int); coverage.to_csv(ART/'action_coverage_v2.csv',index=False)
 residual=pd.to_numeric(out.accounting_residual_usdt,errors='coerce'); accounting={'outcome_count':len(out),'failure_count':int((residual.abs()>hrs.ABS_TOL).sum()),'tolerance_usdt':hrs.ABS_TOL,'maximum_absolute_residual_usdt':float(residual.abs().max()),'by_horizon':{str(h):{'outcomes':int((out.horizon==h).sum()),'failures':int(((out.horizon==h)&(residual.abs()>hrs.ABS_TOL)).sum())} for h in HORIZONS}}
 integrity={'expected_unique_branches':len(jobs),'observed_unique_branches':len(out),'duplicate_keys':int(out.duplicated(['state_id','action','horizon']).sum()),'missing_branches':len(jobs)-len(out),'states':len(states),'portfolio_feature_states':len(portfolio),'feature_rows':len(feature_view),'market_feature_count':len(feature_cols),'portfolio_feature_count':len(PORTFOLIO_FEATURES),'forward_feature_joins':0,'status':'PASS' if len(out)==len(jobs) and len(jobs)==len(out.drop_duplicates(['state_id','action','horizon'])) and (residual.abs()<=hrs.ABS_TOL).all() else 'FAIL'}
 split={'train_state_count':int((states.split=='TRAIN').sum()),'validation_state_count':int((states.split=='DEVELOPMENT_VALIDATION').sum()),'train_bounds':['2020-01-01T00:00:00Z','2020-07-01T00:00:00Z'],'validation_bounds':['2020-07-01T00:00:00Z','2021-01-01T00:00:00Z'],'purge_hours':168,'embargo_hours':24,'boundary_rule':'train decisions end at/before Jul 1 minus 168h; validation decisions begin Jul 1 plus 24h and end with full 168h before Jan 1'}
 manifest={'stage':'04B','specification':SPEC,'input_hash':input_hash,'input_hash_components':input_parts,'states':len(states),'eligible_states':len(states),'feasible_jobs':len(jobs),'completed_branches':len(out),'horizon_outcomes':{str(h):int((out.horizon==h).sum()) for h in HORIZONS},'workers':2,'runtime_seconds':time.time()-t0,'artifacts':{p.name:{'sha256':sha(p),'bytes':p.stat().st_size} for p in ART.iterdir() if p.is_file() and p.suffix in ('.parquet','.csv')}}
 write_json('dataset_accounting_v2.json',accounting); write_json('dataset_integrity_v2.json',integrity); write_json('split_manifest_v2.json',split); write_json('full_dataset_manifest_v2.json',manifest)
 if integrity['status']!='PASS' or accounting['failure_count']: raise RuntimeError(f"dataset validation failed: {integrity}; accounting={accounting}")
 return manifest
if __name__=='__main__': run()
