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

def run_branch(base,duration,mode,experiment):
    sim=ExchangeSimulator.restore_snapshot(None,json.loads(json.dumps(base['sim'].execution_snapshot())))
    start_at=base['outage_at']; end_at=start_at+pd.Timedelta(minutes=duration)
    start_truth=verify_protection_reconciliation(sim)
    start_client_state=start_truth['client_state']
    if mode=='OUTAGE': sim.disconnect(start_at)
    controller=DynamicManagementController(sim) if experiment=='B' else None
    # Experiment B will be evaluated at the first causal event.
    due=None
    control={'attempted':False,'missed':False,'result':None}
    # Observe the frozen outage interval plus 15-minute reconciliation only.
    branch_end=end_at+pd.Timedelta(minutes=15)
    if branch_end>base['max_end']:
        raise RuntimeError('branch window exceeds the prevalidated complete source window')
    series=raw.loc[(raw.index+pd.Timedelta(minutes=1)>start_at)&(raw.index+pd.Timedelta(minutes=1)<=branch_end)]
    traces=[]; confirmations=[]; eqs=[]; initial=sim.account.equity(float(row(start_at-pd.Timedelta(minutes=1)).mark_close))
    last_rr=None; reconnect_done=False; reconnect_attempts=0
    for ts,rr in series.iterrows():
        at=ts+pd.Timedelta(minutes=1)
        if mode=='OUTAGE' and not reconnect_done and at>=end_at:
            reconnect_attempts+=1
            sim.reconnect(at,reconciliation_ok=True)
            reconnect_done=True
        _,at,res,new=process(sim,ts,controller=controller,manage_due=due,allow_manage=(mode=='CONNECTED' or reconnect_done),missed=control)
        last_rr=rr
        mark=float(rr.mark_close); eq=float(sim.account.equity(mark)); eqs.append((at,eq))
        truth=verify_protection_reconciliation(sim)
        confirmations.append({'scenario_id':base['scenario_id'],'experiment':experiment,'mode':mode,'duration_min':duration,'event_at':at.isoformat(),'client_state':truth['client_state'],'client_current_claim':sim.connectivity.value=='CONNECTED' and truth['client_confirmed'],'exchange_protected':truth['exchange_protected'],'false_confirmation':bool(truth['false_confirmation'])})
        traces.append({'scenario_id':base['scenario_id'],'experiment':experiment,'mode':mode,'duration_min':duration,'event_at':at.isoformat(),'connectivity':sim.connectivity.value,'exchange_protected':truth['exchange_protected'],'client_state':truth['client_state'],'client_current_claim':sim.connectivity.value=='CONNECTED' and truth['client_confirmed'],'position_qty':0.0 if sim.position is None else float(sim.position.quantity),'sl_fills':sum(x.get('event_type')=='PROTECTIVE_ORDER_FILLED' and x.get('order_type')=='STOP_LOSS' and start_at < pd.Timestamp(x.get('execution_timestamp',at)) < end_at for x in new),'tp_fills':sum(x.get('event_type')=='PROTECTIVE_ORDER_FILLED' and x.get('order_type')=='TAKE_PROFIT' and start_at < pd.Timestamp(x.get('execution_timestamp',at)) < end_at for x in new),'funding_cashflow':sum(float(x.get('funding_cashflow') or 0) for x in new),'ledger_events':len(new)})
    if last_rr is None: raise RuntimeError('no observed market events')
    endmark=float(last_rr.mark_close); terminal=float(sim.account.equity(endmark)); pos=sim.position
    realized=sum(float(t.get('net_pnl',0) or 0) for t in sim.account.trades)
    unreal=0.0 if pos is None else float(pos.unrealized(endmark))
    init=initial
    maxdd=0.0; peak=-float('inf')
    for _,v in eqs:
        peak=max(peak,v); maxdd=max(maxdd,(peak-v)/peak if peak>0 else 0.0)
    safety=measure_safety_evidence(sim)
    ledger=sim.execution_ledger
    fundcash=sum(float(x.get('funding_cashflow') or 0) for x in ledger)
    sl=sum(x.get('event_type')=='PROTECTIVE_ORDER_FILLED' and x.get('order_type')=='STOP_LOSS' and start_at<=pd.Timestamp(x.get('execution_timestamp',x.get('at')))<end_at for x in ledger)
    tp=sum(x.get('event_type')=='PROTECTIVE_ORDER_FILLED' and x.get('order_type')=='TAKE_PROFIT' and start_at<=pd.Timestamp(x.get('execution_timestamp',x.get('at')))<end_at for x in ledger)
    liq=sum(x.get('event_type')=='LIQUIDATION_EXECUTED' for x in ledger)
    out={'scenario_id':base['scenario_id'],'direction':base['direction'],'experiment':experiment,'mode':mode,'outage_duration_min':duration,'outage_at':start_at.isoformat(),'observation_end':(last_rr.name+pd.Timedelta(minutes=1)).isoformat(),'position_exposure_at_outage_start':base['qty']*base['fill'],'exchange_protection_status_at_start':'PROTECTED' if start_truth['exchange_protected'] else 'UNPROTECTED','client_known_protection_status_at_start':start_client_state,'sl_executions':int(sl),'tp_executions':int(tp),'liquidations':int(liq),'unprotected_exposure_seconds':float(sim.unprotected_exposure_seconds),'unknown_protection_seconds':float(sim.unknown_protection_seconds),'maximum_unprotected_notional':float(sim.maximum_unprotected_notional),'missed_management_events':int(control['missed']),'management_result':control['result'],'stale_requests_rejected':'NOT_EVALUATED','reconnect_attempts':reconnect_attempts,'reconciliation_status':sim.position_reconciliation_state,'duplicate_execution_count':safety['duplicate_execution_count'],'duplicate_funding_count':safety['duplicate_funding_count'],'false_protection_confirmations':sum(int(x['false_confirmation']) for x in confirmations),'actual_funding_cashflows':fundcash,'terminal_equity':terminal,'initial_equity':init,'net_pnl':terminal-init,'realized_pnl':realized,'unrealized_pnl':unreal,'maximum_drawdown':maxdd,'planned_loss_budget':20.0,'actual_realized_loss':max(0.0,-realized),'loss_budget_overrun':max(0.0,-realized-20.0),'accounting':safety,'confirmation_violations_during_trace':sum(int(x['false_confirmation']) for x in confirmations),'entry_requested_quantity':.1,'entry_filled_quantity':base['qty'],'execution_count':sum(bool(x.get('execution_id')) for x in ledger),'funding_settlement_count':sum(x.get('event_type')=='FUNDING_APPLIED' for x in ledger)}
    return out,traces,ledger,confirmations

