#!/usr/bin/env python3
"""Frozen Stage04F Entry and Management CatBoost value training, resumable via CatBoost snapshots."""
from __future__ import annotations
import gc, hashlib, json, os, sys, time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import catboost
from catboost import CatBoostRegressor, Pool

PROJECT = Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
DATA = Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
RUN = Path('/var/lib/trading-pilot-model-training')
ART = RUN / 'artifacts'
SPEC_DIR = PROJECT / 'docs/research/stage04f_protected_trade_plan_dataset_v3'
ENTRY_DIR = DATA / 'stage04f_full_entry_corrected_v1'
MGMT_DIR = DATA / 'stage04f_management_autonomous_full_v1'
PARAMS = {
    'task_type': 'GPU', 'devices': '0', 'iterations': 800, 'depth': 6,
    'learning_rate': 0.03, 'l2_leaf_reg': 5, 'loss_function': 'RMSE',
    'random_seed': 20261208, 'verbose': 100, 'thread_count': 2,
    'save_snapshot': True, 'snapshot_interval': 60,
}
EXPECTED = {
    'entry_manifest_sha256': '9cbd48925e5725eaeefc95e2d5876dd8c042c5c509658e9f2281de188f61a222',
    'entry_outcomes_sha256': 'b328f52ffbf566d6818cfe64210c8a9c4f834655ab1ea35674dc0a2e8c4883d3',
    'management_outcomes_sha256': 'ba63ac14f3c1deb31774e57c4f590c3b8f2d0c93b5dc572de28ec62798842c77',
    'dataset_specification_sha256': 'b76994086b5c44988e98c2ef2f3de7718b0856f1c2b201c414f873df35b8ad9d',
    'management_action_schema_sha256': '30c53482486966f67599e86b4849ba69136fa95fc6bdcd6f64f06faada06a1de',
    'combined_manifest_sha256': '51fd3be943ef79daa59f2923f9faf9b22bed262c63bc5068262eb900ab567b8b',
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str) + '\n')
    os.replace(tmp, path)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_stop() -> None:
    if (RUN / 'MANUAL_STOP').exists():
        raise KeyboardInterrupt('manual STOP marker present')
    if (RUN / 'BLOCKED').exists():
        raise RuntimeError('training is BLOCKED; refusing automatic resume')


def input_manifest() -> dict:
    files = {
        'entry_manifest': ENTRY_DIR / 'full_entry_dataset_manifest_v3.json',
        'entry_outcomes': ENTRY_DIR / 'trade_plan_entry_outcomes_v3.parquet',
        'management_outcomes': MGMT_DIR / 'outcomes/management_outcomes_v3.parquet',
        'combined_manifest': MGMT_DIR / 'outcomes/combined_v3_dataset_manifest_v1.json',
        'dataset_specification': SPEC_DIR / 'dataset_specification_v3.json',
        'management_action_schema': SPEC_DIR / 'management_action_schema_v3.json',
    }
    actual = {name: sha256(path) for name, path in files.items()}
    for key, expected in EXPECTED.items():
        name = key.removesuffix('_sha256')
        if actual[name] != expected:
            raise RuntimeError(f'accepted input SHA mismatch: {name}: {actual[name]} != {expected}')
    entry_manifest = json.loads(files['entry_manifest'].read_text())
    combined = json.loads(files['combined_manifest'].read_text())
    if entry_manifest.get('row_counts', {}).get('outcomes') != 17328:
        raise RuntimeError('Entry accepted manifest outcome count mismatch')
    if combined.get('entry_outcomes') != 17328 or combined.get('management_outcomes') != 2439324:
        raise RuntimeError('Combined V3 row counts mismatch')
    if not combined.get('frozen_contracts_unchanged') or combined.get('training_started') is not False:
        raise RuntimeError('Combined V3 manifest does not match frozen pre-training state')
    if entry_manifest.get('dataset_artifacts', {}).get('trade_plan_entry_outcomes_v3.parquet') != EXPECTED['entry_outcomes_sha256']:
        raise RuntimeError('Entry manifest inner outcomes SHA mismatch')
    return {'files': {name: {'path': str(path), 'sha256': actual[name], 'bytes': path.stat().st_size} for name, path in files.items()},
            'row_counts': {'entry_outcomes': 17328, 'management_outcomes': 2439324},
            'reference_commit': '138b99395b237597a4bb8e40afb55539eee80297'}


