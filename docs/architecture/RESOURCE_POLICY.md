# Shared-host resource policy

Read before training, large backtests, heavy finalization, parallel compute,
or deployment. This is a conservative operational gate, not a measured global
allocation; host capacity and other projects are not yet inventoried.

## Evidence and limits
- S13 completed composite finalizer: MemoryHigh=10G, MemoryMax=12G,
  CPUQuota=200%, Restart=no. Monitor RSS; old 16G/18G override is obsolete.
- Composite unit memory guard/RSS warning: 9G. Completed compose must not
  be rerun; preserving its unit is not permission to execute it.
- Bakeoff unit: MemoryHigh=10G, MemoryMax=12G, CPUQuota=200%, OMP/OpenBLAS/MKL
  threads=2 each, nice 10, Restart=on-failure. This is a historical job unit
  configuration, not authorization to launch a CLOSED WIP or a global budget.
- S13 GTX 1660 SUPER 6144 MiB. Historical CatBoost peak 5473 MiB; Qwen loaded
  VRAM 4,748,056,984 bytes (~4528 MiB). These separate observations cannot be
  added as a simultaneous measurement; they show potential severe contention.
- S7 stays canonical data/DB host. Do not move training or heavy backtests to
  S7 merely because S13 has no capacity. S7 mutation requires explicit scope.

## Preflight / concurrency
1. Verify host identity and authorized WIP; inspect hardware inventory,
   current CPU/RAM/swap/disk/GPU use, existing services/timers and planned
   maintenance. Inspect cgroup limits and remaining space before starting.
2. Determine required peak resource budget and reserve for critical
   neighboring applications. If actual free capacity or owners are unknown,
   stop and request verification; do not assume the single-job limit is free.
3. Do not run parallel GPU workloads unless verified capacity, isolated
   budgets and explicit authorization permit them. Do not evict Ollama or
   stop another workload to make space without separate permission.
4. Use per-job bounded CPU/thread/memory/time limits, monitored RSS and
   durable separate run directories/checkpoints. Preserve artifact history.
5. Stop the authorized job on unsafe resource levels according to its scope;
   never kill unrelated services, raise historical limits or reschedule
   host suspension automatically. Record observations and blockers.

Host-wide RAM/CPU/VRAM allocation, minimum reserves, disk thresholds,
cross-project schedules and resource isolation mechanism are UNKNOWN/TBD
pending read-only inventory and user approval. The planned
TRADING-AGENT-FOUNDATION-AND-RESOURCE-ISOLATION-1 remains PLANNED.
