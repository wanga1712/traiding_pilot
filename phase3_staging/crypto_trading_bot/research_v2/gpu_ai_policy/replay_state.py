"""Bounded replay helpers; callers must pass a source already resolved by manifest."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

DEVELOPMENT_START = pd.Timestamp("2020-01-01T00:00:00Z")
DEVELOPMENT_END = pd.Timestamp("2021-01-01T00:00:00Z")
TIME_COLUMNS = ("decision_at", "open_time", "timestamp", "time")


def development_filter(frame: pd.DataFrame, *, time_column: str | None = None) -> pd.DataFrame:
    """Apply the permitted interval before returning/materializing replay rows."""
    column = time_column or next((x for x in TIME_COLUMNS if x in frame.columns), None)
    if column is None:
        raise ValueError("no recognized market-time column")
    ts = pd.to_datetime(frame[column], utc=True, errors="raise")
    return frame.loc[(ts >= DEVELOPMENT_START) & (ts < DEVELOPMENT_END)].copy()


def read_development_parquet(path: str | Path, *, time_column: str) -> pd.DataFrame:
    """Use parquet predicate pushdown; reject schemas without the time column."""
    import pyarrow.dataset as ds
    dataset = ds.dataset(str(path), format="parquet")
    if time_column not in dataset.schema.names:
        raise ValueError(f"missing time column {time_column}")
    # Predicate executes in parquet scanner before pandas row materialization.
    table = dataset.to_table(filter=(ds.field(time_column) >= DEVELOPMENT_START.to_pydatetime()) & (ds.field(time_column) < DEVELOPMENT_END.to_pydatetime()))
    result = table.to_pandas()
    if not result.empty:
        filtered = development_filter(result, time_column=time_column)
        if len(filtered) != len(result):
            raise AssertionError("scanner returned rows outside DEVELOPMENT boundary")
        return filtered
    return result


def deterministic_sample_indices(count: int, maximum: int = 256) -> list[int]:
    if count < 0 or maximum <= 0:
        raise ValueError("invalid sample size")
    if count <= maximum:
        return list(range(count))
    # Fixed evenly spaced indices, independent of outcomes.
    return sorted(set((i * (count - 1)) // (maximum - 1) for i in range(maximum)))


def assert_development_only(timestamps: Iterable[object]) -> None:
    ts = pd.to_datetime(list(timestamps), utc=True, errors="raise")
    if len(ts) and ((ts < DEVELOPMENT_START).any() or (ts >= DEVELOPMENT_END).any()):
        raise ValueError("replay timestamp outside authorized DEVELOPMENT interval")


def run_historical_replay(frame, funding_by_time, *, artifact_root=None, sample_count=256):
    """Execute the repaired PolicyAccount SMA baseline over bounded 2020 bars."""
    import hashlib, json
    import pandas as pd
    from .backtest import PolicyAccount
    from .config import TAKER_FEE_PER_SIDE, SLIPPAGE_PER_SIDE, MAX_THESIS_LOSS_FRACTION
    from .portfolio_snapshot import capture_execution_state, serialize_execution_state, restore_execution_state, JOURNAL_FIELDS
    from .replay_state import assert_development_only, DEVELOPMENT_END
    if frame.empty: raise ValueError("empty historical replay")
    required={"open_time","decision_at","open","high","low","close","spot_open","spot_close","volume","sma20","sma50"}
    if not required.issubset(frame): raise ValueError(f"missing columns: {sorted(required-set(frame))}")
    f=frame.reset_index(drop=True).copy(); assert_development_only(f.open_time)
    assert_development_only(pd.to_datetime(f.decision_at,utc=True)-pd.Timedelta(nanoseconds=1))
    if f.open_time.duplicated().any() or not f.open_time.is_monotonic_increasing: raise ValueError("timestamps must be unique and chronological")
    a=PolicyAccount(.60,"HOLD"); first=f.iloc[0]
    spent=a.spot.buy_to_target(float(first.spot_open),a.spot.cash,fee_rate=TAKER_FEE_PER_SIDE,slippage=SLIPPAGE_PER_SIDE); a.spot_slippage+=spent*SLIPPAGE_PER_SIDE; a.spot_trade_count+=int(spent>0)
    pending="SKIP"; snaps=[]; traces=[]
    def choose(account, context, row):
        d=0
        if pd.notna(row.sma20) and pd.notna(row.sma50):
            if row.close>row.sma20>row.sma50:d=1
            elif row.close<row.sma20<row.sma50:d=-1
        p=account.futures.primary
        if p is None and d:return ("OPEN_LONG" if d>0 else "OPEN_SHORT","SMA_BASELINE")
        if p is not None and d==-p.side:return ("EXIT","SMA_BASELINE")
        return ("SKIP","SMA_BASELINE")
    def advance(account, context, row, action, trace_sink):
        t=pd.Timestamp(row.open_time); dt=pd.Timestamp(row.decision_at); op=float(row.open); cl=float(row.close); so=float(row.spot_open); sc=float(row.spot_close)
        orders=[]
        if action!="SKIP": orders=account.execute(action,time=t,mark=op,volume=float(row.volume),spot_mark=so,execution_reason="SMA_BASELINE")
        if t in funding_by_time:account.apply_funding(op,float(funding_by_time[t]))
        liq=account.enforce_liquidation(dt,float(row.high),float(row.low),cl)
        st=account.state_features(cl,dt,sc); risk=account.risk_metrics(cl,sc); reason=None
        if liq and (account.futures.primary is not None or account.futures.hedge is not None): reason="LIQUIDATION_EVENT"
        elif account.futures.primary is not None:
            if risk["futures_drawdown_fraction"]>MAX_THESIS_LOSS_FRACTION:reason="RISK_DRAWDOWN_LIMIT"
            elif st["liquidation_distance_pct"]<.02:reason="LIQUIDATION_BUFFER_LIMIT"
        out,why=choose(account,context,row)
        if reason: out,why="EXIT",reason; account._transition(dt,"RISK_EXIT",reason)
        account.record_equity(dt,cl,sc)
        p=account.futures.primary; h=account.futures.hedge
        trace_sink.append({"time":dt.isoformat(),"action":out,"reason":why,"spot_cash":account.spot.cash,"spot_qty":account.spot.eth,"free":account.futures.free_collateral,"used":account.futures.margin_used(),"primary_qty":None if p is None else p.quantity,"primary_entry":None if p is None else p.average_entry,"hedge_qty":None if h is None else h.quantity,"hedge_entry":None if h is None else h.average_entry,"fees":account.futures.entry_fees+account.futures.exit_fees+account.futures.liquidation_fees,"funding":account.futures.funding_costs,"slippage":account.futures.slippage_costs,"liquidations":account.liquidation_count,"cycle":account.risk_cycle_id,"lifecycle":account.lifecycle_state,"equity":account.equity(cl,sc),"orders":orders})
        return out
    for i,row in f.iterrows():
        ctx={"pending_action":"SKIP","pending_action_reason":"SMA_BASELINE","pending_decision_at":None,"pending_decision_price":None,"pending_trace_index":None,"decision_index":i,"current_market_timestamp":pd.Timestamp(row.decision_at),"last_funding_timestamp":pd.Timestamp(row.open_time),"market_cursor":i,"spot_mark":float(row.spot_close),"futures_mark":float(row.close),"execution_phase":"PRE_DECISION","execution_config":{"fee":TAKER_FEE_PER_SIDE,"slippage":SLIPPAGE_PER_SIDE,"leverage":10.0,"spot_fraction":.60,"spot_mode":"HOLD"},"controller_state":{"controller_id":"SMA_BASELINE","fast":20,"slow":50},"mandatory_risk_exit":None,"event_monitor_state":None}
        snap=capture_execution_state(a,ctx); raw=serialize_execution_state(snap); p=a.futures.primary
        category="FLAT" if p is None else ("PRIMARY_LONG" if p.side>0 else "PRIMARY_SHORT")
        snaps.append({"state_id":f"sma2020-{i:06d}","decision_at":pd.Timestamp(row.decision_at),"available_at":pd.Timestamp(row.decision_at),"market_cursor":i,"execution_phase":"PRE_DECISION","serialized_account_state":json.dumps(snap["account_state"],sort_keys=True,separators=(",",":")),"serialized_execution_context":json.dumps(snap["execution_context"],sort_keys=True,separators=(",",":")),"state_sha256":hashlib.sha256(raw).hexdigest(),"controller_id":"SMA_BASELINE","position_state":category,"cycle_id":a.cycle_id,"total_equity":a.equity(float(row.close),float(row.spot_close)),"spot_equity":a.spot.equity(float(row.spot_close)),"futures_equity":a.futures.equity(float(row.close)),"free_collateral":a.futures.free_collateral,"used_margin":a.futures.margin_used(),"_snapshot":snap})
        # Frozen baseline is one-bar delayed; execute next row before its due funding/liquidation checks.
        if i>0: pending=advance(a,ctx,row,pending,traces)
        else: pending=choose(a,ctx,row)[0]
        if i+1<len(f): pending=choose(a,ctx,row)[0]
    # Deterministic chronological sample fixed without outcome inspection. Independent restored branches replay same 24h inputs.
    n=len(snaps); ids=sorted(set((j*(n-1))//max(1,min(sample_count,n)-1) for j in range(min(sample_count,n)))) if n else []
    checks=[]
    for ix in ids:
        start=pd.Timestamp(f.iloc[ix].decision_at); end=start+pd.Timedelta(hours=24)
        if end>=DEVELOPMENT_END:continue
        s=snaps[ix]["_snapshot"]; b,ctx=restore_execution_state(s,journal_prefixes={k:[None]*s["output_journal"][k] for k in JOURNAL_FIELDS})
        # Reference and restored continuations use separate accounts and trace sinks.
        restored_traces=[]
        initial=b.equity(float(f.iloc[ix].close),float(f.iloc[ix].spot_close)); action=choose(b,ctx,f.iloc[ix])[0]; first_i=ix+1; last_i=ix
        for j in range(first_i,len(f)):
            if pd.Timestamp(f.iloc[j].decision_at)>end:break
            action=advance(b,ctx,f.iloc[j],action,restored_traces); last_i=j
        if last_i==ix:continue
        final=b.equity(float(f.iloc[last_i].close),float(f.iloc[last_i].spot_close))
        reference_final=float(traces[last_i]["equity"])
        restore_error=abs(reference_final-final)
        checks.append({"state_id":snaps[ix]["state_id"],"start":start.isoformat(),"end":pd.Timestamp(f.iloc[last_i].decision_at).isoformat(),"restore_equity_error_usdt":restore_error,"continuation_completed":True,"initial_equity":initial,"reference_terminal_equity":reference_final,"restored_terminal_equity":final,"comparison_count":len(restored_traces)})
    result={"snapshots":snaps,"traces":traces,"sample_indices":ids,"parity":checks,"market_rows_processed":len(f),"decisions_processed":len(f),"replay_start":str(f.open_time.iloc[0]),"replay_end":str(f.decision_at.iloc[-1]),"state_counts":pd.Series([x["position_state"] for x in snaps]).value_counts().to_dict()}
    if artifact_root is not None:
        import pyarrow as pa, pyarrow.parquet as pq
        from pathlib import Path
        root=Path(artifact_root); root.mkdir(parents=True,exist_ok=True)
        clean=[{k:v for k,v in x.items() if k!="_snapshot"} for x in snaps]; out=root/"historical_state_snapshots_v2.parquet"; pq.write_table(pa.Table.from_pandas(pd.DataFrame(clean),preserve_index=False),out,compression="zstd")
        (root/"historical_replay_summary_v2.json").write_text(json.dumps({k:v for k,v in result.items() if k not in ("snapshots","traces")},indent=2,default=str))
        (root/"historical_restore_parity_v2.json").write_text(json.dumps({"sample_count":len(checks),"failure_count":sum(x["restore_equity_error_usdt"]>1e-8 for x in checks),"status":"PASS" if checks and all(x["restore_equity_error_usdt"]<=1e-8 for x in checks) else ("PARITY_FAIL" if checks else "NOT_EVALUATED"),"checks":checks},indent=2))
        pd.DataFrame([{"state_id":snaps[i]["state_id"],"selection_method":"evenly_spaced_chronological"} for i in ids]).to_csv(root/"historical_state_sample_v2.csv",index=False)
        import hashlib as _h
        (root/"snapshot_manifest_v2.json").write_text(json.dumps({"schema_version":"PORTFOLIO_EXECUTION_STATE_V2","snapshot_count":len(clean),"artifact_sha256":_h.sha256(out.read_bytes()).hexdigest(),"artifact_bytes":out.stat().st_size,"time_start":result["replay_start"],"time_end":result["replay_end"],"state_category_counts":result["state_counts"],"source_hashes":{}},indent=2))
    return result
