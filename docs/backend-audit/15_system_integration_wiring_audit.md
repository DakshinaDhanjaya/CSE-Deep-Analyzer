# 15 — Full End-to-End System Integration & Computational Wiring Audit

- **Mode:** Strictly read-only across `server/`, `scripts/`, `src/`, `cloud-web/`, and `data/cse-analyst.db`.
- **Zero** code, test, or database mutations performed.

---

## 1. End-to-End Data & Computation Lineage Matrix

| Feature / Metric | Computed In | Feeds Fair Value? | Feeds Composite / Pillars? | Feeds Rating / Action Gate? | Used in Screener Sort / Optimizer? | Synced to Supabase & Shown in UI? | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **5-Pillar Core** (`Valuation`, `Quality`, `Growth`, `Momentum`, `Liquidity`) | `server/services/scoring.py` | Indirect | **YES** (`scoring.py`) | **YES** (`calibration.py`) | **YES** (`composite` in Screener & `portfolio_optimizer.py`) | Synced (`scores.pillars_json`) & **Shown** | **FULLY WIRED** |
| **Fair Value & MoS%** | `server/db/pipelines.py` (`compute_fair_value_and_risk`) | **YES** | No (downstream) | **YES** (`apply_valuation_and_core_guards`, `trader_radar.py`) | Partial (Screener sort; Optimizer uses `mos_pct`) | Synced (`scores.fair_value`, `mos_pct`) & **Shown** | **FULLY WIRED** |
| **CBSL T-Bill `Rf`, Beta-Shrunk `Ke`, `Bank Justified P/B`, `EY Spread`** | `server/services/math_utils.py` called in `recompute.py:430-455` | **NO** *(computed post-FV!)* | **NO** | **NO** | **NO** | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **ISOLATED** |
| **5–10Y Longitudinal Engine** (`timeline_tier`, `5Y CAGRs`, `real_rev_cagr_5y`, `roe_5y_median`, `roic_5y_median`, `normalized_eps_5y`, `gp/assets`, `roiic_5y`, `ccr_5y_cum`, `dilution_5y`, `stability`, `crisis_survival_score`) | `server/services/longitudinal.py` called in `recompute.py:415` | **PARTIAL** *(only cyclical peak margin dampen & post-hoc `bank_justified_pb`)* | **NO** *(does NOT feed `Quality`/`Growth` pillars or `composite`)* | **PARTIAL** (`q_det` & `weak_5y_ccr` cap `Strong Buy`; `div_aristocrat` in `Dividend Fortress`; conviction +/- bonuses) | **NO** | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **PARTIAL** |
| **Quarterly Inflection** (`q_rev_yoy_pct`, `q_np_yoy_pct`, `quarterly_deterioration_flag`) | `server/services/longitudinal.py` | NO | NO | **YES** (blocks `Strong Buy` & `BUY NOW`) | NO | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **PARTIAL** |
| **Dividend Aristocrat & `Div5Y`** (`dividend_years_paid_5y`, `dividend_aristocrat`) | `server/services/longitudinal.py` | NO | NO | **YES** (`Dividend Fortress` playbook in `trader_radar.py`) | NO | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **PARTIAL** |
| **Core Forensics** (`Altman Z''`, `Piotroski F`, `Sloan Accrual`) | `server/services/scoring.py` | NO | **YES** (`Quality` pillar) | **YES** (`calibration.py` Hold/Sell caps) | Indirect (via `safety_tier`) | Synced (`drivers_json`) & **Shown** | **FULLY WIRED** |
| **Phase 1–4 Forensics** (`Beneish M5`, `TATA Divergence`, `Value Trap`) | `server/services/math_utils.py` called in `recompute.py:460-520` | NO | NO | **YES** (caps `Buy` → `Hold`, `Safe` → `Caution`, `Stage 4` R:R block) | **NO** (`portfolio_optimizer.py` ignores `beneish_flag` / `value_trap_flag`) | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **PARTIAL** |
| **Qualitative Scan** (`report_qualitative_scans`) | `server/extraction/qualitative_scanner.py` | **PARTIAL** (passed to `compute_fair_value_and_risk`) | NO | **PARTIAL** (risk flags only; `49` rows in DB) | NO | Synced (`report_qualitative_scans`) & **Shown** in Cloud drawer | **PARTIAL** |
| **Trader Radar** (`Stage`, `Multi-Horizon RS`, `Risk-Adj RS`, `CLV/CMF Flow`, `VCP`, `Net R:R`) | `server/services/trader_radar.py` | NO | NO | **YES** (`Action`, `Playbooks`, `Target/R:R` blocks) | Screener filter/sort (`actionStatus`, `playbook`); **NOT** Optimizer | Synced (`scores` top-level cols) & **Shown** (except `cmf_10d`, `risk_adjusted_rs`) | **FULLY WIRED** *(except `cmf_10d`/`risk_adjusted_rs` hidden)* |
| **Risk & Liquidity Diagnostics** (`IVOL`, `MDD252d`, `Amihud ILLIQ`, `ZeroVol60d`) | `server/services/trader_radar.py` | NO | NO | **YES** (`Safe` → `Caution` on crash/IVOL, thin-trading flag) | **NO** (`portfolio_optimizer.py` ignores all 4) | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **PARTIAL** |
| **Dual Conviction Sub-Scores** (`investor_conviction_score`, `trader_setup_score`) | `server/services/calibration.py` called in `recompute.py:660` | NO | NO | NO (informational output) | **NO** (`0` refs in `screener.py` or `portfolio_optimizer.py`) | Synced in `drivers_json` / **Hidden (`0` UI refs)** | **ISOLATED** |
| **Macro Regime** (`macro_impact_score`, `macro_stance`, `delta_macro`) | `server/services/macro_regime.py` | NO | **YES** (bounded `composite` adjustment) | **YES** (`calibration.py` exemptions) | Partial (`enable_macro_overlay` in Optimizer) | Synced (`scores` top-level cols) & **Shown** | **FULLY WIRED** |

