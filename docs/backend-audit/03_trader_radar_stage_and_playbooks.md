# 03 — Trader Radar, Weinstein Stage, RS & Playbooks

## 1. Overview & Responsibility
- **Primary Source File:** `server/services/trader_radar.py` (583 lines).
- **Supporting Module:** `server/services/tech_confluence.py`.
- **Key Entry Points:** `compute_cse_trader_radar(...)`, `assign_cse_rs_ratings(...)`, `classify_action_and_playbooks(...)`.
- **Constant:** `CSE_ROUND_TRIP_FEE_PCT = 2.24` (`trader_radar.py:4`).

## 2. Techniques & Algorithms
- **OHLCV Sanitization (`trader_radar.py:25-65`):** Enforces `math.isfinite()` on `close`, `high`, `low`, and `volume`; clamps `high >= close` and `low <= close`; sorts ascending by `date`.
- **Action Status State Machine (`trader_radar.py:155-213`):**
  1. `AVOID / EXIT`: `rating in ('Sell', 'Strong Sell')` OR `safety_tier == 'High Risk'` OR (`Stage 4` + `Distribution`).
  2. `BUY NOW (Aligned)`: `Buy/Strong Buy` + not illiquid + `RS >= 50` + (`Stage 2` or bullish tech) + `Net R:R >= 1.8`.
  3. `ACCUMULATE (Value Dip)`: `Buy/Strong Buy` + `MoS >= 20%` + `Safe` + neutral/bearish non-Stage-2 timing.
  4. `WAIT FOR BREAKOUT`: `Buy/Strong Buy` failing liquidity/R:R/stage checks, OR `Hold` capped due to momentum.
  5. `TRADER MOMENTUM`: `Hold` + `Safe/Moderate` + not illiquid + `Stage 2` + `RS >= 75` + `Accumulation`.
  6. `WATCHLIST`: Default fallback.
- **Playbook Rules (`trader_radar.py:215-269`):**
  - **Buffett Moat:** `data_source == 'db'`, `Safe`, `Buy/Strong Buy`, `MoS >= 20%`, `quality >= 70`, (`ROE >= 14%` or `ROIC >= 12%`), zero red flags.
  - **Minervini Leader:** Not illiquid, `liquidity >= 55` (or None), `Safe/Moderate`, `Stage 2`, `RS >= 75`, within `-18%` of 52W high, (`Accumulation` or `VCP tightness <= 0.80`), `growth >= 50`, `Net R:R >= 1.5`.
  - **Lynch GARP:** `Safe/Moderate`, `Buy/Strong Buy`, `growth >= 58`, `valuation >= 60`, `MoS >= 10%`, `2.5 <= P/E <= 15.0`, `PEG <= 1.15` (or None).
  - **Dividend Fortress:** `Safe/Moderate`, `Buy/Strong Buy/Hold`, `div_yield >= 5.5%`, `MoS >= 0%` (or None), no solvency/profitability red flags.

## 3. Mathematical Equations & Formulas
- **True Range (`trader_radar.py:74-84`):**
  $$\text{TR}_i = \max\!\left(H_i - L_i,\; |H_i - C_{i-1}|,\; |L_i - C_{i-1}|\right)$$
- **Relative Window Return vs ASPI (`trader_radar.py:87-105`):**
  $$R_{\text{stock}} = \frac{C_t - C_{t-L}}{C_{t-L}} \times 100, \qquad R_{\text{ASPI}} = \frac{A_t - A_{t-L}}{A_{t-L}} \times 100$$
  $$\text{RS}_{\text{excess}} = R_{\text{stock}} - R_{\text{ASPI}}$$
  Returns `None` when exact matching dates are absent in `aspi_by_date` (updated in Phase 1).
- **Fallback RS Rating (`trader_radar.py:108-112`):**
  $$\text{RS}_{\text{fallback}} = \operatorname{clamp}(\operatorname{round}(50 + 1.5 \cdot \text{weighted\_rs}),\; 1,\; 99)$$

## 4. Step-by-Step Execution Trace
1. Extract sanitized OHLCV bars for stock and ASPI.
2. Compute window excess returns strictly on aligned trading dates.
3. Compute universe percentile `rs_rating` (`1..99`) via `assign_cse_rs_ratings`.
4. Evaluate `classify_action_and_playbooks` priority cascade (`AVOID` → `BUY NOW` → `ACCUMULATE` → `WAIT` → `MOMENTUM` → `WATCHLIST`) and append all matching playbooks independently.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[RESOLVED — Phase 1] `HIGH` (`trader_radar.py:6-15, 30-55`):** `_r2()` used `f != f` instead of `math.isfinite(f)`, letting `Inf`/`-Inf` pass. Fixed in Phase 1.
- **[RESOLVED — Phase 1] `HIGH` (`trader_radar.py:87-105`):** `_compute_window_return()` previously compared older illiquid stock dates against newer `aspi_bars[-1]`. Fixed in Phase 1 (returns `None` on mismatch).
- **[CONFIRMED] `LOW` (`trader_radar.py:108-112`):** `_fallback_rs_rating()` uses linear slope `1.5` around 50 without documenting calibration basis `[IMPLICIT / AUDIT FLAG]`.

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_trader_radar.py`, `tests/test_unified_screener_pipeline.py`.
- **Edge-case gaps:** Exact-date-missing ASPI alignment test asserting `None`; `Inf`/`-Inf` price bars; `Dividend Fortress` exclusion when `Interest Coverage < 1.0x`.
