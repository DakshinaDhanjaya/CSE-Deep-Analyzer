# 01 — Scoring Engine & Rating Calibration

## 1. Overview & Responsibility
- **Primary Source Files:**
  - `server/services/scoring.py` (1,702 lines) — 5-pillar fundamental/technical scoring engine (`compute_stock_score(inp: ScoringInput) -> ScoreRecord`).
  - `server/services/math_utils.py` (365 lines) — Pure mathematical primitives (indicators, Graham number, Altman $Z''$, Piotroski F-score, ROIC, ROCE, Sloan accrual).
  - `server/services/calibration.py` (389 lines) — Fixed/calibrated rating cutoffs, override caps, and institutional rating gates (`apply_overrides_to_rating`, `apply_institutional_rating_gates`).
- **Upstream Callers:** `server/services/recompute.py` (`recompute_all_scores`), `server/routes/signals.py`.
- **Downstream Consumers:** `server/db/scores.py` (`upsert_score` / `upsert_scores_bulk`), `server/services/trader_radar.py` (`classify_action_and_playbooks`), `server/services/cloud_sync.py`.
- **Side Effects:** None inside `scoring.py` / `math_utils.py` / `calibration.py` (pure functions; persistence occurs in `recompute.py`).

## 2. Techniques & Algorithms
- **Sector-Aware Model Classification (`scoring.py:72-92`):** Routes equities into `insurance`, `bank`, `finance_lfc`, `telecom_utilities`, `real_estate_hotels`, `plantations_fb`, or `capital_goods_general`.
- **Applicable Metrics Masking (`scoring.py:95-118`):** Banks/finance omit `ev_ebit`, `fcf_yield`, `debt_equity`, `interest_coverage`, `current_ratio`, `piotroski_f`, and `altman_z2` in favor of `equity_assets`, `cost_to_income`, and `impairment_to_nii`.
- **Pillar Anchor Guard (`scoring.py:120-126`):** Requires at least one anchor metric per pillar (`valuation`, `quality`, `growth`, `momentum`, `liquidity`) before treating the pillar as meaningfully scored.
- **Confidence Tiering (`scoring.py:55-58`):**
  - `High`: $\ge 4$ pillars, avg coverage $\ge 0.65$, $\ge 2$ verified reports, $\ge 200$ price bars.
  - `Medium`: $\ge 3$ pillars, avg coverage $\ge 0.45$, $\ge 1$ verified report, $\ge 50$ price bars.
  - Otherwise `Low`.
- **Hierarchical Rating Gates (`calibration.py:163-260`):** Applies fixed score cutoffs, then distress/stale/liquidity overrides (`apply_overrides_to_rating`), then institutional safety/MoS/momentum/macro gates (`apply_institutional_rating_gates`).

## 3. Mathematical Equations & Formulas

### Linear Metric Normalization (`math_utils.py:296-306`)
$$S_{\text{lin}}(x) = \operatorname{clamp}\!\left(S_{\min} + \frac{x - x_{\text{bad}}}{x_{\text{good}} - x_{\text{bad}}}(S_{\max} - S_{\min}),\; S_{\min},\; S_{\max}\right)$$
Default bounds: $S_{\min} = 10.0$, $S_{\max} = 95.0$. If $x_{\text{good}} = x_{\text{bad}}$, returns $(S_{\min} + S_{\max})/2$.

### Effective Tax Rate (`math_utils.py:309-312`)
$$t_{\text{eff}} = \begin{cases} 0.30 & \text{if } T \text{ or } \text{PBT} \text{ is missing or } \text{PBT} \le 0 \\ \operatorname{clamp}\!\left(\dfrac{|T|}{\text{PBT}},\; 0.0,\; 0.40\right) & \text{otherwise} \end{cases}$$

### ROIC & ROCE (`math_utils.py:315-340`)
$$\text{ROIC} = \frac{\text{EBIT} \cdot (1 - t_{\text{eff}})}{\text{TotalDebt} + \text{TotalEquity} - \text{CashAtEnd}} \qquad (\text{requires InvestedCapital} > 0)$$
$$\text{ROCE} = \frac{\text{EBIT}}{\text{TotalAssets} - \text{CurrentLiabilities}} \qquad (\text{requires CapitalEmployed} > 0)$$

### Sloan Accrual & Paper-Profit Ratio (`math_utils.py:343-360`)
$$\text{Sloan} = \frac{\text{NetProfit} - \text{OCF}}{\text{TotalAssets}}, \qquad \text{PaperProfitRatio} = \frac{\text{FairValueGains}}{\text{PBT}} \quad (\text{PBT} > 0)$$

### Graham Number (`math_utils.py:165-168`)
$$G = \sqrt{22.5 \cdot \text{EPS} \cdot \text{BVPS}} \qquad (\text{requires } \text{EPS} > 0,\; \text{BVPS} > 0)$$

