from __future__ import annotations
import gzip, hashlib, json, os, time, signal
from pathlib import Path
import pandas as pd

PROJECT=Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
ROOT=Path(os.environ['STAGE04F_MANAGEMENT_ENUM_ROOT'])
OUT=Path(os.environ.get('STAGE04F_MANAGEMENT_OUT_ROOT',str(ROOT/'management_pilot_outcomes_v3')))
if not (ROOT/'management_population_manifest_v3.json').exists(): raise SystemExit('population manifest missing')
OUT.mkdir(parents=True,exist_ok=True)
CHECK=OUT/'checkpoints'; CHECK.mkdir(exist_ok=True)
EVENTS=ROOT/'management_population_events_v3.jsonl'
MANIFEST=json.loads((ROOT/'management_population_manifest_v3.json').read_text())

def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha_file(p): return sha_bytes(Path(p).read_bytes())
def decode(v,key=None):
    if isinstance(v,dict):
        if set(v)=={'__utc_timestamp__'}: return pd.Timestamp(v['__utc_timestamp__'])
        return {k:decode(x,k) for k,x in v.items()}
    if isinstance(v,list):
        xs=[decode(x,key) for x in v]
        if key in {'seen_event_ids','seen_client_order_ids','processed_market_event_ids','processed_funding_settlement_ids'}: return set(xs)
        return xs
    return v

def canonical_hash(obj): return sha_bytes(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False,default=lambda x: {'__utc_timestamp__':x.isoformat()} if isinstance(x,pd.Timestamp) else x).encode())

os.chdir(PROJECT)
import sys
sys.path.insert(0,str(PROJECT/'phase3_staging'))
sys.path.insert(0,str(PROJECT/'phase3_staging/scripts'))
import run_stage04f_pilot_v3 as g
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController, ACTIONS
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator
from crypto_trading_bot.research_v2.gpu_ai_policy.portfolio_snapshot import execution_state_sha256
from crypto_trading_bot.research_v2.gpu_ai_policy.config import ExecutionCostConfig
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController

