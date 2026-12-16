# Stage04F Management population and pilot audit (v1)

**Status:** population enumeration PASS; 32-state pilot and 1/2-worker benchmark PASS; full Management targets NOT generated. Existing parent WIP remains ACTIVE. The sample protocol and one feature serialization detail require REVIEW.

## Population

All 304 eligible Entry parent states produced 135,518 unique causal management states across 5,146 candidate trajectories and 4,910 unique market timestamps: TRAIN 53,740; DEVELOPMENT_VALIDATION 81,778. All rows have the 81 causal market/portfolio features and 27 management inputs; feature failures 0. Forty-two states were excluded for incomplete 168h target windows. Enumeration used no target values. Event and action feasibility counts and provenance hashes are in `management_population_manifest_v1.json`.

Enumeration took 3,559.12s (59m19s), peak memory 10.0 GiB under MemoryHigh=10G/MemoryMax=12G; OOM=0. Large population artifacts remain on S13 at `/var/tmp/traiding_pilot_ui_workspace/counterfactual_action_value_v2/stage04f_management_full_population_enum_v1`.

## Pilot and benchmark

The 32-state selection was fixed before target calculation (selection manifest SHA-256 `852661c1bfa78f9b15c1b808f7503da3436cd34b58a089b4fc7e919ea510ae22`). Pilot: 576 outcomes, zero duplicate/missing, checkpoint/resume PASS, accounting max residual `2.1097706914829928e-14` USDT. Worker 1 took 586.349s; worker 2 took 314.420s, peak RSS 2.3 GiB; exact canonical/economic hash parity PASS. Rates: 0.9853 vs 1.8200 outcomes/s; workers=2 selected. Corrected full regression: 255/255 PASS in 177.25s.

Pilot-rate estimates are 2.74h/5.49h/13.73h for 999/2,000/4,999 states and 372.30h (15.51 days) for all 135,518 states. Estimated compressed outcome parquet only: 6.2/12.3/30.8/835.2 MB. Estimates exclude scale-related contention and non-outcome artifacts.

## Feature semantic review

`time_since_last_management_decision` is measured in minutes; absent history produces positive infinity in the controller, currently represented as string `"Infinity"` in enumerator JSON. Frozen schema/registry do not define units, absent-history semantics or serialization. Keep this model-input decision unresolved; do not freeze it until specified.

## Sampling protocol proposal

`management_sampling_protocol_proposal_v1.json` describes deterministic, target-free, whole-candidate-trajectory sampling, stratified by split/allocation/direction and ordered by a stable SHA-256 key. Requested sizes resolve to 999/2,000/4,999 due indivisible trajectories. This proposal is **not accepted or frozen**; no sampled targets may be generated before REVIEW and a separate commit freezing selected IDs/hash. Candidate and timestamp clustering means rows are not IID; small samples have weak rare-action/event power.

No mass Management targets, model training, Full Entry regeneration, OOS/RUN2 or external inference were run.
