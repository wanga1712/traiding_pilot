from __future__ import annotations
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_expanded_entry_full_v1')
PREF = Path('/var/lib/stage04f-expanded-entry-preflight')
PROJECT = Path('/home/sergey/projects/traiding_pilot_stage04f_clean')
RUNNER = PROJECT / 'phase3_staging/scripts/prepare_expanded_entry_checkpointed_v2.py'
LAUNCHER = PROJECT / 'phase3_staging/scripts/launch_expanded_entry_after_preflight_v1.py'
EXPECTED_SPLITS = {'TRAIN': 4224, 'DEVELOPMENT_VALIDATION': 7406}
EXPECTED_STATES = 11630
EXPECTED_OUTCOMES = 662910
LEGACY_RUNNER_SHA256 = '3c481d15b06eb56368b9b504851d61c6dbcdc6f619bf09032c67f56bcaa5c673'


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(payload, f, sort_keys=True, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        dirfd = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def verify_completed_outputs(root: Path, pref: Path, runner: Path) -> dict:
    progress_path = pref / 'progress.json'
    progress = json.loads(progress_path.read_text())
    if progress.get('status') != 'ERROR' or progress.get('last_error') != 'SystemExit(0)':
        raise ValueError('recovery is allowed only for the confirmed SystemExit(0) false error')
    manifest = json.loads((root / 'prepared_state_manifest_v3.json').read_text())
    audit = json.loads((root / 'snapshot_audit_v1.json').read_text())
    parity = json.loads((pref / 'parity/checkpoint_resume_parity.json').read_text())
    if manifest.get('status') != 'PREPARED_AUDIT_PASS' or audit.get('status') != 'PASS':
        raise ValueError('manifest or audit did not pass')
    if manifest.get('state_count') != EXPECTED_STATES or audit.get('state_count') != EXPECTED_STATES:
        raise ValueError('state population mismatch')
    if manifest.get('expected_outcomes') != EXPECTED_OUTCOMES or audit.get('expected_outcomes') != EXPECTED_OUTCOMES:
        raise ValueError('outcome population mismatch')
    if manifest.get('split_counts') != EXPECTED_SPLITS or audit.get('split_counts') != EXPECTED_SPLITS:
        raise ValueError('split counts mismatch')
    repro = manifest.get('reproducibility', {})
    if repro.get('independent_full_replays') != 2 or repro.get('snapshot_hash_parity') != 'PASS' or repro.get('feature_hash_parity') != 'PASS' or repro.get('checkpoint_resume_parity') != 'PASS':
        raise ValueError('manifest replay parity gates failed')
    if audit.get('replay_state_hash_parity') != 'PASS' or audit.get('replay_feature_hash_parity') != 'PASS' or audit.get('checkpoint_resume_parity') != 'PASS':
        raise ValueError('audit replay parity gates failed')
    if parity.get('status') != 'PASS' or parity.get('exact_snapshot_hash_parity') is not True or parity.get('continuous_snapshot_sha256') != parity.get('resumed_snapshot_sha256'):
        raise ValueError('exact checkpoint resume parity failed')
    source_hash = manifest.get('source_hashes', {}).get('expanded_replay_source_sha256')
    if not source_hash or source_hash not in {digest(runner), LEGACY_RUNNER_SHA256}:
        raise ValueError('runner provenance is neither the pinned active version nor the reviewed legacy checkpoint version')
    artifacts = manifest.get('artifacts', {})
    if set(artifacts) != {'entry_states_v3.parquet', 'entry_features_v3.parquet'}:
        raise ValueError('manifest artifact set mismatch')
    for name, expected in artifacts.items():
        path = root / name
        if digest(path) != expected or audit.get('artifact_sha256', {}).get(name) != expected:
            raise ValueError('parquet sha256 mismatch: ' + name)
    import pandas as pd
    states = pd.read_parquet(root / 'entry_states_v3.parquet')
    features = pd.read_parquet(root / 'entry_features_v3.parquet')
    if len(states) != EXPECTED_STATES or len(features) != EXPECTED_STATES:
        raise ValueError('parquet row count mismatch')
    if states['state_id'].isna().any() or states['state_id'].duplicated().any() or features['state_id'].isna().any() or features['state_id'].duplicated().any():
        raise ValueError('duplicate or null state_id in parquet')
    if set(states['state_id']) != set(features['state_id']):
        raise ValueError('state/feature key mismatch')
    if states.groupby('split').size().to_dict() != EXPECTED_SPLITS:
        raise ValueError('actual parquet split counts mismatch')
    if set(states['allocation_spot_fraction'].astype(float)) != {0.4, 0.6}:
        raise ValueError('allocation population mismatch')
    if (pd.to_datetime(states['available_at'], utc=True) > pd.to_datetime(states['decision_at'], utc=True)).any():
        raise ValueError('future state availability')
    if (pd.to_datetime(features['available_at'], utc=True) > pd.to_datetime(features['decision_at'], utc=True)).any():
        raise ValueError('future feature availability')
    if len(states) * 19 * 3 != EXPECTED_OUTCOMES:
        raise ValueError('derived outcome count mismatch')
    if audit.get('nonflat_states') != 0 or audit.get('future_available_features') != 0:
        raise ValueError('safety/causality audit gate failed')
    return {'state_count': len(states), 'feature_count': len(features), 'expected_outcomes': EXPECTED_OUTCOMES, 'split_counts': EXPECTED_SPLITS, 'artifact_sha256': artifacts}


def main() -> int:
    PREF.mkdir(parents=True, exist_ok=True)
    with (PREF / 'recovery.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        progress_path = PREF / 'progress.json'
        progress = json.loads(progress_path.read_text()) if progress_path.exists() else {}
        if progress.get('status') != 'ERROR' or progress.get('last_error') != 'SystemExit(0)':
            return 0
        verified = verify_completed_outputs(ROOT, PREF, RUNNER)
        progress.update(status='PASS', last_error=None, recovery='verified outputs; swallowed SystemExit(0) corrected without replay', recovery_verified_utc=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(), **verified)
        atomic_json(progress_path, progress)
        active = subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'stage04f-expanded-entry-preflight.service']).returncode == 0
        if not active:
            subprocess.run(['/opt/CRM_Streamlit/.venv313/bin/python', str(LAUNCHER)], check=True)
        return 0

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f'recovery verification failed: {exc}', file=sys.stderr)
        raise