def load_contract() -> tuple[list[str], list[str], list[str]]:
    reg = json.loads((SPEC_DIR / 'feature_registry_v3.json').read_text())
    market = reg['market_features']
    portfolio = reg['portfolio_features']
    management = reg['management_features']
    if len(market) + len(portfolio) != 81 or len(management) != 27:
        raise RuntimeError('frozen feature registry count mismatch')
    for name in market + portfolio + management:
        low = name.lower()
        if low in {'state_id','candidate_id','decision_group_id','management_state_id','parent_state_id','terminal_equity','execution_status','action_value_bps','liquidated','horizon_hours','split','decision_at'} or low == 'target' or low.endswith('_target') or any(token in low for token in ('outcome','future_')):
            raise RuntimeError(f'prohibited feature in frozen registry: {name}')
    return market, portfolio, management


def assert_split(df: pd.DataFrame, group: str, time_col: str) -> None:
    if df[group].isna().any() or df['split'].isna().any():
        raise RuntimeError(f'missing group/split in {group}')
    if (df.groupby(group, sort=False)['split'].nunique() > 1).any():
        raise RuntimeError(f'state group crosses split: {group}')
    ts = pd.to_datetime(df[time_col], utc=True)
    tr = df['split'].eq('TRAIN')
    va = df['split'].eq('DEVELOPMENT_VALIDATION')
    if not (tr | va).all():
        raise RuntimeError('unexpected split label; no non-2020/OOS data permitted')
    boundary = pd.Timestamp('2020-07-01', tz='UTC')
    end = pd.Timestamp('2021-01-01', tz='UTC')
    if not (ts[tr] < boundary).all() or not ((ts[va] >= boundary) & (ts[va] < end)).all():
        raise RuntimeError('decision timestamps violate frozen split boundaries')
    # The accepted split contract carries a 168h purge; require the observed
    # group-level gap to satisfy it, and keep the explicit 24h embargo.
    if ts[va].min() - ts[tr].max() < pd.Timedelta(hours=168):
        raise RuntimeError('TRAIN/validation boundary violates 168h purge/24h embargo')
    if (ts >= end).any():
        raise RuntimeError('2021/OOS row detected')


def load_entry() -> tuple[pd.DataFrame, list[str], list[str]]:
    market, portfolio, _ = load_contract()
    features = market + portfolio
    state = pq.read_table(ENTRY_DIR / 'entry_features_v3.parquet', columns=['decision_group_id'] + features).to_pandas()
    candidate_cols = ['decision_group_id', 'candidate_id', 'direction', 'stop_distance_atr', 'take_profit_r', 'planned_risk_budget', 'requested_quantity', 'split', 'decision_at']
    candidates = pq.read_table(ENTRY_DIR / 'trade_plan_entry_candidates_v3.parquet', columns=candidate_cols).to_pandas()
    outcomes = pq.read_table(ENTRY_DIR / 'trade_plan_entry_outcomes_v3.parquet', columns=['candidate_id', 'horizon_hours', 'action_value_bps', 'execution_status', 'liquidation']).to_pandas()
    outcomes = outcomes[outcomes.horizon_hours.eq(24)].copy()
    df = outcomes.merge(candidates, on='candidate_id', validate='one_to_one').merge(state, on='decision_group_id', validate='many_to_one')
    assert_split(df, 'decision_group_id', 'decision_at')
    if df['action_value_bps'].isna().any() or not np.isfinite(df['action_value_bps']).all():
        raise RuntimeError('Entry target contains null/non-finite values')
    action_features = ['direction', 'stop_distance_atr', 'take_profit_r', 'planned_risk_budget', 'requested_quantity']
    input_features = features + action_features
    if not set(features).issubset(df.columns): raise RuntimeError('Entry feature contract join incomplete')
    if set(input_features) & {'candidate_id','decision_group_id','split','decision_at','execution_status','liquidation','action_value_bps','horizon_hours'}:
        raise RuntimeError('Entry identifier/target leakage')
    df = df.sort_values(['decision_group_id', 'candidate_id'], kind='stable').reset_index(drop=True)
    return df, input_features, ['direction']


