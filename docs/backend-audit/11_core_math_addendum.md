# 11 — Core Math Addendum (Code-Verified Equations)

> **Scope:** Read-only equation reference extracted directly from `server/services/scoring.py`, `server/services/trader_radar.py`, and `server/services/macro_regime.py`. Every formula cites its exact `file:line` source.

---

## 1. Composite Score & Rating Engine (`server/services/scoring.py`)

### 1.1 Pillar Weights & Composite Aggregation (`scoring.py:1120-1123, 1524-1536`)
Composite pillars are `COMPOSITE_PILLARS = ('valuation', 'quality', 'growth', 'momentum')` (`scoring.py:60`). Each pillar uses user-configured weights from `inp.settings.pillar_weights` (normalized over computable pillars):

$$C_{\text{raw}} = \sum_{p \in \mathcal{P}_{\text{comp}}} S_p \cdot \frac{w_p}{\sum_{q \in \mathcal{P}_{\text{comp}}} w_q}$$

$$C_{\text{adj}} = \operatorname{to\_fixed}\!\left(\operatorname{clamp}\!\left(C_{\text{raw}} - P_{\text{liq}} - D_{\text{miss}},\; 0.0,\; 100.0\right),\; 1\right)$$

where:
- $P_{\text{liq}}$ = `liquidity_penalty`
- $D_{\text{miss}} = 2.5$ if $|\mathcal{P}_{\text{comp}}| < 4$, else $0.0$ (`scoring.py:1529`)

### 1.2 Hard Composite Caps (`scoring.py:1531-1536`)
$$C = \begin{cases} \min(C_{\text{adj}}, 35.0) & \text{if Negative Equity or Going Concern / Audit Flag} \\ \min(C_{\text{adj}}, 49.0) & \text{if Altman Distress, Paper-Profit Trap, or IntCov} < 1.0\times \\ \min(C_{\text{adj}}, 54.0) & \text{if safety\_grade} = \text{High Risk} \\ C_{\text{adj}} & \text{otherwise} \end{cases}$$

---

## 2. Trader Radar, Weinstein Stage & Net R:R (`server/services/trader_radar.py`)

### 2.1 Blended Relative Strength (`trader_radar.py:345-353`)
$$\text{RS}_{\text{raw}} = 0.65 \cdot R_{63\text{d}}^{\text{excess}} + 0.35 \cdot R_{21\text{d}}^{\text{excess}}$$
Falls back to whichever single window is available, or `None` if dates do not align with `aspi_by_date` (`trader_radar.py:98-105`).

### 2.2 10-Day Smart Money Ratio & Signals (`trader_radar.py:372-415`)
Using the last 10 active volume sessions (`volume > 0`):
$$V_{\text{down,eff}} = \max\!\left(V_{\text{down}},\; 0.25 \cdot \bar{V}_{20}\right), \qquad r_{\text{raw}} = \frac{V_{\text{up}}}{V_{\text{down,eff}}}$$

$$\text{accum\_ratio\_10d} = \begin{cases} \min(2.50,\; r_{\text{raw}} \cdot \max(0,\; \min(1.0,\; \text{RVOL}_{20},\; \frac{\bar{V}_{20}/\bar{V}_{60}}{0.85}))) & \text{if } \text{RVOL}_{20} < 1.0 \text{ or } \bar{V}_{20}/\bar{V}_{60} < 0.85 \\ \min(10.0,\; r_{\text{raw}}) & \text{otherwise} \end{cases}$$

- **`Accumulation`:** not illiquid, $\ge 5$ sessions, $V_{\text{up}} > 0$, `accum_ratio_10d >= 1.50`, `rvol_20d >= 1.15`, `vol_20d_60d >= 0.90`, `avg_turnover_10d >= 500,000`.
- **`Distribution`:** `accum_ratio_10d <= 0.65` OR (`rvol_20d >= 1.50` AND latest close down).
- **`Neutral`:** otherwise.

### 2.3 VCP Tightness & 52W High Proximity (`trader_radar.py:420-427`)
$$\text{pct\_from\_52w\_high} = \frac{P - H_{52\text{w}}}{H_{52\text{w}}} \times 100, \qquad \text{vcp\_tightness} = \frac{\text{ATR}_{14}}{\text{ATR}_{50}}$$

### 2.4 Weinstein Stage 1–4 Rules (`trader_radar.py:429-442`)
Let `stage2_trend` $= (\text{SMA}_{50} \ge \text{SMA}_{200})$ (or $\text{SMA}_{20} > \text{SMA}_{50}$ if no $\text{SMA}_{200}$), and `stage4_trend` $= (\text{SMA}_{50} < \text{SMA}_{200})$ (or `momentum < 38.0`):
1. **Stage 2 (Uptrend):** $P > \text{SMA}_{50}$ AND `stage2_trend` AND `pct_from_52w_high >= -22.0` (or `None`).
2. **Stage 1 (Basing):** $|P - \text{SMA}_{50}| / \text{SMA}_{50} \le 0.08$ AND `momentum >= 38.0` (also default if $\text{SMA}_{50}$ missing).
3. **Stage 3 (Topping):** $P < \text{SMA}_{50}$ AND ($P \ge \text{SMA}_{200}$ OR `accum_ratio_10d < 0.8`).
4. **Stage 4 (Downtrend):** $P < \text{SMA}_{50}$ AND `stage4_trend`.

