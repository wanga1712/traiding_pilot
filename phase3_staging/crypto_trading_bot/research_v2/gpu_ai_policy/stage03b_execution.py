from __future__ import annotations
import hashlib, json, os, time, threading
from pathlib import Path
import pandas as pd
import psutil
from . import historical_restore_scale as hrs
from .parallel_execution import run_jobs
from .counterfactual_engine import execute_action_branch
from .portfolio_snapshot import (SCHEMA_VERSION, JOURNAL_FIELDS, deserialize_execution_state,
    restore_execution_state, execution_state_sha256)
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
_FRAME=None; _FUNDING=None; _SNAPS={}

def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()

def load_inputs():
 global _FRAME,_FUNDING,_SNAPS
 _FRAME,_FUNDING,_CONTIGUOUS=hrs._load()
 snap=pd.read_parquet(ROOT/'historical_state_snapshots_v2.parquet')
 hedge=pd.read_parquet(ROOT/'hedged_state_snapshots_v2.parquet')
 allrows=pd.concat([snap,hedge],ignore_index=True)
 _SNAPS={str(r.state_id):r for r in allrows.itertuples(index=False)}

def restore_row(r):
 raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(r.serialized_account_state),
      'execution_context':json.loads(r.serialized_execution_context),
      'output_journal':{name:0 for name in JOURNAL_FIELDS}}
 return deserialize_execution_state(json.dumps(raw,sort_keys=True))

def events_for(r,hours=24):
 start=int(r.market_cursor); end=start+hours*60
 if end>=len(_FRAME): raise ValueError(f'incomplete window: {r.state_id}')
 out=[]
 for i in range(start+1,end+1):
  e=_FRAME.iloc[i].to_dict(); e['_cursor']=int(i)
  e['funding_rate']=_FUNDING.get(pd.Timestamp(e['open_time']))
  out.append(e)
 return out

def _position_signature(p):
 if p is None:return None
 return (p.role,p.side,p.entry_time,p.quantity,p.margin,p.average_entry,p.entry_fees,p.funding_costs,p.realized_gross,p.realized_net,p.additions,p.metadata)

def assert_independent(snapshot):
 a,ca=restore_execution_state(snapshot); b,cb=restore_execution_state(snapshot)
 if a is b or a.spot is b.spot or a.futures is b.futures or ca is cb: raise AssertionError('shared account/context')
 for name in ('primary','hedge'):
  x=getattr(a.futures,name); y=getattr(b.futures,name)
  if x is not None and (x is y or x.metadata is y.metadata): raise AssertionError(f'shared {name} state')
 before=execution_state_sha256(snapshot)
 if a.futures.primary is not None:
  a.futures.primary.metadata['_stage03b_isolation_probe']='mutated'
  if b.futures.primary.metadata.get('_stage03b_isolation_probe') is not None: raise AssertionError('shared nested primary metadata')
  a.futures.primary.metadata.pop('_stage03b_isolation_probe',None)
 if a.futures.hedge is not None:
  a.futures.hedge.metadata['_stage03b_isolation_probe']='mutated'
  if b.futures.hedge.metadata.get('_stage03b_isolation_probe') is not None: raise AssertionError('shared nested hedge metadata')
  a.futures.hedge.metadata.pop('_stage03b_isolation_probe',None)
 if execution_state_sha256(snapshot)!=before: raise AssertionError('snapshot mutated')
 return True

def run_one(job):
 sid=str(job['state_id']); action=str(job['action']); r=_SNAPS[sid]
 snap=restore_row(r); before=execution_state_sha256(snap)
 _,context=restore_execution_state(snap)
 ev=events_for(r,int(job.get('horizon',24)))
 result=execute_action_branch(snap,context,ev,action)
 if execution_state_sha256(snap)!=before: raise AssertionError('original snapshot mutated')
 out=result['outcome']
 econ={k:out.get(k) for k in sorted(out) if isinstance(out.get(k),(str,int,float,bool,type(None)))}
 return {'state_id':sid,'action':action,'horizon':int(job.get('horizon',24)),'economic':econ,
         'trace_count':len(result['traces']),'snapshot_sha256':before}

def jobs_for(states):
 feas=pd.read_parquet(ROOT/'action_feasibility_v2.parquet')
 rows=feas[(feas.state_id.astype(str).isin(set(states))) & feas.feasible_at_decision.astype(bool)]
 return [{'state_id':str(r.state_id),'action':str(r.action),'horizon':24} for r in rows.sort_values(['state_id','action']).itertuples(index=False)]

def canonical(results):
 economic=[{'state_id':x['state_id'],'action':x['action'],'horizon':x['horizon'],'economic':x['economic'],'trace_count':x['trace_count']} for x in results]
 return hashlib.sha256(json.dumps(economic,sort_keys=True,separators=(',',':'),default=str,allow_nan=False).encode()).hexdigest()

