# 14 — Complete Read-Only PDF Extraction & Free-AI Diagnostic

- **Mode:** Strictly read-only (`data/cse-analyst.db` opened with `?mode=ro`, zero code/DB edits, zero network/API calls).
- **Total `reports` Rows:** `5698` (`valid`: `5044`, non-valid: `654`)
- **Total Extracted Financial Columns (`reports` excluding metadata):** `46`

## 1. Extraction Pipeline & Free-Provider Architecture Map (`server/extraction/`)

### 1.1 Exact Target Schema (`reports` financial columns = `46`)
- **Income Statement:** `revenue`, `cost_of_sales`, `gross_profit`, `ebit`, `results_from_operating_activities`, `finance_income`, `interest_expense`, `profit_before_tax`, `income_tax_expense`, `net_profit`, `profit_attributable_to_parent`, `net_interest_income`, `impairment_charges`, `fair_value_gains`
- **Balance Sheet:** `total_assets`, `current_assets`, `cash_at_end`, `inventories`, `trade_receivables`, `total_equity`, `equity_attributable_to_parent`, `non_controlling_interest`, `retained_earnings`, `stated_capital`, `total_liabilities`, `current_liabilities`, `non_current_liabilities`, `short_term_debt`, `long_term_debt`, `lease_liabilities`, `total_debt`, `npl_ratio`, `capital_adequacy_ratio`
- **Cash Flow:** `operating_cash_flow`, `investing_cash_flow`, `financing_cash_flow`, `capex`, `free_cash_flow`, `depreciation_amortization`, `dividends_paid`
- **Per-Share / Dividends:** `eps`, `eps_diluted`, `dividends_per_share`, `shares_outstanding`
- **All Exact Non-Meta Columns (46):** `revenue, net_profit, total_assets, total_liabilities, total_equity, eps, operating_cash_flow, cash_at_end, current_assets, current_liabilities, long_term_debt, interest_expense, ebit, retained_earnings, dividends_per_share, shares_outstanding, gross_profit, eps_diluted, profit_attributable_to_parent, results_from_operating_activities, profit_before_tax, investing_cash_flow, financing_cash_flow, capex, free_cash_flow, non_current_liabilities, net_interest_income, npl_ratio, capital_adequacy_ratio, llm_assisted, cost_of_sales, income_tax_expense, finance_income, equity_attributable_to_parent, non_controlling_interest, stated_capital, short_term_debt, lease_liabilities, total_debt, depreciation_amortization, fair_value_gains, inventories, trade_receivables, dividends_paid, impairment_charges, last_synced_at`
- **Note:** `tier3_ai.py` (`TIER3_FIELD_NAMES`) explicitly requests **41** fields in its JSON prompt (omits `free_cash_flow` which is derived, `results_from_operating_activities` mapped from `ebit`, and `shares_outstanding` taken from `companies.quantity_issued`).

### 1.2 Current Tier Flow & Stop Conditions
- **Tier 1 (`Rule` / `pipeline.py`):** Runs `locate_statements()` → `table_extract.py` → `columns.py` → `aliases.py` → `units.py` → `validate.py`. **Critical Gap:** As long as `validation_issues` has zero `severity == "error"` items (i.e. required core fields pass), Tier 1 marks the report **`valid` / `auto_verified`** and **never calls Tier 2 or Tier 3** — even when secondary fields like `dividends_paid`, `capex`, `depreciation_amortization`, `trade_receivables`, `inventories`, or `total_debt` are `NULL`!
- **Tier 2 (`tier2_fallback.py` / `pdfplumber`):** Only triggered inside `pipeline.py` when PyMuPDF fails to extract table rows for a statement page.
- **Tier 3 (`tier3_ai.py` + `tier3_verifier.py`):** Only invoked for `needs_review` / missing / unlinked reports (AI Recovery Runner).

### 1.3 Current `locate.py` Page Coverage
- **Searches for:** `financial_position` (Balance Sheet), `comprehensive_income` (Income Statement / P&L), and `cash_flows` (Cash Flow Statement), plus `eps_score` bonus on P&L pages.
- **Explicitly REJECTS (`REJECT_TOP_RE`):** **`Statement of Changes in Equity`** (where `dividends_paid` and share issues often appear!), **`Notes to the Financial Statements`** (where `dividends_per_share`, `depreciation`, `capex`, `borrowings/debt`, `receivables`, `inventories`, and `shares_outstanding` live!), `Segmental Information`, `Investor Information`, `Five Year Summary`, and `US$` pages.

