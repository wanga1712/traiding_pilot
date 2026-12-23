# Research methodology and artifact governance

Read for research/model/data/simulator tasks; not for routine UI or code
maintenance unless the work touches frozen results. Derived from the prior
roadmap; its original text is retained in the historical roadmap snapshot.

## Project principle
STRUCTURE / WAVE ENGINE -> WHERE -> WAIT -> WHEN -> ONE ENTRY -> EXECUTION/RISK.
The one-entry principle is the intended strategy architecture, not a change to
previously frozen experimental averaging/hedge rules.
WHERE is not WHEN. A calculated price area is not an entry signal.
Separate structural reach, causal entry timing and realistic net execution
(including fees, funding, slippage, leverage and liquidation).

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

Never open locked OOS without explicit scoped authorization, never retune a
frozen methodology after seeing outcomes. DEVELOPMENT is not profitability
evidence. Historical negative outcomes remain visible. No real-money activation
without a separate explicit user decision.
