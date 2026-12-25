# 02 — Ratios & TTM Valuation Engine

## 1. Overview & Responsibility
- **Primary Source File:** `server/services/ratios.py` (605 lines).
- **Supporting Modules:** `server/db/pipelines.py`, `server/extraction/sector_rules.py` (`classify_sector_archetype`, `is_ratio_applicable`).
- **Key Entry Points:** `_has_leak_check(r)`, `_pick_effective_reports(reports)`, `_sum_col(rows, col)`, `_compute_row_for_company(...)`.
- **Database Side Effects:** Updates `computed_ratios` via `transaction()` and marks modified rows `sync_status = 'pending'`.

## 2. Techniques & Algorithms
- **Leak Exclusion Gate (`ratios.py:39-57`):** Excludes any report whose `extraction_checks_json` contains:
  - `q4_annual_leak`
  - `cumulative_ytd_leak`
  - `comparative_annual_leak`
  - `foreign_currency_usd`
- **Valid Report Selection (`ratios.py:60-124`):**
  1. Filters strictly to `status == 'valid'` AND `not _has_leak_check(r)`.
  2. Prefers `Group` level over `Company` when deduplicating `(fiscal_year, period)`.
  3. Uses **TTM** (sum of latest 4 distinct quarters) if `len(quarters) >= 4` AND the latest quarter is strictly newer than the latest Annual report; otherwise uses the latest Annual report.
- **Share Count Fallback Chain (`ratios.py:203-220`):** `bs_rep.shares_outstanding` → `company.quantity_issued` → most recent positive `shares_outstanding` across all reports → `merged_fundamentals.quantity_issued`.

## 3. Mathematical Equations & Formulas
- **Market Cap Fallback (`ratios.py:153-154`):**
  $$\text{MarketCap} = \text{LatestPrice} \times \text{QuantityIssued} \qquad (\text{if } \text{market\_cap} \text{ is NULL})$$
- **Strict TTM Column Sum (`ratios.py:127-133`):**
  $$\text{TTM}(c) = \begin{cases} \displaystyle\sum_{i=1}^{k} r_i[c] & \text{if } r_i[c] \neq \text{None } \forall i \\ \text{None} & \text{otherwise} \end{cases}$$
  Prevents partial-quarter understatement (never sums 3 out of 4 quarters).
- **Non-Finite Guard (`ratios.py:28-36`):** `_num(v)` converts to `float` and returns `None` if `not math.isfinite(f)`.

## 4. Step-by-Step Execution Trace
1. Fetch company metadata, `reports`, latest price, 52W high/low, and `merged_fundamentals`.
2. Call `_pick_effective_reports(reports)` → `(bs_rep, flow_reps, period_lbl)`.
3. If `bs_rep is None`, return row with all ratios `None` and reason `'no_verified_report'`.
4. Resolve share count using the 4-step fallback chain.
5. Compute valuation/profitability/leverage/yield ratios respecting `is_ratio_applicable(archetype, ratio)`.
6. Persist via `transaction()` with `sync_status = 'pending'`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[CONFIRMED] `LOW` (`ratios.py:44-46`):** `_has_leak_check` catches `except Exception:` silently when `extraction_checks_json` is malformed JSON `[IMPLICIT / AUDIT FLAG]`. Should log a warning with `report_id` so corrupt JSON never silently passes the leak gate.
- **[CONFIRMED] `MEDIUM` (`ratios.py:103-105`):** `_pick_effective_reports` accepts any 4 latest distinct quarters even if there is a multi-year gap (e.g., skipping 2 missing quarters `[2026 Q3, 2026 Q2, 2025 Q4, 2025 Q1]`) `[IMPLICIT / AUDIT FLAG]`. Add a contiguity check ensuring the 4 quarters span ≤ 13 months.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_sector_rules_and_ratios.py`, `tests/test_historical_unit_guardrail.py`, `tests/test_pipeline_sync_and_guards.py`.
- **Edge-case gaps:** Non-contiguous 4-quarter gap in `_pick_effective_reports`; corrupt JSON in `extraction_checks_json`; single-quarter fallback returning `flow_reps == []`.
