import hashlib
import json
import subprocess
import time
from datetime import datetime, time as wall_time
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT = Path('/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_expanded_entry_full_v1')
PREF = Path('/var/lib/stage04f-expanded-entry-preflight')
GEN = Path('/var/lib/stage04f-expanded-entry')
MSK = ZoneInfo('Europe/Moscow')

def schedule_pause_should_clear(now=None):
    local = (now or datetime.now(MSK)).astimezone(MSK)
    clock = local.time().replace(tzinfo=None)
    return wall_time(6, 50) <= clock < wall_time(22, 55)

def main():
    progress_path = PREF / 'progress.json'
    saw_running = False
    while True:
        progress = json.loads(progress_path.read_text()) if progress_path.exists() else {}
        status = progress.get('status')
        if status == 'RUNNING':
            saw_running = True
        if status == 'ERROR' and saw_running:
            raise SystemExit('preflight failed: ' + str(progress.get('last_error')))
        if status == 'PASS':
            break
        time.sleep(30)
    manifest = json.loads((ROOT / 'prepared_state_manifest_v3.json').read_text())
    audit = json.loads((ROOT / 'snapshot_audit_v1.json').read_text())
    parity = json.loads((PREF / 'parity/checkpoint_resume_parity.json').read_text())
    if manifest.get('status') != 'PREPARED_AUDIT_PASS' or manifest.get('state_count') != 11630 or manifest.get('expected_outcomes') != 662910:
        raise SystemExit('preflight manifest gate failed')
    if audit.get('status') != 'PASS' or audit.get('state_count') != 11630 or audit.get('expected_outcomes') != 662910:
        raise SystemExit('preflight audit gate failed')
    if parity.get('status') != 'PASS' or parity.get('exact_snapshot_hash_parity') is not True or parity.get('continuous_snapshot_sha256') != parity.get('resumed_snapshot_sha256'):
        raise SystemExit('checkpoint parity gate failed')
    for name in ('entry_states_v3.parquet', 'entry_features_v3.parquet'):
        digest = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        if digest != manifest['artifacts'][name]:
            raise SystemExit('prepared artifact hash mismatch: ' + name)
    progress = GEN / 'progress.json'
    if progress.exists() and json.loads(progress.read_text()).get('status') == 'COMPLETE':
        print('generation already complete')
        return 0
    if any((GEN / name).exists() for name in ('MANUAL_STOP', 'BLOCKED')):
        print('generation launch suppressed by manual stop or acceptance block')
        return 0
    pause = GEN / 'SCHEDULE_PAUSE'
    if pause.exists():
        if schedule_pause_should_clear():
            pause.unlink()
            print('cleared stale SCHEDULE_PAUSE after verified preflight in the active window')
        else:
            print('generation launch suppressed by scheduled night pause')
            return 0
    if subprocess.run(['/usr/bin/systemctl', 'is-active', '--quiet', 'stage04f-expanded-entry.service']).returncode == 0:
        print('generation service already active')
        return 0
    subprocess.run(['/usr/bin/systemctl', 'start', '--no-block', 'stage04f-expanded-entry.service'], check=True)
    print('accepted preflight: generation start requested')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
