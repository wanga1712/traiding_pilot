# Host hardware inventory — Git evidence only

Recorded 2026-12-23; no live host query. UNKNOWN means not established by
reviewed project evidence, not absent. Never infer hardware from a hostname
or assume idle capacity from a past benchmark.

| Field | S7 | S13 |
|---|---|---|
| Role | Canonical market data/storage/PostgreSQL | Compute/research/models/UI/cache |
| CPU model / physical cores / threads | UNKNOWN | UNKNOWN |
| Installed RAM / swap | UNKNOWN | UNKNOWN |
| OS release / kernel | UNKNOWN | UNKNOWN |
| Disk devices / total/free capacity / mount layout | UNKNOWN | Historical root /dev/sda5 ext4; capacity UNKNOWN |
| GPU / VRAM | UNKNOWN | NVIDIA GTX 1660 SUPER / 6144 MiB (2026-11-11) |
| NVIDIA driver / reported CUDA | UNKNOWN | 595.99.02 / 13.2 (2026-11-11) |
| Python / CatBoost | UNKNOWN | Python 3.12.3 / CatBoost 1.2.10 in November GPU experiment |
| Current utilization / free resources | UNKNOWN | UNKNOWN |
| Night schedule | UNKNOWN | Historical nightly suspend timer; current schedule UNKNOWN |

Evidence:
- [GPU WIP report](../wip/TRADING-PILOT-GPU-AI-TRADING-POLICY-1.md),
  [gate0](../wip/TRADING-PILOT-GPU-AI-TRADING-POLICY-1/gate0/gate0_evidence.json).
- [September boot/resume preflight](../../artifacts/MULTITF-COMPOSITE-SIGNAL-SEARCH-1/boot_resume_durability_preflight_report_v1.json).
- [Historical host map](RUNTIME_HOST_MAP_V1.md); current network route
  [V2](RUNTIME_HOST_MAP_V2.md).

Inventory needed on each host after identity verification: `lscpu`, `free -h`,
`swapon --show`, `cat /etc/os-release`, `uname -r`, `lsblk`, `df -h`,
`findmnt`, and on GPU host `nvidia-smi` (if installed). Record date,
capacity, current usage, storage ownership, reserve, and schedule. Do not
install software or change state to collect inventory; never publish secrets.
