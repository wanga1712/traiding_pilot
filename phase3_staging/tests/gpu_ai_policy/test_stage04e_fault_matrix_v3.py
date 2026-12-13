import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts'))
from run_stage04e_fault_matrix_v3 import execute

@pytest.mark.parametrize('case_id',range(1,27))
def test_controlled_fault_case_executes_and_measures(case_id):
    case,ledger=execute(case_id)
    assert case['status']=='PASS', case
    assert case['actual_executed_events']
    assert case['accounting_residual']!='NOT_EVALUATED'
    assert case['accounting_residual']<=1e-8
    if case_id!=26: assert ledger

def test_liquidation_capital_is_journaled_at_execution_boundary():
    case,ledger=execute(17)
    fills=[e for e in ledger if e['event_type']=='LIQUIDATION_EXECUTED']
    assert len(fills)==1
    assert fills[0]['execution_id'] and fills[0]['position_id']
    assert abs(fills[0]['capital_delta_residual'])<=1e-8