### Altman $Z''$-Score (`math_utils.py:171-186`)
$$Z'' = 6.56 X_1 + 3.26 X_2 + 6.72 X_3 + 1.05 X_4$$
where $X_1 = (\text{CA} - \text{CL})/\text{TA}$, $X_2 = \text{RE}/\text{TA}$, $X_3 = \text{EBIT}/\text{TA}$, $X_4 = \text{TotalEquity}/\text{TotalLiabilities}$. Requires $\text{TA} > 0$ and $\text{TL} > 0$.

### Piotroski F-Score Normalization (`math_utils.py:189-293`)
9 binary accounting checks (ROA > 0, OCF > 0, $\Delta\text{ROA} > 0$, OCF > NP, $\Delta(\text{LTD}/\text{TA}) \le 0$, $\Delta\text{CR} > 0$, $\Delta\text{Shares} \le 0$, $\Delta\text{GM} > 0$, $\Delta\text{AT} > 0$). Requires $n_{\text{comp}} \ge 6$:
$$F = \begin{cases} p & n_{\text{comp}} = 9 \\ \lfloor (p / n_{\text{comp}}) \cdot 9 + 0.5 \rfloor & 6 \le n_{\text{comp}} < 9 \end{cases}$$

### Fixed Rating Cutoffs (`calibration.py:13`)
- `Strong Buy`: $C \ge 70.5$ (plus strict institutional gate: `data_source == 'db'`, `confidence` in `High/Medium`, `safety_tier == 'Safe'`, `valuation >= 62.0`, `mos_pct >= 10.0`, `quality >= 65.0`, `momentum >= 42.0`, `macro_impact_score >= -15.0`, `macro_stance != 'Headwind'`, no caution red flags).
- `Buy`: $60.0 \le C < 70.5$ (capped to `Hold` if `Safety` is `Caution/High Risk`, `mos_pct < 5.0%`, `momentum < 38.0`, `macro_stance == 'Headwind'` unless exempt with `Safe/Moderate` + $C \ge 70$ + `mos_pct >= 20%`, or `confidence == 'Low'`).
- `Hold`: $40.0 \le C < 60.0$.
- `Sell`: $25.0 \le C < 40.0$ (or forced cap for `Negative Equity` / `Going Concern / Audit Flag`).
- `Strong Sell`: $C < 25.0$.

### Rounding (`math_utils.py:18-27`)
`js_round(v) = floor(v + 0.5)`; `to_fixed(v, d)` uses `Decimal.quantize(..., ROUND_HALF_UP)`.

## 4. Step-by-Step Execution Trace
1. Classify `sector_model` and determine `financial_sector`.
2. Select effective annual/TTM/quarterly reports via `select_scoring_reports(inp.reports)`.
3. Sort price bars ascending by date; filter `math.isfinite(close) and close > 0`.
4. Resolve benchmark basis (`sector` if $n \ge 5$, else `market` if $n \ge 5$, else `absolute`).
5. Compute stale/unconfirmed/going-concern/profit-warning flags.
6. Compute each sub-metric → aggregate into 5 pillars (`valuation`, `quality`, `growth`, `momentum`, `liquidity`).
7. Apply `apply_overrides_to_rating()` and `apply_institutional_rating_gates()`.

## 5. Audit Findings (Bugs, Risks & Debt)
- **[RESOLVED — Phase 1] `CRITICAL` (`scoring.py:142-148`):** `_derive_total_debt()` previously fell back to `derive_report_liabilities(r)` (Total Liabilities) when all debt/lease lines were `None`, falsely penalizing debt-free companies as leveraged. Now returns `None`.
- **[CONFIRMED] `LOW` (`math_utils.py:25`):** `to_fixed(value, digits)` passes raw float `Decimal(value)` directly into `Decimal()` instead of `Decimal(str(value))`, which can preserve IEEE-754 binary artifacts prior to `ROUND_HALF_UP` `[IMPLICIT / AUDIT FLAG]`.
- **[CONFIRMED] `MEDIUM` (`calibration.py:203-205`):** Early return `if rating in ('Strong Sell', 'Sell', 'Hold'): return rating, rating_note` skips checking whether a `Hold` stock also has `Unverified TV Estimate` (acceptable for rating, minor note omission).

## 6. Verification & Test Coverage
- **Existing tests:** `tests/test_scoring_institutional.py`, `tests/test_scoring_parity.py`, `tests/test_rating_eligibility.py`, `tests/test_settings_and_macro_parity.py`.
- **Edge-case gaps to add:** Zero-debt company with high trade payables (`_derive_total_debt` returns `None`); bank with negative PBT (`effective_tax_rate == 0.30`); `to_fixed(1.005, 2)` binary rounding parity check.
