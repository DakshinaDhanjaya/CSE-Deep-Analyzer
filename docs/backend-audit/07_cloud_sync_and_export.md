# 07 — Cloud Sync & Supabase Export Pipeline

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/services/cloud_sync.py` (640 lines) — Incremental sync engine (`mark_sync_pending`, `validate_tables`, `strip_tracking_cols`, preview/push orchestration).
  - `scripts/push_to_cloud.py` — Shared allowlists (`FULL_SYNC_ORDER`, `FORBIDDEN_TABLES`, `TABLE_BATCH_SIZES`) and row extractors/transformers.
  - `server/routes/sync.py` — HTTP endpoints (`/api/sync/status`, `/api/sync/preview`, `/api/sync/push`).
- **Security Boundary:** Reads `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` strictly server-side from environment / `.env`; never exposed to React frontends.

## 2. Techniques & Algorithms
- **11 Tracked Tables (`cloud_sync.py:23-35`):** `companies`, `reports`, `computed_ratios`, `merged_fundamentals`, `scores`, `sector_benchmarks`, `macro_official_indicators`, `macro_regime_snapshots`, `calibration`, `announcements`, `report_qualitative_scans`.
- **Optional Derived/Price Modules:** `prices_daily`, `price_monthly`, `optimizer_inputs`, `technical_signals_latest`.
- **Strict Allowlist Validation (`cloud_sync.py:124-137`):** Blocks any table in `ptc.FORBIDDEN_TABLES` or outside `SYNCABLE_TABLE_SET`.
- **Tracking Column Hygiene (`cloud_sync.py:140-147`):** Strips `sync_status`, `last_synced_at`, and `updated_at` from every outbound payload (preserving `companies.last_synced_at` only for schema parity).
- **Schema PRAGMA Cache (`cloud_sync.py:92-119`, added Phase 3):** Caches `_table_cols(db, table_name)` keyed by `(db_path, table_name)` with explicit `invalidate_table_cols_cache()`.
- **Shared Daily Extract Cache (`cloud_sync.py:157-196`, added Phase 3):** Extracts `prices_daily` at most once per preview/push run and shares it across `prices_daily`, `price_monthly`, and `optimizer_inputs`.

## 3. Mathematical Equations & Formulas
- **Batch Chunking:** Splits outbound rows into chunks of `ptc.TABLE_BATCH_SIZES.get(sb_table, 200)`:
  $$N_{\text{batches}} = \left\lceil \frac{N_{\text{rows}}}{\text{batch\_size}} \right\rceil$$

## 4. Step-by-Step Execution Trace
1. Validate requested tables against `FORBIDDEN_TABLES` and `SYNCABLE_TABLE_SET`.
2. Check `_get_supabase_creds()`; abort cleanly if unconfigured.
3. For each selected table, run `_select_rows_for_sync(..., daily_cache=daily_cache)` applying `scope` (`all_pending`), `tickers`, and `verified_only`.
4. Strip local tracking columns (`strip_tracking_cols`).
5. POST batches via `httpx.Client` to Supabase PostgREST (`upsert` or `skip`).
6. On success, update local tracking rows to `sync_status = 'synced'` and `last_synced_at = now`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[RESOLVED — Phase 3] `MEDIUM` (`cloud_sync.py:87-107`):** Uncached `PRAGMA table_info` ran on every write in `mark_sync_pending()`. Now cached per `(db_path, table_name)`.
- **[RESOLVED — Phase 3] `MEDIUM` (`cloud_sync.py:145-167`):** `prices_daily` was extracted redundantly for `price_monthly` and `optimizer_inputs`. Now shared via `daily_cache`.
- **[CONFIRMED] `LOW` (`cloud_sync.py:452`):** If a migration adds columns dynamically during runtime without calling `invalidate_table_cols_cache()`, the cached column set could go stale `[IMPLICIT / AUDIT FLAG]`.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_cloud_sync.py`, `tests/test_push_to_cloud.py`.
- **Edge-case gaps:** Cache invalidation test after `ALTER TABLE`; verifying `daily_cache` calls `extract_prices_daily` exactly once when syncing all 3 price modules together.
