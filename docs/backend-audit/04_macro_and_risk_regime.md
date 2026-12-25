# 04 — Macro Regime & Sector Sensitivity

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/services/macro_regime.py` (1,577 lines) — Sector macro betas, regime snapshots, bounded rating adjustment (`apply_bounded_macro_rating_adjustment`, `compute_symbol_macro_impact`).
  - `server/services/macro_sources.py` — Official Sri Lanka macro indicators (CBSL policy rates, FX/LKR, inflation, fiscal/IMF/tax, political stability, tourism/commodities).
- **Upstream Callers:** `server/services/recompute.py` (`_finalize_scored_record`), `server/routes/macro_regime.py`.
- **Database Tables:** `macro_official_indicators`, `macro_regime_snapshots`, `scores` (macro columns updated via `ensure_scores_macro_columns`).

## 2. Techniques & Algorithms
- **6-Factor Sector Beta Matrix (`macro_regime.py:23-140`):** Maps canonical CSE sectors to sensitivity betas across:
  1. `interest_rates_cbsl`
  2. `fx_lkr_stability`
  3. `inflation_purchasing_power`
  4. `fiscal_imf_tax_policy`
  5. `political_stability`
  6. `external_tourism_commodities`
- **Inverse/Export Signs:** Exporting/FX-earning sectors carry negative `fx_lkr_stability` betas (e.g., `Consumer Services`: `-0.45`, `Materials`: `-0.25`, `Transportation`: `-0.35`), whereas import/rate-sensitive sectors carry positive betas (`Banks`: `+0.70` rates, `Real Estate`: `+0.80` rates, `Retailing`: `+0.80` inflation).
- **Thread Pool Evidence Fetching:** Imports `ThreadPoolExecutor` for concurrent official source checks.

## 3. Mathematical Equations & Formulas
- **Bounded Factor Impact (General Form):**
  $$M_{\text{sector}} = \operatorname{clamp}\!\left(\sum_{k=1}^{6} \beta_{\text{sector}, k} \cdot f_k,\; M_{\min},\; M_{\max}\right)$$
  Exact bounds are enforced by `apply_bounded_macro_rating_adjustment()` in `macro_regime.py` using `math_utils.clamp`.
- **Institutional Headwind Gate (`calibration.py:224-232`):**
  Triggers Hold cap when `macro_stance == 'Headwind'` OR `round(macro_impact_score) <= -12`, **unless** exempt (`safety_tier in ('Safe', 'Moderate')` AND `composite >= 70.0` AND `mos_pct >= 20.0`).

## 4. Step-by-Step Execution Trace
1. Load latest `macro_regime_snapshots` and official indicator values.
2. Normalize company sector via `normalize_sector_name()`.
3. Look up `SECTOR_MACRO_BETAS[sector]`, falling back to `DEFAULT_SECTOR_MACRO_BETAS`.
4. Compute `macro_impact_score`, `macro_stance` (`Tailwind` / `Neutral` / `Headwind`), and human-readable `macro_drivers`.
5. Feed into `apply_institutional_rating_gates()`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[CONFIRMED] `MEDIUM` (`macro_sources.py` — 12 broad `except Exception:` blocks):** High density of broad exception catches during external scraping/HTTP fetches can mask upstream schema changes or API outages `[IMPLICIT / AUDIT FLAG]`.
- **[CONFIRMED] `LOW` (`macro_regime.py`):** 1,577-line module combines HTTP scraping, LLM synthesis, DB persistence, and beta scoring — candidate for splitting into `macro_betas.py`, `macro_fetch.py`, and `macro_service.py`.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_settings_and_macro_parity.py`.
- **Edge-case gaps:** Unknown sector fallback to `DEFAULT_SECTOR_MACRO_BETAS`; negative FX beta sign behavior during LKR depreciation; stale macro snapshot age warning.
