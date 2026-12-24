## Current-source navigation
For server work, first read /home/sergey/AGENTS.md on S13. Use the canonical checkout as a Git client only. Refresh remote refs with read-only `git fetch origin main wip/stage04f-protected-trade-plan-dataset`; never switch worktrees, assign upstreams, or change the working tree for navigation.

The mandatory project authority is `git show origin/main:AGENTS.md`, then `git show origin/main:WIP.md`. Never use local checkout copies of AGENTS.md or WIP.md to identify current instructions or WIP because they can be stale or untracked by an upstream. If origin/main cannot be refreshed/read, stop WIP-dependent work and report the blocker.

Resolve the branch, worktree and report named by origin/main:WIP.md. Read branch-specific files with `git show origin/<branch>:<path>` and verify the referenced path exists there. Inspect local HEAD/status separately without switching. For relevant files absent from the active branch, consult the matching origin/main file. Do not assume paths are shared between branches.

At startup read only the infrastructure registry, this file and authoritative root WIP. Read task-relevant documents as needed; avoid broad inventory and historical bulk reads.

# Project operating rules (all IDE/AI agents)

## Start here — minimal context
Read the authoritative `origin/main:AGENTS.md` and `origin/main:WIP.md` only at session start, after refreshing refs as described above. Verify the current Git HEAD
and working-tree state (remote HEAD if using GitHub API). Read the exact task
scope and relevant code/tests. Do not load the whole repository, archived
roadmap, historical WIPs, logs, large CSV/JSON/Parquet or binary artifacts by
default. Use targeted search, selected lines, manifests and compact summaries.
Do not repeat proven checks unless inputs changed or the task requires it.

Read additional documents only when relevant:

| Task | Required context |
|---|---|
| New WIP, dependencies, status change | `ROADMAP.md`, target WIP report |
| Research, data splits, model or simulator | `docs/research/RESEARCH_RULES.md`, target WIP report/frozen spec |
| SSH, deployment, host operations | Current host map and runbook from the branch where each file exists |
| Database or market storage | `docs/architecture/DATABASE_REGISTRY.md` |
| Service, training, heavy compute or parallel job | `docs/architecture/SERVICE_REGISTRY.md`, `RESOURCE_POLICY.md`, `HOST_HARDWARE_INVENTORY.md` (same directory) |
| Historical result | Exact report under `docs/wip/`; archive only for missing detail |

## Non-negotiable rules
- Git (origin/main) is implementation authority. Reconcile runtime hashes;
  never overwrite unexplained runtime drift or make S13-only production fixes.
- S13 = compute/research/model/UI and disposable cache; S7 = canonical market
  data, storage and PostgreSQL. History flows exchange -> S7 -> S13; never
  collect historical data directly onto S13 from an exchange.
- Begin every SSH connection with `hostname; whoami; pwd`. Verify expected
  identity, stop on mismatch. Never guess credentials, disable host checking
  or output secrets. No deploy/restart/migration or other runtime mutation
  without explicit authorized scope.
- One ACTIVE primary WIP. REVIEW requires independent review/user acceptance
  before closure. Never auto-start the next WIP. Explicitly authorized
  non-research documentation/audit work must not replace the primary WIP.
- Never open locked OOS without an explicit WIP; never change frozen research
  methodology after seeing results. DEVELOPMENT is not profitability evidence.
- Completed composite compose: never rerun compose/compose-bounded/all/atomic
  for that run. Preserve checkpoints, parts, shards, units and logs.
- Earlier compute tasks documented MemoryHigh=10G and MemoryMax=12G. Stage 04F
  has a separately documented MemoryHigh=14G and MemoryMax=16G configuration.
  These are workload-specific records, not a conflict to resolve by changing
  the live unit. Preserve the observed Stage 04F configuration and monitor RSS.
- Heavy jobs require a fresh resource/service preflight; no parallel GPU
  workloads without verified headroom and explicit authorization.

`WIP.md` controls current primary scope; `ROADMAP.md` is the WIP index and
dependency authority. Stop on conflicting status/scope; do not resolve by
guessing or silently changing research history. V1/V2 research-state and
handoff documents and the historical roadmap are provenance, not startup
instructions.


## Verified Trading Pilot placement

The cross-machine registry is the first navigation source for server work.
For Trading Pilot, the canonical development checkout is
`/home/sergey/projects/traiding_pilot` on S13. The active Stage 04F research
worktree is `/home/sergey/projects/traiding_pilot_stage04f_clean`, branch
`wip/stage04f-protected-trade-plan-dataset`. Read `origin/main:WIP.md` for the
primary WIP, then the named report and only task-relevant documents. Confirm
HEAD and worktree state before changes. Use `git worktree list` to identify
the active checkout; do not infer role from a directory name.

The live Management generation stores checkpoints under
`/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints`.
Read current progress with `stage04f-management-status`. Do not use a
historical log or static document as live status. `/opt/traiding_pilot` is
an older, dirty checkout and is not the active research worktree.
