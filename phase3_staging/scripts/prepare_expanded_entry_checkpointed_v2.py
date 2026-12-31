from __future__ import annotations
import copy,fcntl,hashlib,itertools,json,os,pickle,signal,sys,time
from pathlib import Path
import numpy as np,pandas as pd
P=Path('/home/sergey/projects/traiding_pilot_stage04f_clean');sys.path[:0]=[str(P/'phase3_staging'),str(P/'phase3_staging/scripts')]
from crypto_trading_bot.research_v2.gpu_ai_policy import historical_restore_scale as hrs
from crypto_trading_bot.research_v2.gpu_ai_policy.single_historical_proof import MARKET,FUNDING,_advance
from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import hourly_bars,build_market_features,portfolio_feature_row
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state,serialize_execution_state,deserialize_execution_state,restore_execution_state,execution_state_sha256,JOURNAL_FIELDS
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_expanded_entry_full_v1');STATE=Path('/var/lib/stage04f-expanded-entry-preflight');SPEC=P/'docs/research/stage04f_protected_trade_plan_dataset_v3';LIQ=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet')
SPLIT=pd.Timestamp('2020-07-01T00:00:00Z');END=pd.Timestamp('2021-01-01T00:00:00Z');ALLOCS=(.60,.40);N168=10080;STOP=False
LEGACY_RUNNER_SHA256='3c481d15b06eb56368b9b504851d61c6dbcdc6f619bf09032c67f56bcaa5c673'
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def atomic(path,obj,binary=False):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.tmp')
 if binary:
  with open(tmp,'wb') as f:pickle.dump(obj,f,pickle.HIGHEST_PROTOCOL);f.flush();os.fsync(f.fileno())
 else:
  with open(tmp,'w') as f:json.dump(obj,f,sort_keys=True,indent=2,default=str);f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(tmp,path);fd=os.open(path.parent,os.O_DIRECTORY);os.fsync(fd);os.close(fd)
