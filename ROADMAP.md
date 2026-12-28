# Research Roadmap

**PROJECT AUTHORITY** for the research sequence of this repository.

Every substantial research/development phase must correspond to a WIP registered here.
Do not invent ad hoc primary WIPs outside this document.
Do not create competing roadmap authorities elsewhere.

Individual WIP reports: [`docs/wip/`](docs/wip/)  
Template: [`docs/wip/WIP_TEMPLATE.md`](docs/wip/WIP_TEMPLATE.md)

---

## Current primary WIP

| Field | Value |
|---|---|
| **WIP** | TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1 |
| **STATUS** | REVIEW |
| **PHASE** | Second model experiment complete; corrected baseline gates failed; policy simulation remains locked |
| **MODE** | Frozen 2020 DEVELOPMENT; both model experiments complete; OOS/RUN2 and policy simulation locked after failed acceptance |
| **BASE COMMIT** | 138b99395b237597a4bb8e40afb55539eee80297 |
| **WORKTREE** | /home/sergey/projects/traiding_pilot_stage04f_clean |
| **REPORT** | [docs/wip/TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1.md](docs/wip/TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1.md) |
| **DATA WINDOW** | 2020 DEVELOPMENT only; 2021/RUN2 and OOS locked |
| **LIVE TRADING** | DISABLED |

The risk-state and trade-lifecycle repair remains in REVIEW. Earlier REVIEW
WIPs remain unchanged and are not closed by this registration.

## Current operational audit (non-research, does not replace the primary WIP)

| Field | Value |
|---|---|
| **WIP** | `TRADING-PILOT-BASELINE-AND-AUDIT-1` |
| **STATUS** | CLOSED |
| **MODE** | SAFE / READ-FIRST / NO DEPLOY |
| **BASELINE** | `5e05b7c79165981b5fd8b30a0e1f0eca133c3bae` on `baseline/trading-pilot-pre-main-20261110` |
| **AUDIT BASE** | `faacaf08b3eda971d972f4e4fb4c6fedecbf969d` (`origin/main`) |
| **RESULT** | 11 confirmed defects: 1 CRITICAL, 7 HIGH, 3 MEDIUM; 252 tests inventoried, none run; diagnostic only, not system-health confirmation |
| **REPORT** | [`docs/wip/TRADING-PILOT-BASELINE-AND-AUDIT-1.md`](docs/wip/TRADING-PILOT-BASELINE-AND-AUDIT-1.md) |
| **NEXT WIP** | `TRADING-PILOT-IMPORT-AND-DATA-INTEGRITY-REPAIR-1` |

This operational audit does not change the research WIP statuses below. The
`MULTITF-INDICATOR-PARAMETER-SEARCH-1` is CLOSED under closure authority `f232422`. Earlier ACTIVE/index references are historical documentation drift and do not reopen it.

## Current operational repair WIP (non-research)

| Field | Value |
|---|---|
| **WIP** | `TRADING-PILOT-IMPORT-AND-DATA-INTEGRITY-REPAIR-1` |
| **STATUS** | CLOSED |
| **MODE** | SAFE / LOCAL-FIRST / NO DEPLOY / NO RESEARCH RERUN |
| **BASE MAIN** | `b83393dace03943da0527c2c732ecc3d9cb31c53` |
| **IMPLEMENTATION COMMIT** | `a24442fe1c6b6658545fb763d31ad9e4f9f8a544` |
| **SCOPE** | Restore imports, dependencies, secret protection, OOS guard, cache integrity, and gap regressions |
| **REPORT** | [`docs/wip/TRADING-PILOT-IMPORT-AND-DATA-INTEGRITY-REPAIR-1.md`](docs/wip/TRADING-PILOT-IMPORT-AND-DATA-INTEGRITY-REPAIR-1.md) |
| **RESULT** | ACCEPTED; 22 files restored; focused/non-research/composite tests PASS; 10 research-artifact failures carried to diagnostic reconciliation |

## Current frozen-registry diagnostic WIP (non-research)

| Field | Value |
|---|---|
| **WIP** | `TRADING-PILOT-FROZEN-REGISTRY-RECONCILIATION-1` |
| **STATUS** | CLOSED |
| **MODE** | DIAGNOSTIC / READ-ONLY / NO RESEARCH / NO DEPLOY |
| **BASE MAIN** | `1bfdb9708df635e83971f1e9a6e9545b543f8d77` |
| **REPORT** | [`docs/wip/TRADING-PILOT-FROZEN-REGISTRY-RECONCILIATION-1.md`](docs/wip/TRADING-PILOT-FROZEN-REGISTRY-RECONCILIATION-1.md) |
| **SCOPE** | Separate encoding-only from semantic frozen registry/routing mismatches |
| **RESULT** | 10 reproduced; 2 encoding-only, 8 V1/old-route expectation drift; frozen V2 matches built registry with 0 mismatches |

## Proposed research data WIP (not active)

| Field | Value |
|---|---|
| **WIP** | `MARKET-SENTIMENT-AND-NEWS-DATASET-1` |
| **STATUS** | PLANNED |
| **REGISTRATION** | PROPOSED |
| **MODE** | RESEARCH / DATA-ONLY / NO RETRAIN / OOS LOCKED |
| **REPORT** | [`docs/wip/MARKET-SENTIMENT-AND-NEWS-DATASET-1.md`](docs/wip/MARKET-SENTIMENT-AND-NEWS-DATASET-1.md) |
| **ACTIVATION GATE** | Explicit user activation after prerequisite WIP review |
| **FLOW** | News/sentiment dataset approval → separate Crash Risk Predictor V1 training WIP |

## Current historical simulation WIP

| Field | Value |
|---|---|
| **WIP** | `TRADING-PILOT-CAPITAL-GROWTH-EXPERIMENT-1` |
| **STATUS** | REVIEW |
| **REGISTRATION** | AUTHORIZED |
| **MODE** | BUILD + RUN / HISTORICAL SIMULATION ONLY |
| **CAPITAL MODEL** | 100 USDT; 10x isolated; hedge mode |
| **REPORT** | [`docs/wip/TRADING-PILOT-CAPITAL-GROWTH-EXPERIMENT-1.md`](docs/wip/TRADING-PILOT-CAPITAL-GROWTH-EXPERIMENT-1.md) |
| **ACTIVATION GATE** | PASS — user approved 2026-11-10 |
| **LIVE TRADING** | DISABLED |
| **RESULT** | Hedged did not beat unhedged (`0/8`); Buy & Hold won |

**Current:**  
`PROBABILITY-TRADING-POLICY-RESEARCH-1` (REVIEW) — `NO_VALIDATED_POLICY`. Discovery produced 100 eligible candidates and retained 20; none survived validation. No policy was selected and confirmation remained untouched.

**Previous CLOSED_NEGATIVE:**
`PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1` — model edge exists, but Q10/Q90 entries with fixed 30m/60m holds are not tradable at 13 bps. This rejects the tested execution policy, not the frozen probability models.

**Previous CLOSED:**
`INDEPENDENT-OOS-MODEL-EVALUATION-1` — accepted result authority `5e498326d0f0ca747e042f29e4bf681cb7efb8e6`; 30m and 60m both `OOS_SUPPORTED`; integrity PASS; no retraining or OOS tuning.

**Previous CLOSED:**
`PROBABILITY-MODEL-BAKEOFF-1` — accepted model authority `860c4683bd93593e204656a903c29776b0e75225`; CatBoost/FS_FULL RAW selected for 30m and 60m only; all other horizons rejected; no OOS or PnL used.

**Previous CLOSED:**  
`PROBABILITY-MODEL-TRAINING-DATASET-1` — accepted dataset authority `201efd1e1b98056d526baced8042a51887c0218e`; 143779 causal DEVELOPMENT rows; OOS locked.

**Previous CLOSED:**  
`MULTITF-COMPOSITE-SIGNAL-SEARCH-1` — accepted final composite authority `a5816ad7a42c131fe8e38d95e96cdecafe5eddb1`; OOS locked; no model training.

Previous CLOSED: `OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1` — final accepted `6c2d13f`; integrity impl `bf72753`; verdict `PREDICTOR_EFFECT_WEAK`; unique dynamic edge vs controls `NOT_ESTABLISHED`; OOS locked.

Previous CLOSED: `OSCILLATOR-PREDICTOR-REFERENCE-1` — authority `6b1e34e`; causal DNO reference + project-style dynamic OB/OS bands; second-review integrity fix.

