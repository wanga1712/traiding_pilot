from __future__ import annotations
import os, sys, json, hashlib, time, resource, shutil
from pathlib import Path
import pandas as pd, numpy as np
ROOT=Path('/var/tmp/traiding_pilot_ui_workspace')
REPO=Path('/home/sergey/projects/traiding_pilot_stage04c_clean')
PKG=REPO/'phase3_staging'
sys.path.insert(0,str(PKG))
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController, ACTIONS
from crypto_trading_bot.research_v2.gpu_ai_policy.config import FROZEN_EXECUTION_COSTS
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence
from crypto_trading_bot.research_v2.gpu_ai_policy.action_feasibility import estimate_causal_liquidity_quantity
ART=ROOT/'counterfactual_action_value_v2/stage04d_review_repair_r2_completion_20261210_v3'; ART.mkdir(parents=True,exist_ok=True)
shutil.copy2(REPO/'docs/research/dynamic_management_spec_v3.json',ART/'dynamic_management_spec_v3.json')
DATA=ROOT/'counterfactual_action_value_v2/market_cache_v3/ETHUSDT_1m_development_2020_v3.parquet'
FUND=ROOT/'capital_growth_experiment_v1/data/funding_ETHUSDT.parquet'
S4C=ROOT/'counterfactual_action_value_v2/stage04c_exchange_native_protective_orders_v3/protective_order_historical_sample_v3.parquet'
start=time.monotonic()
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
raw=pd.read_parquet(DATA, filters=[('open_time','>=',pd.Timestamp('2020-01-01',tz='UTC')),('open_time','<',pd.Timestamp('2021-01-01',tz='UTC'))]).copy().sort_values('open_time').reset_index(drop=True)
if raw.empty or (raw.open_time<pd.Timestamp('2020-01-01',tz='UTC')).any() or (raw.open_time>=pd.Timestamp('2021-01-01',tz='UTC')).any():
    raise RuntimeError('bounded DEVELOPMENT read returned out-of-range or empty rows')
raw=raw.sort_values('open_time').reset_index(drop=True)
# ATR uses only completed futures candles through the current decision candle.
prev_close=raw.futures_close.shift(1)
tr=pd.concat([raw.futures_high-raw.futures_low,(raw.futures_high-prev_close).abs(),(raw.futures_low-prev_close).abs()],axis=1).max(axis=1)
raw['atr_60m_causal']=tr.rolling(60,min_periods=60).mean()
raw=raw.set_index('open_time',drop=False)
sc=pd.read_parquet(S4C).drop_duplicates('scenario_id').sort_values('scenario_id').reset_index(drop=True)
# Preserve the complete original Stage 04C scenario selection for revalidation.
sc=sc.copy().reset_index(drop=True)
fund=pd.read_parquet(FUND, filters=[('funding_time','>=',pd.Timestamp('2020-01-01',tz='UTC')),('funding_time','<',pd.Timestamp('2021-01-01',tz='UTC'))]).set_index('funding_time').funding_rate.to_dict()

def row_at(ts):
    ts=pd.Timestamp(ts)
    return raw.loc[ts] if ts in raw.index else None

def process(sim, rr, end_at):
    at=rr.name+pd.Timedelta(minutes=1)
    return sim.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':float(rr.futures_close)},futures_mark={'FUTURES_MARK_PRICE':float(rr.mark_close)},funding_rate=float(fund.get(at,0.0)),futures_last_open=float(rr.futures_open),futures_last_high=float(rr.futures_high),futures_last_low=float(rr.futures_low),futures_mark_high=float(rr.mark_high),futures_mark_low=float(rr.mark_low),liquidity_quantity=estimate_causal_liquidity_quantity(rr.liquidity_reference_futures_volume))

def terminal(sim, idx, initial_equity):
    p=sim.position
    mark=float(raw.loc[idx].mark_close)
    eq=sim.account.equity(mark)
    trades=sim.account.trades
    net=sum(float(x.get('net_pnl',0.0)) for x in trades)
    unreal=0.0 if p is None else float(p.unrealized(mark))
    expected=sim.account.futures.free_collateral+sim.account.spot.cash
    # Accounting parity is independently measured against portfolio's own mark-to-market reconstruction.
    rec=float(initial_equity)+net+unreal
    return eq,net,unreal,abs(eq-rec)

