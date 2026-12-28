# Second Model Experiment - 2026-12-28

**Primary WIP:** TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1
**Status:** REVIEW - STOP=YES
**Evaluation:** previously viewed DEVELOPMENT_VALIDATION; development evidence, not independent OOS
**Decision:** MODEL_ACCEPTANCE=FAIL.

## Scope and reproducibility

The authorized second experiment completed on S13 using existing Combined V3 artifacts; outcomes were not regenerated. Compared A: original CatBoost with corrected decision logic, B: Ridge, C: reduced-complexity CatBoost, D: pairwise ranking with a TRAIN-only abstention gate. The normalized feature registry was frozen before evaluation. WAIT/SKIP and HOLD incremental utility were zero; missing semantic TRAIN combinations fell back to zero; only causally available feasibility was used.

Entry: 17,328 outcomes, SHA-256 b328f52ffbf566d6818cfe64210c8a9c4f834655ab1ea35674dc0a2e8c4883d3. Management: 2,439,324 outcomes, SHA-256 ba63ac14f3c1deb31774e57c4f590c3b8f2d0c93b5dc572de28ec62798842c77. Combined manifest: 51fd3be943ef79daa59f2923f9faf9b22bed262c63bc5068262eb900ab567b8b. Protocol: b4d2d15380d8613d1a7a49c0bb8722532bac1c74d3bdc28c5c3d21a41ddc5290. Feature registry: 0346214ba4874fd6e309ebb8c5baf7bbfde0e953717def2bd4409048b2e1c653.

## Validation and power

Selection, calibration and abstention used temporal folds inside TRAIN with timestamp, parent trajectory and state grouping, 168h purge and 24h embargo. Entry had 116 TRAIN states, 58 timestamps and 44 parent cycles; its folds yielded 72 OOF states and 1,368 rows, too small for stable estimates. Management produced 26,750 OOF states and 145,536 rows. Timestamp atomicity and purge/embargo passed. DEVELOPMENT_VALIDATION had already been viewed and is not independent OOS.

The corrected TRAIN action-mean grouped Entry by (direction, stop_distance_atr, take_profit_r), and Management by action. Unseen-key fallback count was zero for both.

## DEVELOPMENT_VALIDATION metrics

Utility and regret are bps per state. Acceptance requires beating both semantic TRAIN action-mean and deterministic WAIT/SKIP or HOLD on realized utility.

| Task / method | MAE | RMSE | Rank | Utility | Regret | Intervention / abstention |
|---|---:|---:|---:|---:|---:|---:|
| Entry A | 63.273 | 77.822 | 0.5774 | +0.726 | 107.844 | 0.53% / 99.47% |
| Entry B | 62.510 | 79.165 | 0.5600 | +0.073 | 108.498 | 1.06% / 98.94% |
| Entry C | 62.827 | 76.865 | 0.5882 | +2.425 | 106.145 | 5.85% / 94.15% |
| Entry D ranker | n/a | n/a | 0.5448 | +13.478 | 95.092 | 100% / 0% |
| Entry semantic action-mean | 62.498 | 78.836 | 0.5774 | +13.478 | 95.092 | 100% / 0% |
| Entry WAIT/SKIP | 66.220 | 79.366 | n/a | 0.000 | 108.570 | 0% / 100% |
| Management A | 40.925 | 62.795 | 0.3655 | -2.636 | 47.944 | 100% / 0% |
| Management B | 37.614 | 60.022 | 0.1774 | -3.295 | 48.603 | 100% / 0% |
| Management C | 39.464 | 61.406 | 0.3808 | +0.670 | 44.638 | 100% / 0% |
| Management D ranker | n/a | n/a | 0.5384 | +1.412 | 43.896 | 100% / 0% |
| Management semantic action-mean | 36.411 | 59.352 | 0.5552 | +1.412 | 43.896 | 100% / 0% |
| Management HOLD | 36.145 | 59.273 | n/a | 0.000 | 45.308 | 0% / 100% |

No candidate beat both required baselines. D exactly matched semantic action-mean actions, utility and regret for both tasks; it showed no incremental edge. Management abstention failed: every state received an intervention. Entry A/B/C had near-total abstention; D tied the baseline. MAE gains did not result in better economic decisions.

Paired differences versus semantic action-mean for Entry A/B/C had parent-cluster and seven-day block 95% intervals spanning zero; Entry D was exactly tied. Management A/B point differences were negative, C intervals included zero, and D was exactly tied. Full intervals are in experiment_summary_v1.json.

## Distribution shift

Absolute price features shifted strongly (close SMD about 3.15 Entry and 3.16 Management). Relative close-to-SMA/EMA SMDs were generally smaller (absolute 0.10-0.64). Funding paid fraction SMD was about 3.68; funding_per_24h_exposure reduced this to about 0.37 in Management, but remained about 2.39 in Entry. Normalization reduced price-level exposure but did not remove all regime/funding shifts. Detailed distributions are in the task JSON files.

## SHA and resources

Original first-generation model SHA-256: Entry 6c7d2047134a150d562f5b682ad337784fdbf0d47103abca96955ec9c8b6c445; Management 9cdf95ae0a7de4ffb3ee456bf469ccb6cb8cf728b484831cc46bc247e0324eed.

Second-generation model artifacts remain on S13; no binary model files entered Git. Exact SHA-256 values are retained in entry_results_v1.json and management_results_v1.json. The S13 systemd job exited 0 after 2h53m41s. Peak RSS was 11,289,068 KiB (about 10.77 GiB), swap peak 0, GPU memory at completion 200 MiB. Service is inactive; no duplicate job ran.

## Outcome

MODEL_ACCEPTANCE=FAIL. No acceptance gate was weakened. Keep the primary research WIP in REVIEW, STOP=YES. Do not start policy simulation, open 2021/RUN2/OOS, or start another WIP without explicit authorization. Dataset generation was not repeated; main, source code and first-generation model artifacts were not changed.

SECOND_MODEL_EXPERIMENT=COMPLETE
ENTRY_GATE=FAIL
MANAGEMENT_GATE=FAIL
ABSTENTION_GATE=FAIL
DATASET_REGENERATED=NO
POLICY_SIMULATION=NOT_RUN
OOS_RUN2_OPENED=NO
MAIN_CHANGED=NO
RESEARCH_CODE_CHANGED=NO
STATUS=REVIEW
STOP=YES
NEXT_WIP=NONE
