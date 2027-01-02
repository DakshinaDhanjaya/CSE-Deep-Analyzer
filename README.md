# CSE Deep Analyzer

**CSE Deep Analyzer** is a full-stack quantitative, fundamental, and market-intelligence workstation for **Colombo Stock Exchange (CSE)** equities. It runs locally as the authoritative **Single Source of Truth** (Python FastAPI + SQLite + React/Vite desktop UI) and optionally syncs one-way to **Supabase** (PostgreSQL + RLS + Google OAuth) to power a mobile-first read-only **`cloud-web`** React PWA.

**Live read-only cloud/PWA viewer:** [https://cse-deep-analyzer.vercel.app](https://cse-deep-analyzer.vercel.app)

The cloud deployment is a read-only Supabase/PostgreSQL viewer protected by Google OAuth and allowlist/RLS access. It does not replace the local FastAPI/SQLite workstation, which owns ingestion, extraction and analytics.

> **Authoritative Doc Policy:** This `README.md` is the single consolidated engineering handbook for the repository. Every path, route, table, command, threshold, and env var name below reflects the live codebase.

---

## Table of Contents

1. [Overview & Design Principles](#1-overview--design-principles)
2. [High-Level Architecture](#2-high-level-architecture)
3. [Repository Structure](#3-repository-structure)
4. [How Each Core Feature Works (End-to-End)](#4-how-each-core-feature-works-end-to-end)
   - [4.1 Company Universe, Market Data & Dual-Class Shares](#41-company-universe-market-data--dual-class-shares)
   - [4.2 Report Downloader & Process Isolation](#42-report-downloader--process-isolation)
   - [4.3 PDF Extraction, Validation & FYE Protection](#43-pdf-extraction-validation--fye-protection)
   - [4.4 Data Coverage & Cross-Table Reconciliation](#44-data-coverage--cross-table-reconciliation)
   - [4.5 Scoring, Valuation, Technicals, Playbooks & Action Radar](#45-scoring-valuation-technical-signals-playbooks--action-radar)
   - [4.6 Sri Lanka Macro Regime Engine](#46-sri-lanka-macro-regime-engine)
   - [4.7 LLM / Gemini Key Pool & Fallbacks](#47-llm--gemini-key-pool--fallbacks)
   - [4.8 Cloud Sync, Supabase & Access Control](#48-cloud-sync-supabase--access-control)
   - [4.9 `cloud-web` Frontend, PWA & Service Worker](#49-cloud-web-frontend-pwa--service-worker)
5. [SQLite Database & Key Tables](#5-sqlite-database--key-tables)
6. [Backend API Route Summary](#6-backend-api-route-summary)
7. [Local Setup, Environment Variables & Commands](#7-local-setup-environment-variables--commands)
8. [CI/CD & Production Operations Runbook](#8-cicd--production-operations-runbook)
9. [Known External Limitations & Non-Blocking Backlog](#9-known-external-limitations--non-blocking-backlog)

---

## 1. Overview & Design Principles

| Mode | Purpose | Backend | Auth |
| :--- | :--- | :--- | :--- |
| **Local Workstation (`src/` + `server/`)** | Authoritative data ingestion, PDF extraction, AI recovery, scoring, valuation, backtesting, portfolio optimization, and cloud sync control | FastAPI + SQLite (WAL) | Local-only (`127.0.0.1`) |
| **Cloud Viewer (`cloud-web/`)** | Private, mobile-first read-only PWA for viewing verified scores, financials, charts, macro regime, compare views, and user-owned watchlists/portfolios | None (direct Supabase PostgREST + Auth + RLS) | Google OAuth + Gmail Allowlist (`public.allowed_emails`) |

**Core engineering invariants:**
- **Zero-Hallucination & Strict Verification:** Reports require passing accounting/validation gates to reach `auto_verified`; failing or incomplete filings stay `needs_review` and never silently contaminate `scores`.
- **Single Source of Truth:** All scoring, valuation, macro calibration, and technical signals compute locally in Python and persist in SQLite before syncing one-way to Supabase.
- **Non-Blocking Web Server:** Heavy CPU-bound PDF parsing runs in a low-priority `ProcessPoolExecutor` (`spawn` context) so FastAPI's event loop and GIL remain responsive during downloads and batch recovery.
- **Strict Secret Separation:** `SUPABASE_SERVICE_ROLE_KEY` and LLM API keys stay strictly backend-only; `cloud-web/` uses only public `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`.

### Recruiter-focused engineering highlights

- **Verified 5-dimension equity analysis:** the composite score combines valuation, quality, growth and momentum pillars; liquidity and risk are calculated as a separate risk modifier, with missing-metric coverage and confidence handling.
- **Evidence-gated PDF extraction:** deterministic PyMuPDF and `pdfplumber` extraction is followed by optional Tier-3 LLM recovery only for gaps. Accounting, unit and evidence checks determine whether a report becomes `auto_verified` or remains `needs_review`.
- **Macro regime and testable analytics:** the Sri Lanka macro engine uses official-source feeds and walk-forward sector calibration; backtesting uses configurable strategies and transaction-cost settings.
- **Fee-adjusted portfolio analytics:** the optimizer supports Monte Carlo-style simulated portfolio outcomes and applies the configured one-way fee for net performance analysis.
- **One-way cloud synchronization:** local SQLite remains authoritative. Sync scripts export approved data to Supabase/PostgreSQL for the read-only PWA, with Google OAuth, allowlist checks and row-level security.

---

## 2. High-Level Architecture

```mermaid
flowchart LR
  subgraph Upstream["Upstream Sources"]
    CSE["CSE APIs & CDN PDFs"]
    MACRO["Official Macro Feeds"]
    LLM["Gemini / Groq / OpenRouter"]
  end

  subgraph Local["Local Workstation (Single Source of Truth)"]
    DL["Downloader & Scrapers\nserver/services/downloader.py\nserver/services/cse_client.py"]
    WP["Low-Priority ProcessPool\nserver/services/worker_pool.py\n(PyMuPDF / pdfplumber)"]
    VAL["Extraction & Gates\nserver/extraction/*"]
    DB[("SQLite (WAL, v22)\ndata/cse-analyst.db")]
    ENG["Analytics Engine\nrecompute.py · trader_radar.py\nmacro_regime.py · backtest.py"]
    API["FastAPI Backend\nserver/app.py"]
    UI["Local React/Vite UI\nsrc/"]
  end

  subgraph Cloud["Cloud Viewer (Read-Only PWA)"]
    SYNC["Cloud Sync\nserver/services/cloud_sync.py\nscripts/push_to_cloud.py"]
    SB[("Supabase Postgres\nRLS + Allowlist RPCs")]
    WEB["cloud-web React PWA\n(Vercel / Cloudflare Pages)"]
  end

  CSE --> DL --> WP --> VAL --> DB
  MACRO --> ENG
  LLM -. "Tier-3 fallback" .-> VAL
  DB <--> ENG
  DB <--> API <--> UI
  DB --> SYNC --> SB --> WEB
```

### Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python (`3.12` in CI), FastAPI, Pydantic v2, Uvicorn, HTTPX |
| **PDF & Extraction** | PyMuPDF (`pymupdf`), `pdfplumber`, `ProcessPoolExecutor` (`spawn`), Tier-3 LLM fallback |
| **Local Database** | SQLite 3 (`WAL` mode, schema `user_version = 22`, `36` tables) |
| **Local Frontend (`src/`)** | React 19, TypeScript 5.8, Vite 6, Tailwind CSS v4, Recharts, Lucide React |
| **Cloud Frontend (`cloud-web/`)** | React 19, TypeScript 5.8, Vite 6, React Router 7, Tailwind CSS v4, Recharts, `@supabase/supabase-js` |
| **Cloud Data & Auth** | Supabase PostgreSQL, Row-Level Security (RLS), Google OAuth, owner-only RPCs, Realtime revocation |
| **CI & Hosting** | GitHub Actions (`.github/workflows/ci.yml`), Vercel (`cloud-web/vercel.json`) / Cloudflare Pages |

---

## 3. Repository Structure

```text
cse-stock-analysis-main/
├── .github/workflows/ci.yml       # CI pipeline (backend pytest on Python 3.12, root & cloud-web builds)
├── index.html                     # Root desktop SPA HTML (cache-busted ?v=2 favicon/logo links)
├── desktop.py                     # Windows desktop launcher & shortcut helper
├── run.bat                        # Local startup batch script
├── package.json / vite.config.ts  # Root main frontend build config
├── requirements.txt               # Python backend dependencies
├── public/                        # Canonical bar-chart brand assets (logo.svg, app-icon.png, favicon.ico)
├── src/                           # Local main workstation UI (11 views, DataSyncHubModal, etc.)
│   ├── App.tsx                    # App shell, navigation bar, top-bar logo & global modals
│   ├── components/                # Pages & shared UI (Recommendations, Explorer, Downloader, Coverage, etc.)
│   ├── data/methodologyRulebook.ts # EN/SI methodology & checklist definitions
│   ├── styles/theme.css           # Unified surface, radius, and button tokens
│   └── types.ts                   # Shared TypeScript API contracts
├── server/                        # FastAPI backend & analytics core
│   ├── app.py                     # App factory, lifespan hooks, router mounts, SPA static serving
│   ├── models.py                  # Pydantic domain & API models (CompanyRecord, PriceBar, ReportRecord, etc.)
│   ├── db/                        # SQLite repositories (connection, migrations, companies, reports, prices, downloader)
│   ├── extraction/                # PDF extraction, validation gates, locate.py, key_pool.py, tier3_ai.py
│   ├── routes/                    # 20 FastAPI router modules (see Section 6)
│   └── services/                  # Business logic (recompute, trader_radar, macro_regime, cloud_sync, downloader, etc.)
├── scripts/                       # Operational CLI scripts (see Section 8)
│   ├── dev.py                     # Local dev runner
│   ├── push_to_cloud.py           # One-way SQLite -> Supabase sync CLI
│   ├── sync_unlinked_pdfs.py      # Unlinked PDF reconciliation & backfill utility
│   ├── technical_analysis.py      # Technical indicator computation & refresh_stale_technical_signals()
│   ├── calibrate_macro_sectors.py # Walk-forward macro sector beta calibration
│   ├── validate_scoring_ic.py     # Empirical IC validation (writes docs/backend-audit/12_empirical_validation_report.md)
│   └── ...                        # Backfill, audit, export, and batch scripts
├── cloud-web/                     # Zero-backend read-only investor PWA
│   ├── index.html                 # Cloud SPA HTML (?v=2 favicon/logo links, manifest)
│   ├── vercel.json                # SPA rewrite rules for Vercel
│   ├── public/                    # manifest.webmanifest, sw.js, logo/icons, _redirects
│   └── src/                       # Auth gate, OwnerAccessDrawer, Layout, investor pages & lib/
├── supabase/                      # PostgreSQL schema & idempotent RLS/RPC migrations
│   ├── schema.sql                 # Core cloud viewer tables & indexes
│   └── migrations/                # Private email allowlist RLS, owner RPCs, on_hold/realtime revocation
├── analytics/                     # Read-only SQL analytical views (views.sql) & CSV export helper
├── tests/                         # Pytest suite (unit, integration, extraction, sync, concurrency guards)
└── data/                          # Gitignored runtime directory (cse-analyst.db*, pdfs/, backups/, reports/)
```

---

## 4. How Each Core Feature Works (End-to-End)

### 4.1 Company Universe, Market Data & Dual-Class Shares
- **Universe:** CSE equities (`.N0000` voting and `.X0000` non-voting) plus non-equity instruments (`.R`/`.U` rights/units filtered out of equity scoring).
- **Trading-Date Safety (`server/services/cse_client.py`):** `resolve_cse_trading_date()` uses `Asia/Colombo` (`UTC+05:30`) and skips weekends plus fixed/special Sri Lankan CSE/CDS holidays (`SL_SPECIAL_HOLIDAYS`) so non-trading dates never pollute `prices`.
- **Dual-Class Consistency:** `.X0000` shares mirror parent `.N0000` fundamentals cleanly while applying the `0.85×` non-voting valuation adjustment to fair value.

### 4.2 Report Downloader & Process Isolation
- **Worker Isolation (`server/services/worker_pool.py`):** CPU-heavy PyMuPDF/`pdfplumber` parsing runs inside a dedicated `ProcessPoolExecutor` (`spawn` context) with lowered process priority (`BELOW_NORMAL_PRIORITY_CLASS` on Windows, `nice(+10)` on POSIX). `BrokenProcessPool` recovery automatically resets crashed pools.
- **Semaphore & Timeout (`server/services/downloader.py`):** Both the main download loop and the single-company refresh branch (`fetch_and_extract_latest_for_symbol`) route through `run_download_extraction_isolated()`, guarded by `PDF_EXTRACT_SEM` and a `180s` timeout (always releasing the semaphore in `finally`).
- **Error Classification & Smart Retry:** `classify_download_error()` splits failures into:
  - `upstream_blocked`: Permanent CDN HTTP `403`, `404`, or `410` responses. Skipped by default on retry (`include_upstream_blocked=false`) so users do not waste time hammering dead URLs.
  - `retryable`: Transient timeouts, `5xx`, or parser errors.
- **UI Parity (`src/components/ReportDownloaderPage.tsx`):** Displays `upstream_blocked_items` vs `retryable_failed_items` badges, per-item category chips, an opt-in **Include 403/404** checkbox on **Retry Failed**, and non-overlapping `setTimeout` + `AbortController` polling so control clicks never stall behind stale GETs.

### 4.3 PDF Extraction, Validation & FYE Protection
- **Tiered Pipeline (`server/extraction/`):**
  - **Tier 1 (Deterministic PyMuPDF):** Fast layout/text extraction with `page.get_label()` guarded against malformed PDFs (`locate.py`).
  - **Tier 2 (`pdfplumber`):** Table-extraction fallback for complex multi-column statements.
  - **Tier 3 (Evidence-Gated AI Recovery):** Invoked via `tier3_ai.py` / `tier3_backfill.py` only when deterministic extraction leaves gaps; AI outputs must pass accounting, unit, and verbatim-grounding gates.
- **Status Gating:** Only reports passing validation gates earn `auto_verified`; all others remain `needs_review` with structured `extraction_checks_json` diagnostics.
- **FYE Overwrite Guard (`server/extraction/pipeline.py`):** Extraction **only** fills `companies.fiscal_year_end_month` when it is currently `None`, `extraction_status == 'auto_verified'`, and the month is a quarter-end in `(3, 6, 9, 12)`. Changes to an already-populated FYE are governed solely by `reconcile_company_fiscal_year_end_months()` (`server/db/companies.py`), which requires agreement across verified Annual filings so a single mis-parsed report can never regress a company's fiscal year-end.

### 4.4 Data Coverage & Cross-Table Reconciliation
- **Single Source of Truth (`server/services/pipeline_counts.py`):** Shared identically by **Data Coverage & AI Recovery** and **Downloader** so counts always agree across both hubs.
- **POSIX-Safe Fast Normalization:** `normalize_pdf_path()` (and `_fast_norm_path()` in `downloader.py`) replaces `\` with `/` before calling `os.path.abspath()` / `os.path.normpath()` / `os.path.normcase()`, avoiding slow Windows `Path.resolve()` NTFS syscalls (~7× faster cold reconciliation) while behaving identically on Linux CI.
- **Coverage Reconciliation Identity:** `unique_report_pdfs + duplicate_covered_pdfs + unlinked_pdfs == disk_pdfs` (files already covered by `(symbol, fy, period)`, verified `period_end_date`, or dual-class sibling are classified as `duplicate_covered_pdfs`).
- **Utility Script:** `scripts/sync_unlinked_pdfs.py` reuses `normalize_pdf_path()` for safe dry-run/apply inspection.

### 4.5 Scoring, Valuation, Technical Signals, Playbooks & Action Radar
- **Scoring & Valuation (`server/services/recompute.py`):** Computes composite scores, fair value (including Bank Justified P/B and `.X0000 = 0.85× .N0000`), Margin of Safety (MoS), safety tier, and downgrade/trap shields.
- **Technical Signals (`scripts/technical_analysis.py`):** `refresh_stale_technical_signals()` incrementally recomputes indicators whenever `prices.MAX(date)` exceeds `technical_signals.MAX(trade_date)`.
- **Smart Money Radar & Fee-Adjusted Net R:R (`server/services/trader_radar.py`):**
  - Ranks stocks cross-sectionally (`RS 1–99`), detects 10-day accumulation/distribution, classifies Weinstein Stages (`Stage 1–4`), and tags 4 legend playbooks (`Buffett Moat`, `Minervini Leader`, `Lynch GARP`, `Dividend Fortress`).
  - Uses `CSE_ROUND_TRIP_FEE_PCT = 2.24` (`2 × 1.12%` one-way; conservative break-even threshold `1.023×` price). `backtest.py` and `portfolio_optimizer.py` apply `0.0112` one-way per trade leg (`~2.215%` effective drag).
  - **Exact `BUY NOW (Aligned)` Rule (`trader_radar.py`):**
    1. `rating` in `('Strong Buy', 'Buy')`
    2. Not illiquid, no `cross_check_warning`, no `quarterly_deterioration_flag`, and `smart_money != 'Distribution'`
    3. `RS >= 50`
    4. Either `Stage 2 (Uptrend)` **or** (`Stage 1 (Basing)` **and** `tech_bullish` **and** `RS >= 60`)
    5. `Net R:R >= 1.8`
  - **SL Macro Toggle & Sector Cards:** Both local `RecommendationsPage.tsx` (`Apply SL Macro`) and `cloud-web` `ScreenerPage.tsx` (`SL Macro: ON/OFF (Base)`) toggle macro conditioning cleanly. Both apps also expose additive read-only reference trade levels (`ref_stop_loss`, `ref_target_price`, `ref_net_rr_ratio` with a `Ref` badge + gate reason such as `Stage 4` and partial `SL X · T —` display) while keeping persisted `Stage 4`/`Sell`/`High Risk` suppression intact, hide `0`-equity sector cards (e.g., `Listed Equity`, which holds non-equity `.U0000` units and `.R0000` rights — leaving `19` active equity sectors for `302` equities), and include an `ⓘ` audit trigger on sector cards plus an upgraded searchable `cloud-web` `MethodologyPage.tsx` (77 glossary terms + 4-part disclaimer).

### 4.6 Sri Lanka Macro Regime Engine
- **Engine (`server/services/macro_regime.py`, `macro_sources.py`):** Implements the `top10_v2_calibrated` 10-pillar Sri Lankan macro model with walk-forward calibrated sector sensitivities (`scripts/calibrate_macro_sectors.py`) and bounded `macro_event_overlays`.
- **Parallel Fetching & Timeout Protection:** Official sources (incl. World Bank & IMF) run concurrently via `ThreadPoolExecutor`, CBSL External Sector Performance HTML parser extracts `gross_reserves_usd_bn`, `remittances_yoy_pct`, and `tourism_revenue_yoy_pct` with true release dates, `direct_live_keys` (`<=90d` CBSL guard) prevents LLM fallbacks from overwriting official release dates, LLM requests cap at `15s` (`28s` per-slot budget), and `PortfolioOptimizerPage.tsx` polls `background=true` via `/api/ops/jobs/{jobKey}`.
- **Read-Only Macro Reference Modal:** `GET /api/macro-regime/reference` powers `src/components/MacroReferenceModal.tsx` (`Reference & Audit Only — Not a Recommendation`), showing official sources/dates, keyword/rubric rules (e.g., `imf_eff_review`), and sector beta math (`Delta (×10 num.)` → `sum(Delta ÷ 10) / denominator = Raw Ratio`).
- **Coverage Transparency:** Missing official feeds stay explicit (`status="missing"`), reflected directly in `macro_coverage` (never fabricated).
- **Legacy Note:** `macro_regime_snapshots.overall_macro_score` stores the legacy 6-factor score alongside the live `top10_macro.overall_score` payload.

### 4.7 LLM / Gemini Key Pool & Fallbacks
- **Pool Manager (`server/extraction/key_pool.py`):** Manages multi-provider free-tier keys (`Gemini`, `Groq`, `OpenRouter`, `Cerebras`, `Mistral`, `SambaNova`) with **2D `(Key × Model)` cooldown and quota isolation** (intra-key model shifting before disabling a key), token/request accounting, and interruptible `stop_event` handling.
- **Model Safety:** `FREE_MODELS_BY_PROVIDER` lists only active models; legacy names (`gemini-2.0-flash`, `gemini-1.5-flash`, `gemini-1.5-pro`, `llama-3.3-70b-versatile`, etc.) are automatically remapped via `DEPRECATED_MODEL_MAP`.

### 4.8 Cloud Sync, Supabase & Access Control
- **One-Way Sync (`server/services/cloud_sync.py`, `scripts/push_to_cloud.py`):**
  - Strictly strips local-only tracking columns (`sync_status`, `last_synced_at`, `updated_at`) and never exports forbidden tables (`api_key_pool`, `downloaded_files`, `download_jobs`, `report_provenance`, `settings`, etc.) or local PDF paths.
  - Uses natural-key deduplication (`reports`: `(symbol, fiscal_year, period, level)`; `report_qualitative_scans`: `(report_id,)`) with HTTP `409` PATCH fallback.
  - **Quick Sync vs Full Sync `latest_price_date` Guard:** Quick Sync skips heavy market tables (`prices_daily`, `price_monthly`, `optimizer_inputs`, `technical_signals_latest`), so `sync_metadata.latest_price_date` only advances when `prices_daily` is actually synced in that run (`synced > 0 and failed == 0`); otherwise the existing remote value is preserved.
  - **Orphan Safety:** Because upsert-only syncs do not delete rows removed/re-keyed locally, periodic orphan pruning should always dry-run against local natural keys before deleting.
- **Private Access & RLS (`supabase/migrations/`):**
  - `private_email_allowlist_rls.sql`: Locks all analytical and user-owned tables to allowlisted authenticated emails.
  - `owner_access_manager_rpc.sql` & `owner_access_status_realtime.sql`: Owner-only invite, revoke, `active`/`on_hold` hold/resume RPCs, and instant Realtime revocation.

### 4.9 `cloud-web` Frontend, PWA & Service Worker
- **Access Gate (`PrivateAccessGate.tsx`) & Owner Manager (`OwnerAccessDrawer.tsx`):** Enforces Google OAuth + allowlist check on load and listens for instant revocation/hold events. Only the `owner` role sees `OwnerAccessDrawer`.
- **PWA & Caching (`public/manifest.webmanifest`, `public/sw.js`):**
  - Network-first service worker strictly **bypasses** `/api/`, `/rest/v1/`, `/auth/v1/`, `/realtime/`, `/rpc/`, and paths containing `quote`, `price`, `ticker`, `prices`, or `market` so live data is never served stale.
- **Unified Branding & Cache-Busting:** Both root `src/` and `cloud-web/` share the canonical bar-chart logo (`logo.svg`, `app-icon.png`, `favicon.ico`, and PWA `icons/*.png`) with `?v=2` query strings in both `index.html` files. FastAPI serves `favicon.ico`, `logo.svg`, and `app-icon.png` with `Cache-Control: no-cache, must-revalidate`.

---

## 5. SQLite Database & Key Tables

- **Path:** `data/cse-analyst.db` (configurable via `CSE_DATA_DIR`)
- **Mode & Schema:** `WAL` journal mode, `PRAGMA user_version = 22`, `36` tables
- **Backups:** Timestamped SQLite backups live in `data/backups/`

| Category | Tables |
| :--- | :--- |
| **Core Market & Fundamentals** | `companies`, `prices`, `reports`, `computed_ratios`, `merged_fundamentals`, `scores`, `sector_benchmarks`, `announcements` |
| **Technicals & Qualitative** | `technical_bars`, `technical_signals`, `report_qualitative_scans`, `calibration` |
| **Macro Regime** | `macro_official_indicators`, `macro_regime_snapshots`, `macro_event_overlays` |
| **Portfolio & User State** | `holdings`, `portfolio_transactions`, `watchlist`, `settings` |
| **Downloader & Extraction** | `download_jobs`, `download_items`, `download_presets`, `downloaded_files`, `ingestion_jobs`, `ingestion_daily_usage`, `extraction_cache`, `gemini_extractions` |
| **Audit, Provenance & AI Pool** | `report_provenance`, `report_unit_audit`, `unmapped_labels`, `layout_memory`, `learned_aliases`, `api_key_pool`, `ai_control_settings`, `sync_logs`, `system_error_logs` |

---

## 6. Backend API Route Summary

Mounted in `server/app.py` (plus `/api/health`):

| Router File | Prefix | Responsibility |
| :--- | :--- | :--- |
| `proxy.py` | `/api/proxy` | CSE API proxy & caching |
| `financials.py` | `/api` | Companies, financial reports, prices & search |
| `screener.py` | `/api/screener` | Screener payloads, `/sync` daily prices & tech refresh |
| `signals.py` | `/api/signals`, `/api/announcements` | Technical signals, radar & announcements |
| `portfolio.py` | `/api/portfolio` | Holdings, transactions & watchlist CRUD |
| `portfolio_optimizer.py` | `/api/portfolio-optimizer` | Portfolio optimization & macro overlay plans |
| `macro_regime.py` | `/api/macro-regime` | SL Macro regime, indicators, event overlays CRUD & `/reference` audit |
| `backtest.py` | `/api/backtest` | Historical fee-adjusted backtesting |
| `downloader.py` | `/api/downloader` | Scan, jobs, pause/resume/stop, retry (`include_upstream_blocked`) |
| `ingestion.py` | `/api/ingestion` | PDF ingestion queue & manual uploads |
| `extraction_tier3.py` | `/api/extraction`, `/api/ai`, `/api` | Verification summary, AI recovery & API key pool |
| `label_review.py` | `/api/label-review` | Unmapped PDF label review & learning |
| `pipelines.py` | `/api/pipelines` | Pipeline status & technical signal endpoints |
| `qualitative.py` | `/api/qualitative` | Qualitative report scans & highlights |
| `sync.py` | `/api/sync`, `/api/cloud` | Local→Supabase push sync & owner allowlist management |
| `sync_hub.py` | `/api/sync-hub` | Unified Data & Sync Hub scheduler config/triggers |
| `ops_jobs.py` | `/api/ops` | Non-blocking background job status & full logs |
| `audit.py` | `/api/audit` | Data quality audit endpoints |
| `settings.py` | `/api/settings` | User & offline-mode settings |
| `system.py` | `/api/system` | DB backups, status, recompute & maintenance |

---

## 7. Local Setup, Environment Variables & Commands

### Prerequisites & Python Version Note
- **Node.js:** `22` (matches CI).
- **Python:** **`3.12` recommended** (GitHub Actions CI runs `3.12`).
  - **PEP 649 caveat:** If your local `.venv` uses Python `3.14+` / `3.15`, annotations are deferred at runtime. Always import annotation types explicitly (e.g., `PriceBar` in `downloader.py`) so CI on Python `3.12` never hits an eager-evaluation `NameError`.

### Environment Variables (Names Only — Never Commit Values)

**Root Backend & Cloud Sync (`.env` — see `.env.example` & `supabase/.env.sync.example`):**
- `CSE_API_PORT` — optional local API port (`0` selects a free port)
- `CSE_DATA_DIR` — optional override for `data/` directory
- `CSE_SERVE_STATIC` — set `1` to serve built `dist/` from FastAPI
- `SUPABASE_URL` — Supabase project URL (backend/CLI only)
- `SUPABASE_SERVICE_ROLE_KEY` — **backend/CLI only; NEVER expose to `VITE_*` or frontend bundles**

**Cloud Web Frontend (`cloud-web/.env.local` — see `cloud-web/.env.example`):**
- `VITE_SUPABASE_URL` — public Supabase project URL
- `VITE_SUPABASE_ANON_KEY` — public Supabase anon key

### Common Commands

```bash
# Install backend & frontend dependencies
pip install -r requirements.txt
npm install
cd cloud-web && npm install && cd ..

# Local dev servers
npm run dev                     # Root UI on http://localhost:3000
cd cloud-web && npm run dev     # Cloud Web UI on http://localhost:5173

# Typecheck & production builds
npx tsc --noEmit && npm run build
cd cloud-web && npm run typecheck && npm run test && npm run build

# Backend tests
python -m pytest --collect-only -q
python -m pytest -q
```

On Windows PowerShell with `.venv`, use `.\.venv\Scripts\python.exe`, `npx.cmd`, and `npm.cmd`.

---

## 8. CI/CD & Production Operations Runbook

### CI Pipeline (`.github/workflows/ci.yml`)
Runs on every push and PR to `main`:
1. **`backend`** (`ubuntu-latest`, Python `3.12`): `pip install -r requirements.txt` → `python -m pytest -q`
2. **`desktop-frontend`** (`ubuntu-latest`, Node `22`): `npm ci` → `npx tsc --noEmit` → `npm run build`
3. **`cloud-web`** (`ubuntu-latest`, Node `22`): `npm ci` → `npm test` → `npx tsc --noEmit` → `npm run build`

### Deploying `cloud-web`
- **Vercel:** Root Directory `cloud-web`, Build Command `npm run build`, Output Directory `dist`, env vars `VITE_SUPABASE_URL` & `VITE_SUPABASE_ANON_KEY`. SPA rewrites live in `cloud-web/vercel.json`.
- **Cloudflare Pages:** Root Directory `cloud-web`, Build Command `npm run build`, Output Directory `dist`, same env vars; rewrites live in `cloud-web/public/_redirects`.
- **Google OAuth:** Enable Google in Supabase Auth Providers and register `http://localhost:5173/**` plus your production domain under Redirect URLs.

### Safe Maintenance Commands
```bash
# Dry-run cloud sync before pushing
python scripts/push_to_cloud.py --dry-run
python scripts/push_to_cloud.py --apply

# Dry-run unlinked PDF check
python scripts/sync_unlinked_pdfs.py --dry-run

# Refresh stale technical signals when prices are newer than technical_signals
python scripts/technical_analysis.py --from-db
```

### Troubleshooting
- **Old favicon stuck in Chrome tab:** Restart the local FastAPI backend (`127.0.0.1:8000`) so it serves the rebuilt `dist/` and `Cache-Control: no-cache, must-revalidate` header, then hard refresh (`Ctrl+Shift+R`) or test in an Incognito tab.
- **Cross-platform path matching fails on Linux CI:** Always normalize file paths with `normalize_pdf_path()` (converts `\` → `/` before `normpath`) rather than bare `os.path.normpath()`.
- **Local tests pass but CI fails on `NameError` in type hints:** CI runs Python `3.12` (eager annotations). Check imports for any symbol referenced in function signatures or class attributes.
- **SQLite `database is locked`:** Ensure background jobs go through `ops_jobs`/`job_runtime` and avoid opening write connections from external scripts while heavy pipelines run; use `file:data/cse-analyst.db?mode=ro` URI mode for read-only inspection.

---

## 9. Known External Limitations & Non-Blocking Backlog

- **Upstream HTTP `403` PDF URLs:** Legacy `cdn.cse.lk` report links (`~108` items across `upload_report_file/...` and select `cmt/` paths) are blocked upstream and classified as `upstream_blocked`.
- **Scanned / Image-Only PDFs:** ~`32` reports are marked `scanned_pdf_unsupported` and require OCR or manual entry.
- **Missing Automated SL Macro Feeds:** `3` of the `10` macro pillars (`remittances_tourism`, `commodities_freight`, `political_regulatory`, `18%` total weight) lack structured official APIs and rely on manual `macro_event_overlays` when relevant.
- **Newly Listed / Thinly Traded Equities:** Newly listed stocks (e.g., `FVH.N0000`) may temporarily have zero price/report history; a handful of equities have zero recent price rows or unadjusted single-day split jumps.
- **Comparative-Column Period Detection on Remaining Unlinked PDFs:** A small set of unlinked PDFs (e.g., `BERU.N0000` interim reports whose audited comparative column shows `31.03.2026`) can be misclassified during period detection; `upsert_report()` intentionally refuses to overwrite existing `auto_verified` rows to protect data integrity.
- **Bundle Size Warnings:** Both `src/` and `cloud-web/` build cleanly with Vite chunk-size warnings (`>500 kB`) — optional future code-splitting opportunity.
