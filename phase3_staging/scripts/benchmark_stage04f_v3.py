"""Bounded representative pilot instrumentation around the unchanged repaired generator.

FULL is the existing generator's checkpointed traversal mode; explicit frozen IDs
bound this invocation to the pilot. This does not launch full dataset generation.
"""
from __future__ import annotations
import argparse, collections, hashlib, json, os, resource, shutil, subprocess, sys, time
from pathlib import Path
import pandas as pd
BASE=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
PREP=BASE/'stage04f_benchmark_client_delivery_compatible_v3'
ROOT=BASE/'stage04f_representative_benchmark_corrected_v3'
SCRIPTS=Path(__file__).resolve().parent
sys.path.insert(0,str(SCRIPTS))
import run_stage04f_pilot_v3 as g

def digest(p): return g.sha(p)
def write(p,x):
 p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_suffix(p.suffix+'.tmp'); tmp.write_text(json.dumps(x,indent=2,sort_keys=True,default=str)+'\n'); tmp.replace(p)
def selection():
 if (ROOT/'pilot_selection_v3.json').exists(): raise ValueError('selection already frozen')
 s=pd.read_parquet(PREP/'entry_states_v3.parquet'); f=pd.read_parquet(PREP/'entry_features_v3.parquet')
 x=s.merge(f[['state_id','atr_14','close']],on='state_id',validate='one_to_one')
 x['causal_atr_fraction']=x.atr_14/x.close
 chosen=[]
 # Two chronological representatives from each causal ATR quartile per split/allocation.
 for _,a in x.groupby(['split','allocation_spot_fraction'],sort=True):
  a=a.sort_values(['causal_atr_fraction','decision_at','state_id']).copy()
  a['quartile']=[min(3,i*4//len(a)) for i in range(len(a))]
  for _,q in a.groupby('quartile',sort=True):
   q=q.sort_values(['decision_at','state_id']); chosen.extend([q.iloc[0],q.iloc[-1]])
 selected=pd.DataFrame(chosen).sort_values(['decision_at','allocation_spot_fraction'])
 assert len(selected)==32 and selected.state_id.nunique()==32
 m=json.loads((PREP/'prepared_state_manifest_v3.json').read_text())
 contracts={p.name:digest(p) for p in g.SPEC.glob('*_v3.json') if p.name in ['dataset_specification_v3.json','feature_registry_v3.json','model_input_schema_v3.json','trade_plan_action_schema_v3.json','management_action_schema_v3.json']}
 assert len(contracts)==5
 for filename,key in [('entry_states_v3.parquet','entry_states_sha256'),('entry_features_v3.parquet','entry_features_sha256')]: assert digest(PREP/filename)==m['compatibility'][key]
 for p,key in [(g.MARKET,'market_source_sha256'),(g.FUNDING,'funding_source_sha256'),(g.LIQUIDITY_CACHE,'liquidity_cache_sha256'),(Path(g.__file__),'generator_source_sha256'),(g.SPEC/'feature_registry_v3.json','feature_registry_sha256'),(g.SPEC/'dataset_specification_v3.json','dataset_specification_sha256'),(Path('phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py'),'simulator_source_sha256'),(SCRIPTS/'prepare_stage04f_states_v3.py','state_preparation_source_sha256')]: assert digest(p)==m['compatibility'][key],key
 original=BASE/'stage04f_protected_trade_plan_dataset_v3/pilot_trade_plan_outcomes_v3.parquet'
 assert digest(original)=='cbdc024e9cdd600b9203a3e2fd021c11e172353601c0588ea3742eb8c028375b'
 fields=['state_id','split','allocation_spot_fraction','decision_at','causal_atr_fraction','quartile']
 record={'scope':'REPRESENTATIVE_PILOT_ONLY','method':'first and last causal timestamp in each within-split/allocation decision-time ATR/price quartile; no future outcomes','states':selected[fields].to_dict('records'),'source_compatibility':m['compatibility'],'contract_hashes':contracts,'original_checkpoint_sha256':digest(original),'generator_unchanged':True,'full_eligible_state_count':len(s),'expected_candidates':608,'expected_outcomes':1824,'created_before_outcomes':True}
 ROOT.mkdir(parents=True,exist_ok=True); write(ROOT/'pilot_selection_v3.json',record)
 print('SELECTION_FROZEN',digest(ROOT/'pilot_selection_v3.json'),len(selected),selected.decision_at.nunique(),flush=True)

def worker(root,ids):
 os.environ['STAGE04F_ARTIFACT_ROOT']=str(root); os.environ['STAGE04F_MODE']='FULL'; os.environ['STAGE04F_STATE_IDS']=','.join(ids)
 g.ROOT=root
 from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence,verify_protection_reconciliation
 original=g.ExchangeSimulator
 audit=open(root/'execution_audit_v3.jsonl','w'); ledger_file=open(root/'execution_ledger_v3.jsonl','w')
 current=[]; events=0; check_seconds=0.; parquet_seconds=0.; claim_checks=0; false_claims=0
 def flush():
  if not current:return
  sim=current.pop(); measured=measure_safety_evidence(sim)
  economic={'ENTRY_FILLED','ENTRY_PARTIALLY_FILLED','ENTRY_UNWIND_FILLED','PROTECTIVE_ORDER_FILLED','MANAGEMENT_REDUCTION_FILLED','LIQUIDATION_EXECUTED'}
  rows=list(sim.execution_ledger); executions=[r for r in rows if r.get('event_type') in economic]; ids_count=collections.Counter(r.get('execution_id') for r in executions if r.get('execution_id'))
  measured.update({'missing_execution_identity_count':sum(not r.get('execution_id') for r in executions),'duplicate_execution_count':sum(n-1 for n in ids_count.values()),'actual_execution_count':len(executions),'event_counts':dict(collections.Counter(r.get('event_type') for r in rows))})
  audit.write(json.dumps(measured,default=str)+'\n'); audit.flush()
  for row in rows: ledger_file.write(json.dumps(row,default=str)+'\n')
  ledger_file.flush()
 class AuditedSimulator(original):
  def __init__(self,*args,**kwargs):
   flush(); super().__init__(*args,**kwargs); current.append(self)
  def process_minute(self,*args,**kwargs):
   nonlocal events,claim_checks,false_claims
   before=len(self.execution_ledger); result=super().process_minute(*args,**kwargs); events+=1
   if len(self.execution_ledger)!=before:
    claim_checks+=1; false_claims+=int(verify_protection_reconciliation(self)['false_confirmation'])
   return result
  def submit_plan(self,*args,**kwargs):
   nonlocal claim_checks,false_claims
   try:return super().submit_plan(*args,**kwargs)
   finally:
    claim_checks+=1; false_claims+=int(verify_protection_reconciliation(self)['false_confirmation'])
 g.ExchangeSimulator=AuditedSimulator
 old_identity=g.checkpoint_identity
 def identity(*a,**kw):
  nonlocal check_seconds
  start=time.monotonic()
  try:return old_identity(*a,**kw)
  finally:check_seconds+=time.monotonic()-start
 g.checkpoint_identity=identity
 old_parquet=pd.DataFrame.to_parquet
 def parquet(*a,**kw):
  nonlocal parquet_seconds
  start=time.monotonic()
  try:return old_parquet(*a,**kw)
  finally:parquet_seconds+=time.monotonic()-start
 pd.DataFrame.to_parquet=parquet
 old_save=g.save
 def save(name,obj):
  if name=='generation_progress_v3.json':obj['scope']='BOUNDED_REPRESENTATIVE_PILOT'
  old_save(name,obj)
 g.save=save
 started=time.monotonic(); g.run(); flush(); audit.close();ledger_file.close()
 write(root/'instrumentation_v3.json',{'market_events':events,'elapsed':time.monotonic()-started,'checkpoint_identity_seconds':check_seconds,'checkpoint_parquet_seconds':parquet_seconds,'protection_claim_checks':claim_checks,'false_current_claims':false_claims,'execution_mode':'existing checkpointed generator, frozen pilot IDs only'})

def rss_tree(parent):
 stats={}
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   text=(p/'stat').read_text(); fields=text[text.rfind(')')+2:].split(); stats[int(p.name)]=(int(fields[1]),int(fields[21])*os.sysconf('SC_PAGE_SIZE'))
  except (FileNotFoundError,ProcessLookupError,PermissionError,ValueError):continue
 descendants={parent}; previous=0
 while len(descendants)!=previous:
  previous=len(descendants); descendants.update(pid for pid,(ppid,_) in stats.items() if ppid in descendants)
 return sum(stats.get(pid,(0,0))[1] for pid in descendants)
def cgroup():
 relative=Path('/proc/self/cgroup').read_text().strip().split('::')[-1];return Path('/sys/fs/cgroup')/relative.lstrip('/')
def capture():
 cg=cgroup();out={}
 for name in ['memory.events','memory.pressure','memory.current','memory.peak','memory.high','memory.max','cpu.stat']:
  try:out[name]=(cg/name).read_text().strip()
  except FileNotFoundError:out[name]=None
 return out

def run_benchmarks():
 selection_path=ROOT/'pilot_selection_v3.json';sel=json.loads(selection_path.read_text());ids=[r['state_id'] for r in sel['states']]
 assert len(ids)==32
 # Warm immutable inputs before BOTH timed runs, never outcome files.
 for p in [g.MARKET,g.FUNDING,g.LIQUIDITY_CACHE,PREP/'entry_states_v3.parquet',PREP/'entry_features_v3.parquet']:digest(p)
 results=[]
 for n in [1,2]:
  runroot=ROOT/f'workers_{n}';runroot.mkdir(exist_ok=False)
  roots=[]
  for j in range(n):
   r=runroot/f'worker_{j}';r.mkdir();roots.append(r)
   for name in ['entry_states_v3.parquet','entry_features_v3.parquet','prepared_state_manifest_v3.json']:(r/name).symlink_to(PREP/name)
  before=capture(); ru=resource.getrusage(resource.RUSAGE_CHILDREN);start=time.monotonic();procs=[];logs=[];peak=0
  for j,r in enumerate(roots):
   log=open(r/'run.log','w');logs.append(log)
   procs.append(subprocess.Popen([sys.executable,__file__,'worker','--root',str(r),'--ids',','.join(ids[j::n])],stdout=log,stderr=subprocess.STDOUT))
  while any(p.poll() is None for p in procs):
   peak=max(peak,rss_tree(os.getpid()));time.sleep(.25)
  wall=time.monotonic()-start;endru=resource.getrusage(resource.RUSAGE_CHILDREN);after=capture()
  for log in logs:log.close()
  if any(p.returncode for p in procs):raise RuntimeError('worker failed; inspect '+str(runroot))
  frames=[pd.read_parquet(p) for r in roots for p in sorted((r/'checkpoints').glob('*.parquet'))];out=pd.concat(frames,ignore_index=True)
  out.to_parquet(runroot/'pilot_outcomes_v3.parquet',index=False)
  keys=['decision_group_id','candidate_id','horizon_hours'];ordered=out.sort_values(keys).reset_index(drop=True)
  economic_hash=hashlib.sha256(ordered.to_json(orient='records',double_precision=15,date_format='iso').encode()).hexdigest()
  inst=[json.loads((r/'instrumentation_v3.json').read_text()) for r in roots]
  audits=[json.loads(line) for r in roots for line in (r/'execution_audit_v3.jsonl').read_text().splitlines()]
  assert len(out)==1824 and out[keys].drop_duplicates().shape[0]==1824
  counts=out.groupby(['decision_group_id','horizon_hours']).size();assert counts.eq(19).all() and len(counts)==96
  waits=out[out.direction=='WAIT'].groupby(['decision_group_id','horizon_hours']).size();assert len(waits)==96 and waits.eq(1).all()
  assert out.groupby(['decision_group_id','horizon_hours']).initial_equity.nunique().eq(1).all()
  residual=float(out.accounting_residual_usdt.abs().max());assert residual<=1e-8
  residual_audit=[a['accounting_residual_abs_usdt'] for a in audits if isinstance(a['accounting_residual_abs_usdt'],(float,int))];assert residual_audit and max(residual_audit)<=1e-8
  safety={}
  for key in ['duplicate_execution_count','missing_execution_identity_count','position_reversal_count','protective_overexecution_count','external_recapitalization_count','unexplained_capital_delta_count','invalid_risk_increase_count','duplicate_funding_count','false_protection_confirmations']:
   numeric=[a[key] for a in audits if isinstance(a[key],(int,float))];safety[key]={'observed':sum(numeric),'evaluated_branches':len(numeric),'not_evaluated_branches':len(audits)-len(numeric)}
   assert numeric and sum(numeric)==0,(key,safety[key])
  events=collections.Counter()
  for a in audits:events.update(a['event_counts'])
  cpu=endru.ru_utime+endru.ru_stime-ru.ru_utime-ru.ru_stime
  size=sum(p.stat().st_size for p in runroot.rglob('*') if p.is_file() and not p.is_symlink())
  result={'workers':n,'wall_clock_seconds':wall,'cpu_seconds':cpu,'cpu_utilization_percent':100*cpu/wall,'aggregate_peak_rss_bytes':peak,'states_per_second':32/wall,'branches_per_second':608/wall,'outcomes_per_second':1824/wall,'market_events':sum(x['market_events'] for x in inst),'market_events_per_second':sum(x['market_events'] for x in inst)/wall,'disk_bytes':size,'disk_bytes_per_state':size/32,'checkpoint_identity_seconds_sum':sum(x['checkpoint_identity_seconds'] for x in inst),'checkpoint_parquet_seconds_sum':sum(x['checkpoint_parquet_seconds'] for x in inst),'economic_sha256':economic_hash,'selection_sha256':digest(selection_path),'outcomes_sha256':digest(runroot/'pilot_outcomes_v3.parquet'),'accounting_max_residual':max(residual,max(residual_audit)),'accounting_failures':0,'duplicate_rows':0,'missing_rows':0,'wait_rows':len(waits),'safety':safety,'event_counts':dict(events),'execution_status_counts':out.execution_status.value_counts().to_dict(),'protection_claim_checks':sum(x['protection_claim_checks'] for x in inst),'false_current_claims':sum(x['false_current_claims'] for x in inst),'resource_before':before,'resource_after':after,'states':32,'branches':608,'outcomes':len(out),'snapshot_endpoint_contract':'unchanged generator restores hash-bound initial state once and clones every branch; endpoints decision_at + horizon_hours','snapshot_hashes':{sid:sel['source_compatibility']['initial_snapshot_hashes'][sid] for sid in ids}}
  assert result['false_current_claims']==0
  write(runroot/'benchmark_result_v3.json',result);results.append(result);print('BENCHMARK_COMPLETE',n,wall,peak,economic_hash,flush=True)
 assert results[0]['economic_sha256']==results[1]['economic_sha256']
 selected=min(results,key=lambda x:x['wall_clock_seconds'])['workers'];speedup=results[0]['wall_clock_seconds']/results[1]['wall_clock_seconds']
 report={'status':'REVIEW','scope':'PILOT_ONLY','selection_sha256':digest(selection_path),'runs':results,'economic_hash_equal':True,'selected_worker_count':selected,'selection_reason':'lower measured wall time with zero measured safety/accounting failures and resource limits','speedup':speedup,'parallel_efficiency':speedup/2,'eligible_full_entry_states':304,'full_entry_branches':5776,'full_entry_outcomes':17328,'estimated_full_seconds':next(r['wall_clock_seconds'] for r in results if r['workers']==selected)*304/32,'estimate_uncertainty':'single stratified pilot and one run per worker count; linear projection includes startup and checkpoint cost, no statistical confidence interval; full runtime may differ with holding durations and shared-host contention','full_generation_started':False,'management_generation_started':False,'training_started':False,'implementation_head':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'instrumentation_sha256':digest(Path(__file__))}
 write(ROOT/'execution_benchmark_v3.json',report)
 print('ALL_COMPLETE',selected,report['estimated_full_seconds'],flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('command',choices=['select','run','worker']);p.add_argument('--root',type=Path);p.add_argument('--ids');a=p.parse_args()
 if a.command=='select':selection()
 elif a.command=='run':run_benchmarks()
 else:worker(a.root,a.ids.split(','))