### 1.4 Current `tier3_ai.py` Mechanics & Free Model Pool (`key_pool.py`)
- **Payload Mode:** Hybrid — sends compacted **plain text** (budgeted `9,500` chars standard / `22,000` chars large across `[INCOME STATEMENT]`, `[BALANCE SHEET]`, `[CASH FLOW STATEMENT]`) for digital PDFs, and renders **160 DPI grayscale PNG images** (`page_images`) for scanned / low-text (`< 500` chars) pages or when `force_vision=True`.
- **Prompt Strategy:** Single unified prompt requesting all **41** `TIER3_FIELD_NAMES` at once. Pass 2 (`extract_missing_fields_pass2`) only triggers when `1–2` **required** fields are missing and core statements succeeded (does NOT chase missing optional fields like `dividends_paid` or `capex`).
- **Free Provider/Model Split (`tier3_ai.py` / `key_pool.py`):**
  - **Gemini (Vision + Text):** `gemini-3.1-flash-lite` (1,000 RPD), `gemini-2.5-flash-lite` (1,000 RPD), `gemini-2.5-flash` (250 RPD), `gemma-3-27b-it` (14,400 RPD).
  - **Groq (Text-Only):** `openai/gpt-oss-120b` (1,000 RPD), `openai/gpt-oss-20b` (1,000 RPD), `qwen/qwen3.8-27b` (1,000 RPD). *(Note: `key_pool.py` `FREE_MODELS_BY_PROVIDER` lists `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `qwen/qwen3-32b` while `DEPRECATED_MODEL_MAP` migrates `llama-3.3-70b-versatile` → `openai/gpt-oss-120b`.)*
  - **OpenRouter (Mixed/Free):** `openrouter/free` (50 RPD), `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`, `z-ai/glm-5.3:free`.
  - **Other Free Keys Supported in `key_pool.py`:** `cerebras` (`llama-3.3-70b`, `llama3.1-8b`), `mistral` (`mistral-small-latest`, `open-mistral-nemo`), `sambanova` (`Meta-Llama-3.3-70B-Instruct`, `Meta-Llama-3.1-8B-Instruct`).

### 1.5 Current `tier3_verifier.py` Verification Gates
1. **Gate 1 (`gate1_verbatim_grounding`):** Checks `raw_verbatim` token appears in extracted page text (skipped for image-only PDFs). Checks **8 core fields only** (`revenue`, `net_interest_income`, `net_profit`, `eps_basic`, `total_assets`, `total_equity`, `total_liabilities`, `operating_cash_flow`). Non-core fields (`dividends_paid`, `capex`, etc.) are **not** verbatim-grounded!
2. **Gate 2 (`gate4_group_first`):** Rejects `Company` payload when `Group` / `consolidated` exists on page. Has **1-shot retry** (`group_only_override=True`).
3. **Gate 3 (`verify_units_with_anchors`):** Cross-checks extracted `unit_multiplier` against `market_cap`, `quantity_issued`, and `last_price` anchors (blocks on `unit_mismatch` or scale disagreement).
4. **Gate 4 (Required Fields + Pass 2 Gap-Fill + Vision Fallback):** Requires all 7 core fields after deterministic derivations (`apply_deterministic_derivations`). If 1–2 missing, runs `extract_missing_fields_pass2` once; if still missing on text PDF, retries once with `force_vision=True`.
5. **Gate 5 (`run_validation_suite` Accounting Math):** Balance sheet identity, period/leak checks, and `payload.validation_warnings` hard gate (forces `needs_review` if any warning is non-empty).
- **Self-Repair Loop:** No general accounting-error self-repair prompt (only Group-first retry, 1–2 missing required field Pass 2, and Vision fallback).

## 2. Per-Field Fill Rate Matrix (`reports WHERE status = 'valid'`)

### Table 2A — Fill Rate by Sector Archetype & Period (Sorted Lowest → Highest)

| Field | Overall % | Non-Fin Annual | Non-Fin Qtr | Fin Annual | Fin Qtr |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `npl_ratio` | 3.4% | 0/1217 (0.0%) | 0/2125 (0.0%) | 84/460 (18.3%) | 89/1242 (7.2%) |
| `dividends_per_share` | 3.5% | 120/1217 (9.9%) | 15/2125 (0.7%) | 41/460 (8.9%) | 2/1242 (0.2%) |
| `capital_adequacy_ratio` | 5.8% | 0/1217 (0.0%) | 0/2125 (0.0%) | 87/460 (18.9%) | 207/1242 (16.7%) |
| `eps_diluted` | 9.1% | 111/1217 (9.1%) | 96/2125 (4.5%) | 69/460 (15.0%) | 183/1242 (14.7%) |
| `fair_value_gains` | 12.0% | 325/1217 (26.7%) | 185/2125 (8.7%) | 41/460 (8.9%) | 56/1242 (4.5%) |
| `impairment_charges` | 13.5% | 23/1217 (1.9%) | 26/2125 (1.2%) | 175/460 (38.0%) | 459/1242 (37.0%) |
| `lease_liabilities` | 20.2% | 332/1217 (27.3%) | 585/2125 (27.5%) | 24/460 (5.2%) | 77/1242 (6.2%) |
| `net_interest_income` | 27.6% | 47/1217 (3.9%) | 81/2125 (3.8%) | 348/460 (75.7%) | 915/1242 (73.7%) |
| `long_term_debt` | 35.0% | 694/1217 (57.0%) | 992/2125 (46.7%) | 26/460 (5.7%) | 51/1242 (4.1%) |
| `dividends_paid` | 38.1% | 569/1217 (46.8%) | 743/2125 (35.0%) | 201/460 (43.7%) | 410/1242 (33.0%) |
| `non_controlling_interest` | 53.9% | 675/1217 (55.5%) | 1308/2125 (61.6%) | 196/460 (42.6%) | 541/1242 (43.6%) |
| `short_term_debt` | 54.3% | 796/1217 (65.4%) | 1417/2125 (66.7%) | 125/460 (27.2%) | 400/1242 (32.2%) |
| `equity_attributable_to_parent` | 55.4% | 732/1217 (60.1%) | 1323/2125 (62.3%) | 199/460 (43.3%) | 541/1242 (43.6%) |
| `depreciation_amortization` | 58.9% | 783/1217 (64.3%) | 1471/2125 (69.2%) | 211/460 (45.9%) | 507/1242 (40.8%) |
| `shares_outstanding` | 59.2% | 852/1217 (70.0%) | 1163/2125 (54.7%) | 286/460 (62.2%) | 687/1242 (55.3%) |
| `profit_attributable_to_parent` | 60.1% | 790/1217 (64.9%) | 1345/2125 (63.3%) | 242/460 (52.6%) | 655/1242 (52.7%) |
| `inventories` | 62.3% | 1104/1217 (90.7%) | 1896/2125 (89.2%) | 45/460 (9.8%) | 96/1242 (7.7%) |
| `free_cash_flow` | 62.3% | 863/1217 (70.9%) | 1216/2125 (57.2%) | 291/460 (63.3%) | 773/1242 (62.2%) |
| `capex` | 62.4% | 863/1217 (70.9%) | 1217/2125 (57.3%) | 292/460 (63.5%) | 773/1242 (62.2%) |
| `total_debt` | 64.1% | 1037/1217 (85.2%) | 1635/2125 (76.9%) | 133/460 (28.9%) | 427/1242 (34.4%) |
| `cost_of_sales` | 64.8% | 1132/1217 (93.0%) | 2009/2125 (94.5%) | 34/460 (7.4%) | 94/1242 (7.6%) |
| `gross_profit` | 65.3% | 1153/1217 (94.7%) | 2013/2125 (94.7%) | 35/460 (7.6%) | 94/1242 (7.6%) |
| `trade_receivables` | 68.2% | 1155/1217 (94.9%) | 1999/2125 (94.1%) | 78/460 (17.0%) | 206/1242 (16.6%) |
| `current_assets` | 72.0% | 1193/1217 (98.0%) | 2091/2125 (98.4%) | 84/460 (18.3%) | 262/1242 (21.1%) |
| `finance_income` | 72.9% | 1044/1217 (85.8%) | 1483/2125 (69.8%) | 322/460 (70.0%) | 827/1242 (66.6%) |
| `cash_at_end` | 78.1% | 1135/1217 (93.3%) | 2035/2125 (95.8%) | 177/460 (38.5%) | 592/1242 (47.7%) |
| `interest_expense` | 79.7% | 1080/1217 (88.7%) | 1579/2125 (74.3%) | 371/460 (80.7%) | 990/1242 (79.7%) |
| `results_from_operating_activities` | 80.4% | 911/1217 (74.9%) | 1765/2125 (83.1%) | 340/460 (73.9%) | 1038/1242 (83.6%) |
| `non_current_liabilities` | 80.5% | 1149/1217 (94.4%) | 2092/2125 (98.4%) | 175/460 (38.0%) | 644/1242 (51.9%) |
| `current_liabilities` | 82.5% | 1199/1217 (98.5%) | 2094/2125 (98.5%) | 223/460 (48.5%) | 644/1242 (51.9%) |
| `financing_cash_flow` | 83.5% | 1006/1217 (82.7%) | 1792/2125 (84.3%) | 362/460 (78.7%) | 1053/1242 (84.8%) |
| `income_tax_expense` | 85.1% | 1096/1217 (90.1%) | 1717/2125 (80.8%) | 403/460 (87.6%) | 1078/1242 (86.8%) |
| `investing_cash_flow` | 88.3% | 1039/1217 (85.4%) | 1958/2125 (92.1%) | 373/460 (81.1%) | 1084/1242 (87.3%) |
| `stated_capital` | 90.5% | 1150/1217 (94.5%) | 1971/2125 (92.8%) | 386/460 (83.9%) | 1059/1242 (85.3%) |
| `ebit` | 91.1% | 1129/1217 (92.8%) | 1969/2125 (92.7%) | 409/460 (88.9%) | 1090/1242 (87.8%) |
| `profit_before_tax` | 91.7% | 1070/1217 (87.9%) | 1992/2125 (93.7%) | 404/460 (87.8%) | 1161/1242 (93.5%) |
| `retained_earnings` | 92.9% | 1158/1217 (95.2%) | 2020/2125 (95.1%) | 410/460 (89.1%) | 1096/1242 (88.2%) |
| `revenue` | 99.0% | 1217/1217 (100.0%) | 2122/2125 (99.9%) | 451/460 (98.0%) | 1205/1242 (97.0%) |
| `eps` | 99.7% | 1216/1217 (99.9%) | 2122/2125 (99.9%) | 460/460 (100.0%) | 1230/1242 (99.0%) |
| `operating_cash_flow` | 99.9% | 1217/1217 (100.0%) | 2120/2125 (99.8%) | 459/460 (99.8%) | 1242/1242 (100.0%) |
| `net_profit` | 99.9% | 1217/1217 (100.0%) | 2122/2125 (99.9%) | 460/460 (100.0%) | 1241/1242 (99.9%) |
| `total_assets` | 100.0% | 1217/1217 (100.0%) | 2125/2125 (100.0%) | 460/460 (100.0%) | 1242/1242 (100.0%) |
| `total_liabilities` | 100.0% | 1217/1217 (100.0%) | 2125/2125 (100.0%) | 460/460 (100.0%) | 1242/1242 (100.0%) |
| `total_equity` | 100.0% | 1217/1217 (100.0%) | 2125/2125 (100.0%) | 460/460 (100.0%) | 1242/1242 (100.0%) |
| `llm_assisted` | 100.0% | 1217/1217 (100.0%) | 2125/2125 (100.0%) | 460/460 (100.0%) | 1242/1242 (100.0%) |
| `last_synced_at` | 100.0% | 1217/1217 (100.0%) | 2125/2125 (100.0%) | 460/460 (100.0%) | 1242/1242 (100.0%) |

### Table 2B — Critical 15 Lowest-Fill Fields by `extraction_method`

| Field | Rule (n=2712) | Tier2 (n=16) | AI-Verified (n=2316) | manual (n=0) |
| :--- | ---: | ---: | ---: | ---: |
| `dividends_paid` | 896/2712 (33.0%) | 4/16 (25.0%) | 1023/2316 (44.2%) | — |
| `dividends_per_share` | 165/2712 (6.1%) | 2/16 (12.5%) | 11/2316 (0.5%) | — |
| `shares_outstanding` | 2662/2712 (98.2%) | 14/16 (87.5%) | 312/2316 (13.5%) | — |
| `capex` | 1719/2712 (63.4%) | 10/16 (62.5%) | 1416/2316 (61.1%) | — |
| `depreciation_amortization` | 1391/2712 (51.3%) | 11/16 (68.8%) | 1570/2316 (67.8%) | — |
| `trade_receivables` | 1793/2712 (66.1%) | 9/16 (56.2%) | 1636/2316 (70.6%) | — |
| `inventories` | 1714/2712 (63.2%) | 6/16 (37.5%) | 1421/2316 (61.4%) | — |
| `cash_at_end` | 1806/2712 (66.6%) | 9/16 (56.2%) | 2124/2316 (91.7%) | — |
| `total_debt` | 1824/2712 (67.3%) | 4/16 (25.0%) | 1404/2316 (60.6%) | — |
| `operating_cash_flow` | 2706/2712 (99.8%) | 16/16 (100.0%) | 2316/2316 (100.0%) | — |
| `gross_profit` | 1732/2712 (63.9%) | 7/16 (43.8%) | 1556/2316 (67.2%) | — |
| `ebit` | 2525/2712 (93.1%) | 13/16 (81.2%) | 2059/2316 (88.9%) | — |
| `interest_expense` | 2318/2712 (85.5%) | 11/16 (68.8%) | 1691/2316 (73.0%) | — |
| `fair_value_gains` | 353/2712 (13.0%) | 7/16 (43.8%) | 247/2316 (10.7%) | — |
| `retained_earnings` | 2491/2712 (91.9%) | 15/16 (93.8%) | 2178/2316 (94.0%) | — |

## 3. Failure, Exclusion & Unextracted PDF Breakdown

### 3.1 `reports` by `(status, extraction_method)`

| Status | Method | Count |
| :--- | :--- | ---: |
| `valid` | `Rule` | 2712 |
| `valid` | `AI-Verified` | 2316 |
| `needs_review` | `Rule` | 594 |
| `needs_review` | `AI-Verified` | 44 |
| `needs_review` | `Tier2` | 16 |
| `valid` | `Tier2` | 16 |

### 3.2 `download_items` by `extraction_status`

| `extraction_status` | Count |
| :--- | ---: |
| `needs_review` | 4243 |
| `NULL` | 2738 |
| `auto_verified` | 1491 |

### 3.3 Top 15 Failure / Rejection Reasons (`n = 657` non-valid or leak-flagged reports)

| Rank | Code | Count | % of Flagged |
| ---: | :--- | ---: | ---: |
| 1 | `alias_not_found` | 377 | 57.4% |
| 2 | `tier3_gate_rejection` | 362 | 55.1% |
| 3 | `eps_consistency_mismatch` | 134 | 20.4% |
| 4 | `derived_component` | 117 | 17.8% |
| 5 | `component_sum_mismatch` | 99 | 15.1% |
| 6 | `statement_not_found` | 99 | 15.1% |
| 7 | `comparative_mismatch` | 50 | 7.6% |
| 8 | `q_sum_vs_annual_mismatch` | 48 | 7.3% |
| 9 | `unit_mismatch` | 47 | 7.2% |
| 10 | `scanned_pdf_unsupported` | 46 | 7.0% |
| 11 | `tier3_extraction_method` | 44 | 6.7% |
| 12 | `pre_split_eps_mismatch` | 40 | 6.1% |
| 13 | `period_column_ambiguous` | 37 | 5.6% |
| 14 | `gp_gt_revenue` | 26 | 4.0% |
| 15 | `balance_sheet_imbalance` | 23 | 3.5% |

### 3.4 Top 30 Most Frequent `unmapped_labels` (Zero-API Deterministic Alias Opportunities)

| Rank | Label | Count | Sample Symbols |
| ---: | :--- | ---: | :--- |
| 1 | `Trade and other payables` | 604 | `ABAN.N0000,ACL.N0000,AEL.N0000,AFS.N0000` |
| 2 | `Other income` | 469 | `ACL.N0000,AEL.N0000,AGST.X0000,AHUN.N0000` |
| 3 | `Trade and Other Payables` | 412 | `JETS.N0000,ACME.N0000,AGPL.N0000,AHPL.N0000` |
| 4 | `Interest paid` | 354 | `AAF.N0000,ABAN.N0000,ACL.N0000,AGAL.N0000` |
| 5 | `Other Income` | 344 | `ABAN.N0000,ACME.N0000,AGAL.N0000,AGPL.N0000` |
| 6 | `Income tax paid` | 339 | `AAF.N0000,ABAN.N0000,AEL.N0000,AFS.N0000` |
| 7 | `Operating profit before working capital changes` | 331 | `AAF.N0000,AEL.N0000,AGST.X0000,AHUN.N0000` |
| 8 | `Interest received` | 320 | `ACL.N0000,AHUN.N0000,APLA.N0000,ASCO.N0000` |
| 9 | `Income Tax Paid` | 303 | `ABL.N0000,AHPL.N0000,AMSL.N0000,ASIR.N0000` |
| 10 | `Investments in subsidiaries` | 288 | `AEL.N0000,AGST.X0000,AHUN.N0000,ALLI.N0000` |
| 11 | `Interest Received` | 285 | `JETS.N0000,ACME.N0000,AGPL.N0000,ALHP.N0000` |
| 12 | `Interest Paid` | 282 | `AAIC.N0000,ACME.N0000,AGPL.N0000,AHPL.N0000` |
| 13 | `Lease liability` | 281 | `AAF.N0000,ACL.N0000,AGST.X0000,BIL.N0000` |
| 14 | `Lease Liability` | 266 | `AGAL.N0000,AGST.X0000,ALLI.N0000,AMSL.N0000` |
| 15 | `Cash generated from operations` | 265 | `ACL.N0000,AGAL.N0000,AHPL.N0000,AHUN.N0000` |
| 16 | `Investment property` | 263 | `AAF.N0000,ABAN.N0000,ACL.N0000,AEL.N0000` |
| 17 | `Right-of-use assets` | 259 | `AAF.N0000,ACL.N0000,AEL.N0000,AHUN.N0000` |
| 18 | `Interest Income` | 254 | `ABAN.N0000,ACME.N0000,AFS.N0000,ALHP.N0000` |
| 19 | `Gratuity paid` | 254 | `AAF.N0000,AAIC.N0000,ABAN.N0000,ACME.N0000` |
| 20 | `Revaluation Reserve` | 248 | `ABL.N0000,ACME.N0000,AGPL.N0000,ALHP.N0000` |
| 21 | `Income Tax Payable` | 241 | `AGPL.N0000,AMSL.N0000,ASIR.N0000,ASIY.N0000` |
| 22 | `Dividend Income` | 240 | `APLA.N0000,ASIR.N0000,BRWN.N0000,CALH.N0000` |
| 23 | `Investment Property` | 224 | `AAF.N0000,AHPL.N0000,AMSL.N0000,ASIY.N0000` |
| 24 | `Gratuity Paid` | 221 | `ALHP.N0000,ATL.N0000,BERU.N0000,BLUE.X0000` |
| 25 | `Cash and cash equivalents` | 220 | `AAF.N0000,AAIC.N0000,ALLI.N0000,BUKI.N0000` |
| 26 | `Retirement benefit obligations` | 218 | `AAF.N0000,AGAL.N0000,ALLI.N0000,BIL.N0000` |
| 27 | `Finance Income` | 217 | `AMSL.N0000,ASIR.N0000,ASIY.N0000,BRWN.N0000` |
| 28 | `Amounts due from related parties` | 214 | `ABAN.N0000,AEL.N0000,AHPL.N0000,ASCO.N0000` |
| 29 | `Right of use assets` | 210 | `AAIC.N0000,ABAN.N0000,ACL.N0000,AEL.N0000` |
| 30 | `Dividend received` | 209 | `ACL.N0000,ALLI.N0000,APLA.N0000,ASCO.N0000` |

## 4. Local PDF Format & Real Case-Study Inspection

### 4.1 30-PDF Sample Format Classification

- **Digital Text PDF:** `30`
- **Scanned / Image-Only:** `0`
- **Missing on Disk:** `0`
- **Corrupt / Unreadable:** `0`

| Symbol | Source | Classification | Pages | Sampled Chars | File |
| :--- | :--- | :--- | ---: | ---: | :--- |
| `SUN.N0000` | `reports:needs_review` | Digital Text PDF | 21 | 48,134 | `2026-09-30_Q2.pdf` |
| `ACL.N0000` | `reports:needs_review` | Digital Text PDF | 10 | 14,825 | `2025-06-30_Q1.pdf` |
| `ACME.N0000` | `reports:needs_review` | Digital Text PDF | 10 | 18,459 | `2026-03-31_Q1.pdf` |
| `ACME.N0000` | `reports:needs_review` | Digital Text PDF | 111 | 52,451 | `2024-12-31_Annual.pdf` |
| `AGST.X0000` | `reports:needs_review` | Digital Text PDF | 12 | 15,564 | `2025-06-30_Q2.pdf` |
| `AGST.X0000` | `reports:needs_review` | Digital Text PDF | 12 | 16,279 | `2025-03-31_Q1.pdf` |
| `AHPL.N0000` | `reports:needs_review` | Digital Text PDF | 240 | 60,700 | `2024-12-31_Annual.pdf` |
| `AHUN.N0000` | `reports:needs_review` | Digital Text PDF | 16 | 21,334 | `2026-03-31_Q1.pdf` |
| `AHUN.N0000` | `reports:needs_review` | Digital Text PDF | 14 | 18,762 | `2025-06-30_Q2.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 12,866 | `2026-09-30_Q3.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 10,577 | `2025-12-31_Q4.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 9,756 | `2025-06-30_Q2.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 14,050 | `2025-03-31_Q1.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 13,147 | `2024-12-31_Q4.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 12,941 | `2024-09-30_Q3.pdf` |
| `ALHP.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 9,641 | `2024-06-30_Q2.pdf` |
| `AMSL.N0000` | `reports:needs_review` | Digital Text PDF | 12 | 21,296 | `2026-03-31_Q1.pdf` |
| `AMSL.N0000` | `reports:needs_review` | Digital Text PDF | 11 | 20,096 | `2024-09-30_Q3.pdf` |
| `APLA.N0000` | `reports:needs_review` | Digital Text PDF | 6 | 11,189 | `2024-06-30_Q2.pdf` |
| `APLA.N0000` | `reports:needs_review` | Digital Text PDF | 6 | 10,199 | `2023-06-30_Q2.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 152 | 45,213 | `2026-03-31_Annual.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 18 | 27,090 | `2025-12-31_Q4.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 12 | 15,822 | `2025-09-30_Q3.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 133 | 48,585 | `2025-03-31_Annual_amended.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 13 | 17,796 | `2025-03-31_Q1.pdf` |
| `ASCO.N0000` | `reports:needs_review` | Digital Text PDF | 134 | 40,466 | `2024-12-31_Annual.pdf` |
| `ASIR.N0000` | `reports:needs_review` | Digital Text PDF | 12 | 23,682 | `2026-03-31_Q1.pdf` |
| `ASIR.N0000` | `reports:needs_review` | Digital Text PDF | 9 | 19,529 | `2024-06-30_Q2.pdf` |
| `ASIY.N0000` | `reports:needs_review` | Digital Text PDF | 10 | 20,110 | `2025-03-31_Q1.pdf` |
| `ATL.N0000` | `reports:needs_review` | Digital Text PDF | 14 | 33,983 | `2025-09-30_Q3.pdf` |

### 4.2 Case Studies (`CINS`, `HNB`, `DIPD`, `AEL`, `ALLI`)

#### `CINS.N0000`
- **Reports (2021–2027):** `11` rows
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2024 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2023 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2023 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1215326000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2023 Q3 (Group)` | status=`valid` / `auto_verified` | div=`-1215326000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2023 Q4 (Group)` | status=`valid` / `auto_verified` | div=`1288310000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2022 Q1 (Group)` | status=`valid` / `auto_verified` | div=`-25730000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2022 Q2 (Group)` | status=`needs_review` / `needs_review` | div=`-1135138000.0` | dps=`None` | sh=`26414480.0` | errs=`['alias_not_found', 'period_column_ambiguous', 'profit_attribution_mismatch']`
  - `FY2022 Q3 (Group)` | status=`valid` / `auto_verified` | div=`-1135138000.0` | dps=`None` | sh=`None` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2017` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2018` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report as at 31.12.2020` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`skipped` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`done` | ext=`None` | exists=`True`
  - `Interim Financial Statements as of 31.03.2022` | dl=`done` | ext=`needs_review` | exists=`True`

#### `CINS.X0000`
- **Reports (2021–2027):** `20` rows
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2026 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1347137000.0` | dps=`None` | sh=`26414480.0` | errs=`['profit_attribution_mismatch']`
  - `FY2026 Q3 (Group)` | status=`valid` / `auto_verified` | div=`-1347137000.0` | dps=`None` | sh=`26414480.0` | errs=`['profit_attribution_mismatch', 'comparative_mismatch']`
  - `FY2025 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2025 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1348431000.0` | dps=`None` | sh=`26414480.0` | errs=`['profit_attribution_mismatch']`
  - `FY2025 Q3 (Group)` | status=`valid` / `auto_verified` | div=`1348431000.0` | dps=`None` | sh=`6414480.0` | errs=`[]`
  - `FY2025 Q4 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`6414480.0` | errs=`[]`
  - `FY2024 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`26414480.0` | errs=`[]`
  - `FY2024 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1267895000.0` | dps=`None` | sh=`6414480.0` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2017` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2018` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report as at 31.12.2020` | dl=`skipped` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`skipped` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`skipped` | ext=`None` | exists=`True`
  - `Interim Financial Statements as of 31.03.2022` | dl=`skipped` | ext=`needs_review` | exists=`True`

#### `HNB.N0000`
- **Reports (2021–2027):** `24` rows
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2026 Q2 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2026 Q3 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2025 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`20.0` | sh=`577322170.0` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2025 Q2 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2025 Q3 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2025 Q4 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
  - `FY2024 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`15.0` | sh=`577322170.0` | errs=`[]`
  - `FY2024 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`577322170.0` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2017` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2018` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2019` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2020` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`skipped` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2021` | dl=`done` | ext=`None` | exists=`True`

#### `DIPD.N0000`
- **Reports (2021–2027):** `17` rows
  - `FY2027 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2027 Q2 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`589939538.5507246` | errs=`[]`
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`598615120.0` | errs=`[]`
  - `FY2026 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-770932000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q3 (Group)` | status=`valid` / `auto_verified` | div=`-1095643000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q4 (Group)` | status=`valid` / `auto_verified` | div=`-1675564000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`589939538.5507246` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`-149981000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-300568000.0` | dps=`None` | sh=`598615120.0` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2016/2017` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2017/18` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2018/19` | dl=`cancelled` | ext=`None` | exists=`False`
  - `Annual Report 2018/19` | dl=`failed` | ext=`None` | exists=`False`
  - `Annual Report as of 31/03/2020` | dl=`done` | ext=`needs_review` | exists=`True`
  - `Annual Report for the year 2020/2021` | dl=`skipped` | ext=`needs_review` | exists=`True`

#### `AEL.N0000`
- **Reports (2021–2027):** `23` rows
  - `FY2027 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`990338164.2512077` | errs=`[]`
  - `FY2027 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1000000000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Annual (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`990338164.2512077` | errs=`[]`
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`-1000000000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q2 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`990338164.2512077` | errs=`[]`
  - `FY2026 Q3 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`990338164.2512077` | errs=`[]`
  - `FY2026 Q4 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`990338164.2512077` | errs=`[]`
  - `FY2025 Annual (Group)` | status=`valid` / `auto_verified` | div=`-2004699385.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-1000000000.0` | dps=`None` | sh=`None` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2016/2017` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2017/2018` | dl=`done` | ext=`needs_review` | exists=`True`
  - `Annual Report as at 31.03.2019` | dl=`done` | ext=`needs_review` | exists=`True`
  - `Annual Report as at 31.03.2019` | dl=`failed` | ext=`None` | exists=`True`
  - `Annual Report as at 31.03.2020` | dl=`done` | ext=`needs_review` | exists=`True`
  - `Annual Report 2020/2021` | dl=`done` | ext=`needs_review` | exists=`True`

#### `ALLI.N0000`
- **Reports (2021–2027):** `26` rows
  - `FY2027 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2027 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-336960000.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Annual (Group)` | status=`valid` / `auto_verified` | div=`-310003086.0` | dps=`None` | sh=`33754500.0` | errs=`['alias_not_found']`
  - `FY2026 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-310003086.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q3 (Group)` | status=`valid` / `auto_verified` | div=`310003086.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2026 Q4 (Group)` | status=`valid` / `auto_verified` | div=`-310003086.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Annual (Group)` | status=`valid` / `auto_verified` | div=`-561726728.0` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Q1 (Group)` | status=`valid` / `auto_verified` | div=`None` | dps=`None` | sh=`None` | errs=`[]`
  - `FY2025 Q2 (Group)` | status=`valid` / `auto_verified` | div=`-283046400.0` | dps=`None` | sh=`33521710.344827585` | errs=`[]`
- **Recent `download_items`:** `12` shown
  - `Annual Report 2016/2017` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2017/2018` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Audited Financial Statements as at 31.03.2019 (Amended)` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Audited Financial Statements as at 31.03.2019 (Amended)` | dl=`failed` | ext=`None` | exists=`True`
  - `Annual Report 2019/20` | dl=`done` | ext=`auto_verified` | exists=`True`
  - `Annual Report 2020/21` | dl=`done` | ext=`auto_verified` | exists=`True`

### 4.3 PyMuPDF Verification: Where Missing `dividends_paid` / `shares_outstanding` Actually Live

- **`HNB.N0000` FY2025 Annual** (`2025-12-31_Annual.pdf`) — DB `dividends_paid=None`, `shares_outstanding=577322170.0`:
  - Page **25**: `» Dividend per share - Rs 20.00 (Rs 15.00 - 2024)`
  - Page **243**: `Note 23 to the financial statements - Dividends Paid and Proposed`
  - Page **243**: `Notes 54, 46 and 52 to the financial statements – Stated Capital, Debt Securities`
  - Page **244**: `Note 54 to the financial statements - Stated Capital`
- **`DIPD.N0000` FY2026 Annual** (`2026-03-31_Annual.pdf`) — DB `dividends_paid=None`, `shares_outstanding=589939538.5507246`:
  - Page **73**: `Rs. 2.13 Dividend per Share`
  - Page **480**: `9.1 Stated Capital And Debentures`
  - Page **572**: `*Computed based on 598,615,120 shares on issue as at March 31, 2026.Earning per share, dividend per share and `
  - Page **581**: `Stated capital - Rs 598,615,120`
- **`AEL.N0000` FY2026 Annual** (`2026-03-31_Annual.pdf`) — DB `dividends_paid=None`, `shares_outstanding=990338164.2512077`:
  - Page **44**: `Stated Capital LKR 9,000 Mn`
  - Page **56**: `The Company’s stated capital represents 14,726 ordinary shareholders as at 31st March 2026 (9,806 as at 31st M`
  - Page **313**: `24. STATED CAPITAL AND OTHER COMPONENTS OF EQUITY`

## 5. Concise Root-Cause Verdict (Ranked Top 5 Bottlenecks)

### Fixable 100% Locally in Python (0 API Calls)
1. **Tier 1 Early-Exit Without Secondary Field Fill:** `pipeline.py` marks reports `valid` once core fields pass, leaving `dividends_paid`, `capex`, `depreciation_amortization`, `total_debt`, `trade_receivables`, and `inventories` permanently `NULL`.
2. **`locate.py` Blind Spot on SOCE & Notes:** `REJECT_TOP_RE` actively drops **Statement of Changes in Equity** and **Notes to the Financial Statements**, hiding `dividends_paid`, `dividends_per_share`, `capex`, `depreciation_amortization`, and `stated_capital`/share counts.
3. **Unmapped SLFRS Label Aliases (`unmapped_labels`):** High-frequency deterministic label variants in the table above can be mapped directly in `aliases.py` at zero API cost.

### Requires Free-Tier AI Upgrades
4. **Targeted Secondary Gap-Fill & Verbatim Grounding on All Fields:** `tier3_verifier.py` only grounds 8 core fields and Pass 2 only runs when core required fields are missing — extending Pass 2 to targeted secondary fields (with verbatim grounding + 1-shot self-repair on math failures) lifts completeness dramatically using free Groq/Gemini Flash-Lite text calls.
5. **Vision Routing Only for Scanned PDFs:** Route the measured scanned/image-only subset directly to free Vision models (`gemini-2.5-flash-lite` / `gemini-3.1-flash-lite`) while keeping digital text PDFs on high-RPD text models (`gemma-3-27b-it`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`).
