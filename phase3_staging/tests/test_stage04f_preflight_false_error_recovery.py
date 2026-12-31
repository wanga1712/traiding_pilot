import importlib.util
import json
from pathlib import Path
import pytest

SCRIPT = Path(__file__).parents[1] / 'scripts' / 'recover_expanded_entry_false_error_v1.py'
spec = importlib.util.spec_from_file_location('recover_preflight', SCRIPT)
recover_preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recover_preflight)
verify_completed_outputs = recover_preflight.verify_completed_outputs


def test_recovery_requires_exact_swallowed_system_exit(tmp_path):
    root = tmp_path / 'root'; pref = tmp_path / 'pref'
    pref.mkdir(); (pref / 'progress.json').write_text(json.dumps({'status':'ERROR','last_error':"RuntimeError('real failure')"}))
    with pytest.raises(ValueError, match='only for the confirmed SystemExit'):
        verify_completed_outputs(root, pref, Path(__file__))


def test_recovery_requires_error_status_not_running_or_pass(tmp_path):
    root = tmp_path / 'root'; pref = tmp_path / 'pref'
    pref.mkdir(); (pref / 'progress.json').write_text(json.dumps({'status':'RUNNING','last_error':None}))
    with pytest.raises(ValueError, match='only for the confirmed SystemExit'):
        verify_completed_outputs(root, pref, Path(__file__))
