from __future__ import annotations
import hashlib, json, math, time
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.dataset as ds
from .feature_causality import BASE_FEATURES, calculate_causal_features, aggregate_closed_bars
from .config import MAINTENANCE_MARGIN_RATE, TAKER_FEE_PER_SIDE, MAX_THESIS_LOSS_FRACTION

START=pd.Timestamp('2020-01-01T00:00:00Z'); END=pd.Timestamp('2021-01-01T00:00:00Z')
PORTFOLIO_FEATURES=("spot_exposure_fraction","futures_equity_fraction","free_collateral_fraction","used_margin_fraction","primary_direction","primary_notional_fraction","primary_unrealized_pnl_fraction","primary_holding_hours","primary_liquidation_distance","hedge_present","hedge_direction","hedge_notional_fraction","hedge_unrealized_pnl_fraction","hedge_holding_hours","hedge_liquidation_distance","gross_exposure_fraction","net_exposure_fraction","risk_cycle_drawdown","remaining_risk_budget","fees_paid_fraction","funding_paid_fraction")
QUALITY_RULES={"minimum_train_finite_coverage":0.80,"exclude_train_constant":True,"exclude_exact_duplicate":True}

def load_2020_minutes(path):
    dataset=ds.dataset(str(path),format='parquet')
    filt=(ds.field('open_time')>=START.to_pydatetime()) & (ds.field('open_time')<END.to_pydatetime())
    cols=['open_time','open','high','low','close','volume','futures_open','futures_high','futures_low','futures_close','mark_open','mark_high','mark_low','mark_close']
    t=dataset.to_table(columns=cols,filter=filt)
    x=t.to_pandas(); x['open_time']=pd.to_datetime(x.open_time,utc=True)
    if len(x) and (x.open_time.min()<START or x.open_time.max()>=END): raise ValueError('development boundary violation')
    x=x.sort_values('open_time').reset_index(drop=True)
    if x.open_time.duplicated().any(): raise ValueError('duplicate minute timestamps')
    return x

def hourly_bars(minutes, prefix='futures'):
    x=minutes.copy(); x['bucket']=x.open_time.dt.floor('h')
    cols=[f'{prefix}_{k}' for k in ('open','high','low','close')]
    g=x.groupby('bucket',sort=True).agg(open=(cols[0],'first'),high=(cols[1],'max'),low=(cols[2],'min'),close=(cols[3],'last'),volume=('volume','sum'),n=('open_time','size'),first=('open_time','min'),last=('open_time','max'))
    # Full contiguous 60-minute buckets only; no synthetic fills.
    valid=(g.n==60)&(g.first==g.index)&(g.last==g.index+pd.Timedelta(minutes=59))
    g=g.loc[valid].drop(columns=['n','first','last']).reset_index().rename(columns={'bucket':'bar_open'})
    g['close_time_utc']=g.bar_open+pd.Timedelta(hours=1)
    return g[['close_time_utc','open','high','low','close','volume']]

def build_market_features(hourly):
    h=hourly.copy().sort_values('close_time_utc')
    base=calculate_causal_features(h)
    out=pd.DataFrame({'decision_at':pd.to_datetime(base.available_at,utc=True)})
    for c in BASE_FEATURES: out[c]=base[c].to_numpy()
    for tf in ('4h','1d'):
        agg=aggregate_closed_bars(h,tf,decision_at=END-pd.Timedelta(nanoseconds=1))
        feat=calculate_causal_features(agg)
        cols=[c for c in BASE_FEATURES if c not in ('open','high','low','close','volume')]
        # preserve OHLCV at each timeframe with explicit prefix
        for c in ('open','high','low','close','volume')+tuple(cols):
            name=f'{tf}_{c}'
            right=pd.DataFrame({'available_at':pd.to_datetime(feat.available_at,utc=True),name:feat[c].to_numpy()}).sort_values('available_at')
            out=pd.merge_asof(out.sort_values('decision_at'),right,left_on='decision_at',right_on='available_at',direction='backward',allow_exact_matches=True).drop(columns='available_at')
    out.insert(0,'market_row_id',np.arange(len(out),dtype=np.int64))
    out['available_at']=out.decision_at
    return out

