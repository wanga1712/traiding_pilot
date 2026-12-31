import ast
import hashlib
import json
from pathlib import Path
import pandas as pd
import pytest

SCRIPT = Path(__file__).parents[1] / 'scripts' / 'prepare_expanded_entry_checkpointed_v2.py'
SOURCE = ast.parse(SCRIPT.read_text())
NAMES = {'checkpoint_compatible', 'completed_preflight_reusable', 'execute_and_record_errors'}
selected = [node for node in SOURCE.body if isinstance(node, ast.FunctionDef) and node.name in NAMES]
ns = {
    'Path': Path, 'json': json, 'hashlib': hashlib, 'pd': pd, '__file__': str(SCRIPT),
    'LEGACY_RUNNER_SHA256': '3c481d15b06eb56368b9b504851d61c6dbcdc6f619bf09032c67f56bcaa5c673',
}
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def atomic(path, value):
    Path(path).write_text(json.dumps(value))
ns['sha'] = sha; ns['atomic'] = atomic
exec(compile(ast.Module(body=selected, type_ignores=[]), str(SCRIPT), 'exec'), ns)


def test_system_exit_zero_is_not_recorded_as_error(tmp_path):
    progress = tmp_path / 'progress.json'
    with pytest.raises(SystemExit) as exc:
        ns['execute_and_record_errors'](lambda: (_ for _ in ()).throw(SystemExit(0)), progress)
    assert exc.value.code == 0
    assert not progress.exists()


def test_regular_exception_is_recorded_as_error(tmp_path):
    progress = tmp_path / 'progress.json'
    with pytest.raises(ValueError, match='bad input'):
        ns['execute_and_record_errors'](lambda: (_ for _ in ()).throw(ValueError('bad input')), progress)
    assert json.loads(progress.read_text())['last_error'] == "ValueError('bad input')"


def test_checkpoint_bridge_accepts_only_pinned_runner_hash(tmp_path):
    runner = tmp_path / 'runner.py'; runner.write_text('new runner')
    key = str(runner)
    cfg = {'hashes': {key: sha(runner), 'data': 'same'}, 'iterations': 4}
    old = {'hashes': {key: ns['LEGACY_RUNNER_SHA256'], 'data': 'same'}, 'iterations': 4}
    assert ns['checkpoint_compatible'](old, cfg, runner)
    changed_data = {'hashes': {key: ns['LEGACY_RUNNER_SHA256'], 'data': 'changed'}, 'iterations': 4}
    assert not ns['checkpoint_compatible'](changed_data, cfg, runner)
    unknown_source = {'hashes': {key: '0' * 64, 'data': 'same'}, 'iterations': 4}
    assert not ns['checkpoint_compatible'](unknown_source, cfg, runner)


def test_completed_pass_is_checked_before_replay_and_requires_parity(tmp_path):
    state = tmp_path / 'state'; root = tmp_path / 'root'; state.mkdir(); root.mkdir()
    runner = tmp_path / 'runner.py'; runner.write_text('current runner')
    cfg = {'hashes': {str(runner): sha(runner)}}
    artifacts = {}
    for name in ('entry_states_v3.parquet', 'entry_features_v3.parquet'):
        path = root / name; path.write_bytes(name.encode()); artifacts[name] = sha(path)
    split = {'TRAIN': 4224, 'DEVELOPMENT_VALIDATION': 7406}
    manifest = {'status':'PREPARED_AUDIT_PASS','state_count':11630,'expected_outcomes':662910,'split_counts':split,
        'source_hashes':{'expanded_replay_source_sha256':ns['LEGACY_RUNNER_SHA256']},
        'reproducibility':{'independent_full_replays':2,'snapshot_hash_parity':'PASS','feature_hash_parity':'PASS','checkpoint_resume_parity':'PASS'},'artifacts':artifacts}
    audit = {'status':'PASS','state_count':11630,'expected_outcomes':662910,'split_counts':split,'replay_state_hash_parity':'PASS',
        'replay_feature_hash_parity':'PASS','checkpoint_resume_parity':'PASS','nonflat_states':0,'future_available_features':0,'artifact_sha256':artifacts}
    (root/'prepared_state_manifest_v3.json').write_text(json.dumps(manifest)); (root/'snapshot_audit_v1.json').write_text(json.dumps(audit))
    (state/'progress.json').write_text(json.dumps({'status':'PASS','sentinel':'untouched'}))
    assert ns['completed_preflight_reusable'](state, root, cfg, runner)
    assert json.loads((state/'progress.json').read_text()) == {'status':'PASS','sentinel':'untouched'}
    manifest['reproducibility']['checkpoint_resume_parity'] = 'FAIL'
    (root/'prepared_state_manifest_v3.json').write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError, match='parity gates failed'):
        ns['completed_preflight_reusable'](state, root, cfg, runner)
    assert json.loads((state/'progress.json').read_text())['status'] == 'PASS'