def load_management() -> tuple[pd.DataFrame, list[str], list[str]]:
    market, portfolio, management = load_contract()
    event_path = MGMT_DIR / 'population/management_population_events_v3.parquet'
    event_table = pq.read_table(event_path, columns=['management_state_id','features_81_json','management_features_27_json'])
    records = []
    for row in event_table.to_pylist():
        base = json.loads(row.pop('features_81_json'))
        extra = json.loads(row.pop('management_features_27_json'))
        if set(base) != set(market + portfolio): raise RuntimeError('Management 81-feature registry drift')
        if set(extra) != set(management): raise RuntimeError('Management 27-feature registry drift')
        records.append({'management_state_id':row['management_state_id'], **base, **extra})
    feature_df = pd.DataFrame.from_records(records)
    outcomes = pq.read_table(MGMT_DIR / 'outcomes/management_outcomes_v3.parquet', columns=['management_state_id','parent_state_id','candidate_id','decision_at','split','action','action_feasible','execution_status','horizon_hours','action_value_bps','liquidated'], filters=[('horizon_hours', '=', 24), ('action_feasible', '=', True)]).to_pandas()
    df = outcomes.merge(feature_df, on='management_state_id', validate='many_to_one')
    assert_split(df, 'management_state_id', 'decision_at')
    if df['action_value_bps'].isna().any() or not np.isfinite(df['action_value_bps']).all():
        raise RuntimeError('Management target contains null/non-finite values')
    input_features = market + portfolio + management + ['action']
    forbidden = {'management_state_id','parent_state_id','candidate_id','decision_at','split','action_feasible','execution_status','horizon_hours','action_value_bps','liquidated'}
    if set(input_features) & forbidden: raise RuntimeError('Management identifier/target leakage')
    df = df.sort_values(['management_state_id', 'action'], kind='stable').reset_index(drop=True)
    return df, input_features, ['action','protection_status','connectivity_status']


def state_weights(df: pd.DataFrame, group: str) -> np.ndarray:
    counts = df.groupby(group, sort=False)[group].transform('size').to_numpy(dtype=np.float64)
    w = 1.0 / counts
    return (w / w.mean()).astype(np.float32)


def state_mean(df: pd.DataFrame, group: str, col: str) -> float:
    return float(df.groupby(group, sort=False)[col].mean().mean())


def ranking_accuracy(df: pd.DataFrame, group: str, pred: np.ndarray, target: np.ndarray) -> float | None:
    work = pd.DataFrame({'g':df[group].to_numpy(), 'p':pred, 'y':target})
    scores=[]
    for _, g in work.groupby('g', sort=False):
        p=g.p.to_numpy(); y=g.y.to_numpy()
        if len(y) < 2: continue
        i,j=np.triu_indices(len(y),1)
        dy=np.sign(y[i]-y[j]); use=dy!=0
        if use.any(): scores.append(float(np.mean(np.sign(p[i[use]]-p[j[use]]) == dy[use])))
    return float(np.mean(scores)) if scores else None


def select_top(df: pd.DataFrame, group: str, score: np.ndarray) -> pd.DataFrame:
    w=df[[group]].copy(); w['_score']=score; w['_row']=np.arange(len(w))
    idx=w.sort_values(['_score','_row'],ascending=[False,True],kind='stable').drop_duplicates(group,keep='first')['_row'].to_numpy()
    return df.iloc[idx].copy()


