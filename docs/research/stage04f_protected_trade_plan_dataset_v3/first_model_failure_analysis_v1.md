# First Model Failure Analysis — 2026-12-28

**WIP:** First Model Failure Analysis  
**Reference commit:** `d1e15f1aa6e551db65e87da0367614fb5991a5b1`  
**Result:** `STATUS=REVIEW`, `STOP=YES`  
**Scope:** read-only diagnostics of the accepted 2020 Entry and Management datasets and trained models. No dataset, model, research code, `main`, or training state was changed. No training, outcome regeneration, policy simulation, or 2021/RUN2/OOS access occurred.

## Artifact identity

The model files on S13 were hashed directly:

- Entry CatBoost: `6c7d2047134a150d562f5b682ad337784fdbf0d47103abca96955ec9c8b6c445`
- Management CatBoost: `9cdf95ae0a7de4ffb3ee456bf469ccb6cb8cf728b484831cc46bc247e0324eed`

The inference used the existing frozen data loaders and feature order, CatBoost 1.2.10, and the same categorical serialization as training. Results below are diagnostics, not a new acceptance run.

## Findings

### Targets, weights, encodings, and selection

- The 24-hour targets match the documented incremental-value construction. Entry `WAIT` is exactly 0 for each state; Management `HOLD` is exactly 0 in all 135,518 feasible 24-hour states (0 nonzero HOLD targets). Management training rows are filtered by `action_feasible=True`. The accepted population and finite-target checks pass.
- `state_weights()` is correct for equal total row weight per state. Mean row weight is 1; each Entry state has total weight 19 in each split. Management state totals are constant within rounding (5.4391 TRAIN, 5.4724 validation). No target/identifier fields are in the frozen feature lists; the model includes explicit `direction` / `action` encodings.
- `select_top()` chooses the highest model score, one row per state, with stable input order breaking ties. It has no guaranteed zero-score fallback. WAIT/HOLD rows are scored by the regressor and are not anchored to 0. Thus the realized baseline is zero by target definition, but the selector is not guaranteed to choose a non-intervention when all predicted active utilities are negative.
- Entry baseline reporting contains a concrete bug: `baseline_metrics()` is called with `action_key='candidate_id'`, so TRAIN means are grouped by unique candidate ID. Validation candidate IDs are unseen, map to the default 0, and the purported `TRAIN_action_mean` becomes an all-zero prediction. Its reported Entry ranking (`0.0`) and utility (`−8.288 bps/state`) are not a valid action-mean baseline; selected statuses come from stable tie order. This does not rescue the model: its actual selected utility is still below the true zero-value WAIT reference. Management action-mean baseline is keyed by `action` and is valid.
- The deterministic zero-score baseline metrics also use stable row order to select an action. Its scalar utility of 0 is valid; its selected-action statuses and action-specific metrics are not a deterministic WAIT/HOLD policy. The report should not label these status counts as such.
- Same-state ranking is the unweighted mean of within-state pairwise accuracies, excluding target ties and counting predicted ties as incorrect. This is a valid descriptive metric for that stated definition, but it is sensitive to small groups/ties and is not an independent-sample confidence estimate. Entry's action-mean ranking is invalid for the bug above.

### Why the models intervene so often

The selection always returns one of the scored rows. On validation, Entry selected an active direction in 182/188 states (96.8%) and WAIT in 6. Management selected an active action in 77,267/81,778 states (94.5%) and HOLD in 4,511.

- Entry validation selected rows had mean predicted utility `+28.24 bps/state` but realized `−2.616`; selected prediction/realization correlation was `0.143`. The WAIT model score itself averaged `+3.75` (actual target is 0), while LONG scored `−6.41` and SHORT `−41.19` on average. The selector still acts whenever a directional score exceeds the learned WAIT score, even if the absolute incremental value is not positive.
- Management validation selected rows had mean predicted utility `+96.33` versus realized `−2.796 bps/state`; selected prediction/realization correlation was `0.022`. HOLD scores averaged `+10.38` (target 0), with median `+10.90`; active action scores were much higher. The selector therefore picks an active action when its predicted score beats the nonzero HOLD score, without requiring positive calibrated utility versus zero.
- These score levels are severely miscalibrated. Overall validation Management prediction mean is `+65.19` while target mean is `+0.10`; correlation is `−0.013`. In prediction deciles, the top decile averages prediction `+157.32` but realized target `+5.74`; middle/high deciles mostly have realized means below zero. Entry's validation prediction mean is `−22.35` vs target `−10.68`, correlation `0.182`.

### TRAIN vs DEVELOPMENT_VALIDATION

| Model/split | MAE | RMSE | Prediction/target correlation | Same-state ranking | Target SD |
|---|---:|---:|---:|---:|---:|
| Entry TRAIN | 24.55 | 37.82 | 0.909 | 0.886 | 87.66 |
| Entry validation | 61.36 | 81.83 | 0.182 | 0.580 | 78.64 |
| Management TRAIN | 27.57 | 42.52 | 0.848 | 0.584 | 78.84 |
| Management validation | 77.94 | 102.12 | −0.013 | 0.362 | 59.27 |

