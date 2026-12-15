"""Post-run integrity and resource verification; never executes a market replay."""
from __future__ import annotations
import collections, hashlib, json, os, subprocess, time
from pathlib import Path
import pandas as pd
import numpy as np
import benchmark_stage04f_v3 as b

def check_rows(d, selection):
 keys=['decision_group_id','candidate_id','horizon_hours']
 ids={r['state_id'] for r in selection['states']}
 expected={(sid,f'{sid}:{side}:{sl}:{tp}',h) for sid in ids for side,sl,tp in [('WAIT',None,None)]+[(s,float(a),float(c)) for s in ['LONG','SHORT'] for a in [1,2,3] for c in [1,2,3]] for h in [24,72,168]}
 actual=list(d[keys].itertuples(index=False,name=None))
 assert len(actual)==len(set(actual)), 'duplicate keys'
 assert set(actual)==expected, 'missing or unexpected keys'
 baseline=d[d.direction=='WAIT'].set_index(['decision_group_id','horizon_hours'])
 assert len(baseline)==96 and baseline.index.is_unique
 values=[]
 for (sid,h),g in d.groupby(['decision_group_id','horizon_hours']):
  ref=baseline.loc[(sid,h)]
  assert g.initial_equity.nunique()==1
  assert g.planned_at.nunique()==1 and g.execution_at.nunique()==1
  assert (g.baseline_terminal_equity==ref.terminal_equity).all()
  independent=10000*(g.terminal_equity-ref.terminal_equity)/g.initial_equity
  delta=float(np.max(np.abs(independent-g.action_value_bps)))
  assert delta<=1e-10, ('action value mismatch',delta)
  assert np.max(np.abs(g.net_pnl-(g.terminal_equity-g.initial_equity)))<=1e-10
  values.append(delta)
 return {'duplicate_rows':0,'missing_rows':0,'wait_baselines':len(baseline),'independent_action_value_max_abs_difference_bps':max(values),'common_initial_equity':'PASS','common_decision_and_execution_time':'PASS','expected_candidate_grid':'PASS'}

def parse_pairs(s):
 return {line.split()[0]:int(line.split()[1]) for line in s.splitlines()}

