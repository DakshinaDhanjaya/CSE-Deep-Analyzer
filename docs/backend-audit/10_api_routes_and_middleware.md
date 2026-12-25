# 10 — FastAPI Routes, Lifespan & Middleware

## 1. Overview & Responsibility
- **Primary Source File:** `server/app.py` (102 lines) — App factory (`create_app(serve_static: bool = False)`), lifespan manager, exception handlers, static SPA fallback, and router mounting.
- **Route Modules (19 files under `server/routes/`):**
  `audit.py`, `backtest.py`, `downloader.py`, `extraction_tier3.py`, `financials.py`, `ingestion.py`, `label_review.py`, `macro_regime.py`, `pipelines.py`, `portfolio.py`, `portfolio_optimizer.py`, `proxy.py`, `qualitative.py`, `screener.py`, `settings.py`, `signals.py`, `sync.py`, `system.py`, `__init__.py`.

## 2. Techniques & Algorithms
- **Lifespan Startup & Shutdown (`app.py:25-36`):**
  - Startup: `get_db()`, `repair_orphan_symbols()`, `reset_stale_running_jobs()`, `reset_stale_download_jobs()`.
  - Shutdown: `stop_all_jobs(timeout_sec=5.0)`, `await close_shared_client()` (added Phase 2), `close_db()`.
- **Unified Error Translation (`app.py:42-58`):**
  - `RequestValidationError` → HTTP `400` (`{'error': 'Validation failed', 'details': exc.errors()}`).
  - Pydantic `ValidationError` → HTTP `400`.
  - `ValueError` → HTTP `400` (`{'error': str(exc)}`).
- **Router Mounting (`app.py:64-84`):** Mounts 21 router instances including dual aliases (`signals.announcements_router`, `extraction_tier3.ai_keys_router`, `extraction_tier3.keys_router`).
- **Static SPA Fallback (`app.py:86-99`):** Optional static serving from `./dist` when `serve_static=True` or `CSE_SERVE_STATIC=1`.

## 3. Mathematical Equations & Formulas
- **No domain math equations** — HTTP routing, validation, and lifecycle layer.

## 4. Step-by-Step Execution Trace
1. `create_app()` initializes FastAPI with `_lifespan`.
2. Registers 3 exception handlers returning consistent JSON `{'error': ...}` shapes.
3. Registers `/api/health` returning `{'status': 'ok'}`.
4. Mounts all 21 routers.
5. Optionally mounts `/assets` and catch-all SPA fallback.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[CONFIRMED] `LOW` (`app.py:94-97`):** `candidate = dist_dir / full_path` checks `is_file()` without verifying `candidate.resolve().is_relative_to(dist_dir.resolve())` `[IMPLICIT / AUDIT FLAG]`. Low risk on localhost but should be path-traversal guarded before any public exposure.
- **[CONFIRMED] `LOW` (`app.py:42-58`):** No global unhandled `Exception` handler returning a structured 500 JSON payload (FastAPI default plain-text 500 is emitted on unexpected crashes).

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_api_routes.py`, `tests/test_job_runtime.py`.
- **Edge-case gaps:** SPA fallback path-traversal test (`/%2e%2e/server/app.py`); verifying `/api/health` succeeds with empty/fresh DB.
