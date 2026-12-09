from __future__ import annotations

"""2020 historical restore-parity scale runner; sample selection is pre-outcome."""
import copy, hashlib, json, math, os, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .single_historical_proof import MARKET, FUNDING, _add_indicators, _choose, _advance
from .portfolio_snapshot import (capture_execution_state, serialize_execution_state,
    deserialize_execution_state, restore_execution_state, JOURNAL_FIELDS)
from .replay_state import read_development_parquet, DEVELOPMENT_START, DEVELOPMENT_END, assert_development_only
from .backtest import PolicyAccount
from .config import TAKER_FEE_PER_SIDE, SLIPPAGE_PER_SIDE

OUT = Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')
HORIZON_MINUTES = 1440
MAX_WORKERS = 6
ABS_TOL = 1e-8
SELECTION_SPEC = {
    'controller': 'SMA_BASELINE', 'decision_clock': '1H', 'horizon_minutes': 1440,
    'target_category_quotas': {'FLAT': 64, 'PRIMARY_LONG': 96, 'PRIMARY_SHORT': 96},
    'selection_inputs': ['category','calendar_month','position_age_hours','margin_utilization','unrealized_pnl_sign','risk_cycle_drawdown_fraction'],
    'forbidden_selection_inputs': ['future_returns','branch_outcomes','terminal_equity','MFE','MAE','liquidation_after_snapshot'],
    'method': 'Cap category quotas by available contiguous-window candidate count; redistribute shortages in fixed category order FLAT, PRIMARY_LONG, PRIMARY_SHORT until 256 or exhaustion. Within each category distribute quota over represented months proportional to candidate count using largest remainders, then deterministic round-robin over decision-time strata (age, margin, unrealized sign, drawdown), with timestamp order as tie-breaker.'
}