def compat():
 paths=[MARKET,FUNDING,LIQ,SPEC/'feature_registry_v3.json',SPEC/'dataset_specification_v3.json',P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py',P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/single_historical_proof.py',P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/historical_restore_scale.py',P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/causal_feature_dataset.py',P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/portfolio_snapshot.py',Path(__file__)]
 return {'hashes':{str(x):sha(x) for x in paths},'allocations':list(ALLOCS),'split':str(SPLIT),'end':str(END),'purge':168,'embargo':24,'horizons':[24,72,168],'action':'SKIP','checkpoint_schema':2,'python':sys.version,'numpy':np.__version__,'pandas':pd.__version__}
def checkpoint_compatible(saved,cfg,runner=Path(__file__)):
 if saved==cfg:return True
 if not isinstance(saved,dict) or not isinstance(cfg,dict):return False
 old=dict(saved);new=dict(cfg);key=str(runner)
 old_hashes=dict(old.get('hashes',{}));new_hashes=dict(new.get('hashes',{}))
 if old_hashes.get(key)!=LEGACY_RUNNER_SHA256 or new_hashes.get(key)!=sha(runner):return False
 old_hashes[key]=new_hashes[key];old['hashes']=old_hashes;new['hashes']=new_hashes
 return old==new

def completed_preflight_reusable(state,root,cfg,runner=Path(__file__)):
 progress_path=state/'progress.json';manp=root/'prepared_state_manifest_v3.json';auditp=root/'snapshot_audit_v1.json'
 if not progress_path.exists() or json.loads(progress_path.read_text()).get('status')!='PASS':return False
 if not manp.is_file() or not auditp.is_file():raise RuntimeError('progress PASS without manifest/audit; refusing replay')
 man=json.loads(manp.read_text());audit=json.loads(auditp.read_text())
 if man.get('status')!='PREPARED_AUDIT_PASS' or audit.get('status')!='PASS':raise RuntimeError('completed preflight evidence status mismatch')
 if man.get('state_count')!=11630 or man.get('expected_outcomes')!=662910 or man.get('split_counts')!={'TRAIN':4224,'DEVELOPMENT_VALIDATION':7406}:raise RuntimeError('completed manifest contract mismatch')
 if audit.get('state_count')!=11630 or audit.get('expected_outcomes')!=662910 or audit.get('split_counts')!={'TRAIN':4224,'DEVELOPMENT_VALIDATION':7406}:raise RuntimeError('completed audit contract mismatch')
 repro=man.get('reproducibility',{})
 if repro.get('independent_full_replays')!=2 or repro.get('snapshot_hash_parity')!='PASS' or repro.get('feature_hash_parity')!='PASS' or repro.get('checkpoint_resume_parity')!='PASS':raise RuntimeError('completed manifest parity gates failed')
 if audit.get('replay_state_hash_parity')!='PASS' or audit.get('replay_feature_hash_parity')!='PASS' or audit.get('checkpoint_resume_parity')!='PASS' or audit.get('nonflat_states')!=0 or audit.get('future_available_features')!=0:raise RuntimeError('completed audit parity/causality gates failed')
 src=man.get('source_hashes',{}).get('expanded_replay_source_sha256')
 if src not in {LEGACY_RUNNER_SHA256,sha(runner)}:raise RuntimeError('completed runner provenance mismatch')
 artifacts=man.get('artifacts',{})
 if set(artifacts)!={'entry_states_v3.parquet','entry_features_v3.parquet'}:raise RuntimeError('completed artifact set mismatch')
 for name,expected in artifacts.items():
  if sha(root/name)!=expected or audit.get('artifact_sha256',{}).get(name)!=expected:raise RuntimeError('completed artifact sha256 mismatch: '+name)
 return True

def execute_and_record_errors(call,progress_path):
 try:return call()
 except Exception as exc:
  atomic(progress_path,{'status':'ERROR','heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat(),'last_error':repr(exc)})
  raise

def load():
 f,fu,c=hrs._load();ts=pd.to_datetime(f.open_time,utc=True)
 if ts.min()<pd.Timestamp('2020-01-01T00:00Z') or ts.max()>=END or not ts.is_monotonic_increasing or ts.duplicated().any():raise ValueError('2020 source/timestamp gate failed')
 h=hourly_bars(f);m=build_market_features(h).set_index('decision_at',drop=False);r=json.loads((SPEC/'feature_registry_v3.json').read_text())
 return f,fu,c,h,m,r
def savecp(path,cfg,b):
 b['cfg']=cfg;b['rows_total']=b['rows_total'];atomic(path,b,True);atomic(STATE/'checkpoint.json',{'path':str(path),'sha256':sha(path),'pass':b['pass'],'cursor':b['cursor'],'events':b['events'],'heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat()})
def replay(f,fu,cont,m,reg,passno,cfg,path,resume=None,limit=None,interrupt=None):
 total=len(f) if limit is None else min(len(f),limit);dtcol=pd.to_datetime(f.decision_at,utc=True);mc=reg['market_features'];pc=reg['portfolio_features']
 if len(mc)!=60 or len(pc)!=21:raise ValueError('frozen registry mismatch')
 if resume:
  if not checkpoint_compatible(resume['cfg'],cfg) or resume['rows_total']!=len(f) or resume['pass']!=passno:raise ValueError('checkpoint incompatible with code/config/data/pass')
  i=resume['cursor'];acc=resume['accounts'];states=resume['states'];features=resume['features'];hashes=resume['hashes'];skips=resume['skips'];hours=resume['hours'];events=resume['events'];elapsed0=resume['elapsed']
 else:
  i=0;acc=[hrs._new_account(f.iloc[0],x) for x in ALLOCS];states=[];features=[];hashes=[];skips=hours=events=elapsed0=0
 started=time.monotonic();lastcp=started;rows=itertools.islice(f.itertuples(index=False),i,total)
 while i<total:
  row=next(rows);e=hrs._event(row,i,fu);dt=pd.Timestamp(e['decision_at'])
  for a,alloc in zip(acc,ALLOCS):
   ctx=hrs._context(e,i,alloc);before=(a.spot_trade_count,len(a.order_trace),len(a.action_trace));_advance(a,ctx,e,'SKIP');after=(a.spot_trade_count,len(a.order_trace),len(a.action_trace));skips+=1;events+=1
   if after[0]!=before[0] or after[1:]!=before[1:] or a.futures.primary is not None or a.futures.hedge is not None:raise AssertionError('SKIP mutated futures/orders')
  if dt.minute==0:
   hours+=1
   if cont[i] and i+N168<=len(f) and dtcol.iloc[i+N168-1]==dt+pd.Timedelta(hours=168)-pd.Timedelta(minutes=1):
    split='TRAIN' if dt<SPLIT else 'DEVELOPMENT_VALIDATION'
    if not (split=='TRAIN' and dt+pd.Timedelta(hours=192)>SPLIT) and dt in m.index:
     mr=m.loc[dt]
     if isinstance(mr,pd.DataFrame):raise AssertionError('duplicate market feature timestamp')
     mv={x:float(mr[x]) if pd.notna(mr[x]) else np.nan for x in mc}
     if np.isfinite(np.asarray(list(mv.values()),float)).all():
      for a,alloc in zip(acc,ALLOCS):
       ctx=hrs._context(e,i,alloc);snap=capture_execution_state(a,ctx)
       if snap['account_state']['futures']['primary'] is not None or snap['account_state']['futures']['hedge'] is not None:raise AssertionError('nonflat snapshot')
       pref={x:copy.deepcopy(getattr(a,x)) for x in JOURNAL_FIELDS};rest,rc=restore_execution_state(deserialize_execution_state(serialize_execution_state(snap)),journal_prefixes=pref)
       ok=all((pd.Timestamp(v['__utc_timestamp__'])==rc[k]) if isinstance(v,dict) and '__utc_timestamp__' in v else v==rc[k] for k,v in snap['execution_context'].items())
       if not ok or rest.futures.primary is not None or rest.futures.hedge is not None:raise AssertionError('snapshot restoration mismatch')
       sid=f'flat-skip-2020-{dt.strftime("%Y%m%dT%H%MZ")}-spot{int(alloc*100):02d}'
       raw={'state_id':sid,'decision_group_id':sid,'index':int(i),'decision_at':dt,'available_at':dt,'split':split,'allocation_spot_fraction':float(alloc),'serialized_account_state':json.dumps(snap['account_state'],sort_keys=True),'serialized_execution_context':json.dumps(snap['execution_context'],sort_keys=True)}
       fv={**mv,**portfolio_feature_row(raw)}
       if len(fv)!=81 or not np.isfinite(np.asarray(list(fv.values()),float)).all():raise AssertionError('feature completeness/finiteness failed')
       fv.update({'state_id':sid,'decision_at':dt,'available_at':pd.Timestamp(mr['available_at'])})
       if pd.Timestamp(fv['available_at'])>dt:raise AssertionError('future feature availability')
       eq=rest.equity(float(e['mark_close']),float(e['spot_close']))
       if not np.isclose(eq,rest.spot.equity(float(e['spot_close']))+rest.futures.equity(float(e['mark_close'])),rtol=0,atol=1e-8):raise AssertionError('accounting mismatch')
       raw.update({'snapshot_sha256':execution_state_sha256(snap),'spot_cash':float(rest.spot.cash),'spot_quantity':float(rest.spot.eth),'spot_equity':float(rest.spot.equity(float(e['spot_close']))),'futures_equity':float(rest.futures.equity(float(e['mark_close']))),'total_equity':float(eq)})
       raw['feature_sha256']=hashlib.sha256(json.dumps(fv,sort_keys=True,default=str).encode()).hexdigest();states.append(raw);features.append(fv);hashes.append(raw['snapshot_sha256'])
  i+=1;now=time.monotonic()
  if interrupt and i==interrupt:return {'pass':passno,'cursor':i,'accounts':acc,'states':states,'features':features,'hashes':hashes,'skips':skips,'hours':hours,'events':events,'elapsed':elapsed0+now-started,'rows_total':len(f)},False
  if now-lastcp>=300 or STOP:
   b={'pass':passno,'cursor':i,'accounts':acc,'states':states,'features':features,'hashes':hashes,'skips':skips,'hours':hours,'events':events,'elapsed':elapsed0+now-started,'rows_total':len(f)}
   savecp(path,cfg,b);speed=events/max(b['elapsed'],1e-9)
   atomic(STATE/'progress.json',{'status':'RUNNING','pass':passno,'cursor_rows':i,'total_rows':total,'percent':100*((passno-1)*total*2+events)/(4*len(f)),'processed_events':(passno-1)*total*2+events,'pass_events':events,'total_events':4*len(f),'throughput_events_per_second':speed,'eta_seconds':max(0,4*len(f)-((passno-1)*total*2+events))/speed,'active_seconds':b['elapsed'],'heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat(),'last_error':None})
   if STOP:raise InterruptedError('SIGTERM checkpointed safely')
   lastcp=now
 b={'pass':passno,'cursor':i,'accounts':acc,'states':states,'features':features,'hashes':hashes,'skips':skips,'hours':hours,'events':events,'elapsed':elapsed0+time.monotonic()-started,'rows_total':len(f)}
 return b,True
def parity(f,fu,c,h,m,r,cfg):
 q=STATE/'parity';q.mkdir(parents=True,exist_ok=True);cp=q/'forced_interrupt.pkl'
 direct,_=replay(f,fu,c,m,r,99,cfg,cp,limit=2048)
 cut,_=replay(f,fu,c,m,r,99,cfg,cp,limit=2048,interrupt=1024);cut['cfg']=cfg;atomic(cp,cut,True);resume=pickle.loads(cp.read_bytes())
 joined,_=replay(f,fu,c,m,r,99,cfg,cp,resume=resume,limit=2048)
 def finalhash(b):
  e=hrs._event(next(itertools.islice(f.itertuples(index=False),2047,2048)),2047,fu)
  return [execution_state_sha256(capture_execution_state(a,hrs._context(e,2047,x))) for a,x in zip(b['accounts'],ALLOCS)]
 a=finalhash(direct);b=finalhash(joined)
 if a!=b or direct['states']!=joined['states'] or direct['features']!=joined['features']:raise AssertionError('interruption/resume exact hash parity failed')
 out={'status':'PASS','rows':2048,'interrupt_after_rows':1024,'continuous_snapshot_sha256':a,'resumed_snapshot_sha256':b,'exact_snapshot_hash_parity':True}
 atomic(q/'checkpoint_resume_parity.json',out);return out
class InterruptedError(Exception):pass
def main():
 STATE.mkdir(parents=True,exist_ok=True)
 with open(STATE/'runner.lock','w') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise RuntimeError('preflight already active')
  cfg=compat()
  if os.getenv('STAGE04F_PARITY_ONLY')!='1' and completed_preflight_reusable(STATE,ROOT,cfg):
   print('previous preflight PASS and artifact hashes verified; replay skipped');return 0
  atomic(STATE/'progress.json',{'status':'RUNNING','heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat(),'last_error':None})
  f,fu,c,h,m,r=load()
  if os.getenv('STAGE04F_PARITY_ONLY')=='1':print(json.dumps(parity(f,fu,c,h,m,r,cfg)));return 0
  pp=STATE/'parity/checkpoint_resume_parity.json'
  if not pp.exists() or json.loads(pp.read_text()).get('status')!='PASS':raise RuntimeError('checkpoint parity gate missing')
  cp=STATE/'preflight_checkpoint.pkl';saved=pickle.loads(cp.read_bytes()) if cp.exists() else None
  cur=saved['pass'] if saved else 1;res=saved;done={}
  pass1=STATE/'pass1.pkl'
  if pass1.exists():
   old=pickle.loads(pass1.read_bytes())
   if not checkpoint_compatible(old.get('cfg'),cfg):raise RuntimeError('completed pass 1 incompatible with current code/config/data')
   done[1]=old
  while cur<=2:
   b,complete=replay(f,fu,c,m,r,cur,cfg,cp,resume=res)
   if not complete:raise RuntimeError('unexpected incomplete replay')
   done[cur]=b;atomic(STATE/f'pass{cur}.pkl',{**b,'cfg':cfg},True);atomic(STATE/'progress.json',{'status':'PASS_'+str(cur)+'_COMPLETE','pass':cur,'cursor_rows':len(f),'processed_events':b['events'],'heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat()})
   cur+=1;res=None
   if cur<=2 and cp.exists():cp.unlink()
  x,y=done[1],done[2]
  if x['hashes']!=y['hashes'] or [z['state_id'] for z in x['states']]!=[z['state_id'] for z in y['states']] or [z['feature_sha256'] for z in x['states']]!=[z['feature_sha256'] for z in y['states']]:raise AssertionError('two full replay passes differ')
  s=pd.DataFrame(x['states']);ft=pd.DataFrame(x['features']);counts=s.groupby('split').size().to_dict()
  if len(s)!=11630 or counts.get('TRAIN')!=4224 or counts.get('DEVELOPMENT_VALIDATION')!=7406 or len(s)*19*3!=662910 or s.state_id.duplicated().any():raise AssertionError(f'population contract failed: {len(s)} {counts}')
  sp=ROOT/'entry_states_v3.parquet';fp=ROOT/'entry_features_v3.parquet'
  for p,df in ((sp,s),(fp,ft)):
   tmp=p.with_suffix('.partial.parquet');df.to_parquet(tmp,index=False)
   with open(tmp,'rb') as f0:os.fsync(f0.fileno())
   os.replace(tmp,p)
  H=cfg['hashes'];src={'market_source_sha256':H[str(MARKET)],'funding_source_sha256':H[str(FUNDING)],'liquidity_cache_sha256':H[str(LIQ)],'feature_registry_sha256':H[str(SPEC/'feature_registry_v3.json')],'dataset_specification_sha256':H[str(SPEC/'dataset_specification_v3.json')],'simulator_source_sha256':H[str(P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py')],'generator_source_sha256':sha(P/'phase3_staging/scripts/run_stage04f_pilot_v3.py'),'compatibility_state_preparation_sha256':sha(P/'phase3_staging/scripts/prepare_stage04f_states_v3.py'),'expanded_replay_source_sha256':sha(Path(__file__)),'feature_builder_source_sha256':H[str(P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/causal_feature_dataset.py')],'snapshot_schema_source_sha256':H[str(P/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/portfolio_snapshot.py')]}
  ac={str(k[0])+'|'+str(k[1]):int(v) for k,v in s.groupby(['split','allocation_spot_fraction']).size().items()}
  man={'schema':'stage04f_expanded_entry_prepared_state_manifest_v1','status':'PREPARED_AUDIT_PASS','scope':'ETHUSDT 2020; causal permanent-SKIP replay; spot allocations 0.4 and 0.6','state_count':len(s),'feature_count':81,'split_counts':counts,'allocation_split_counts':ac,'expected_outcomes':662910,'actions_per_state':19,'horizons_hours':[24,72,168],'causality':{'snapshot_available_at_le_decision_at':True,'features_available_at_le_decision_at':True,'permanent_action':'SKIP','future_selection':False,'train_purge_hours':168,'train_embargo_hours':24},'safety':{'futures_positions_created':False,'orders_after_initial_spot_allocation':False,'manual_account_values':False},'reproducibility':{'independent_full_replays':2,'snapshot_hash_parity':'PASS','feature_hash_parity':'PASS','checkpoint_resume_parity':'PASS'},'source_hashes':src,'compatibility':{'market_source_sha256':src['market_source_sha256'],'funding_source_sha256':src['funding_source_sha256'],'liquidity_cache_sha256':src['liquidity_cache_sha256'],'feature_registry_sha256':src['feature_registry_sha256'],'dataset_specification_sha256':src['dataset_specification_sha256'],'simulator_source_sha256':src['simulator_source_sha256'],'generator_source_sha256':src['generator_source_sha256'],'state_preparation_source_sha256':src['compatibility_state_preparation_sha256'],'entry_states_sha256':sha(sp),'entry_features_sha256':sha(fp),'initial_snapshot_hashes':{z.state_id:z.snapshot_sha256 for z in s.itertuples()}},'artifacts':{'entry_states_v3.parquet':sha(sp),'entry_features_v3.parquet':sha(fp)}}
  atomic(ROOT/'prepared_state_manifest_v3.json',man);audit={'status':'PASS','state_count':len(s),'split_counts':counts,'allocation_split_counts':ac,'expected_outcomes':662910,'distinct_timestamps':int(s.decision_at.nunique()),'features_per_state':81,'replay_audit':{'minute_skip_calls':x['skips'],'hourly_candidates':x['hours']},'replay_state_hash_parity':'PASS','replay_feature_hash_parity':'PASS','checkpoint_resume_parity':'PASS','nonflat_states':0,'future_available_features':0,'source_hashes':src,'artifact_sha256':man['artifacts']}
  atomic(ROOT/'snapshot_audit_v1.json',audit);atomic(STATE/'progress.json',{'status':'PASS','state_count':len(s),'expected_outcomes':662910,'heartbeat_utc':pd.Timestamp.now(tz='UTC').isoformat()});print(json.dumps(audit,sort_keys=True));return 0
def term(*_):
 global STOP
 STOP=True
signal.signal(signal.SIGTERM,term)
if __name__=='__main__':
 sys.exit(execute_and_record_errors(main,STATE/'progress.json'))

