from __future__ import annotations
import sys,json,hashlib,time,resource,math
from pathlib import Path
import pandas as pd, numpy as np
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace')
REPO=Path('/home/sergey/projects/traiding_pilot_stage04c_clean')
PKG=REPO/'phase3_staging'; sys.path.insert(0,str(PKG))
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator,TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController
from crypto_trading_bot.research_v2.gpu_ai_policy.action_feasibility import estimate_causal_liquidity_quantity
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence,verify_protection_reconciliation
BASE=ROOT/'counterfactual_action_value_v2'
DATA=BASE/'market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet'
FUND=ROOT/'capital_growth_experiment_v1/data/funding_ETHUSDT.parquet'
S4C=BASE/'stage04c_exchange_native_protective_orders_v3/protective_order_historical_sample_v3.parquet'
SPEC=REPO/'phase3_staging/specifications/connectivity_stress_spec_revision2_v3.json'
ART=BASE/'stage04e_connectivity_resilience_revision2_v3'; ART.mkdir(parents=True,exist_ok=True)
DURATIONS=[5,15,60,180,360,720,1440]
start=time.monotonic()
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def jsonwrite(name,obj): (ART/name).write_text(json.dumps(obj,indent=2,default=str))
for src,name in [(SPEC,'connectivity_stress_spec_revision2_v3.json')]:
    if src.resolve()!= (ART/name).resolve(): (ART/name).write_bytes(src.read_bytes())
spec=json.loads(SPEC.read_text())
if sha(DATA)!=spec['data_scope']['market_data_sha256'] or sha(FUND)!=spec['data_scope']['funding_data_sha256']:
    raise RuntimeError('market/funding source hash differs from frozen Stage04E spec')
lo=pd.Timestamp('2020-01-01',tz='UTC'); hi=pd.Timestamp('2021-01-01',tz='UTC')
raw=pd.read_parquet(DATA,filters=[('open_time','>=',lo),('open_time','<',hi)]).sort_values('open_time').reset_index(drop=True)
if raw.empty or raw.open_time.min()<lo or raw.open_time.max()>=hi: raise RuntimeError('unbounded market read')
raw=raw.set_index('open_time',drop=False)
funddf=pd.read_parquet(FUND,filters=[('funding_time','>=',lo),('funding_time','<',hi)])
fundmap={pd.Timestamp(r.funding_time):float(r.funding_rate) for r in funddf.itertuples()}
sc=pd.read_parquet(S4C).drop_duplicates('scenario_id').sort_values('scenario_id').reset_index(drop=True)

def row(ts): return raw.loc[pd.Timestamp(ts)] if pd.Timestamp(ts) in raw.index else None
def process(sim,ts,controller=None,manage_due=None,allow_manage=False,missed=None):
    rr=row(ts)
    if rr is None: raise RuntimeError(f'missing market minute {ts}')
    at=pd.Timestamp(ts)+pd.Timedelta(minutes=1)
    before=len(sim.execution_ledger)
    result=sim.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':float(rr.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(rr.mark_close)},funding_rate=fundmap.get(at,0.0),funding_settlement_id=f'binance-usdm-ethusdt:{at.isoformat()}' if at in fundmap else None,market_event_id=f'binance-usdm-ethusdt-1m:{at.isoformat()}',futures_last_open=float(rr.futures_open),futures_last_high=float(rr.futures_high),futures_last_low=float(rr.futures_low),futures_mark_high=float(rr.mark_high),futures_mark_low=float(rr.mark_low),liquidity_quantity=estimate_causal_liquidity_quantity(rr.liquidity_reference_futures_volume))
    if manage_due is not None and at>=manage_due and missed is not None and not missed['attempted']:
        missed['attempted']=True
        if allow_manage and sim.position is not None and sim.connectivity.value=='CONNECTED' and sim.position_reconciliation_state=='RECONCILED':
            ctl=controller or DynamicManagementController(sim)
            pos=sim.position
            missed['result']=ctl.apply('REDUCE_25_PERCENT',at=at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),market_data_at=at,liquidity_quantity=estimate_causal_liquidity_quantity(rr.liquidity_reference_futures_volume),expected_position_id=sim.position_id)
        else: missed['missed']=True
    new=sim.execution_ledger[before:]
    return rr,at,result,new

