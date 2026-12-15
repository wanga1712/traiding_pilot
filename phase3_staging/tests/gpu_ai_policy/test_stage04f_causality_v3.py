from __future__ import annotations
import json
import os
import numpy as np
import pandas as pd
import pytest
from crypto_trading_bot.research_v2.gpu_ai_policy import historical_restore_scale as hrs
from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import hourly_bars
from crypto_trading_bot.research_v2.gpu_ai_policy.feature_causality import aggregate_closed_bars, calculate_causal_features
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import deserialize_execution_state, restore_execution_state, SCHEMA_VERSION, JOURNAL_FIELDS
from crypto_trading_bot.research_v2.gpu_ai_policy.action_feasibility import estimate_causal_liquidity_quantity
from scripts.run_stage04f_pilot_v3 import attach_verified_futures_liquidity, candidate_parameters

@pytest.fixture(scope='module')
def source_minutes():
    frame, _, _ = hrs._load()
    return attach_verified_futures_liquidity(frame)

def test_verified_futures_liquidity_timestamp_and_divergent_spot_volume(source_minutes):
    x=source_minutes.iloc[:5].copy(); x['volume']=[999999.,888888.,777777.,666666.,555555.]
    y=attach_verified_futures_liquidity(x)
    assert y.open_time.equals(x.open_time)
    np.testing.assert_array_equal(y.volume.to_numpy(float),y.futures_volume.to_numpy(float))
    np.testing.assert_array_equal(y.liquidity_reference_futures_volume.iloc[1:].to_numpy(float),y.futures_volume.iloc[:-1].to_numpy(float))
    assert estimate_causal_liquidity_quantity(float(y.iloc[2].liquidity_reference_futures_volume))==estimate_causal_liquidity_quantity(float(y.iloc[1].futures_volume))
    assert estimate_causal_liquidity_quantity(float(y.iloc[2].liquidity_reference_futures_volume))!=estimate_causal_liquidity_quantity(float(x.iloc[2].volume))

def test_prefix_and_future_ohlc_mark_spot_volume_mutations(source_minutes):
    h=hourly_bars(source_minutes); allf=calculate_causal_features(h); t=pd.Timestamp('2020-04-15T12:00Z')
    original=allf.loc[allf.available_at==t].iloc[0]; prefix=calculate_causal_features(h.loc[h.close_time_utc<=t]).iloc[-1]
    cols=list(original.index.drop(['available_at']))
    np.testing.assert_allclose(original[cols].to_numpy(float),prefix[cols].to_numpy(float),rtol=0,atol=1e-12)
    x=source_minutes.copy(); m=x.open_time>=t
    for c in ('futures_open','futures_high','futures_low','futures_close','mark_open','mark_high','mark_low','mark_close','spot_open','spot_close','volume','futures_volume'):
        v=pd.to_numeric(x.loc[m,c]).to_numpy(float); x.loc[m,c]=v[::-1]*1.37+13
    cache=x[['open_time','futures_volume','liquidity_reference_futures_volume']].copy()
    cache.loc[cache.open_time>=t,'futures_volume']*=3
    cache['liquidity_reference_futures_volume']=cache.futures_volume.shift(1)
    injected=attach_verified_futures_liquidity(x,cache_frame=cache)
    assert np.array_equal(injected.loc[m,'volume'].to_numpy(float),cache.loc[m,'futures_volume'].to_numpy(float))
    hm=hourly_bars(injected); changed=calculate_causal_features(hm).loc[lambda z:z.available_at==t].iloc[0]
    np.testing.assert_allclose(original[cols].to_numpy(float),changed[cols].to_numpy(float),rtol=0,atol=1e-12)
    assert not np.array_equal(h.close.to_numpy(),hm.close.to_numpy())
    p=source_minutes.loc[source_minutes.open_time<t].iloc[-1]
    account=PolicyAccount(.6,'HOLD'); equity=account.equity(float(p.mark_close),float(p.spot_close))
    original_plan=candidate_parameters(account,equity,float(p.futures_close),float(original.atr_14),'SHORT',3.,2.)
    changed_plan=candidate_parameters(account,equity,float(p.futures_close),float(changed.atr_14),'SHORT',3.,2.)
    assert original_plan==changed_plan