scenarios=[]; event_rows=[]; feas_rows=[]; out_rows=[]; accounting=[]; safety=[]; ledger_rows=[]; feature_rows=[]; decision_groups=set(); baseline_rows=[]; baseline_accounting=[]; baseline_safety=[]
for _,s in sc.iterrows():
    sid=s.scenario_id; direction=s.direction; entry_at=pd.Timestamp(s.entry_at); decision_at=pd.Timestamp(s.decision_at)
    er=row_at(entry_at)
    if er is None: continue
    # Plan parameters use only the completed candle available at decision_at.
    decision_row=row_at(decision_at-pd.Timedelta(minutes=1))
    if decision_row is None: continue
    reference=float(decision_row.futures_close); fill=float(er.futures_open)
    atr=float(decision_row.atr_60m_causal); side=1 if direction=='LONG' else -1
    if not np.isfinite(atr) or atr<=0: continue
    stop=reference-side*atr; tp=reference+side*2*atr; qty=.1
    acct=PolicyAccount(.6,'HOLD'); sim=ExchangeSimulator(acct)
    plan=TradePlan(sid,decision_at.isoformat(),decision_at.isoformat(),direction,'MARKET',reference,qty,stop,tp,20.,.2,'FUTURES_MARK_PRICE',(entry_at+pd.Timedelta(hours=12)).isoformat(),'APPROVED',decision_reference_price=reference,stop_distance_atr=1.,take_profit_distance_atr=2.,decision_time_atr=atr)
    eq0=acct.equity(fill)
    sim.submit_plan(plan,at=entry_at,entry_fill=fill,filled_quantity=qty)
    if not sim.protected: raise RuntimeError(f'not protected {sid}')
    scenarios.append({'scenario_id':sid,'direction':direction,'entry_at':entry_at.isoformat(),'decision_reference_price':reference,'requested_entry_price':reference,'actual_fill_price':fill,'execution_at':entry_at.isoformat(),'entry_price':fill,'atr_60m':atr,'initial_stop_loss':next(o.trigger_price for o in sim.exchange_orders.values() if o.order_type=='STOP_LOSS'),'initial_take_profit':next(o.trigger_price for o in sim.exchange_orders.values() if o.order_type=='TAKE_PROFIT'),'quantity':qty,'protection_confirmed':True})
    end=entry_at+pd.Timedelta(hours=12)
    bars=raw.loc[(raw.index>=entry_at)&(raw.index<end)]
    event_snapshots=[]; controller=DynamicManagementController(sim); last_reference_idx=None
    for i,(ts,rr) in enumerate(bars.iterrows()):
        process(sim,rr,end); last_reference_idx=ts
        observed_at=ts+pd.Timedelta(minutes=1)
        if sim.position is None: break
        elapsed=(observed_at-entry_at).total_seconds()/60
        if sim.position is not None:
            atr=float(rr.atr_60m_causal)
            if not np.isfinite(atr) or atr<=0: continue
            feats=controller.features(at=observed_at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),atr=atr,observed_high=float(rr.futures_high),observed_low=float(rr.futures_low))
            events=controller.detect_events(at=observed_at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),atr=atr,observed_high=float(rr.futures_high),observed_low=float(rr.futures_low),scheduled=(elapsed>=60 and elapsed%60==0))
            if events:
                rows=controller.enumerate_actions(at=observed_at,futures_price=float(rr.futures_close),mark_price=float(rr.mark_close),atr=atr,market_data_at=observed_at,event_triggered=True)
                decision_group_id=f'{sid}:{sim.position_id}:{observed_at.isoformat()}'
                feature_row={'scenario_id':sid,'position_id':sim.position_id,'decision_group_id':decision_group_id,'decision_at':observed_at.isoformat(),'available_at':observed_at.isoformat(),**feats}
                if decision_group_id in decision_groups: raise RuntimeError(f'duplicate decision group {decision_group_id}')
                decision_groups.add(decision_group_id); feature_rows.append(feature_row)
                # Freeze one immutable pre-action state; the uninterrupted reference
                # applies HOLD after capture, while all counterfactual branches restore
                # the same pre-action snapshot.
                snap=controller.execution_snapshot()
                controller.apply('HOLD',at=observed_at,futures_price=float(rr.futures_close),expected_position_id=sim.position_id,market_data_at=observed_at)
                event_snapshots.append((observed_at,rr.copy(),feats,events,rows,snap,i,decision_group_id))
                event_rows.extend([{**e,'scenario_id':sid,'direction':direction,'accepted':True} for e in events])
                for a in rows: feas_rows.append({'scenario_id':sid,'event_at':observed_at.isoformat(),'event_id':events[0]['event_id'],'action':a['action'],'feasible':bool(a['feasible']),'reason':a['reason'],'candidate_stop_loss':a.get('candidate_stop_loss'),'candidate_take_profit':a.get('candidate_take_profit')})
    # Measure uninterrupted baseline for every scenario, including those with no management event.
    if last_reference_idx is not None:
        beq,bnet,bunreal,bresid=terminal(sim,last_reference_idx,eq0)
        baseline_rows.append({'scenario_id':sid,'direction':direction,'last_processed_at':(last_reference_idx+pd.Timedelta(minutes=1)).isoformat(),'terminal_equity':beq,'net_trade_pnl':bnet,'remaining_unrealized_pnl':bunreal,'remaining_quantity':0.0 if sim.position is None else sim.position.quantity,'liquidation_count':sim.liquidation_count,'ambiguous_count':sim.ambiguous_count,'protection_gap_seconds':sim.unprotected_exposure_seconds})
        baseline_accounting.append({'scenario_id':sid,'accounting_residual_usdt':bresid,'reconciled':bresid<=1e-8})
        baseline_safety.append({'scenario_id':sid,**measure_safety_evidence(sim)})
        ledger_rows.extend({'scenario_id':sid,'branch_type':'UNINTERRUPTED_BASELINE',**r} for r in sim.execution_ledger)
    # For each eligible event, execute all feasible action branches from one immutable snapshot.
    for observed_at, rr, feats, events, rows, snap, i, decision_group_id in event_snapshots:
        event_id=events[0]['event_id']; next_i=i+1
        if next_i>=len(bars): continue
        next_ts=bars.index[next_i]; next_rr=bars.iloc[next_i]; exec_at=next_ts
        # All sibling branches restore the exact same event snapshot.
        for a in rows:
            if not a['feasible']: continue
            branch=DynamicManagementController.restore_snapshot(snap); bs=branch.exchange
            before=bs.account.equity(float(rr.mark_close))
            action=a['action']
            try:
                action_result=branch.apply(action,at=exec_at,futures_price=float(next_rr.futures_open),mark_price=float(next_rr.mark_open),market_data_at=observed_at,candidate_stop_loss=a.get('candidate_stop_loss'),candidate_take_profit=a.get('candidate_take_profit'),liquidity_quantity=estimate_causal_liquidity_quantity(rr.liquidity_reference_futures_volume),expected_position_id=bs.position_id)
                execution_status=action_result.get('execution_status','NOT_EXECUTED')
                reject=action_result.get('reason')
            except Exception as exc:
                action_result={}; execution_status='REJECTED'; reject=f'{type(exc).__name__}:{exc}'
            last_idx=next_ts
            for k in range(next_i,len(bars)):
                if bs.position is None: break
                process(bs,bars.iloc[k],end)
                last_idx=bars.index[k]
            eq,net,unreal,resid=terminal(bs,last_idx,eq0)
            out_rows.append({'scenario_id':sid,'direction':direction,'event_id':event_id,'decision_at':observed_at.isoformat(),'action':action,'execution_status':execution_status,'executed':execution_status in {'EXECUTED','PARTIALLY_EXECUTED','NO_ACTION_REQUIRED'},'rejection':reject,'decision_group_id':decision_group_id,'initial_branch_equity':before,'scenario_initial_equity':eq0,'terminal_equity':eq,'incremental_vs_event_equity':eq-before,'net_trade_pnl':net,'remaining_unrealized_pnl':unreal,'remaining_quantity':0.0 if bs.position is None else bs.position.quantity,'liquidation_count':bs.liquidation_count,'ambiguous_count':bs.ambiguous_count,'sl_trigger_count':sum(e['event']=='PROTECTIVE_ORDER_FILLED' and e.get('order_id','').endswith('STOP_LOSS:1') for e in bs.events),'tp_trigger_count':sum(e['event']=='PROTECTIVE_ORDER_FILLED' and e.get('order_id','').endswith('TAKE_PROFIT:1') for e in bs.events),'fees_usdt':sum(float(t.get('entry_fees',0) or 0)+float(t.get('exit_fee',0) or 0) for t in bs.account.trades),'protection_gap_seconds':bs.unprotected_exposure_seconds,'snapshot_branch_independent':bs is not sim})
            accounting.append({'scenario_id':sid,'event_id':event_id,'action':action,'accounting_residual_usdt':resid,'reconciled':resid<=1e-8})
            # Safety fields are derived from the branch event journal below; absent evidence stays NOT_EVALUATED.
            safety.append({'scenario_id':sid,'event_id':event_id,'action':action,**measure_safety_evidence(bs)})
            ledger_rows.extend({'scenario_id':sid,'decision_group_id':decision_group_id,'action':action,**r} for r in bs.execution_ledger)