Previous CLOSED: `ORIGINAL-DINAPOLI-STYLE-WHEN-RECONSTRUCTION-1` — verdict `COMPOSITE_NOT_BETTER_THAN_PRICE`; best human composite preserved (display-aligned DMA 3×3 + Stoch 14/3/3, confirmation_window=3, signal_expiration=5). Not a profitability verdict.

Superseded (incomplete): `DISPLACED-CONFLUENCE-AND-VOLATILITY-GATE-STUDY-1`.

Paused: `REVERSAL-SIGNAL-EVENT-STUDY-1` — V1_INITIAL preserved; REVIEW_COMPLETION deferred.

Previous CLOSED: `PREDICTOR-CONFLUENCE-FEATURES-1` (`c40cdc3`).

---

## Project principle

The project is organized around four fundamental questions:

1. **STRUCTURE / WAVE ENGINE** — What constitutes a meaningful market wave?
2. **WHERE?** — Given current wave geometry, where is the next meaningful movement likely to extend?
3. **WHEN?** — When has the previous movement actually ended and a new movement causally begun?
4. **EXECUTION / RISK** — Can that signal be traded profitably after leverage, fees, funding, slippage, liquidation rules, and real execution constraints?

### Critical separation

**WHERE ≠ WHEN**

A calculated price area is **not** itself an entry signal.

The old strategy conflated WHERE with WHEN. The new system must keep them separate:

`WHERE → WAIT → WHEN → ONE ENTRY`

---

## WIP status model

Every roadmap item has exactly one status:

| Status | Meaning |
|---|---|
| `PLANNED` | Not started |
| `ACTIVE` | Current primary implementation/research work |
| `BLOCKED` | Cannot continue until a documented dependency is resolved |
| `REVIEW` | Implementation finished; awaiting evidence / user review |
| `CLOSED` | Accepted and complete |
| `CLOSED_NEGATIVE` | Experiment completed correctly; hypothesis not supported |
| `SUPERSEDED` | Replaced by a later explicitly referenced approach |

Failed hypotheses are preserved as `CLOSED_NEGATIVE`, never deleted.
Superseded approaches remain historically visible.

---

## Global work rule

Before starting any new **primary** WIP:

1. Read this `ROADMAP.md`
2. Verify dependency status
3. Mark selected WIP `ACTIVE`
4. Commit / update roadmap state
5. Execute **only** that WIP
6. Produce evidence / artifacts
7. Produce RETURN report under `docs/wip/<WIP-ID>.md`
8. Mark WIP `REVIEW`
9. After acceptance: `CLOSED` or `CLOSED_NEGATIVE`
10. Record result summary and `GIT_COMMIT`
11. Identify `NEXT_WIP` from this roadmap
12. Only then begin the next WIP

Do **not** leave completed WIPs as `ACTIVE`.  
Do **not** start later phases merely because code is easy to write.

### Parallel work exception

`BYBIT-FUTURES-DATA-FOUNDATION-AND-LIVE-RECORDER-1` may start early because microstructure history cannot be recovered later. Use an official status (`PLANNED` / `ACTIVE` / …) and document that it is parallel. It must not change or block the current primary research WIP unless collector reliability requires intervention.

---

## Research rules (anti-overfitting / anti-leakage)

1. Never optimize a detector using the same target it later evaluates.
2. Every parameter search must identify: **DISCOVERY** / **VALIDATION** / **HOLDOUT/OOS** where applicable.
3. No future data may enter causal features.
4. Display displacement is not information availability.
5. Failed hypotheses stay recorded.
6. Do not tune ZigZag to maximize strategy PnL after freeze.
7. Do not select indicators using full-history performance.
8. Do not introduce ML before deterministic feature baselines exist.
9. Do not introduce leverage optimization before realistic liquidation and fee simulation exists.
10. Never call structural target reach a trading win rate.

---

## Artifact governance

Every WIP must state where its artifacts live.  
Research artifacts should have immutable WIP/version identifiers.  
**Do not overwrite prior experiment artifacts.**

Preferred pattern:

`artifacts/<WIP-ID>/`

or the project-consistent equivalent (e.g. S13 `/var/tmp/traiding_pilot_ui_workspace/<experiment>/`).

Every WIP report must list: artifact path, row counts, time range, parameters, Git commit, runtime/server if relevant.

---

## Git governance

At WIP closure:

- Working tree must be understood.
- Commit project code/docs required for the WIP.
- Record `GIT_COMMIT=<sha>` in both `ROADMAP.md` and `docs/wip/<WIP-ID>.md`.
- Runtime data / Parquet / large research outputs must **not** be committed unless intentionally appropriate.

---

## User review gate

A coder saying **PASS** does **not** automatically close a WIP.

If visual / business / research interpretation is required → `STATUS=REVIEW` and return evidence to the user.

Only after accepted outcome → `CLOSED` or `CLOSED_NEGATIVE`.

Especially mandatory for: chart/UI behavior, geometry interpretation, strategy conclusions, model selection, real trading readiness.

---

## Dependency chain

```
ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1
↓
WAVE-DATASET-FREEZE-1
↓
REVERSAL-EVENT-DATASET-1
↓
REVERSAL-INDICATOR-ENGINE-1
↓
VOLUME-ACCUMULATION-FEATURES-1
↓
INVERSE-INDICATOR-PREDICTOR-ENGINE-1
↓
PREDICTOR-CONFLUENCE-FEATURES-1
↓
REVERSAL-SIGNAL-EVENT-STUDY-1
↓
TRADING-RESEARCH-COCKPIT-FOUNDATION-1
↓
PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1
↓
TRADING-AGENT-FOUNDATION-AND-RESOURCE-ISOLATION-1
↓
TRADING-POLICY-MODEL-BAKEOFF-1
↓
QWEN-HISTORICAL-TRADING-PILOT-1
↓
[parallel / long-lead data foundation]
BYBIT-FUTURES-DATA-FOUNDATION-AND-LIVE-RECORDER-1
↓
HISTORICAL-BYBIT-FUTURES-BACKFILL-1
↓
FUTURES-OI-FUNDING-ORDERFLOW-FEATURES-1
↓
PROBABILISTIC-MARKET-STATE-ENGINE-1
↓
FUTURES-EXECUTION-SIMULATOR-V1
↓
OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1
↓
WALK-FORWARD-BACKTEST-1
↓
LIVE-SHADOW-TRADING-1
↓
REAL-EXECUTION-READINESS-1
```

---

## Historical baselines (completed before roadmap authority)

### WIP=EXPERT-MANUAL-ANNOTATION-BASELINE-1

STATUS=CLOSED

PHASE=Pre-roadmap / Expert geometry

GOAL:  
Manual expert wave annotation on ETHUSDT for reconstruction targets.

WHY:  
Need a human geometric ground truth before automated ZigZag.

DEPENDS_ON:  
none

INPUTS:  
ETHUSDT OHLCV; expert chart UI

EXPECTED_OUTPUTS:  
Persisted annotation points (gold set includes `fc08e5a8-…`)

ACCEPTANCE_GATE:  
Annotation set available for reconstruction search

ARTIFACTS:  
S13 `/var/tmp/expert_annotation_fc08e5a8_points.csv` (and annotation store)

GIT_COMMIT:  
PENDING (pre-roadmap)

RESULT_SUMMARY:  
Gold expert set ~111 points on 4H used for classic ZigZag reconstruction.

NEXT_WIP:  
CLASSIC-ZIGZAG-EXPERT-GEOMETRY-RECONSTRUCTION-1

---

### WIP=CLASSIC-ZIGZAG-EXPERT-GEOMETRY-RECONSTRUCTION-1

STATUS=CLOSED

PHASE=Pre-roadmap / Wave engine candidates

GOAL:  
Recover classic ZigZag parameters matching expert pivots (percent / absolute / ATR grids).

WHY:  
Need a deterministic wave engine before DiNapoli tests.

DEPENDS_ON:  
EXPERT-MANUAL-ANNOTATION-BASELINE-1

INPUTS:  
Expert points; ETHUSDT 4H

EXPECTED_OUTPUTS:  
Frozen ZigZag config candidate

ACCEPTANCE_GATE:  
Holdout match quality sufficient to freeze a candidate