### 2.5 Entry Zone, Stop-Loss, Target & Net R:R (`trader_radar.py:444-480`)
Constant: `CSE_ROUND_TRIP_FEE_PCT = 2.24` (`trader_radar.py:4`).
- **Entry Zone:**
  - If $P > 1.08 \cdot \text{SMA}_{20}$: $[\max(\text{SMA}_{20},\; 0.96 P),\; 1.005 P]$
  - Else: $[0.985 P,\; 1.015 P]$
- **Stop-Loss:**
  $$\text{SL} = \operatorname{clamp}\!\left(\min(0.985 \cdot L_{20\text{d}},\; P - 2.0 \cdot \text{ATR}_{14}),\; 0.85 P,\; 0.94 P\right)$$
- **Target Price:**
  $$T = \begin{cases} \operatorname{clamp}(\text{FV},\; 1.03 P,\; 2.0 P) & \text{if } \text{FV} > 1.05 P \\ \operatorname{clamp}(\max(H_{52\text{w}},\; P + 3.0 \cdot \text{ATR}_{14}),\; 1.03 P,\; 2.0 P) & \text{otherwise} \end{cases}$$
- **Fee-Adjusted Net R:R:**
  $$\text{NetUpside\%} = \frac{T - P}{P} \times 100 - 2.24, \qquad \text{NetRisk\%} = \frac{P - \text{SL}}{P} \times 100 + 2.24$$
  $$\text{NetRR} = \begin{cases} \min(15.0,\; \text{NetUpside\%} / \text{NetRisk\%}) & \text{if both } > 0 \\ 0.0 & \text{otherwise} \end{cases}$$

---

## 3. Bounded Macro Rating Adjustment (`server/services/macro_regime.py`)

From `apply_bounded_macro_rating_adjustment()` (`macro_regime.py:288-307`):
$$\Delta_{\text{macro}} = \operatorname{round}\!\left(\operatorname{clamp}(M_{\text{score}} \times 0.06,\; -6.0,\; +6.0),\; 1\right)$$
$$C_{\text{final}} = \operatorname{round}\!\left(\operatorname{clamp}(C + \Delta_{\text{macro}},\; 0.0,\; 100.0),\; 1\right)$$

- **Exact Adjustment Bounds:** $M_{\min} = -6.0$, $M_{\max} = +6.0$ points on composite score.
- **Note on MoS%:** `apply_bounded_macro_rating_adjustment()` does **not** directly alter `mos_pct`; it adjusts `composite` and applies rating downgrades:
  - `macro_impact_score <= -35.0` caps `Strong Buy` → `Buy`.
  - `macro_impact_score <= -45.0` and `adjusted_comp < 72.0` caps `Buy` → `Hold`.
  - Severe distress flags (`Negative Equity`, `Going Concern / Audit Flag`, `Altman Distress Zone`, `Paper-Profit Trap`) bypass macro rating nudges.

---

## 4. Institutional Quant Upgrades (Phase 1–4 Additions)

### 4.1 Cost of Equity & Bank Justified P/B (`server/services/math_utils.py`)
$$\beta_{\text{shrunk}} = \operatorname{clamp}(0.67 \beta_{\text{raw}} + 0.33,\; 0.5,\; 1.8), \qquad k_e = \operatorname{clamp}(R_f + \beta_{\text{shrunk}} \cdot 0.065,\; 0.13,\; 0.30)$$
$$\text{PB}_{\text{justified}} = \operatorname{clamp}\!\left(\frac{\text{ROE}_{\text{sust}} - g}{k_e - g},\; 0.35,\; 2.50\right), \qquad g = \operatorname{clamp}(\text{ROE}_{\text{sust}}(1 - \text{payout}),\; 0,\; 0.06)$$

### 4.2 Beneish M-Score 5-Variable Core (`server/services/math_utils.py`)
$$M_5 = -6.065 + 0.823\,\text{DSRI} + 0.906\,\text{GMI} + 0.593\,\text{AQI} + 0.717\,\text{SGI} + 0.107\,\text{DEPI}$$
$$\text{TATA} = \frac{\text{NetProfit} - \text{OCF}}{\text{TotalAssets}}$$
Flags `Earnings Manipulation Risk (Beneish M-Score)` if ($M_5 > -1.78$ AND $\text{TATA} > 0.05$) OR $\text{TATA} > 0.10$.

