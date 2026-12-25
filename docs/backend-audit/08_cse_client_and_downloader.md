# 08 — CSE HTTP Client, Downloader & Job Runtime

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/services/cse_client.py` (689 lines) — Rate-limited async CSE API client, caching, and chart bar parser.
  - `server/services/downloader.py` — Streaming PDF downloader with atomic `.part` writes.
  - `server/services/job_runtime.py` — Cooperative `JobControl` state machine (`idle`, `running`, `pausing`, `paused`, `stopping`, `stopped`, `completed`, `failed`).
  - `server/services/announcements_sync.py` — Bulk announcement fetcher.
- **Database Tables:** `prices`, `companies`, `announcements`, `download_jobs`, `download_items`, `downloaded_files`.

## 2. Techniques & Algorithms
- **Shared AsyncClient Pool (`cse_client.py:15-28`, Phase 2):** Module-level `httpx.AsyncClient(timeout=20.0, follow_redirects=True)` reused across requests and closed cleanly inside FastAPI lifespan (`app.py:34-35`), with `getattr(..., 'is_closed', False)` guarding test mocks.
- **Global Rate Throttle (`cse_client.py:57-64`):** `asyncio.Lock` enforcing `MIN_REQUEST_INTERVAL_SEC = 1.5` between outbound CSE calls.
- **Bounded TTL Cache (`cse_client.py:20-55`, Phase 2):** `MAX_CACHE_ENTRIES = 512`; prunes expired keys first and evicts soonest-expiring entries when full.
- **Selective Retry with `Retry-After` (`cse_client.py:101-125`, Phase 2):** Retries only `{429, 500, 502, 503, 504}` plus `(httpx.TransportError, httpx.TimeoutException, json.JSONDecodeError)`; fails fast on non-retriable `4xx`.
- **Safe Bar Parsing (`cse_client.py:130-200`, Phase 1):** `_to_iso_date()` returns `None` + warning on invalid dates instead of defaulting to today; `parse_chart_bars()` uses explicit `is not None` lookups and per-field `_safe_float()`.

## 3. Mathematical Equations & Formulas
- **Exponential Backoff Delay (`cse_client.py:107-113`):**
  $$d_k = \begin{cases} \max\!\left(2^k \cdot 0.7,\; \min(15.0,\; \text{RetryAfter})\right) & \text{if Retry-After header present} \\ 2^k \cdot 0.7 & \text{otherwise} \end{cases}, \qquad k \in \{0, 1\}$$
- **Cache TTLs (`cse_client.py:17-18`):** `SHORT_TTL_SEC = 60.0`s, `LONG_TTL_SEC = 43200.0`s (12 hours).

## 4. Step-by-Step Execution Trace
1. Check `ensure_online_mode()` (raises `OfflineModeError` if `offline_mode` is enabled).
2. Return hit from `_memory_cache` if valid and unexpired.
3. Acquire `_rate_lock`, wait remaining interval to maintain ≥1.5s spacing.
4. Execute GET/POST on `_get_shared_client()`.
5. Retry retriable errors/timeouts up to 3 attempts honoring `Retry-After`; fail fast on `400/401/403/404`.
6. Parse JSON and store in bounded `_memory_cache`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[RESOLVED — Phase 1/2] `HIGH` (`cse_client.py`):** Fixed silent today-date fallback, falsy-zero `or` chains, unguarded OHLCV `float()` casts, unbounded `_memory_cache`, per-request `AsyncClient`, and blind 4xx retries.
- **[CONFIRMED] `LOW` (`cse_client.py:66-70`):** `_memory_cache` is process-local (not shared if running multiple Uvicorn workers). Acceptable for single-process local desktop runtime.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_downloader.py`, `tests/test_job_runtime.py`, `tests/test_pdf_library_paths.py`, `tests/test_stop_cancellation.py`.
- **Edge-case gaps:** Explicit unit test verifying `Retry-After: 20` is capped at `15.0`s and `HTTP 404` fails on attempt 1 without sleeping.
