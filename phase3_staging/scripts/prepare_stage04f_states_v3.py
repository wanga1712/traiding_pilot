"""Enumerate 2020 flat decision states using the verified causal hourly infrastructure."""
from __future__ import annotations
import json, time, resource, hashlib, subprocess
from pathlib import Path
import numpy as np
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy import stage04b_full_dataset as base
from run_stage04f_pilot_v3 import attach_verified_futures_liquidity

ROOT=Path(__import__('os').environ.get('STAGE04F_ARTIFACT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3'))
PREP_ROOT=Path(__import__('os').environ.get('STAGE04F_PREPARATION_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3/_state_preparation'))
SPEC=Path('docs/research/stage04f_protected_trade_plan_dataset_v3')
LIQUIDITY=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet')
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def run():
    start=time.monotonic()
    original_loader=base.load_2020_minutes
    base.load_2020_minutes=lambda path: attach_verified_futures_liquidity(original_loader(path))
    base.ART=PREP_ROOT; base.ART.mkdir(parents=True,exist_ok=True)
    if (base.ART/'states_v2.parquet').exists() and (base.ART/'_state_model_features_v2.parquet').exists():
        states=pd.read_parquet(base.ART/'states_v2.parquet'); features=pd.read_parquet(base.ART/'_state_model_features_v2.parquet')
    else:
        _,_,states,_,features,_,_,_,_=base.prep_states()
    registry=json.loads((SPEC/'feature_registry_v3.json').read_text())
    cols=registry['market_features']+registry['portfolio_features']
    missing=set(cols)-set(features.columns)
    if missing: raise AssertionError(f'feature registry mismatch: {sorted(missing)}')
    flat=states[states.category.eq('FLAT')].copy()
    joined=flat[['state_id']].merge(features,on='state_id',how='left',validate='one_to_one')
    ok=np.isfinite(joined[cols].to_numpy(dtype=float)).all(axis=1)
    ok &= joined.market_join_status.eq('MATCHED').to_numpy()
    ids=set(joined.loc[ok,'state_id'])
    selected=flat[flat.state_id.isin(ids)].sort_values(['decision_at','state_id']).copy()
    selected['decision_group_id']=selected.state_id
    feature_rows=joined[joined.state_id.isin(ids)].sort_values(['decision_at','state_id']).copy()
    feature_rows['decision_group_id']=feature_rows.state_id
    if len(selected)!=len(feature_rows) or selected.state_id.duplicated().any(): raise AssertionError('state-feature integrity')
    # Repair legacy snapshots where the returned context was corrected after snapshot serialization.
    for ix,row in selected.iterrows():
        context=json.loads(row.serialized_execution_context)
        context.setdefault('execution_config',{})['spot_fraction']=float(row.allocation_spot_fraction)
        selected.at[ix,'serialized_execution_context']=json.dumps(context,sort_keys=True,default=str)
    states_path=ROOT/'entry_states_v3.parquet'; features_path=ROOT/'entry_features_v3.parquet'
    states_tmp=states_path.with_suffix('.partial.parquet'); features_tmp=features_path.with_suffix('.partial.parquet')
    selected.to_parquet(states_tmp,index=False); feature_rows.to_parquet(features_tmp,index=False)
    states_tmp.replace(states_path); features_tmp.replace(features_path)
    from crypto_trading_bot.research_v2.gpu_ai_policy.single_historical_proof import MARKET,FUNDING
    sim=Path('phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py')
    spec_path=SPEC/'dataset_specification_v3.json'; registry_path=SPEC/'feature_registry_v3.json'
    hashes={'market_source_sha256':sha(MARKET),'funding_source_sha256':sha(FUNDING),'liquidity_cache_sha256':sha(LIQUIDITY),'feature_registry_sha256':sha(registry_path),'dataset_specification_sha256':sha(spec_path),'simulator_source_sha256':sha(sim),'generator_source_sha256':sha(Path('phase3_staging/scripts/run_stage04f_pilot_v3.py')),'state_preparation_source_sha256':sha(Path(__file__)),'entry_states_sha256':sha(states_path),'entry_features_sha256':sha(features_path)}
    hashes['initial_snapshot_hashes']={str(r.state_id):hashlib.sha256((str(r.serialized_account_state)+'|'+str(r.serialized_execution_context)).encode()).hexdigest() for r in selected.itertuples()}
    manifest={'schema':'stage04f_prepared_state_manifest_v1','compatibility':hashes,'state_count':len(selected),'feature_count':len(cols),'atomic_publication':True}
    tmp=ROOT/'prepared_state_manifest_v3.partial.json'; tmp.write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n'); tmp.replace(ROOT/'prepared_state_manifest_v3.json')
    report={'all_hourly_states':len(states),'flat_states':len(flat),'eligible_flat_states':len(selected),'excluded_flat_missing_features_or_market_join':int(len(flat)-len(selected)),'category_counts':states.category.value_counts().to_dict(),'eligible_split_counts':selected.split.value_counts().to_dict(),'eligible_allocation_counts':selected.allocation_spot_fraction.value_counts().to_dict(),'elapsed_seconds':time.monotonic()-start,'peak_self_rss_gib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024/1024}
    (ROOT/'state_enumeration_v3.json').write_text(json.dumps(report,indent=2,sort_keys=True,default=str)+'\n')
    print('STATE_ENUMERATION_COMPLETE',report,flush=True)
if __name__=='__main__': run()