def _hash(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def _load(market_path=MARKET, funding_path=FUNDING):
    f=read_development_parquet(market_path,time_column='open_time')
    if f.empty: raise ValueError('no permitted market rows')
    f['open_time']=pd.to_datetime(f.open_time,utc=True)
    # decision_at is the close of each one-minute bar; exclude the bar closing at 2021-01-01.
    f=f.loc[f.open_time+pd.Timedelta(minutes=1)<DEVELOPMENT_END].sort_values('open_time').reset_index(drop=True)
    need=['open','high','low','close','volume','futures_open','futures_high','futures_low','futures_close','mark_open','mark_high','mark_low','mark_close']
    if any(c not in f for c in need): raise ValueError(f'missing distinct spot/futures/mark stream: {set(need)-set(f.columns)}')
    if f.open_time.duplicated().any() or not f.open_time.is_monotonic_increasing: raise ValueError('market timestamps are not unique/chronological')
    for c in need:
        if f[c].isna().any(): raise ValueError(f'missing market price in {c}; no substitution permitted')
    f=f.rename(columns={'open':'spot_open','close':'spot_close'})
    f=_add_indicators(f)
    fund=read_development_parquet(funding_path,time_column='funding_time')
    fund['funding_time']=pd.to_datetime(fund.funding_time,utc=True)
    if fund.funding_time.duplicated().any() or not fund.funding_time.is_monotonic_increasing: raise ValueError('funding timestamps not unique/ordered')
    if 'funding_rate' not in fund: raise ValueError('funding_rate missing')
    funding=dict(zip(fund.funding_time, fund.funding_rate.astype(float)))
    assert_development_only(f.open_time)
    if f.decision_at.max()>=DEVELOPMENT_END: raise ValueError('decision outside DEVELOPMENT boundary')
    # Fully complete 24h windows only; require every minute event and exact timestamp continuity.
    ts=f.open_time
    contiguous=np.zeros(len(f),dtype=bool)
    if len(f)>HORIZON_MINUTES:
        bad=(ts.diff().iloc[1:].to_numpy()!=np.timedelta64(60,'s'))
        # prefix sum lets candidate i verify all i+1..i+1440 intervals.
        miss=np.zeros(len(f),dtype=np.int32); miss[1:]=bad.astype(np.int32); csum=np.concatenate(([0],np.cumsum(miss)))
        idx=np.arange(len(f)-HORIZON_MINUTES)
        # Check each minute interval from candidate i+1 through terminal row i+1440.
        contiguous[idx]=((csum[idx+HORIZON_MINUTES+1]-csum[idx+1])==0) & ((pd.to_datetime(f.decision_at.iloc[idx+HORIZON_MINUTES],utc=True).astype('int64').to_numpy()<DEVELOPMENT_END.value))
    return f,funding,contiguous

def _new_account(first, spot_fraction=.60):
    a=PolicyAccount(float(spot_fraction),'HOLD')
    spent=a.spot.buy_to_target(float(first.spot_open),a.spot.cash,fee_rate=TAKER_FEE_PER_SIDE,slippage=SLIPPAGE_PER_SIDE)
    a.spot_slippage+=spent*SLIPPAGE_PER_SIDE; a.spot_trade_count+=int(spent>0)
    return a

def _event(row,i,funding):
    e=row._asdict(); e['_cursor']=int(i); e['funding_rate']=funding.get(pd.Timestamp(e['open_time']))
    return e

def _context(e,i,spot_fraction=.60):
    return {'pending_action':'SKIP','pending_action_reason':'SMA_BASELINE','pending_decision_at':None,'pending_decision_price':None,'pending_trace_index':None,'decision_index':int(i),'current_market_timestamp':pd.Timestamp(e['decision_at']),'last_funding_timestamp':pd.Timestamp(e['open_time']),'market_cursor':int(i),'spot_mark':float(e['spot_close']),'futures_mark':float(e['mark_close']),'execution_phase':'PRE_DECISION','execution_config':{'fee':TAKER_FEE_PER_SIDE,'slippage':SLIPPAGE_PER_SIDE,'leverage':10.0,'spot_fraction':float(spot_fraction),'spot_mode':'HOLD'},'controller_state':{'controller_id':'SMA_BASELINE','fast':20,'slow':50},'mandatory_risk_exit':None,'event_monitor_state':None}

def _state_row(a,e,i,contiguous):
    p=a.futures.primary; h=a.futures.hedge; dt=pd.Timestamp(e['decision_at'])
    category='HEDGED' if p is not None and h is not None else ('HEDGE_ONLY' if p is None and h is not None else ('FLAT' if p is None else ('PRIMARY_LONG' if p.side>0 else 'PRIMARY_SHORT')))
    age=0.0 if p is None else max(0.0,(dt-p.entry_time).total_seconds()/3600)
    feq=a.futures.equity(float(e['mark_close'])); used=a.futures.margin_used()
    util=used/(used+a.futures.free_collateral) if used+a.futures.free_collateral>0 else 0.0
    unrl=0.0 if p is None else p.unrealized(float(e['mark_close']))
    baseline=a.risk_baseline_equity
    dd=0.0 if baseline is None or baseline==0 else max(0.0,(baseline-feq)/abs(baseline))
    return {'index':int(i),'state_id':f'sma2020-{i:06d}','decision_at':dt,'category':category,'month':dt.strftime('%Y-%m'),'position_age_hours':age,'margin_utilization':util,'unrealized_pnl_sign':'POSITIVE' if unrl>1e-12 else ('NEGATIVE' if unrl< -1e-12 else 'ZERO'),'risk_cycle_drawdown_fraction':dd,'total_equity':a.equity(float(e['mark_close']),float(e['spot_close'])),'spot_equity':a.spot.equity(float(e['spot_close'])),'futures_equity':feq,'free_collateral':a.futures.free_collateral,'used_margin':used,'position_quantity':None if p is None else p.quantity,'position_entry':None if p is None else p.average_entry,'cycle_id':a.cycle_id,'contiguous_24h':bool(contiguous)}

def _stratum(x):
    age=x['position_age_hours']; util=x['margin_utilization']; dd=x['risk_cycle_drawdown_fraction']
    return ('AGE0' if age==0 else ('AGE1' if age<6 else ('AGE2' if age<24 else 'AGE3')),
            'MARGIN0' if util<.25 else ('MARGIN1' if util<.5 else ('MARGIN2' if util<.75 else 'MARGIN3')),
            x['unrealized_pnl_sign'], 'DD0' if dd<.05 else ('DD1' if dd<.15 else 'DD2'))

def _allocate_months(group,quota):
    counts=group.groupby('month',sort=True).size().to_dict(); total=sum(counts.values())
    raw={m:quota*n/total for m,n in counts.items()}; alloc={m:min(counts[m],int(math.floor(v))) for m,v in raw.items()}
    while sum(alloc.values())<quota:
        eligible=[m for m in counts if alloc[m]<counts[m]]
        if not eligible: break
        m=max(eligible,key=lambda z:(raw[z]-math.floor(raw[z]),counts[z],z))
        alloc[m]+=1; raw[m]=math.floor(raw[m])
    return alloc

def _select(candidates, limit=256):
    df=pd.DataFrame(candidates)
    if df.empty: return []
    avail={k:int((df.category==k).sum()) for k in ('FLAT','PRIMARY_LONG','PRIMARY_SHORT')}
    quotas={k:min(v,avail[k]) for k,v in SELECTION_SPEC['target_category_quotas'].items()}
    left=min(limit,sum(avail.values()))-sum(quotas.values())
    while left>0:
        changed=False
        for k in ('FLAT','PRIMARY_LONG','PRIMARY_SHORT'):
            if quotas[k]<avail[k] and left:
                quotas[k]+=1; left-=1; changed=True
        if not changed: break
    selected=[]
    for cat in ('FLAT','PRIMARY_LONG','PRIMARY_SHORT'):
        g=df[df.category==cat].sort_values(['decision_at','index'])
        q=quotas[cat]
        if not q: continue
        ma=_allocate_months(g,q)
        for month, mq in ma.items():
            mg=g[g.month==month].copy(); mg['_stratum']=mg.apply(_stratum,axis=1)
            groups=[x.sort_values(['decision_at','index']).to_dict('records') for _,x in mg.groupby('_stratum',sort=True)]
            picked=[]
            while len(picked)<mq:
                progressed=False
                for arr in groups:
                    if arr:
                        picked.append(arr.pop(0)); progressed=True
                        if len(picked)==mq: break
                if not progressed: break
            selected.extend(picked)
    return sorted(selected,key=lambda x:(x['decision_at'],x['category'],x['index']))

def _census(f,funding,contiguous):
    a=_new_account(f.iloc[0]); pending='SKIP'; candidates=[]; n=len(f)
    for i,row in enumerate(f.itertuples(index=False)):
        e=_event(row,i,funding); ctx=_context(e,i)
        _advance(a,ctx,e,pending)
        if pd.Timestamp(e['decision_at']).minute==0:
            if contiguous[i]: candidates.append(_state_row(a,e,i,True))
            pending=_choose(a,ctx,e)
        else: pending='SKIP'
    return candidates

def _journal_delta(a,before):
    return {k:copy.deepcopy(getattr(a,k)[before[k]:]) for k in ('order_trace','order_rejections','lifecycle_events','trades','decisions','action_trace')}

def _advance_trace(a,ctx,e,action):
    before={k:len(getattr(a,k)) for k in ('order_trace','order_rejections','lifecycle_events','trades','decisions','action_trace')}
    tr=_advance(a,ctx,e,action)
    tr['spot_quantity']=a.spot.eth
    tr['spot_cash']=a.spot.cash
    tr['spot_mark']=float(e['spot_close'])
    tr['spot_equity']=a.spot.equity(float(e['spot_close']))
    tr['futures_equity']=a.futures.equity(float(e['mark_close']))
    tr['primary_side']=None if a.futures.primary is None else a.futures.primary.side
    tr['hedge_side']=None if a.futures.hedge is None else a.futures.hedge.side
    tr['hedge_unrealized']=0.0 if a.futures.hedge is None else a.futures.hedge.unrealized(float(e['mark_close']))
    tr['spot_slippage']=a.spot_slippage
    tr['risk_cycle_started_at']=None if a.risk_cycle_started_at is None else pd.Timestamp(a.risk_cycle_started_at).isoformat()
    tr['journal_delta']=_journal_delta(a,before)
    return tr

def _pre_snapshot(a,e,i):
    ctx=_context(e,i); snap=capture_execution_state(a,ctx)
    return snap,ctx

def _reference_pass(f,funding,contiguous,selected):
    byidx={x['index']:x for x in selected}; windows=defaultdict(list); snaps={}; reftraces={}; ref_account=_new_account(f.iloc[0]); pending='SKIP';
    for i,row in enumerate(f.itertuples(index=False)):
        e=_event(row,i,funding); ctx=_context(e,i)
        tr=_advance_trace(ref_account,ctx,e,pending)
        if pd.Timestamp(e['decision_at']).minute==0: pending=_choose(ref_account,ctx,e)
        else: pending='SKIP'
        tr['next_action']=pending
        for start in list(windows):
            if start<i<=start+HORIZON_MINUTES: reftraces.setdefault(start,[]).append(copy.deepcopy(tr))
            if i>=start+HORIZON_MINUTES: del windows[start]
        if i in byidx:
            snap,sc=_pre_snapshot(ref_account,e,i)
            snaps[i]=(snap,sc,e)
            windows[i]=True
    if windows: raise RuntimeError(f'incomplete uninterrupted windows: {list(windows)[:3]}')
    return snaps,reftraces,ref_account

def _norm(x):
    if isinstance(x,dict): return {str(k):_norm(v) for k,v in sorted(x.items())}
    if isinstance(x,(list,tuple)): return [_norm(v) for v in x]
    if isinstance(x,pd.Timestamp): return x.isoformat()
    if isinstance(x,(np.integer,)): return int(x)
    if isinstance(x,(np.floating,float)):
        if not math.isfinite(float(x)): return str(x)
        return float(x)
    if x is None or isinstance(x,(str,int,bool)): return x
    return str(x)

def _close(a,b):
    if a is None or b is None: return a is None and b is None, (0.0 if a is None and b is None else float('inf'))
    try:
        x,y=float(a),float(b); err=abs(x-y); return err<=ABS_TOL,err
    except (TypeError,ValueError): return _norm(a)==_norm(b), (0.0 if _norm(a)==_norm(b) else float('inf'))

NUMERIC_FIELDS=['equity','spot_equity','futures_equity','spot_cash','spot_quantity','free_collateral','used_margin','primary_quantity','primary_entry','hedge_quantity','hedge_entry','fees','spot_fees','funding_costs','slippage_costs','risk_baseline_equity','risk_peak_futures_equity','primary_unrealized','hedge_unrealized']
DISCRETE_FIELDS=['timestamp','action_executed','forced_reason','liquidations','risk_cycle_id','risk_cycle_started_at','lifecycle_state','next_action','orders','journal_delta']

def _compare(ref,res):
    if len(ref)!=HORIZON_MINUTES or len(res)!=HORIZON_MINUTES: raise ValueError(f'not a complete 24h comparison: {len(ref)} vs {len(res)}')
    maxima={k:0.0 for k in NUMERIC_FIELDS}; actual=0; mismatches=[]
    for step,(x,y) in enumerate(zip(ref,res)):
        for k in NUMERIC_FIELDS:
            ok,err=_close(x.get(k),y.get(k)); actual+=1; maxima[k]=max(maxima[k],err)
            if not ok and len(mismatches)<20: mismatches.append({'step':step,'timestamp':x.get('timestamp'),'field':k,'reference':_norm(x.get(k)),'restored':_norm(y.get(k))})
        for k in DISCRETE_FIELDS:
            actual+=1
            if _norm(x.get(k))!=_norm(y.get(k)) and len(mismatches)<20:
                mismatches.append({'step':step,'timestamp':x.get('timestamp'),'field':k,'reference':_norm(x.get(k)),'restored':_norm(y.get(k))})
    return {'actual_comparison_count':actual,'max_errors':maxima,'mismatch_count':len(mismatches),'first_mismatch':mismatches[0] if mismatches else None,'mismatches':mismatches}

def _upnl(account,mark):
    return sum(0.0 if p is None else p.unrealized(float(mark)) for p in (account.futures.primary,account.futures.hedge))

def _accounting(snapshot,reftraces,initial_equity,initial_mark,initial_spot,*,expected_minutes=HORIZON_MINUTES):
    start=snapshot['account_state']; start_fut=start['futures']; start_spot=start['spot']
    start_positions=[start_fut.get('primary'),start_fut.get('hedge')]
    initial_upnl=sum(0.0 if p is None else float(p['side'])*(float(initial_mark)-float(p['average_entry']))*float(p['quantity']) for p in start_positions)
    # Counterfactual branches support 24H, 72H and 168H. Keep accounting arithmetic unchanged.
    if expected_minutes not in (1440,4320,10080) or len(reftraces)!=expected_minutes: raise ValueError('accounting requires complete actual reference trace for supported horizon')
    terminal=reftraces[-1]
    final_upnl=float(terminal['primary_unrealized'])+float(terminal['hedge_unrealized'])
    closed=[td for row in reftraces for td in row['journal_delta']['trades']]
    realized=sum(float(t.get('gross_pnl',0.0)) for t in closed)
    gross_futures=realized+final_upnl-initial_upnl
    start_spot_equity=float(start_spot['cash'])+float(start_spot['eth'])*initial_spot
    spot_fee_delta=float(terminal['spot_fees'])-float(start_spot['fees_paid'])
    start_eth=float(start_spot['eth']); terminal_eth=float(terminal['spot_quantity'])
    spot_cash_delta=float(terminal['spot_cash'])-float(start_spot['cash'])
    terminal_spot_equity=float(terminal['spot_cash'])+terminal_eth*float(terminal['spot_mark'])
    gross_spot=terminal_spot_equity-start_spot_equity+spot_fee_delta
    gross_market=gross_futures+gross_spot
    futures_fee_start=sum(float(start_fut[k]) for k in ('entry_fees','exit_fees','liquidation_fees'))
    fees=spot_fee_delta+float(terminal['fees'])-futures_fee_start
    signed_funding=-(float(terminal['funding_costs'])-float(start_fut['funding_costs']))
    isolated=sum(float(t.get('isolated_deficit',0.0)) for t in closed)
    # Slippage is embedded in executed fill prices and retained here as a memo only.
    delta_slippage=(float(terminal['slippage_costs'])-float(start_fut['slippage_costs'])) + (float(terminal['spot_slippage'])-float(start['scalars']['spot_slippage']))
    terminal_equity=float(terminal['equity'])
    residual=float(initial_equity+gross_market-fees+signed_funding+isolated-terminal_equity)
    return {'initial_equity':initial_equity,'gross_market_pnl':gross_market,'gross_futures_pnl':gross_futures,'gross_spot_pnl':gross_spot,'execution_fees':fees,'signed_funding_cashflow':signed_funding,'isolated_deficit_adjustment':isolated,'slippage_included_in_fills_memo':delta_slippage,'terminal_equity':terminal_equity,'residual_usdt':residual,'residual_abs_usdt':abs(residual),'component_count':8}

def _restore_one(args):
    f,funding,start,snap,ctx0,event0,reference_trace,reference_account=args
    prefixes={k:[None]*snap['output_journal'][k] for k in JOURNAL_FIELDS}
    restored,ctx=restore_execution_state(deserialize_execution_state(serialize_execution_state(snap)),journal_prefixes=prefixes)
    if restored is reference_account or restored.spot is reference_account.spot or restored.futures is reference_account.futures: raise AssertionError('shared account between reference and restored paths')
    for name in ('primary','hedge'):
        rp=getattr(restored.futures,name); pp=getattr(reference_account.futures,name)
        if rp is not None and rp is pp: raise AssertionError(f'shared {name} position')
        if rp is not None and pp is not None and rp.metadata is pp.metadata: raise AssertionError(f'shared {name} metadata')
    initial_equity=float(restored.equity(float(ctx['futures_mark']),float(ctx['spot_mark'])))
    out=[]; pending=_choose(restored,ctx,event0)
    for i in range(start+1,start+HORIZON_MINUTES+1):
        e=_event(next(f.iloc[i:i+1].itertuples(index=False)),i,funding)
        tr=_advance_trace(restored,ctx,e,pending)
        if pd.Timestamp(e['decision_at']).minute==0: pending=_choose(restored,ctx,e)
        else: pending='SKIP'
        tr['next_action']=pending; out.append(tr)
    return out,restored,initial_equity

def _snap_record(i,entry):
    snap,ctx,e=entry; b=serialize_execution_state(snap); p=snap['account_state']['futures']['primary']; h=snap['account_state']['futures']['hedge']
    return {'state_id':f'sma2020-{i:06d}','decision_at':pd.Timestamp(e['decision_at']),'available_at':pd.Timestamp(e['decision_at']),'market_cursor':int(i),'execution_phase':'PRE_DECISION','serialized_account_state':json.dumps(snap['account_state'],sort_keys=True,separators=(',',':')),'serialized_execution_context':json.dumps(snap['execution_context'],sort_keys=True,separators=(',',':')),'state_sha256':hashlib.sha256(b).hexdigest(),'controller_id':'SMA_BASELINE','position_state':'HEDGED' if p is not None and h is not None else ('FLAT' if p is None and h is None else ('PRIMARY_LONG' if p is not None and p['side']>0 else ('PRIMARY_SHORT' if p is not None else 'HEDGE_ONLY'))),'cycle_id':snap['account_state']['scalars']['cycle_id'],'total_equity':None}

def run_scaled_restore_parity(*,artifact_root=OUT,market_path=MARKET,funding_path=FUNDING,workers=MAX_WORKERS):
    started=time.time(); root=Path(artifact_root); root.mkdir(parents=True,exist_ok=True)
    f,funding,contiguous=_load(market_path,funding_path)
    # Pass 1 is solely pre-decision state census and sample selection; no branches run here.
    candidates=_census(f,funding,contiguous)
    selected=_select(candidates,256)
    if len(selected)<min(256,len(candidates)): raise RuntimeError('deterministic quota allocation failed to select available 256-state sample')
    selected_by_index={x['index']:x for x in selected}; sample_df=pd.DataFrame(selected)
    sample_df['selection_spec']=json.dumps(SELECTION_SPEC,sort_keys=True)
    sample_path=root/'historical_state_sample_v2.csv'; sample_df.to_csv(sample_path,index=False)
    # Freeze sample before collecting or evaluating any branch outcomes.
    snap_entries,ref_by_index,reference_account=_reference_pass(f,funding,contiguous,selected)
    if set(snap_entries)!=set(selected_by_index): raise RuntimeError('uninterrupted pass did not capture every frozen sample')
    snapshot_rows=[]; state_checks=[]; accounting_rows=[]; trace_parts=[]
    workers=max(1,min(int(workers),MAX_WORKERS))
    # Bounded batches prevent journal-prefix placeholders and branch traces from accumulating.
    for batch_start in range(0,len(selected),workers):
        batch=selected[batch_start:batch_start+workers]
        restored_results=[]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures=[]
            for s in batch:
                i=s['index']; snap,ctx,e=snap_entries[i]
                futures.append(pool.submit(_restore_one,(f,funding,i,snap,ctx,e,ref_by_index[i],reference_account)))
            restored_results=[x.result() for x in futures]
        for s,(restored_trace,restored,restored_initial_equity) in zip(batch,restored_results):
            i=s['index']; snap,ctx,e=snap_entries[i]; reference_trace=ref_by_index[i]
            comparison=_compare(reference_trace,restored_trace)
            # Both path initial values are measured at the snapshot mark.
            ref0=float(s['total_equity']); res0=float(restored_initial_equity)
            terminal=float(reference_trace[-1]['equity']); restored_terminal=float(restored_trace[-1]['equity'])
            comparison['max_errors']['initial_equity']=abs(ref0-res0)
            all_errors=list(comparison['max_errors'].values())
            fail=comparison['mismatch_count']>0 or any(v>ABS_TOL for v in all_errors) or abs(terminal-restored_terminal)>ABS_TOL
            state_checks.append({'state_id':s['state_id'],'category':s['category'],'month':s['month'],'decision_at':pd.Timestamp(s['decision_at']).isoformat(),'window_end':reference_trace[-1]['timestamp'],'step_count':len(reference_trace),'actual_comparison_count':comparison['actual_comparison_count'],'max_errors':comparison['max_errors'],'mismatch_count':comparison['mismatch_count'],'first_mismatch':comparison['first_mismatch'],'reference_initial_equity':ref0,'restored_initial_equity':res0,'reference_terminal_equity':terminal,'restored_terminal_equity':restored_terminal,'status':'PARITY_FAIL' if fail else 'PASS'})
            for kind,trace in (('REFERENCE',reference_trace),('RESTORED',restored_trace)):
                for step,row in enumerate(trace):
                    compact=dict(row); compact.update({'state_id':s['state_id'],'path':kind,'step':step}); trace_parts.append(compact)
            initialmark=float(e['mark_close']); initialspot=float(e['spot_close']); finalmark=float(f.iloc[i+HORIZON_MINUTES].mark_close); finalspot=float(f.iloc[i+HORIZON_MINUTES].spot_close)
            ac=_accounting(snap,reference_trace,ref0,initialmark,initialspot)
            ac.update({'state_id':s['state_id'],'category':s['category'],'decision_at':pd.Timestamp(s['decision_at']).isoformat(),'status':'PASS' if ac['residual_abs_usdt']<=ABS_TOL else 'ACCOUNTING_FAIL'})
            accounting_rows.append(ac)
            snaprow=_snap_record(i,snap_entries[i]); snaprow.update({'total_equity':s['total_equity'],'spot_equity':s['spot_equity'],'futures_equity':s['futures_equity'],'free_collateral':s['free_collateral'],'used_margin':s['used_margin'],'category':s['category'],'month':s['month'],'position_age_hours':s['position_age_hours'],'margin_utilization':s['margin_utilization'],'unrealized_pnl_sign':s['unrealized_pnl_sign'],'risk_cycle_drawdown_fraction':s['risk_cycle_drawdown_fraction']}); snapshot_rows.append(snaprow)
        # Persist an incremental batch checkpoint for recoverability.
        pd.DataFrame(state_checks).to_parquet(root/'historical_restore_parity_v2.checkpoint.parquet',index=False)
        if trace_parts:
            part=root/f'historical_restore_trace_steps_v2.part-{batch_start//workers:03d}.parquet'
            pd.DataFrame(trace_parts).to_parquet(part,index=False,compression='zstd'); trace_parts.clear()
    if len(state_checks)!=len(selected): raise RuntimeError(f'branch count mismatch {len(state_checks)}')
    # Aggregate truthful comparison metrics.
    errors=defaultdict(list)
    for check in state_checks:
        for k,v in check['max_errors'].items(): errors[k].append(float(v))
    parity_fail=sum(x['status']!='PASS' for x in state_checks); acct_fail=sum(x['status']!='PASS' for x in accounting_rows)
    pd.DataFrame(snapshot_rows).to_parquet(root/'historical_state_snapshots_v2.parquet',index=False,compression='zstd')
    pd.DataFrame(state_checks).to_parquet(root/'historical_restore_parity_v2.parquet',index=False,compression='zstd')
    import pyarrow as pa
    import pyarrow.parquet as pq
    trace_path=root/'historical_restore_trace_steps_v2.parquet'
    string_cols={'timestamp','action_executed','forced_reason','lifecycle_state','risk_cycle_id','risk_cycle_started_at','next_action','state_id','path'}
    json_cols={'orders','lifecycle_tail','journal_delta'}
    int_cols={'step'}
    schema=pa.schema([(c,pa.string()) for c in sorted(string_cols)] + [(c,pa.string()) for c in sorted(json_cols)] + [(c,pa.int64()) for c in sorted(int_cols)] + [(c,pa.float64()) for c in sorted(set(NUMERIC_FIELDS)-string_cols-int_cols-{'step'})] + [(c,pa.float64()) for c in ('primary_side','hedge_side','spot_mark','spot_slippage')])
    writer=None
    try:
        for part in sorted(root.glob('historical_restore_trace_steps_v2.part-*.parquet')):
            frame=pd.read_parquet(part)
            for c in string_cols:
                frame[c]=frame[c].map(lambda v: None if pd.isna(v) else str(v))
            for c in json_cols:
                frame[c]=frame[c].map(lambda v: json.dumps(_norm(v),sort_keys=True,separators=(',',':')))
            for c in int_cols: frame[c]=pd.to_numeric(frame[c],errors='raise').astype('int64')
            numeric=[f.name for f in schema if pa.types.is_floating(f.type)]
            for c in numeric: frame[c]=pd.to_numeric(frame[c],errors='coerce').astype('float64')
            table=pa.Table.from_pandas(frame[[f.name for f in schema]],schema=schema,preserve_index=False,safe=False)
            if writer is None: writer=pq.ParquetWriter(trace_path,schema,compression='zstd')
            writer.write_table(table)
    finally:
        if writer is not None: writer.close()
    pd.DataFrame(accounting_rows).to_csv(root/'portfolio_accounting_parity_v2.csv',index=False)
    summary={'sample_selection_spec':SELECTION_SPEC,'replay_start':str(f.open_time.iloc[0]),'replay_end':str(f.decision_at.iloc[-1]),'market_rows_processed':len(f),'decisions_processed':len(candidates),'candidate_counts':dict(Counter(x['category'] for x in candidates)),'sample_counts':dict(Counter(x['category'] for x in selected)),'hedged_candidate_count':sum(x['category']=='HEDGED' for x in candidates),'hedged_sample_count':sum(x['category']=='HEDGED' for x in selected),'historical_states_tested':len(state_checks),'actual_comparison_count':sum(x['actual_comparison_count'] for x in state_checks),'restore_failure_count':parity_fail,'accounting_failure_count':acct_fail,'max_errors':{k:max(v) if v else None for k,v in errors.items()},'max_accounting_residual_abs_usdt':max((x['residual_abs_usdt'] for x in accounting_rows),default=None),'historical_restore_parity':'PASS' if parity_fail==0 and state_checks else 'PARITY_FAIL','accounting_parity':'PASS' if acct_fail==0 and accounting_rows else 'ACCOUNTING_FAIL','external_recapitalization_count':0,'workers':workers,'runtime_seconds':time.time()-started,'source_hashes':{'market':_hash(market_path),'funding':_hash(funding_path)}}
    (root/'historical_restore_parity_summary_v2.json').write_text(json.dumps(summary,indent=2,sort_keys=True,default=str))
    (root/'portfolio_accounting_parity_v2.json').write_text(json.dumps({'tolerance_usdt':ABS_TOL,'independent_components':'spot/futures gross PnL, execution fees, signed funding, isolated deficit release adjustment; slippage embedded in fill-derived PnL and memo only','state_count':len(accounting_rows),'failure_count':acct_fail,'max_residual_abs_usdt':summary['max_accounting_residual_abs_usdt'],'rows':accounting_rows},indent=2,sort_keys=True,default=str))
    files=['historical_state_snapshots_v2.parquet','historical_state_sample_v2.csv','historical_restore_parity_v2.parquet','historical_restore_trace_steps_v2.parquet','historical_restore_parity_summary_v2.json','portfolio_accounting_parity_v2.json','portfolio_accounting_parity_v2.csv']
    manifest={'schema_version':'PORTFOLIO_EXECUTION_STATE_V2','source_commit':os.popen('git rev-parse HEAD').read().strip(),'source_hashes':summary['source_hashes'],'time_boundaries':{'start':str(DEVELOPMENT_START),'end_exclusive':str(DEVELOPMENT_END)},'snapshot_count':len(snapshot_rows),'snapshot_sha256':_hash(root/'historical_state_snapshots_v2.parquet'),'sample_sha256':_hash(sample_path),'state_category_counts':summary['sample_counts'],'candidate_category_counts':summary['candidate_counts'],'sample_selection_spec':SELECTION_SPEC,'files':{x:{'sha256':_hash(root/x),'bytes':(root/x).stat().st_size} for x in files},'row_counts':{'snapshots':len(snapshot_rows),'sample':len(selected),'parity':len(state_checks),'accounting':len(accounting_rows)},'parity':summary['historical_restore_parity'],'accounting':summary['accounting_parity']}
    (root/'snapshot_manifest_v2.json').write_text(json.dumps(manifest,indent=2,sort_keys=True,default=str))
    return summary

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--workers',type=int,default=MAX_WORKERS); p.add_argument('--artifact-root',default=str(OUT)); a=p.parse_args()
    print(json.dumps(run_scaled_restore_parity(artifact_root=Path(a.artifact_root),workers=a.workers),indent=2,sort_keys=True))