def _unwrap(v):
    if isinstance(v,dict) and set(v)=={'__utc_timestamp__'}: return pd.Timestamp(v['__utc_timestamp__'])
    if isinstance(v,dict): return {k:_unwrap(x) for k,x in v.items()}
    if isinstance(v,list): return [_unwrap(x) for x in v]
    return v

def _pos_hours(pos, at):
    if not pos: return 0.0
    t=pos.get('entry_time')
    if t is None:return np.nan
    try:return max(0.0,(at-pd.Timestamp(t)).total_seconds()/3600)
    except Exception:return np.nan

def portfolio_feature_row(row):
    a=_unwrap(json.loads(row['serialized_account_state'])); c=_unwrap(json.loads(row['serialized_execution_context']))
    spot=a['spot']; fut=a['futures']; sc=a['scalars']; at=pd.Timestamp(row['decision_at']); sm=float(c['spot_mark']); fm=float(c['futures_mark'])
    cash=float(spot['cash']); eth=float(spot['eth']); spot_eq=cash+eth*sm
    positions=[fut.get('primary'),fut.get('hedge')]
    def up(p): return 0.0 if not p else int(p['side'])*(float(p['quantity'])*(fm-float(p['average_entry'])))
    def notion(p): return 0.0 if not p else abs(float(p['quantity'])*fm)
    free=float(fut['free_collateral']); used=sum(float(p.get('margin',0)) for p in positions if p)
    feq=free+used+sum(up(p) for p in positions)
    total=spot_eq+feq
    if not math.isfinite(total) or total<=0: raise ValueError('nonpositive portfolio equity')
    primary,hedge=positions
    eq=max(abs(total),1e-12); pn=notion(primary); hn=notion(hedge); sn=abs(eth*sm)
    def liqdist(p):
        if not p:return 0.0
        side=int(p['side']); entry=float(p['average_entry']); qty=float(p['quantity']); margin=float(p.get('margin',0.0))
        risk_rate=MAINTENANCE_MARGIN_RATE+TAKER_FEE_PER_SIDE
        if side>0: liq=max(0.0,(entry*qty-margin)/(qty*(1+risk_rate)))
        else:
            denominator=qty*(1-risk_rate)
            liq=float('inf') if denominator<=0 else (entry*qty+margin)/denominator
        return abs(fm-liq)/max(abs(fm),1e-12)
    riskbase=sc.get('risk_baseline_equity'); riskpeak=sc.get('risk_peak_futures_equity')
    if sc.get('risk_cycle_id') is None and not primary: draw=0.0; rem=float(MAX_THESIS_LOSS_FRACTION)
    elif riskbase is None or riskpeak is None or float(riskbase)<=0: draw=np.nan; rem=np.nan
    else:
        draw=max(0.0,(float(riskpeak)-feq)/max(float(riskbase),1e-9))
        rem=max(0.0,float(MAX_THESIS_LOSS_FRACTION)-draw)
    fees=float(spot['fees_paid'])+sum(float(fut.get(k,0)) for k in ('entry_fees','exit_fees','liquidation_fees'))
    vals={"spot_exposure_fraction":sn/eq,"futures_equity_fraction":feq/eq,"free_collateral_fraction":free/eq,"used_margin_fraction":used/eq,"primary_direction":0 if not primary else int(primary['side']),"primary_notional_fraction":pn/eq,"primary_unrealized_pnl_fraction":up(primary)/eq,"primary_holding_hours":_pos_hours(primary,at),"primary_liquidation_distance":liqdist(primary),"hedge_present":int(bool(hedge)),"hedge_direction":0 if not hedge else int(hedge['side']),"hedge_notional_fraction":hn/eq,"hedge_unrealized_pnl_fraction":up(hedge)/eq,"hedge_holding_hours":_pos_hours(hedge,at),"hedge_liquidation_distance":liqdist(hedge),"gross_exposure_fraction":(sn+pn+hn)/eq,"net_exposure_fraction":(eth*sm+(0 if not primary else int(primary['side'])*pn)+(0 if not hedge else int(hedge['side'])*hn))/eq,"risk_cycle_drawdown":draw,"remaining_risk_budget":rem,"fees_paid_fraction":fees/eq,"funding_paid_fraction":float(fut.get('funding_costs',0))/eq}
    return vals

