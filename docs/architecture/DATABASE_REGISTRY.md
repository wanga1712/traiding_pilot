# Database and storage registry — project scope

Recorded 2026-12-23 from Git; not a live inventory of either host.

| Store | Host | Identity/location | Purpose / authority |
|---|---|---|---|
| PostgreSQL | S7 | traiding_pilot, 17/main, port 5432 (historical audit) | Expert annotations; canonical project DB |
| SQLite | S7 | /srv/traiding_pilot/manifests/market.sqlite3 | Market partition manifest, table market_partitions |
| Parquet | S7 | /srv/traiding_pilot/market/binance/spot/ETHUSDT/1m | Canonical monthly OHLCV under year directories |
| Parquet/cache | S13 | /var/tmp/traiding_pilot_market_cache | Disposable copied/resampled data, not authority |
| JSON trading runs | S13 | workspace/phase3_staging/artifacts/TRADING-RESEARCH-COCKPIT-FOUNDATION-1/trading_runs_store | UI file repository; manifest.json and per-run JSON |
| CSV/Parquet/JSON/model artifacts | S13 | /var/tmp/traiding_pilot_ui_workspace/ (versioned WIP paths) | Research data, preserved artifacts; not a PostgreSQL trading-run store |

PostgreSQL schema `research` contains declared tables
`expert_annotations` and `expert_annotation_points`. Code uses
S7PostgresAnnotationStore with SSH and sudo -n -u postgres psql. Historical
administrative query confirmed database/user traiding_pilot/postgres;
live application role, actual table state and privileges are not independently
verified. Do not infer a dedicated login/credential or grant access.

The historical preflight recorded 108 SQLite manifest partitions, 4,701,438
rows, 2017-08-17 through 2026-07-31. This is not current coverage, and the
locked OOS boundary remains in force. Never query locked rows simply to inventory.

Evidence:
- [annotation schema](../../phase3_staging/crypto_trading_bot/research_v2/annotations/schema.sql)
  and [persistence](../../phase3_staging/crypto_trading_bot/research_v2/annotations/persistence.py).
- [market access](../../phase3_staging/crypto_trading_bot/research_v2/market_data/research_access.py),
  [canonical preflight](../../artifacts/OSCILLATOR-PREDICTOR-HISTORICAL-EVENT-STUDY-1/s13_canonical_preflight_v1.json).
- [file repository](../../phase3_staging/crypto_trading_bot/research_v2/trading_runs/repository.py),
  [cockpit mode script](../../phase3_staging/_cockpit_runtime_modes.sh).
- [historical host audit](RUNTIME_HOST_MAP_V1.md).

UNKNOWN: all other databases on S7/S13 (including other projects), DB sizes,
owners, dedicated roles, access grants, active connection limits, backups,
retention, replication, disk capacity, service ownership and actual current
schema. No PostgreSQL server on S13 is established. No current Bybit live
storage is established; proposed PostgreSQL metadata/health and Parquet/ZSTD
HF storage are PLANNED only.

Read-only inventory: cluster status, database names/owners/sizes, schema/table
names and service-to-database mapping where permitted; SQLite file metadata
and read-only schema inspection; backup/timer metadata. Never dump DB contents,
read locked OOS, migrate, delete, alter roles or expose secret connection URIs.