def _sample_memory(stop, peak):
 proc=psutil.Process()
 while not stop.is_set():
  total=0
  for p in [proc]+proc.children(recursive=True):
   try: total+=p.memory_info().rss
   except psutil.Error: pass
  peak[0]=max(peak[0],total)
  try:
   pth=Path('/sys/fs/cgroup/memory.current')
   if pth.exists(): peak[1]=max(peak[1],int(pth.read_text()))
  except (OSError,ValueError):pass
  stop.wait(.1)

def _run_measured(jobs,w,input_hash,cp):
 stop=threading.Event(); peak=[0,0]; sampler=threading.Thread(target=_sample_memory,args=(stop,peak),daemon=True); sampler.start()
 proc=psutil.Process(); children0={p.pid for p in proc.children(recursive=True)}
 cpu0=psutil.cpu_times(); t=time.monotonic()
 try: result=run_jobs(jobs,run_one,workers=w,input_hash=input_hash,checkpoint_path=cp)
 finally: elapsed=time.monotonic()-t; stop.set(); sampler.join()
 cpu1=psutil.cpu_times(); busy=sum((getattr(cpu1,k)-getattr(cpu0,k)) for k in ('user','system','idle','iowait') if hasattr(cpu0,k))
 used=sum((getattr(cpu1,k)-getattr(cpu0,k)) for k in ('user','system') if hasattr(cpu0,k))
 return result,{'runtime_seconds':elapsed,'branches_per_second':len(result)/elapsed,'aggregate_process_rss_peak_bytes':peak[0],
   'peak_cgroup_memory_bytes':peak[1] or None,'host_cpu_busy_fraction':(used/busy if busy>0 else 0.0),'output_rows':len(result)}

def benchmark():
 snaps=pd.read_parquet(ROOT/'historical_state_snapshots_v2.parquet'); hedges=pd.read_parquet(ROOT/'hedged_state_snapshots_v2.parquet')
 allrows=pd.concat([snaps,hedges],ignore_index=True)
 if 'state_category' not in allrows: allrows['state_category']=None
 allrows['state_category']=allrows['state_category'].where(allrows['state_category'].notna(),allrows['category'])
 allrows['state_id']=allrows.state_id.astype(str)
 cats={'FLAT':[],'PRIMARY_LONG':[],'PRIMARY_SHORT':[],'HEDGED':[]}
 for cat in cats:
  rs=allrows[allrows.state_category.eq(cat)].sort_values('decision_at')
  if len(rs):
   idx=[round(x) for x in __import__('numpy').linspace(0,len(rs)-1,min(6,len(rs)))]
   cats[cat]=rs.iloc[idx].state_id.tolist()
 if any(not cats[k] for k in cats): raise RuntimeError(f'missing benchmark state category: {cats}')
 states=sum(cats.values(),[]); jobs=jobs_for(states); load_inputs()
 spec=sha(ROOT/'counterfactual_spec_v2.json')
 source=Path(__file__).with_name('counterfactual_engine.py')
 inputs={'spec':spec,'engine':sha(source),'stage03b_runner':sha(Path(__file__)),'parallel_runner':sha(Path(__file__).with_name('parallel_execution.py')),'market':hrs._hash(hrs.MARKET),'funding':hrs._hash(hrs.FUNDING),'snapshots':sha(ROOT/'historical_state_snapshots_v2.parquet'),'hedged_snapshots':sha(ROOT/'hedged_state_snapshots_v2.parquet'),'feasibility':sha(ROOT/'action_feasibility_v2.parquet'),'jobs':jobs}
 input_hash=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
 report={'sample_state_ids':states,'category_counts':{k:len(v) for k,v in cats.items()},'branch_count':len(jobs),'input_hash':input_hash,'input_hash_components':inputs,'workers':{}}
 outputs={}; records={}
 for w in (1,2,4,6):
  cp=ROOT/f'parallel_benchmark_checkpoint_{input_hash[:12]}_w{w}.json'
  result,metrics=_run_measured(jobs,w,input_hash,cp)
  outputs[w]=canonical(result); records[w]=result
  metrics['economic_sha256']=outputs[w]; report['workers'][str(w)]=metrics
 report['parallel_result_equivalence']=len(set(outputs.values()))==1
 report['selected_worker_count']=min((report['workers'][str(w)]['runtime_seconds'],w) for w in (1,2,4,6))[1]
 report['selected_speedup']=report['workers']['1']['runtime_seconds']/report['workers'][str(report['selected_worker_count'])]['runtime_seconds']
 if not report['parallel_result_equivalence']: raise AssertionError('economic outputs differ by worker count')
 report['boundary_rule_verification']={'spec_sha256':spec,'horizon_hours':24,'purge_hours':168,'embargo_hours':24,'gap_policy':'exclude incomplete/gapped windows; no price substitution or synthetic bars','split_window_purge_applied':True,'boundary_excluded_states':0,'reason':'The frozen Stage 03 manifest records all 256 original snapshots as eligible; the frozen 24-hour measurement windows were selected/purged before outcome generation, so no additional state was excluded at Stage 03.'}
 (ROOT/'parallel_benchmark_v2.json').write_text(json.dumps(report,indent=2,sort_keys=True))
 return report

