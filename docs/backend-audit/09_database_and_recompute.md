# 09 — Database Layer, Recompute & Data Quality Audit

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/db/connection.py` (120 lines) — Thread-local SQLite connections, WAL mode, migrations, and serialized `transaction()` context manager.
  - `server/services/recompute.py` (682 lines) — Universe recomputation, dual-class sibling report resolution, combined market cap, and score finalization.
  - `server/services/data_audit.py` — Read-only DB accuracy audit (`/api/audit/data-quality`).
- **Environment Overrides:** `CSE_DATA_DIR` (defaults to `./data`), `CSE_DB_PATH` (defaults to `./data/cse-analyst.db`).

## 2. Techniques & Algorithms
- **SQLite PRAGMAs (`connection.py:32-38`):**
  - `PRAGMA busy_timeout = 30000;`
  - `PRAGMA journal_mode = WAL;` (initialized once per resolved DB path under `_init_lock`)
  - `PRAGMA foreign_keys = ON;`
  - `PRAGMA synchronous = NORMAL;`
- **Connection Isolation (`connection.py:44`):** `check_same_thread=False`, `isolation_level=None` (autocommit mode, explicit `BEGIN`/`COMMIT`/`ROLLBACK` in `transaction()`), `timeout=30.0`.
- **Write Lock + Busy Retry (`connection.py:97-120`):** Module-level `RLock` (`_write_lock`) wraps `BEGIN` with up to 5 attempts and linear backoff `0.05 * (attempt + 1)` seconds.
- **Dual-Class Sibling Resolution (`recompute.py:55-128`):**
  - `.X0000` non-voting shares inherit reports from `.N0000` voting siblings when voting sibling has usable reports (preventing missing financials on dual-class equities).
  - Combined company market cap sums `px * shares` across `.N0000` + `.X0000` when both classes have data, falling back to `combined_shares * primary_px`.

## 3. Mathematical Equations & Formulas
- **Dual-Class Combined Market Cap (`recompute.py:100-127`):**
  $$\text{MCap}_{\text{company}} = \sum_{c \in \{\text{N0000}, \text{X0000}\}} P_c \cdot S_c$$
- **Transaction Retry Delay (`connection.py:107-109`):**
  $$t_k = 0.05 \cdot (k + 1) \text{ s}, \qquad k \in \{0, 1, 2, 3\}$$

## 4. Step-by-Step Execution Trace
1. `get_db()` returns thread-local connection (creating and migrating on first call per resolved path).
2. `recompute_all_scores()` resolves effective reports per symbol (handling `.X0000` siblings), computes combined market cap, runs `compute_stock_score()`, finalizes macro/trader/playbooks, and persists scores.
3. `data_audit.py` inspects all `reports` (including `manual` rows) read-only for `CRITICAL` (`bs_imbalance`, `unit_scale_jump`, `tiny_assets_note_number`, `mixed_scale_detected`) and `HIGH` (`q4_annual_leak`, `gp_gt_revenue`, `comparative_annual_leak`, `negative_revenue`) issues.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[CONFIRMED] `MEDIUM` (`connection.py:28, 99`):** Global `_write_lock` serializes all `transaction()` calls across threads. Keeping large batch writes chunked (25–50 symbols per commit) prevents stalling unrelated API writes `[IMPLICIT / AUDIT FLAG]`.
- **[CONFIRMED] `LOW` (`connection.py:101-118`):** Uses `BEGIN` rather than `BEGIN IMMEDIATE`; under multi-process contention, `BEGIN IMMEDIATE` acquires the write reservation upfront and avoids mid-transaction `SQLITE_BUSY` upgrades.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_repositories.py`, `tests/test_data_audit.py`, `tests/test_pipeline_sync_and_guards.py`, `tests/test_pipelines.py`.
- **Edge-case gaps:** Concurrent reader/writer stress test verifying write lock hold time < 50ms during recompute; dual-class company where `.X0000` lacks `quantity_issued`.