def make_base(s):
    sid=str(s.scenario_id); entry=pd.Timestamp(s.entry_at); decision=pd.Timestamp(s.decision_at)
    er=row(entry); dr=row(decision-pd.Timedelta(minutes=1))
    if er is None or dr is None: return None,'missing_entry_or_decision_bar'
    atr=float(dr.get('atr_60m_causal',np.nan)) if 'atr_60m_causal' in dr else np.nan
    if not np.isfinite(atr) or atr<=0:
        # causal rolling ATR from preceding 60 completed futures candles
        hist=raw.loc[raw.index<decision].tail(60)
        if len(hist)<60:return None,'insufficient_causal_atr'
        prev=hist.futures_close.shift(1)
        tr=pd.concat([hist.futures_high-hist.futures_low,(hist.futures_high-prev).abs(),(hist.futures_low-prev).abs()],axis=1).max(axis=1)
        atr=float(tr.mean())
    side=1 if str(s.direction)=='LONG' else -1
    ref=float(dr.futures_close); fill=float(er.futures_open); requested_qty=.1
    # Entry liquidity uses only the prior completed futures-volume proxy.
    entry_liquidity=estimate_causal_liquidity_quantity(er.liquidity_reference_futures_volume)
    qty=min(requested_qty,entry_liquidity)
    if qty<=0:return None,'insufficient_causal_entry_liquidity'
    stop=ref-side*atr; tp=ref+side*2*atr
    sim=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    plan=TradePlan(sid,decision.isoformat(),decision.isoformat(),str(s.direction),'MARKET',ref,requested_qty,stop,tp,20.,.2,'FUTURES_MARK_PRICE',(entry+pd.Timedelta(hours=30)).isoformat(),'APPROVED',decision_reference_price=ref,stop_distance_atr=1.,take_profit_distance_atr=2.,decision_time_atr=atr)
    try: sim.submit_plan(plan,at=entry,entry_fill=fill,filled_quantity=qty)
    except Exception as exc:return None,f'plan_rejected:{type(exc).__name__}:{exc}'
    # Protection ACK is recorded at entry. Disconnect at that exact event boundary;
    # the next minute event is processed while disconnected.
    outage_at=entry
    if sim.position is None:return None,'position_closed_before_outage'
    # Complete continuous warm-up and all 24h + 15m observation; never bridge missing bars.
    max_end=outage_at+pd.Timedelta(minutes=1440+15)
    if max_end>hi:return None,'observation_exceeds_2020_boundary'
    window=raw.loc[(raw.index>=entry)&(raw.index<max_end)]
    expected=pd.date_range(entry,max_end-pd.Timedelta(minutes=1),freq='min',tz='UTC')
    if not window.index.equals(expected):return None,'incomplete_or_gapped_market_window'
    # Primary snapshot is immediately after protection ACK and before the next market event.
    if sim.position is None or not sim.protected:return None,'not_protected_at_outage_start'
    return {'scenario_id':sid,'direction':str(s.direction),'entry_at':entry,'outage_at':outage_at,'atr':atr,'reference':ref,'fill':fill,'qty':qty,'sim':sim,'max_end':max_end},None

from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import Connectivity
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence

