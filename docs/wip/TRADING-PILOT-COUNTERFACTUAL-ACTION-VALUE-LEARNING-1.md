# TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1

STATUS=REVIEW
MODE=CAUSAL-ACTION-DATASET-GPU-LEARNING-V2
HOST=S13
BASE_COMMIT=d77443f55cd4dbd2ad5fdf4d0f6d75c9cc686615
LIVE_TRADING=NO
OOS_ACCESS=NO
RUN2_2021_ACCESS=NO

## Frozen objective

Learn state-conditional expected incremental action value from isolated,
causal counterfactual portfolio branches. This is a new V2 value-learning
system, not the V1 best-action classifier. ENTRY and POSITION_MANAGEMENT
are separately modeled. Hard risk vetoes remain authoritative.

## Frozen data and split

Use the existing one-hour decision clock and causal feature registry after
verifying every feature's availability timestamp. Permitted timestamps are
2020-01-01 through 2020-12-31 only. TRAIN is decision_at in
[2020-01-01, 2020-07-01); DEVELOPMENT_VALIDATION is in
[2020-07-01, 2021-01-01). No 2021 rows, outcomes, RUN2 locks, or OOS are
opened. Purge full forward target windows at the split and embargo 24 hours.
Maximum measured horizon is 168 hours; primary learning horizon is 24 hours.
72h and 168h are diagnostics only. No target window may cross the permitted
2020 boundary or split boundary.

## State and action contract

Each state carries state_id, decision_at, available_at, causal market and
portfolio features, equities/margin, primary and hedge state, holding times,
liquidation distance, cycle drawdown, remaining risk, costs, averaging count,
and cycle_id. States come from existing permitted policy trajectories and
predeclared feasible portfolio scenarios. Synthetic states are labeled;
historical prices are never synthesized.

Feasible actions: FLAT={SKIP, OPEN_LONG, OPEN_SHORT}; PRIMARY={HOLD, EXIT,
REDUCE_POSITION, OPEN_HEDGE}; PRIMARY+HEDGE={HOLD, EXIT, REDUCE_POSITION,
CLOSE_HEDGE}. Reduce closes 50% of primary quantity subject to execution
constraints. EXIT closes the complete futures thesis including hedge; Spot
is untouched unless frozen portfolio rules require otherwise. Averaging is
retained only in historical baseline states and prohibited in policy branches.
Every state/action row records feasibility and an explicit infeasibility
reason; infeasible branches are never executed.

## Counterfactual contract

Clone identical portfolio/risk state for each feasible action. Execute at the
next causally available minute timestamp using the repaired execution
simulator and identical future minute path. Preserve fees, slippage, funding,
margin, mark-price liquidation, risk limits, order constraints, and cycle
isolation. After the first action use one frozen continuation: no new entries,
no averaging, no discretionary hedge changes, mandatory Risk Engine
protections remain active. At each 24/72/168h measurement endpoint close
remaining exposure for measurement. These endpoints do not mandate policy
holding periods. Compute gross/net PnL, costs, MAE/MFE, drawdown, minimum
equity, liquidation/risk flags, terminal reason, timestamps, and value bps.
Action value is 10000*(terminal_total_equity-initial_total_equity)/initial;
ENTRY incremental reference is same-state SKIP, MANAGEMENT reference is
same-state HOLD. Do not add post-hoc risk penalties.

## Frozen learning and validation

Train two new CatBoostRegressor models from scratch, one ENTRY and one
POSITION_MANAGEMENT, with action as an explicit feature and 24h incremental
value as target. GPU is mandatory: task_type=GPU, devices=0; no CPU fallback.
Use state-balanced weights; split/sample by state_id; fit preprocessing only
on TRAIN. Frozen bounded parameters: iterations=800, depth=6,
learning_rate=0.03, l2_leaf_reg=5, loss_function=RMSE, random_seed=20261208,
verbose=100. No hyperparameter search or post-validation parameter changes.
Run models sequentially. Freeze feature order, dataset/model hashes, params,
seed, logs, and GPU utilization evidence.