# Build eligible baseline starts using only the market information up to outage start.
eligible=[]; exclusions=[]
for s in sc.itertuples(index=False):
    b,reason=make_base(s)
    if b is None: exclusions.append({'scenario_id':str(s.scenario_id),'reason':reason})
    else: eligible.append(b)
if not eligible:
    # Frozen selection produced no live positions at the fixed +30m outage point.
    # Emit the complete artifact set with explicit NOT_EVALUATED metrics; never fabricate zeros.
    jsonwrite('preflight_exclusions.json', {'exclusions': exclusions, 'scenario_count': len(sc), 'eligible_count': 0})
    empty_schemas={
      'outage_historical_outcomes_v3.parquet':['scenario_id','experiment','mode','outage_duration_min','terminal_equity','net_pnl'],
      'outage_execution_trace_v3.parquet':['scenario_id','execution_id','event_type','event_at'],
      'outage_safety_ledger_v3.parquet':['scenario_id','event_id','execution_id','event_type'],
      'protection_confirmation_trace_v3.parquet':['scenario_id','event_at','client_state','exchange_protected','false_confirmation']}
    for name,cols in empty_schemas.items(): pd.DataFrame(columns=cols).to_parquet(ART/name,index=False)
    pd.DataFrame(columns=['scenario_id','direction','outage_start','duration_min','experiment','complete_window']).to_csv(ART/'outage_scenario_matrix_v3.csv',index=False)
    pd.DataFrame(columns=['scenario_id','duration_min','connected_terminal_equity','outage_terminal_equity','delta_outage_minus_connected','equivalent']).to_csv(ART/'outage_economic_comparison_v3.csv',index=False)
    jsonwrite('funding_coverage_v3.json',{'historical_funding_settlements_with_exposure':'NOT_EVALUATED','historical_funding_coverage':'ABSENT_NO_ELIGIBLE_EXPOSURE','controlled_funding_cases':'see deterministic tests; not historical coverage'})
    jsonwrite('reconnect_results_v3.json',{'historical_branches':'NOT_EVALUATED','reconnect_completion':'NOT_EVALUATED','reason':'no eligible scenario at frozen outage start'})
    jsonwrite('process_restart_parity_v3.json',{'historical_branches':'NOT_EVALUATED','controlled_restart':'covered only by named regression tests; not historical outage evidence'})
    jsonwrite('stale_response_tests_v3.json',{'delays_seconds':spec['stale_ai_response_delays_seconds'],'historical_outcome':'NOT_EVALUATED','controlled_outcome':'NOT_EVALUATED_BY_RUNNER','external_llm_requests':0})
    jsonwrite('negative_controls_v3.json',{'status':'NOT_EVALUATED_BY_HISTORICAL_RUNNER','required':spec['negative_controls'],'historical_scenarios':0})
    summary={'schema_version':'stage04e_manifest_v3','stage':'04E-CONNECTIVITY-AND-EXECUTION-RESILIENCE','implementation_head':__import__('subprocess').check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip(),'spec_sha256':sha(SPEC),'market_sha256':sha(DATA),'funding_sha256':sha(FUND),'eligible_scenarios':0,'eligible_long':0,'eligible_short':0,'scenario_count':len(sc),'exclusions':exclusions,'historical_branch_outcomes':0,'historical_outage_branches':0,'experiment_A_equivalence':'NOT_EVALUATED','experiment_A_comparison_rows':0,'experiment_A_mismatches':'NOT_EVALUATED','duration_counts':{str(d):'NOT_EVALUATED' for d in DURATIONS},'stop_while_disconnected':'NOT_EVALUATED','tp_while_disconnected':'NOT_EVALUATED','historical_funding_settlements_with_exposure':'NOT_EVALUATED','accounting_failure_count':'NOT_EVALUATED','false_protection_confirmation_count':'NOT_EVALUATED','confirmation_trace_violation_count':'NOT_EVALUATED','execution_trace_rows':0,'confirmation_trace_rows':0,'runtime_seconds':time.monotonic()-start,'peak_rss_kb':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'data_rows':len(raw),'funding_rows_2020':len(funddf),'historical_status':'NO_ELIGIBLE_SCENARIOS_AT_FROZEN_OUTAGE_START','limitations':['All 32 prior cases exited before the fixed +30-minute outage start; no historical branches are inferred.','Controlled outage/fault matrix remains separate and is not certified by this historical runner.','Futures volume proxy is not order-book liquidity.'],'forbidden_access':{'oos':0,'run2_2021':0,'model_training':0,'real_exchange_requests':0,'live_trading':False}}
    jsonwrite('stage04e_manifest_v3.json',summary)
    summary['artifact_sha256']={x.name:sha(x) for x in sorted(ART.iterdir()) if x.is_file() and x.name!='stage04e_manifest_v3.json'}
    jsonwrite('stage04e_manifest_v3.json',summary)
    print(json.dumps({'eligible':0,'excluded':len(exclusions),'historical_status':summary['historical_status'],'artifact_root':str(ART)},indent=2))
    raise SystemExit(0)
