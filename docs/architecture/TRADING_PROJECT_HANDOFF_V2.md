# Trading project handoff V2

GitHub origin/main is the implementation authority. Canonical main at source
recovery was db2c223174647a808e7a1fef2dc9830409af80f4, including the risk-state
and trade-lifecycle implementation at 21a8cdd40b57ee7bfc31d26489ae6b62e9d1c944.

S13 (sergey@100.113.185.90) is the canonical Linux development, research,
compute, model, and UI host. The canonical checkout is
/home/sergey/projects/traiding_pilot. Preserve unrelated S13 checkouts and
runtime artifacts; compare runtime source to its proper Git revision before use.
S7 (wanga@100.80.226.124) remains the read-only market-data and PostgreSQL
authority. Windows is transport/control only, not a development workspace.

The dataset-only training restriction applied to its historical WIP. Model
training may proceed only in a separately authorized and registered research
WIP. No OOS or locked 2021 RUN2 access is authorized by default. Preserve frozen
models and historical results. No real-money trading, production service
changes, deployment, or S7 mutation is authorized.

TRADING-PILOT-RISK-STATE-AND-TRADE-LIFECYCLE-REPAIR-1 remains in REVIEW; its
evidence and artifacts are preserved. MULTITF-INDICATOR-PARAMETER-SEARCH-1 is
CLOSED under closure authority f232422. See RUNTIME_HOST_MAP_V2.md,
CURRENT_RESEARCH_STATE_V2.md, and OPERATIONS_RUNBOOK_V2.md for current authority
and operating limits.
