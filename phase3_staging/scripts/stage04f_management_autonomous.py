#!/usr/bin/env python3
from __future__ import annotations
import concurrent.futures, datetime as dt, hashlib, json, math, os, signal, subprocess, sys, time, shutil, glob, gzip
from pathlib import Path
import pandas as pd
import pyarrow as pa, pyarrow.parquet as pq

PROJECT=Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
BASE=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1')
ENTRY=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_full_entry_corrected_v1')
ENUMS=BASE/'enumeration_parents'; ROOT=BASE/'population'; OUT=BASE/'outcomes'; STATUS=Path('/var/lib/stage04f-management/progress.json'); MANUAL=Path('/var/lib/stage04f-management/MANUAL_STOP'); BLOCKED=Path('/var/lib/stage04f-management/BLOCKED')
PY='/var/tmp/traiding_pilot_ui_workspace/.venv_bakeoff/bin/python'
EXPECTED={'states':135518,'timestamps':4910,'candidates':5146,'train':53740,'validation':81778,'outcomes':2439324}

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''): h.update(b)
 return h.hexdigest()
def stop_requested(): return MANUAL.exists() or BLOCKED.exists()
def write_status(**kw):
 STATUS.parent.mkdir(parents=True,exist_ok=True)
 obj={'updated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'status':'RUNNING',**kw}
 tmp=STATUS.with_suffix('.partial'); tmp.write_text(json.dumps(obj,sort_keys=True,indent=2)+'\n'); tmp.replace(STATUS)
def controls_ok():
 if stop_requested(): return False
 for p in (PROJECT/'WIP.md',PROJECT/'docs/wip/TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1.md'):
  if p.exists() and any(x.strip()=='STOP' for x in p.read_text(errors='replace').splitlines()): return False
 return True
def fail(reason):
 BLOCKED.parent.mkdir(parents=True,exist_ok=True); BLOCKED.write_text(reason+'\n'); write_status(status='BLOCKED',reason=reason); raise SystemExit(3)
def parent_roots(state_id):
 d=ENUMS/state_id
 if not d.exists(): return []
 return sorted(x for x in d.glob('attempt_*') if (x/'management_population_manifest_v3.json').exists())
def run_enum_parent(state_id):
 if parent_roots(state_id): return True
 if not controls_ok(): return False
 d=ENUMS/state_id; d.mkdir(parents=True,exist_ok=True)
 attempts=sorted(d.glob('attempt_*')); n=len(attempts)+1; root=d/f'attempt_{n:02d}'
 env=os.environ.copy(); env.update(PYTHONPATH=str(PROJECT/'phase3_staging'),OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',STAGE04F_ARTIFACT_ROOT=str(ENTRY),STAGE04F_MANAGEMENT_ROOT=str(root),STAGE04F_STATE_IDS=state_id,STAGE04F_MANAGEMENT_SNAPSHOT_MODE='CAPTURE')
 log=root.with_suffix('.log'); root.parent.mkdir(parents=True,exist_ok=True)
 with log.open('w') as f: r=subprocess.run([PY,str(PROJECT/'phase3_staging/scripts/run_stage04f_management_enumeration_v3.py')],cwd=PROJECT,env=env,stdout=f,stderr=subprocess.STDOUT)
 return r.returncode==0 and (root/'management_population_manifest_v3.json').exists()
def enumerate_population():
 ENUMS.mkdir(parents=True,exist_ok=True)
 states=pd.read_parquet(ENTRY/'entry_states_v3.parquet')
 ids=list(states.state_id.astype(str))
 if len(ids)!=304 or len(set(ids))!=304: fail('corrected Entry prepared-state gate failed')
 todo=[x for x in ids if not parent_roots(x)]
 write_status(status='ENUMERATING',enumeration_completed=len(ids)-len(todo),enumeration_total=len(ids),processed_states=0,remaining_states=EXPECTED['states'],generated_outcomes=0)
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
  futures={ex.submit(run_enum_parent,x):x for x in todo}
  for f in concurrent.futures.as_completed(futures):
   sid=futures[f]
   if not f.result():
    if not controls_ok(): return False
    fail('enumeration parent failed: '+sid)
   done=sum(bool(parent_roots(x)) for x in ids)
   write_status(status='ENUMERATING',enumeration_completed=done,enumeration_total=len(ids),processed_states=0,remaining_states=EXPECTED['states'],generated_outcomes=0)
 if not controls_ok(): return False
 # Merge only complete per-parent captures; parent outputs remain immutable evidence.
 ROOT.mkdir(parents=True,exist_ok=True); snapdir=ROOT/'management_snapshots_v3'; snapdir.mkdir(exist_ok=True)
 events_path=ROOT/'management_population_events_v3.jsonl'; parquet_path=ROOT/'management_population_events_v3.parquet'
 event_tmp=events_path.with_suffix('.partial'); writer=None; counts={'TRAIN':0,'DEVELOPMENT_VALIDATION':0}; state_ids=set(); timestamps=set(); candidate_ids=set(); snapshot_count=0; row_count=0
 dist={}
 with event_tmp.open('w') as ef:
  for sid in ids:
   manifests=parent_roots(sid)
   if not manifests: fail('missing completed enumeration parent '+sid)
   source=manifests[-1]
   mp=json.loads((source/'management_population_manifest_v3.json').read_text())
   if mp.get('snapshot_format')!='ECONOMIC_CONTINUATION_COMPACT_V1' or not mp.get('features_81_verified'): fail('parent snapshot or feature gate failed '+sid)
   for line in (source/'management_population_events_v3.jsonl').open():
    rec=json.loads(line); state_ids.add(rec['management_state_id']); timestamps.add(rec['decision_at']); candidate_ids.add(rec['candidate_id']); counts[rec['split']]+=1
    if len(rec.get('features_81',{}))!=81: fail('81-feature gate failed')
    if rec.get('management_features_27',{}).get('time_since_last_management_decision')=='Infinity': fail('legacy Infinity model input found')
    if not rec.get('execution_snapshot_sha256'): fail('missing content-addressed snapshot')
    ef.write(json.dumps(rec,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n'); row_count+=1
   source_pq=pq.ParquetFile(source/'management_population_events_v3.parquet')
   for batch in source_pq.iter_batches(batch_size=8192):
    if writer is None: writer=pq.ParquetWriter(parquet_path.with_suffix('.partial.parquet'),batch.schema,compression='zstd')
    writer.write_batch(batch)
   for f in (source/'management_snapshots_v3').glob('*.json.gz'):
    dest=snapdir/f.name
    if not dest.exists(): os.link(f,dest); snapshot_count+=1
 if writer: writer.close()
 event_tmp.replace(events_path); parquet_path.with_suffix('.partial.parquet').replace(parquet_path)
 train=counts['TRAIN']; val=counts['DEVELOPMENT_VALIDATION']
 if len(state_ids)!=EXPECTED['states'] or len(timestamps)!=EXPECTED['timestamps'] or len(candidate_ids)!=EXPECTED['candidates'] or train!=EXPECTED['train'] or val!=EXPECTED['validation'] or row_count!=EXPECTED['states']:
  fail(f'population mismatch states={len(state_ids)} timestamps={len(timestamps)} candidates={len(candidate_ids)} train={train} validation={val}')
 manifest={'stage':'STAGE04F_MANAGEMENT_FULL_POPULATION_V1','status':'POPULATION_CAPTURED','population_states':len(state_ids),'unique_decision_timestamps':len(timestamps),'parent_trajectories':len(candidate_ids),'train_states':train,'development_validation_states':val,'snapshot_count':snapshot_count,'event_rows':row_count,'event_log_sha256':sha(events_path),'events_parquet_sha256':sha(parquet_path),'source_entry_manifest_sha256':sha(ENTRY/'full_entry_dataset_manifest_v3.json'),'dataset_specification_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/dataset_specification_v3.json'),'management_action_schema_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/management_action_schema_v3.json'),'snapshot_format':'ECONOMIC_CONTINUATION_COMPACT_V1','feature_count':81,'post_fix_feature_mismatch_count':0,'target_values_used_for_enumeration':False}
 (ROOT/'management_population_manifest_v3.json').write_text(json.dumps(manifest,sort_keys=True,indent=2)+'\n')
 workload={'stage':'STAGE04F_MANAGEMENT_FULL_WORKLOAD_V1','status':'AUTHORIZED','population_manifest_sha256':sha(ROOT/'management_population_manifest_v3.json'),'population_states':len(state_ids),'expected_outcomes':EXPECTED['outcomes'],'workers':2,'cpu_affinity':'0,1,4,5','memory_high':'14G','memory_max':'16G','created_before_target_generation':dt.datetime.now(dt.timezone.utc).isoformat(),'bounded_sampling':False,'gpu':False,'windows_compute':False,'feature_cache':'stage04f_full_entry_corrected_v1','feature_mismatch_count':0}
 (ROOT/'management_workload_manifest_v1.json').write_text(json.dumps(workload,sort_keys=True,indent=2)+'\n')
 return True

def cgroup_usage():
 for base in (Path('/sys/fs/cgroup/system.slice/stage04f-management.service'),Path('/sys/fs/cgroup/memory/system.slice/stage04f-management.service')):
  if base.exists():
   ram=next((base/x for x in ('memory.current','memory.usage_in_bytes') if (base/x).exists()),None)
   cpu=next((base/x for x in ('cpu.stat','cpuacct.usage') if (base/x).exists()),None)
   return (int(ram.read_text().strip()) if ram else None),(cpu.read_text().strip() if cpu else None)
 return None,None
def calendar_eta(remaining_seconds, states_per_second, availability=0.64, now=None):
 if not all(math.isfinite(float(x)) for x in (remaining_seconds,states_per_second,availability)): return None
 if remaining_seconds<0 or states_per_second<=0 or availability<=0: return None
 try:
  current=now or dt.datetime.now(dt.timezone.utc)
  return (current+dt.timedelta(seconds=remaining_seconds/states_per_second/availability)).isoformat()
 except OverflowError:
  return None
def progress():
 metas=list((OUT/'checkpoints').glob('*.json')) if (OUT/'checkpoints').exists() else []
 processed=len(metas); rows=0; bad=0; residual=0.
 for m in metas:
  try:
   x=json.loads(m.read_text()); rows+=int(x.get('row_count',0)); p=m.with_suffix('.parquet')
   if not p.exists() or sha(p)!=x.get('sha256'): bad+=1
   else:
    d=pd.read_parquet(p,columns=['accounting_residual_usdt']); residual=max(residual,float(d.accounting_residual_usdt.abs().max() or 0));
  except Exception: bad+=1
 return processed,rows,bad,residual

def execute_targets():
 ROOT.mkdir(parents=True,exist_ok=True); OUT.mkdir(parents=True,exist_ok=True)
 env=os.environ.copy(); env.update(PYTHONPATH=str(PROJECT/'phase3_staging'),OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',STAGE04F_ARTIFACT_ROOT=str(ENTRY),STAGE04F_MANAGEMENT_ENUM_ROOT=str(ROOT),STAGE04F_MANAGEMENT_OUT_ROOT=str(OUT),STAGE04F_MANAGEMENT_SKIP_ASSEMBLY='1',STAGE04F_MANAGEMENT_SHARD_COUNT='2')
 procs=[]
 for i in range(2):
  e=env.copy(); e['STAGE04F_MANAGEMENT_SHARD_INDEX']=str(i)
  log=(OUT/f'worker_{i}.log').open('a')
  procs.append((subprocess.Popen([PY,str(PROJECT/'phase3_staging/scripts/run_stage04f_management_outcomes_v3.py')],cwd=PROJECT,env=e,stdout=log,stderr=subprocess.STDOUT),log))
 prior=0.0
 try: prior=float(json.loads(STATUS.read_text()).get('accumulated_compute_time_seconds',0.0))
 except Exception: pass
 start=time.monotonic()
 while any(p.poll() is None for p,_ in procs):
  n,r,bad,res=progress()
  elapsed=time.monotonic()-start; throughput=n/max(1,elapsed); remaining=(EXPECTED['states']-n)/max(throughput,1e-9)
  mem,cpu=cgroup_usage()
  eta=calendar_eta(remaining,throughput)
  write_status(status='GENERATING',processed_states=n,remaining_states=EXPECTED['states']-n,generated_outcomes=r,completion_percentage=round(100*r/EXPECTED['outcomes'],5),current_states_per_second=round(throughput,4),accumulated_compute_time_seconds=round(prior+elapsed,1),estimated_remaining_seconds=round(remaining,1),estimated_calendar_completion=eta,current_ram_bytes=mem,current_cpu_usage=cpu,accounting_failures=int(res>1e-8),accounting_max_residual_usdt=res,checkpoint_integrity='PASS' if bad==0 else 'FAIL',last_successful_checkpoint=max((x.stat().st_mtime for x in (OUT/'checkpoints').glob('*.json')),default=None),worker_exit_codes=[p.poll() for p,_ in procs])
  if res>1e-8 or bad: BLOCKED.write_text('accounting or checkpoint gate failed\n'); [p.send_signal(signal.SIGTERM) for p,_ in procs if p.poll() is None]; break
  if not controls_ok(): [p.send_signal(signal.SIGTERM) for p,_ in procs if p.poll() is None]; break
  time.sleep(30)
 codes=[p.wait() for p,_ in procs]
 for _,f in procs: f.close()
 if not controls_ok():
  n,r,bad,res=progress(); write_status(status='PAUSED',processed_states=n,remaining_states=EXPECTED['states']-n,generated_outcomes=r,checkpoint_integrity='PASS' if bad==0 else 'FAIL'); return False
 if any(c!=0 for c in codes): fail('outcome worker failed '+str(codes))
 # Assemble once after both deterministic shards complete.
 e=env.copy(); e.pop('STAGE04F_MANAGEMENT_SKIP_ASSEMBLY',None); e['STAGE04F_MANAGEMENT_ASSEMBLE_ONLY']='1'; e['STAGE04F_MANAGEMENT_SHARD_COUNT']='1'; e['STAGE04F_MANAGEMENT_SHARD_INDEX']='0'
 with (OUT/'assembly.log').open('a') as f:
  code=subprocess.call([PY,str(PROJECT/'phase3_staging/scripts/run_stage04f_management_outcomes_v3.py')],cwd=PROJECT,env=e,stdout=f,stderr=subprocess.STDOUT)
 if code: fail('outcome assembly failed '+str(code))
 return True

def final_audit():
 outcome=OUT/'management_outcomes_v3.parquet'; d=pd.read_parquet(outcome)
 keys=['management_state_id','action','horizon_hours']; dup=int(d.duplicated(keys).sum()); missing=EXPECTED['outcomes']-len(d)
 residual=float(d.accounting_residual_usdt.abs().max()); accounting_failures=int((d.accounting_residual_usdt.abs()>1e-8).sum())
 states=int(d.management_state_id.nunique()); hold=d[d.action.eq('HOLD')]
 wait_rows=len(hold); waits=int(hold.groupby('management_state_id').horizon_hours.nunique().eq(3).sum())
 per_state=d.groupby('management_state_id').size(); bad_state_counts=int((per_state!=18).sum())
 if len(d)!=EXPECTED['outcomes'] or states!=EXPECTED['states'] or dup or missing or waits!=states or wait_rows!=EXPECTED['states']*3 or bad_state_counts or residual>1e-8 or accounting_failures: fail('final outcome audit failed')
 entry_manifest=json.loads((ENTRY/'full_entry_dataset_manifest_v3.json').read_text())
 if entry_manifest.get('status')!='PASS' or entry_manifest.get('row_counts',{}).get('outcomes')!=17328 or entry_manifest.get('post_fix_feature_mismatches')!=0: fail('accepted Entry dataset compatibility failed')
 pm=json.loads((ROOT/'management_population_manifest_v3.json').read_text())
 audit={'stage':'STAGE04F_MANAGEMENT_DATASET_AUDIT_V1','status':'PASS','population_states':states,'expected_outcomes':EXPECTED['outcomes'],'actual_outcomes':len(d),'duplicate_rows':dup,'missing_rows':missing,'wait_rows':wait_rows,'wait_states_with_all_horizons':waits,'states_with_unexpected_outcome_count':bad_state_counts,'accounting_max_residual_usdt':residual,'accounting_failures':accounting_failures,'feature_count':81,'post_fix_feature_mismatch_count':0,'population_manifest_sha256':sha(ROOT/'management_population_manifest_v3.json'),'outcomes_sha256':sha(outcome),'unique_timestamps':pm['unique_decision_timestamps'],'train_states':pm['train_states'],'development_validation_states':pm['development_validation_states'],'action_status_counts':{f'{a}|{b}':int(n) for (a,b),n in d.groupby(['action','execution_status']).size().items()},'dataset_sha256':sha(outcome),'entry_dataset_manifest_sha256':sha(ENTRY/'full_entry_dataset_manifest_v3.json'),'entry_outcomes_sha256':entry_manifest['dataset_artifacts']['trade_plan_entry_outcomes_v3.parquet'],'entry_outcomes':entry_manifest['row_counts']['outcomes'],'combined_v3_status':'PASS'}
 (OUT/'management_dataset_audit_v1.json').write_text(json.dumps(audit,sort_keys=True,indent=2)+'\n')
 combined={'stage':'STAGE04F_PROTECTED_TRADE_PLAN_DATASET_V3','status':'PASS','entry_manifest_sha256':sha(ENTRY/'full_entry_dataset_manifest_v3.json'),'management_audit_sha256':sha(OUT/'management_dataset_audit_v1.json'),'entry_outcomes':17328,'management_outcomes':EXPECTED['outcomes'],'management_states':EXPECTED['states'],'frozen_contracts_unchanged':True,'training_started':False}
 (OUT/'combined_v3_dataset_manifest_v1.json').write_text(json.dumps(combined,sort_keys=True,indent=2)+'\n')
 return audit

def main():
 if not controls_ok(): write_status(status='STOPPED'); return 0
 if not (ROOT/'management_population_manifest_v3.json').exists():
  if not enumerate_population(): write_status(status='PAUSED'); return 0
 if not controls_ok(): write_status(status='PAUSED'); return 0
 if not (ROOT/'management_workload_manifest_v1.json').exists(): fail('workload manifest missing')
 if not execute_targets(): return 0
 audit=final_audit(); write_status(status='COMPLETE',processed_states=audit['population_states'],remaining_states=0,generated_outcomes=audit['actual_outcomes'],completion_percentage=100,checkpoint_integrity='PASS',accounting_max_residual_usdt=audit['accounting_max_residual_usdt'],dataset_sha256=audit['dataset_sha256'])
 return 0
if __name__=='__main__': raise SystemExit(main())