# Frozen event policy: first accepted causal event, one 25% reduction, next bar open.
# The entry and protection parameters come unchanged from the primary experiment.
allowed={'STOP_LOSS_APPROACH','TAKE_PROFIT_APPROACH','MATERIAL_PRICE_MOVEMENT','VOLATILITY_CHANGE','SCHEDULED_HOURLY_REVIEW'}
selected=[]; eligibility=[]
for s in sc.itertuples(index=False):
    base,reason=make_base(s)
    if base is None:
        eligibility.append({'scenario_id':str(s.scenario_id),'eligible':False,'reason':reason})
        continue
    sim=base['sim']; ctl=DynamicManagementController(sim)
    chosen=None; reason='NO_CAUSAL_EVENT_BEFORE_POSITION_EXIT'
    for ts in raw.loc[(raw.index>=base['entry_at'])&(raw.index<base['entry_at']+pd.Timedelta(hours=24))].index:
        rr,at,result,events=process(sim,ts)
        if sim.position is None:
            reason='NO_OPEN_POSITION'; break
        hist=raw.loc[raw.index<=ts].tail(60)
        prev=hist.futures_close.shift(1)
        tr=pd.concat([hist.futures_high-hist.futures_low,(hist.futures_high-prev).abs(),(hist.futures_low-prev).abs()],axis=1).max(axis=1)
        atr=float(tr.mean())
        if not np.isfinite(atr) or atr<=0: continue
        detected=ctl.detect_events(at=at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),atr=atr,observed_high=float(rr.futures_high),observed_low=float(rr.futures_low),scheduled=(at.minute==0))
        permitted=[e for e in detected if e['event'] in allowed]
        if not permitted: continue
        feasible=ctl.enumerate_actions(at=at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),atr=atr,market_data_at=at,event_triggered=True)
        if not any(a['action']=='REDUCE_25_PERCENT' and a['feasible'] for a in feasible): continue
        chosen={'scenario_id':base['scenario_id'],'direction':base['direction'],'at':at,'event':permitted[0],'snapshot':__import__("copy").deepcopy(ctl.execution_snapshot())}
        reason='FIRST_CAUSAL_FEASIBLE_EVENT'; break
    eligibility.append({'scenario_id':base['scenario_id'],'eligible':chosen is not None,'reason':reason,'event':None if chosen is None else chosen['event']['event'],'event_at':None if chosen is None else chosen['at'].isoformat()})
    if chosen: selected.append(chosen)
pd.DataFrame(eligibility).to_csv(ART/'management_event_eligibility_v3.csv',index=False)