ARTIFACTS:  
`/var/tmp/traiding_pilot_ui_workspace/zigzag_reconstruction/`

GIT_COMMIT:  
PENDING (pre-roadmap)

RESULT_SUMMARY:  
Frozen `ZIGZAG_GEOMETRY_ENGINE_V1` = percent **1.5% / depth 3 / backstep 0**. Holdout F1 ≈ 0.886; parameter stability flagged UNSTABLE but visually usable.

NEXT_WIP:  
CLASSIC-ZIGZAG-LIVE-CHART-1

---

### WIP=CLASSIC-ZIGZAG-LIVE-CHART-1

STATUS=CLOSED

PHASE=Pre-roadmap / Visualization

GOAL:  
Render live ZigZag on the expert LWC chart without viewport thrash.

WHY:  
Human inspection of wave engine on arbitrary TF.

DEPENDS_ON:  
CLASSIC-ZIGZAG-EXPERT-GEOMETRY-RECONSTRUCTION-1

INPUTS:  
Frozen percent ZigZag defaults; chart engine

EXPECTED_OUTPUTS:  
SHOW ZIGZAG + APPLY controls

ACCEPTANCE_GATE:  
Browser acceptance PASS

ARTIFACTS:  
`visualization/zigzag_live.py`, LWC integration

GIT_COMMIT:  
PENDING (pre-roadmap)

RESULT_SUMMARY:  
Live ZigZag confirmed on chart; pivots + current unconfirmed leg.

NEXT_WIP:  
DINAPOLI-COP-OP-XOP-4H-VALIDATION-1

---

### WIP=DINAPOLI-COP-OP-XOP-4H-VALIDATION-1

STATUS=CLOSED

PHASE=Pre-roadmap / Geometry Validation (4H only)

GOAL:  
Test whether COP/OP/XOP (0.618/1/1.618) relate to next ZigZag endpoint on 4H.

WHY:  
Original DiNapoli geometric hypothesis before multitf.

DEPENDS_ON:  
CLASSIC-ZIGZAG-LIVE-CHART-1

INPUTS:  
Percent ZigZag 1.5%/D3/B0; ETHUSDT 4H

EXPECTED_OUTPUTS:  
R distribution, reach rates, baselines, live SHOW DINAPOLI

ACCEPTANCE_GATE:  
Reported validation metrics + live UI

ARTIFACTS:  
`/var/tmp/traiding_pilot_ui_workspace/dinapoli_4h_validation/`

GIT_COMMIT:  
PENDING (pre-roadmap)

RESULT_SUMMARY:  
R median ≈ 1.03; COP/OP/XOP reach ≈ 0.76/0.52/0.27; signal **MODERATE**. Ratios not sharp multimodal peaks. Ready for multitf.

NEXT_WIP:  
DINAPOLI-COP-OP-XOP-MULTITIMEFRAME-SWEEP-1

---

### WIP=DINAPOLI-COP-OP-XOP-MULTITIMEFRAME-SWEEP-1

STATUS=CLOSED_NEGATIVE

PHASE=Pre-roadmap / Geometry Validation (fixed ZZ)

GOAL:  
With **identical** percent ZigZag across TFs, find where COP/OP/XOP geometry is most pronounced.

WHY:  
TF as independent variable (no per-TF ZigZag tuning).

DEPENDS_ON:  
DINAPOLI-COP-OP-XOP-4H-VALIDATION-1

INPUTS:  
Fixed ZZ 1.5%/D3/B0; TFs 5m…1D

EXPECTED_OUTPUTS:  
Multitf tables, control-ratio densities, bootstrap CIs

ACCEPTANCE_GATE:  
Reported rankings + control comparison

ARTIFACTS:  
`/var/tmp/traiding_pilot_ui_workspace/dinapoli_multitf_sweep/` — labeled **FIXED_ZZ_BASELINE_V1** (immutable)

GIT_COMMIT:  
PENDING (pre-roadmap)

RESULT_SUMMARY:  
**NEGATIVE for Fibonacci-specific modes.** R≈1 on all TFs; path reach consistent; densities at 0.618/1/1.618 not special vs controls. Fixed ZZ pathological on 5m–1H (TOO_DENSE) and 1D (MOVE_TOO_LARGE). Best research TF among comparable: **2H**. Forced next step: ZigZag normalization.

NEXT_WIP:  
ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1

---

### WIP=PROJECT-RESEARCH-ROADMAP-AND-WIP-GOVERNANCE-1

STATUS=CLOSED

PHASE=Governance

GOAL:  
Establish `ROADMAP.md` as project authority; WIP template; status/closure/anti-leakage rules.

WHY:  
Prevent ad hoc phase skipping and loss of negative results.

DEPENDS_ON:  
none (meta)

INPUTS:  
Completed geometry WIPs; project principle WHERE≠WHEN

EXPECTED_OUTPUTS:  
`ROADMAP.md`, `docs/wip/*`, README link

ACCEPTANCE_GATE:  
Roadmap lists all phases; current WIP visible; template + rules documented

ARTIFACTS:  
this file; `docs/wip/`

GIT_COMMIT:  
ea6e7e83b0ede9793a62a2fe5dfdc2d067573b26

RESULT_SUMMARY:  
Roadmap authority established. Primary research WIP remains Phase 0 normalization retest (REVIEW).

NEXT_WIP:  
Accept/close `ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1`, then `WAVE-DATASET-FREEZE-1`

---

## PHASE 0 — Geometry Validation

### WIP=ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1

STATUS=CLOSED

PHASE=0 — Geometry Validation

GOAL:  
Normalize ZigZag wave significance across timeframes and finish the original geometry question. Determine whether R≈1 persists after normalization; whether 0.618/1.000/1.618 have special predictive significance; whether structure is better described by a continuous next-wave magnitude distribution.

WHY:  
Fixed-percent multitf was confounded by pathological pivot density; cannot cleanly compare TFs or close Fibonacci hypothesis without normalized swings.

DEPENDS_ON:  
DINAPOLI-COP-OP-XOP-MULTITIMEFRAME-SWEEP-1 CLOSED_NEGATIVE

INPUTS:  
ETHUSDT TFs 5m…1D; FIXED_ZZ_BASELINE_V1 (immutable); ATR / vol-percent ZigZag families

EXPECTED_OUTPUTS:  
Normalized ZZ config; retest of R / COP-OP-XOP / controls; classification freeze note

ACCEPTANCE_GATE:  
Do not proceed to market-context research until reported and closed. If Fibonacci-specific attraction unsupported → **do not** continue tuning Fibonacci ratios; preserve negative result.

ARTIFACTS:  
`/var/tmp/traiding_pilot_ui_workspace/dinapoli_normalized_retest/`  
Report: `docs/wip/ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1.md`

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
**Accepted CLOSED (experiment succeeded; Fibonacci-specific hypothesis unsupported).**  
`DINAPOLI_SPECIFIC_RATIOS_SUPPORTED=NO`; COP/OP/XOP ratio special = NO/NO/NO.  
`LEG_PERSISTENCE_SUPPORTED=YES`; `CONTINUOUS_WAVE_DISTRIBUTION_SUPPORTED=YES`.  
R median across TFs ≈ 1. No reproducible special density at 0.618/1.000/1.618 vs controls.  
Freeze: `DINAPOLI_SPECIFIC_RATIOS_NOT_SUPPORTED`. Retain wave geometry, R≈1 baseline, empirical R distribution.  
No single global ATR; group configs. `GEOMETRY_COMPARABLE_ACROSS_TF=NO`. 1H flagged MARGINAL_TOO_DENSE.

NEXT_WIP:  
WAVE-DATASET-FREEZE-1

---

## PHASE 1 — Wave Engine Freeze

### WIP=WAVE-DATASET-FREEZE-1

STATUS=CLOSED

PHASE=1 — Wave Engine Freeze

GOAL:  
Freeze deterministic wave construction. Persist `WAVE_ENGINE_VERSION`, ZigZag type, normalization method, parameters. Generate full historical `Z0→Zn` with leg attributes (times, prices, direction, move_abs/pct/atr, duration, R vs preceding structures).

WHY:  
Downstream WHEN/WHERE research needs an immutable wave dataset.

DEPENDS_ON:  
ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1 CLOSED

INPUTS:  
Accepted normalized (group) ZigZag freeze decision from Phase 0

EXPECTED_OUTPUTS:  
Versioned wave parquet/CSV + parameter manifest (`WAVE_ENGINE_V1` / `WAVE_DATASET_V1`)

