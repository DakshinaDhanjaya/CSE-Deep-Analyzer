# Backend Deep Research & Audit (`docs/backend-audit/`)

> **Scope:** Strictly read-only documentation pass covering `server/` (100+ Python modules across `db/`, `extraction/`, `routes/`, `services/`) and `scripts/push_to_cloud.py`. Zero application code, tests, or SQLite files were modified by this documentation pass.

## Architecture & Data-Flow Map

```mermaid
flowchart LR
  CSE["CSE API (cse_client.py)"] --> DB[("SQLite WAL (connection.py)")]
  PDF["PDFs (downloader.py)"] --> T1["Tier 1-2 Extraction (pipeline.py / validate.py)"]
  PDF --> T3["Tier 3 AI (tier3_ai.py / key_pool.py)"]
  T1 --> DB
  T3 --> VER["5-Gate Verifier (tier3_verifier.py)"]
  VER --> DB
  DB --> RAT["Ratios & TTM (ratios.py)"]
  DB --> REC["Recompute (recompute.py)"]
  RAT --> SCO["Scoring (scoring.py / calibration.py)"]
  MAC["Macro Regime (macro_regime.py)"] --> SCO
  TR["Trader Radar (trader_radar.py)"] --> SCO
  SCO --> REC
  REC --> DB
  DB --> AUD["Data Audit (data_audit.py)"]
  DB --> SYNC["Cloud Sync (cloud_sync.py)"]
  SYNC --> SB["Supabase (cloud-web)"]
  DB --> API["FastAPI Routes (app.py / routes/*)"]
```

## Module Index

| # | Document | Primary Source Files | Core Responsibility |
| --- | --- | --- | --- |
| 01 | [01_scoring_engine.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/01_scoring_engine.md) | `scoring.py`, `math_utils.py`, `calibration.py` | 5-pillar scoring, sector models, rating cutoffs & institutional gates |
| 02 | [02_ratios_and_valuation.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/02_ratios_and_valuation.md) | `ratios.py`, `pipelines.py` | TTM selection, leak exclusion, share count fallbacks, ratio formulas |
| 03 | [03_trader_radar_stage_and_playbooks.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/03_trader_radar_stage_and_playbooks.md) | `trader_radar.py`, `tech_confluence.py` | Weinstein stages, RS vs ASPI, 10D smart money, playbooks, 2.24% fee Net R:R |
| 04 | [04_macro_and_risk_regime.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/04_macro_and_risk_regime.md) | `macro_regime.py`, `macro_sources.py` | 6-factor SL macro beta matrix, regime snapshots, headwind caps |
| 05 | [05_pdf_extraction_and_validation.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/05_pdf_extraction_and_validation.md) | `pipeline.py`, `validate.py`, `units.py`, `term_library.py` | 3-tier PDF extraction, SLFRS identities, noise filtering |
| 06 | [06_tier3_ai_and_key_pool.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/06_tier3_ai_and_key_pool.md) | `tier3_ai.py`, `tier3_verifier.py`, `key_pool.py`, `qualitative_scanner.py` | Multi-provider LLM extraction, 429 rotation, 5-gate verification |
| 07 | [07_cloud_sync_and_export.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/07_cloud_sync_and_export.md) | `cloud_sync.py`, `scripts/push_to_cloud.py` | Allowlisted incremental sync, tracking-col stripping, daily extract cache |
| 08 | [08_cse_client_and_downloader.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/08_cse_client_and_downloader.md) | `cse_client.py`, `downloader.py`, `job_runtime.py` | Shared async client, `Retry-After`, bounded cache, cooperative Pause/Stop |
| 09 | [09_database_and_recompute.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/09_database_and_recompute.md) | `connection.py`, `recompute.py`, `data_audit.py` | SQLite WAL & write lock, dual-class sibling resolution, quality audit |
| 10 | [10_api_routes_and_middleware.md](file:///c:/Users/Daca/Desktop/project/cse-stock-analysis-main/docs/backend-audit/10_api_routes_and_middleware.md) | `app.py`, `routes/*.py` | FastAPI lifespan, exception handlers, 21 mounted routers, SPA fallback |

## Severity Summary & Top Audit Priorities

| Priority | Status | Severity | Location | Summary |
| --- | --- | --- | --- | --- |
| 1 | Resolved (Phase 1) | `CRITICAL` | `tier3_ai.py:140-198` | Invalid LLM `unit_multiplier` / `period_months` now emit `validation_warnings` instead of silently coercing. |
| 2 | Resolved (Phase 1) | `CRITICAL` | `scoring.py:142-148` | `_derive_total_debt()` no longer falls back to `total_liabilities`. |
| 3 | Resolved (Phase 1) | `HIGH` | `cse_client.py:130-200` | `_to_iso_date()` returns `None` on bad dates; `parse_chart_bars()` guards falsy zeroes & floats. |
| 4 | Resolved (Phase 1) | `HIGH` | `trader_radar.py:6-105` | `math.isfinite()` enforced; mismatched-date ASPI fallback removed. |
| 5 | Open | `MEDIUM` | `ratios.py:103-105` | Add quarter-contiguity check (≤13 months) before computing TTM sums. |
| 6 | Open | `MEDIUM` | `tier3_ai.py:199` | Ensure `verify_and_persist_tier3()` strictly routes non-empty `validation_warnings` to `needs_review`. |
| 7 | Open | `MEDIUM` | `macro_sources.py` / `tier3_ai.py` | Narrow remaining broad `except Exception:` blocks to specific HTTP/parse errors with structured logging. |
| 8 | Open | `MEDIUM` | `connection.py:28, 99-118` | Consider chunked recompute commits and `BEGIN IMMEDIATE` to shrink `_write_lock` contention windows. |
| 9 | Open | `LOW` | `app.py:94-97` | Add `is_relative_to(dist_dir.resolve())` check to static SPA fallback. |
| 10 | Open | `LOW` | `math_utils.py:25` | Pass `Decimal(str(value))` in `to_fixed()` to avoid IEEE-754 binary rounding artifacts. |

## Test Suite Mapping
All 30 backend test files live under `tests/test_*.py` (`267/267` passing as of the latest hardening verification).