Both models have a large generalization gap. Per-action validation MAE is also high: Entry LONG `70.54`, SHORT `58.09`, WAIT `8.23`; Management ADJUST_TP `105.17`, EXIT_MARKET `102.71`, HOLD `17.45`, REDUCE_25 `75.75`, REDUCE_50 `80.65`, TIGHTEN_SL `97.42` bps. Management's EXIT_MARKET, REDUCE_25, and REDUCE_50 have exactly matching aggregate predicted means and q10/median/q90 in both splits, despite different target scales. The action feature has 11.74% CatBoost prediction-value importance, so it is used, but current response resolution for these categories is weak.

There is a substantial covariate/regime shift. The largest Management standardized mean shifts (TRAIN → validation) include `funding_paid_fraction` `0.00413 → 0.00951` (SMD `3.68`), `1d_ema_26` `183.3 → 368.3` (SMD `3.43`), and `1d_sma_20` `181.3 → 371.5` (SMD `3.30`). Many other raw price-level features have SMD about `3.1–3.2`. Entry shows the same pattern (`funding_paid_fraction` SMD `3.68`; price-level features roughly `3.1–3.4`). The validation prices are outside much of the first-half TRAIN range, so tree splits on unnormalized levels face material temporal extrapolation.

Monthly outcomes are not stationary: Entry LONG mean changes sign across months (e.g. `+24.21` in Nov and `−57.86` in Dec; December has only 10 states), and SHORT also changes sign in December. Management overall row target means range from `−11.63` in Apr to `+13.57` in Mar, while daily realized volatility and absolute target spread vary materially. These observed 2020 differences support regime shift; they do not justify selecting thresholds from the viewed validation.

### Dependence and effective sample size

Management's 81,778 validation state groups are clustered within 188 parent trajectories and 3,062 timestamps; up to 328 states share one timestamp. TRAIN has 53,740 state groups within 116 parents and 1,848 timestamps; up to 256 share a timestamp. Every consecutive distinct decision-time interval within a parent is under 24 hours (18,210/18,210 validation intervals; 9,596/9,596 TRAIN intervals), so adjacent 24-hour target windows overlap. 168/188 validation parents and 86/116 TRAIN parents span at least 24 hours. State-balanced weights do not remove this dependence. Treating all state/action rows as independent would overstate validation precision; folds and uncertainty should cluster by parent and time.

## Cause assessment

1. **Primary decision defect:** no guaranteed zero-valued refusal option in prediction/selection. The model's noisy HOLD/WAIT predictions become moving baselines, and `argmax` always chooses a row.
2. **Primary model-quality defect:** severe temporal covariate shift plus overfitting. TRAIN fits are much better than validation, while raw price levels leave the TRAIN support and Management validation calibration collapses.
3. **Evaluation defect:** Entry TRAIN action-mean comparison is invalid because the baseline is grouped by candidate ID. Zero-score baseline action statuses are also mislabeled as deterministic WAIT/HOLD selection.
4. **Dependence limitation:** state-level metric point estimates ignore clustering across adjacent states/timestamps/overlapping horizons. This does not explain the negative mean utility, but makes metric uncertainty wider than row counts suggest.
5. **No evidence found of target leakage or malformed zero baseline targets** in the frozen feature/target construction. Existing V1 remains schema-incomparable.

## Recommended second experiment (not run)

1. Keep the accepted dataset and frozen validation untouched. Define the experiment and gates before fitting.
2. Compare a regularized linear model and shallow tree model (e.g. depth 2–4) against a corrected state-weighted action-mean baseline. Keep per-state candidate groups intact. Run chronological, purged/embargoed folds only inside TRAIN; block parent trajectories and overlapping 24-hour windows from crossing folds.
3. Test two objectives: (a) incremental-value regression with the exact WAIT/HOLD utility fixed at zero at decision time, and (b) within-state pairwise/listwise action ranking. Ranking alone cannot support abstention because it has no absolute utility scale; pair it with a separately trained/calibrated active-vs-baseline gate using TRAIN folds only.
4. Permit active selection only when the fold-validated estimate clears the fixed zero reference and uncertainty/risk rule set before the independent validation is opened. Do not tune a margin or hyperparameters against the already viewed 2020 DEVELOPMENT_VALIDATION results.
5. Report utility, ranking, calibration, abstention/coverage, per-action metrics, and parent/timestamp-clustered uncertainty. Preserve the existing independent validation and all later test periods. No policy simulation or training is authorized by this report.

## Final state

```text
MODEL_SHA_ENTRY=6c7d2047134a150d562f5b682ad337784fdbf0d47103abca96955ec9c8b6c445
MODEL_SHA_MANAGEMENT=9cdf95ae0a7de4ffb3ee456bf469ccb6cb8cf728b484831cc46bc247e0324eed
TARGET_AND_WEIGHT_CHECK=PASS
SELECTION_ZERO_FALLBACK=FAIL
ENTRY_ACTION_MEAN_BASELINE=INVALID_CANDIDATE_ID_GROUPING
MANAGEMENT_ACTION_MEAN_BASELINE=VALID
TRAIN_VALIDATION_GENERALIZATION=FAIL
DEPENDENCE=STRONG_PARENT_TIME_CLUSTERING_AND_OVERLAPPING_24H_WINDOWS
DATASET_CHANGED=NO
MODEL_CHANGED=NO
TRAINING_RUN=NO
POLICY_SIMULATION=NO
OOS_RUN2_2021=NOT_OPENED
MAIN_CHANGED=NO
STATUS=REVIEW
STOP=YES
```