ACCEPTANCE_GATE:  
Parameters frozen; **must not** later be optimized to improve trading PnL; STATUS→REVIEW for user acceptance before CLOSED

ARTIFACTS:  
S13 `/var/tmp/traiding_pilot_ui_workspace/wave_dataset_v1/`  
Local manifests: `artifacts/WAVE-DATASET-FREEZE-1/`  
Report: `docs/wip/WAVE-DATASET-FREEZE-1.md`

GIT_COMMIT:  
841ffa24dde1793dc4f98e9b379b6d2a879e32aa

RESULT_SUMMARY:  
**CLOSED.** `WAVE_ENGINE_V1` + `WAVE_DATASET_V1` accepted. Decisions: `DINAPOLI_SPECIFIC_RATIOS_NOT_SUPPORTED`, `WAVE_GEOMETRY_SUPPORTED`, `LEG_PERSISTENCE_SUPPORTED`, `R_IS_CONTINUOUS_TARGET`, `LEG_PERSISTENCE_BASELINE_V1` (R_BASELINE=1.0). Do not modify WAVE_DATASET_V1.

NEXT_WIP:  
REVERSAL-EVENT-DATASET-1

---

## PHASE 2 — Reversal Event Dataset

### WIP=REVERSAL-EVENT-DATASET-1

STATUS=CLOSED

PHASE=2 — Reversal Event Dataset

GOAL:  
Turn historical wave pivots into causal reversal-study events. True pivot C is retrospective label only. Synchronized causal windows from 4H/1H/15m/5m (and other TFs if Phase 0 justifies).

WHY:  
Enable WHEN studies without leakage from future bars.

DEPENDS_ON:  
WAVE-DATASET-FREEZE-1 CLOSED

INPUTS:  
Frozen `WAVE_DATASET_V1` (immutable)

EXPECTED_OUTPUTS:  
`REVERSAL_EVENT_DATASET_V1` + schema registry + anti-leakage API

ACCEPTANCE_GATE:  
WAVE_DATASET_V1 unchanged; causal vs retrospective columns separated; anti-leakage tests PASS; STATUS→REVIEW before CLOSED

ARTIFACTS:  
S13 `/var/tmp/traiding_pilot_ui_workspace/reversal_event_dataset_v1/`  
`artifacts/REVERSAL-EVENT-DATASET-1/`  
`docs/wip/REVERSAL-EVENT-DATASET-1.md`

GIT_COMMIT:  
6f9f47ccaf094f74c69ca88c5208b0667040035c

RESULT_SUMMARY:  
**CLOSED.** User accepted. EVENT_DATASET_VERSION=REVERSAL_EVENT_DATASET_V1. Evidence: TOTAL_EVENTS=9992; ANTI_LEAKAGE_TESTS=PASS; UNFINISHED_HIGHER_TF_BAR_TEST=PASS; DATA_QUALITY=PASS; DISCOVERY=5301 / VALIDATION=2076 / OOS=2586. Do not modify WAVE_DATASET_V1 or REVERSAL_EVENT_DATASET_V1.

NEXT_WIP:  
REVERSAL-INDICATOR-ENGINE-1

---

## PHASE 3 — Indicator Engine

### WIP=REVERSAL-INDICATOR-ENGINE-1

STATUS=CLOSED

PHASE=3 — Indicator Engine

GOAL:  
One deterministic causal indicator library. First priority: DiNapoli-style DMA 3x3 / 7x5 / 25x5, Stochastic + displaced, MACD + displaced; then standard momentum/trend/volatility/candle families. Mandatory time semantics: `CALCULATED_AT` / `AVAILABLE_AT` / `DISPLAYED_AT`.

WHY:  
Shared causal feature substrate for WHEN signals.

DEPENDS_ON:  
REVERSAL-EVENT-DATASET-1

INPUTS:  
OHLCV per TF; displacement rules

EXPECTED_OUTPUTS:  
Indicator library + availability timestamps

ACCEPTANCE_GATE:  
Displacement never creates future leakage; unit tests for time semantics

ARTIFACTS:  
`artifacts/REVERSAL-INDICATOR-ENGINE-1/` (planned)

GIT_COMMIT:  
44749b91ff299e7b3e70251f60bdb80f413238fd

RESULT_SUMMARY:  
**CLOSED.** User accepted. INDICATOR_ENGINE_VERSION=INDICATOR_ENGINE_V1. Freeze semantics. Evidence: DMA 3x3/7x5/25x5; Stoch/MACD (+displaced); RSI/ROC/Momentum/CCI/Williams; SMA/EMA/WMA/ADX; ATR/BB/realized vol; candle; basic volume; 54 parameter sets; anti-leakage/reference/HTF/warmup/gap PASS.

NEXT_WIP:  
VOLUME-ACCUMULATION-FEATURES-1

---

## PHASE 4 — Volume and Accumulation Engine

### WIP=VOLUME-ACCUMULATION-FEATURES-1

STATUS=CLOSED

PHASE=4 — Volume and Accumulation

GOAL:  
Mathematically describe volume, compression, and accumulation (relative volume, z-scores, range duration/width, ATR/vol contraction, bars/volume inside range, false breakouts, rejection/breakout strength).

WHY:  
Market-context features after geometry freeze.

DEPENDS_ON:  
REVERSAL-INDICATOR-ENGINE-1

INPUTS:  
OHLCV volume; event windows

EXPECTED_OUTPUTS:  
Causal volume/accumulation feature tables

ACCEPTANCE_GATE:  
Features causal; no futures enrichment required yet

ARTIFACTS:  
`artifacts/VOLUME-ACCUMULATION-FEATURES-1/` (planned)

GIT_COMMIT:  
9f1a186d7526c52807127c4e0d2bc9def8b29f70

RESULT_SUMMARY:  
**CLOSED.** User accepted. ENGINE_VERSION=VOLUME_ACCUMULATION_ENGINE_V1; FEATURE_COUNT=63. Freeze semantics. Validation PASS (streaming/reference/mutation/true-C/outcome/HTF/warmup/gap).

NEXT_WIP:  
INVERSE-INDICATOR-PREDICTOR-ENGINE-1

---

## PHASE 5 — Inverse Indicator Predictor Engine

### WIP=INVERSE-INDICATOR-PREDICTOR-ENGINE-1

STATUS=CLOSED

PHASE=5 — Inverse Predictors

GOAL:  
Build our own predictors: at what future **PRICE** would an indicator signal? DMA / Stochastic / MACD / RSI / oscillator predictors where feasible. Output `PREDICTOR_PRICE`, `CALCULATED_AT`, validity/invalidation semantics.

WHY:  
WHERE-layer structure without proprietary DiNapoli code recovery.

DEPENDS_ON:  
VOLUME-ACCUMULATION-FEATURES-1  
(also needs indicator engine)

INPUTS:  
Causal indicator definitions

EXPECTED_OUTPUTS:  
Predictor price series + invalidation rules

ACCEPTANCE_GATE:  
No attempt to recover proprietary DiNapoli code; own inverse formulas validated for causality

ARTIFACTS:  
`artifacts/INVERSE-INDICATOR-PREDICTOR-ENGINE-1/` (planned)

GIT_COMMIT:  
55cf7ae7244bcce19db6c4052c4e9e87d4d8259a

RESULT_SUMMARY:  
**CLOSED.** User accepted. ENGINE_VERSION=INVERSE_PREDICTOR_ENGINE_V1; 15 types / 22 parameter sets. Freeze predictor mathematics. Stochastic partial (K/D REQUIRES_INTRABAR_ASSUMPTION). Replay/anti-leakage/streaming PASS.

NEXT_WIP:  
PREDICTOR-CONFLUENCE-FEATURES-1

---

## PHASE 6 — Predictor Confluence

### WIP=PREDICTOR-CONFLUENCE-FEATURES-1

STATUS=CLOSED

PHASE=6 — Predictor Confluence

GOAL:  
Measure whether independent predicted reversal levels cluster (`PREDICTOR_COUNT`, cluster width, distance, counts within 0.10/0.25/0.50%).

WHY:  
Test association of tight WHERE clusters with subsequent real reversals.

DEPENDS_ON:  
INVERSE-INDICATOR-PREDICTOR-ENGINE-1

INPUTS:  
Predictor price outputs; reversal events