### 4.3 Multi-Horizon CSE Momentum & CLV Smart Money (`server/services/trader_radar.py`)
$$\text{RS}_{\text{raw}} = 0.40 \cdot R_{252\text{d-ex21d}}^{\text{excess}} + 0.35 \cdot R_{126\text{d}}^{\text{excess}} + 0.25 \cdot R_{63\text{d}}^{\text{excess}}$$
$$\text{risk\_adjusted\_rs} = \frac{\text{RS}_{\text{raw}}}{\max(0.15,\; \sigma_{\text{downside, ann}})}$$
$$\text{CLV}_t = \frac{(C_t - L_t) - (H_t - C_t)}{H_t - L_t}, \qquad \text{CMF}_{10\text{d}} = \frac{\sum \text{CLV}_t \cdot \min(V_t, 2.5\bar{V}_{20})}{\sum \min(V_t, 2.5\bar{V}_{20})}$$

### 4.4 Investor Conviction & Trader Setup Sub-Scores (`server/services/calibration.py`)
- `investor_conviction_score` $= \operatorname{clamp}(0.35 Q + 0.30 V + 0.20 G + 0.15 L + B_{\text{safety}} + B_{\text{MoS}} - P_{\text{trap}},\; 0,\; 100)$
- `trader_setup_score` $= \operatorname{clamp}(0.25 S_{\text{stage}} + 0.25 \text{RS} + 0.15 S_{\text{flow}} + 0.15 S_{\text{RR}} + 0.10 L + 0.10 S_{\text{VCP}},\; 0,\; 100)$

---

## 5. 5–10 Year Longitudinal Financial Timeline Engine (`server/services/longitudinal.py`)

### 5.1 Multi-Year Compounding & Sri Lanka Real Growth
$$\text{CAGR}_n = \left(\frac{V_t}{V_{t-n}}\right)^{1/n} - 1, \qquad \text{real\_revenue\_cagr\_5y} = \frac{1 + \text{rev\_cagr\_5y}}{1 + \pi_{\text{SL, 5y}}} - 1$$
where $\pi_{\text{SL, 5y}}$ defaults to `0.12` (12%) when macro inflation indicators are absent.

### 5.2 Through-the-Cycle Normalized ROE & Cyclical Margin Shield
$$\text{ROE}_{\text{norm}} = 0.60 \cdot \text{ROE}_{\text{latest}} + 0.40 \cdot \text{median}_{5\text{y}}(\text{ROE})$$
$$\text{normalized\_eps\_5y} = \frac{\text{median}_{5\text{y}}(\text{NetMargin}) \cdot \text{Revenue}_{\text{latest}}}{\text{Shares}_{\text{latest}}}$$

### 5.3 Capital Allocation, Moat Durability & Dilution Shield
- **Novy-Marx Gross Profitability (2013):** $\text{GP/Assets} = \text{GrossProfit} / \text{TotalAssets}$
- **5Y ROIIC (non-financials, $\Delta \text{IC}_{5\text{y}} > 0.10 \cdot \text{IC}_{t-5}$):**
$$\text{ROIIC}_{5\text{y}} = \operatorname{clamp}\!\left(\frac{\text{NOPAT}_t - \text{NOPAT}_{t-5}}{\text{IC}_t - \text{IC}_{t-5}},\; -1.0,\; 2.0\right)$$
- **5Y Cumulative Share Dilution:** $\frac{S_t - S_{t-k}}{S_{t-k}} \times 100$, flagging `> 25%` unless classified as a probable stock split (exact integer ratio $\ge 2$ within 4% and equity change `< 15%`).

### 5.4 Multi-Year Cash Reality & Crisis Survival Score (2020–2023)
$$\text{CCR}_{5\text{y, cum}} = \frac{\sum_{i=1}^k \text{OCF}_i}{\sum_{i=1}^k \text{NetProfit}_i} \qquad (k \ge 3,\; \sum \text{NetProfit}_i > 0)$$
- `crisis_survival_score` (0–100 across `2020–2023`, min 2 years): `+35` profitable years, `+25` positive OCF (or bank `Eq/TA >= 7.5%` & `ROA > 0.5%`), `+20` positive equity & solvency, `+20` no emergency heavy dilution (`<= 25%`) & positive late-crisis ROE.

### 5.5 Quarterly Inflection & CSE Bad-News Early-Warning Shield
- Same-quarter YoY growth (`q_rev_yoy_pct`, `q_np_yoy_pct`) removes seasonality.
- `quarterly_deterioration_flag = True` when `q_np_yoy_pct <= -30%` AND `q_rev_yoy_pct <= -10%` (strictly lower NP), OR two consecutive quarters of YoY NP decline `<= -20%`. Blocks `Strong Buy` and `BUY NOW (Aligned)`.

### 5.6 Multi-Year Dividend Aristocrat Profile
- `dividend_aristocrat = True` when paid in $\ge 4/5$ years, 5Y average payout $\le 90\%$, and 5Y cumulative coverage (`FCF/Div` or `NP/Div` for financials) $\ge 1.0\times$.