def row_metrics(df: pd.DataFrame, group: str, pred: np.ndarray, target: np.ndarray) -> dict:
    err=pred-target
    top=select_top(df,group,pred)
    oracle=df.groupby(group,sort=False)['action_value_bps'].max()
    chosen=top.set_index(group)['action_value_bps']
    regret=oracle.reindex(chosen.index)-chosen
    statuses=top.execution_status.value_counts(dropna=False).to_dict() if 'execution_status' in top else {}
    return {
      'rows':int(len(df)), 'states':int(df[group].nunique()),
      'mae_bps':float(np.mean(np.abs(err))), 'rmse_bps':float(np.sqrt(np.mean(err*err))),
      'same_state_ranking_accuracy':ranking_accuracy(df,group,pred,target),
      'top_action_realized_utility_bps_state_mean':float(top.groupby(group)['action_value_bps'].first().mean()),
      'oracle_regret_bps_state_mean':float(regret.mean()),
      'feasible_action_coverage':float(top[group].nunique()/df[group].nunique()),
      'selected_liquidation_rate':float(top['liquidation' if 'liquidation' in top else 'liquidated'].astype(bool).mean()),
      'selected_execution_status_counts':{str(k):int(v) for k,v in statuses.items()},
      'selected_rejection_rate':float(top.execution_status.astype(str).str.contains('REJECT',case=False).mean()) if 'execution_status' in top else None,
      'selected_partial_rate':float(top.execution_status.astype(str).str.contains('PARTIAL',case=False).mean()) if 'execution_status' in top else None,
    }


def train_one(name: str, df: pd.DataFrame, group: str, features: list[str], categorical: list[str], key: str) -> tuple[dict, np.ndarray]:
    check_stop()
    model_file=ART/f'{name.lower()}_catboost_v1.cbm'
    snapshot=ART/f'{name.lower()}_catboost_v1.cbsnapshot'
    identity_file=ART/f'{name.lower()}_resume_identity.json'
    manifest_file=ART/f'{name.lower()}_model_manifest_v1.json'
    train=df[df.split.eq('TRAIN')].copy(); val=df[df.split.eq('DEVELOPMENT_VALIDATION')].copy()
    if train[group].nunique()==0 or val[group].nunique()==0: raise RuntimeError(f'{name} split empty')
    features_hash=hashlib.sha256(json.dumps({'features':features,'categorical':categorical},separators=(',',':')).encode()).hexdigest()
    identity={'dataset_sha256':INPUT_MANIFEST,'model':name,'parameters':PARAMS,'catboost_version':catboost.__version__,'feature_order_sha256':features_hash,'train_states':int(train[group].nunique()),'validation_states':int(val[group].nunique())}
    if identity_file.exists():
        old=json.loads(identity_file.read_text())
        if old!=identity: raise RuntimeError(f'{name} resume identity mismatch; snapshot cannot be resumed')
    else:
        if snapshot.exists(): raise RuntimeError(f'{name} orphan snapshot has no identity manifest')
        write_json(identity_file,identity)
    if manifest_file.exists() and model_file.exists():
        old=json.loads(manifest_file.read_text())
        if old.get('status')=='COMPLETE' and old.get('model_sha256')==sha256(model_file):
            print(f'{name} already complete; reusing verified model',flush=True)
            pred=CatBoostRegressor(); pred.load_model(str(model_file)); Xval=val[features].copy()
            for col in categorical: Xval[col]=Xval[col].astype('string').fillna('__MISSING__').astype(str)
            p=pred.predict(Pool(Xval,cat_features=categorical,feature_names=features))
            return old,p
        raise RuntimeError(f'{name} completion manifest/model inconsistent')
    Xtr=train[features].copy(); Xva=val[features].copy(); ytr=train.action_value_bps.to_numpy(np.float32); yva=val.action_value_bps.to_numpy(np.float64)
    # Stable categorical serialization; no learned preprocessing or future data.
    for col in categorical:
        Xtr[col]=Xtr[col].astype('string').fillna('__MISSING__').astype(str)
        Xva[col]=Xva[col].astype('string').fillna('__MISSING__').astype(str)
    weights=state_weights(train,group)
    train_pool=Pool(Xtr,label=ytr,weight=weights,cat_features=categorical,feature_names=features)
    val_pool=Pool(Xva,cat_features=categorical,feature_names=features)
    start=time.monotonic()
    status={'status':'TRAINING','started_at':utc_now(),'identity':identity,'model_file':str(model_file),'snapshot_file':str(snapshot)}
    write_json(ART/f'{name.lower()}_training_status.json',status)
    try:
        model=CatBoostRegressor(**PARAMS, snapshot_file=str(snapshot), allow_writing_files=True)
        model.fit(train_pool)
    except KeyboardInterrupt:
        status.update({'status':'PAUSED','paused_at':utc_now(),'elapsed_seconds':time.monotonic()-start,'snapshot_exists':snapshot.exists(),'snapshot_bytes':snapshot.stat().st_size if snapshot.exists() else 0})
        write_json(ART/f'{name.lower()}_training_status.json',status)
        raise
    elapsed=time.monotonic()-start
    model.save_model(str(model_file),format='cbm')
    model_sha=sha256(model_file)
    pred=model.predict(val_pool)
    result={'status':'COMPLETE','model':name,'completed_at':utc_now(),'training_seconds':elapsed,'model_file':str(model_file),'model_sha256':model_sha,'snapshot_file':str(snapshot),'snapshot_sha256':sha256(snapshot) if snapshot.exists() else None,'snapshot_bytes':snapshot.stat().st_size if snapshot.exists() else 0,'parameters':PARAMS,'catboost_version':catboost.__version__,'feature_order':features,'categorical_features':categorical,'feature_order_sha256':features_hash,'train_states':int(train[group].nunique()),'validation_states':int(val[group].nunique()),'train_rows':int(len(train)),'validation_rows':int(len(val)),'train_state_balanced_weight_sum':float(weights.sum()),'model_metrics':row_metrics(val,group,pred,yva)}
    write_json(manifest_file,result)
    write_json(ART/f'{name.lower()}_training_status.json',{'status':'COMPLETE','completed_at':result['completed_at'],'training_seconds':elapsed,'model_sha256':model_sha,'manifest_file':str(manifest_file)})
    return result,pred


