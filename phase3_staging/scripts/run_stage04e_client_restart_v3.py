"""Independent client restart probes against a continuing exchange object."""
import json
from pathlib import Path
import pandas as pd
from crypto_trading_bot.research_v2.gpu_ai_policy.backtest import PolicyAccount
from crypto_trading_bot.research_v2.gpu_ai_policy.protective_orders import ExchangeSimulator, TradePlan
from crypto_trading_bot.research_v2.gpu_ai_policy.client_restart import serialize_client, restore_client
from crypto_trading_bot.research_v2.gpu_ai_policy.safety_evidence import measure_safety_evidence, verify_protection_reconciliation

T=pd.Timestamp('2020-03-01T00:00:00Z')
ART=Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04e_connectivity_resilience_revision2_v3')
def make(kind):
    p=TradePlan('restart-'+kind,T.isoformat(),T.isoformat(),'LONG','MARKET',100.,.1,95.,110.,20.,.2,'FUTURES_MARK_PRICE',(T+pd.Timedelta(hours=2)).isoformat(),'APPROVED')
    x=ExchangeSimulator(PolicyAccount(.6,'HOLD'))
    x.submit_plan(p,at=T,lose_ack=(kind=='lost_ack'),accept_protection=(kind!='unresolved_protection'))
    return x
def minute(x,n,price,**kw):
    return x.process_minute(at=T+pd.Timedelta(minutes=n),futures_last={'FUTURES_LAST_PRICE':price},futures_mark={'FUTURES_MARK_PRICE':price},market_event_id=f'restart-{n}',**kw)
def run_case(kind):
    x=make(kind)
    client=json.loads(json.dumps(serialize_client(x)))
    old_account=id(x.account); old_ledger=len(x.execution_ledger)
    x.disconnect(T) if kind!='lost_ack' else None
    if kind=='partial_protective': minute(x,1,94,liquidity_quantity=.04)
    elif kind=='fully_closed': minute(x,1,94)
    elif kind=='funding': minute(x,1,100,funding_settlement_id='f-restart',funding_rate=.001)
    else: minute(x,1,100)
    missed=x.execution_ledger[old_ledger:]
    exchange_position=None if x.position is None else float(x.position.quantity)
    restore_client(x,client)
    stale_before=verify_protection_reconciliation(x)
    ok=x.reconnect(T+pd.Timedelta(minutes=2))
    expected=(kind!='unresolved_protection')
    safety=measure_safety_evidence(x)
    passed=(id(x.account)==old_account and ok==expected and
            (x.position is None if kind=='fully_closed' else x.position is not None) and
            (kind!='partial_protective' or (x.protected and exchange_position<.1)) and
            (kind!='funding' or any(e['event_type']=='FUNDING_APPLIED' for e in missed)) and
            stale_before['client_current_confirmation_claim'] is False and
            safety['missing_execution_identity_count']==0 and
            isinstance(safety['accounting_residual_abs_usdt'],float) and
            safety['accounting_residual_abs_usdt']<=1e-8)
    return {'case_id':kind,'pass':passed,'exchange_account_continued':id(x.account)==old_account,'missed_event_types':[e['event_type'] for e in missed],'missed_exchange_ledger':missed,'exchange_position_after_absence':exchange_position,'client_state_before_reconciliation':stale_before,'reconciled':ok,'expected_reconciled':expected,'safety':safety}
if __name__=='__main__':
    cases=[run_case(k) for k in ('open_protected','lost_ack','partial_protective','fully_closed','funding','unresolved_protection')]
    ART.mkdir(parents=True,exist_ok=True)
    (ART/'client_restart_parity_v3.json').write_text(json.dumps({'classification':'CONTROLLED_FAULT_INJECTION','cases':cases,'passed':sum(c['pass'] for c in cases)},indent=2,default=str))
    print(json.dumps({'cases':len(cases),'passed':sum(c['pass'] for c in cases)}))
    assert all(c['pass'] for c in cases)