### Verdict Tally (13 Subsystems)
- **`FULLY WIRED`:** **`4`** (`5-Pillar Core`, `Fair Value & MoS%`, `Core Forensics`, `Macro Regime`, plus core `Trader Radar` — note: 4 strictly complete + 1 mostly complete with 2 hidden fields)
- **`PARTIAL`:** **`6`** (`5–10Y Longitudinal`, `Quarterly Inflection`, `Dividend Aristocrat`, `Phase 1–4 Forensics`, `Qualitative Scan`, `Risk & Liquidity Diagnostics`)
- **`ISOLATED`:** **`2`** (`CBSL Rf / Beta Ke / Bank Justified P/B / EY Spread`, `Dual Conviction Sub-Scores: investor_conviction_score & trader_setup_score`)

---

## 2. Exact Answers to All 7 Suspected Disconnections

### 2.1 Why didn't `fair_value` or `composite` move after adding `Ke`, `Bank Justified P/B`, and `5–10Y Longitudinal`?
- **Exact Execution Order (`recompute.py`):**
  1. `compute_stock_score()` (`scoring.py`) computes all 5 Pillars (`V`, `Q`, `G`, `M`, `L`) and `composite` **BEFORE** `_finalize_scored_record()` runs.
  2. `compute_fair_value_and_risk()` (`recompute.py:290`) computes `fair_value` and `mos_pct` **BEFORE** `longitudinal`, `raw_beta`, `cost_of_equity`, and `bank_justified_pb` are even calculated!
  3. Only *after* `composite` and `fair_value` are finalized does `_finalize_scored_record()` compute `Ke`, `bank_justified_pb`, `beneish_m5`, `value_trap_flag`, and `longitudinal` metrics — storing them in `drivers_json` and applying post-hoc rating/conviction caps.
- **Result:** `scoring.py` and `compute_fair_value_and_risk()` are completely blind to `Ke`, `Bank Justified P/B`, `5Y CAGRs`, `5Y CCR`, `GP/Assets`, `ROIIC`, and `Crisis Survival`.

