# Operations runbook V3

Current network authority: [RUNTIME_HOST_MAP_V2.md](RUNTIME_HOST_MAP_V2.md).
Use its existing Windows SSH configuration and aliases s13/s7 (or verified
S13 -> S7 route); do not use historical 10.8.x routes or old deploy scripts.
No new credential is required to be stored in Git. From a different execution
environment without the approved key/route, stop instead of guessing access.

For each new SSH connection, first run `hostname; whoami; pwd`; verify
expected identity (S13 sergey / historically sergey-System-Product-Name;
S7 wanga / historically nyx). Stop on mismatch. Use strict host-key checking,
batch mode and bounded connect/command timeouts. Do not expose keys or secrets.

## Read-only operational inventory (when separately authorized)
- Hardware: see [HOST_HARDWARE_INVENTORY.md](HOST_HARDWARE_INVENTORY.md).
- Services: `systemctl list-units --type=service --state=running`,
  `systemctl list-timers --all`, `systemctl show` targeted resource properties,
  `ss -ltn`, process names/CPU/RSS without secret-bearing args, GPU
  occupancy and container/service metadata if available.
- Databases: see [DATABASE_REGISTRY.md](DATABASE_REGISTRY.md).
  Check cluster and schema/size metadata only; respect locked OOS.
- Git/runtime: verify origin/main and deployed module SHA256; historical
  separate /opt checkout was dirty and not deployed authority. Do not reset
  either checkout or overwrite unexplained runtime drift.

For compute, read [RESOURCE_POLICY.md](RESOURCE_POLICY.md) and
[SERVICE_REGISTRY.md](SERVICE_REGISTRY.md) before starting. For a new deploy,
restart, migration, service change or S7 mutation, require an explicit
authorized WIP/scope and preflight; never execute legacy helper scripts
without reviewing network, identity, safety and ownership. No auto-start of
next WIP; no completed composite rerun, no model training/OOS access outside
the authorized WIP, no live trading without a separate explicit user decision.

Historical runbooks remain provenance; their old commands are not current
operational instructions.