EXPECTED_OUTPUTS:  
Confluence feature table + association study

ACCEPTANCE_GATE:  
Association tested without claiming WHEN entry

ARTIFACTS:  
`artifacts/PREDICTOR-CONFLUENCE-FEATURES-1/`

GIT_COMMIT:  
c40cdc3f60bd09a0278c0018c097b44e9d886fbe

RESULT_SUMMARY:  
**CLOSED.** User accepted. ENGINE_VERSION=PREDICTOR_CONFLUENCE_ENGINE_V1; FEATURE_COUNT=100. RAW+FAMILY_NORMALIZED; within-TF+cross-TF; temporal. Batch/streaming + anti-leakage PASS. Freeze confluence semantics. Do not modify during REVERSAL-SIGNAL-EVENT-STUDY-1.

NEXT_WIP:  
REVERSAL-SIGNAL-EVENT-STUDY-1

---

## PHASE 7 — WHEN — Single Signal Tournament

### WIP=ORIGINAL-DINAPOLI-STYLE-WHEN-RECONSTRUCTION-1

STATUS=CLOSED

PHASE=7 — WHEN (core)

RESEARCH_VERDICT=COMPOSITE_NOT_BETTER_THAN_PRICE

BEST_HUMAN_COMPOSITE=display-aligned DMA 3x3 + Stochastic 14/3/3 + confirmation_window=3 + signal_expiration=5

NOTE: Not a profitability verdict. OOS locked; no PnL.

GIT_COMMIT=5924b9eee07d3e38f4365c4977166a27dbf07962

NEXT_WIP=TRADING-RESEARCH-COCKPIT-FOUNDATION-1

---

### WIP=DISPLACED-CONFLUENCE-AND-VOLATILITY-GATE-STUDY-1

STATUS=SUPERSEDED

PHASE=7 — WHEN (core)

SUPERSEDED_BY: ORIGINAL-DINAPOLI-STYLE-WHEN-RECONSTRUCTION-1

NOTE: Incomplete mid-flight run stopped; scope absorbed into fuller reconstruction (adds OB/OS composite, geometry stages, volume filter, MTF, ablation).

---

### WIP=REVERSAL-SIGNAL-EVENT-STUDY-1

STATUS=PAUSED

PHASE=7 — WHEN (core) — REVIEW_COMPLETION deferred

GOAL:  
First real WHEN study: pivot-centered event study + continuous-timeline false-positive scan. Causal directional candidates vs price baselines; context enrichment separate from direction. DISCOVERY explore → freeze → VALIDATION; OOS locked.

WHY:  
Core WHEN question; must not conflate with WHERE or trading PnL. Valid as **single-candidate baseline** only.

DEPENDS_ON:  
PREDICTOR-CONFLUENCE-FEATURES-1 (CLOSED)

INPUTS:  
REVERSAL_EVENT_DATASET_V1; INDICATOR/VOLUME/INVERSE_PREDICTOR/CONFLUENCE engines (frozen V1)

EXPECTED_OUTPUTS:  
Candidate registry, causal signal ledgers, label matches, multi-criteria leaderboards, Pareto shortlist, validation degradation, RESEARCH_VERDICT

ACCEPTANCE_GATE:  
Dual analyses complete; OOS_OPENED=NO; no ML/combinations/PnL; frozen engines unchanged; READY_FOR_USER_REVIEW

NOTE:  
Provisional WHEN_SIGNAL_WEAK / PRICE_BASELINE_BEATEN=NO preserved in V1_INITIAL for singles already evaluated. Does **not** mean original composite failed.

ARTIFACTS:  
`artifacts/REVERSAL-SIGNAL-EVENT-STUDY-1/`  
Immutable initial: `.../REVERSAL_SIGNAL_EVENT_STUDY_V1_INITIAL/`

GIT_COMMIT:  
d2af069d45f1fd2b6c8db76ad4cee25ce858945f

RESULT_SUMMARY:  
**ACTIVE (REVIEW_COMPLETION).** Initial run preserved (PRICE_BASELINE_BEATEN=NO provisional). Completing context plumbing + enrichment, inverse-predictor continuous scan, confluence enrichment, cross-TF normalized scoring. OOS locked. Do not activate later WIP.

NEXT_WIP:  
Do not auto-activate.

---

## PHASE 8 — Trading UI / Execution foundation

### WIP=TRADING-RESEARCH-COCKPIT-FOUNDATION-1

STATUS=CLOSED

PHASE=8 — Execution / UI foundation

GOAL:  
Extend trading UI (`:8055`) with historical run result panel below chart. TRADING_RUN_RESULT_V1 contract, repository, REST API, economic reconciliation validator, null-vs-zero semantics.

DEPLOYED:  
`http://10.8.0.13:8055/` — runtime visual acceptance PASS (2026-08-31).

ACCEPTANCE_GATE:  
Chart regression PASS; no fake PnL; STRUCTURAL_ONLY protection PASS; fixtures disabled in production.

ARTIFACTS:  
`artifacts/TRADING-RESEARCH-COCKPIT-FOUNDATION-1/` (includes runtime screenshots)

GIT_COMMIT:  
fd4524ce0cb13f43574f8f50bbad6d257a9ed68b

RESULT_SUMMARY:  
Panel + API + repository shipped. Production exposes one STRUCTURAL_ONLY research run only. Monetary fixtures test-only via `TRADING_RUN_INCLUDE_FIXTURES=1`.

NEXT_WIP:  
PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1 (do not auto-activate)

---

## PHASE 8 — Bybit Futures Data Foundation

### WIP=BYBIT-FUTURES-DATA-FOUNDATION-AND-LIVE-RECORDER-1

STATUS=PLANNED

PHASE=8 — Futures Data Foundation

GOAL:  
Start and maintain permanent ETHUSDT Linear Perpetual public live collection on **S7**: `publicTrade`, `tickers`, `allLiquidation`, `orderbook.50`. Parquet/ZSTD for HF; PostgreSQL for metadata/health/research results only.

WHY:  
Microstructure history is non-recoverable if not recorded.

DEPENDS_ON:  
May start early (parallel exception); conceptually after/alongside Phase 7 for research use

INPUTS:  
Bybit public WS; S7 host

EXPECTED_OUTPUTS:  
Live recorder + health metrics

ACCEPTANCE_GATE:  
Stable capture; no trading API key required

ARTIFACTS:  
S7 data roots (to be documented at start)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1 (do not auto-activate)

NOTE:  
Long-lead data foundation — may start in parallel per global exception rule, but is **not** the immediate next primary research sequence after cockpit closure.

---

## PHASE 8b — Planned execution / agent sequence (not active)

### WIP=MULTITF-DISPLACED-INDICATOR-AND-GEOMETRY-BANK-1

STATUS=CLOSED

PHASE=8a — Feature bank (formulas, registries, causal alignment)

GOAL:  
Complete causal multi-TF displaced indicator + geometry feature bank (`MULTITF_INDICATOR_FEATURE_BANK_V1`). No parameter optimization.

FORMULA_AUTHORITY_COMMIT=b93f3ca5655ecd727b6f5345c41aa5c434f3bfd0

FULL_HISTORY_GAP_AUDIT_COMMIT=2d8a7384987914436d036d5a2c4edb9e1badb81c

GIT_COMMIT=2d8a7384987914436d036d5a2c4edb9e1badb81c

RESULT_SUMMARY:  
**CLOSED.** Segment semantics + DiNapoli reference seed fixes accepted. Full-history S13 gap audit: 1,047,213 bars, 95 gaps, 105 segments; all recoverable gaps recovered; `PERMANENT_INVALID_AFTER_RECOVERABLE_GAP_COUNT=0`. Real-gap segment independence PASS; ATR boundary PASS. No optimization / signal search / trading PnL / OOS.

ARTIFACTS:  
`artifacts/MULTITF-DISPLACED-INDICATOR-AND-GEOMETRY-BANK-1/` (includes `full_history_gap_audit_v1.csv`, `full_history_gap_audit_summary_v1.json`)

PARAMETER_OPTIMIZATION_PERFORMED=NO  
SIGNAL_SEARCH_PERFORMED=NO  
TRADING_PNL_PERFORMED=NO  
OOS_OPENED=NO

NEXT_WIP:  
`OSCILLATOR-PREDICTOR-REFERENCE-1` (implemented — REVIEW)

### WIP=OSCILLATOR-PREDICTOR-REFERENCE-1

