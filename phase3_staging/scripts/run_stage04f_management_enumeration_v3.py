from __future__ import annotations
import copy, gzip, hashlib, json, os, shutil, time
from collections import Counter, defaultdict
import pyarrow as pa
import pyarrow.parquet as pq
from pathlib import Path
import pandas as pd

PROJECT=Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
SOURCE=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_full_entry_corrected_v1')
ROOT=Path(os.environ.get('STAGE04F_MANAGEMENT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_population_enumeration_v5'))
if ROOT.exists():
    raise SystemExit(f'REFUSE_EXISTING_ROOT {ROOT}')
ROOT.mkdir(parents=True)
for name in ('entry_states_v3.parquet','entry_features_v3.parquet','prepared_state_manifest_v3.json','full_entry_dataset_manifest_v3.json'):
    shutil.copy2(SOURCE/name, ROOT/name)
os.environ['STAGE04F_ARTIFACT_ROOT']=str(ROOT)
os.environ['STAGE04F_MODE']='MANAGEMENT_ENUMERATION'


if os.environ.get('STAGE04F_MANAGEMENT_SMOKE_STATES'):
    os.environ['STAGE04F_MAX_STATES']=os.environ['STAGE04F_MANAGEMENT_SMOKE_STATES']
else:
    os.environ.pop('STAGE04F_MAX_STATES',None)
os.chdir(PROJECT)
import sys
sys.path.insert(0,str(PROJECT/'phase3_staging'))
sys.path.insert(0,str(PROJECT/'phase3_staging/scripts'))
import run_stage04f_pilot_v3 as g
from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import hourly_bars, build_market_features, portfolio_feature_row, PORTFOLIO_FEATURES
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import capture_execution_state
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController
from crypto_trading_bot.research_v2.gpu_ai_policy.feature_causality import BASE_FEATURES

raw,_,_=g.hrs._load(); raw=g.attach_verified_futures_liquidity(raw)
raw_by_open={pd.Timestamp(r.open_time):r for r in raw.itertuples(index=False)}
market=build_market_features(hourly_bars(raw)).set_index('decision_at')
prepared=pd.read_parquet(ROOT/'entry_states_v3.parquet').set_index('state_id')
event_path=ROOT/'management_population_events_v3.jsonl'
snapshot_dir=ROOT/'management_snapshots_v3'; snapshot_dir.mkdir()
parquet_path=ROOT/'management_population_events_v3.parquet'
schema=pa.schema([
 ('management_state_id',pa.string()),('parent_state_id',pa.string()),('candidate_id',pa.string()),('position_id',pa.string()),
 ('decision_at',pa.string()),('split',pa.string()),('allocation_spot_fraction',pa.float64()),('direction',pa.string()),
 ('position_age_hours',pa.float64()),('protection_state',pa.string()),('connectivity_state',pa.string()),
 ('event_types_json',pa.string()),('events_json',pa.string()),('features_81_json',pa.string()),
 ('management_features_27_json',pa.string()),('execution_snapshot_sha256',pa.string()),('full_execution_snapshot_sha256',pa.string()),('omitted_audit_history_sha256',pa.string()),('snapshot_format',pa.string()),('action_feasibility_json',pa.string())
])
parquet_writer=pq.ParquetWriter(parquet_path,schema,compression='zstd')
event_rows=[]
def flush_event_rows():
    if event_rows:
        parquet_writer.write_table(pa.Table.from_pylist(event_rows,schema=schema))
        event_rows.clear()