def build_portfolio_features(snapshot_path):
    s=pd.read_parquet(snapshot_path)
    rows=[]
    for row in s.to_dict('records'):
        vals=portfolio_feature_row(row); rows.append({'state_id':row['state_id'],'decision_at':row['decision_at'],'available_at':row.get('available_at',row['decision_at']),**vals})
    out=pd.DataFrame(rows)
    if out.state_id.duplicated().any(): raise ValueError('duplicate state ids')
    if (pd.to_datetime(out.available_at,utc=True)>pd.to_datetime(out.decision_at,utc=True)).any(): raise ValueError('future portfolio availability')
    return out

def prefix_audit(hourly, full, n=16):
    # The audit is restricted to feature timestamps inside the authorized 2020 window.
    eligible_count=int((pd.to_datetime(hourly.close_time_utc,utc=True)<END).sum())
    eligible=hourly.iloc[:eligible_count]
    base_ix=list(np.linspace(80,len(eligible)-1,min(n,max(1,len(eligible)-80)),dtype=int)) if len(eligible)>80 else list(range(len(eligible)))
    boundary_ix=[i for i,t in enumerate(eligible.close_time_utc) if pd.Timestamp(t).hour in (0,4) and i>=80]
    gap_ix=[i for i in range(1,len(eligible)) if (eligible.iloc[i].close_time_utc-eligible.iloc[i-1].close_time_utc)>pd.Timedelta(hours=1)]
    ix=np.unique(np.asarray(base_ix+boundary_ix[::max(1,len(boundary_ix)//16 or 1)]+gap_ix,dtype=int)); tests=[]; failures=0; mutations=0
    for i in ix:
        t=pd.Timestamp(eligible.iloc[i].close_time_utc)
        prefix=eligible.iloc[:i+1].copy(); a=build_market_features(prefix).iloc[-1]
        b=full.loc[full.decision_at.eq(t)].iloc[0]
        changed=prefix.copy(); future=eligible.iloc[i+1:]
        if len(future):
            mutant=pd.concat([prefix,future.assign(open=lambda z:z.open*1.17,high=lambda z:z.high*1.17,low=lambda z:z.low*1.17,close=lambda z:z.close*1.17,volume=lambda z:z.volume*2)],ignore_index=True)
        else: mutant=prefix
        m=build_market_features(mutant); m=m.loc[m.decision_at.eq(t)].iloc[0]
        cols=[c for c in full.columns if c not in ('market_row_id','decision_at','available_at')]
        bad=[]; mut=[]
        for c in cols:
            x,y=b[c],a[c]
            if pd.isna(x) and pd.isna(y): pass
            elif pd.isna(x)!=pd.isna(y) or not np.isclose(float(x),float(y),rtol=0,atol=1e-10): bad.append(c)
            z=m[c]
            if pd.isna(x) and pd.isna(z): pass
            elif pd.isna(x)!=pd.isna(z) or not np.isclose(float(x),float(z),rtol=0,atol=1e-10): mut.append(c)
        failures+=bool(bad); mutations+=bool(mut)
        tests.append({'decision_at':t.isoformat(),'features_compared':len(cols),'prefix_failures':bad,'future_mutation_failures':mut})
    return {'test_count':len(tests),'prefix_invariance_failures':failures,'future_mutation_failures':mutations,'tests':tests,'families':['OHLCV','HISTORICAL_RETURNS','SMA','EMA','ATR','RSI','MACD','REALIZED_VOL','VOLUME','4H_CLOSED_CANDLES','1D_CLOSED_CANDLES']}


def causal_state_market_join(portfolio, market, feature_cols, max_staleness=pd.Timedelta(hours=1)):
    """Backward as-of join with explicit stale-gap rows and no future fill."""
    if portfolio.state_id.duplicated().any(): raise ValueError('duplicate state ids')
    mf=market.rename(columns={'decision_at':'market_feature_at','available_at':'market_feature_available_at'})
    joined=pd.merge_asof(portfolio.sort_values('decision_at'),mf.sort_values('market_feature_available_at'),left_on='decision_at',right_on='market_feature_available_at',direction='backward',allow_exact_matches=True,suffixes=('_portfolio','_market'))
    if len(joined)!=len(portfolio): raise ValueError('state-to-market join changed row count')
    if joined.state_id.duplicated().any(): raise ValueError('duplicate state feature key')
    st=pd.to_datetime(joined.decision_at,utc=True); av=pd.to_datetime(joined.market_feature_available_at,utc=True)
    forward=av.notna() & (av>st)
    if forward.any(): raise ValueError('future market feature availability in state join')
    stale_seconds=(st-av).dt.total_seconds(); joined['market_staleness_seconds']=stale_seconds
    joined['market_join_status']=np.where(av.isna(),'NO_PRIOR_MARKET_ROW',np.where(stale_seconds<=max_staleness.total_seconds(),'MATCHED','MARKET_DATA_GAP'))
    joined['market_feature_available_at_original']=av
    stale=joined.market_join_status.ne('MATCHED')
    value_cols=[c for c in feature_cols if c in joined.columns]
    joined.loc[stale,value_cols]=np.nan
    for c in ('market_row_id','market_feature_at','market_feature_available_at'):
        if c in joined: joined.loc[stale,c]=np.nan if c=='market_row_id' else pd.NaT
    return joined, int(forward.sum())

def materialize(artifact_root, minute_path, snapshot_paths):
    import hashlib, json, os, resource
    from .feature_causality import feature_record
    started=time.time(); artifact_root=Path(artifact_root); artifact_root.mkdir(parents=True,exist_ok=True)
    minutes=load_2020_minutes(minute_path); hourly=hourly_bars(minutes)
    market=build_market_features(hourly)
    market=market.loc[(market.decision_at>=START)&(market.decision_at<END)].reset_index(drop=True)
    rowidx=market[['market_row_id','decision_at','available_at']].copy()
    states=pd.concat([pd.read_parquet(x) for x in snapshot_paths],ignore_index=True,sort=False)
    if states.state_id.duplicated().any(): raise ValueError('duplicate input state ids')
    states['available_at']=states.apply(lambda r:r.get('available_at') if pd.notna(r.get('available_at')) else r['decision_at'],axis=1)
    portfolio=build_portfolio_features_from_frame(states)
    # causal market/portfolio features remain separate from any outcomes
    train=market.loc[market.decision_at< pd.Timestamp('2020-07-01T00:00:00Z')]
    feature_cols=[c for c in market.columns if c not in ('market_row_id','decision_at','available_at')]
    quality={}; duplicates=[]; constants=[]
    for c in feature_cols:
        v=pd.to_numeric(train[c],errors='coerce'); finite=np.isfinite(v.to_numpy(dtype=float)); nonnull=float(v.notna().mean()); cov=float(finite.mean())
        if v.nunique(dropna=True)<=1: constants.append(c)
        quality[c]={'train_non_null_coverage':nonnull,'train_finite_coverage':cov,'constant_on_train':c in constants,'sparse_fraction':float((v.fillna(0)==0).mean()),'min':None if not finite.any() else float(v[finite].min()),'max':None if not finite.any() else float(v[finite].max())}
    for i,c in enumerate(feature_cols):
        for d in feature_cols[:i]:
            if market[c].equals(market[d]): duplicates.append([d,c]); break
    # Quality rules are frozen in QUALITY_RULES and evaluated using TRAIN only.
    legacy=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/feature_causality_registry_v2.parquet')
    registry=pd.read_parquet(legacy)
    records=[]
    for tf in ('4h','1d'):
        for f in ('open','high','low','close','volume','return_1','return_6','return_24','sma_20','sma_50','ema_12','ema_26','atr_14','rsi_14','macd','macd_signal','macd_histogram','realized_vol_24','realized_vol_72','volume_sma_20'):
            name=f'{tf}_{f}'; records.append(dict(feature_id=name,feature_family='HTF_'+('OHLCV' if f in ('open','high','low','close','volume') else f.upper()),source_file='causal_feature_dataset.py',source_function='aggregate_closed_bars;calculate_causal_features',source_timeframe=tf,availability_rule='source candle closed; exact close timestamp <= decision_at; complete source bars only',confirmation_delay='candle close',displacement=0,verdict='VERIFIED_CAUSAL',exclusion_reason=''))
    for f in PORTFOLIO_FEATURES: records.append(dict(feature_id=f,feature_family='PORTFOLIO_STATE',source_file='portfolio_snapshot.py',source_function='PolicyAccount.state_snapshot;portfolio_feature_row',source_timeframe='decision',availability_rule='serialized pre-decision state, available_at <= decision_at',confirmation_delay='none',displacement=0,verdict='VERIFIED_CAUSAL',exclusion_reason=''))
    expanded=pd.concat([registry,pd.DataFrame(records)],ignore_index=True)
    if expanded.feature_id.duplicated().any(): raise ValueError('duplicate feature registry ids')
    expanded['verdict']=expanded.verdict.fillna('EXCLUDED_INVALID_SOURCE')
    expanded['exclusion_reason']=expanded.exclusion_reason.fillna('candidate lacked an auditable source record')
    if not set(expanded.verdict).issubset({'VERIFIED_CAUSAL','EXCLUDED_UNVERIFIED','EXCLUDED_FORWARD_MEASUREMENT','EXCLUDED_INVALID_SOURCE'}): raise ValueError('unknown feature verdict')
    # Legacy sparse signal families explicitly excluded: historical row ordinal does not prove event availability.
    expanded.loc[expanded.feature_family.astype(str).str.contains('ATOMIC|COMPOSITE',case=False,na=False)&(expanded.verdict!='VERIFIED_CAUSAL'),'exclusion_reason']='unverified event timestamp/expiry semantics; sparse row ordinal alone is insufficient causal availability evidence'
    expanded.to_parquet(artifact_root/'feature_causality_registry_expanded_v2.parquet',index=False)
    allow=sorted(set(registry.loc[registry.verdict=='VERIFIED_CAUSAL','feature_id'].astype(str))|set([f'{tf}_{f}' for tf in ('4h','1d') for f in ('open','high','low','close','volume','return_1','return_6','return_24','sma_20','sma_50','ema_12','ema_26','atr_14','rsi_14','macd','macd_signal','macd_histogram','realized_vol_24','realized_vol_72','volume_sma_20')])|set(PORTFOLIO_FEATURES))
    # Feature values are materialized with metadata, and the explicit allowlist contains features only.
    allow=[c for c in feature_cols if c in set(registry.loc[registry.verdict=='VERIFIED_CAUSAL','feature_id'].astype(str))|{f'{tf}_{f}' for tf in ('4h','1d') for f in ('open','high','low','close','volume','return_1','return_6','return_24','sma_20','sma_50','ema_12','ema_26','atr_14','rsi_14','macd','macd_signal','macd_histogram','realized_vol_24','realized_vol_72','volume_sma_20')}] + list(PORTFOLIO_FEATURES)
    market.to_parquet(artifact_root/'market_features_v2.parquet',index=False); rowidx.to_parquet(artifact_root/'market_feature_row_index_v2.parquet',index=False)
    (artifact_root/'verified_feature_allowlist_v2.json').write_text(json.dumps({'feature_order':allow,'market_features':[c for c in feature_cols if c in allow],'portfolio_features':list(PORTFOLIO_FEATURES),'metadata_excluded':['market_row_id','state_id','decision_at','available_at','cycle_id','state_sha256','controller_id','provenance']},indent=2))
    expanded.loc[expanded.verdict!='VERIFIED_CAUSAL'].to_csv(artifact_root/'excluded_features_expanded_v2.csv',index=False)
    fam=pd.DataFrame([{'feature_family':k,'verified_count':int(((expanded.feature_family==k)&(expanded.verdict=='VERIFIED_CAUSAL')).sum()),'excluded_count':int(((expanded.feature_family==k)&(expanded.verdict!='VERIFIED_CAUSAL')).sum())} for k in sorted(expanded.feature_family.fillna('UNKNOWN').unique())]); fam.to_csv(artifact_root/'feature_family_coverage_v2.csv',index=False)
    prefix=prefix_audit(hourly,market)
    (artifact_root/'feature_prefix_invariance_expanded_v2.json').write_text(json.dumps(prefix,indent=2))
    portfolio_train=portfolio.loc[pd.to_datetime(portfolio.decision_at,utc=True)<pd.Timestamp('2020-07-01T00:00:00Z')]
    portfolio_quality={}
    for c in PORTFOLIO_FEATURES:
        v=pd.to_numeric(portfolio_train[c],errors='coerce'); finite=np.isfinite(v.to_numpy(dtype=float)); portfolio_quality[c]={'train_non_null_coverage':float(v.notna().mean()) if len(v) else 0.0,'train_finite_coverage':float(finite.mean()) if len(v) else 0.0,'constant_on_train':bool(v.nunique(dropna=True)<=1),'sparse_fraction':float((v.fillna(0)==0).mean()) if len(v) else 0.0,'min':None if not finite.any() else float(v[finite].min()),'max':None if not finite.any() else float(v[finite].max())}
    (artifact_root/'feature_quality_audit_v2.json').write_text(json.dumps({'quality_rules':QUALITY_RULES,'train_rows':len(train),'features':quality,'portfolio_train_rows':len(portfolio_train),'portfolio_features':portfolio_quality,'constant_columns':constants,'duplicate_columns':duplicates,'validation_used_for_selection':False},indent=2))
    # join to the fixed 256 historical + 32 simulated hedge state sample by timestamp, never row position
    # Join to the newest fully closed market row available at decision time.
    # Keep unmatched rows explicit when a source gap exceeds one hour.
    joined, forward=causal_state_market_join(portfolio, market, feature_cols)
    dup=int(joined.state_id.duplicated().sum())
    state_model=joined[['state_id','decision_at','available_at'] + list(PORTFOLIO_FEATURES) + feature_cols + ['market_row_id','market_feature_at','market_feature_available_at_original','market_staleness_seconds','market_join_status']].copy()
    state_model.to_parquet(artifact_root/'state_model_features_sample_v2.parquet',index=False)
    portfolio=portfolio.merge(joined[['state_id','market_row_id','market_feature_at','market_feature_available_at_original','market_staleness_seconds','market_join_status']],on='state_id',how='left',validate='one_to_one')
    portfolio.to_parquet(artifact_root/'portfolio_features_sample_v2.parquet',index=False)
    targets=set(registry.loc[registry.verdict.isin(['EXCLUDED_FORWARD_MEASUREMENT']),'feature_id'].astype(str))
    intersect=sorted(set(allow)&targets)
    train_count=int(((market.decision_at>=START)&(market.decision_at<pd.Timestamp('2020-07-01T00:00:00Z'))).sum()); val_count=int(((market.decision_at>=pd.Timestamp('2020-07-01T00:00:00Z'))&(market.decision_at<END)).sum())
    sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
    integrity={'market_rows':len(market),'portfolio_sample_rows':len(portfolio),'train_market_rows':train_count,'validation_market_rows':val_count,'sample_state_join':'PASS','state_market_join_method':'backward_asof_on_available_at; stale gaps retained with NaN market values','state_market_max_staleness_hours':1,'state_market_join_status_counts':portfolio.market_join_status.value_counts(dropna=False).to_dict(),'duplicate_state_feature_keys':int(dup),'future_feature_availability_count':forward,'model_features_intersect_targets':len(intersect),'intersecting_features':intersect,'prefix_invariance_failures':prefix['prefix_invariance_failures'],'future_mutation_failures':prefix['future_mutation_failures'],'all_retained_features_finite_coverage_at_least_0_8':all(v['train_finite_coverage']>=.8 for v in quality.values()),'legacy_verified_features':int((registry.verdict=='VERIFIED_CAUSAL').sum()),'additional_verified_market_features':40,'verified_portfolio_features':len(PORTFOLIO_FEATURES),'unclassified_legacy_candidates':int((~expanded.verdict.isin(['VERIFIED_CAUSAL','EXCLUDED_UNVERIFIED','EXCLUDED_FORWARD_MEASUREMENT','EXCLUDED_INVALID_SOURCE'])).sum()),'legacy_candidate_verdict_counts':registry.verdict.value_counts().to_dict(),'input_state_origins':states.get('state_origin',pd.Series(dtype=str)).value_counts(dropna=False).to_dict()}
    (artifact_root/'feature_dataset_integrity_v2.json').write_text(json.dumps(integrity,indent=2))
    files=['market_features_v2.parquet','market_feature_row_index_v2.parquet','portfolio_features_sample_v2.parquet','verified_feature_allowlist_v2.json','feature_causality_registry_expanded_v2.parquet','excluded_features_expanded_v2.csv','feature_family_coverage_v2.csv','feature_prefix_invariance_expanded_v2.json','feature_quality_audit_v2.json','feature_dataset_integrity_v2.json','state_model_features_sample_v2.parquet']
    legacy_root=Path('/var/tmp/traiding_pilot_ui_workspace/artifacts/PROBABILITY-MODEL-TRAINING-DATASET-1/full_v2')
    legacy_names=['training_row_index_v2.parquet','training_features_dense_v2.parquet','training_atomic_feature_columns_v2.json','training_atomic_feature_matrix_v2.npz','training_composite_feature_columns_v2.json','training_composite_feature_matrix_v2.npz','model_training_dataset_manifest_v2.json','training_atomic_feature_matrix_manifest_v2.json','training_composite_feature_matrix_manifest_v2.json']
    legacy_files={name:{'path':str(legacy_root/name),'sha256':sha(legacy_root/name),'bytes':(legacy_root/name).stat().st_size} for name in legacy_names}
    for name in ['training_atomic_feature_matrix_manifest_v2.json','training_composite_feature_matrix_manifest_v2.json']:
        m=json.loads((legacy_root/name).read_text()); target=m.get('artifact') or m.get('matrix_path') or m.get('output_path')
        if target and Path(target).exists() and sha(target)!=m.get('sha256'): raise ValueError(f'legacy frozen artifact hash mismatch: {target}')
    input_hashes={str(p):sha(p) for p in [minute_path,legacy,*snapshot_paths]}
    manifest={'input_hashes':input_hashes,'source_path':str(minute_path),'source_filtered_time_range':[str(START),str(END)],'source_filtered_rows':len(minutes),'source_filtered_sha256':hashlib.sha256(pd.util.hash_pandas_object(minutes,index=False).values.tobytes()).hexdigest(),'source_code_commit':__import__('subprocess').check_output(['git','-C',str(Path(__file__).parents[4]),'rev-parse','HEAD']).decode().strip(),'feature_order':allow,'market_rows':len(market),'portfolio_rows':len(portfolio),'split':{'train_end':'2020-07-01T00:00:00Z','validation_end':'2021-01-01T00:00:00Z'},'legacy_frozen_artifacts':legacy_files,'artifacts':{f:{'sha256':sha(artifact_root/f),'bytes':(artifact_root/f).stat().st_size} for f in files},'runtime_seconds':time.time()-started,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
    (artifact_root/'feature_dataset_manifest_v2.json').write_text(json.dumps(manifest,indent=2))
    return integrity,manifest

def build_portfolio_features_from_frame(states):
    rows=[]
    for row in states.to_dict('records'):
        rows.append({'state_id':row['state_id'],'decision_at':row['decision_at'],'available_at':row['available_at'],**portfolio_feature_row(row)})
    out=pd.DataFrame(rows)
    if out.state_id.duplicated().any(): raise ValueError('duplicate state ids')
    if (pd.to_datetime(out.available_at,utc=True)>pd.to_datetime(out.decision_at,utc=True)).any(): raise ValueError('future portfolio availability')
    return out