raw,funding,_=g.hrs._load(); raw=g.attach_verified_futures_liquidity(raw)
MARKET_COLUMNS=('open_time','liquidity_reference_futures_volume','futures_close','mark_close','spot_close','futures_open','futures_high','futures_low','mark_high','mark_low')
market_arrays={name:raw[name].to_numpy(copy=True) for name in MARKET_COLUMNS}
for _array in market_arrays.values(): _array.setflags(write=False)
raw_by_open={pd.Timestamp(r.open_time):r for r in raw.itertuples(index=False)}
cursor_by_open={pd.Timestamp(t):i for i,t in enumerate(raw.open_time)}
contract_sha=sha_file(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/dataset_specification_v3.json')
action_sha=sha_file(PROJECT/'docs/research/stage04f_protected_trade_plan_dataset_v3/management_action_schema_v3.json')
source_script_sha=sha_file(PROJECT/'phase3_staging/scripts/run_stage04f_management_outcomes_v3.py')
started=time.monotonic(); total=0; reused=0; residual_max=0.; market_event_calls=0; action_counts={a:0 for a in ACTIONS}; failure_counts={}
event_log_sha=sha_file(EVENTS)

class PauseRequested(Exception): pass

pause_requested=False
def _request_pause(signum, frame):
    global pause_requested
    pause_requested=True
signal.signal(signal.SIGTERM,_request_pause)
signal.signal(signal.SIGINT,_request_pause)

def outcome_rows(record,snapshot):
    global market_event_calls
    decision=pd.Timestamp(record['decision_at'])
    prev=raw_by_open.get(decision-pd.Timedelta(minutes=1))
    if prev is None: raise RuntimeError(f'missing decision bar {decision}')
    fwd=raw_by_open.get(decision)
    if fwd is None: raise RuntimeError(f'missing forward bar {decision}')
    feas_rows=record.get('action_feasibility')
    if feas_rows is None: feas_rows=json.loads(record['action_feasibility_json'])
    feas={x['action']:x for x in feas_rows}
    horizon_minutes={24:1440,72:4320,168:10080}
    rows=[]; terminal_by_action={}; ledger_by_action={}; rejected_actions=[]
    for action in ACTIONS:
        entry=feas.get(action,{'action':action,'feasible':False,'reason':'NOT_ENUMERATED'})
        feasible=bool(entry.get('feasible',False))
        if action!='HOLD' and not feasible:
            action_counts[action]+=1
            terminal_by_action[action]={}
            rejected_actions.append((action,entry.get('reason')))
            continue
        branch=DynamicManagementController.restore_snapshot(decode(snapshot))
        ex=branch.exchange
        original_hash=canonical_hash(snapshot)
        current_equity=float(ex.account.equity(float(prev.mark_close),float(prev.spot_close)))
        action_time=decision+pd.Timedelta(minutes=1)
        market_price=float(prev.futures_close); mark_price=float(prev.mark_close)
        liquidity=g.estimate_causal_liquidity_quantity(float(prev.liquidity_reference_futures_volume) if pd.notna(prev.liquidity_reference_futures_volume) else 0.)
        params={'expected_position_id':record['position_id'],'market_data_at':decision,'futures_price':market_price,'mark_price':mark_price,'liquidity_quantity':liquidity}
        if action=='HOLD': params.pop('expected_position_id'); params.pop('market_data_at')
        else:
            if entry.get('candidate_stop_loss') is not None: params['candidate_stop_loss']=float(entry['candidate_stop_loss'])
            if entry.get('candidate_take_profit') is not None: params['candidate_take_profit']=float(entry['candidate_take_profit'])
        execution=branch.apply(action,at=action_time,**params)
        if canonical_hash(snapshot)!=original_hash: raise AssertionError('counterfactual branch mutated source snapshot')
        status=str(execution.get('execution_status','NO_ACTION_REQUIRED'))
        action_counts[action]+=1
        terminals={}; ledger=ex.execution_ledger
        if decision not in cursor_by_open: raise RuntimeError(f'decision cursor not unique {decision}')
        start=cursor_by_open[decision]; end=start+168*60
        split_end=pd.Timestamp({'TRAIN':'2020-07-01T00:00:00Z','DEVELOPMENT_VALIDATION':'2021-01-01T00:00:00Z'}[record['split']])
        if decision+pd.Timedelta(hours=168)>split_end or end>len(raw): raise RuntimeError(f'incomplete or cross-split 168h target window {decision} split={record["split"]}')
        wanted={24:24*60,72:72*60,168:168*60}; done=set()
        for offset in range(168*60):
            if pause_requested: raise PauseRequested()
            idx=start+offset
            open_time=market_arrays['open_time'][idx]
            at=pd.Timestamp(open_time)+pd.Timedelta(minutes=1)
            futures_close=float(market_arrays['futures_close'][idx]); mark_close=float(market_arrays['mark_close'][idx]); spot_close=float(market_arrays['spot_close'][idx])
            if branch.exchange.position is not None:
                market_event_calls+=1
                vol=float(market_arrays['liquidity_reference_futures_volume'][idx]) if pd.notna(market_arrays['liquidity_reference_futures_volume'][idx]) else 0.
                branch.exchange.process_minute(at=at,futures_last={'FUTURES_LAST_PRICE':futures_close},futures_mark={'FUTURES_MARK_PRICE':mark_close},spot={'SPOT_PRICE':spot_close},funding_rate=float(funding.get(at,0.)),funding_settlement_id=f'binance-usdm-ethusdt:{at.isoformat()}' if at in funding else None,market_event_id=f'binance-usdm-ethusdt-1m:{at.isoformat()}',futures_last_open=float(market_arrays['futures_open'][idx]),futures_last_high=float(market_arrays['futures_high'][idx]),futures_last_low=float(market_arrays['futures_low'][idx]),futures_mark_high=float(market_arrays['mark_high'][idx]),futures_mark_low=float(market_arrays['mark_low'][idx]),liquidity_quantity=g.estimate_causal_liquidity_quantity(vol))
                branch.exchange.account.risk_metrics(mark_close,spot_close)
            minute=offset+1
            if minute in wanted.values():
                h=next(h for h,n in wanted.items() if n==minute)
                terminals[h]=float(branch.exchange.account.equity(mark_close,spot_close)); done.add(h)
            if len(done)==3: break
        if len(done)!=3: raise RuntimeError('missing horizon terminals')
        residual=max((abs(float(e.get('capital_delta_residual') or 0.)) for e in ledger),default=0.)
        for h,terminal in terminals.items():
            rows.append({'management_state_id':record['management_state_id'],'parent_state_id':record['parent_state_id'],'candidate_id':record['candidate_id'],'position_id':record['position_id'],'decision_at':record['decision_at'],'split':record['split'],'allocation_spot_fraction':record['allocation_spot_fraction'],'direction':record['direction'],'action':action,'action_feasible':True,'feasibility_reason':entry.get('reason'),'execution_status':status,'horizon_hours':h,'initial_group_equity':current_equity,'action_terminal_equity':terminal,'baseline_terminal_equity':None,'action_value_bps':None,'accounting_residual_usdt':residual,'source_snapshot_sha256':record['execution_snapshot_sha256'],'liquidated':any(e.get('event_type')=='LIQUIDATION_EXECUTED' for e in ledger),'position_open_at_horizon':bool(branch.exchange.position is not None)})
        terminal_by_action[action]=terminals; ledger_by_action[action]=residual
    baseline=terminal_by_action.get('HOLD',{})
    hold_equity=next(float(r['initial_group_equity']) for r in rows if r['action']=='HOLD')
    for action,reason in rejected_actions:
        for h in horizon_minutes:
            rows.append({'management_state_id':record['management_state_id'],'parent_state_id':record['parent_state_id'],'candidate_id':record['candidate_id'],'position_id':record['position_id'],'decision_at':record['decision_at'],'split':record['split'],'allocation_spot_fraction':record['allocation_spot_fraction'],'direction':record['direction'],'action':action,'action_feasible':False,'feasibility_reason':reason,'execution_status':'REJECTED','horizon_hours':h,'initial_group_equity':hold_equity,'action_terminal_equity':baseline[h],'baseline_terminal_equity':baseline[h],'action_value_bps':0.,'accounting_residual_usdt':0.,'source_snapshot_sha256':record['execution_snapshot_sha256']})
    for row in rows:
        h=row['horizon_hours']
        row['baseline_terminal_equity']=baseline[h]
        if row['action']=='HOLD' or not row['action_feasible']: row['action_value_bps']=0.
        else: row['action_value_bps']=10000*(float(row['action_terminal_equity'])-float(baseline[h]))/float(row['initial_group_equity'])
    return rows

event_limit=int(os.environ.get('STAGE04F_MANAGEMENT_MAX_EVENTS','0'))
selected_state_ids=set(filter(None,os.environ.get('STAGE04F_MANAGEMENT_STATE_IDS','').split(',')))
shard_count=int(os.environ.get('STAGE04F_MANAGEMENT_SHARD_COUNT','1')); shard_index=int(os.environ.get('STAGE04F_MANAGEMENT_SHARD_INDEX','0'))
if shard_count<1 or shard_index<0 or shard_index>=shard_count: raise SystemExit('invalid worker shard configuration')
for event_index,line in enumerate(EVENTS.open(encoding='utf-8')):
    if os.environ.get('STAGE04F_MANAGEMENT_ASSEMBLE_ONLY')=='1': break
    if pause_requested: break
    if event_limit and event_index>=event_limit: break
    if event_index%shard_count!=shard_index: continue
    record=json.loads(line)
    if selected_state_ids and record['management_state_id'] not in selected_state_ids: continue
    snap_path=ROOT/'management_snapshots_v3'/f"{record['execution_snapshot_sha256']}.json.gz"
    compressed=snap_path.read_bytes()
    snapshot_payload=gzip.decompress(compressed)
    if sha_bytes(snapshot_payload)!=record['execution_snapshot_sha256']: raise RuntimeError('content-addressed snapshot hash mismatch')
    snapshot=json.loads(snapshot_payload)
    identity={'state_id':record['management_state_id'],'snapshot_sha256':record['execution_snapshot_sha256'],'event_manifest_sha256':event_log_sha,'spec_sha256':contract_sha,'actions_sha256':action_sha,'generator_sha256':source_script_sha}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    dest=CHECK/f'{key}.parquet'; meta=CHECK/f'{key}.json'
    if dest.exists() and meta.exists():
        m=json.loads(meta.read_text())
        if m.get('identity')!=identity or m.get('sha256')!=sha_file(dest): raise RuntimeError(f'checkpoint integrity mismatch {dest.name}')
        reused+=1; continue
    try: rows=outcome_rows(record,snapshot)
    except PauseRequested: break
    frame=pd.DataFrame(rows)
    tmp=dest.with_suffix('.partial.parquet'); frame.to_parquet(tmp,index=False,compression='zstd'); tmp.replace(dest)
    meta_tmp=meta.with_suffix('.partial.json'); meta_tmp.write_text(json.dumps({'identity':identity,'sha256':sha_file(dest),'row_count':len(frame)},sort_keys=True,indent=2)+'\n'); meta_tmp.replace(meta)
    total+=len(frame); residual_max=max(residual_max,max((float(x.get('accounting_residual_usdt') or 0.) for x in rows),default=0.))
    print('OUTCOME_PROGRESS',total,reused,round(time.monotonic()-started,1),flush=True)

if pause_requested:
    print('OUTCOME_PAUSED',total,reused,round(time.monotonic()-started,1),flush=True)
    raise SystemExit(75)
if os.environ.get('STAGE04F_MANAGEMENT_SKIP_ASSEMBLY')=='1':
    print('SHARD_COMPLETE',total,reused,round(time.monotonic()-started,1),flush=True)
    raise SystemExit(0)
parts=sorted(p for p in CHECK.glob('*.parquet') if not p.name.endswith('.partial.parquet'))
if not parts: raise RuntimeError('no outcome parts')
import pyarrow.parquet as pq
out_path=OUT/'management_outcomes_v3.parquet'
tmp_out=OUT/'management_outcomes_v3.partial.parquet'
writer=None; n=0
for p in parts:
    tab=pq.read_table(p)
    if writer is None: writer=pq.ParquetWriter(tmp_out,tab.schema,compression='zstd')
    writer.write_table(tab); n+=tab.num_rows
if writer: writer.close()
tmp_out.replace(out_path)
all_rows=pd.read_parquet(out_path)
key_cols=['management_state_id','action','horizon_hours']
if all_rows.duplicated(key_cols).any(): raise RuntimeError('duplicate management outcome keys')
expected_rows=len(parts)*len(ACTIONS)*3
if len(all_rows)!=expected_rows: raise RuntimeError(f'missing outcomes: expected={expected_rows} actual={len(all_rows)}')
residual_max=float(all_rows.accounting_residual_usdt.abs().max())
if residual_max>1e-8: raise RuntimeError(f'accounting gate failed: {residual_max}')
full_action_counts=all_rows.groupby(['action','execution_status']).size().to_dict()
manifest={'stage':'STAGE04F_MANAGEMENT_PILOT_OUTCOMES_V3','status':'PILOT_OUTCOMES_COMPLETE' if not event_limit else 'SMOKE_OUTCOMES_PARTIAL','event_manifest_sha256':sha_file(ROOT/'management_population_manifest_v3.json'),'events_sha256':event_log_sha,'specification_sha256':contract_sha,'action_schema_sha256':action_sha,'generator_sha256':source_script_sha,'outcomes_sha256':sha_file(out_path),'outcome_rows':n,'event_states':len(parts),'resumed_state_checkpoints':reused,'worker_shard_count':shard_count,'worker_shard_index':shard_index,'new_rows_this_run':total,'max_accounting_residual_usdt':residual_max,'action_status_counts':{f'{a}:{st}':int(n) for (a,st),n in full_action_counts.items()},'duplicate_rows':int(all_rows.duplicated(key_cols).sum()),'missing_rows':int(expected_rows-len(all_rows)),'elapsed_seconds':time.monotonic()-started,'market_event_calls':market_event_calls,'checkpoint_integrity':'PASS'}
(OUT/'management_pilot_manifest_v3.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print('MANAGEMENT_PILOT_RESULT',json.dumps(manifest,sort_keys=True),flush=True)
