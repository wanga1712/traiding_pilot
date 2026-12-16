from __future__ import annotations
import hashlib, json, os, shutil, time
from pathlib import Path
import pandas as pd

PROJECT=Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
SOURCE=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_full_entry_corrected_v1')
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_population_enumeration_v1')
if ROOT.exists():
    raise SystemExit(f'REFUSE_EXISTING_ROOT {ROOT}')
ROOT.mkdir(parents=True)
for name in ('entry_states_v3.parquet','entry_features_v3.parquet','prepared_state_manifest_v3.json'):
    shutil.copy2(SOURCE/name, ROOT/name)
os.environ['STAGE04F_ARTIFACT_ROOT']=str(ROOT)
os.environ['STAGE04F_MODE']='FULL'
os.environ.pop('STAGE04F_STATE_IDS',None)
os.environ.pop('STAGE04F_MAX_STATES',None)
os.chdir(PROJECT)
import sys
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
counts={'events':0,'positions_open_at_event':0,'feature_failures':0,'parent_states':0,'hours_scanned':0}
started=time.monotonic(); stream=event_path.open('w',encoding='utf-8',buffering=1)
class CapturingSimulator(g.ExchangeSimulator):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._dm=DynamicManagementController(self)
    def process_minute(self,**kwargs):
        out=super().process_minute(**kwargs)
        at=pd.Timestamp(kwargs['at'])
        if at.minute != 0:
            return out
        counts['hours_scanned']+=1
        pos=self.position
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
        src=prepared.loc[sid]
        record={'management_state_id':hashlib.sha256(f'{plan_id}|{self.position_id}|{at.isoformat()}'.encode()).hexdigest(),'parent_state_id':sid,'candidate_id':plan_id,'position_id':self.position_id,'decision_at':at.isoformat(),'split':str(src['split']),'allocation_spot_fraction':float(src['allocation_spot_fraction']),'direction':str(self.position.side),'position_age_hours':max(0.,(at-pd.Timestamp(self.position.entry_time)).total_seconds()/3600),'protection_state':str(self.protection_confirmation_state),'connectivity_state':str(self.connectivity.value),'event_types':[x['event'] for x in ev],'events':[{'event_id':x['event_id'],'event':x['event'],'at':x['at']} for x in ev],'features_81':base,'management_features_27':{k:(None if pd.isna(v) else v) for k,v in mf.items()}}
        stream.write(json.dumps(record,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
        counts['events']+=1
        return out

g.ExchangeSimulator=CapturingSimulator
print('ENUMERATION_START',flush=True)
g.run()
stream.flush(); stream.close()
import pyarrow.json as paj, pyarrow.parquet as pq
frame=paj.read_json(event_path).to_pandas()
frame.to_parquet(ROOT/'management_population_events_v3.parquet',index=False)
sha=lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
manifest={'stage':'STAGE04F_MANAGEMENT_POPULATION_ENUMERATION_V3','status':'ENUMERATION_COMPLETE','parent_states':int(len(prepared)),'management_population_count':int(len(frame)),'unique_decision_timestamps':int(frame.decision_at.nunique()),'unique_parent_trajectories':int(frame.candidate_id.nunique()),'unique_parent_states':int(frame.parent_state_id.nunique()),'counts':counts,'elapsed_seconds':time.monotonic()-started,'source_entry_manifest_sha256':sha(SOURCE/'full_entry_dataset_manifest_v3.json'),'dataset_specification_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/dataset_specification_v3.json'),'management_action_schema_sha256':sha(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/management_action_schema_v3.json'),'source_market_sha256':sha(g.MARKET),'source_funding_sha256':sha(g.FUNDING),'liquidity_cache_sha256':sha(g.LIQUIDITY_CACHE),'events_sha256':sha(ROOT/'management_population_events_v3.parquet'),'features_81_verified':bool((frame.features_81.map(len)==81).all()),'management_features_27_verified':bool((frame.management_features_27.map(len)==27).all()),'target_values_used_for_enumeration':False}
(ROOT/'management_population_manifest_v3.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print('ENUMERATION_RESULT',json.dumps(manifest,sort_keys=True),flush=True)