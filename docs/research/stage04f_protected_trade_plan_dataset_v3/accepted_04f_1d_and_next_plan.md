# Accepted 04F.1D and next planned work

Date: 2026-12-15. Acceptance authority: explicit user REVIEW ACCEPTED / FINAL_STATUS=PASS.
04F.1D CLOSED; parent WIP ACTIVE; full 04F dataset INCOMPLETE.
Accepted technical evidence: `verification_04f_1d/verification_manifest_v3.json`.
No code, simulator, selection policy or frozen methodology is changed here.

## Next planned block within the existing WIP

The existing representative entry/trade-plan pilot and 1/2-worker benchmark is next.
There is no separately registered next primary WIP or authorized new architecture.
Do not invent a new primary WIP or start management generation/training.

Objectives: quantify performance on at least 32 causally selected eligible entry
states across both splits and allocations, all nine SL/TP combinations and both
directions; verify deterministic economics and practical resource requirements.
Selection must be deterministic and frozen before outcome evaluation, never by
future PnL. Reuse compatible completed work; do not repeat the one-state pilot.

Inputs: 304 rebuilt states and 81 causal feature columns (60 market, 21 portfolio),
serialized account/context snapshots, committed prepared-state identities and
hashes, verified 2020 futures/mark/spot/funding sources, frozen simulator and
current repaired generator; published dataset/feature/action/input contracts.
Preserve the original incompatible 57-row checkpoint separately.

Outputs: `execution_benchmark_v3.json`, pilot outcome parquet on S13, compact
pilot accounting/integrity/safety evidence, economic hashes for both worker counts,
checkpoint manifest and measured full-workload estimate. Large data stays on S13.

Acceptance: same eligible workload at 1 and 2 workers, identical economic hashes;
measured wall time, CPU utilization, aggregate peak RSS, states/branches/outcomes/
market events per second, disk bytes per state and checkpoint cost. MemoryHigh=10G,
MemoryMax=12G. Accounting residual <=1e-8 USDT, zero accounting failures, unique
candidate/horizon keys and exactly one WAIT per state/horizon; identical initial
snapshots/endpoints. Infeasible/unfilled outcomes retain actual status; safety
coverage is measured, not inferred from empty collections. Select workers using
measured throughput; do not fabricate runtime estimates. Runtime remains unknown
until this representative benchmark is executed. No training or external inference.

## Current sample adequacy

TRAIN: 116 allocation states / 58 unique timestamps.
VALIDATION: 188 allocation states / 94 unique timestamps.
Both allocations describe the same 152 market times; candidate plans and horizons
are repeated alternatives, not independent samples. Full entry grid has at most
5776 state/candidate branches and 17328 horizon rows (before rejection/status
coverage), not 17328 independent market observations. Only 228 checkpoint outcomes
were verified in the four-state replay; full generation is not complete.

This supports pipeline/accounting/causality checks and a bounded pilot. Sufficiency
for robust model comparison or generalization is not established: 58 training
market times, 81 input features, correlated target windows and a selected SMA-flat
population create substantial statistical limitations. Do not equate state count,
branch count or technical PASS with predictive quality. Management population and
class/event coverage remain unmeasured. No model is trained or selected here.

## Split boundary audit

Measured source SHA and all-row boundary results are in
`verification_04f_1d/accepted_split_coverage_v3.json`.

| Split | States | Unique times | First decision UTC | Last decision UTC | Latest 168h target end UTC |
|---|---:|---:|---|---|---|
| TRAIN | 116 | 58 | 2020-03-21 10:00 | 2020-06-17 21:00 | 2020-06-24 21:00 |
| DEVELOPMENT_VALIDATION | 188 | 94 | 2020-07-03 00:00 | 2020-12-07 21:00 | 2020-12-14 21:00 |

All 304 entry windows checked: cross-split targets=0, shared decision timestamps=0.
TRAIN 168h windows finish before July 1; VALIDATION starts after the July 2
24h embargo; its 168h endpoints remain before 2021. Consequently shorter horizons
also stay within boundaries. Shared historical feature lookbacks are causal, not
future-target leakage. Within-split overlapping targets still cause dependence.
This audit does not certify future management targets: each management decision
must independently satisfy its full target window and split rules.

## Existing expansion scope

The frozen 04F contract already requires completing all eligible entry/trade-plan
outcomes and generating causal management states from protected trajectories across
the fixed grid, then evaluating feasible actions versus HOLD. This expands action
and management coverage; it does not automatically expand independent entry times.
If management volume is impractical, freeze the deterministic bounded sampling
protocol before economic targets. Population counts and inclusion rates are required.

No existing approval here permits new years/instruments, OOS/RUN2 access, synthetic
market entries, replacing SMA state selection or broadening entry trajectories.
Expanding the 152 unique entry timestamps through a new entry-state methodology
requires separate agreement before implementation. Do not relax lookbacks, gap,
purge or embargo gates to increase counts. No next activity has started.