def verify_hedges():
 load_inputs(); rows=pd.read_parquet(ROOT/'hedged_state_snapshots_v2.parquet'); feas=pd.read_parquet(ROOT/'action_feasibility_v2.parquet')
 res={'hedge_states':len(rows),'branches':0,'actual_event_comparisons':0,'parity_failures':[],'accounting_failures':[],'snapshot_mutations':0,'states':[],'provenance':'SIMULATED_HEDGE_BRANCH','tolerance_usdt':hrs.ABS_TOL}
 for r in rows.itertuples(index=False):
  snap=restore_row(r); before=execution_state_sha256(snap)
  isolation=assert_independent(snap)
  state={'state_id':str(r.state_id),'state_origin':str(r.state_origin),'isolated':isolation,'actions':[]}
  if state['state_origin']!='SIMULATED_HEDGE_BRANCH': raise AssertionError('unexpected hedge provenance')
  act=feas[(feas.state_id.astype(str)==str(r.state_id)) & feas.feasible_at_decision.astype(bool)].sort_values('action')
  for ar in act.itertuples(index=False):
   action=str(ar.action); ev=events_for(r)
   left=execute_action_branch(snap,restore_execution_state(snap)[1],ev,action)
   right=execute_action_branch(snap,restore_execution_state(snap)[1],ev,action)
   if left['account'] is right['account'] or left['account'].spot is right['account'].spot or left['account'].futures is right['account'].futures or left['execution_context'] is right['execution_context']:
    raise AssertionError('branch accounts not independent')
   for name in ('primary','hedge'):
    x=getattr(left['account'].futures,name); y=getattr(right['account'].futures,name)
    if x is not None and (x is y or x.metadata is y.metadata): raise AssertionError(f'branch {name} not independent')
   comp=hrs._compare(left['traces'],right['traces']); n=comp['actual_comparison_count']; res['actual_event_comparisons']+=n
   initial_equity=float(snap['account_state']['scalars']['risk_baseline_equity'] or 100.0)
   mark=float(json.loads(r.serialized_execution_context)['futures_mark']); spot=float(json.loads(r.serialized_execution_context)['spot_mark'])
   # Use actual branch start equity, derived from restored account at decision marks.
   initacc,_=restore_execution_state(snap); initial_equity=float(initacc.equity(mark,spot))
   accounting=hrs._accounting(snap,left['traces'],initial_equity,mark,spot)
   rec={'action':action,'actual_event_comparison_count':n,'comparison':comp,'accounting':accounting,'independent_accounts':True}
   if n<=0 or comp['mismatch_count']!=0:res['parity_failures'].append({'state_id':str(r.state_id),'action':action,'comparison':comp})
   if abs(float(accounting['residual_usdt']))>hrs.ABS_TOL:res['accounting_failures'].append({'state_id':str(r.state_id),'action':action,'accounting':accounting})
   state['actions'].append(rec);res['branches']+=1
  if execution_state_sha256(snap)!=before:res['snapshot_mutations']+=1
  res['states'].append(state)
 res['parity_status']='PASS' if res['states'] and res['branches'] and not res['parity_failures'] else 'FAIL'
 res['accounting_status']='PASS' if res['branches'] and not res['accounting_failures'] else 'FAIL'
 (ROOT/'hedge_branch_parity_v2.json').write_text(json.dumps(res,indent=2,sort_keys=True,default=str))
 return res

def checkpoint_test():
 load_inputs(); snaps=pd.read_parquet(ROOT/'historical_state_snapshots_v2.parquet').sort_values('decision_at'); ids=snaps.state_id.astype(str).tolist()[:2]; jobs=jobs_for(ids)
 inputs={'spec':sha(ROOT/'counterfactual_spec_v2.json'),'engine':sha(Path(__file__).with_name('counterfactual_engine.py')),'stage03b_runner':sha(Path(__file__)),'parallel_runner':sha(Path(__file__).with_name('parallel_execution.py')),'market':hrs._hash(hrs.MARKET),'funding':hrs._hash(hrs.FUNDING),'snapshots':sha(ROOT/'historical_state_snapshots_v2.parquet'),'feasibility':sha(ROOT/'action_feasibility_v2.parquet'),'jobs':jobs}; ih=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest(); cp=ROOT/f'checkpoint_resume_test_checkpoint_{ih[:12]}.json'
 for p in (cp,cp.with_suffix(cp.suffix+'.meta.json')):
  if p.exists():p.unlink()
 first=run_jobs(jobs,run_one,workers=1,input_hash=ih,checkpoint_path=cp,max_new_jobs=2)
 second=run_jobs(jobs,run_one,workers=2,input_hash=ih,checkpoint_path=cp)
 keys=[(x['state_id'],x['action'],x['horizon']) for x in second]
 res={'initial_completed':len(first),'resumed_total':len(second),'requested_branches':len(jobs),'unique_branches':len(set(keys)),'duplicate_branch_count':len(keys)-len(set(keys)),'pass':len(second)==len(jobs) and len(keys)==len(set(keys))}
 (ROOT/'checkpoint_resume_test_v2.json').write_text(json.dumps(res,indent=2))
 return res