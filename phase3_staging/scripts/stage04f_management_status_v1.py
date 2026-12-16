#!/usr/bin/env python3
import datetime as dt
import glob
import json
import os
import subprocess
import time

STATUS = "/var/lib/stage04f-management/progress.json"
BASE = "/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints"
CG = "/sys/fs/cgroup/system.slice/stage04f-management.service"
EXPECTED_PARENTS = 304
EXPECTED_STATES = 135518
EXPECTED_OUTCOMES = 2439324
MEASURED_OUTCOMES_PER_SECOND = 576.0 / 167.86
CALENDAR_AVAILABILITY = 0.64

def read_text(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""

def cpu_usec():
    for line in read_text(CG + "/cpu.stat").splitlines():
        if line.startswith("usage_usec "):
            return int(line.split()[1])
    try:
        return int(read_text(CG + "/cpuacct.usage")) // 1000
    except ValueError:
        return 0

try:
    with open(STATUS) as f:
        d = json.load(f)
except Exception as exc:
    d = {"status": "NOT_STARTED", "error": str(exc)}

started_wall = ""
try:
    started_wall = subprocess.check_output(
        ["systemctl", "show", "stage04f-management.service",
         "-p", "ExecMainStartTimestamp", "--value"],
        text=True, timeout=3).strip()
    started_dt = dt.datetime.strptime(started_wall, "%a %Y-%m-%d %H:%M:%S %Z")
    started_epoch = time.mktime(started_dt.timetuple())
    elapsed = max(0.0, time.time() - started_epoch)
except Exception:
    elapsed = None
cpu_before = cpu_usec()
time.sleep(1)
cpu_after = cpu_usec()
d["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
d["elapsed_wall_seconds"] = round(elapsed, 1) if elapsed is not None else None
d["accumulated_compute_time_seconds"] = round(cpu_after / 1_000_000, 1)
d["current_cpu_utilization_percent_of_4_logical"] = round(max(0, cpu_after - cpu_before) / 40_000, 1)
d["current_ram_bytes"] = int(read_text(CG + "/memory.current") or "0")
d["peak_ram_bytes"] = int(read_text(CG + "/memory.peak") or "0")
mem_events = dict(line.split() for line in read_text(CG + "/memory.events").splitlines() if len(line.split()) == 2)
d["oom_events"] = int(mem_events.get("oom_kill", "0"))
files = glob.glob(BASE + "/*.json")
d["checkpoint_files"] = len(files)
d["checkpoint_bytes"] = sum(os.path.getsize(x.replace(".json", ".parquet")) for x in files if os.path.exists(x.replace(".json", ".parquet")))

if d.get("status") == "ENUMERATING":
    done = int(d.get("enumeration_completed", 0))
    total = int(d.get("enumeration_total", EXPECTED_PARENTS))
    d["enumeration_parents_per_second"] = round(done / elapsed, 6) if elapsed and done else 0.0
    enum_remaining = (elapsed / done * (total - done)) if elapsed and done and total > done else (0.0 if done >= total else None)
    outcome_remaining = EXPECTED_OUTCOMES / MEASURED_OUTCOMES_PER_SECOND
    d["estimated_remaining_enumeration_seconds"] = round(enum_remaining, 1) if enum_remaining is not None else None
    d["estimated_remaining_outcomes_compute_seconds"] = round(outcome_remaining, 1)
    d["current_outcomes_per_second"] = 0.0
    d["completion_percentage"] = 0.0
    d["estimated_remaining_compute_seconds"] = round(enum_remaining + outcome_remaining, 1) if enum_remaining is not None else None
    d["estimated_calendar_completion"] = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=(enum_remaining + outcome_remaining) / CALENDAR_AVAILABILITY)).isoformat() if enum_remaining is not None else None

tmp = STATUS + ".partial"
with open(tmp, "w") as f:
    json.dump(d, f, sort_keys=True, indent=2)
    f.write("\n")
os.replace(tmp, STATUS)
print(json.dumps(d, sort_keys=True, indent=2))
