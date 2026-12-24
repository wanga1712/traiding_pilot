# STAGE04F Management autonomous execution evidence

Status at preparation: preflight PASS; full generation authorized; not yet started.

## Frozen population and controls

- 135,518 states; 4,910 unique timestamps; 5,146 candidate trajectories.
- 53,740 TRAIN and 81,778 DEVELOPMENT_VALIDATION states.
- 2,439,324 expected candidate/action/horizon outcomes.
- The full population workload manifest is written after snapshot capture and
  validation, immediately before outcome target computation.
- Corrected Full Entry source is the accepted content-addressed cache; its
  81 causal features have post_fix_feature_mismatches=0.
- time_since_last_management_decision is serialized in minutes, absent
  history is null in model input, and controller internals retain infinity.

## NumPy and benchmark parity

The NumPy market-array path matches the pandas path on the same captured state:
18/18 outcome rows, identical execution statuses, equal economic row hash, and
zero terminal-equity delta. The 32-state representative selection yielded:

| Workers | Wall time | Outcomes | Outcomes/sec | Accounting max residual |
|---:|---:|---:|---:|---:|
| 1 | 275.08 s | 576 | 2.0939 | 2.1097706914829928e-14 USDT |
| 2 | 167.86 s | 576 | 3.4314 | 2.1097706914829928e-14 USDT |

Worker 2 was 1.638x faster. Both runs had identical economic hash
b3afbb0d049d6ffd0d477abb03ee336b97de4e3f9cd3ad22af0574a02b346c92 and
identical execution status counts. Full details are in
management_numpy_benchmark_v1.json.

The complete regression suite passed 255/255 in 178.68 seconds on the corrected
feature cache. Controlled SIGTERM after an atomic checkpoint exited safely;
resume reused the checkpoint and completed 36 outcomes for two states without
duplicates. Accounting residual remained below 1.4e-14 USDT.

## Resource and autonomous schedule

The systemd workload is configured for two workers with affinity CPUs 0,1,4,5
(two physical cores plus their HT siblings), MemoryHigh=14G, MemoryMax=16G,
and single-threaded numerical libraries. It yields to the existing server sleep
schedule at 22:55 and a guarded persistent timer resumes at 06:50; no power
schedule or other service is changed. Manual STOP and any gate failure block
automatic restart.

The measured outcome-generation estimate is 710877 seconds
(8.23 active days). At the server's approximately 64% weekly
availability, the initial calendar estimate is about 12.9
days, excluding full-population snapshot enumeration and final audits. The
progress manifest will replace this projection with observed throughput and
completion estimate once generation starts.

## Start and progress interfaces

Unit: stage04f-management.service
Checkpoint root: /var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints
Status command: stage04f-management-status

At the time this report was prepared, no Management targets had been mass-generated. This is a historical snapshot, not current progress. Use `stage04f-management-status` for the live generation state. Training, OOS/RUN2, management training, and live trading remain disabled.