### 2.2 Are `scoring.py` and `recompute.py` computing conflicting versions of Fair Value / Liquidity / Quality?
- **Duplicated Fair Value Call:** `server/routes/screener.py:124` **re-runs** `compute_fair_value_and_risk()`, `compute_institutional_factors()`, `compute_tech_confluence()`, and `compute_symbol_macro_impact()` on **every `GET /api/screener` HTTP request**, even though `recompute.py` already persisted `fair_value`, `mos_pct`, `macro_impact_score`, and `macro_stance` into `scores`. That risks subtle drift between live API responses and persisted `scores` / Supabase `cloud-web`.
- **Two Separate Quality Views:** `scoring.py` scores `Quality` using 1-year snapshot ratios + `Z''` + `F-score` + `Sloan`, while `recompute.py` separately applies `Beneish M5`, `TATA`, `Value Trap`, `5Y CCR`, `Stability`, and `Crisis Survival` into `investor_conviction_score`.

### 2.3 Why does `CINS.X0000` (`2025 Annual (Group)`) STILL show `Conf: Low`, `Safety: Caution`, `Inv: 45.0`, `Target: None`?
- **Smoking Gun Found in `data/cse-analyst.db` + `recompute.py`:**
  - In `reports`, `CINS.X0000` has **fresh valid filings**: `2025 Annual (period_end_date = 2025-12-31)` AND `2026 Q1–Q3 (period_end_date = 2026-09-30)`.
  - In `scores`, `CINS.X0000` now correctly displays `report_period_used = '2025 Annual (Group)'`.
  - **HOWEVER**, `usable_rep` passed into `_finalize_scored_record()` comes from `get_latest_usable_reports_map()` (`server/db/pipelines.py`). It had an older `period_end_date` / `fiscal_year` (e.g., `2021-12-31` or `2021`), AND `recompute.py` compared `if parsed_fy < eff_fy: eff_fy = parsed_fy` (`min()` instead of `max()`!) — **and** `2025-12-31` is `359` days old (NOT `> 540` days!), so `CINS.X0000` is a **false positive** from the stale guard taking the *oldest* fiscal year instead of the *actual* `report_period_used` year!

### 2.4 Portfolio Optimizer & Screener Ranking (`server/services/portfolio_optimizer.py`, `server/routes/screener.py`)
- **`portfolio_optimizer.py`:** Checked programmatically — **`0 / 9`** new institutional fields are referenced (`investor_conviction_score`, `trader_setup_score`, `ivol_annualized`, `amihud_illiq_60d`, `crisis_survival_score`, `beneish_flag`, `value_trap_flag`, `quarterly_deterioration_flag`, `dividend_aristocrat` are all `False`). It relies exclusively on legacy **`composite`** (`True`).
- **`screener.py`:** Supports filtering by `playbook` and `actionStatus`, and sorts by `composite` by default — does NOT expose `investor_conviction_score` or `trader_setup_score` sorting.

### 2.5 Why did all 18 stocks in `13_sample_stock_accuracy_audit.md` show `Qual = —`?
- **Schema Query Bug in Scratch Audit Script (NOT an empty DB):**
  - `report_qualitative_scans` has **`49` completed scans** (including `CINS.X0000`, `LFIN.N0000`, `LOFC.N0000`).
  - Its actual columns are `['id', 'report_id', 'ticker', 'scanned_at', 'provider_model', 'status', 'error_message', 'one_off_items_json', 'total_one_off_net_lkr', 'red_flags_json', 'catalysts_json', 'overall_risk_level', 'summary_short', 'updated_at', 'last_synced_at', 'sync_status']` — **no `report_period` column!**
  - The audit script selected `report_period` inside a `try ... except sqlite3.Error: pass`, silently swallowing the error and printing `Qual = —` for every stock.

