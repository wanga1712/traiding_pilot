# WIP — TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1

STATUS=REVIEW
PHASE=FIRST_ENTRY_AND_MANAGEMENT_TRAINING_COMPLETE; BASELINE_GATE_FAILED
HOST=S13
BRANCH=wip/stage04f-protected-trade-plan-dataset
WORKTREE=/home/sergey/projects/traiding_pilot_stage04f_clean
REPORT=docs/wip/TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1.md
LIVE_TRADING=NO
OOS_OPENED=NO
MODEL_TRAINING=COMPLETE; ACCEPTANCE=BLOCKED_GATE; STOP=YES

## Current scope

Stage 04F Full Management and Combined V3 acceptance is PASS and CLOSED. The
authorized first Entry and Management CatBoost training has completed from the
accepted 2020 DEVELOPMENT artifacts; both baseline gates failed. The 2021/RUN2 and OOS
windows remain locked. This is the same primary WIP; no parallel WIP is active.
Training was GPU-only, sequential, and snapshot-resumable. The S13 BLOCKED marker
prevents the 06:50 resume timer from restarting after the failed gates. Do not
launch policy simulation or restart training without new authorization.

Both models are complete and the service is inactive. Runtime artifacts remain at
`/var/lib/trading-pilot-model-training/artifacts`. Review evidence: `docs/research/stage04f_protected_trade_plan_dataset_v3/first_model_training_evidence_v1.json`.

## Prior WIP

`TRADING-PILOT-RISK-STATE-AND-TRADE-LIFECYCLE-REPAIR-1` remains in REVIEW
with its historical report and results preserved. Its former root pointer was
stale and has been reconciled to the already ACTIVE Counterfactual WIP. No
research WIP status was changed by the governance audit.

## Non-research governance audit

`TRADING-PILOT-PROJECT-GOVERNANCE-AND-SOURCE-RECONCILIATION-1` is in REVIEW
and does not replace or change the primary research WIP. See
[its report](docs/wip/TRADING-PILOT-PROJECT-GOVERNANCE-AND-SOURCE-RECONCILIATION-1.md).
