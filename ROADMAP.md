# Research roadmap — compact canonical index

Read only for new WIP selection, dependency/status changes or roadmap questions.
Current primary scope and next-WIP gate: [WIP.md](WIP.md).
Detailed reports: [docs/wip/](docs/wip/); [template](docs/wip/WIP_TEMPLATE.md).
Full prior roadmap (verbatim snapshot, including all original results, plans,
hashes, dependency details and negative findings):
[ROADMAP_HISTORY_2026-11-13.md](ROADMAP_HISTORY_2026-11-13.md). The snapshot
is historical evidence, not a competing authority or automatic launch queue.

## Current primary WIP

The root [WIP.md](WIP.md) points to
`TRADING-PILOT-COUNTERFACTUAL-ACTION-VALUE-LEARNING-1`, STATUS=ACTIVE.
Its active compute worktree is
`/home/sergey/projects/traiding_pilot_stage04f_clean` on
`wip/stage04f-protected-trade-plan-dataset`. The current phase is Stage 04F
Management full-population generation on 2020 DEVELOPMENT only. Training has
not started; 2021/RUN2 and OOS remain locked. Use
`stage04f-management-status` for current progress.

The risk-state and trade-lifecycle repair remains REVIEW; its report and
historical results are preserved. The governance reconciliation is a separate
non-research WIP, CLOSED after independent acceptance; it does not replace
the primary research WIP.

## Status and activation rules
PLANNED = not started; ACTIVE = authorized primary work; BLOCKED = dependency
unresolved; REVIEW = implemented, awaiting acceptance; CLOSED = accepted;
CLOSED_NEGATIVE = accepted negative result; SUPERSEDED = explicitly replaced;
PAUSED = preserved historical work, continuation deferred (not ACTIVE).
Preserve negative/superseded results. Do not silently promote a status.

Before a new primary WIP: verify dependencies, explicit authorization and
prior acceptance; mark selected WIP ACTIVE and update/commit roadmap and
root WIP before execution. Execute only that scope; save evidence and RETURN;
mark REVIEW. Only after independent review/user acceptance close it and record GIT_COMMIT
in roadmap and report; determine the authorized next WIP.
Never auto-activate. Update the root WIP and index together; stop on conflict.
User approval is mandatory for visual/business/research interpretation and
real trading readiness. See [research rules](docs/research/RESEARCH_RULES.md)
for frozen methodology, artifacts and Git governance.

## Dependency and sequencing guide
- Historical geometry -> ZigZag normalization -> wave freeze -> reversal
  events -> indicator engine -> volume/accumulation -> inverse predictors ->
  predictor confluence -> reversal signal study -> cockpit. Exact dependencies
  and original goals are preserved in the [snapshot](ROADMAP_HISTORY_2026-11-13.md).
- Multitf feature bank -> oscillator reference -> oscillator event study;
  parameter search depends on the event study, feature bank, reversal events
  and reversal signal study (historical PAUSED status preserved).
  Parameter search -> composite search -> causal training dataset ->
  probability bakeoff -> independent OOS exam -> provisional execution
  simulator -> probability policy research. These are historical progression,
  not restart instructions. Composite/dataset/bakeoff/OOS are CLOSED;
  provisional execution CLOSED_NEGATIVE; probability policy REVIEW.
- Later historical simulation/GPU branch: capital growth -> GPU AI policy ->
  action-learning audit -> event-driven Qwen -> execution/hedge audit ->
  hedge-effect/churn attribution -> risk-state/lifecycle repair.
  All remain REVIEW; ordering describes history, not automatic acceptance.
- Planned agent foundation/resource isolation -> trading policy bakeoff ->
  Qwen historical pilot. Confirm dependencies and exact scope before activation;
  these planned labels are not the already completed GPU/Qwen experiments.
- Bybit futures data foundation/live recorder (PLANNED) is the sole standing
  parallel research exception: may start early with explicitly documented
  activation; must not replace/block primary research unless collector
  reliability requires intervention. No automatic activation.
- Bybit recorder -> HISTORICAL-FUTURES-BACKFILL-1 ->
  FUTURES-VOLUME-OI-ORDERFLOW-FEATURES-1 -> LIQUIDATION-PRESSURE-MAP-1 ->
  REVERSAL-CONFLUENCE-STUDY-1 (also prior validated features) -> REVERSAL-MODEL-V1
  -> FUTURES-RISK-AND-ENTRY-ENGINE-1 -> FUTURES-EXECUTION-SIMULATOR-1 ->
  OLD-VS-NEW-STRATEGY-RECONSTRUCTION-1 -> WALK-FORWARD-BACKTEST-1 ->
  LIVE-SHADOW-TRADING-1 -> REAL-EXECUTION-READINESS-1.
  Real-money activation always requires separate explicit user decision.
- MARKET-SENTIMENT-AND-NEWS-DATASET-1 is proposed/PLANNED; separate crash-risk
  training requires approval after data review. FUTURES-PREDICTIVE-FEATURE-MODEL-V2-1
  is only a proposal from probability policy research, not an activated WIP.
- Frozen-registry test alignment was proposed and the diagnostic report
  records accepted V2 suite alignment (44 passed); no new primary WIP inferred.

Historical conflicts resolved for navigation only: old immediate sequence
listed already finished stages; old dependency-chain aliases
HISTORICAL-BYBIT-FUTURES-BACKFILL-1, FUTURES-OI-FUNDING-ORDERFLOW-FEATURES-1 and
FUTURES-EXECUTION-SIMULATOR-V1 differ from the detailed planned headings above.
The detailed/indexed IDs are used for navigation; confirm old aliases and exact
scope before any activation. No historical acceptance
or frozen result changed. Individual reports control their detailed evidence.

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
| DISPLACED-CONFLUENCE-AND-VOLATILITY-GATE-STUDY-1 | SUPERSEDED | 7 |
| MULTITF-COMPOSITE-SIGNAL-SEARCH-1 | CLOSED | 8a |
| PROBABILITY-MODEL-TRAINING-DATASET-1 | CLOSED | Dataset |
| PROBABILITY-MODEL-BAKEOFF-1 | CLOSED | Model bakeoff |
| INDEPENDENT-OOS-MODEL-EVALUATION-1 | CLOSED | Independent exam |
| AGENT-CONTEXT-OPTIMIZATION-1 | REVIEW | Non-research documentation (authorized 2026-12-23) |

