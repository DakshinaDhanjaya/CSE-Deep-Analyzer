<div align="center">

# 📊 CSE Deep Analyzer

**Institutional-Grade Quantitative Equity Research, Smart Money Radar, Sri Lanka Macro Overlay, Automated SLFRS/LKAS Financial Extraction & Cloud-Synced Web Viewer for the Colombo Stock Exchange (CSE)**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Cloud%20Web%20Viewer-00C7B7?style=for-the-badge&logo=vercel&logoColor=white)](https://cse-deep-analyzer.vercel.app)

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![SQLite](https://img.shields.io/badge/SQLite-Local%20Warehouse-003B57?style=flat-square&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL%20Sync-3ECF8E?style=flat-square&logo=supabase&logoColor=white)](https://supabase.com/)
[![Vercel](https://img.shields.io/badge/Vercel-Cloud%20Viewer-000000?style=flat-square&logo=vercel&logoColor=white)](https://vercel.com/)
[![Market](https://img.shields.io/badge/Market-Colombo%20Stock%20Exchange-0F172A?style=flat-square)](https://www.cse.lk/)

[Core Capabilities](#-core-capabilities) • [Architecture](#-system-architecture) • [User Guide](#-step-by-step-user-guide) • [Cloud Sync & Web Viewer](#-cloud-sync--companion-web-viewer-cloud-web) • [Methodology](#-quantitative-methodology--cse-calibration) • [Quick Start](#-quick-start)

</div>

> 🌐 **Live Cloud Web Viewer:** Explore the synced read-only CSE screener directly in your browser at **[cse-deep-analyzer.vercel.app](https://cse-deep-analyzer.vercel.app)** — powered by Supabase PostgreSQL & Vercel.

---

## ✨ Core Capabilities

**CSE Deep Analyzer** turns raw Colombo Stock Exchange market feeds, annual/quarterly PDF financial reports, and Sri Lankan macroeconomic indicators into actionable, fee-adjusted investment and trading decisions—running locally as a **Single Source of Truth** with zero recurring subscription lock-in, paired with an optional **one-way cloud-synced read-only web viewer (`cloud-web`)**.

- **Screen ~302 Active CSE Equities on One Zero-Scroll Screen:** Evaluate every listed equity across a **5-Pillar Institutional Score** (`V/Q/G/M/L`), **Intrinsic Fair Value & Margin of Safety (MOS%)**, **Financial Safety Tiers**, **Sri Lanka Macro Impact**, and **Smart Money Footprints**.
- **Separate *What to Buy* from *When to Buy*:** Avoid buying undervalued value traps too early. The **CSE Trader Radar** separates fundamentally strong bargains (`ACCUMULATE (Value Dip)`) from stocks where fundamentals, Stage-2 uptrends, and institutional volume align right now (`BUY NOW (Aligned)`).
- **Filter by 4 World-Class Investor & Trader Playbooks:** One-click screening calibrated specifically for Sri Lankan multiples, T-bill yields, and liquidity:
  - 🏛️ **Buffett Moat** — Deep value + high ROE/ROIC + fortress balance sheet
  - 🚀 **Minervini Leaders** — Stage-2 uptrend + top Relative Strength vs. ASPI + tight VCP coil
  - 📈 **Lynch GARP** — Strong earnings growth at a reasonable P/E & PEG
  - 💰 **Dividend Fortress** — Sustainable cash dividends competitive with Sri Lankan fixed deposits
- **Execute With Exact `2.24%` CSE Fee-Adjusted Trade Plans:** Every stock includes an automated **Entry Zone**, **Whipsaw-Safe Stop-Loss**, **Target Price**, and **Net Risk:Reward (`Net R:R`)** after deducting CSE statutory round-trip fees (`1.12%` buy + `1.12%` sell).
- **Extract SLFRS/LKAS Financial Statements Automatically:** Parse CSE quarterly and annual PDFs using a deterministic table engine paired with a **5-Gate Zero-Hallucination AI Verifier** (Gemini / Groq / OpenRouter) and a visual **Guided Label Review** workflow.
- **Optimize Portfolios & Stress-Test Macro Scenarios:** Build CSE fee-aware, sector-capped portfolios dynamically tilted to CBSL policy rates, inflation, USD/LKR, FX reserves, and ASPI trend regimes—backed by a **2,500-path Monte Carlo simulator** and a **walk-forward technical backtester**.
- **UI-Driven Cloud Sync (`Local SQLite → Supabase`):** Push verified updates, recomputed scores, and market data directly from the header via a customizable **Cloud Sync Modal** (dry-run preview, selective ticker/table sync, `Quick Sync`, `Ctrl+Shift+S`, and per-row error logs) to power the read-only Vercel `cloud-web` screener.

---

## 🏗️ System Architecture

All quantitative scoring, intrinsic valuation, playbook classification, macro overlays, and PDF extraction run **exclusively on the local Python backend**. Supabase acts strictly as a downstream publication layer for `cloud-web`—zero heavy logic is duplicated in the cloud frontend.

```mermaid
flowchart LR
    subgraph Local["Local Workstation (Single Source of Truth)"]
        PDF["CSE Quarterly / Annual PDFs\n& Market OHLCV Feeds"] --> EXT["SLFRS/LKAS Extractor\n+ 5-Gate AI Verifier"]
        EXT --> DB[("SQLite Warehouse\ndata/cse-analyst.db\n(Migration v22 Sync Tracking)")]
        DB --> ENG["FastAPI Quantitative Engine\n• 5-Pillar Scoring & Playbooks\n• Sector Valuation & Trader Radar\n• Macro Overlay & Optimizer"]
        ENG --> UI["React 19 Desktop / Web UI\n(pywebview or localhost:8000)\n+ CloudSyncModal / Quick Sync"]
    end

    subgraph Sync["One-Way Cloud Sync Layer (Backend-Only Service Role)"]
        ENG --> PUSH["POST /api/sync/preview & /push\nAllowlist Filter • Column Stripping\nBatch Upsert + Per-Row Fallback"]
    end

    subgraph Cloud["Cloud Viewer (Read-Only)"]
        PUSH --> SB[("Supabase PostgreSQL\n(15 Published Tables)")]
        SB --> CW["cloud-web (Vercel)\nReact + TypeScript Thin Viewer\nExact 302-Equity Parity"]
    end
```

---

## 🧭 Step-by-Step User Guide

### 1. Command Center (`Dashboard`)
Start here at the beginning or end of each CSE trading session (`9:30 AM – 2:30 PM SLST`):
- **Sri Lanka Macro Regime Banner:** Displays the active macro regime (`Expansion / Tailwind`, `Neutral / Mixed`, or `Tightening / Headwind`), composite macro score, and key drivers (CBSL OPR, CCPI inflation, USD/LKR, FX reserves, IMF EFF, and ASPI 25-day trend).
- **Today's Smart Money & Playbook Radar:** Shows live counts and top picks across **`BUY NOW (Aligned)`**, **`Buffett Moat`**, **`Minervini Leaders`**, and **`Smart Money Accumulation`**. Click any ticker to jump directly into its full research profile.

---

### 2. Zero-Scroll Quantitative Screener (`Recommendations`)
The flagship workspace for discovering, filtering, and comparing every CSE equity without horizontal scrolling:

1. **Switch Between 3 Zero-Scroll 9-Column Views (`VIEW` toggle):**
   - **`Overview` (Default):** `Company`, `Price & Value`, `Rating & Safety`, `Timing & Stage`, `Score & 5 Pillars` (`V/Q/G/M/L`), `Smart $ & Tech`, `Net R:R`, `Macro`, and `Ratios` simultaneously.
   - **`Fundamentals`:** `Price`, `Fair Value & MoS%`, `P/E & P/B`, `Div Yield`, `ROIC / ROE`, `EV/EBIT`, and `FCF Yield & Liquidity`.
   - **`Trader`:** `Timing & Stage`, `Playbooks`, `RS vs. ASPI`, `Smart $ (10D Accum / RVOL)`, `52W High % & VCP Tightness`, `Stop-Loss & Target`, and `Net R:R`.
2. **Choose Your Ranking Mode (`RANK MODE`):**
   - **`Actionable First` (Default):** Prioritizes verified, liquid `Strong Buy` / `Buy` stocks with aligned timing (`(rating_rank, composite)` descending) above unverified or illiquid names.
   - **`Score Only`:** Pure descending sort by composite quantitative score (`0–100`).
3. **Apply 1-Click Quality & Playbook Filters:**
   - **Fundamental Presets:** `Safe Buys`, `Undervalued Safe`, `High Quality Moats`, `Banks & Finance`, or `Red-Flagged Traps`.
   - **Playbooks & Radar Tabs:** `All Radar`, `⚡ BUY NOW (Aligned)`, `🏛️ Buffett Moat`, `🚀 Minervini Leaders`, `📈 Lynch GARP`, `💰 Dividend Fortress`, or `🐋 Smart Money Accum`.
   - **Action Status Filter:** Includes `BUY NOW`, `ACCUMULATE`, `WAIT`, `AVOID`, and `TRADER MOMENTUM`.
4. **Inspect the Expanded Verdict & Trade Card:**
   - Click any row to expand its **Institutional Verdict**, active **Green/Red Flags** (`Piotroski F-Score`, `Altman Z''`, `Interest Coverage`, `ROIC/ROCE`, `EV/EBIT(DA)`, `FCF Yield`, `Parent P/B`, `Cash Conversion`), and the **CSE Trader Execution Card** (`Entry Zone`, `Stop-Loss`, `Target`, and `Net R:R`).
   - Click **`EXPORT CSV`** at any time to download the complete dataset with all quantitative, macro, and trader radar columns.

---

### 3. Deep-Dive Company Research (`Explorer` & `Signal View`)
- **Company Explorer (`Explorer`):** Search any CSE ticker (e.g., `HNB.N0000`, `ELPL.N0000`, `DIAL.N0000`, `JKH.N0000`) to inspect:
  - Multi-year **Income Statement, Balance Sheet, and Cash Flow** history (`Group` vs. `Company` basis),
  - **Valuation & Safety Breakdown** showing how Intrinsic Fair Value and Margin of Safety were derived,
  - **Sync Status Pill** (`Synced` / `Pending (N)` / `Sync Failed (N)`) right inside the Financial Statements toolbar,
  - **Technical & Trader Radar Tab** featuring interactive price/moving-average charts, RSI/MACD, RS Rating vs. ASPI, Weinstein stage, and the visual `Stop-Loss → Entry → Target` bar.
- **Technical Signal View (`Signal View`):** Dedicated technical scanner displaying active chart signals (`Golden Cross`, `Volume Surge`, `Bollinger Squeeze`, `Stage-2 Breakout`) alongside the stock's Smart Money Radar card.

---

### 4. Data Ingestion & AI PDF Extraction Pipeline (`Downloader`, `Data Coverage`, `Fix Rows`)
Keep your local SQLite warehouse (`data/cse-analyst.db`) complete and audit-ready:
1. **Sync Market Prices & Ratios (`Downloader` & Screener Top Bar):** Pull latest daily CSE OHLCV prices and ASPI index bars, download quarterly/annual PDF filings from CSE, and run **`SYNC TV RATIOS`** + **`SYNC & RECOMPUTE`** to merge TradingView ratios and recalculate all 300+ stock scores.
2. **Audit Coverage (`Data Coverage`):** Track exact coverage percentages across daily prices, verified financial statements, TTM earnings availability, and `needs_review` filings.
3. **Resolve Flagged Filings (`Fix Rows` — Guided Label Review):** Inspect any financial row flagged for unit ambiguity (`Rs.` vs. `Rs. '000` vs. `Rs. Mn`) or missing line items side-by-side against a rendered preview of the original PDF page, and approve or teach new SLFRS/LKAS line-item aliases in one click.

---

### 5. Portfolio Tracking & Macro-Aware Optimization (`Portfolio` & `Optimizer`)
- **Portfolio Tracker (`Portfolio`):** Log your CSE holdings, track unrealized/realized P&L net of `1.12%` sell-side fees, and monitor live alerts if a held stock hits its stop-loss, downgrades to `Hold`/`Sell`, or enters a `Macro Headwind`.
- **Portfolio Optimizer (`Optimizer`):** Generate an optimal CSE portfolio with canonical sector concentration caps and exact integer share counts accounting for `1.12%` buy-side fees. Includes **Macro Stress-Test Sliders** and a **2,500-Path Monte Carlo Simulation** (12-month median return, `5th–95th` percentile cones, and probability of beating the Sri Lankan T-bill rate).

---

### 6. Strategy Validation & Configuration (`Backtest`, `System`, `Methodology`)
- **Walk-Forward Backtester (`Backtest`):** Test momentum, breakout, and composite strategies historically against ASPI with realistic CSE transaction costs, win rates, Sharpe ratio, and max drawdown curves.
- **System Configuration (`System`):** Customize **5-Pillar Weights**, **Sri Lanka Risk-Free Rate**, **Equity Risk Premium**, and your **Gemini / Groq / OpenRouter API key pool**.
- **Methodology Reference (`Methodology`):** Live documentation of all formulas, sector valuation rules, and rating guardrails.

---

## ☁️ Cloud Sync & Companion Web Viewer (`cloud-web`)

Replace manual backup scripts with a built-in, auditable **Local SQLite → Supabase** publishing workflow powering the read-only Vercel web viewer.

### Key Capabilities
- **Change Tracking (Migration v22 — `cloud_sync_tracking`):** Adds `updated_at`, `last_synced_at`, and `sync_status` (`pending` | `synced` | `failed`) across 11 core local tables, plus a `sync_logs` audit table. Existing baseline rows initialize as `'synced'`, and local write paths (`reports.py`, `companies.py`, `scores.py`, `ratios.py`) automatically mark modified or recomputed rows as `'pending'`.
- **Header Status & 1-Click `Quick Sync`:**
  - Displays green **`Cloud Synced`**, amber pulsing **`Unsynced (N)`**, or red **`Sync Failed (N)`** in the header toolbar (auto-polling every 30s and refreshing immediately on `cse:sync-dirty`).
  - Clicking **`Quick Sync`** (shown when pending rows exist) pushes pending verified rows in one click with a completion toast (`Synced: X, Failed: Y`).
  - Keyboard shortcut: **`Ctrl+Shift+S`** (Windows/Linux) or **`Cmd+Shift+S`** (macOS) opens the Cloud Sync modal.
- **Customizable Sync Modal (`CloudSyncModal.tsx`):**
  - **Scope:** `Only Pending / Modified` (default, auto-selects tables with pending/failed counts), `Selected Tickers` (searchable list), or `Full Resync`.
  - **Modules:** Core synced tables plus optional price/derived tables (`prices_daily`, `price_monthly`, `optimizer_inputs`, `technical_signals_latest`).
  - **Safety Controls:** `Verified Reports Only` toggle (default **ON**), Conflict Mode (`Upsert` vs. `Skip Existing`), two-step **`Preview Changes` → `Sync Now`** dry-run flow, and a **`Recent Logs`** tab formatted in `Asia/Colombo` time.
- **Fault Tolerance & Security Hygiene:**
  - Reuses `scripts/push_to_cloud.py` allowlists (`REPORT_ALLOWLIST_COLS`) and row transformers—strictly blocking `FORBIDDEN_TABLES` (`api_key_pool`, `report_provenance`, `unmapped_labels`, `system_error_logs`, `settings`).
  - Strips local-only tracking columns (`sync_status`, `last_synced_at`, `updated_at`) and local file paths before sending payloads.
  - Batch upserts fall back to **per-row processing** on error so one bad row marks only itself `'failed'`, records the exact message in `sync_logs`, and lets the rest finish cleanly.
  - `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` remain **strictly backend-only** (never prefixed with `VITE_`, never bundled into React).

### Sync REST API Endpoints
| Endpoint | Method | Purpose |
| :--- | :---: | :--- |
| `/api/sync/status` | `GET` | Pending/failed counts, per-table & per-ticker breakdown, latest sync timestamp |
| `/api/sync/preview` | `POST` | Dry-run counts (`to_insert`, `to_update`, `to_skip`) without modifying Supabase |
| `/api/sync/push` | `POST` | Executes batch upsert with per-row error fallback and updates local tracking |
| `/api/sync/logs` | `GET` | Returns recent sync history and error diagnostics from `sync_logs` |

### Published Table Map (15 Supabase Tables)
| Local SQLite Source | Supabase Table | Conflict Key |
| :--- | :--- | :--- |
| `companies` | `companies` | `symbol` |
| `reports` *(allowlisted)* | `reports` | `id` |
| `computed_ratios` | `computed_ratios` | `symbol` |
| `merged_fundamentals` | `merged_fundamentals` | `std_symbol` |
| `scores` | `scores` | `symbol` |
| `sector_benchmarks` | `sector_benchmarks` | `sector` |
| `macro_official_indicators` | `macro_official_indicators` | `indicator_key` |
| `macro_regime_snapshots` | `macro_regime_snapshots` | `id` |
| `calibration` | `calibration` | `id` |
| `prices` | `prices_daily` | `symbol,date` |
| *(derived from `prices`)* | `price_monthly` | `symbol,month` |
| *(derived from `prices`)* | `optimizer_inputs` | `symbol` |
| *(derived from `technical_signals`)* | `technical_signals_latest` | `symbol` |
| `announcements` | `announcements` | `id` |
| `report_qualitative_scans` | `report_qualitative_scans` | `id` |

### `cloud-web` Screener Parity
- **Exact Equity Universe (`302` equities):** Filters out non-equity rights/units/warrants/preferreds/debentures (`.R*`, `.U0000`, `.W0000`, `.P0000`, `.D0000`) and index symbols via `isEquitySymbol()`.
- **Full Feature Parity:** Mirrors the local **Playbooks & Radar** tab bar with live counts, **`Actionable First`** default ranking (`Score Only` toggle), `TRADER MOMENTUM` filter, exact 9-column **`Overview`** layout (including all 5 pillars `V/Q/G/M/L`), `Cap`/`Illiq`/`TV`/`H/M/L` badges, derived `tech_tags` (`GC`, `OS`, `OB`, `BB_BREAK`, `VOL`), and enriched expanded drawer metrics directly from synced `scores.drivers_json` / `flags_json`—requiring **zero Supabase schema migrations**.

---

## 🔬 Quantitative Methodology & CSE Calibration

### 1. 5-Pillar Composite Score (`0–100`)
| Pillar | Default Weight | Key Metrics Evaluated |
| :--- | :---: | :--- |
| **Valuation** | **30%** | Sector-relative P/E & P/B, historical P/E percentile, Graham Number MOS%, Earnings Yield vs. SL T-Bill rate, Dividend Yield |
| **Quality** | **25%** | ROE, ROA, Net Margin, CFO/Net Income accrual quality, Debt/Equity, Interest Coverage, Piotroski F-Score, Altman Z'' |
| **Growth** | **20%** | 3-Year Revenue & EPS CAGR, Annual YoY growth, Quarterly YoY profit momentum |
| **Momentum** | **15%** | Price vs. SMA50/SMA200, RSI(14), MACD histogram, 52-week range position, 60D excess return vs. ASPI |
| **Liquidity & Risk** | **10%** | 90D average daily LKR turnover, active trading session %, annualized volatility, 1Y max drawdown (`up to -15` pt illiquidity penalty) |

### 2. Sector-Specific Intrinsic Valuation & Rating Gates
- **TTM / Annual Earnings Enforcement:** Valuation multiples and Fair Value strictly require 12-month TTM or Annual figures (raw 3-month quarterly EPS is never annualized blindly).
- **Dual-Class Share Handling (`.N0000` / `.X0000`):** Combined market capitalization across voting and non-voting classes, applying a `-3.5` composite discount to `.X0000` non-voting shares when a voting sibling exists.
- **Sector Valuation Models:**
  - *Banks & Finance (`bank`, `finance_lfc`):* Justified P/B (Gordon / Residual Income) calibrated to Sri Lankan cost of equity (`~17%`).
  - *Insurance, Real Estate, Hotels & Investment Trusts:* P/B + ROE/NAV-anchored valuation blends.
  - *Corporates, Manufacturing, Plantations & Telecom:* Outlier-trimmed blend of Graham Number, Lynch Fair Value, DDM, and NCAVPS (capped at `5.0x` current price).
- **Institutional Rating Thresholds & Anti-Trap Caps:**
  - **`Strong Buy` (`>= 70.5`):** Requires verified `db` financial reports, `Safe` tier, `MOS >= 10%`, `Quality >= 65`, `Momentum >= 42`, `Confidence` not `Low`, and zero severe red flags.
  - **`Buy` (`60.0 – 70.4`)** | **`Hold` (`40.0 – 59.9`)** | **`Sell` (`25.0 – 39.9`)** | **`Strong Sell` (`< 25.0`)**
  - **`TV Est.` Fallback:** Stocks awaiting verified PDF filings are scored from TradingView ratios with a `-5.0` uncertainty haircut and capped at `Buy`.
  - **Automatic Guardrails:** `Negative Equity`, `Altman Distress Zone`, `Going Concern`, `Paper-Profit Trap`, `Interest Coverage < 1.0x`, `Insufficient MOS (< 5%)`, `Weak Momentum (< 38)`, and `Macro Headwind (<= -12)`.

### 3. CSE Smart Money Radar & Transaction Fee Math
- **IBD-Style RS Rating (`1–99`):** Cross-sectional percentile rank of weighted excess return (`0.65 * 63D + 0.35 * 21D`) vs. CSE ASPI.
- **10-Day Institutional Accumulation (`accum_ratio_10d`):** Ratio of up-session volume to down-session volume over active sessions (bounded at `10.0x` to prevent low-volume distortions).
- **CSE Statutory Fee Deduction (`2.24%` Round-Trip):** Every trade plan deducts **`1.12%` on entry + `1.12%` on exit** (`0.640%` Brokerage, `0.300%` STL, `0.084%` CSE, `0.072%` SEC, `0.024%` CDS) before calculating `Net Upside %`, `Net Risk %`, and `Net R:R`.
- **Entry Timing Classification:** **`BUY NOW (Aligned)`** requires `Rating in (Strong Buy, Buy)`, `RS >= 50`, `Stage 2 (Uptrend)` or `Bullish` technicals, and `Net R:R >= 1.8`.

---

## 🗂️ Repository Structure

```text
cse-stock-analysis-main/
├── server/                     # FastAPI backend & quantitative engines
│   ├── db/                     # SQLite connection, migrations (incl. v22), CRUD & sync hooks
│   ├── extraction/             # SLFRS/LKAS PDF parser, unit validator, AI key pool & verifier
│   ├── routes/                 # REST API routers (/api/screener, /sync, /signals, /portfolio, /optimizer)
│   └── services/               # Scoring, calibration, trader_radar, macro_regime, optimizer, cloud_sync
├── src/                        # React 19 + TypeScript local frontend
│   ├── components/             # Dashboard, Explorer, Recommendations, CloudSyncModal, Portfolio, Optimizer
│   ├── components/ui/          # Shared PagePrimitives & TraderRadarCard
│   ├── theme.ts                # Unified Dark/Light design tokens
│   └── types.ts                # End-to-end TypeScript API contracts
├── cloud-web/                  # Read-only Vercel + Supabase companion web viewer
│   └── src/                    # ScreenerPage (parity with local), types.ts, lib/data.ts, supabase.ts
├── analytics/                  # SQL analytics views & CSV export utilities
├── scripts/                    # push_to_cloud.py, batch extraction, signal refresh & DB maintenance
├── tests/                      # Pytest suite (incl. test_cloud_sync.py, test_push_to_cloud.py)
├── public/                     # Static frontend assets & app icons
├── .env.example                # Safe environment variable template (no secrets committed)
├── .gitattributes              # GitHub Linguist language detection rules
├── .gitignore                  # Local DB, secrets, build & environment exclusions
├── desktop.py                  # Native Windows desktop launcher (pywebview)
├── pyproject.toml              # Python project configuration
├── requirements.txt            # Python dependencies
├── package.json                # Node/Vite frontend dependencies
└── run.bat                     # Standalone Windows browser launcher (supports --build)
```

---

## 🔐 Environment Configuration

Copy `.env.example` to `.env` in the repository root and fill in your local settings. **Never commit `.env`, `data/*.db`, or any `SUPABASE_SERVICE_ROLE_KEY`.**

```env
CSE_API_PORT=8000
CSE_DATA_DIR=data

# Optional: AI PDF extraction & verification keys
GEMINI_API_KEY=
GROQ_API_KEY=

# Optional: Backend-only credentials for Cloud Sync (Local SQLite -> Supabase)
SUPABASE_URL=
SUPABASE_SERVICE_ROLE_KEY=
```

---

## 🚀 Quick Start

### 1. Clone & Install Dependencies
```powershell
git clone [https://github.com/DakshinaDhanjaya/CSE-Deep-Analyzer.git](https://github.com/DakshinaDhanjaya/CSE-Deep-Analyzer.git)
cd CSE-Deep-Analyzer

python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

npm install
npm run build
```

### 2. Verify Builds & Tests
```powershell
# Local frontend & backend
npx tsc --noEmit
.venv\Scripts\python.exe -m pytest -q

# Cloud Sync & companion viewer (optional)
cd cloud-web
npm install
npm test
npx tsc --noEmit
npm run build
cd ..
```

### 3. Launch CSE Deep Analyzer

#### Option A: Native Windows Desktop App (`pywebview`)
```powershell
.venv\Scripts\python.exe desktop.py
```
Create a Windows Desktop shortcut (`CSE Deep Analyzer.lnk`) using:
```powershell
.venv\Scripts\python.exe desktop.py --create-shortcut
```

#### Option B: Web Browser Mode
```powershell
.venv\Scripts\python.exe -m uvicorn server.app:create_app --factory --host 127.0.0.1 --port 8000
```
On Windows, you can also double-click `run.bat` (or run `run.bat --build` to rebuild the frontend first) and open `http://127.0.0.1:8000`.

---

## ⚠️ Disclaimer

This software is intended strictly for **quantitative research, data engineering, and educational purposes**. Outputs, intrinsic value estimates, scores, and trade plans do not constitute personalized financial or investment advice. Always verify filings directly against official Colombo Stock Exchange disclosures and consult a licensed investment advisor before making trading decisions.