### 2.6 Cloud Sync (`scripts/push_to_cloud.py` / `server/services/cloud_sync.py`)
- All new `ScoreDriversPayload` fields live inside `scores.drivers_json` (JSONB/JSON column), which `push_to_cloud.py` syncs verbatim in `scores`. **Zero Supabase schema migrations are required** for the new backend fields to survive cloud sync.

### 2.7 Frontend Visibility Gap (`src/` & `cloud-web/src/`)
- Programmatic grep across **all `.ts`/`.tsx` files** for **28** new Phase 1–7 backend metrics returned:
  - **`src/` (local PC app):** **`0 / 28` referenced**
  - **`cloud-web/src/`:** **`0 / 28` referenced**
- Every single institutional diagnostic (`investor_conviction_score`, `trader_setup_score`, `timeline_tier`, `revenue_cagr_5y`, `ccr_5y_cum`, `crisis_survival_score`, `dividend_aristocrat`, `q_np_yoy_pct`, `beneish_m5`, `value_trap_flag`, `bank_justified_pb`, `cost_of_equity`, `ivol_annualized`, `amihud_illiq_60d`, `zero_vol_ratio_60d`, `cmf_10d`, `risk_adjusted_rs`) is currently **invisible to users**.

---

## 3. Unified Computational Architecture Blueprint (3-Stage Plan)

### Stage 1 — Backend Computational Unification (`server/`)
1. **Fix `CINS.X0000` False-Positive Stale Guard (`recompute.py`):** Parse `eff_fy` from `sc.report_period_used` as the primary authority (NOT `min()` against an older `usable_rep`), and cross-check the actual matching report's `period_end_date`.
2. **Pre-Scoring Context Object (`recompute.py` → `scoring.py` & `pipelines.py`):**
   - Compute `longitudinal = compute_longitudinal_profile(...)`, `raw_beta`, `cost_of_equity`, and `bank_justified_pb` **once BEFORE** `compute_fair_value_and_risk()` and `compute_stock_score()` (keeping `scoring.py` backward-compatible via optional parameter so `test_scoring_parity.py` keeps passing untouched).
   - Feed `cost_of_equity` + `roe_normalized` directly into bank `fair_value`, and `normalized_eps_5y` into cyclical `fair_value`.
   - Feed `revenue_cagr_5y`, `gross_profit_to_assets`, `ccr_5y_cum`, `crisis_survival_score`, and `earnings_stability_score` into `Quality`/`Growth` pillars (bounded, zero double-counting).
3. **Remove Duplicate On-Read Recomputation in `screener.py`:** Serve persisted `scores.fair_value`, `scores.mos_pct`, `scores.macro_impact_score`, and `scores.macro_stance` directly from SQLite as the single source of truth.

### Stage 2 — Downstream Engine Integration (`server/routes/screener.py`, `server/services/portfolio_optimizer.py`)
1. **Portfolio Optimizer Risk & Trap Exclusions:** Automatically exclude or heavily penalize `beneish_flag`, `value_trap_flag`, `quarterly_deterioration_flag`, `zero_vol_ratio_60d > 0.35`, and `max_drawdown_252d >= 75%`.
2. **Optimizer & Screener Ranking:** Use `investor_conviction_score` (and `crisis_survival_score` tie-breaker) for long-term portfolios, and expose `sortBy=investor_conviction` / `sortBy=trader_setup` in `GET /api/screener`.

### Stage 3 — Clean Minimal UI Exposure (Local `src/` + `cloud-web/`)
1. **Keep the main Screener table uncluttered** — add only compact, scannable pills/chips where high-signal:
   - `Inv` / `Trd` dual badges inside the expanded row card (`CSE Trader Execution Card`).
   - Compact **5–10Y Timeline & Forensic Strip** inside the expanded drawer and Full Stock Report (`Timeline Tier`, `5Y Rev CAGR`, `5Y CCR`, `Crisis Score`, `Div5Y / Aristocrat`, `Q-YoY NP%`, `Ke / Bank Justified P/B`).
   - Semantic warning pills only when active (`Beneish`, `Value Trap`, `Q-Det`, `Stale >18m`).