outcomes=[]; comparisons=[]; ledgers=[]
for item in selected:
    for duration in DURATIONS:
        start_at=item['at']; end_at=start_at+pd.Timedelta(minutes=duration); horizon=end_at+pd.Timedelta(minutes=15)
        if horizon>hi: continue
        window=raw.loc[(raw.index>=start_at)&(raw.index<horizon)]
        expected=pd.date_range(start_at,horizon-pd.Timedelta(minutes=1),freq='min',tz='UTC')
        if not window.index.equals(expected): continue
        pair=[]
        for mode in ('CONNECTED_CONTROLLER','DISCONNECTED_CONTROLLER'):
            ctl=DynamicManagementController.restore_snapshot(__import__("copy").deepcopy(item['snapshot']))
            sim=ctl.exchange
            initial=float(sim.account.equity(float(row(start_at-pd.Timedelta(minutes=1)).mark_close)))
            if mode=='DISCONNECTED_CONTROLLER': sim.disconnect(start_at)
            first=row(start_at); previous=row(start_at-pd.Timedelta(minutes=1))
            action_at=start_at; attempted=True; rejected=False; result=None; reason=None
            if sim.position is None:
                attempted=False; reason='NO_OPEN_POSITION'
            else:
                try:
                    result=ctl.apply('REDUCE_25_PERCENT',at=action_at,futures_price=float(first.futures_open),mark_price=float(first.mark_open),market_data_at=start_at,liquidity_quantity=estimate_causal_liquidity_quantity(previous.liquidity_reference_futures_volume),expected_position_id=sim.position_id)
                except (ConnectionError,ValueError,RuntimeError) as exc:
                    rejected=True; reason=type(exc).__name__
            action_events=[dict(x) for x in sim.execution_ledger if x.get('event_type')=='MANAGEMENT_REDUCTION_FILLED']
            reconnected=False
            for ts in window.index:
                rr,at,_,new=process(sim,ts)
                if mode=='DISCONNECTED_CONTROLLER' and not reconnected and at>=end_at:
                    sim.reconnect(at,reconciliation_ok=True); reconnected=True
            mark=float(window.iloc[-1].mark_close); terminal=float(sim.account.equity(mark))
            safety=measure_safety_evidence(sim)
            actual_reduction=sum(float(e.get('executed_quantity') or 0) for e in action_events)
            missed=int(mode=='DISCONNECTED_CONTROLLER' and attempted and rejected and reason=='ConnectionError')
            record={'scenario_id':item['scenario_id'],'direction':item['direction'],'event_id':item['event']['event_id'],'event_type':item['event']['event'],'event_at':start_at.isoformat(),'duration_min':duration,'mode':mode,'initial_snapshot_sha256':hashlib.sha256(json.dumps(item['snapshot'],sort_keys=True,default=lambda x: sorted(x) if isinstance(x,set) else str(x)).encode()).hexdigest(),'action_at':action_at.isoformat(),'attempted_submissions':int(attempted),'submission_rejected':int(rejected),'rejection_reason':reason,'execution_status':None if result is None else result['execution_status'],'executed_reduction_quantity':actual_reduction,'missed_management_opportunities':missed,'sl_executions':sum(e.get('event_type')=='PROTECTIVE_ORDER_FILLED' and e.get('order_type')=='STOP_LOSS' for e in sim.execution_ledger),'tp_executions':sum(e.get('event_type')=='PROTECTIVE_ORDER_FILLED' and e.get('order_type')=='TAKE_PROFIT' for e in sim.execution_ledger),'initial_equity':initial,'terminal_equity':terminal,'net_pnl':terminal-initial,'accounting_residual_abs_usdt':safety.get('accounting_residual_abs_usdt'),'missing_execution_identity_count':safety.get('missing_execution_identity_count'),'duplicate_execution_count':safety.get('duplicate_execution_count'),'reconciliation_status':sim.position_reconciliation_state,'observation_end':horizon.isoformat()}
            outcomes.append(record); pair.append(record)
            ledgers.extend([{**e,'scenario_id':item['scenario_id'],'duration_min':duration,'mode':mode,'classification':'HISTORICAL_MARKET_EXPERIMENT'} for e in sim.execution_ledger])
        if len(pair)==2:
            comparisons.append({'scenario_id':item['scenario_id'],'event_id':item['event']['event_id'],'duration_min':duration,'connected_terminal_equity':pair[0]['terminal_equity'],'disconnected_terminal_equity':pair[1]['terminal_equity'],'difference_outage_minus_connected':pair[1]['terminal_equity']-pair[0]['terminal_equity'],'connected_executed_reduction_quantity':pair[0]['executed_reduction_quantity'],'missed_management_opportunities':pair[1]['missed_management_opportunities']})
pd.DataFrame(outcomes).to_parquet(ART/'management_outage_outcomes_v3.parquet',index=False)
pd.DataFrame(ledgers).to_parquet(ART/'management_execution_ledger_v3.parquet',index=False)
jsonwrite('management_outage_comparison_v3.json',{'source_commit':__import__('subprocess').check_output(['git','rev-parse','HEAD'],text=True).strip(),'source_market_sha256':sha(DATA),'source_funding_sha256':sha(FUND),'policy':'FIRST_CAUSAL_FEASIBLE_EVENT; REDUCE_25_PERCENT at next minute open','decision_groups':len(selected),'branch_outcomes':len(outcomes),'comparison_count':len(comparisons),'attempted_submissions':sum(x['attempted_submissions'] for x in outcomes),'executed_reductions':sum(x['executed_reduction_quantity']>0 for x in outcomes),'missed_management_opportunities':sum(x['missed_management_opportunities'] for x in outcomes),'comparisons':comparisons})
print(json.dumps({'decision_groups':len(selected),'branch_outcomes':len(outcomes),'comparisons':len(comparisons),'executed_reductions':sum(x['executed_reduction_quantity']>0 for x in outcomes),'missed':sum(x['missed_management_opportunities'] for x in outcomes)}))
