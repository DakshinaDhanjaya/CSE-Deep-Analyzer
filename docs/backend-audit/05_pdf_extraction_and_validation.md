# 05 — Deterministic PDF Extraction & SLFRS Validation

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/extraction/pipeline.py` — Main deterministic orchestration.
  - `server/extraction/validate.py` (599 lines) — SLFRS accounting identity & sanity suite (`run_validation_suite`).
  - `server/extraction/units.py` — Unit multiplier detection (`1`, `1,000`, `1,000,000`) and currency checks.
  - `server/extraction/term_library.py` — Canonical SLFRS label aliases and noise filter (`is_non_review_noise_label`).
  - `server/extraction/locate.py`, `table_extract.py`, `columns.py`, `period.py`, `classify.py`, `tier2_fallback.py`, `sector_rules.py`, `verify_sheet.py`.
- **Database Tables:** `reports`, `unmapped_labels`, `extraction_cache`, `unit_audit`.

## 2. Techniques & Algorithms
- **3-Tier Extraction Architecture:**
  1. Tier 1: Deterministic PyMuPDF / table column parsing with `term_library.py` alias matching.
  2. Tier 2: `tier2_fallback.py` (pdfplumber fallback when Tier 1 misses statements/fields).
  3. Tier 3: AI vision/text extraction (`tier3_ai.py` + `tier3_verifier.py`).
- **Provenance Level Guard (`validate.py:78-100`):** Compares each key audit field's `period_role` (`group_current` vs `company_current`) against expected report level; flags `level_mismatch` if mixed.
- **Noise Suppression (`term_library.py`):** Excludes annualised EPS/DPS memo rows, OCR-mangled headers, long prose/notes, governance metadata, and CF reconciliation lines from Guided Review.

## 3. Mathematical Equations & Formulas
- **Numeric Closeness Tolerance (`validate.py:19-21`):**
  $$|a - b| \le \max\!\left(2.5 \cdot u,\; 0.005 \cdot \max(|a|, |b|, 1.0)\right)$$
  where $u$ is `unit_multiplier` (`1`, `1000`, or `1000000`).
- **SLFRS Sanity Rules (`validate.py:106-160`):**
  - Foreign currency: flags `foreign_currency_usd` (or `foreign_currency`) if `currency` not in `('', 'LKR', 'RS', 'RS.')`.
  - Total assets positivity & note-number guard: flags `sign_and_range_sanity` if `TA <= 0`, OR `0 < TA < 1,000,000` when `shares >= 10,000` (or unknown).
  - Non-negative revenue: flags if `revenue < 0`.
  - Gross profit cap (non-financials): flags `gross_profit_exceeds_revenue` if $\text{GP} > 1.01 \cdot \text{Rev}$.
  - Mixed IS/BS scale guard: flags `mixed_scale_detected` if $|\text{Profit}| > 2.0 \cdot \text{TA}$.

## 4. Step-by-Step Execution Trace
1. Locate statement pages (`locate.py`) and classify reporting period/level (`period.py`, `classify.py`).
2. Extract table rows (`table_extract.py`) and detect unit multiplier/currency (`units.py`).
3. Map verbatim labels to canonical fields (`term_library.py`, `aliases.py`).
4. Run `run_validation_suite()` → emits `ValidationIssue[]` and `ValidatorInputs`.
5. Clean reports become `status = 'valid'`; reports with critical/high issues are held as `needs_review`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[CONFIRMED] `LOW` (`validate.py:45`):** `mult = int(unit_multiplier or 1)` is safe because line 68 also flags `unit_mismatch` when `unit_multiplier is None`.
- **[CONFIRMED] `MEDIUM` (`server/extraction/term_library.py`):** Large static alias dictionaries require ongoing regression tests whenever new SLFRS wording or bank/insurance disclosures appear.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_adaptive_extraction.py`, `tests/test_extraction_requirements.py`, `tests/test_golden_dialog_q1_2026.py`, `tests/test_highlights_aliases.py`, `tests/test_label_review.py`, `tests/test_sector_rules_and_ratios.py`.
- **Edge-case gaps:** Multi-currency notes with USD parent and LKR subsidiary; bank PDFs reporting `Net Interest Income` without a `gross_profit` line.
