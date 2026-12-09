from __future__ import annotations
import copy, hashlib, json
from pathlib import Path
import pandas as pd
from .backtest import PolicyAccount
from .config import TAKER_FEE_PER_SIDE, SLIPPAGE_PER_SIDE, MAX_THESIS_LOSS_FRACTION
from .portfolio_snapshot import (capture_execution_state, serialize_execution_state,
    deserialize_execution_state, restore_execution_state, JOURNAL_FIELDS)
from .replay_state import read_development_parquet, assert_development_only, DEVELOPMENT_END

MARKET=Path('/var/tmp/traiding_pilot_ui_workspace/capital_growth_experiment_v1/data/ETHUSDT_1m_combined.parquet')
FUNDING=Path('/var/tmp/traiding_pilot_ui_workspace/capital_growth_experiment_v1/data/funding_ETHUSDT.parquet')
OUT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2')

def _rows(df):
    return df.to_dict('records')

def _choose(account, context, event):
    direction=0
    if pd.notna(event.get('sma20')) and pd.notna(event.get('sma50')):
        if event['futures_close'] > event['sma20'] > event['sma50']: direction=1
        elif event['futures_close'] < event['sma20'] < event['sma50']: direction=-1
    p=account.futures.primary
    if p is None and direction: action='OPEN_LONG' if direction>0 else 'OPEN_SHORT'
    elif p is not None and direction == -p.side: action='EXIT'
    else: action='SKIP'
    return action

def _context(e,i,spot_fraction=.60):
    return {'pending_action':'SKIP','pending_action_reason':'SMA_BASELINE','pending_decision_at':None,'pending_decision_price':None,'pending_trace_index':None,'decision_index':int(i),'current_market_timestamp':pd.Timestamp(e['decision_at']),'last_funding_timestamp':pd.Timestamp(e['open_time']),'market_cursor':int(i),'spot_mark':float(e['spot_close']),'futures_mark':float(e['mark_close']),'execution_phase':'PRE_DECISION','execution_config':{'fee':TAKER_FEE_PER_SIDE,'slippage':SLIPPAGE_PER_SIDE,'leverage':10.0,'spot_fraction':float(spot_fraction),'spot_mode':'HOLD'},'controller_state':{'controller_id':'SMA_BASELINE','fast':20,'slow':50},'mandatory_risk_exit':None,'event_monitor_state':None}

def _advance(account, context, event, action):
    t=pd.Timestamp(event['open_time']); decision=pd.Timestamp(event['decision_at'])
    orders=[]
    if action!='SKIP':
        orders=account.execute(action,time=t,mark=float(event['futures_open']),volume=float(event['volume']),spot_mark=float(event['spot_open']),execution_reason='SMA_BASELINE')
    rate=event.get('funding_rate')
    if rate is not None and pd.notna(rate): account.apply_funding(float(event['mark_open']),float(rate))
    liq=account.enforce_liquidation(decision,float(event['mark_high']),float(event['mark_low']),float(event['mark_close']))
    state=account.state_features(float(event['mark_close']),decision,float(event['spot_close']))
    risk=account.risk_metrics(float(event['mark_close']),float(event['spot_close']))
    forced=None
    if liq and (account.futures.primary is not None or account.futures.hedge is not None): forced='LIQUIDATION_EVENT'
    elif account.futures.primary is not None:
        if risk['futures_drawdown_fraction']>MAX_THESIS_LOSS_FRACTION: forced='RISK_DRAWDOWN_LIMIT'
        elif state['liquidation_distance_pct']<.02: forced='LIQUIDATION_BUFFER_LIMIT'
    if forced: account._transition(decision,'RISK_EXIT',forced)
    account.record_equity(decision,float(event['mark_close']),float(event['spot_close']))
    p=account.futures.primary; h=account.futures.hedge
    context.update({'current_market_timestamp':decision,'last_funding_timestamp':t,'market_cursor':int(event['_cursor']),
        'spot_mark':float(event['spot_close']),'futures_mark':float(event['mark_close']),'execution_phase':'POST_EVENT_PRE_DECISION'})
    return {'timestamp':decision.isoformat(),'action_executed':action,'forced_reason':forced,'orders':copy.deepcopy(orders),
        'spot_cash':account.spot.cash,'spot_quantity':account.spot.eth,'spot_equity':account.spot.equity(float(event['spot_close'])),
        'free_collateral':account.futures.free_collateral,'used_margin':account.futures.margin_used(),
        'primary_quantity':None if p is None else p.quantity,'primary_entry':None if p is None else p.average_entry,
        'primary_unrealized':0.0 if p is None else p.unrealized(float(event['mark_close'])),
        'hedge_quantity':None if h is None else h.quantity,'hedge_entry':None if h is None else h.average_entry,
        'fees':account.futures.entry_fees+account.futures.exit_fees+account.futures.liquidation_fees,
        'spot_fees':account.spot.fees_paid,'funding_costs':account.futures.funding_costs,'slippage_costs':account.futures.slippage_costs,
        'liquidations':account.liquidation_count,'risk_cycle_id':account.risk_cycle_id,'risk_baseline_equity':account.risk_baseline_equity,
        'risk_peak_futures_equity':account.risk_peak_futures_equity,'lifecycle_state':account.lifecycle_state,
        'lifecycle_tail':copy.deepcopy(account.lifecycle_events[-2:]),'equity':account.equity(float(event['mark_close']),float(event['spot_close']))}