Validation compares TRAIN action-mean baseline, existing V1, and deterministic
SKIP/HOLD reference. Report MAE, RMSE, same-state ranking accuracy, top-action
realized utility, oracle regret, SKIP quality, action coverage, and liquidation
rate separately for ENTRY and MANAGEMENT. A model must beat its declared
baseline before policy simulation. No policy simulation on failure.

If both predictive gates pass, freeze policy to highest predicted feasible
incremental value versus SKIP/HOLD; choose SKIP/HOLD if no positive value.
Mandatory Risk Engine veto remains active. No fixed 24h exit. On DEVELOPMENT
only compare SPOT_ONLY_MATCHED_EXPOSURE, CATBOOST_V1, and V2 with 100 USDT,
10x isolated, allocations 60/40 and 40/60, no recapitalization, no leverage
optimization, and separate Spot/primary/hedge PnL, costs, liquidations,
drawdown, trades, holding time, churn, and final equity.

## Acceptance gates and artifacts

Before full computation, pass independent deterministic simulator scenarios
for accounting parity, branch isolation, and action feasibility. Dataset gates:
causal state/feature availability, branch isolation, accounting parity,
feasibility, no future features, target-boundary purge, and zero OOS access.
Report true feasible/positive/negative/selected counts per action without
balancing or fabricating observations. Unsupported actions stay unsupported.

Large runtime outputs live under
/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/:
research_spec_v2.json, runtime_preflight_v2.json, input_manifest_v2.json,
states_v2.parquet, state_action_outcomes_v2.parquet, action_coverage_v2.csv,
dataset_integrity_v2.json, entry_action_value_v2.cbm,
management_action_value_v2.cbm, model_manifest_v2.json,
training_metrics_v2.json, validation_metrics_v2.json,
gpu_training_log_v2.log. Policy artifacts are allowed only after the stated
gate. Commit code, tests, frozen specification, and compact evidence; never
commit or overwrite existing frozen datasets/models.

## Prohibitions

No 2021 RUN2/OOS access, Qwen, live trading, S7 mutation, service modification,
external recapitalization, model/result overwrite, or force push. S13 Linux is
the sole development/compute host; Windows is transport/control only.


## Stage 04C — exchange-native protective orders

**Status: IMPLEMENTED / HISTORICAL VERIFICATION PASS; REVIEW pending.** The revised
trade-plan architecture was frozen before outcomes in `docs/research/trade_plan_spec_v3.json`
(commit `21d0cc8d71d4d38711484a3c41d4b0a972a3659a`). Stage 04C adds exchange-side
STOP_LOSS/TAKE_PROFIT processing, separate exchange/client order state, reduce-only
fills, replacement, connectivity/reconciliation, and V3 execution snapshot wrapping
without changing V2 snapshots or accounting authorities.

Implementation/evidence: see `stage04c_manifest_v3.json` in the runtime artifact
root. The deterministic stage tests and full `tests/gpu_ai_policy` suite passed
(30 new protective-order tests; 97 total, including the 67-test baseline). Full-root
pytest collection was separately attempted and is blocked by the environment's
missing `dash` dependency in legacy `test_trading_run_v1.py`.

Historical verification used 2020 DEVELOPMENT minute/funding data only. It generated
16 LONG and 16 SHORT scenarios, each run connected, with model disabled after
protection, and client disconnected for 12 hours (96 branches total). Illustrative
verification parameters were fixed at 1 ATR stop / 2 ATR target, quantity 0.1;
no optimization was performed. All 96 branches triggered and filled one protective
order; no liquidations, ambiguous bars, unsupported sources, protection gaps,
unknown confirmations, duplicates, reversals, or accounting failures were observed.
Maximum absolute accounting residual was `1.4210854715202004e-14` USDT, and maximum
terminal-equity spread across the three connectivity modes was zero. This confirms
this sample's exchange-side protection equivalence, not strategy profitability or
policy quality. The source supplies combined volume, used as an available-quantity
proxy because futures-specific volume was not present.