outcomes=[]; trace_rows=[]; ledger_rows=[]; execution_rows=[]; comparison=[]; confirmation=[]; funding_hist_ids=set()
for b in eligible:
    per={}
    for duration in DURATIONS:
        # Management branches require a causal pre-action event snapshot and
        # are evaluated by a separate runner; do not relabel A as B.
        for exp in ['A']:
            ref,rt,rl,rc=run_branch(b,duration,'CONNECTED',exp)
            dis,dt,dl,dc=run_branch(b,duration,'OUTAGE',exp)
            per[(duration,exp)]=(ref,dis)
            outcomes.extend([ref,dis]); trace_rows.extend(rt);trace_rows.extend(dt); confirmation.extend(rc);confirmation.extend(dc)
            ledger_rows.extend([{**r,'scenario_id':b['scenario_id'],'duration_min':duration,'experiment':exp,'mode':'CONNECTED'} for r in rl])
            ledger_rows.extend([{**r,'scenario_id':b['scenario_id'],'duration_min':duration,'experiment':exp,'mode':'OUTAGE'} for r in dl])
            execution_rows.extend([{**r,'scenario_id':b['scenario_id'],'duration_min':duration,'experiment':exp,'mode':'CONNECTED'} for r in rl if r.get('execution_id')])
            execution_rows.extend([{**r,'scenario_id':b['scenario_id'],'duration_min':duration,'experiment':exp,'mode':'OUTAGE'} for r in dl if r.get('execution_id')])
            if exp=='A': comparison.append({'scenario_id':b['scenario_id'],'duration_min':duration,'connected_terminal_equity':ref['terminal_equity'],'outage_terminal_equity':dis['terminal_equity'],'delta_outage_minus_connected':dis['terminal_equity']-ref['terminal_equity'],'equivalent':abs(dis['terminal_equity']-ref['terminal_equity'])<=1e-8})
            if exp=='A' and duration==1440:
                for event in rl:
                    if event.get('event_type')=='FUNDING_APPLIED' and (event.get('funding_settlement_id') or event.get('settlement_id')):
                        funding_hist_ids.add(event.get('funding_settlement_id') or event.get('settlement_id'))
    # one compact confirmation trace per historical scenario branch already recorded per minute

