# Stage 04F — Final Dataset Acceptance Evidence

WIP: `TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1`  
Status: `REVIEW`  
Stop: `YES`  
Branch: `wip/stage04f-protected-trade-plan-dataset`  
Scope: existing 2020 DEVELOPMENT artifacts only. No generation, training, optimization, OOS/RUN2, or main-branch change was performed.

## Dataset and manifest reconciliation

Runtime root on S13: `/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_autonomous_full_v1`.

| Gate | Result | Evidence |
|---|---|---|
| Full Management completion | PASS | status command: COMPLETE, 135,518/135,518 states, 2,439,324/2,439,324 outcomes, remaining 0, checkpoint integrity PASS, OOM 0 |
| Frozen expected population | PASS | population manifest: 135,518 states and snapshots; 4,910 unique decision timestamps; 5,146 parent trajectories |
| Outcome cardinality | PASS | 18 outcomes/state = 6 actions × 3 horizons; expected and actual 2,439,324; unexpected state counts 0 |
| Missing / duplicate rows | PASS | 0 / 0 |
| HOLD parity and coverage | PASS | 406,554 HOLD rows = 135,518 states × 3 horizons; all states have all three HOLD horizons. Earlier frozen NumPy/pandas parity evidence was 18/18 identical statuses and economic row hashes, terminal-equity delta 0 |
| Accounting | PASS | 0 failures; maximum absolute residual 5.948019854429276e-14 USDT, below frozen 1e-8 tolerance |
| Feature integrity | PASS | 81 causal features; post-fix mismatch count 0; feature serialization/parity checks were part of the pre-generation acceptance evidence |
| Causality and split contract | PASS | frozen specification remains unchanged; population enumeration did not use target values. Train 53,740 states and development validation 81,778; state groups remain indivisible. Contract: TRAIN [2020-01-01, 2020-07-01), DEV_VALIDATION [2020-07-01, 2021-01-01), 24h embargo, 168h purge; no OOS/RUN2 |
| Action safety | PASS | frozen feasible-action contract retained: no reversal or risk increase, hard risk vetoes; market event calls 0. Rejected/partial outcomes are explicitly recorded, not silently dropped |
| Combined V3 | PASS | 17,328 Entry + 2,439,324 Management outcomes; 135,518 Management states; frozen contracts unchanged; training_started=false |

### Counts

- Entry: 17,328 outcomes in the previously accepted Full Entry manifest.
- Management: 2,439,324 outcomes, with 406,554 rows for each of the six actions (three horizons per state).
- Action execution statuses: ADJUST_TP 341,256 executed / 65,298 rejected; EXIT_MARKET 403,134 executed / 3,420 partial; HOLD 406,554 no-action; REDUCE_25_PERCENT 405,942 executed / 612 partial; REDUCE_50_PERCENT 405,006 executed / 1,548 partial; TIGHTEN_SL 251,988 executed / 154,566 rejected.
- Split population: TRAIN 53,740 (39.65%); DEV_VALIDATION 81,778 (60.35%). Outcomes are repeated counterfactuals within state and are not independent samples; model splitting and weighting must be by state_id.

## Integrity references

- Management outcomes parquet SHA-256: `ba63ac14f3c1deb31774e57c4f590c3b8f2d0c93b5dc572de28ec62798842c77` (confirmed with S13 sha256sum; matches audit, pilot manifest, and status command).
- Population manifest SHA-256: `73fad04d7c1c569973affaf670a11dded975c7d3f5b1064b032c35ffd866de00`.
- Management audit SHA-256: `434d2335616e964dd37fb188c9cac42a148b8c8d3ac92a5d92c6c66f07c53e7e`.
- Combined V3 manifest SHA-256: `51fd3be943ef79daa59f2923f9faf9b22bed262c63bc5068262eb900ab567b8b`.
- Management pilot manifest SHA-256: `34c08b7aa7141f7d0d50f1ebb05ce676d85d14a2f51d82438801752948f1f60f`.
- Entry manifest SHA-256: `9cbd48925e5725eaeefc95e2d5876dd8c042c5c509658e9f2281de188f61a222`.
- Management events SHA-256 (JSONL): `469ab105adce96588167133f1902697825506e48fae6fae1674eb7cbb34344f1`.
- Frozen specification SHA-256: `b76994086b5c44988e98c2ef2f3de7718b0856f1c2b201c414f873df35b8ad9d`.
- Action schema SHA-256: `30c53482486966f67599e86b4849ba69136fa95fc6bdcd6f64f06faada06a1de`.

The detailed runtime files remain on S13; only compact verification evidence is committed. This is dataset integrity and development-data suitability evidence, not profitability evidence or model validation.

## Data suitability

The dataset is structurally suitable for the frozen first supervised learning pass: complete state/action/horizon coverage, full TRAIN and DEV populations, explicit rejected and partial execution outcomes, consistent HOLD reference, and accounting residual far inside tolerance. It is not a claim that every action is equally learnable: TIGHTEN_SL and ADJUST_TP have substantial rejected counts, and counterfactual rows within a state are correlated. Preserve feasibility/status labels and report per-action coverage and rejection rates. Any out-of-sample interpretation remains prohibited.

## First training plan — planned only, not launched

Train two separate CatBoostRegressor models sequentially, from scratch:

| Model | Input | Target | Baselines |
|---|---|---|---|
| Entry | accepted Entry state features plus explicit feasible action | same-state incremental value vs SKIP, primary 24h | TRAIN action-mean; existing V1; deterministic SKIP |
| Management | 81 causal features + 27 frozen management fields + explicit feasible action | same-state incremental value vs HOLD, primary 24h | TRAIN action-mean; existing V1; deterministic HOLD |

Frozen training contract: GPU required (`task_type=GPU, devices=0`), no CPU fallback; `iterations=800`, `depth=6`, `learning_rate=0.03`, `l2_leaf_reg=5`, RMSE, seed `20261208`; preprocessing fitted on TRAIN only; state-balanced weights; split and sampling by `state_id`. Keep the frozen 2020 split and target horizons; 72h/168h are diagnostics, not extra primary targets.

Resource plan: one S13 GPU, sequential model runs, two CPU workers at most, and keep the documented Stage04F memory envelope (MemoryHigh 14G / MemoryMax 16G). Capture peak RSS, GPU utilization, wall time, model/data hashes, parameters, logs, and per-model metrics. This is a proposed bounded run plan, not an instruction to start training.

Acceptance: for each model report MAE/RMSE, same-state ranking accuracy, top-action realized utility, oracle regret, SKIP/HOLD quality, feasible-action coverage, rejection/partial rates, and liquidation rate on development validation. Compare with all listed baselines. Both models must beat their declared baseline before any policy simulation; on a failed gate, stop and report failure. No hyperparameter search, OOS/RUN2, policy optimization, or training is authorized by this acceptance WIP.

## Return

```text
STAGE04F_STATUS=COMPLETE
DATASET_AUDIT=PASS
COMBINED_V3=PASS
TRAINING_STARTED=NO
GENERATION_RERUN=NO
OOS_RUN2=NO
MAIN_CHANGED=NO
COMPUTE_INTERRUPTED=NO
WIP_STATUS=REVIEW
STOP=YES
NEXT_WIP=NONE
```