def evaluate_horizons(name: str, predictions: pd.DataFrame, all_outcomes: pd.DataFrame, group: str, action_key: str) -> dict:
    result={}
    for h in (72,168):
        d=all_outcomes[all_outcomes.horizon_hours.eq(h)].copy()
        d=d[d.action_feasible] if 'action_feasible' in d else d
        chosen=predictions[[group,action_key]].drop_duplicates(group)
        x=d.merge(chosen,on=[group,action_key],how='inner',validate='one_to_one')
        result[str(h)]={'selected_states':int(x[group].nunique()),'selected_utility_bps':float(x.action_value_bps.mean()),'selected_liquidation_rate':float(x['liquidated' if 'liquidated' in x else 'liquidation'].astype(bool).mean()),'selected_execution_status_counts':{str(k):int(v) for k,v in x.execution_status.value_counts().to_dict().items()}}
    return result


def check_preflight(entry, mgmt, entry_features, mgmt_features):
    if len(entry) != 5776 or entry.decision_group_id.nunique() != 304:
        raise RuntimeError(f'Entry 24h population mismatch: {len(entry)} rows/{entry.decision_group_id.nunique()} states')
    if len(mgmt) != 739820 or mgmt.management_state_id.nunique() != 135518:
        raise RuntimeError(f'Management feasible 24h population mismatch: {len(mgmt)} rows/{mgmt.management_state_id.nunique()} states')
    for label, df, features, group in [('Entry', entry, entry_features, 'decision_group_id'), ('Management', mgmt, mgmt_features, 'management_state_id')]:
        if df[features].isna().all(axis=1).any(): raise RuntimeError(f'{label} has all-null feature rows')
        if set(df.split.unique()) != {'TRAIN','DEVELOPMENT_VALIDATION'}: raise RuntimeError(f'{label} split labels mismatch')
        if (df.groupby(group).split.nunique() > 1).any(): raise RuntimeError(f'{label} state crosses split')
        print(f'{label} preflight PASS: rows={len(df)} states={df[group].nunique()} train_states={df[df.split.eq("TRAIN")][group].nunique()} validation_states={df[df.split.eq("DEVELOPMENT_VALIDATION")][group].nunique()} features={len(features)}', flush=True)
    print(f'CatBoost={catboost.__version__}; parameters={json.dumps(PARAMS,sort_keys=True)}; input SHA-256 accepted; GPU-only; snapshot resume identity enabled',flush=True)