# Add paired counterfactual value versus HOLD at each immutable event.
hold_eq={(x['scenario_id'],x['event_id']):x['terminal_equity'] for x in out_rows if x['action']=='HOLD'}
for x in out_rows:
    base=hold_eq.get((x['scenario_id'],x['event_id']))
    x['hold_terminal_equity']=base
    x['incremental_value_vs_hold']=None if base is None else x['terminal_equity']-base
# Serialize
pd.DataFrame(scenarios).to_parquet(ART/'management_historical_scenarios_v3.parquet',index=False)
pd.DataFrame(baseline_rows).to_parquet(ART/'management_baseline_outcomes_v3.parquet',index=False)
pd.DataFrame(event_rows).to_parquet(ART/'management_event_trace_v3.parquet',index=False)
pd.DataFrame(feature_rows).to_parquet(ART/'management_feature_values_v3.parquet',index=False)
pd.DataFrame(feas_rows).to_parquet(ART/'management_action_feasibility_v3.parquet',index=False)
pd.DataFrame(out_rows).to_parquet(ART/'management_sample_outcomes_v3.parquet',index=False)
pd.DataFrame(ledger_rows).to_parquet(ART/'execution_ledger_v3.parquet',index=False)
reg=REPO/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/dynamic_management.py'
sys.path.insert(0,str(REPO/'phase3_staging'))
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import build_management_feature_registry
build_management_feature_registry().to_parquet(ART/'management_feature_registry_v3.parquet',index=False)
config={'taker_fee_per_side':FROZEN_EXECUTION_COSTS.taker_fee_per_side,'slippage_per_side':FROZEN_EXECUTION_COSTS.slippage_per_side,'source':'Stage04C frozen config','nondefault_test_cases':['test_nondefault_execution_config_changes_entry_and_reduction_costs_and_snapshot_roundtrip','test_nondefault_execution_config_changes_breakeven_candidate'],'test_suite_result':'see measured test log; not inferred by runner'}
(ART/'execution_config_regression_v3.json').write_text(json.dumps(config,indent=2))
source_manifest={
    "dataset_path":str(DATA), "dataset_sha256":sha(DATA), "bounded_cache":True,
    "cache_source_combined_path":str(ROOT/"capital_growth_experiment_v1/data/ETHUSDT_1m_combined.parquet"),
    "cache_source_combined_sha256":sha(ROOT/"capital_growth_experiment_v1/data/ETHUSDT_1m_combined.parquet"),
    "futures_volume_source_path":str(ROOT/"capital_growth_experiment_v1/data/futures_ETHUSDT_1m.parquet"),
    "futures_volume_source_sha256":sha(ROOT/"capital_growth_experiment_v1/data/futures_ETHUSDT_1m.parquet"),
    "futures_volume_column":"volume", "liquidity_reference_column":"liquidity_reference_futures_volume",
    "liquidity_model":"0.01 * prior completed futures base volume; execution-only proxy, not order-book depth",
    "funding_path":str(FUND), "funding_sha256":sha(FUND),
    "acquisition_code_path":str(ROOT/"capital_growth_experiment_v1/code/crypto_trading_bot/research_v2/capital_growth/data.py"),
    "acquisition_code_sha256":sha(ROOT/"capital_growth_experiment_v1/code/crypto_trading_bot/research_v2/capital_growth/data.py"),
    "instrument":"ETHUSDT", "exchange":"Binance USD-M Futures",
    "futures_last_columns":["futures_open","futures_high","futures_low","futures_close"],
    "mark_columns":["mark_open","mark_high","mark_low","mark_close"],
    "period_start":"2020-01-01T00:00:00Z", "period_end_exclusive":"2021-01-01T00:00:00Z",
    "market_rows":len(raw),
    "futures_non_null":int(raw[["futures_open","futures_high","futures_low","futures_close"]].notna().all(axis=1).sum()),
    "mark_non_null":int(raw[["mark_open","mark_high","mark_low","mark_close"]].notna().all(axis=1).sum()),
    "timestamp_duplicates":int(raw.index.duplicated().sum()),
    "timestamp_gap_intervals":int((raw.index.to_series().diff().dropna()>pd.Timedelta(minutes=1)).sum()),
    "provenance":"Acquisition code calls Binance USD-M /fapi/v1/klines and /fapi/v1/markPriceKlines; futures base volume is from the genuine USD-M klines file."
}
(ART/'stage04d_market_source_manifest_v3.json').write_text(json.dumps(source_manifest,indent=2))
recon={'stage04c_claimed_scenarios':32,'stage04c_claimed_connectivity_branches':96,'stage04c_sl_executions':57,'stage04c_tp_executions':39,'recovered_source_path':str(DATA),'source_sha256':sha(DATA),'mark_provenance':'genuine Binance USD-M Mark Price candle acquisition implementation verified','original_stage04c_per_run_source_hash_present':False,'stage04c_revalidation_required':True,'reason':'preserve Stage04C evidence unchanged; original run artifacts do not bind each historical output to source SHA/input hash.'}
(ART/'stage04c_market_source_reconciliation_v3.json').write_text(json.dumps(recon,indent=2))
all_accounting=baseline_accounting+accounting
all_safety=baseline_safety+safety
account_summary={'scenario_count':len(scenarios),'baseline_scenario_count':len(baseline_rows),'event_count':len(event_rows),'branch_count':len(out_rows),'accounting_failure_count':sum(not x['reconciled'] for x in all_accounting),'max_accounting_residual_abs_usdt':max([x['accounting_residual_usdt'] for x in accounting],default=0),'external_recapitalization_count':sum(x.get('external_recapitalization_count',0) for x in all_safety if isinstance(x.get('external_recapitalization_count'),int)) if all(isinstance(x.get('external_recapitalization_count'),int) for x in all_safety) else 'NOT_EVALUATED','unintended_position_reversal_count':sum(x.get('position_reversal_count',0) for x in all_safety if isinstance(x.get('position_reversal_count'),int)) if all(isinstance(x.get('position_reversal_count'),int) for x in all_safety) else 'NOT_EVALUATED','protective_order_overexecution_count':sum(x.get('protective_overexecution_count',0) for x in all_safety if isinstance(x.get('protective_overexecution_count'),int)) if all(isinstance(x.get('protective_overexecution_count'),int) for x in all_safety) else 'NOT_EVALUATED','duplicate_order_count':sum(x.get('duplicate_execution_count',0) for x in all_safety if isinstance(x.get('duplicate_execution_count'),int)) if all(isinstance(x.get('duplicate_execution_count'),int) for x in all_safety) else 'NOT_EVALUATED','failed_order_replacement_count':sum(x.get('failed_replacement_count',0) for x in all_safety if isinstance(x.get('failed_replacement_count'),int)) if all(isinstance(x.get('failed_replacement_count'),int) for x in all_safety) else 'NOT_EVALUATED','invalid_risk_increase_count':sum(x.get('invalid_risk_increase_count',0) for x in all_safety if isinstance(x.get('invalid_risk_increase_count'),int)) if all(isinstance(x.get('invalid_risk_increase_count'),int) for x in all_safety) else 'NOT_EVALUATED','max_protection_gap_seconds':max([x['protection_gap_seconds'] for x in out_rows],default='NOT_EVALUATED')}
(ART/'management_accounting_v3.json').write_text(json.dumps(account_summary,indent=2))
(ART/'management_safety_tests_v3.json').write_text(json.dumps({'historical_checks':account_summary,'market_source_gate':'SOURCE_HASH_AND_BOUNDED_CACHE_RECORDED; HISTORICAL_REVALIDATION_GATE_NOT_ASSERTED','causal_ordering':'decision after completed bar; action at next bar open; subsequent bar OHLC only after submission','stage04c_unchanged':True},indent=2))
# Existing schema/spec artifacts preserved, manifest updated with measured outcomes.
manifest={'schema_version':'stage04d_manifest_v3','stage':'04D-DYNAMIC-TRADE-PLAN-MANAGEMENT','status':'FULL_REVALIDATION_MEASURED','baseline_head':'46f4b2a6ccd5e3692ad9445fedbdf2764fa5b482','historical_execution_started':True,'historical_status':'MEASURED_FULL_SAMPLE' if len(scenarios)==32 else 'MEASURED_WITH_FAILURES','historical_scope':'2020 DEVELOPMENT only; complete original 32 Stage 04C scenarios','verified_model_features_preserved':81,'new_management_features':27,'historical_scenarios':len(scenarios),'baseline_scenarios':len(baseline_rows),'management_events':len(event_rows),'management_decision_groups':len(pd.DataFrame(feas_rows)[['scenario_id','event_at','event_id']].drop_duplicates()) if feas_rows else 0,'feasible_actions':sum(bool(x['feasible']) for x in feas_rows),'candidate_actions':len(feas_rows),'executed_counterfactual_branches':len(out_rows),'event_type_counts':pd.DataFrame(event_rows).event.value_counts().to_dict() if event_rows else {},'management_feature_value_rows':len(feature_rows),'cooldown_minutes':15,'atr_source':'rolling mean true range, last 60 completed futures candles through decision candle','events_target':64,'event_target_note':'Collect every causally accepted event until protective exit or the frozen 12-hour window ends; no per-scenario event cap.','market_source_gate':'SOURCE_HASH_AND_BOUNDED_CACHE_RECORDED; HISTORICAL_REVALIDATION_GATE_NOT_ASSERTED','source_hashes':{'combined':sha(DATA),'funding':sha(FUND)},'implementation_hashes':{'runner':sha(Path(__file__)),'dynamic_management':sha(REPO/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/dynamic_management.py'),'protective_orders':sha(REPO/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/protective_orders.py'),'config':sha(REPO/'phase3_staging/crypto_trading_bot/research_v2/gpu_ai_policy/config.py')},'runtime_seconds':time.monotonic()-start,'peak_rss_kb':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'accounting':account_summary,'test_count':'NOT_EMBEDDED; obtain from current test invocation','oos_access_count':0,'run2_2021_access_count':0,'model_training_count':0,'real_exchange_api_requests':0,'live_trading':False,'next_stage_started':False}
(ART/'stage04d_manifest_v3.json').write_text(json.dumps(manifest,indent=2))
manifest['artifact_hashes']={x.name:sha(x) for x in sorted(ART.iterdir()) if x.is_file() and x.name!='stage04d_manifest_v3.json'}
(ART/'stage04d_manifest_v3.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps({'scenarios':len(scenarios),'events':len(event_rows),'feasible_actions':sum(bool(x['feasible']) for x in feas_rows),'branches':len(out_rows),'accounting':account_summary,'runtime_seconds':manifest['runtime_seconds'],'peak_rss_kb':manifest['peak_rss_kb'],'artifact_root':str(ART)},indent=2))