STATUS=CLOSED

PHASE=8a — Oscillator predictor reference

GOAL:  
Causal price-domain predictor layer: documented DNO reference, project-style dynamic OB/OS bands, integration with existing inverse predictor engine. No parameter optimization.

FINAL_AUTHORITY_COMMIT=6b1e34e4dffb469e0b9392c33d20e5689a2cdfe2

DNO_REFERENCE_VERSION=DINAPOLI_DETRENDED_OSCILLATOR_REFERENCE_V1

PROJECT_DINAPOLI_STYLE_PREDICTOR_VERSION=PROJECT_DINAPOLI_STYLE_OSCILLATOR_PREDICTOR_V1

PROPRIETARY_EXACT_REPLICATION=NO

TARGET_AGGREGATION=PROJECT_MEAN_CONFIRMED_EXTREMA_V1

PREDICTOR_EXTREMA_CROSS_GAP=NO

ARTIFACTS:  
`artifacts/OSCILLATOR-PREDICTOR-REFERENCE-1/`

PARAMETER_OPTIMIZATION_PERFORMED=NO  
SIGNAL_SEARCH_PERFORMED=NO  
TRADING_PNL_PERFORMED=NO  
OOS_OPENED=NO

NEXT_WIP:  
`OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1` (CLOSED)

HISTORICAL_EVENT_STUDY_PERFORMED=YES

### WIP=OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1

STATUS=CLOSED

PHASE=8a — Oscillator predictor historical event study

GOAL:  
Determine whether the fixed reference oscillator predictor contains useful historical information (reach, distance calibration, cross-event reversal, controls). Not a trading strategy test.

PREDICTOR_AUTHORITY_COMMIT=6b1e34e4dffb469e0b9392c33d20e5689a2cdfe2

FIXED_CONFIG=7 / 2 / 100 / 5 / 0.80

TARGET_AGGREGATION=PROJECT_MEAN_CONFIRMED_EXTREMA_V1

FINAL_ACCEPTED_COMMIT=6c2d13fee369710a063cfaac0033993acf3767ae

FINAL_INTEGRITY_IMPLEMENTATION_COMMIT=bf727539a98dfd323bfe6703fdfc5b2d2aec372a

RESEARCH_VERDICT=PREDICTOR_EFFECT_WEAK

BASE_RATE_ASSOCIATION=SUPPORTED  
FORECAST_REALIZATION_EFFECT=SUPPORTED  
DYNAMIC_VS_DNO_QUANTILE=MIXED  
DYNAMIC_VS_ATR=MIXED  
LOW_TF_STABILITY=STABLE_POSITIVE  
HIGH_TF_STABILITY=UNSTABLE  
PROJECT_DYNAMIC_EXTREMA_UNIQUE_EDGE=NOT_ESTABLISHED

ARTIFACTS:  
`artifacts/OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1/`  
(preserved: `STUDY_V1_ORIGINAL_RESULT/`, `METHODOLOGY_FIX_V1/`, `FINAL_INTEGRITY_V1/`)

PARAMETER_OPTIMIZATION_PERFORMED=NO  
SIGNAL_SEARCH_PERFORMED=NO  
TRADING_PNL_PERFORMED=NO  
OOS_OPENED=NO  
OOS_ACCESS_COUNT=0

NEXT_WIP:  
`MULTITF-COMPOSITE-SIGNAL-SEARCH-1` (PLANNED — do not activate without user acceptance)

### WIP=MULTITF-INDICATOR-PARAMETER-SEARCH-1

STATUS=CLOSED

PHASE=8a — Multi-TF indicator parameter search

GOAL:  
Find stable indicator configurations separately for each timeframe and direction using registered DMA/Stoch/MACD/DNO-predictor families. Not composite search, not trading/PnL, OOS locked.

DEPENDS_ON:  
`OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1` (CLOSED), `MULTITF-DISPLACED-INDICATOR-AND-GEOMETRY-BANK-1`, `REVERSAL-EVENT-DATASET-1`, `REVERSAL-SIGNAL-EVENT-STUDY-1`

ARTIFACTS:  
`artifacts/MULTITF-INDICATOR-PARAMETER-SEARCH-1/`

GIT_COMMIT:  
f232422

RESULT_SUMMARY:  
Accepted validation closure. Active authority is SEARCH_SPEC_V2. Discovery FDR was invalid and not used for selection; redundancy was diagnostic only. Validation accepted; OOS opened NO; PnL tested NO. Evidence: `wip_closure_v1.json` and `validation_independent_review_v1.json`.

### WIP=PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1

STATUS=CLOSED_NEGATIVE

MODE=`FROZEN-PROBABILITY-TO-PNL-1`

PARENT_OOS_RESULT_COMMIT=`5e498326d0f0ca747e042f29e4bf681cb7efb8e6`

POLICY=`30m/60m separate; DEVELOPMENT OOF Q10/Q90; one position; 1x; 100% current equity; fixed 30m/60m hold`

COSTS=`TAKER_FEE_PER_SIDE=0.00055; SLIPPAGE_PER_SIDE=0.00010; primary round trip=13 bps; exact historical funding excluded`

RESULT_SUMMARY=`30m gross +124.3455%, net -99.9999993%, ending 0.0000007048 USDT; 60m gross +21.0514%, net -99.9999518%, ending 0.0000481767 USDT; both EXECUTION_WEAK`

FINAL_INTERPRETATION=`MODEL_EDGE_EXISTS=YES; CURRENT_EXECUTION_POLICY_NOT_SUPPORTED; POLICY_TRADABLE_AT_13BPS=NO; turnover and realized per-trade edge are far too small relative to 13 bps friction`

FINAL_AUTHORITY=`90570dbfe41abcdbbf0a2b6beafdc738148b6176`

GIT_COMMIT=`5079c3df5d5d7f629a3249e0f0617163ae5733ac`

ACCOUNT_RUIN_RULE:

- `STARTING_EQUITY_USDT=100`
- External recapitalization is forbidden.
- When `EQUITY_USDT <= 0`, set `ACCOUNT_RUINED=YES`, record
  `RUIN_TIMESTAMP` and `RUIN_TRADE_ID`, and set
  `STOP_OPENING_NEW_POSITIONS=YES`.
- No additional virtual capital may be deposited after ruin.
- Required report fields: `MIN_EQUITY_USDT`, `ACCOUNT_RUINED`,
  `RUIN_TIMESTAMP`, and `TRADES_BEFORE_RUIN`.

### WIP=PROBABILITY-TRADING-POLICY-RESEARCH-1

STATUS=REVIEW

MODE=`DEVELOPMENT-OOF-LOW-TURNOVER-POLICY-1`

PHASE=`Development OOF probability-to-trading-policy research`

MODEL_AUTHORITY=`860c4683bd93593e204656a903c29776b0e75225`

INPUTS=`30m and 60m CatBoost / FS_FULL / RAW frozen DEVELOPMENT OOF predictions only`

SEARCH_SPACE=`1728 frozen candidates: entry source × confidence quantile × persistence × cooldown × dynamic exit × min hold × max hold`

OLD_OOS_LOCK=`2023-06-20T06:14:59.999999Z through 2026-07-31T23:59:59.999999Z; no policy search, validation, comparison, or reexecution`

ARTIFACTS=`/var/tmp/traiding_pilot_ui_workspace/artifacts/PROBABILITY-TRADING-POLICY-RESEARCH-1/`

RESULT_SUMMARY=`NO_VALIDATED_POLICY; discovery eligible 100/1728; retained 20; validation eligible 0/20; no selected policy; confirmation untouched and run count 0`

GIT_COMMIT=`e6d3d093214074d255c6625d116b7825dbf5d855`

NEXT_WIP=`FUTURES-PREDICTIVE-FEATURE-MODEL-V2-1 proposed; do not start automatically`

### WIP=TRADING-AGENT-FOUNDATION-AND-RESOURCE-ISOLATION-1

STATUS=PLANNED

### WIP=TRADING-POLICY-MODEL-BAKEOFF-1

STATUS=PLANNED

### WIP=QWEN-HISTORICAL-TRADING-PILOT-1

STATUS=PLANNED

---

### WIP=HISTORICAL-FUTURES-BACKFILL-1

STATUS=PLANNED

PHASE=9 — Historical Backfill