def test_future_funding_mutation_does_not_change_features_or_decision_plan(source_minutes):
    # Exercise the historical state-generation walk itself through the decision boundary.
    # Funding after that boundary is injected into hrs._event for the second walk.
    from crypto_trading_bot.research_v2.gpu_ai_policy import stage04b_full_dataset as builder
    f, funding, _ = hrs._load()
    t = pd.Timestamp('2020-04-15T12:00Z')
    target = int(np.flatnonzero((pd.to_datetime(f.open_time, utc=True) + pd.Timedelta(minutes=1)) == t)[0])
    future = {k: v for k, v in funding.items() if pd.Timestamp(k) > t}
    altered = dict(funding)
    altered.update({k: -float(v) - .123 for k, v in future.items()})
    assert future and any(altered[k] != funding[k] for k in future)

    def generate(decision_funding):
        account = hrs._new_account(f.iloc[0], .6)
        pending = 'SKIP'
        state = None
        for i in range(target + 1):
            event = f.iloc[i].to_dict()
            event['_cursor'] = int(i)
            event['funding_rate'] = decision_funding.get(pd.Timestamp(event['open_time']))
            context = hrs._context(event, i, .6)
            builder._advance(account, context, event, pending)
            if i == target:
                state = hrs._state_row(account, event, i, True)
                break
            pending = hrs._choose(account, context, event) if pd.Timestamp(event['decision_at']).minute == 0 else 'SKIP'
        snapshot, ctx = hrs._pre_snapshot(account, event, target)
        eq = account.equity(float(event['mark_close']), float(event['spot_close']))
        plan = candidate_parameters(account, eq, float(event['futures_close']), 1.0, 'LONG', 2., 2.)
        return state, snapshot, ctx, plan

    original_state, original_snapshot, original_context, original_plan = generate(funding)
    altered_state, altered_snapshot, altered_context, altered_plan = generate(altered)
    for key in original_state:
        if isinstance(original_state[key], (float, int, np.number)):
            assert float(altered_state[key]) == pytest.approx(float(original_state[key]), abs=1e-12)
        else:
            assert altered_state[key] == original_state[key]
    assert original_plan == altered_plan
    assert original_snapshot == altered_snapshot
    assert original_context == altered_context

    h = hourly_bars(source_minutes); features = calculate_causal_features(h)
    row = features.loc[features.available_at == t].iloc[0]
    p = source_minutes.loc[source_minutes.open_time < t].iloc[-1]
    account = PolicyAccount(.6, 'HOLD'); equity = account.equity(float(p.mark_close), float(p.spot_close))
    params = candidate_parameters(account, equity, float(p.futures_close), float(row.atr_14), 'LONG', 2., 2.)
    assert params['feasible'] and params['quantity'] > 0
    assert params['stop'] == pytest.approx(float(p.futures_close) - 2 * float(row.atr_14))
    assert params['take_profit'] == pytest.approx(float(p.futures_close) + 4 * float(row.atr_14))

def test_closed_timeframes_and_atr_14_completed_futures_ranges(source_minutes):
    h=hourly_bars(source_minutes); t=pd.Timestamp('2020-04-15T12:00Z')
    for tf in ('1h','4h','1d'):
        z=h.loc[h.close_time_utc<=t] if tf=='1h' else aggregate_closed_bars(h,tf,decision_at=t)
        assert len(z)>0 and (z.close_time_utc<=t).all()
    from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import build_market_features
    joined=build_market_features(h); row=joined.loc[joined.decision_at==t].iloc[0]
    for tf in ('4h','1d'):
        src=aggregate_closed_bars(h,tf,decision_at=t)
        expected=calculate_causal_features(src).iloc[-1]
        assert pd.Timestamp(expected.available_at)<=t
        for c in ('close','atr_14','return_1','volume'):
            assert row[f'{tf}_{c}']==pytest.approx(float(expected[c]),abs=1e-12)
    c=calculate_causal_features(h.loc[h.close_time_utc<=t]); p=h.close.shift(1)
    tr=pd.concat([h.high-h.low,(h.high-p).abs(),(h.low-p).abs()],axis=1).max(axis=1,skipna=False)
    expected=tr.loc[h.close_time_utc<=t].tail(14).mean()
    assert c.iloc[-1].atr_14==pytest.approx(expected,abs=1e-12)