def diagnostic_horizons(outcomes_path, candidates_path, primary, group, action_key, prediction, liquidation_col):
    validation=primary[primary.split.eq('DEVELOPMENT_VALIDATION')].copy()
    chosen=select_top(validation, group, prediction)[[group, action_key]]
    if candidates_path is not None:
        candidates=pq.read_table(candidates_path,columns=['candidate_id','decision_group_id']).to_pandas()
        selected_ids=chosen[action_key].drop_duplicates().tolist()
        candidates=candidates[candidates.candidate_id.isin(selected_ids)]
        chosen=chosen.merge(candidates,on=[group,action_key] if action_key in chosen.columns else [group],how='left')
    cols=list(dict.fromkeys([action_key,'horizon_hours','action_value_bps','execution_status',liquidation_col]))
    if candidates_path is None: cols=[group]+cols
    else: cols=['candidate_id']+cols
    cols=list(dict.fromkeys(cols))
    outcomes=pq.read_table(outcomes_path,columns=cols,filters=[('horizon_hours','in',[72,168])]).to_pandas()
    if candidates_path is not None:
        outcomes=outcomes.merge(candidates[['candidate_id','decision_group_id']].drop_duplicates('candidate_id'),on='candidate_id',how='left',validate='many_to_one')
    result={}
    for h in (72,168):
        d=outcomes[outcomes.horizon_hours.eq(h)]
        if candidates_path is None:
            x=d.merge(chosen,on=[group,action_key],how='inner',validate='one_to_one')
        else:
            x=d.merge(chosen[[group,'candidate_id']],on=[group,'candidate_id'],how='inner',validate='one_to_one')
        result[str(h)]={'selected_states':int(x[group].nunique()),'selected_utility_bps':float(x.action_value_bps.mean()),'selected_liquidation_rate':float(x[liquidation_col].astype(bool).mean()),'selected_execution_status_counts':{str(k):int(v) for k,v in x.execution_status.value_counts().to_dict().items()}}
    return result


