<div align="center">

# 📊 CSE Deep Analyzer

**Institutional-Grade Quantitative Equity Research, Smart Money Radar, Sri Lanka Macro Overlay & Automated SLFRS/LKAS Financial Extraction Platform for the Colombo Stock Exchange (CSE)**

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![SQLite](https://img.shields.io/badge/SQLite-Local%20Warehouse-003B57?style=flat-square&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![Market](https://img.shields.io/badge/Market-Colombo%20Stock%20Exchange-0F172A?style=flat-square)](https://www.cse.lk/)

</div>

---

## ✨ What Can You Do With CSE Analyst Desktop?

**CSE Analyst Desktop** turns raw Colombo Stock Exchange market feeds, annual/quarterly PDF financial reports, and Sri Lankan macroeconomic indicators into actionable, fee-adjusted investment and trading decisions—running locally on your machine with zero recurring subscription lock-in.

- **Screen ~300+ CSE Equities on One Zero-Scroll Screen:** Evaluate every listed company across a **5-Pillar Institutional Score**, **Intrinsic Fair Value & Margin of Safety (MOS%)**, **Financial Safety Tiers**, **Sri Lanka Macro Impact**, and **Smart Money Footprints**.
- **Separate *What to Buy* from *When to Buy*:** Avoid buying undervalued value traps too early. The **CSE Trader Radar** separates fundamentally strong bargains (`ACCUMULATE (Value Dip)`) from stocks where fundamentals, Stage-2 uptrends, and institutional volume are aligned right now (`BUY NOW (Aligned)`).
- **Filter by 4 World-Class Investor & Trader Playbooks:** One-click screening calibrated specifically for Sri Lankan multiples, T-bill yields, and liquidity:
  - 🏛️ **Buffett Moat** (Deep value + high ROE/ROIC + fortress balance sheet)
  - 🚀 **Minervini Leader** (Stage-2 uptrend + top Relative Strength vs. ASPI + tight VCP coil)
  - 📈 **Lynch GARP** (Strong earnings growth at a reasonable P/E & PEG)
  - 💰 **Dividend Fortress** (Sustainable cash dividends competitive with Sri Lankan fixed deposits)
- **Execute With Exact `2.24%` CSE Fee-Adjusted Trade Plans:** Every stock includes an automated **Entry Zone**, **Whipsaw-Safe Stop-Loss**, **Target Price**, and **Net Risk:Reward (`Net R:R`)** after deducting CSE statutory round-trip fees (`1.12%` buy + `1.12%` sell).
- **Extract SLFRS/LKAS Financial Statements Automatically:** Parse CSE quarterly and annual PDFs using a deterministic table engine paired with a **5-Gate Zero-Hallucination AI Verifier** (Gemini / Groq / OpenRouter) and a visual **Guided Label Review** workflow.
- **Optimize Portfolios & Stress-Test Macro Scenarios:** Build CSE fee-aware, sector-capped portfolios dynamically tilted to CBSL policy rates, inflation, USD/LKR, FX reserves, and ASPI trend regimes—backed by a **2,500-path Monte Carlo simulator** and a **walk-forward technical backtester**.

---

## 🧭 Step-by-Step User Guide: How to Use Every Core Feature

### 1. Command Center (`Dashboard`)
Start here at the beginning or end of each CSE trading session (`9:30 AM – 2:30 PM SLST`):
- **Sri Lanka Macro Regime Banner:** Displays the active macro regime (`Expansion / Tailwind`, `Neutral / Mixed`, or `Tightening / Headwind`), composite macro score, and key drivers (CBSL OPR, CCPI inflation, USD/LKR, FX reserves, IMF EFF, and ASPI 25-day trend).
- **Today's Smart Money & Playbook Radar:** Shows live counts and top picks across **`BUY NOW (Aligned)`**, **`Buffett Moat`**, **`Minervini Leaders`**, and **`Smart Money Accumulation`**. Click any ticker to jump directly into its full research profile.

---

### 2. Zero-Scroll Quantitative Screener (`Recommendations`)
The flagship workspace for discovering, filtering, and comparing every CSE stock without horizontal scrolling:

1. **Switch Between 3 Zero-Scroll 9-Column Views (`VIEW` toggle):**
   - **`Overview` (Default):** Displays `Company`, `Price & Value`, `Rating & Safety`, `Timing & Stage`, `Score & 5 Pillars`, `Smart $ & Tech`, `Net R:R`, `Macro`, and `Ratios` simultaneously.
   - **`Fundamentals`:** Focuses on `Price`, `Fair Value & MoS%`, `P/E & P/B`, `Div Yield`, `ROIC / ROE`, `EV/EBIT`, and `FCF Yield & Liquidity`.
   - **`Trader`:** Focuses on `Timing & Stage`, `Playbooks`, `RS vs. ASPI`, `Smart $ (10D Accum / RVOL)`, `52W High % & VCP Tightness`, `Stop-Loss & Target`, and `Net R:R`.
2. **Choose Your Ranking Mode (`RANK MODE`):**
   - **`Actionable First`:** Prioritizes verified, liquid `Strong Buy` / `Buy` stocks with aligned timing (`BUY NOW` / `ACCUMULATE`) above unverified or illiquid names.
   - **`Score Only`:** Pure descending sort by composite quantitative score (`0–100`).
3. **Apply 1-Click Quality & Playbook Filters:**
   - **Fundamental Presets:** `Safe Buys`, `Undervalued Safe`, `High Quality Moats`, `Banks & Finance`, or `Red-Flagged Traps`.
   - **Smart Money & Playbook Pills:** `⚡ BUY NOW (Aligned)`, `🏛️ Buffett Moat`, `🚀 Minervini Leaders`, `📈 Lynch GARP`, `💰 Dividend Fortress`, or `🐋 Smart Money Accum`.
4. **Inspect the Expanded Verdict & Trade Card:**
   - Click any row to expand its **Institutional Verdict**, active **Green/Red Flags** (Piotroski F-Score, Altman Z'', Interest Coverage, Earnings Quality), and the **CSE Trader Execution Card** (`Entry Zone`, `Stop-Loss`, `Target`, and `Net R:R`).
   - Click **`EXPORT CSV`** at any time to download the complete dataset with all quantitative, macro, and trader radar columns.

---

### 3. Deep-Dive Company Research (`Explorer` & `Signal View`)
- **Company Explorer (`Explorer`):** Search any CSE ticker (e.g., `HNB.N0000`, `ELPL.N0000`, `DIAL.N0000`, `JKH.N0000`) to inspect:
  - Multi-year **Income Statement, Balance Sheet, and Cash Flow** history (`Group` vs. `Company` basis),
  - **Valuation & Safety Breakdown** showing how Intrinsic Fair Value and Margin of Safety were derived,
  - **Technical & Trader Radar Tab** featuring interactive price/moving-average charts, RSI/MACD, RS Rating vs. ASPI, Weinstein stage, and the visual `Stop-Loss → Entry → Target` bar.
- **Technical Signal View (`Signal View`):** Dedicated technical scanner displaying active chart signals (`Golden Cross`, `Volume Surge`, `Bollinger Squeeze`, `Stage-2 Breakout`) alongside the stock's Smart Money Radar card.

---

### 4. Data Ingestion & AI PDF Extraction Pipeline (`Downloader`, `Data Coverage`, `Fix Rows`)
Keep your local SQLite warehouse (`data/cse-analyst.db`) complete and audit-ready:
1. **Sync Market Prices & Ratios (`Downloader` & Screener Top Bar):**
   - Pull latest daily CSE OHLCV prices and ASPI index bars, download quarterly/annual PDF filings from CSE, and run **`SYNC TV RATIOS`** + **`SYNC & RECOMPUTE`** to merge TradingView ratios and recalculate all 300+ stock scores.
2. **Audit Coverage (`Data Coverage`):**
   - Track exact coverage percentages across daily prices, verified financial statements, TTM earnings availability, and `needs_review` filings.
3. **Resolve Flagged Filings (`Fix Rows` — Guided Label Review):**
   - Inspect any financial row flagged for unit ambiguity (`Rs.` vs. `Rs. '000` vs. `Rs. Mn`) or missing line items side-by-side against a rendered preview of the original PDF page, and approve or teach new SLFRS/LKAS line-item aliases in one click.

---

### 5. Portfolio Tracking & Macro-Aware Optimization (`Portfolio` & `Optimizer`)
- **Portfolio Tracker (`Portfolio`):** Log your CSE holdings, track unrealized/realized P&L net of `1.12%` sell-side fees, and monitor live alerts if a held stock hits its stop-loss, downgrades to `Hold`/`Sell`, or enters a `Macro Headwind`.
- **Portfolio Optimizer (`Optimizer`):**
  - Enter your investable LKR capital and risk tolerance to generate an optimal CSE portfolio with **canonical sector concentration caps** and **exact integer share counts** accounting for `1.12%` buy-side fees.
  - Use interactive **Macro Stress-Test Sliders** (interest rates, inflation, FX, market sentiment) to simulate regime shifts.
  - Inspect the **2,500-Path Monte Carlo Simulation** showing 12-month median return, `5th–95th` percentile outcome cones, and probability of beating the Sri Lankan risk-free T-bill rate.

---

### 6. Strategy Validation & Configuration (`Backtest`, `System`, `Methodology`)
- **Walk-Forward Backtester (`Backtest`):** Test momentum, breakout, and composite strategies historically against the ASPI benchmark with realistic CSE transaction costs, win rates, Sharpe ratio, and max drawdown curves.
- **System Configuration (`System`):** Customize the **5-Pillar Weights**, **Sri Lanka Risk-Free Rate**, **Equity Risk Premium**, and manage your **Gemini / Groq / OpenRouter API key pool** for PDF extraction.
- **Methodology Reference (`Methodology`):** Live documentation of all formulas, sector valuation rules, and rating guardrails.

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
  - **Automatic `Hold` / `Sell` Guardrails:** `Negative Equity`, `Altman Distress Zone`, `Going Concern`, `Paper-Profit Trap`, `Interest Coverage < 1.0x`, `Insufficient MOS (< 5%)`, `Weak Momentum (< 38)`, and `Macro Headwind (<= -12)`.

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
│   ├── db/                     # SQLite connection, migrations, CRUD & valuation pipelines
│   ├── extraction/             # SLFRS/LKAS PDF parser, unit validator, AI key pool & verifier
│   ├── routes/                 # REST API routers (/api/screener, /signals, /portfolio, /optimizer, etc.)
│   └── services/               # Scoring, calibration, trader_radar, macro_regime, optimizer, recompute
├── src/                        # React 19 + TypeScript frontend
│   ├── components/             # Dashboard, Explorer, Recommendations, Portfolio, Optimizer, Backtest, System
│   ├── components/ui/          # Shared PagePrimitives & TraderRadarCard
│   ├── theme.ts                # Unified Dark/Light design tokens
│   └── types.ts                # End-to-end TypeScript API contracts
├── analytics/                  # SQL analytics views & CSV export utilities
├── scripts/                    # Batch extraction, signal refresh & DB maintenance scripts
├── tests/                      # Pytest unit, parity & integration test suite
├── public/                     # Static frontend assets & app icons (favicon.ico, app-icon.png, logo.svg)
├── .gitattributes              # GitHub Linguist language detection rules
├── .gitignore                  # Local DB, secrets, build & environment exclusions
├── desktop.py                  # Native Windows desktop launcher (pywebview)
├── pyproject.toml              # Python project configuration
├── requirements.txt            # Python dependencies
├── package.json                # Node/Vite frontend dependencies
└── run.bat                     # Standalone Windows browser launcher (supports --build)
```

---

## 🚀 Quick Start (Native Desktop & Web Browser)

### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/DakshinaDhanjaya/CSE-Deep-Analyzer.git
cd CSE-Deep-Analyzer

python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

npm install
npm run build
```

### 2. Verify Build & Tests
```powershell
npx tsc --noEmit
.venv\Scripts\python.exe -m pytest -q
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