def _add_indicators(frame):
    f=frame.copy(); f['decision_at']=pd.to_datetime(f.open_time,utc=True)+pd.Timedelta(minutes=1)
    # Closed hourly futures candles; values become available at their close.
    s=f.set_index('decision_at').futures_close.resample('1h',label='right',closed='left').last()
    ind=pd.DataFrame({'sma20':s.rolling(20,min_periods=20).mean(),'sma50':s.rolling(50,min_periods=50).mean()})
    f=f.join(ind,on='decision_at')
    return f

def run_single_historical_restore_proof(market_path=MARKET,funding_path=FUNDING,artifact_root=OUT):
    f=read_development_parquet(market_path,time_column='open_time')
    if f.empty: raise ValueError('no permitted 2020 market rows')
    f['open_time']=pd.to_datetime(f.open_time,utc=True)
    f=f.sort_values('open_time').reset_index(drop=True)
    if f.open_time.duplicated().any() or not f.open_time.is_monotonic_increasing: raise ValueError('market timestamps not unique/ordered')
    needed=['open','high','low','close','volume','futures_open','futures_high','futures_low','futures_close','mark_open','mark_high','mark_low','mark_close']
    if any(c not in f for c in needed): raise ValueError('missing distinct spot/futures/mark stream')
    for c in needed:
        if f[c].isna().any(): raise ValueError('missing market price: '+c)
    # Rename source streams without substituting one for another.
    f=f.rename(columns={'open':'spot_open','close':'spot_close','futures_open':'futures_open','futures_close':'futures_close','mark_open':'mark_open','mark_high':'mark_high','mark_low':'mark_low','mark_close':'mark_close'})
    f=_add_indicators(f)
    fund=read_development_parquet(funding_path,time_column='funding_time')
    fund['funding_time']=pd.to_datetime(fund.funding_time,utc=True)
    funding={r.funding_time:float(r.funding_rate) for r in fund.itertuples()}
    a=PolicyAccount(.60,'HOLD'); first=f.iloc[0]
    spent=a.spot.buy_to_target(float(first.spot_open),a.spot.cash,fee_rate=TAKER_FEE_PER_SIDE,slippage=SLIPPAGE_PER_SIDE)
    a.spot_slippage+=spent*SLIPPAGE_PER_SIDE; a.spot_trade_count+=int(spent>0)
    events=[]
    # First pass is the frozen baseline; record the first open-primary decision boundary with 24h remaining.
    pending='SKIP'; capture=None; start_index=None
    for i,r in enumerate(f.itertuples(index=False)):
        e=r._asdict(); e['_cursor']=i; t=pd.Timestamp(e['open_time']); e['funding_rate']=funding.get(t)
        context={'decision_index':i,'current_market_timestamp':pd.Timestamp(e['decision_at']),'market_cursor':i,'execution_phase':'PRE_DECISION'}
        trace=_advance(a,context,e,pending); events.append((e,trace))
        is_hour=pd.Timestamp(e['decision_at']).minute==0
        if is_hour:
            if a.futures.primary is not None and capture is None and pd.Timestamp(e['decision_at'])+pd.Timedelta(hours=24)<DEVELOPMENT_END:
                capture=(a,copy.deepcopy(context),copy.deepcopy(e),i,trace)
                start_index=i
                break
            pending=_choose(a,context,e)
    if capture is None: raise RuntimeError('no genuine primary state with complete 24h window in permitted 2020 data')
    original,ctx0,event0,idx0,pretrace=capture
    # Snapshot complete live state at the pre-decision boundary, preserving journal prefixes.
    ctx0.update({'pending_action':'SKIP','pending_action_reason':'SMA_BASELINE','pending_decision_at':None,'pending_decision_price':None,'pending_trace_index':None,'decision_index':idx0,'current_market_timestamp':pd.Timestamp(event0['decision_at']),'last_funding_timestamp':pd.Timestamp(event0['open_time']),'market_cursor':idx0,'spot_mark':float(event0['spot_close']),'futures_mark':float(event0['mark_close']),'execution_phase':'PRE_DECISION','execution_config':{'fee':TAKER_FEE_PER_SIDE,'slippage':SLIPPAGE_PER_SIDE,'leverage':10.0,'spot_fraction':float(spot_fraction),'spot_mode':'HOLD'},'controller_state':{'controller_id':'SMA_BASELINE','fast':20,'slow':50},'mandatory_risk_exit':None,'event_monitor_state':None})
    snap=capture_execution_state(original,ctx0); payload=serialize_execution_state(snap)
    prefixes={k:copy.deepcopy(getattr(original,k)) for k in JOURNAL_FIELDS}
    restored,ctxr=restore_execution_state(deserialize_execution_state(payload),journal_prefixes=prefixes)
    if restored is original or restored.spot is original.spot or restored.futures is original.futures: raise AssertionError('restore shared account references')
    if original.futures.primary is restored.futures.primary: raise AssertionError('restore shared primary position')
    window_end=pd.Timestamp(event0['decision_at'])+pd.Timedelta(hours=24)
    ref=[]; res=[]; initial_original=original.equity(float(event0['mark_close']),float(event0['spot_close'])); initial_restored=restored.equity(float(event0['mark_close']),float(event0['spot_close']))
    action0=_choose(original,ctx0,event0); action0r=_choose(restored,ctxr,event0)
    if action0!=action0r: raise AssertionError('initial controller action differs')
    pending_ref=action0; pending_res=action0r
    # Start at the minute after the snapshot event; 1,440 one-minute continuation events.
    for i in range(idx0+1,len(f)):
        rr=f.iloc[i]; t=pd.Timestamp(rr.open_time); dt=t+pd.Timedelta(minutes=1)
        if dt>window_end: break
        e=rr.to_dict(); e['_cursor']=i; e['decision_at']=dt; e['funding_rate']=funding.get(t)
        tr=_advance(original,ctx0,e,pending_ref); ts=_advance(restored,ctxr,e,pending_res)
        # Both controller calls are explicit-account calls; decisions must agree.
        if dt.minute==0:
            pending_ref=_choose(original,ctx0,e); pending_res=_choose(restored,ctxr,e)
        else: pending_ref=pending_res='SKIP'
        tr['next_action']=pending_ref; ts['next_action']=pending_res; ref.append(tr); res.append(ts)
    if len(ref)!=1440: raise RuntimeError(f'expected 1440 minute events, got {len(ref)}')
    fields=['equity','free_collateral','used_margin','primary_quantity','primary_entry','hedge_quantity','hedge_entry','fees','spot_fees','funding_costs','slippage_costs','risk_baseline_equity','risk_peak_futures_equity']
    maxerr={k:0.0 for k in fields}; comparisons=0; first_diff=None
    for x,y in zip(ref,res):
        if x['timestamp']!=y['timestamp'] or x['action_executed']!=y['action_executed'] or x['next_action']!=y['next_action'] or x['risk_cycle_id']!=y['risk_cycle_id'] or x['lifecycle_state']!=y['lifecycle_state'] or x['liquidations']!=y['liquidations'] or x['orders']!=y['orders'] or x['lifecycle_tail']!=y['lifecycle_tail']:
            first_diff=first_diff or {'timestamp':x['timestamp'],'reference':x,'restored':y}
        for k in fields:
            xv=x[k];yv=y[k]
            err=0.0 if xv is None and yv is None else (float('inf') if xv is None or yv is None else abs(float(xv)-float(yv)))
            maxerr[k]=max(maxerr[k],err); comparisons+=1
            if err>1e-8 and first_diff is None: first_diff={'timestamp':x['timestamp'],'field':k,'reference':xv,'restored':yv}
    if not comparisons: raise RuntimeError('empty parity comparison')
    # Independent accounting from market price movement, realized trade PnL, costs, and cash funding.
    endrow=f.iloc[idx0+1440]; startspot=float(event0['spot_close']); endspot=float(endrow.spot_close)
    start_futures=float(event0['mark_close']); end_futures=float(endrow.mark_close)
    spot_gross=original.spot.eth*(endspot-startspot)
    start_pos=copy.deepcopy(snap['account_state']['futures']['primary']); end_pos=original.futures.primary
    closed=[t for t in original.trades[len(prefixes['trades']):] if t.get('role')=='PRIMARY']
    gross_fut=sum(float(t.get('gross_pnl',0.0)) for t in closed)
    if start_pos is not None:
        # If the starting position closed, its full trade PnL includes pre-window unrealized PnL; remove that component.
        if end_pos is None and closed:
            gross_fut-=float(start_pos['side'])*(start_futures-float(start_pos['average_entry']))*float(start_pos['quantity'])
        elif end_pos is not None:
            gross_fut+=float(end_pos.side)*(end_futures-end_pos.average_entry)*end_pos.quantity-float(start_pos['side'])*(start_futures-float(start_pos['average_entry']))*float(start_pos['quantity'])
    fees=(original.spot.fees_paid-float(snap['account_state']['spot']['fees_paid'])) + (original.futures.entry_fees-float(snap['account_state']['futures']['entry_fees'])) +(original.futures.exit_fees-float(snap['account_state']['futures']['exit_fees'])) +(original.futures.liquidation_fees-float(snap['account_state']['futures']['liquidation_fees']))
    signed_funding=-(original.futures.funding_costs-float(snap['account_state']['futures']['funding_costs']))
    isolated=sum(float(t.get('isolated_deficit',0.0)) for t in original.trades[len(prefixes['trades']):])
    initial=initial_original; terminal=original.equity(end_futures,endspot)
    residual=initial+spot_gross+gross_fut-fees+signed_funding+isolated-terminal
    err_equity=abs(initial_original-initial_restored); maxerr['equity']=max(maxerr['equity'],err_equity)
    root=Path(artifact_root); root.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(ref).to_parquet(root/'single_historical_reference_trace_v2.parquet',index=False)
    pd.DataFrame(res).to_parquet(root/'single_historical_restored_trace_v2.parquet',index=False)
    parity={'state_id':f'sma2020-{idx0:06d}','snapshot_timestamp':pd.Timestamp(event0['decision_at']).isoformat(),'continuation_hours':24,'actual_comparison_count':comparisons,'step_count':len(ref),'reference_initial_equity':initial_original,'restored_initial_equity':initial_restored,'reference_final_equity':ref[-1]['equity'],'restored_final_equity':res[-1]['equity'],'reference_orders':[o for x in ref for o in x['orders']],'restored_orders':[o for x in res for o in x['orders']],'max_errors':maxerr,'first_difference':first_diff,'independent_instances':True,'status':'PASS' if first_diff is None and maxerr['equity']<=1e-8 else 'FAIL'}
    accounting={'initial_equity':initial,'spot_market_pnl':spot_gross,'futures_market_pnl':gross_fut,'gross_market_pnl':spot_gross+gross_fut,'execution_costs':fees,'signed_funding_cashflow':signed_funding,'isolated_margin_adjustments':isolated,'terminal_equity':terminal,'accounting_residual_usdt':residual,'accounting_component_count':6,'status':'PASS' if abs(residual)<=1e-8 else 'FAIL'}
    (root/'single_historical_parity_v2.json').write_text(json.dumps(parity,indent=2,default=str)); (root/'single_historical_accounting_v2.json').write_text(json.dumps(accounting,indent=2,default=str))
    return {'parity':parity,'accounting':accounting,'reference_path':str(root/'single_historical_reference_trace_v2.parquet'),'restored_path':str(root/'single_historical_restored_trace_v2.parquet')}
