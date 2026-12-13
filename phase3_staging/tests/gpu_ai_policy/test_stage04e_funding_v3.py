"""Funding signs and replay are checked against actual collateral mutations."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from run_stage04e_funding_controls_v3 import run_case
@pytest.mark.parametrize('side,rate,mode',[
 ('LONG',.001,'disconnected'),('SHORT',.001,'normal'),
 ('LONG',-.001,'normal'),('SHORT',-.001,'normal'),
 ('LONG',.001,'duplicate'),('SHORT',.001,'duplicate_restart'),('SHORT',-.001,'restart')])
def test_funding_case(side,rate,mode):
    r=run_case(side,rate,mode)
    assert r['passed']
    assert r['funding_execution_count']==1
    assert r['signed_funding_cashflow']!=0
    assert abs(r['collateral_delta']-r['signed_funding_cashflow'])<1e-10
    if mode.startswith('duplicate'):
        assert r['duplicate_delivery_count']==1
