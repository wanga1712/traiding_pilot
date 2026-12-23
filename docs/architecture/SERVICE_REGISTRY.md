# Service and cross-project inventory — project evidence

Recorded 2026-12-23, no live inspection. Configured/observed historically does
not mean running now. Current status of every service below is UNKNOWN unless
verified during the current authorized host session.

| Service/workload | Host | Last documented evidence and constraint |
|---|---|---|
| PostgreSQL 17/main | S7 | Online at Sep 2026 audit; do not stop/restart/migrate |
| Tailscale | S7/S13 | Verified routes 2026-09-22; do not change routes/exit nodes |
| Trading Research Cockpit / expert_app | S13 | UI port 8055, deployed Aug 31; historical pkill/nohup scripts, not verified as supervised |
| multitf-composite-search.service | S13 | Completed and disabled per accepted evidence; NEVER rerun completed compose |
| multitf-composite-finalize-repaired-20260921.service | S13 | Historical completed finalization; preserve unit/logs |
| probability-model-bakeoff.service | S13 | Committed unit; bakeoff CLOSED, do not start again automatically |
| Ollama / qwen2.5:7b | S13 | Loaded in Nov GPU WIP; current process/model occupancy unknown |
| CatBoost GPU tasks | S13 | Verified Nov research runs; not a proven persistent service |
| crm_s13_scheduled_suspend_timer (evidence label) | S13 | Nightly suspend documented Sep; exact systemd unit name/current schedule unknown |
| Bybit futures live recorder | S7 | PLANNED, no running collector confirmed |

Evidence: [V1 host map](RUNTIME_HOST_MAP_V1.md), [composite unit](../../phase3_staging/_multitf_composite_search.service),
[bakeoff unit](../../deploy/systemd/probability-model-bakeoff.service),
[cockpit report](../wip/TRADING-RESEARCH-COCKPIT-FOUNDATION-1.md),
[GPU report](../wip/TRADING-PILOT-GPU-AI-TRADING-POLICY-1.md),
[boot/resume evidence](../../artifacts/MULTITF-COMPOSITE-SIGNAL-SEARCH-1/boot_resume_durability_preflight_report_v1.json).

Other projects (CRM, procurement collection, background jobs) may share
resources. Except for the CRM suspend evidence above, their actual presence,
host placement, DBs, ports, units and schedules are UNKNOWN in this repository.
Do not conclude that unlisted workloads are absent or expendable.

Before starting a load, inspect active services, timers, process ownership and
resource use, listeners, containers if present, related job/maintenance windows
and known critical workloads. Record verified owner, unit/process, host, port,
dependencies, schedule, resource budget, restart policy and permitted
concurrency. Do not stop/restart a neighbor or run legacy deploy scripts.
Never dump process environments, secrets or full command lines that may include them.
