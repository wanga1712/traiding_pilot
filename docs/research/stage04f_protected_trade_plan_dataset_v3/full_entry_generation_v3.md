# Stage 04F Full Entry generation evidence

Date: 2026-12-15. Existing primary WIP only. Technical generation and dataset audit: PASS. Publication and origin SHA reconciliation remain pending; this does not close the parent WIP.

## Accepted benchmark and execution

- Representative benchmark: `CLOSED_PASS`; full regression evidence: 255/255; selected workers: 2.
- Full Entry generation: 304/304 eligible states, 152 unique decision timestamps; TRAIN 116 states, DEVELOPMENT_VALIDATION 188.
- Grid: 5,776 candidate branches (LONG/SHORT across nine SL/TP pairs plus WAIT); 17,328 candidate/horizon outcomes for 24h, 72h, and 168h.
- Reused compatible benchmark outcomes: 1,824; newly computed: 15,504. All 304 state checkpoints have 57 rows and passed identity/key-hash validation.
- Outcomes: LONG 8,208; SHORT 8,208; WAIT 912 (exactly one per state/horizon). Execution status: EXECUTED 16,200; PARTIALLY_EXECUTED 216; NO_ACTION_REQUIRED 912. Filled outcomes 16,416; unfilled 0; liquidation-flagged rows 12.
- Runtime: 3,018.82 seconds at workers=2; peak RSS 8,591,138,816 bytes; cgroup high/max/OOM/OOM-kill counters all zero. The representative estimate was 5,297.84 seconds.

## Integrity and gates

- Corrected content-addressed feature cache provenance: manifest SHA-256 `1ccc9b387f31d93383d1c76782f1f50a311f16f4c59d09d3a7985ce6bb4c2cd8`; feature parquet SHA-256 `20c69fca8eeb3f62e0965571e8b1d2612afb5ec4622dbe2a2d666336424bc592`; 81 causal features verified with 0 post-fix mismatches. Historical cache mismatch: 1,824 cells across the six corrected volume features. Old and corrected caches remain separate.
- Candidate/horizon duplicates: 0; missing outcomes: 0; WAIT coverage: 912/912.
- Accounting maximum absolute residual: 4.3520742565306136e-14 USDT; failures: 0.
- Liquidation safety evidence: 5472 executable-branch audits; violations: 0; false protection claims: 0.
- TRAIN purge, 24h validation embargo, and 168h target-window gates: PASS. Validation targets end before 2021-01-01. No OOS/RUN2, management generation, training, or external inference was used.
- Full dataset economic hash: `a56081bcbce86bc173f45c1700c385088800890bc8476e3d155b0ab26ba6327a`. Benchmark economic hash parity: `017f824c0788b94dfbc13c71ea906252667dd3e6089c62e7b01701866b725bb5` for workers=1 and workers=2.
- Preserved original 57-row checkpoint SHA-256: `8b4512240096282c135dc24c401135e8a98be1d5b4a0e100d951b56ed39b4515`. Preserved 228-row replay SHA-256: `cbdc024e9cdd600b9203a3e2fd021c11e172353601c0588ea3742eb8c028375b`.

## Dataset artifact SHA-256

| Artifact | SHA-256 |
|---|---|
| `entry_features_v3.parquet` | `c87c070c7690c4d8dc1530c44cbcac11da934e347724d7e0e3401e82fad488a0` |
| `entry_states_v3.parquet` | `682aff64bcb9fec16d1dcf76dea158556482146adba96e7b20ba270e8d1e8fb4` |
| `prepared_state_manifest_v3.json` | `baffee581e12226aa678afb550cb2d479d78c7f928e14f0d5a3254c6fe41b180` |
| `trade_plan_entry_candidates_v3.parquet` | `6ce33ca743c828cb1ecd8a9f03e3957b7bef4014dc0b3e9f662746e373932885` |
| `trade_plan_entry_outcomes_v3.parquet` | `b328f52ffbf566d6818cfe64210c8a9c4f834655ab1ea35674dc0a2e8c4883d3` |


Large parquet datasets and all 304 state checkpoint artifacts remain on S13 under `/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_full_entry_corrected_v1/`. The compact verification JSON and dataset manifest in this directory summarize the full checkpoint hashes and provenance. Stage review remains open until publication and origin SHA reconciliation succeed.