GOAL:  
Backfill as much ETHUSDT perpetual history as possible from official Bybit sources first; produce DATA GAP MATRIX; paid sources only with explicit user decision.

WHY:  
Research needs history beyond live recorder start.

DEPENDS_ON:  
BYBIT-FUTURES-DATA-FOUNDATION-AND-LIVE-RECORDER-1

INPUTS:  
Official Bybit historical APIs/downloads

EXPECTED_OUTPUTS:  
Backfilled datasets + gap matrix

ACCEPTANCE_GATE:  
Gap matrix complete; no purchase without user decision

ARTIFACTS:  
`artifacts/HISTORICAL-FUTURES-BACKFILL-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1

---

## PHASE 10 — Futures Market Features

### WIP=FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1

STATUS=PLANNED

PHASE=10 — Futures Features

GOAL:  
Causal OI / funding / basis / trade / orderbook features.

WHY:  
Microstructure context for WHEN/WHERE confluence.

DEPENDS_ON:  
HISTORICAL-FUTURES-BACKFILL-1

INPUTS:  
Futures datasets

EXPECTED_OUTPUTS:  
Feature tables with availability timestamps

ACCEPTANCE_GATE:  
Causal only; documented definitions

ARTIFACTS:  
`artifacts/FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
LIQUIDATION-PRESSURE-MAP-1

---

## PHASE 11 — Liquidation Engine

### WIP=LIQUIDATION-PRESSURE-MAP-1

STATUS=PLANNED

PHASE=11 — Liquidation Engine

GOAL:  
(A) Actual liquidation aggregates; (B) estimated liquidation pressure with exchange-correct rules for 10x–50x long/short — not crude 1/leverage. Validate estimated clusters vs subsequent actual bursts.

WHY:  
Adverse excursion / cascade risk for futures strategy.

DEPENDS_ON:  
FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1

INPUTS:  
Liquidation events; mark/OI/volume

EXPECTED_OUTPUTS:  
Actual + estimated maps; validation study

ACCEPTANCE_GATE:  
Exchange-correct formulas; validation reported

ARTIFACTS:  
`artifacts/LIQUIDATION-PRESSURE-MAP-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
REVERSAL-CONFLUENCE-STUDY-1

---

## PHASE 12 — Reversal Confluence

### WIP=REVERSAL-CONFLUENCE-STUDY-1

STATUS=PLANNED

PHASE=12 — Reversal Confluence

GOAL:  
Combine only individually validated signal families (geometry, indicators, predictors, confluence, volume, accumulation, OI, funding, basis, order flow, liquidations). Avoid brute-force combinatorial overfitting.

WHY:  
Test whether combinations improve WHEN detection.

DEPENDS_ON:  
LIQUIDATION-PRESSURE-MAP-1  
(and prior validated feature WIPs)

INPUTS:  
Validated feature families only

EXPECTED_OUTPUTS:  
Confluence study with anti-overfit protocol

ACCEPTANCE_GATE:  
No kitchen-sink search; discovery/validation split enforced

ARTIFACTS:  
`artifacts/REVERSAL-CONFLUENCE-STUDY-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
REVERSAL-MODEL-V1

---

## PHASE 13 — Reversal Model V1

### WIP=REVERSAL-MODEL-V1

STATUS=PLANNED

PHASE=13 — ML V1

GOAL:  
ML only after deterministic features validated. Explicit probabilistic/regression targets (not generic candles→BUY/SELL). Start with Logistic / Ridge / CatBoost / LightGBM.

WHY:  
Structured learning on validated features.

DEPENDS_ON:  
REVERSAL-CONFLUENCE-STUDY-1

INPUTS:  
Frozen feature sets; event labels

EXPECTED_OUTPUTS:  
Model cards + OOS metrics

ACCEPTANCE_GATE:  
No RL in V1; neural only if simpler models hit a real ceiling

ARTIFACTS:  
`artifacts/REVERSAL-MODEL-V1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
FUTURES-RISK-AND-ENTRY-ENGINE-1

---

## PHASE 14 — Trading / Risk Engine

### WIP=FUTURES-RISK-AND-ENTRY-ENGINE-1

STATUS=PLANNED

PHASE=14 — Risk / Entry

GOAL:  
Strategy principle: WHERE → WAIT → WHEN → **one entry** (no averaging ladder). Pre-trade: size, margin, liquidation price, distance vs empirical MAE; reject or reduce leverage if incompatible.

WHY:  
Separate execution risk from signal research.

DEPENDS_ON:  
REVERSAL-MODEL-V1

INPUTS:  
Signals; MAE distributions by class; exchange risk params

EXPECTED_OUTPUTS:  
Risk gate library + decision logs

ACCEPTANCE_GATE:  
No averaging in primary new strategy; liquidation distance check mandatory

ARTIFACTS:  
`artifacts/FUTURES-RISK-AND-ENTRY-ENGINE-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
FUTURES-EXECUTION-SIMULATOR-1

---

## PHASE 15 — Futures Execution Simulator

### WIP=FUTURES-EXECUTION-SIMULATOR-1

STATUS=PLANNED

PHASE=15 — Execution Simulator

GOAL:  
Realistic futures simulation at 3x/5x/7x/10x with fees, funding, spread, slippage, mark-price liquidation, maintenance margin, risk tiers, liquidation fee.

WHY:  
Spot candle close is not a futures execution model.

DEPENDS_ON:  
FUTURES-RISK-AND-ENTRY-ENGINE-1

INPUTS:  
Risk engine; futures market data

EXPECTED_OUTPUTS:  
Simulator + leverage grids

ACCEPTANCE_GATE:  
Mark-price liquidation path; fees/funding included

ARTIFACTS:  
`artifacts/FUTURES-EXECUTION-SIMULATOR-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1

---

## PHASE 16 — Old Strategy Reconstruction

### WIP=OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1

STATUS=PLANNED

PHASE=16 — Old vs New

GOAL:  
Reconstruct historical manual strategy (zone → pending → x10 → averaging up to ~50% margin) vs new WHERE→WAIT→WHEN→one entry. Mandatory metric: `OLD_LIQUIDATED_BUT_TARGET_LATER_REACHED`.

WHY:  
Quantify why the old strategy failed.

DEPENDS_ON:  
FUTURES-EXECUTION-SIMULATOR-1

INPUTS:  
Identical periods/data; both strategy definitions

EXPECTED_OUTPUTS:  
Head-to-head metrics (WR, expectancy, PF, DD, liquidations, fees, funding, MAE/MFE)

ACCEPTANCE_GATE:  
Mandatory liquidation-vs-later-target metric present

ARTIFACTS:  
`artifacts/OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
WALK-FORWARD-BACKTEST-1

---

## PHASE 17 — Walk-Forward Validation

### WIP=WALK-FORWARD-BACKTEST-1

STATUS=PLANNED

PHASE=17 — Walk-Forward

GOAL:  
TRAIN → VALIDATE → FREEZE → FUTURE TEST; then rolling walk-forward. Final metrics: expectancy, PF, max DD, return/DD, Sharpe, Sortino, liquidations, P95 MAE, fees, funding, OOS return.

WHY:  
No final result from train=test history.

DEPENDS_ON:  
OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1

INPUTS:  
Frozen strategy; simulator

EXPECTED_OUTPUTS:  
Walk-forward report

ACCEPTANCE_GATE:  
Explicit freeze before future test

ARTIFACTS:  
`artifacts/WALK-FORWARD-BACKTEST-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
LIVE-SHADOW-TRADING-1

---

## PHASE 18 — Live Shadow Trading

### WIP=LIVE-SHADOW-TRADING-1

STATUS=PLANNED

PHASE=18 — Shadow

GOAL:  
Frozen strategy on live data without money; persist every decision before outcome known; no retrospective rewriting.

WHY:  
Bridge from backtest to operational reality.

DEPENDS_ON:  
WALK-FORWARD-BACKTEST-1

INPUTS:  
Live recorder; frozen strategy

EXPECTED_OUTPUTS:  
Shadow decision log + outcomes

ACCEPTANCE_GATE:  
Pre-outcome persistence proven

ARTIFACTS:  
`artifacts/LIVE-SHADOW-TRADING-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
REAL-EXECUTION-READINESS-1

---

## PHASE 19 — Real Execution Gate

### WIP=REAL-EXECUTION-READINESS-1

STATUS=PLANNED

PHASE=19 — Real Execution Gate

