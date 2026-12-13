import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).parents[2]/'scripts'))
from run_stage04e_client_restart_v3 import run_case

@pytest.mark.parametrize('kind',('open_protected','lost_ack','partial_protective','fully_closed','funding','unresolved_protection'))
def test_client_restart_does_not_restore_exchange(kind):
    result=run_case(kind)
    assert result['pass'], result
    assert result['exchange_account_continued']
    assert result['missed_event_types']
