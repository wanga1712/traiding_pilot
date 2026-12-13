"""Delayed responses exercise real management submissions and rejection paths."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from run_stage04e_stale_requests_v3 import CASES,run_case
@pytest.mark.parametrize('kind,delay',CASES)
def test_stale_response(kind,delay):
 r=run_case(kind,delay)
 assert r['passed']
 if kind=='valid' and delay<=120:
  assert r['executions']==1 and r['attempted_submissions']==1
 else:
  assert r['executions']==0 and r['rejections']==1