GOAL:  
Determine readiness for any real-money pilot (API reliability, latency, spread, slippage, fees, funding, order lifecycle, restart/recovery). **Do not enable trading automatically.** Real-money activation always requires separate explicit user decision.

WHY:  
Final safety gate.

DEPENDS_ON:  
LIVE-SHADOW-TRADING-1

INPUTS:  
Shadow ops evidence; exchange connectivity tests

EXPECTED_OUTPUTS:  
Readiness checklist + go/no-go recommendation

ACCEPTANCE_GATE:  
User explicit decision required for any live money

ARTIFACTS:  
`artifacts/REAL-EXECUTION-READINESS-1/` (planned)

GIT_COMMIT:  
PENDING

RESULT_SUMMARY:  
PENDING

NEXT_WIP:  
none (end of planned chain)

---

## WIP index

| WIP ID | Status | Phase |
|---|---|---|
| EXPERT-MANUAL-ANNOTATION-BASELINE-1 | CLOSED | Historical |
| CLASSIC-ZIGZAG-EXPERT-GEOMETRY-RECONSTRUCTION-1 | CLOSED | Historical |
| CLASSIC-ZIGZAG-LIVE-CHART-1 | CLOSED | Historical |
| DINAPOLI-COP-OP-XOP-4H-VALIDATION-1 | CLOSED | Historical |
| DINAPOLI-COP-OP-XOP-MULTITIMEFRAME-SWEEP-1 | CLOSED_NEGATIVE | Historical |
| PROJECT-RESEARCH-ROADMAP-AND-WIP-GOVERNANCE-1 | CLOSED | Governance |
| TRADING-PILOT-BASELINE-AND-AUDIT-1 | CLOSED | Operational audit |
| TRADING-PILOT-IMPORT-AND-DATA-INTEGRITY-REPAIR-1 | CLOSED | Operational repair |
| TRADING-PILOT-FROZEN-REGISTRY-RECONCILIATION-1 | CLOSED | Frozen-registry diagnostic |
| MARKET-SENTIMENT-AND-NEWS-DATASET-1 | PLANNED | Research data |
| TRADING-PILOT-CAPITAL-GROWTH-EXPERIMENT-1 | REVIEW | Historical simulation |
| TRADING-PILOT-GPU-AI-TRADING-POLICY-1 | REVIEW | GPU AI policy |
| TRADING-PILOT-ACTION-LEARNING-AUDIT-1 | REVIEW | Action and label audit |
| TRADING-PILOT-EVENT-DRIVEN-QWEN-POLICY-1 | REVIEW | Event-driven Qwen policy |
| TRADING-PILOT-POLICY-EXECUTION-AND-HEDGE-AUDIT-1 | REVIEW | Execution and hedge audit |
| TRADING-PILOT-HEDGE-EFFECT-AND-CHURN-ATTRIBUTION-1 | REVIEW | Hedge effect and churn attribution |
| TRADING-PILOT-RISK-STATE-AND-TRADE-LIFECYCLE-REPAIR-1 | REVIEW | Risk state and trade lifecycle |
| ZIGZAG-NORMALIZATION-AND-DINAPOLI-RETEST-1 | CLOSED | 0 |
| WAVE-DATASET-FREEZE-1 | CLOSED | 1 |
| REVERSAL-EVENT-DATASET-1 | CLOSED | 2 |
| REVERSAL-INDICATOR-ENGINE-1 | CLOSED | 3 |
| VOLUME-ACCUMULATION-FEATURES-1 | CLOSED | 4 |
| INVERSE-INDICATOR-PREDICTOR-ENGINE-1 | CLOSED | 5 |
| PREDICTOR-CONFLUENCE-FEATURES-1 | CLOSED | 6 |
| REVERSAL-SIGNAL-EVENT-STUDY-1 | PAUSED | 7 |
| ORIGINAL-DINAPOLI-STYLE-WHEN-RECONSTRUCTION-1 | CLOSED | 7 |
| TRADING-RESEARCH-COCKPIT-FOUNDATION-1 | CLOSED | 8 |
| MULTITF-DISPLACED-INDICATOR-AND-GEOMETRY-BANK-1 | CLOSED | 8a |
| OSCILLATOR-PREDICTOR-REFERENCE-1 | CLOSED | 8a |
| OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1 | CLOSED | 8a |
| MULTITF-INDICATOR-PARAMETER-SEARCH-1 | CLOSED | 8a |
| PROVISIONAL-FUTURES-EXECUTION-SIMULATOR-1 | CLOSED_NEGATIVE | 8b |
| PROBABILITY-TRADING-POLICY-RESEARCH-1 | REVIEW | 8b |
| TRADING-AGENT-FOUNDATION-AND-RESOURCE-ISOLATION-1 | PLANNED | 8b |
| TRADING-POLICY-MODEL-BAKEOFF-1 | PLANNED | 8b |
| QWEN-HISTORICAL-TRADING-PILOT-1 | PLANNED | 8b |
| BYBIT-FUTURES-DATA-FOUNDATION-AND-LIVE-RECORDER-1 | PLANNED | 8 (parallel) |
| HISTORICAL-FUTURES-BACKFILL-1 | PLANNED | 9 |
| FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1 | PLANNED | 10 |
| LIQUIDATION-PRESSURE-MAP-1 | PLANNED | 11 |
| REVERSAL-CONFLUENCE-STUDY-1 | PLANNED | 12 |
| REVERSAL-MODEL-V1 | PLANNED | 13 |
| FUTURES-RISK-AND-ENTRY-ENGINE-1 | PLANNED | 14 |
| FUTURES-EXECUTION-SIMULATOR-1 | PLANNED | 15 |
| OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1 | PLANNED | 16 |
| WALK-FORWARD-BACKTEST-1 | PLANNED | 17 |
| LIVE-SHADOW-TRADING-1 | PLANNED | 18 |
| REAL-EXECUTION-READINESS-1 | PLANNED | 19 |


Stage 04C protective-order implementation and its deterministic 2020 DEVELOPMENT
verification remain preserved in the active WIP. Stage 04D is active under the
same WIP. Its frozen specification is `docs/research/dynamic_management_spec_v3.json`;
execution remains limited to 2020 DEVELOPMENT with no model training or live requests.


## Accepted 04F.1D and remaining sequence (2026-12-15)

Parent `TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1` is in REVIEW;
`STOP=YES` pending user acceptance. 04C remains implemented with historical
verification PASS (96 branches). 04D and 04E accepted scopes and prior review
history remain preserved. 04F.1D remains CLOSED/PASS by explicit user acceptance.

Stage 04F Full Management generation is COMPLETE. Final Management and Combined
V3 dataset audits are PASS: 135,518 states, 2,439,324 Management outcomes, zero
missing/duplicate rows, accounting max residual 5.948019854429276e-14 USDT,
checkpoint integrity PASS, and Combined V3 status PASS. Large parquet artifacts
remain on S13; compact acceptance evidence is published in
[final dataset acceptance](docs/research/stage04f_protected_trade_plan_dataset_v3/final_dataset_acceptance_v1.md).
The accepted dataset review has been closed by explicit user acceptance.
The existing primary WIP is in REVIEW after sequential Entry and Management model
training completed. Both baseline gates failed, so policy simulation remains
locked. The S13 service is inactive and a BLOCKED marker prevents automatic
resume. Compact model evidence is published in
[training evidence](docs/research/stage04f_protected_trade_plan_dataset_v3/first_model_training_evidence_v1.json).


### Latest model experiment - 2026-12-28

The authorized second Entry/Management experiment completed against existing V3 outcomes. Corrected semantic TRAIN action-mean baselines group Entry by (direction, stop_distance_atr, take_profit_r) and Management by action; missing combinations fall back to zero. Temporal TRAIN folds used parent/state/timestamp grouping, 168h purge and 24h embargo. Entry TRAIN has low temporal-fold power (116 states, 58 timestamps, 44 parent cycles). On previously viewed DEVELOPMENT_VALIDATION, no model beat both semantic action-mean and deterministic WAIT/HOLD. The ranker tied the semantic baseline exactly; Management intervention remained 100%. MODEL_ACCEPTANCE=FAIL; policy simulation stays locked. Full metrics, confidence intervals, input and model SHA-256 evidence: [second model experiment report](docs/research/stage04f_protected_trade_plan_dataset_v3/second_model_experiment_v1/results_v1.md).
