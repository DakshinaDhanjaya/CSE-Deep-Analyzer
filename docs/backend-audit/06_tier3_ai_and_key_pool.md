# 06 — Tier 3 AI Extraction, 5-Gate Verifier & Key Pool

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/extraction/tier3_ai.py` (1,332 lines) — Multi-provider LLM extraction (`Tier3ExtractedField`, `Tier3ExtractionPayload`).
  - `server/extraction/tier3_verifier.py` — 5-gate verification and persistence (`verify_and_persist_tier3`) plus `download_items.extraction_status` write-back.
  - `server/extraction/key_pool.py` — API key pool, cooldowns, RPM/429 rotation across providers (`gemini` → `groq` → `openrouter`).
  - `server/extraction/qualitative_scanner.py` — Qualitative governance/risk/catalyst report scanner.
- **Database Tables:** `reports`, `download_items`, `report_qualitative_scans`, `api_key_pool`.

## 2. Techniques & Algorithms
- **Multi-Provider Model Rotation (`tier3_ai.py:67-76`):**
  - `GEMINI_MODELS`: `gemini-3.1-flash-lite`, `gemini-2.5-flash-lite`, `gemini-2.5-flash`, `gemma-3-27b-it`.
  - `GROQ_MODELS`: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`.
  - `OPENROUTER_MODELS`: `openrouter/free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`, `nvidia/nemotron-3-ultra-550b-a55b:free`, `z-ai/glm-5.3:free`.
- **Placeholder Normalization (`tier3_ai.py:79-85`):** Maps `{'', '-', '–', '—', '--', 'nil', 'n/a', 'na', 'none', 'null'}` to `None`.
- **Strict Pydantic Field & Payload Normalization (`tier3_ai.py:88-206`):**
  - Accepts `reporting_level` in `{'Group', 'Company'}`, `unit_multiplier` in `{1, 1000, 1000000}`, `period_months` / `cf_months` in `{3, 6, 9, 12}`.
  - Records explicit `validation_warnings` instead of silently hiding invalid LLM values (added in Phase 1).
- **429 Cooldown & Rotation (`key_pool.py`):** Calls `record_key_error`, `rotate_key_to_next_free_model`, and `acquire_key_slot` to rotate models within a key, switch keys, and fall back across providers.

## 3. Mathematical Equations & Formulas
- **No quantitative financial ratios computed here** — outputs verbatim scaled figures:
  $$V_{\text{LKR}} = V_{\text{raw}} \times u, \qquad u \in \{1,\; 1000,\; 1000000\}$$
- **Integer Page Parsing (`tier3_ai.py:113-116`):** `int(float(str(p_raw).strip()))`, returning `None` on invalid text.

## 4. Step-by-Step Execution Trace
1. Locate candidate statement pages via `locate_statements()`.
2. Acquire key/model slot via `select_ordered_keys()` and `acquire_key_slot()`.
3. Call LLM provider; on `429` / quota error, mark cooldown and rotate model/key/provider.
4. Parse JSON through `Tier3ExtractionPayload` (collecting `validation_warnings`).
5. Run 5-gate verification in `verify_and_persist_tier3()` before persisting as `valid`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[RESOLVED — Phase 1] `CRITICAL` (`tier3_ai.py:140-198`):** `_normalize_payload()` previously silently coerced unrecognized `unit_multiplier` strings to `1` and invalid `period_months` to `3`. Now appends explicit `validation_warnings` (`unit_multiplier_unrecognized`, `period_months_invalid`, `cf_months_invalid`, `reporting_level_unrecognized`).
- **[CONFIRMED] `MEDIUM` (`tier3_ai.py` — 10 broad `except Exception:` blocks; `tier3_verifier.py` — 5):** Several error paths still catch broad `Exception` instead of provider/HTTP/parsing exceptions `[IMPLICIT / AUDIT FLAG]`.
- **[CONFIRMED] `MEDIUM` (`tier3_ai.py:199`):** Downstream verifier should treat non-empty `payload.validation_warnings` as a hard `needs_review` gate `[IMPLICIT / AUDIT FLAG]`.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_tier3_ai.py`, `tests/test_tier3_scanned_pages.py`, `tests/test_key_pool_and_verification.py`, `tests/test_qualitative_scanner.py`, `tests/test_stop_cancellation.py`.
- **Edge-case gaps:** End-to-end test verifying `validation_warnings` prevents auto-approval inside `verify_and_persist_tier3()`; malformed nested JSON from OpenRouter free models.
