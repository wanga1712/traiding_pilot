# Stage04F regression root cause and resolution

## Failure

- Failed test: `phase3_staging/tests/gpu_ai_policy/test_stage04f_causality_v3.py::test_all_prepared_allocation_snapshots_and_portfolio_features`.
- Failing causal field: hourly `volume` (the same stale-source defect affected `volume_sma_20`, `4h_volume`, `4h_volume_sma_20`, `1d_volume`, and `1d_volume_sma_20`).
- Snapshot: `sma2020-40-115228`, TRAIN, decision/availability `2020-03-21T10:00:00Z`, frozen spot allocation `0.4`, FLAT trading state.
- Expected `99920.094`: independently recomputed by the frozen causal feature path from completed futures-volume observations in the verified liquidity cache. `attach_verified_futures_liquidity` sets market `volume` to `futures_volume`; the feature builder then aggregates completed minutes.
- Actual `64017.71276`: the cached `_state_model_features_v2.parquet` row, inherited from an earlier spot-volume preparation.
- The 60-minute spot-volume sum is `64017.71276`; the corresponding completed futures-volume sum is `99920.09399999998`, which rounds to the contract/test value `99920.094`.

## Root cause and commit history

`1aff74c9e7de3ea339d5e21cefb1db5b444dcc54` introduced verified futures-liquidity attachment while unconditionally reusing `_state_preparation` outputs when both parquet files existed. The cache had no source/provenance validation, so an older spot-volume feature frame could override the newly normalized loader. The mismatch first became an explicit regression failure in `b6fcb7b95be60c1cc7894663565a75414f63f69a`.

Accepted baseline `80bef0d`, pre-liquidation-correction state `9edefbd`, and corrected benchmark commit `563addb78157702dc45071fa43eb5ceaa92dd7d5` all retained the same unsafe cache-reuse logic. The failure reproduced against the accepted prepared artifacts and on the corrected benchmark checkout. The defect is in preparation-cache provenance, not liquidation delivery or test isolation.

## Fix

`prepare_stage04f_states_v3.py` now content-addresses preparation caches by the source data, frozen spec/registry, simulator, generator, feature/state builders, and preparation script. It reuses a cache only when its source hashes and both parquet hashes match its cache manifest. Otherwise it prepares into a new versioned cache and publishes the manifest atomically. The prior cache and all benchmark/checkpoint artifacts remain intact.

No frozen contract, assertion, tolerance, selection logic, or economic simulator was changed. The feature registry and dataset-specification hashes remain unchanged.

## Evidence

- Isolated regression: PASS.
- Full `phase3_staging/tests/gpu_ai_policy` suite: `255 passed`.
- Corrected 304-state feature audit: exactly six volume-family columns changed (1,824 cell differences); all state IDs, snapshots, price fields, and `atr_14` values match exactly. Those volume fields are not used in outcome economics; the generator's outcome parameter reads `atr_14` and its liquidity execution input directly from the verified cache.
- The workers=1 and workers=2 benchmark outcomes are row-for-row identical: 1,824 outcomes each, matching economic hash `017f824c0788b94dfbc13c71ea906252667dd3e6089c62e7b01701866b725bb5` and outcome hash `f1f3360ca0cfbe864fe986642fa2240ee47e1a1a0cca92f8bc3de14c2fd2dd04`.
- Benchmark evidence remains valid; no benchmark recomputation is required. The correction changes stale prepared feature values but not the economics consumed by the benchmark.
- Accounting residual: `3.5083047578154947e-14 USDT`; failures: 0. Safety audit reports zero observed violations across 576 evaluated branches per worker count.
- Pre-recovery checkpoint manifest is preserved. The original 57-row checkpoint exists in both worker checkpoint trees, with 57 rows and SHA-256 `3b0b6da456af4aeb71870ebe34febd5e3e78da13f03804d18c043663fad10db3`.