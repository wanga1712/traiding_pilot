# Runtime host map V2

This is the current network authority as of 2026-09-22. S13 (`s13`, user
`sergey`, Tailscale `100.113.185.90`) is the compute and UI host. S7 (`s7`,
user `wanga`, Tailscale `100.80.226.124`) is the market-data and PostgreSQL
authority. The canonical workstation SSH config is
`C:\Users\Lenovo\Documents\customization_windows\ssh-config-s7-s13.conf`.

Use the aliases with that config and begin each connection with
`hostname; whoami; pwd`. The workstation key is `~/.ssh/id_vpn_home`. From
S13 to S7, the verified existing route uses `/home/sergey/.ssh/id_to_nyx` and
`wanga@s7`; no key material is recorded here.

Both nodes report `RouteAll=false` and no exit node. The old 10.8.x addresses,
Amnezia, and `mint-vpn` are historical references only. Runtime defaults use
`wanga@s7` and `sergey@s13` so Tailscale DNS remains the source of truth.


## Trading Pilot placement and runtime (verified 2026-12-24)

S13 is the project development, research, compute and UI host; S7 remains the
market-data, storage and PostgreSQL authority. Canonical development checkout:
`/home/sergey/projects/traiding_pilot`. Active research worktree:
`/home/sergey/projects/traiding_pilot_stage04f_clean`, branch
`wip/stage04f-protected-trade-plan-dataset`, HEAD
`6ba2006d3c6a6976d3442a21218450e8f0d5e093`. The worktree was clean during
the audit.

Management checkpoints are under
`/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints`.
Use the read-only `stage04f-management-status` command for dynamic status.
The separate `/opt/traiding_pilot` checkout is an older dirty checkout and
not the active compute worktree. The
`/home/sergey/projects/traiding_pilot_counterfactual_action_value_v2`
worktree contains local uncommitted changes and is not the running Stage 04F
worktree. Preserve both without cleanup or forced switching.

The canonical development checkout is on a source-recovery WIP branch with
no upstream; its exact HEAD and the active research worktree HEAD are separate.
Do not merge research code as part of documentation reconciliation. Consult
the Git registries and project report for per-checkout refs and commit
reconciliation.