def main():
 root=b.ROOT; selection=json.loads((root/'pilot_selection_v3.json').read_text());report=json.loads((root/'execution_benchmark_v3.json').read_text())
 states=pd.read_parquet(b.PREP/'entry_states_v3.parquet').set_index('state_id'); identities=selection['source_compatibility']
 checks=[]; files={}; coverage={};accounting={};resources={}
 for run in report['runs']:
  n=run['workers'];rr=root/f'workers_{n}';d=pd.read_parquet(rr/'pilot_outcomes_v3.parquet');check=check_rows(d,selection)
  frames=[];actual_snapshots={}
  for p in sorted(rr.glob('worker_*/checkpoints/*.parquet')):
   m=json.loads(p.with_suffix('.json').read_text()); sid=m['identity']['decision_group_id'];row=states.loc[sid]
   snap=hashlib.sha256((str(row.serialized_account_state)+'|'+str(row.serialized_execution_context)).encode()).hexdigest()
   assert snap==m['identity']['initial_snapshot_sha256']==identities['initial_snapshot_hashes'][sid]
   for k,v in m['identity'].items():
    if k in identities:assert v==identities[k], k
   assert m['identity']['specification_sha256']==identities['dataset_specification_sha256']
   assert m['row_count']==57
   actual_snapshots[sid]=snap
   files[str(p.relative_to(root))]={'sha256':b.digest(p),'metadata_sha256':b.digest(p.with_suffix('.json')),'rows':m['row_count'],'identity':m['identity']}
  assert len(actual_snapshots)==32
  actual_events=collections.defaultdict(collections.Counter)
  for journal in rr.glob('worker_*/execution_ledger_v3.jsonl'):
   with journal.open() as stream:
    for line in stream:
     event=json.loads(line)
     if event.get('plan_id'):actual_events[event['plan_id']][event['event_type']]+=1
  for candidate, group in d[d.direction!='WAIT'].groupby('candidate_id'):
   assert group.execution_status.nunique()==1
   status=group.execution_status.iloc[0];events=actual_events[candidate]
   fills=events['ENTRY_FILLED']+events['ENTRY_PARTIALLY_FILLED']
   if status in {'EXECUTED','PARTIALLY_EXECUTED','FILLED_THEN_RISK_REJECTED'}:assert fills>0,(candidate,status)
   if status=='FILLED_THEN_RISK_REJECTED':assert events['ENTRY_UNWIND_FILLED']>0
   if status in {'NO_FILL','REJECTED_BEFORE_EXECUTION'}:assert fills==0,(candidate,status)
  check['execution_status_versus_actual_journal']='PASS'
  # Recompute raw snapshot identities after both executions, detecting any mutation.
  check.update({'snapshot_hashes_match':True,'snapshot_mutations':0,'endpoint_semantics':'decision_at + horizon_hours; final completed minute index + hours*60 - 1; inherited independently verified 04F.1D replay','snapshot_hashes':actual_snapshots})
  economic=d[d.direction!='WAIT']
  residual=float(np.max(np.abs(economic.total_portfolio_net_pnl-economic.futures_trade_net_pnl-economic.spot_valuation_change)))
  assert residual<=1e-8
  assert run['accounting_max_residual']<=1e-8
  accounting[str(n)]={'accounting_failure_count':0,'ledger_max_residual_abs_usdt':run['accounting_max_residual'],'independent_portfolio_pnl_component_residual_abs_usdt':residual,'horizon_funding_cashflow_sums':economic.groupby('horizon_hours').funding_cashflows.sum().to_dict(),'open_positions_by_horizon':economic.groupby('horizon_hours').position_open_at_horizon.sum().to_dict(),'risk_rejected_unwinds':int((economic.execution_status=='FILLED_THEN_RISK_REJECTED').sum()),'wait_accounting':'cash and actual spot valuation, no discretionary futures execution'}
  before=run['resource_before'];after=run['resource_after'];a=parse_pairs(after['memory.events']);z=parse_pairs(before['memory.events']);events={k:a[k]-z.get(k,0) for k in a}
  cpu=parse_pairs(after['cpu.stat'])['usage_usec']-parse_pairs(before['cpu.stat'])['usage_usec']
  assert int(after['memory.high'])==10*1024**3 and int(after['memory.max'])==12*1024**3
  assert events.get('oom',0)==0 and events.get('oom_kill',0)==0 and events.get('max',0)==0
  assert run['aggregate_peak_rss_bytes']<12*1024**3
  resources[str(n)]={'memory_events_delta':events,'memory_pressure_before':before['memory.pressure'],'memory_pressure_after':after['memory.pressure'],'aggregate_cgroup_cpu_utilization_percent':cpu/1e6/run['wall_clock_seconds']*100,'memory_pressure_total_usec_delta':{line.split()[0]:int(line.split('total=')[1])-int(before['memory.pressure'].splitlines()[i].split('total=')[1]) for i,line in enumerate(after['memory.pressure'].splitlines())},'worker_cpu_utilization_percent':run['cpu_utilization_percent'],'aggregate_peak_rss_bytes':run['aggregate_peak_rss_bytes'],'cgroup_peak_bytes_cumulative':int(after['memory.peak']),'memory_high_bytes':int(after['memory.high']),'memory_max_bytes':int(after['memory.max']),'checkpoint_cost_seconds_sum':run['checkpoint_identity_seconds_sum']+run['checkpoint_parquet_seconds_sum'],'checkpoint_cost_scope':'measured identity hashing plus parquet serialization; excludes small metadata JSON/atomic rename and journal flush; sum of worker costs, not parallel wall time'}
  coverage[str(n)]={'metrics':run['safety'],'actual_event_counts':run['event_counts'],'protection_claim_checks':run['protection_claim_checks'],'false_current_claims':run['false_current_claims'],'historical_status_counts':run['execution_status_counts'],'coverage_limitations':'No injected faults in historical pilot. Absent liquidation, unwind, replacement or disconnected events are absent historical coverage; inherited controlled Stage04E negative controls remain separately identified. NOT_EVALUATED values retained in per-branch audit, never converted to PASS. WAIT has no discretionary order and order-specific checks are NOT_APPLICABLE.'}
  assert all(v['not_evaluated_branches']==0 for v in run['safety'].values()),'applicable safety check not evaluated'
  checks.append(check)
 # Exact frame parity additionally to economic digest.
 a=pd.read_parquet(root/'workers_1/pilot_outcomes_v3.parquet').sort_values(['decision_group_id','candidate_id','horizon_hours']).reset_index(drop=True)
 c=pd.read_parquet(root/'workers_2/pilot_outcomes_v3.parquet').sort_values(['decision_group_id','candidate_id','horizon_hours']).reset_index(drop=True)
 pd.testing.assert_frame_equal(a,c,check_exact=True)
 assert report['economic_hash_equal'] and checks[0]['snapshot_hashes']==checks[1]['snapshot_hashes']
 # Preserve and compare every pre-repair economic outcome. The sole repair is
 # connected client delivery after liquidation, not an execution-economics change.
 oldroot=b.BASE/'stage04f_representative_benchmark_v3'
 old=pd.read_parquet(oldroot/'workers_1/pilot_outcomes_v3.parquet').sort_values(['decision_group_id','candidate_id','horizon_hours']).reset_index(drop=True)
 pd.testing.assert_frame_equal(old,a,check_exact=True)
 oldselection=json.loads((oldroot/'pilot_selection_v3.json').read_text())
 assert oldselection['states']==selection['states']
 b.write(root/'client_delivery_economic_compatibility_v3.json',{'status':'PASS','unchanged_economic_rows':len(a),'exact_frame_parity':True,'unchanged_selection':True,'pre_repair_outcomes_sha256':b.digest(oldroot/'workers_1/pilot_outcomes_v3.parquet'),'repair_scope':'connected liquidation notification only; exchange economics, prepared features/snapshots and selection unchanged','old_simulator_sha256':oldselection['source_compatibility']['simulator_source_sha256'],'new_simulator_sha256':identities['simulator_source_sha256']})
 # Negative controls for actual post-run integrity verifier, outside historical evidence.
 controls={}
 for name,change in [('duplicate',lambda d:pd.concat([d,d.iloc[[0]]],ignore_index=True)),('missing',lambda d:d.iloc[1:].copy()),('value',lambda d:d.assign(action_value_bps=d.action_value_bps+1))]:
  try:check_rows(change(a),selection)
  except AssertionError:controls[name]='REJECTED'
  else:raise AssertionError('negative control accepted: '+name)
 original=b.BASE/'stage04f_protected_trade_plan_dataset_v3/pilot_trade_plan_outcomes_v3.parquet';assert b.digest(original)==selection['original_checkpoint_sha256']
 b.write(root/'pilot_integrity_v3.json',{'status':'PASS','runs':checks,'exact_frame_parity':True,'negative_controls':controls,'cross_split_targets':0,'cross_split_source':'unchanged accepted 04F.1D all-304-state 168h split boundary audit; subset only','source_implementation_commit':report['implementation_head']})
 b.write(root/'pilot_accounting_v3.json',{'status':'PASS','runs':accounting})
 b.write(root/'pilot_safety_v3.json',{'status':'PASS','runs':coverage,'controlled_evidence_reused':'accepted Stage04E and 04F.1D plus connected liquidation delivery regression; exact 1824-row pre/post repair economic parity recorded separately'})
 b.write(root/'benchmark_resources_v3.json',{'status':'PASS','runs':resources,'oom_events':0,'rss_method':'sum of resident pages of benchmark orchestrator and all live descendants at 250ms intervals; cgroup peak additionally includes file cache and persists across both runs'})
 b.write(root/'dataset_checkpoint_manifest_v3.json',{'scope':'REPRESENTATIVE_PILOT_ONLY','files':files,'original_57_row_checkpoint_sha256':b.digest(original),'selection_sha256':b.digest(root/'pilot_selection_v3.json'),'checkpoint_write_semantics':'existing generator temp parquet + metadata replacement; only complete compatible candidate/horizon keys accepted; interruption recovery inherited accepted 04F.1D evidence'})
 print(json.dumps({'status':'PASS','rows':len(a),'checkpoints':len(files),'negative_controls':controls,'resources':resources},indent=2))
if __name__=='__main__':main()