counts={'events':0,'positions_open_at_event':0,'feature_failures':0,'parent_states':0,'hours_scanned':0,'excluded_incomplete_target_window':0,'snapshots_omitted_for_population_only':0}
seen_state_ids=set(); seen_parent_ids=set(); seen_candidate_ids=set(); seen_timestamps=set()
distributions=defaultdict(Counter)
started=time.monotonic(); stream=event_path.open('w',encoding='utf-8',buffering=1)
def compact_continuation_snapshot(full):
    snapshot=copy.deepcopy(full)
    if snapshot.get('schema_version')!='DYNAMIC_MANAGEMENT_EXECUTION_SNAPSHOT_V3':
        raise ValueError('unexpected management snapshot schema')
    ex=snapshot['exchange_snapshot']
    omitted={
        'events':ex['events'],'execution_ledger':ex['execution_ledger'],
        'processed_market_event_ids':ex['processed_market_event_ids'],
        'processed_market_payloads':ex['processed_market_payloads'],
        'processed_funding_settlement_ids':ex['processed_funding_settlement_ids'],
        'processed_funding_payloads':ex['processed_funding_payloads'],
        'account_output_journals':ex['account_output_journals'],
        'management_generated_events':snapshot['management_state']['generated_events'],
        'management_suppressed_events':snapshot['management_state']['suppressed_events'],
        'management_decisions':snapshot['management_state']['decisions'],
    }
    history_sha=hashlib.sha256(json.dumps(snapshot_encode(omitted),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    ex['events']=[]; ex['execution_ledger']=[]
    ex['processed_market_event_ids']=[]; ex['processed_market_payloads']={}
    ex['processed_funding_settlement_ids']=[]; ex['processed_funding_payloads']={}
    ex['account_output_journals']={k:[] for k in ex['account_output_journals']}
    ex['portfolio_execution_state']['output_journal']={k:0 for k in ex['portfolio_execution_state']['output_journal']}
    ms=snapshot['management_state']; ms['generated_events']=[]; ms['suppressed_events']=[]; ms['decisions']=[]
    return snapshot,history_sha

def snapshot_encode(value):
    if isinstance(value,pd.Timestamp): return {'__utc_timestamp__':value.isoformat()}
    if isinstance(value,dict): return {str(k):snapshot_encode(v) for k,v in value.items()}
    if isinstance(value,(list,tuple,set)): return [snapshot_encode(v) for v in sorted(value,key=str)] if isinstance(value,set) else [snapshot_encode(v) for v in value]
    if hasattr(value,'item'): return snapshot_encode(value.item())
    return value
class CapturingSimulator(g.ExchangeSimulator):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._dm=DynamicManagementController(self)
    def process_minute(self,**kwargs):
        out=super().process_minute(**kwargs)
        at=pd.Timestamp(kwargs['at'])
        pos=self.position
        if at.minute != 0:
            if pos is not None:
                minute=raw_by_open.get(at-pd.Timedelta(minutes=1))
                if minute is None:
                    raise RuntimeError(f'missing completed minute {at-pd.Timedelta(minutes=1)}')
                side=int(pos.side); entry=float(pos.average_entry); qty=float(pos.quantity)
                favorable=max(0.0,((float(minute.futures_high) if side>0 else float(minute.futures_low))-entry)*side)
                adverse=max(0.0,(entry-(float(minute.futures_low) if side>0 else float(minute.futures_high)))*side)
                best=max(0.0,(float(minute.futures_high)-entry)*qty) if side>0 else max(0.0,(entry-float(minute.futures_low))*qty)
                self._dm.state.max_favorable=max(self._dm.state.max_favorable,favorable)
                self._dm.state.max_adverse=max(self._dm.state.max_adverse,adverse)
                self._dm.state.max_unrealized_pnl=max(self._dm.state.max_unrealized_pnl,best)
            return out
        counts['hours_scanned']+=1
        if pos is None or self.trade_plan is None:
            return out
        counts['positions_open_at_event']+=1
        if not self._dm.state.original_quantity:
            self._dm.state.original_quantity=float(pos.quantity)
        minute=raw_by_open.get(at-pd.Timedelta(minutes=1))
        if minute is None or at not in market.index:
            raise RuntimeError(f'missing exact completed causal bar {at}')
        mr=market.loc[at]
        if isinstance(mr,pd.DataFrame): mr=mr.iloc[0]
        ev=self._dm.detect_events(at=at,futures_price=float(minute.futures_close),mark_price=float(minute.mark_close),atr=float(mr['atr_14']),observed_high=float(minute.futures_high),observed_low=float(minute.futures_low),scheduled=True)
        if not ev:
            return out
        mf=self._dm.features(at=at,futures_price=float(minute.futures_close),mark_price=float(minute.mark_close),atr=float(mr['atr_14']),observed_high=float(minute.futures_high),observed_low=float(minute.futures_low))
        context=capture_execution_state(self.account,{'spot_mark':float(minute.spot_close),'futures_mark':float(minute.mark_close)})
        p_row={'serialized_account_state':json.dumps(context['account_state'],sort_keys=True,separators=(',',':')),'serialized_execution_context':json.dumps(context['execution_context'],sort_keys=True,separators=(',',':')),'decision_at':at}
        pf=portfolio_feature_row(p_row)
        cols=list(BASE_FEATURES)+[f'{tf}_{c}' for tf in ('4h','1d') for c in BASE_FEATURES]
        base={k:float(mr[k]) for k in cols}
        base.update({k:float(pf[k]) for k in PORTFOLIO_FEATURES})
        if len(base)!=81 or any(not pd.notna(v) for v in base.values()) or len(mf)!=27:
            counts['feature_failures']+=1
            raise RuntimeError(f'causal feature contract failure at {at}: base={len(base)}, management={len(mf)}')
        plan_id=str(self.trade_plan.plan_id); sid=plan_id.split(':',1)[0]
        state_id=hashlib.sha256(f'{plan_id}|{self.position_id}|{at.isoformat()}'.encode()).hexdigest()
        src=prepared.loc[sid]
        split_end=pd.Timestamp({'TRAIN':'2020-07-01T00:00:00Z','DEVELOPMENT_VALIDATION':'2021-01-01T00:00:00Z'}[str(src['split'])])
        if at+pd.Timedelta(hours=168)>split_end:
            counts['excluded_incomplete_target_window']+=1
            return out
        selected_raw=os.environ.get('STAGE04F_MANAGEMENT_EVENT_STATE_IDS')
        if selected_raw and state_id not in set(selected_raw.split(',')):
            return out
        if os.environ.get('STAGE04F_MANAGEMENT_SNAPSHOT_MODE','CAPTURE')=='ENUMERATION_ONLY':
            full_snapshot_hash=None; snapshot_hash=None; omitted_history_hash=None
            snapshot_format='ENUMERATION_ONLY_NO_SNAPSHOT'
            counts['snapshots_omitted_for_population_only']+=1
        else:
            full_snapshot=self._dm.execution_snapshot()
            full_json=json.dumps(snapshot_encode(full_snapshot),sort_keys=True,separators=(',',':'),allow_nan=False)
            full_snapshot_hash=hashlib.sha256(full_json.encode()).hexdigest()
            compact_snapshot,omitted_history_hash=compact_continuation_snapshot(full_snapshot)
            snapshot_json=json.dumps(snapshot_encode(compact_snapshot),sort_keys=True,separators=(',',':'),allow_nan=False)
            snapshot_hash=hashlib.sha256(snapshot_json.encode()).hexdigest()
            snapshot_path=snapshot_dir/f'{snapshot_hash}.json.gz'
            if not snapshot_path.exists():
                snapshot_path.write_bytes(gzip.compress(snapshot_json.encode(),compresslevel=6,mtime=0))
            snapshot_format='ECONOMIC_CONTINUATION_COMPACT_V1'
        record={'management_state_id':state_id,'parent_state_id':sid,'candidate_id':plan_id,'position_id':self.position_id,'decision_at':at.isoformat(),'split':str(src['split']),'allocation_spot_fraction':float(src['allocation_spot_fraction']),'direction':'LONG' if int(self.position.side)>0 else 'SHORT','position_age_hours':max(0.,(at-pd.Timestamp(self.position.entry_time)).total_seconds()/3600),'protection_state':str(self.protection_confirmation_state),'connectivity_state':str(self.connectivity.value),'event_types':[x['event'] for x in ev],'events':[{'event_id':x['event_id'],'event':x['event'],'at':x['at']} for x in ev],'features_81':base,'management_features_27':{k:(None if isinstance(v,float) and v==float('inf') else None if pd.isna(v) else v) for k,v in mf.items()},'execution_snapshot_sha256':snapshot_hash,'full_execution_snapshot_sha256':full_snapshot_hash,'omitted_audit_history_sha256':omitted_history_hash,'snapshot_format':snapshot_format,'action_feasibility':self._dm.enumerate_actions(at=at+pd.Timedelta(minutes=1),futures_price=float(minute.futures_close),mark_price=float(minute.mark_close),atr=float(mr['atr_14']),market_data_at=at,event_triggered=True)}
        event_rows.append({'management_state_id':record['management_state_id'],'parent_state_id':sid,'candidate_id':plan_id,'position_id':self.position_id,'decision_at':at.isoformat(),'split':str(src['split']),'allocation_spot_fraction':float(src['allocation_spot_fraction']),'direction':record['direction'],'position_age_hours':record['position_age_hours'],'protection_state':record['protection_state'],'connectivity_state':record['connectivity_state'],'event_types_json':json.dumps(record['event_types'],sort_keys=True,separators=(',',':')),'events_json':json.dumps(record['events'],sort_keys=True,separators=(',',':')),'features_81_json':json.dumps(base,sort_keys=True,separators=(',',':'),allow_nan=False),'management_features_27_json':json.dumps(record['management_features_27'],sort_keys=True,separators=(',',':'),allow_nan=False),'execution_snapshot_sha256':snapshot_hash,'full_execution_snapshot_sha256':full_snapshot_hash,'omitted_audit_history_sha256':omitted_history_hash,'snapshot_format':snapshot_format,'action_feasibility_json':json.dumps(record['action_feasibility'],sort_keys=True,separators=(',',':'),allow_nan=False)})
        seen_state_ids.add(record['management_state_id'])
        if sid not in seen_parent_ids: counts['parent_states']+=1
        seen_parent_ids.add(sid); seen_candidate_ids.add(plan_id); seen_timestamps.add(at.isoformat())
        distributions['split'][record['split']]+=1
        distributions['allocation'][str(record['allocation_spot_fraction'])]+=1
        distributions['direction'][record['direction']]+=1
        distributions['protection_state'][record['protection_state']]+=1
        distributions['connectivity_state'][record['connectivity_state']]+=1
        distributions['position_age_bucket'][f'{int(record["position_age_hours"]//6)*6}-{int(record["position_age_hours"]//6)*6+6}h']+=1
        for event_type in record['event_types']: distributions['event_type'][event_type]+=1
        for action_row in record['action_feasibility']:
            distributions['action_feasibility'][action_row['action']+':'+('FEASIBLE' if action_row.get('feasible') else 'INFEASIBLE')]+=1
        if len(event_rows)>=128: flush_event_rows()
        counts['events']+=1
        stream.write(json.dumps(record,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
        return out

g.ExchangeSimulator=CapturingSimulator
print('ENUMERATION_START',flush=True)
g.run()
stream.flush(); stream.close(); flush_event_rows(); parquet_writer.close()
sha=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
manifest={'stage':'STAGE04F_MANAGEMENT_POPULATION_ENUMERATION_V3','status':'ENUMERATION_COMPLETE','parent_states_processed':int(len(seen_parent_ids)),'management_population_count':int(len(seen_state_ids)),'unique_decision_timestamps':int(len(seen_timestamps)),'unique_parent_trajectories':int(len(seen_candidate_ids)),'unique_parent_states':int(len(seen_parent_ids)),'counts':counts,'distributions':{k:dict(v) for k,v in distributions.items()},'elapsed_seconds':time.monotonic()-started,'source_entry_manifest_sha256':sha(SOURCE/'full_entry_dataset_manifest_v3.json'),'dataset_specification_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/dataset_specification_v3.json'),'management_action_schema_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/management_action_schema_v3.json'),'source_market_sha256':sha(g.MARKET),'source_funding_sha256':sha(g.FUNDING),'liquidity_cache_sha256':sha(g.LIQUIDITY_CACHE),'events_sha256':sha(parquet_path),'event_log_sha256':sha(event_path),'snapshot_count':len(list(snapshot_dir.glob('*.json.gz'))),'features_81_verified':bool(counts['feature_failures']==0),'management_features_27_verified':bool(counts['feature_failures']==0),'target_values_used_for_enumeration':False,'snapshot_format':'ECONOMIC_CONTINUATION_COMPACT_V1' if len(list(snapshot_dir.glob('*.json.gz'))) else 'ENUMERATION_ONLY_NO_SNAPSHOT','snapshots_keep_full_economic_and_execution_state':bool(len(list(snapshot_dir.glob('*.json.gz')))),'append_only_audit_prefixes_retained_by_sha256':bool(len(list(snapshot_dir.glob('*.json.gz')))),'population_only_snapshot_omission':bool(os.environ.get('STAGE04F_MANAGEMENT_SNAPSHOT_MODE')=='ENUMERATION_ONLY')}
(ROOT/'management_population_manifest_v3.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print('ENUMERATION_RESULT',json.dumps(manifest,sort_keys=True),flush=True)