def test_prepared_state_cursor_snapshot_and_frozen_parameters(source_minutes):
    root=os.environ.get('STAGE04F_ARTIFACT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3')
    row=pd.read_parquet(root+'/entry_states_v3.parquet').iloc[0]; idx=int(row['index']); cursor=idx+1
    assert pd.Timestamp(source_minutes.iloc[idx].open_time)+pd.Timedelta(minutes=1)==pd.Timestamp(row.decision_at)
    raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),'execution_context':json.loads(row.serialized_execution_context),'output_journal':{n:0 for n in JOURNAL_FIELDS}}
    acct,ctx=restore_execution_state(deserialize_execution_state(json.dumps(raw,sort_keys=True)))
    assert ctx['market_cursor']==idx and ctx['current_market_timestamp']==pd.Timestamp(row.decision_at)
    assert ctx['execution_config']['spot_fraction']==pytest.approx(float(row.allocation_spot_fraction))
    p=source_minutes.iloc[idx]; f=calculate_causal_features(hourly_bars(source_minutes)); ft=f.loc[f.available_at==pd.Timestamp(row.decision_at)].iloc[0]
    eq=acct.equity(float(p.mark_close),float(p.spot_close)); q=candidate_parameters(acct,eq,float(p.futures_close),float(ft.atr_14),'LONG',2.,2.)
    assert pd.Timestamp(source_minutes.iloc[cursor].open_time)==pd.Timestamp(row.decision_at)
    assert q['feasible'] and q['quantity']>0 and pd.Timestamp(row.available_at)<=pd.Timestamp(row.decision_at)

def test_all_prepared_allocation_snapshots_and_portfolio_features(source_minutes):
    from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import portfolio_feature_row, PORTFOLIO_FEATURES
    root=os.environ.get('STAGE04F_ARTIFACT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3')
    states=pd.read_parquet(root+'/entry_states_v3.parquet')
    chosen=[]
    for split in ('TRAIN','DEVELOPMENT_VALIDATION'):
        for alloc in (.6,.4):
            row=states.loc[(states.split==split)&np.isclose(states.allocation_spot_fraction,alloc)].iloc[0]
            raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),'execution_context':json.loads(row.serialized_execution_context),'output_journal':{n:0 for n in JOURNAL_FIELDS}}
            acct,ctx=restore_execution_state(deserialize_execution_state(json.dumps(raw,sort_keys=True)))
            assert ctx['execution_config']['spot_fraction']==pytest.approx(alloc)
            # Allocation is the frozen principal split. Dated snapshots include subsequent mark-to-market PnL, so current equity weights can drift.
            spot_value=acct.spot.cash+acct.spot.eth*float(ctx['spot_mark'])
            futures_value=acct.futures.equity(float(ctx['futures_mark']))
            assert spot_value>0 and futures_value>0
            assert ctx['execution_config']['spot_fraction']==pytest.approx(alloc)
            assert float(row.allocation_spot_fraction)==pytest.approx(alloc)
            chosen.append(row)
    from crypto_trading_bot.research_v2.gpu_ai_policy.causal_feature_dataset import build_market_features
    market=build_market_features(hourly_bars(source_minutes))
    features=pd.read_parquet(root+'/entry_features_v3.parquet')
    assert len(PORTFOLIO_FEATURES)==21
    for row in chosen:
        f=features.loc[features.state_id==row.state_id].iloc[0]
        assert all(np.isfinite(float(f[c])) for c in PORTFOLIO_FEATURES)
        m=market.loc[market.decision_at==pd.Timestamp(row.decision_at)].iloc[0]
        for c in ('open','high','low','close','volume','atr_14','return_1','return_24','sma_20','sma_50','ema_12','ema_26','rsi_14','macd','macd_signal','macd_histogram','realized_vol_24','realized_vol_72','volume_sma_20'):
            assert f[c]==pytest.approx(float(m[c]),abs=1e-10)

def test_prepared_state_manifest_binds_sources_and_artifact_hashes():
    import hashlib
    root=os.environ.get('STAGE04F_ARTIFACT_ROOT','/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3')
    manifest=json.loads(open(root+'/prepared_state_manifest_v3.json').read())
    assert manifest['state_count']>0 and manifest['feature_count']>=81
    for name,file in (('entry_states_sha256','entry_states_v3.parquet'),('entry_features_sha256','entry_features_v3.parquet')):
        assert hashlib.sha256(open(root+'/'+file,'rb').read()).hexdigest()==manifest['compatibility'][name]
    assert len(manifest['compatibility']['initial_snapshot_hashes'])==manifest['state_count']