def main() -> int:
    global INPUT_MANIFEST
    RUN.mkdir(parents=True,exist_ok=True); ART.mkdir(parents=True,exist_ok=True)
    check_stop()
    if catboost.__version__!='1.2.10': raise RuntimeError(f'CatBoost version mismatch: {catboost.__version__}')
    os.environ.setdefault('OMP_NUM_THREADS','1'); os.environ.setdefault('OPENBLAS_NUM_THREADS','1'); os.environ.setdefault('MKL_NUM_THREADS','1')
    INPUT_MANIFEST=input_manifest()
    write_json(ART/'input_manifest_v1.json',INPUT_MANIFEST)
    market,portfolio,management=load_contract()
    entry,entry_features,entry_cat=load_entry()
    mgmt,mgmt_features,mgmt_cat=load_management()
    print(f'Loaded frozen datasets: entry24={len(entry)} / {entry.decision_group_id.nunique()} states; management24_feasible={len(mgmt)} / {mgmt.management_state_id.nunique()} states',flush=True)
    if '--preflight' in sys.argv:
        check_preflight(entry, mgmt, entry_features, mgmt_features)
        return 0
    entry_result,entry_pred=train_one('Entry',entry,'decision_group_id',entry_features,entry_cat, 'candidate_id')
    entry_result['baseline_metrics']=baseline_metrics(entry,'decision_group_id','candidate_id',entry_features,entry_pred,entry_cat)
    entry_result['diagnostic_horizons']=diagnostic_horizons(ENTRY_DIR / 'trade_plan_entry_outcomes_v3.parquet', ENTRY_DIR / 'trade_plan_entry_candidates_v3.parquet', entry, 'decision_group_id', 'candidate_id', entry_pred, 'liquidation')
    write_json(ART/'entry_metrics_v1.json',entry_result)
    write_json(ART/'entry_model_manifest_v1.json',entry_result)
    del entry_result,entry_pred; gc.collect()
    check_stop()
    mgmt_result,mgmt_pred=train_one('Management',mgmt,'management_state_id',mgmt_features,mgmt_cat,'action')
    mgmt_result['baseline_metrics']=baseline_metrics(mgmt,'management_state_id','action',mgmt_features,mgmt_pred,mgmt_cat)
    mgmt_result['diagnostic_horizons']=diagnostic_horizons(MGMT_DIR / 'outcomes/management_outcomes_v3.parquet', None, mgmt, 'management_state_id', 'action', mgmt_pred, 'liquidated')
    write_json(ART/'management_metrics_v1.json',mgmt_result)
    write_json(ART/'management_model_manifest_v1.json',mgmt_result)
    del mgmt_result,mgmt_pred; gc.collect()
    write_json(ART/'training_run_status.json',{'status':'TRAINING_COMPLETE','completed_at':utc_now(),'input_manifest':str(ART/'input_manifest_v1.json'),'entry_model_manifest':str(ART/'entry_model_manifest_v1.json'),'management_model_manifest':str(ART/'management_model_manifest_v1.json'),'note':'Gate report follows separate baseline audit; no policy simulation.'})
    return 0


def baseline_metrics(df,group,action_key,features,pred,categorical):
    val=df[df.split.eq('DEVELOPMENT_VALIDATION')].copy()
    train=df[df.split.eq('TRAIN')].copy()
    val_pred=pred
    if len(val_pred) != len(val): raise RuntimeError('validation prediction length mismatch')
    # Balanced action means are learned only from TRAIN and each state has unit total weight.
    train['_w']=state_weights(train,group)
    means=train.groupby(action_key,sort=False).apply(lambda g:float(np.average(g.action_value_bps,weights=g._w)),include_groups=False).to_dict()
    action_pred=val[action_key].map(means).fillna(0.0).to_numpy(np.float64)
    y=val.action_value_bps.to_numpy(np.float64)
    model_metrics=row_metrics(val,group,val_pred,y)
    action_mean_metrics=row_metrics(val,group,action_pred,y)
    zero_metrics=row_metrics(val,group,np.zeros(len(val),dtype=np.float64),y)
    return {'model':model_metrics,'TRAIN_action_mean':action_mean_metrics,'deterministic_WAIT_or_HOLD':zero_metrics,'deterministic_baseline_utility_bps':0.0,'action_means_train_only':{str(k):float(v) for k,v in means.items()},'existing_V1':'NOT_COMPARABLE: existing V1 predictors use different feature and action schemas; no valid same-state action-value mapping is defined'}


if __name__=='__main__':
    try: sys.exit(main())
    except KeyboardInterrupt:
        print('Training paused/interrupted; snapshot preserved for authorized resume.',file=sys.stderr,flush=True)
        sys.exit(75)
    except Exception as exc:
        try:
            RUN.mkdir(parents=True,exist_ok=True)
            (RUN/'BLOCKED').write_text(f'{utc_now()} {type(exc).__name__}: {exc}\n')
            write_json(RUN/'failure.json',{'status':'BLOCKED','at':utc_now(),'type':type(exc).__name__,'message':str(exc)})
        except Exception: pass
        raise
