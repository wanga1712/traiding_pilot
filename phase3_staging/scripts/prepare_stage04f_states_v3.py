"""Enumerate 2020 flat decision states using the verified causal hourly infrastructure."""
from __future__ import annotations
import json, time, resource
from pathlib import Path
import numpy as np
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy import stage04b_full_dataset as base
from run_stage04f_pilot_v3 import attach_verified_futures_liquidity

ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3')
SPEC=Path('docs/research/stage04f_protected_trade_plan_dataset_v3')

def run():
    start=time.monotonic()
    original_loader=base.load_2020_minutes
    base.load_2020_minutes=lambda path: attach_verified_futures_liquidity(original_loader(path))
    base.ART=ROOT/'_state_preparation'; base.ART.mkdir(parents=True,exist_ok=True)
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
    selected.to_parquet(ROOT/'entry_states_v3.parquet',index=False)
    feature_rows.to_parquet(ROOT/'entry_features_v3.parquet',index=False)
    report={'all_hourly_states':len(states),'flat_states':len(flat),'eligible_flat_states':len(selected),'excluded_flat_missing_features_or_market_join':int(len(flat)-len(selected)),'category_counts':states.category.value_counts().to_dict(),'eligible_split_counts':selected.split.value_counts().to_dict(),'eligible_allocation_counts':selected.allocation_spot_fraction.value_counts().to_dict(),'elapsed_seconds':time.monotonic()-start,'peak_self_rss_gib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024/1024}
    (ROOT/'state_enumeration_v3.json').write_text(json.dumps(report,indent=2,sort_keys=True,default=str)+'\n')
    print('STATE_ENUMERATION_COMPLETE',report,flush=True)
if __name__=='__main__': run()
