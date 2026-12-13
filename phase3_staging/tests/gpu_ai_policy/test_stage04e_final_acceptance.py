"""Negative controls for final Stage 04E acceptance and client/exchange boundaries."""
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from crypto_trading_bot.research_v2.gpu_ai_policy.client_restart import serialize_client, restore_client
from crypto_trading_bot.research_v2.gpu_ai_policy.dynamic_management import DynamicManagementController
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import verify_protection_reconciliation
from crypto_trading_bot.research_v2.gpu_ai_policy.stale_requests import make_request
from test_stage04e_connectivity_resilience import T, make_sim, event

ROOT=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04e_connectivity_resilience_revision2_v3')
SCRIPT=Path(__file__).resolve().parents[2]/'scripts'/'finalize_stage04e_v3.py'

@pytest.mark.parametrize('fault',('cancelled_sl','outdated_tp','outdated_trigger'))
def test_protection_identity_negative_controls(fault):
    x=make_sim()
    sl=next(o for o in x.exchange_orders.values() if o.order_type=='STOP_LOSS')
    tp=next(o for o in x.exchange_orders.values() if o.order_type=='TAKE_PROFIT')
    if fault=='cancelled_sl':
        sl.order_status='CANCELLED'
    elif fault=='outdated_tp':
        tp.order_id='replacement-tp'
    else:
        next(o for o in x.orders.values() if o.order_type=='STOP_LOSS').trigger_price+=1
    report=verify_protection_reconciliation(x)
    assert report['client_current_confirmation_claim']
    assert report['false_confirmation']
    assert report['last_known_client_state']['order_details']!=report['actual_exchange_state']['order_details']


def test_client_restore_preserves_exchange_clock_and_identities():
    x=make_sim()
    state=serialize_client(x)
    x.disconnect(T)
    event(x,1,100,market_event_id='clock-1',funding_settlement_id='clock-funding',funding_rate=.001)
    at_t1=x.last_market_at
    executions={e['execution_id'] for e in x.execution_ledger if e.get('execution_id')}
    funding_before=sum(e['event_type']=='FUNDING_APPLIED' for e in x.execution_ledger)
    duration_before=x.unknown_protection_seconds
    restore_client(x,state)
    assert x.last_market_at==at_t1
    event(x,2,100,market_event_id='clock-2',funding_settlement_id='clock-funding',funding_rate=.001)
    assert pd.Timestamp(x.last_market_at)==T+pd.Timedelta(minutes=2)
    assert sum(e['event_type']=='FUNDING_APPLIED' for e in x.execution_ledger)==funding_before==1
    assert x.unknown_protection_seconds-duration_before<=60
    assert executions.issubset({e['execution_id'] for e in x.execution_ledger if e.get('execution_id')})
    assert x.reconnect(T+pd.Timedelta(minutes=2))
    assert verify_protection_reconciliation(x)['client_confirmed']


@pytest.mark.parametrize('change',('future_observation','previous_plan','disabled_model'))
def test_apply_rejects_invalid_request_at_submission(change):
    x=make_sim()
    request=make_request(x,T)
    at=T+pd.Timedelta(seconds=5)
    if change=='future_observation':
        request=replace(request,market_data_at=(at+pd.Timedelta(seconds=1)).isoformat())
    elif change=='previous_plan':
        request=replace(request,plan_id='obsolete-plan')
    else:
        x.disable_model(T)
    before=len(x.execution_ledger)
    with pytest.raises((ValueError,RuntimeError)):
        DynamicManagementController(x).submit_request(request,at=at,futures_price=100,mark_price=100)
    assert len(x.execution_ledger)==before


@pytest.mark.parametrize('metric,gate,value,expected_status',(
    ('invalid_risk_increase_count','INVALID_RISK_INCREASE_COUNT',1,'FAIL'),
    ('invalid_risk_increase_count','INVALID_RISK_INCREASE_COUNT','NOT_EVALUATED','NOT_EVALUATED'),
    ('unexplained_capital_delta_count','UNEXPLAINED_CAPITAL_DELTA_COUNT',1,'FAIL'),
))
def test_bad_metric_blocks_final_acceptance(tmp_path,metric,gate,value,expected_status):
    for path in ROOT.iterdir():
        if not path.is_file() or path.name in {'required_safety_gate_matrix_v3.json','stage04e_final_manifest_v3.json'}:
            continue
        target=tmp_path/path.name
        if path.name=='controlled_fault_matrix_v3.json':
            shutil.copy2(path,target)
        else:
            os.link(path,target)
    fault_path=tmp_path/'controlled_fault_matrix_v3.json'
    fault=json.loads(fault_path.read_text())
    fault['cases'][2]['measured_safety_invariants'][metric]=value
    fault_path.write_text(json.dumps(fault))
    env={**os.environ,'STAGE04E_ARTIFACT_ROOT':str(tmp_path)}
    result=subprocess.run([sys.executable,str(SCRIPT)],env=env,capture_output=True,text=True)
    assert result.returncode!=0
    matrix=json.loads((tmp_path/'required_safety_gate_matrix_v3.json').read_text())
    target=next(g for g in matrix['gates'] if g['gate']==gate)
    assert target['status']==expected_status
    if expected_status=='FAIL': assert target['observed_result']>0
    else: assert target['measurement_coverage']['not_evaluated']>0
