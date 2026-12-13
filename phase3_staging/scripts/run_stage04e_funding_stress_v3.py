"""Predeclared 2020 funding schedule cohort and executed funding controls."""
import json, hashlib
from pathlib import Path
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace')
BASE=ROOT/'counterfactual_action_value_v2'
ART=BASE/'stage04e_connectivity_resilience_revision2_v3'
MARKET=BASE/'market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet'
FUND=ROOT/'capital_growth_experiment_v1/data/funding_ETHUSDT.parquet'
SPEC=Path('/home/sergey/projects/traiding_pilot_stage04c_clean/phase3_staging/specifications/connectivity_stress_spec_revision2_v3.json')
lo=pd.Timestamp('2020-01-01',tz='UTC'); hi=pd.Timestamp('2021-01-01',tz='UTC')
conf=json.loads(SPEC.read_text())['data_scope']
for p,key in [(MARKET,'market_data_sha256'),(FUND,'funding_data_sha256')]:
    assert hashlib.sha256(p.read_bytes()).hexdigest()==conf[key]
f=pd.read_parquet(FUND,filters=[('funding_time','>=',lo),('funding_time','<',hi)]).sort_values('funding_time').reset_index(drop=True)
assert len(f)==1098
# Schedule and direction only. No market outcome or future survival enters selection.
selected=[]
for i in range(0,len(f),max(1,len(f)//24)):
    r=f.iloc[i]; t=pd.Timestamp(r.funding_time)
    if t<lo+pd.Timedelta(hours=2) or t>=hi-pd.Timedelta(hours=1): continue
    selected.append({'funding_time':t.isoformat(),'funding_rate':float(r.funding_rate),'side':'LONG' if len(selected)%2==0 else 'SHORT','entry_at':(t-pd.Timedelta(minutes=1)).isoformat()})
    if len(selected)==24: break
ART.mkdir(parents=True,exist_ok=True)
cohort={'classification':'ADDITIONAL_HISTORICAL_STRESS_COHORT','selection_rule':'first 24 every 45th 2020 scheduled funding row; enter one minute before settlement; alternate LONG SHORT; no future outcome filter','source_events':len(f),'market_sha256':conf['market_data_sha256'],'funding_sha256':conf['funding_data_sha256'],'selected':selected}
(ART/'funding_stress_cohort_v3.json').write_text(json.dumps(cohort,indent=2))
if __name__=='__main__':
    m=pd.read_parquet(MARKET,filters=[('open_time','>=',lo),('open_time','<',hi)]).set_index('open_time')
    rows=[]
    for i,c in enumerate(selected):
        t=pd.Timestamp(c['funding_time']); entry=pd.Timestamp(c['entry_at']); decision=entry
        if entry not in m.index or entry-pd.Timedelta(minutes=1) not in m.index:
            rows.append({'case_id':i,'status':'CENSORED_SOURCE_WINDOW','funding_time':t.isoformat()});continue
        prior=m.loc[entry-pd.Timedelta(minutes=1)]; er=m.loc[entry]
        hist=m.loc[m.index<decision].tail(60)
        if len(hist)<60:
            rows.append({'case_id':i,'status':'CENSORED_INSUFFICIENT_HISTORY','funding_time':t.isoformat()});continue
        prev=hist.futures_close.shift(1)
        tr=pd.concat([hist.futures_high-hist.futures_low,(hist.futures_high-prev).abs(),(hist.futures_low-prev).abs()],axis=1).max(axis=1)
        atr=float(tr.mean()); side=1 if c['side']=='LONG' else -1
        ref=float(prior.futures_close); fill=float(er.futures_open)
        p=TradePlan('funding-historical-'+str(i),decision.isoformat(),decision.isoformat(),c['side'],'MARKET',ref,.1,ref-side*atr,ref+side*2*atr,20.,.2,'FUTURES_MARK_PRICE',(t+pd.Timedelta(hours=2)).isoformat(),'APPROVED',decision_reference_price=ref,stop_distance_atr=1.,take_profit_distance_atr=2.,decision_time_atr=atr)
        x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
        try: x.submit_plan(p,at=entry,entry_fill=fill,filled_quantity=.1)
        except Exception as exc:
            rows.append({'case_id':i,'status':'ENTRY_REJECTED','reason':str(exc),'funding_time':t.isoformat()});continue
        x.disconnect(entry)
        rr=m.loc[t-pd.Timedelta(minutes=1)] if t-pd.Timedelta(minutes=1) in m.index else None
        if rr is None:
            rows.append({'case_id':i,'status':'MISSING_FUNDING_MINUTE','funding_time':t.isoformat()});continue
        x.process_minute(at=t,futures_last={'FUTURES_LAST_PRICE':float(rr.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(rr.mark_close)},futures_last_open=float(rr.futures_open),futures_last_high=float(rr.futures_high),futures_last_low=float(rr.futures_low),futures_mark_high=float(rr.mark_high),futures_mark_low=float(rr.mark_low),funding_settlement_id='binance-usdm-ethusdt:'+t.isoformat(),funding_rate=c['funding_rate'],market_event_id='funding-historical:'+t.isoformat())
        settlements=[e for e in x.execution_ledger if e['event_type']=='FUNDING_APPLIED']
        s=measure_safety_evidence(x)
        rows.append({'case_id':i,'classification':'ADDITIONAL_HISTORICAL_STRESS_COHORT','side':c['side'],'funding_time':t.isoformat(),'funding_rate':c['funding_rate'],'status':'EXPOSED' if settlements else 'NO_EXPOSURE','funding_executions_disconnected':len(settlements),'signed_funding_cashflow':sum(float(e['funding_cashflow']) for e in settlements),'accounting_residual':s['accounting_residual_abs_usdt']})
    pd.DataFrame(rows).to_parquet(ART/'funding_stress_results_v3.parquet',index=False)
    print(json.dumps({'source':len(f),'selected':len(selected),'exposed':sum(r['status']=='EXPOSED' for r in rows),'disconnected':sum(r.get('funding_executions_disconnected',0) for r in rows)}))
