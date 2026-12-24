# Project operating rules

Read `docs/architecture/TRADING_PROJECT_HANDOFF_V2.md`, `RUNTIME_HOST_MAP_V2.md`,
`CURRENT_RESEARCH_STATE_V2.md`, and `OPERATIONS_RUNBOOK_V2.md` first. V1 documents
are historical evidence and remain available for provenance only.
Read `ROADMAP.md` for research governance. These instructions apply to Codex,
Antigravity, Cursor, and future IDE agents.

- Never confuse S13 and S7: S13 is compute/research/model/UI and disposable cache;
  S7 is the source of truth for market data, storage, and PostgreSQL.
- Begin every SSH connection with `hostname`, `whoami`, `pwd`; verify the expected
  identity and stop on mismatch. Never guess credentials or output secrets.
- Historical data flows exchange -> S7 -> S13. Do not collect historical data
  directly from exchanges onto S13.
- Git is implementation authority. Reconcile runtime hashes with committed Git.
  Never overwrite unexplained runtime drift or create an S13-only production fix.
- Never open OOS without an explicit WIP. Never change frozen research methodology
  after seeing results. DEVELOPMENT findings are not profitability evidence.
- One ACTIVE primary WIP at a time. REVIEW requires independent review/user
  acceptance before CLOSED. Never launch the next WIP automatically.
- The composite compose is complete. Never rerun compose/compose-bounded/all/atomic
  for this completed run. Preserve checkpoints, parts, shards, units, and logs.
- Shared-host finalization limits are MemoryHigh=10G and MemoryMax=12G; monitor RSS.
  Do not inherit the obsolete compose service's 16G/18G resource override.

## Canonical Linux development

- Canonical S13 Git source is /home/sergey/projects/traiding_pilot; all project development, tests, research computation, CUDA training, and Git operations run on S13 Linux. Windows is transport/control only.
- S7 at wanga@100.80.226.124 remains read-only market-data authority. Do not modify its data or services.
- Model training requires a separately authorized and registered research WIP. The dataset-only restriction in the historical dataset WIP does not apply to a new authorized WIP.
- Do not access locked OOS or 2021 RUN2 data unless a specific WIP explicitly authorizes that access. Preserve frozen models and historical results.
- Preserve unexplained runtime/source divergence and unrelated local changes. Never reset, clean, force-push, or overwrite another checkout to reconcile source.

## Repository-scoped GitHub access from S13

- The canonical `wanga1712/traiding_pilot` checkout on S13 uses the dedicated ED25519 Deploy Key `~/.ssh/github_traiding_pilot_s13`; never use keys belonging to another repository or project.
- S13 SSH config uses the isolated alias `github-traiding-pilot` with `IdentitiesOnly yes` and `StrictHostKeyChecking yes`. Keep host-key verification enabled and preserve `~/.ssh/known_hosts`.
- This repository's `origin` must use `git@github-traiding-pilot:wanga1712/traiding_pilot.git`. Do not change global Git or SSH authentication for other repositories.
- The Deploy Key is repository-scoped and has write access. Keep the private key on S13 with mode `600`; never copy it to Windows, print it, or store it in Git, logs, or bundles. No OAuth token is used for pushes.
- Before publishing, verify `ssh -T github-traiding-pilot`, confirm the expected WIP branch and clean tree, fetch `origin`, and check that the remote branch is an ancestor of local HEAD. Push only by fast-forward, never with force; then compare the full local and remote commit SHAs.


## Verified Trading Pilot placement

The cross-machine registry is the first navigation source for server work.
For Trading Pilot, the canonical development checkout is
`/home/sergey/projects/traiding_pilot` on S13. The active Stage 04F research
worktree is `/home/sergey/projects/traiding_pilot_stage04f_clean`, branch
`wip/stage04f-protected-trade-plan-dataset`. Read root `WIP.md` for the
primary WIP, then the named report and only task-relevant documents. Confirm
HEAD and worktree state before changes. Use `git worktree list` to identify
the active checkout; do not infer role from a directory name.

Management checkpoints are under
`/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1/outcomes/checkpoints`.
Read current progress with `stage04f-management-status`. Do not use a
historical log or static document as live status. `/opt/traiding_pilot` is
an older, dirty checkout and is not the active research worktree.