## Stage 04D — dynamic trade-plan management

**Status: ACTIVE.** Scope is causal event-driven management of Stage 04C protected
positions. The frozen verification specification is
`docs/research/dynamic_management_spec_v3.json`; it preserves the 81 verified
features, defines 27 additional position-management state fields, six management
actions, event thresholds, candidate-level verification parameters, and event
ordering before any Stage 04D historical outcomes are generated. Execution is
restricted to 2020 DEVELOPMENT. No model training, real exchange calls, or live
trading is permitted. Evidence and final acceptance results will be appended here.

OOS/RUN2-2021 access, model training, external
recapitalization, real exchange API requests, and live trading remain zero/disabled.

## Stage 04E — connectivity and execution resilience

**Status: REVIEW accepted for the historical research simulator scope; parent WIP remains ACTIVE.** Independent review accepted the Stage 04E evidence at published HEAD `81b6c56160c22706afe4a182b69072b1bbab9b97`, frozen simulator implementation `baf375f9db1ea594292ae640999d5ef2a0b4c627`. The final manifest records 448 Experiment A branches, 210 Experiment B branches, 26 controlled fault cases, 20/20 mandatory gates, and no accounting failures. All 31 runtime artifacts matched the manifest SHA-256 hashes when Stage 04F began. This acceptance is limited to the tested simulator scope; it is not strategy profitability evidence.

## Stage 04F — protected trade-plan dataset

**Status: ACTIVE; representative benchmark CLOSED_PASS; Full Entry generation and technical dataset audit PASS; publication and SHA reconciliation pending.** Work remained on the existing isolated S13 WIP branch. The corrected feature cache was verified for all 304 eligible states and 81 causal features before generation. Full Entry ran with two workers under MemoryHigh=10G and MemoryMax=12G; large parquet outputs remain on S13. Management generation, training, external inference, OOS/RUN2, real exchange requests, and live trading remain disabled. See [Full Entry evidence](../research/stage04f_protected_trade_plan_dataset_v3/full_entry_generation_v3.md).


## Stage 04F.1D — CLOSED / PASS (2026-12-15)

Explicit user review accepted source/evidence HEAD
`c3c0c6ac8b6ed29894622983703bbac821013af7`, implementation
`b6fcb7b95be60c1cc7894663565a75414f63f69a`.
SL replay, independent 24/72/168h accounting, optimized flat continuation,
pilot/full parity and checkpoint resume all PASS. Feature mismatches 0;
causality 7/7; full GPU-policy regression 253. Main was unchanged.
Original 57-row checkpoint remains preserved; no reruns accompany this closure.

304 eligible rows are the complete eligible flat-state population of the
existing frozen historical SMA trajectories, representing 152 unique market
timestamps; they are not the complete universe of potential market entries.
Parent WIP stays ACTIVE. The representative benchmark and Full Entry generation
have since completed; publication and SHA reconciliation remain pending. Details: [acceptance and next plan](../research/stage04f_protected_trade_plan_dataset_v3/accepted_04f_1d_and_next_plan.md).

## Stage 04F Full Entry generation ? technical PASS; publication pending (2026-12-15)

The accepted representative benchmark closed PASS (255/255 regression evidence;
workers=2). Full Entry completed all 304 eligible states, 5,776 candidate branches,
and 17,328 outcomes. It reused 1,824 accepted benchmark outcomes and computed
15,504 outcomes. The corrected 81-feature cache had zero mismatches; accounting,
safety, checkpoint, split-boundary, uniqueness, WAIT-coverage, and economic-hash
gates passed. Runtime was 3,018.82 seconds, peak RSS 8,591,138,816 bytes, with no
OOM events. Large parquet files remain on S13. The existing WIP is not closed until
the documentation commit is published and origin SHA is reconciled.