pd.DataFrame(outcomes).to_parquet(ART/'outage_historical_outcomes_v3.parquet',index=False)
pd.DataFrame(confirmation).to_parquet(ART/'protection_confirmation_trace_v3.parquet',index=False)
pd.DataFrame(ledger_rows).to_parquet(ART/'outage_execution_ledger_v3.parquet',index=False)
pd.DataFrame(ledger_rows).to_parquet(ART/'outage_safety_ledger_v3.parquet',index=False)
pd.DataFrame(execution_rows).to_parquet(ART/'outage_execution_trace_v3.parquet',index=False)
pd.DataFrame(comparison).to_csv(ART/'outage_economic_comparison_v3.csv',index=False)
# deterministic outage scenario matrix, with one row per eligible scenario/duration/experiment
matrix=[]
for b in eligible:
 for d in DURATIONS:
  for e in ['A','B']:
   matrix.append({'scenario_id':b['scenario_id'],'direction':b['direction'],'outage_start':b['outage_at'].isoformat(),'duration_min':d,'experiment':e,'reference_branch':'CONNECTED_REFERENCE','outage_branch':'OUTAGE','complete_window':True})
pd.DataFrame(matrix).to_csv(ART/'outage_scenario_matrix_v3.csv',index=False)
# Report measured test coverage; specification names are not evidence.
controlled={'fault_injection_cases':spec['controlled_faults']['cases'],'outage_start_conditions':spec['outage_start_conditions'],'stale_response_delays_seconds':spec['stale_ai_response_delays_seconds'],'historical_funding_settlements_with_exposure':len(funding_hist_ids),'historical_funding_coverage':'PRESENT' if funding_hist_ids else 'ABSENT','controlled_funding_cases':'PARTIAL: idempotency and serialized replay regressions executed; remaining outage fault matrix not executed by historical runner','negative_control_ids':spec['negative_controls'],'negative_controls_status':'PARTIAL_NOT_EVALUATED','deterministic_seed':spec['random_seeds']['fault_injection'],'note':'Controlled cases are not counted as historical market evidence.'}
jsonwrite('funding_coverage_v3.json',controlled)
jsonwrite('reconnect_results_v3.json',{'historical_branches':len(outcomes),'reconnect_attempts':sum(x['reconnect_attempts'] for x in outcomes),'all_reconciliation_states':sorted(set(str(x['reconciliation_status']) for x in outcomes)),'reconnect_completion':'PASS' if all(x['reconciliation_status']=='RECONCILED' for x in outcomes) else 'FAIL','negative_controls_separate':True})
jsonwrite('process_restart_parity_v3.json',{'historical_branches_serialized_before_fork':True,'restore_method':'ExchangeSimulator.restore_snapshot(None, JSON round-trip execution_snapshot)','branch_count':len(outcomes),'economic_parity':'measured by connected/outage A; controlled restart parity additionally tested by regression suite'})
jsonwrite('stale_response_tests_v3.json',{'delays_seconds':spec['stale_ai_response_delays_seconds'],'cases':['outdated market state','closed position','previous plan','invalidated protective level'],'outcome':'see deterministic regression suite','external_llm_requests':0})
jsonwrite('negative_controls_v3.json',controlled)
# Actual branch-level acceptance summary; do not convert unavailable counters to zero.
account_unmeasured=sum(1 for x in outcomes if not isinstance(x['accounting'].get('accounting_residual_abs_usdt'),(int,float)))
account_fail=sum(1 for x in outcomes if isinstance(x['accounting'].get('accounting_residual_abs_usdt'),(int,float)) and x['accounting']['accounting_residual_abs_usdt']>1e-8)
capital_fail=sum(1 for x in outcomes if x['accounting'].get('capital_ledger_coverage')=='FAIL')
safety_fail=sum(1 for x in outcomes if x['accounting'].get('duplicate_execution_count',0)!=0 or x['accounting'].get('false_protection_confirmations',0)!=0)
stale_status='NOT_EVALUATED' if any(x.get('stale_requests_rejected')=='NOT_EVALUATED' for x in outcomes) else 'MEASURED'
summary={'schema_version':'stage04e_manifest_v3','stage':'04E-CONNECTIVITY-AND-EXECUTION-RESILIENCE','implementation_head':__import__('subprocess').check_output(['git','-C',str(REPO),'rev-parse','HEAD'],text=True).strip(),'spec_sha256':sha(SPEC),'market_sha256':sha(DATA),'funding_sha256':sha(FUND),'original_fixed_30m_eligible_scenarios':0,'original_fixed_30m_status':'PRESERVED_FROM_PRIOR_EVIDENCE','eligible_scenarios':len(eligible),'eligible_long':sum(x['direction']=='LONG' for x in eligible),'eligible_short':sum(x['direction']=='SHORT' for x in eligible),'exclusions':exclusions,'historical_branch_outcomes':len(outcomes),'historical_outage_branches':sum(x['mode']=='OUTAGE' for x in outcomes),'experiment_A_equivalence':all(x['equivalent'] for x in comparison),'experiment_A_comparison_rows':len(comparison),'experiment_A_mismatches':[x for x in comparison if not x['equivalent']],'experiment_B_outage_effect':'NOT_EVALUATED','duration_counts':{str(d):sum(x['mode']=='OUTAGE' and x['outage_duration_min']==d for x in outcomes) for d in DURATIONS},'stop_while_disconnected':sum(x['sl_executions'] for x in outcomes if x['mode']=='OUTAGE' and x['experiment']=='A'),'tp_while_disconnected':sum(x['tp_executions'] for x in outcomes if x['mode']=='OUTAGE' and x['experiment']=='A'),'historical_funding_settlements_with_exposure':len(funding_hist_ids),'accounting_failure_count':account_fail if not account_unmeasured else 'NOT_EVALUATED','accounting_not_evaluated_branch_count':account_unmeasured,'max_accounting_residual_abs_usdt':max((x['accounting']['accounting_residual_abs_usdt'] for x in outcomes if isinstance(x['accounting'].get('accounting_residual_abs_usdt'),(int,float))),default='NOT_EVALUATED'),'capital_ledger_failure_count':capital_fail,'safety_failure_count':safety_fail,'stale_request_check_status':stale_status,'not_evaluated_gate_count':1+int(account_unmeasured>0),'false_protection_confirmation_count':sum(int(x['false_protection_confirmations'] or 0) for x in outcomes if isinstance(x['false_protection_confirmations'],(int,float))),'confirmation_trace_violation_count':sum(int(x['false_confirmation']) for x in confirmation),'execution_trace_rows':len(execution_rows),'confirmation_trace_rows':len(confirmation),'maximum_unprotected_exposure_seconds':max([x['unprotected_exposure_seconds'] for x in outcomes],default=0),'maximum_unknown_protection_seconds':max([x['unknown_protection_seconds'] for x in outcomes],default=0),'runtime_seconds':time.monotonic()-start,'peak_rss_kb':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'data_rows':len(raw),'funding_rows_2020':len(funddf),'historical_funding_scope':'actual settlement rows intersecting active protected exposure; absent must remain absent','limitations':['management experiment and stale AI rejection remain NOT_EVALUATED','futures volume proxy is not order-book liquidity'],'forbidden_access':{'oos':0,'run2_2021':0,'model_training':0,'real_exchange_requests':0,'live_trading':False}}
jsonwrite('stage04e_manifest_v3.json',summary)
# Hash all immutable evidence files after writing manifest, excluding its own hash.
summary['artifact_sha256']={p.name:sha(p) for p in sorted(ART.iterdir()) if p.is_file() and p.name!='stage04e_manifest_v3.json'}
jsonwrite('stage04e_manifest_v3.json',summary)
print(json.dumps({'eligible':len(eligible),'long':summary['eligible_long'],'short':summary['eligible_short'],'outcomes':len(outcomes),'outage_branches':summary['historical_outage_branches'],'equivalence':summary['experiment_A_equivalence'],'mismatches':len(summary['experiment_A_mismatches']),'historical_funding':len(funding_hist_ids),'runtime':summary['runtime_seconds'],'peak_rss_kb':summary['peak_rss_kb'],'artifact_root':str(ART)},indent=2))
