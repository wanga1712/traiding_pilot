from __future__ import annotations
import json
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
    cols=['open','high','low','close','volume','atr_14','return_1','return_24','sma_20','rsi_14']
    np.testing.assert_allclose(original[cols].to_numpy(float),prefix[cols].to_numpy(float),rtol=0,atol=1e-12)
    x=source_minutes.copy(); m=x.open_time>=t
    for c in ('futures_open','futures_high','futures_low','futures_close','mark_open','mark_high','mark_low','mark_close','spot_open','spot_close','volume','futures_volume'):
        v=pd.to_numeric(x.loc[m,c]).to_numpy(float); x.loc[m,c]=v[::-1]*1.37+13
    hm=hourly_bars(attach_verified_futures_liquidity(x)); changed=calculate_causal_features(hm).loc[lambda z:z.available_at==t].iloc[0]
    np.testing.assert_allclose(original[cols].to_numpy(float),changed[cols].to_numpy(float),rtol=0,atol=1e-12)
    assert not np.array_equal(h.close.to_numpy(),hm.close.to_numpy())
    p=source_minutes.loc[source_minutes.open_time<t].iloc[-1]
    account=PolicyAccount(.6,'HOLD'); equity=account.equity(float(p.mark_close),float(p.spot_close))
    original_plan=candidate_parameters(account,equity,float(p.futures_close),float(original.atr_14),'SHORT',3.,2.)
    changed_plan=candidate_parameters(account,equity,float(p.futures_close),float(changed.atr_14),'SHORT',3.,2.)
    assert original_plan==changed_plan

def test_future_funding_mutation_does_not_change_features_or_decision_plan(source_minutes):
    f,funding,_=hrs._load(); t=pd.Timestamp('2020-04-15T12:00Z'); h=hourly_bars(attach_verified_futures_liquidity(f)); feat=calculate_causal_features(h)
    row=feat.loc[feat.available_at==t].iloc[0]; future={k:v for k,v in funding.items() if pd.Timestamp(k)>t}; altered=dict(funding)
    for k,v in future.items(): altered[k]=-float(v)-.123
    assert future and any(altered[k]!=funding[k] for k in future)
    same=calculate_causal_features(h).loc[lambda z:z.available_at==t].iloc[0]
    cols=['open','high','low','close','volume','atr_14','return_1','return_24']; np.testing.assert_array_equal(row[cols].to_numpy(float),same[cols].to_numpy(float))
    p=f.loc[f.open_time<t].iloc[-1]; a=PolicyAccount(.6,'HOLD'); eq=a.equity(float(p.mark_close),float(p.spot_close))
    args=(a,eq,float(p.futures_close),float(row.atr_14),'LONG',2.,2.)
    frozen=candidate_parameters(*args)
    assert frozen==candidate_parameters(*args)
    assert frozen['feasible'] and frozen['quantity']>0
    assert frozen['stop']==pytest.approx(float(p.futures_close)-2*float(row.atr_14))
    assert frozen['take_profit']==pytest.approx(float(p.futures_close)+4*float(row.atr_14))

def test_closed_timeframes_and_atr_14_completed_futures_ranges(source_minutes):
    h=hourly_bars(source_minutes); t=pd.Timestamp('2020-04-15T12:00Z')
    for tf in ('1h','4h','1d'):
        z=h.loc[h.close_time_utc<=t] if tf=='1h' else aggregate_closed_bars(h,tf,decision_at=t)
        assert len(z)>0 and (z.close_time_utc<=t).all()
    c=calculate_causal_features(h.loc[h.close_time_utc<=t]); p=h.close.shift(1)
    tr=pd.concat([h.high-h.low,(h.high-p).abs(),(h.low-p).abs()],axis=1).max(axis=1,skipna=False)
    expected=tr.loc[h.close_time_utc<=t].tail(14).mean()
    assert c.iloc[-1].atr_14==pytest.approx(expected,abs=1e-12)

def test_prepared_state_cursor_snapshot_and_frozen_parameters(source_minutes):
    root='/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_protected_trade_plan_dataset_v3'
    row=pd.read_parquet(root+'/entry_states_v3.parquet').iloc[0]; idx=int(row['index']); cursor=idx+1
    assert pd.Timestamp(source_minutes.iloc[idx].open_time)+pd.Timedelta(minutes=1)==pd.Timestamp(row.decision_at)
    raw={'schema_version':SCHEMA_VERSION,'account_state':json.loads(row.serialized_account_state),'execution_context':json.loads(row.serialized_execution_context),'output_journal':{n:0 for n in JOURNAL_FIELDS}}
    acct,ctx=restore_execution_state(deserialize_execution_state(json.dumps(raw,sort_keys=True)))
    assert ctx['market_cursor']==idx and ctx['current_market_timestamp']==pd.Timestamp(row.decision_at)
    assert ctx['execution_config']['spot_fraction']==pytest.approx(1-float(row.allocation_spot_fraction))
    p=source_minutes.iloc[idx]; f=calculate_causal_features(hourly_bars(source_minutes)); ft=f.loc[f.available_at==pd.Timestamp(row.decision_at)].iloc[0]
    eq=acct.equity(float(p.mark_close),float(p.spot_close)); q=candidate_parameters(acct,eq,float(p.futures_close),float(ft.atr_14),'LONG',2.,2.)
    assert pd.Timestamp(source_minutes.iloc[cursor].open_time)==pd.Timestamp(row.decision_at)
    assert q['feasible'] and q['quantity']>0 and pd.Timestamp(row.available_at)<=pd.Timestamp(row.decision_at)