Evidence: [Full Entry summary](../research/stage04f_protected_trade_plan_dataset_v3/full_entry_generation_v3.md),
[dataset manifest](../research/stage04f_protected_trade_plan_dataset_v3/full_entry_dataset_manifest_v3.json),
and [verification](../research/stage04f_protected_trade_plan_dataset_v3/full_entry_verification_v3.json).


## Stage 04F Management generator and population audit (2026-12-16)

Evidence: [population audit](../research/stage04f_protected_trade_plan_dataset_v3/management_population_audit_v1.md), [population manifest](../research/stage04f_protected_trade_plan_dataset_v3/management_population_manifest_v1.json), and [sampling proposal](../research/stage04f_protected_trade_plan_dataset_v3/management_sampling_protocol_proposal_v1.json). All 304 Entry parents yielded 135,518 eligible states. The 32-state pilot and workers=1/2 benchmark passed; corrected full regression passed 255/255. No mass targets were generated. Full Management generation awaits review of the target-free sampling proposal and unresolved absent-history feature serialization; parent WIP remains ACTIVE.

## Stage 04F Management full generation (2026-12-16)

Operator authorized the complete 135,518-state population; bounded sampling was
superseded. The time_since_last_management_decision model input is expressed
in minutes, serializes absent history as null, and leaves controller semantics
unchanged. NumPy implementation matched the prior implementation on the same
state (18/18 outcomes, identical execution statuses, zero terminal-equity
delta). The 32-state benchmark produced 576 outcomes at workers=1 in 275.08 s
and workers=2 in 167.86 s; hashes/status counts match, accounting residual was
2.1097706914829928e-14 USDT. The full regression suite passed 255/255 in
178.68 s. Controlled SIGTERM/resume retained an atomic checkpoint and produced
the same outcomes without duplicates.

Autonomous systemd execution is configured for workers=2, CPU affinity 0,1,4,5,
MemoryHigh=14G and MemoryMax=16G, with pause at 22:55 and guarded resume at
06:50. Detailed runtime and acceptance evidence is recorded in
../research/stage04f_protected_trade_plan_dataset_v3/management_autonomous_execution_v1.md.
Full generation is authorized; outcomes/audit are pending. Training remains off.


### Recovery note - prepared-cache compatibility gate (2026-12-16)

The first systemd enumeration attempt failed before producing outcomes because the prepared Entry cache recorded the previously accepted feature-registry source SHA while the current registry SHA changed only for the clarified Management serialization metadata. The prepared state/features and accepted Full Entry manifest remain intact. The management enumeration path now permits this exact case only when the Full Entry manifest is PASS, post-fix mismatches are zero, its recorded source hash equals the prepared-cache hash, and the registry contains the exact approved minutes/null/controller-unchanged semantics. The enumeration runner now copies that accepted Full Entry manifest into its isolated cache root so the predicate can be verified; all other source-hash mismatches still fail closed.

A one-parent isolated capture entered FULL_STATES 1 {} without the previous compatibility error and wrote only partial population/snapshot artifacts; it was stopped before outcomes and retained under /var/tmp/stage04f_registry_compat2/ with its log. Updated full regression: 255 passed, 30 warnings, 452.63 s. py_compile and git diff --check passed. The production unit remains guarded by its preserved BLOCKED marker until the verified fix is published and service preflight is rerun.


## Stage 04F final dataset acceptance — 2026-12-28

The existing Full Management population and Combined V3 dataset completed the
final manifest reconciliation. Detailed gates, counts, hashes, limitations, and
the bounded first-training plan are recorded in
[final dataset acceptance evidence](../research/stage04f_protected_trade_plan_dataset_v3/final_dataset_acceptance_v1.md).

```text
STAGE04F_STATUS=COMPLETE
DATASET_AUDIT=PASS
COMBINED_V3=PASS
TRAINING_STARTED=NO
GENERATION_RERUN=NO
OOS_RUN2=NO
MAIN_CHANGED=NO
COMPUTE_INTERRUPTED=NO
STATUS=REVIEW
STOP=YES
NEXT_WIP=NONE
```


## First Entry and Management model training ? 2026-12-28

Both authorized GPU trainings completed on S13 using the accepted dataset hashes and
CatBoost 1.2.10. Entry was trained once and verified/reused after runner recovery;
Management trained once. The synthetic GPU snapshot interruption/resume test passed.
Full compact metrics, feature order registry, hashes, diagnostics, and evidence are
recorded in [training evidence](../research/stage04f_protected_trade_plan_dataset_v3/first_model_training_evidence_v1.json)
and [feature registry](../research/stage04f_protected_trade_plan_dataset_v3/first_model_feature_registry_v1.json).
Large model files and runtime logs remain on S13 under
`/var/lib/trading-pilot-model-training/artifacts/`.

Entry validation: MAE 61.3632 bps, RMSE 81.8341 bps, same-state ranking 0.5795,
top-action utility -2.6156 bps/state, oracle regret 111.1859 bps/state; TRAIN
action-mean utility -8.2879 bps/state. Entry improves on action-mean but remains
below deterministic SKIP's 0 bps, so its declared baseline gate fails. Validation
coverage 188/188 states; rejection 0%, partial 2.13%, liquidation 0%.

Management validation: MAE 77.9373 bps, RMSE 102.1229 bps, same-state ranking
0.3621, top-action utility -2.7965 bps/state, oracle regret 48.1045 bps/state;
TRAIN action-mean utility +1.2886 bps/state and regret 44.0195 bps/state. The model
underperforms both the action-mean on primary utility and deterministic HOLD's
0 bps, so its baseline gate fails. Coverage 81,778/81,778 states; rejection 0%,
partial 0.017%, liquidation 0%. Existing V1 is not comparable because its action
and feature schema has no valid same-state incremental-value mapping.

The 72h and 168h selected-action diagnostics are included in evidence and are not
used to pass the gate. Feature leakage checks passed: 86 Entry and 109 Management
features, with identifiers, target/outcome fields, split metadata, and future fields
excluded. The accepted 2020 TRAIN/validation group boundaries and 168h purge/24h
embargo were preserved.

Both gates failed. The S13 service is inactive, no policy simulation was started,
and a BLOCKED marker prevents scheduled resume after the failed acceptance gate.
No data generation, OOS/RUN2, main-branch change, or live trading occurred.

```text
ENTRY_TRAINING_STATUS=COMPLETE
MANAGEMENT_TRAINING_STATUS=COMPLETE
ENTRY_BASELINE_GATE=FAIL
MANAGEMENT_BASELINE_GATE=FAIL
FEATURE_LEAKAGE_CHECK=PASS
POLICY_SIMULATION=NOT_RUN
STATUS=REVIEW
STOP=YES
NEXT_WIP=NONE
```


## Second Model Experiment - 2026-12-28

The authorized second model experiment completed using the existing V3 dataset. Corrected baselines, temporal TRAIN-only folds, feature shift analysis, model SHA-256 values, paired uncertainty estimates and acceptance findings are documented in [the compact experiment report](../research/stage04f_protected_trade_plan_dataset_v3/second_model_experiment_v1/results_v1.md), with task-level JSON evidence beside it. Neither Entry nor Management beat both corrected action-mean and deterministic WAIT/HOLD gates. The ranker exactly tied the semantic baseline; Management abstention failed because every state received an intervention. Entry temporal-fold population remains low-power. No outcome generation, policy simulation, OOS/RUN2, main change or research-code change occurred. Keep this primary WIP in REVIEW, STOP=YES; NEXT_WIP=NONE.
