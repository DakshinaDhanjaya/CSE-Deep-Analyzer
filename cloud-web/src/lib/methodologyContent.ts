export type GlossaryCategory =
  | 'Valuation & Ratios'
  | 'Scores & Safety'
  | 'Signals & Playbooks'
  | 'Trade Levels & Fees'
  | 'Macro & Sectors'
  | 'Portfolio & Risk'
  | 'Data & Share Classes';

export const GLOSSARY_CATEGORIES: Array<'All' | GlossaryCategory> = [
  'All',
  'Valuation & Ratios',
  'Scores & Safety',
  'Signals & Playbooks',
  'Trade Levels & Fees',
  'Macro & Sectors',
  'Portfolio & Risk',
  'Data & Share Classes',
];

export interface GlossaryItem {
  id: string;
  term: string;
  si?: string;
  category: GlossaryCategory;
  definition: string;
  formula?: string;
  guidance?: string;
}

export interface Top10PillarDoc {
  key: string;
  name: string;
  weightPct: number;
  graceDays: number;
  measures: string;
  sources: string;
}

export const TOP10_PILLAR_DOCS: Top10PillarDoc[] = [
  {
    key: 'rates_curve',
    name: 'CBSL Rates & Curve',
    weightPct: 18,
    graceDays: 14,
    measures: 'Overnight Policy Rate (OPR), Statutory Reserve Ratio (SRR), AWPR lending rates, and 364-day T-Bill yields.',
    sources: 'Central Bank of Sri Lanka (CBSL) Policy Rates & Indicators',
  },
  {
    key: 'inflation',
    name: 'Inflation (CCPI)',
    weightPct: 14,
    graceDays: 45,
    measures: 'Headline year-on-year price growth versus the ~5% target. Monthly CBSL CCPI takes priority over annual IMF/World Bank CPI.',
    sources: 'Department of Census & Statistics / CBSL (monthly CCPI); IMF & World Bank (annual fallback)',
  },
  {
    key: 'fx_usd_lkr',
    name: 'FX (USD/LKR)',
    weightPct: 13,
    graceDays: 3,
    measures: 'Spot US Dollar to Sri Lankan Rupee exchange rate pressure affecting importers, exporters, and USD-denominated costs.',
    sources: 'CBSL Exchange Rates & ExchangeRate-API',
  },
  {
    key: 'reserves_cover',
    name: 'FX Reserves & Cover',
    weightPct: 10,
    graceDays: 45,
    measures: 'Gross official foreign exchange reserves (USD billions) paired with the current account balance (% of GDP).',
    sources: 'CBSL External Sector Performance; World Bank',
  },
  {
    key: 'fiscal_tax',
    name: 'Fiscal & Tax Policy',
    weightPct: 10,
    graceDays: 180,
    measures: 'Government overall fiscal balance as a percentage of GDP, tracking deficit consolidation and tax policy pressure.',
    sources: 'IMF DataMapper (Sri Lanka Fiscal Profile)',
  },
  {
    key: 'imf_debt',
    name: 'IMF & Debt',
    weightPct: 9,
    graceDays: 180,
    measures: 'Public gross debt-to-GDP ratio tracking medium-term sovereign solvency and debt sustainability.',
    sources: 'IMF DataMapper (Sri Lanka Debt Profile)',
  },
  {
    key: 'gdp_credit',
    name: 'GDP & Credit',
    weightPct: 8,
    graceDays: 180,
    measures: 'Real annual GDP growth combined with 30-day Colombo ASPI market momentum as a real-activity proxy.',
    sources: 'IMF DataMapper, World Bank & CSE ASPI index history',
  },
  {
    key: 'remittances_tourism',
    name: 'Remittances & Tourism',
    weightPct: 7,
    graceDays: 45,
    measures: 'Year-on-year growth in workers’ remittances and tourism earnings supporting domestic demand and FX inflows.',
    sources: 'CBSL External Sector Performance; SLTDA',
  },
  {
    key: 'commodities_freight',
    name: 'Commodities & Freight',
    weightPct: 6,
    graceDays: 14,
    measures: 'Brent crude oil level and fuel-import shock score for Sri Lanka as a net energy importer.',
    sources: 'ICE Brent benchmark & EconomyNext / public market feeds',
  },
  {
    key: 'political_regulatory',
    name: 'Political & Regulatory',
    weightPct: 5,
    graceDays: 21,
    measures: 'Bounded policy-continuity signal derived from verifiable IMF EFF review status and sovereign credit rating updates.',
    sources: 'IMF EFF Review disclosures & Fitch / Moody’s / S&P / ADB notices (capped at 5% weight)',
  },
];

export interface ActionStatusDoc {
  status: string;
  tone: 'emerald' | 'amber' | 'rose' | 'neutral';
  summary: string;
  criteria: string;
}

export const ACTION_STATUS_DOCS: ActionStatusDoc[] = [
  {
    status: 'BUY NOW (Aligned)',
    tone: 'emerald',
    summary: 'Fundamental rating, chart trend, liquidity, volume flow, and fee-adjusted Net R:R all align.',
    criteria: 'Buy/Strong Buy rating · Not illiquid · No cross-check warning · No YoY quarterly earnings drop ≤ −30% · Flow ≠ Distribution · RS ≥ 50 · Stage 2 (or Stage 1 + Bullish + RS ≥ 60) · Net R:R ≥ 1.80×.',
  },
  {
    status: 'ACCUMULATE (Value Dip)',
    tone: 'emerald',
    summary: 'High-safety, deeply discounted company trading in a basing or neutral dip rather than a Stage 2 breakout.',
    criteria: 'Buy/Strong Buy rating · Safe tier · Margin of Safety ≥ 20% · Flow ≠ Distribution · Chart neutral or basing.',
  },
  {
    status: 'WAIT FOR BREAKOUT',
    tone: 'amber',
    summary: 'Strong fundamentals exist, but timing, trend, flow, liquidity, or Net R:R is not yet aligned for immediate entry.',
    criteria: 'Triggered for Buy/Strong Buy stocks in Stage 4, Net R:R < 1.80×, Distribution flow, Illiquid order book, active cross-check warning, or quarterly YoY earnings deterioration.',
  },
  {
    status: 'TRADER MOMENTUM',
    tone: 'neutral',
    summary: 'Strong technical trend leader whose valuation caps its fundamental rating at Hold.',
    criteria: 'Hold rating · Safe/Moderate tier · Liquid · Stage 2 uptrend · RS ≥ 75 · 10D Accumulation flow.',
  },
  {
    status: 'WATCHLIST',
    tone: 'neutral',
    summary: 'Mixed or neutral fundamental and technical profile — monitor for a stronger catalyst or deeper discount.',
    criteria: 'Stocks that do not meet active entry, momentum, or avoid/exit criteria.',
  },
  {
    status: 'AVOID / EXIT',
    tone: 'rose',
    summary: 'Capital-preservation signal where risk flags, weak ratings, or distribution dominate.',
    criteria: 'Sell/Strong Sell rating, High Risk safety tier, Value Trap Risk, or weak-fundamental Stage 4 downtrend paired with Distribution.',
  },
];

export interface PlaybookDoc {
  name: string;
  criteria: string;
}

export const PLAYBOOK_DOCS: PlaybookDoc[] = [
  {
    name: 'BUY NOW (Aligned)',
    criteria: 'Shortcut filter showing only stocks whose live action status is BUY NOW (Aligned).',
  },
  {
    name: 'Buffett Moat',
    criteria: 'Verified filing data · Safe tier · Buy/Strong Buy · MoS ≥ 20% · Quality ≥ 70 · ROE ≥ 14% or ROIC ≥ 12% · Zero red flags.',
  },
  {
    name: 'Minervini Leader',
    criteria: 'Liquid (Liquidity ≥ 55) · Safe/Moderate · Stage 2 uptrend · RS ≥ 75 · Within 18% of 52-week high · Accumulation or tight VCP (≤ 0.80) · Growth ≥ 50 · Net R:R ≥ 1.50×.',
  },
  {
    name: 'Lynch GARP',
    criteria: 'Safe/Moderate · Buy/Strong Buy · Growth ≥ 58 · Valuation ≥ 60 · MoS ≥ 10% · P/E between 2.5× and 15.0× · PEG ≤ 1.15 (when available).',
  },
  {
    name: 'Dividend Fortress',
    criteria: 'Safe/Moderate · Strong Buy / Buy / Hold · Dividend yield 5.5%–18.0% · Consistent payout history (≥ 3 of 5 years or Aristocrat) · MoS ≥ 0% · Zero solvency/profit red flags.',
  },
  {
    name: 'Smart Money Accum',
    criteria: 'Shortcut filter showing equities with 10-day Smart Money Flow classified as Accumulation (up-day volume outpacing down-day volume).',
  },
];

export const GLOSSARY_ITEMS: GlossaryItem[] = [
  // Valuation & Ratios
  {
    id: 'revenue',
    term: 'Revenue / NII',
    si: 'ආදායම',
    category: 'Valuation & Ratios',
    definition: 'Total sales or turnover before expenses. For Banks, Diversified Financials, and Insurance, Net Interest Income (NII) or core insurance revenue is used instead.',
    guidance: 'Steady multi-year growth generally supports stronger business durability.',
  },
  {
    id: 'ebit',
    term: 'EBIT',
    si: 'මෙහෙයුම් ලාභය',
    category: 'Valuation & Ratios',
    definition: 'Earnings Before Interest and Taxes — measures core operating profit before financing costs and taxes.',
    guidance: 'Higher EBIT relative to revenue signals stronger pricing power and cost control.',
  },
  {
    id: 'eps',
    term: 'EPS (TTM)',
    si: 'කොටසකට ඉපැයීම',
    category: 'Valuation & Ratios',
    definition: 'Earnings Per Share over the trailing 12 months: net profit attributable to ordinary shareholders divided by shares issued.',
    guidance: 'Higher EPS growth supports higher intrinsic valuation over time.',
  },
  {
    id: 'pe',
    term: 'P/E Ratio',
    si: 'මිල-ඉපැයීම් අනුපාතය',
    category: 'Valuation & Ratios',
    definition: 'Share price divided by trailing 12-month EPS, showing how many rupees investors pay for each rupee of annual earnings.',
    formula: 'Price ÷ TTM EPS',
    guidance: 'Lower generally implies cheaper valuation; compare against sector median P/E rather than across different industries.',
  },
  {
    id: 'pb',
    term: 'P/B Ratio',
    si: 'මිල-පොත් වටිනාකම',
    category: 'Valuation & Ratios',
    definition: 'Share price divided by Book Value per Share (net assets / shareholders’ equity per share).',
    formula: 'Price ÷ Book Value per Share',
    guidance: 'Below 1.0× means the stock trades under accounting net asset value. Key anchor for Banks and asset-heavy firms.',
  },
  {
    id: 'roe',
    term: 'ROE / Normalized ROE',
    si: 'කොටස් හිමියන්ගේ ප්‍රාග්ධන ප්‍රතිලාභය',
    category: 'Valuation & Ratios',
    definition: 'Return on Equity measures net profit generated per rupee of shareholders’ equity. Normalized ROE uses a 5-year median to smooth one-off peaks.',
    formula: 'Net Profit ÷ Shareholders’ Equity',
    guidance: 'ROE consistently above Cost of Equity (Ke) compounds shareholder value.',
  },
  {
    id: 'roa',
    term: 'ROA / ROIC / ROCE',
    category: 'Valuation & Ratios',
    definition: 'Capital-efficiency ratios measuring profit earned on total assets (ROA), invested capital (ROIC), or capital employed (ROCE).',
    guidance: 'Higher values indicate more efficient capital allocation; less prone to leverage distortion than ROE.',
  },
  {
    id: 'net-margin',
    term: 'Net Margin',
    category: 'Valuation & Ratios',
    definition: 'Percentage of revenue left as net profit after operating expenses, interest, and taxes (omitted for Banks/Insurance where NII rules apply).',
    formula: 'Net Profit ÷ Revenue × 100',
    guidance: 'Higher and steadier margins cushion against cost inflation.',
  },
  {
    id: 'de',
    term: 'D/E (Debt-to-Equity)',
    category: 'Valuation & Ratios',
    definition: 'Total debt divided by shareholders’ equity, indicating financial leverage (not used as a primary filter for Banks).',
    formula: 'Total Debt ÷ Shareholders’ Equity',
    guidance: 'Lower is generally safer, especially during high Sri Lankan interest-rate cycles.',
  },
  {
    id: 'interest-coverage',
    term: 'Interest Coverage',
    category: 'Valuation & Ratios',
    definition: 'How many times operating profit (EBIT) covers annual interest expense.',
    formula: 'EBIT ÷ Interest Expense',
    guidance: '≥ 3.0× healthy · < 1.0× triggers a severe solvency cap (composite capped at 49.0 and rating capped at Hold).',
  },
  {
    id: 'fcf',
    term: 'FCF & FCF Yield',
    si: 'නිදහස් මුදල් ප්‍රවාහය',
    category: 'Valuation & Ratios',
    definition: 'Free Cash Flow is cash generated from operations after capital expenditures (CapEx). FCF Yield divides FCF by market capitalization.',
    formula: 'Operating Cash Flow − CapEx',
    guidance: 'Positive, growing FCF supports sustainable dividends, debt reduction, and expansion.',
  },
  {
    id: 'ccr',
    term: 'Cash Conv (CCR) / 5Y Cash Conv',
    category: 'Valuation & Ratios',
    definition: 'Cash Conversion Ratio checks whether accounting profits actually turn into real operating cash flow.',
    formula: 'Operating Cash Flow ÷ Net Profit',
    guidance: '≥ 0.9× healthy (≥ 0.8× over 5Y) · < 0.6× indicates weak cash backing; weak 5Y CCR caps Strong Buy at Buy.',
  },
  {
    id: 'div-yield',
    term: 'Div Yield (Dividend Yield)',
    category: 'Valuation & Ratios',
    definition: 'Annual dividends per share expressed as a percentage of the current share price.',
    formula: 'Annual DPS ÷ Price × 100',
    guidance: 'Very high yields (>18%) warrant checking for one-off special payouts or falling share prices.',
  },
  {
    id: 'ev-ebitda',
    term: 'EV/EBIT & EV/EBITDA',
    category: 'Valuation & Ratios',
    definition: 'Enterprise Value (market cap + debt − cash) divided by operating earnings before interest/tax (or depreciation/amortization).',
    guidance: 'Lower generally implies cheaper valuation while accounting for debt load.',
  },
  {
    id: 'fair-value',
    term: 'Intrinsic FV (Fair Value)',
    category: 'Valuation & Ratios',
    definition: 'Blended long-term value estimate combining applicable valuation models adjusted for balance-sheet quality and share class (.X0000 0.85×).',
    guidance: 'Compare with current market price to judge discount (upside) or premium (overvaluation).',
  },
  {
    id: 'mos',
    term: 'MoS % / Base MoS %',
    category: 'Valuation & Ratios',
    definition: 'Margin of Safety measures how far below (positive) or above (negative) Intrinsic Fair Value a stock trades. Base MoS % shows the pre-adjustment baseline.',
    formula: '(Fair Value − Price) ÷ Fair Value × 100',
    guidance: '≥ +15% undervalued · −15% to +15% fair · ≤ −15% overvalued.',
  },
  {
    id: 'justified-pb',
    term: 'Bank Justified P/B',
    category: 'Valuation & Ratios',
    definition: 'Gordon-style fair price-to-book anchor used for Banks, Diversified Financials, and Insurance companies instead of Graham/NCAVPS.',
    formula: '(Normalized ROE − g) ÷ (Cost of Equity − g)',
    guidance: 'When P/B trades below Justified P/B, the bank may be undervalued relative to its return on equity.',
  },
  {
    id: 'graham-ncavps',
    term: 'Graham Number / NCAVPS / Lynch / DDM',
    category: 'Valuation & Ratios',
    definition: 'Supporting valuation anchors: Graham Number √(22.5×EPS×BVPS), NCAVPS liquidation floor, Peter Lynch earnings-growth benchmark, and Dividend Discount Model (DDM).',
    guidance: 'Models are selected automatically by sector type (e.g., Graham/NCAVPS excluded for Banks & Insurance).',
  },
  {
    id: 'ke',
    term: 'Cost of Equity (Ke)',
    category: 'Valuation & Ratios',
    definition: 'Minimum annual return shareholders require given Sri Lanka’s risk-free rate (T-Bill yield), stock beta, and equity risk premium.',
    guidance: 'Higher interest rates lift Ke, reducing present value estimates.',
  },
  {
    id: 'beta',
    term: 'Beta (vs ASPI)',
    category: 'Valuation & Ratios',
    definition: 'Measures how sharply a stock moves relative to broad Colombo All Share Price Index (ASPI) swings.',
    guidance: '1.0 moves with ASPI · >1.2 more volatile · <0.8 more defensive.',
  },
  {
    id: 'parent-pb',
    term: 'Parent P/B',
    category: 'Valuation & Ratios',
    definition: 'Price-to-book computed using equity attributable strictly to parent shareholders (excluding non-controlling/minority interests).',
    guidance: 'Useful for Sri Lankan conglomerates with partly owned subsidiaries.',
  },

  // Scores & Safety
  {
    id: 'composite',
    term: 'Composite Score (Base vs Macro-Adjusted)',
    category: 'Scores & Safety',
    definition: 'Overall 0–100 quantitative score blending Valuation (30%), Quality (25%), Growth (20%), and Momentum (15%), auto-normalized across available pillars, minus Liquidity penalty and optional SL Macro adjustment (±6.0 pts cap).',
    guidance: 'Toggle "Apply SL Macro" in the Screener to compare pure Base Composite vs Macro-Adjusted Composite.',
  },
  {
    id: 'pillars',
    term: 'V / Q / G / M Pillars',
    category: 'Scores & Safety',
    definition: 'Four core composite pillars: V = Valuation (30), Q = Quality (25), G = Growth (20), M = Momentum (15). Liquidity (default 10 setting) acts as a risk/penalty modifier rather than a bonus weight.',
    guidance: 'Requires ≥ 2 usable metrics per pillar; low-coverage pillars shrink toward neutral (full coverage at 80%).',
  },
  {
    id: 'ratings',
    term: 'Rating Tiers (Strong Buy → Strong Sell)',
    category: 'Scores & Safety',
    definition: 'Standard score bands: Strong Buy (≥ 70.5), Buy (≥ 60), Hold (≥ 40), Sell (≥ 25), Strong Sell (< 25). Safety, freshness, macro headwinds, and Stage 4 downtrends can cap a rating.',
    guidance: 'Always read Rating alongside Action Status and Safety Tier.',
  },
  {
    id: 'inv-conviction',
    term: 'Inv / Trader Conviction',
    category: 'Scores & Safety',
    definition: 'Dual conviction view separating long-term Investor Conviction (fundamentals, safety, MoS) from shorter-term Trader Setup score (momentum, stage, liquidity).',
    guidance: 'High Inv + Low Trader often means a quality company awaiting better chart timing.',
  },
  {
    id: 'safety-tier',
    term: 'Safety Tier (Safe / Moderate / Caution / High Risk)',
    category: 'Scores & Safety',
    definition: 'Balance-sheet and earnings-quality classification summarizing solvency, audit flags, leverage, cash backing, and distress indicators.',
    guidance: 'High Risk caps composite at 54.0, suppresses trade targets, and blocks Optimizer inclusion.',
  },
  {
    id: 'hard-caps',
    term: 'Hard Risk Caps (35 / 49 / 54)',
    category: 'Scores & Safety',
    definition: 'Automatic maximum composite scores enforced on severe red flags: Negative Equity or Going Concern (35.0 & Sell cap); Altman Distress, Paper-Profit Trap, or Interest Coverage < 1.0× (49.0 & Hold cap); High Risk tier (54.0).',
  },
  {
    id: 'beneish',
    term: 'Beneish M-Score',
    category: 'Scores & Safety',
    definition: 'Forensic accounting screen detecting aggressive revenue recognition, rising receivables, margin compression, or heavy accruals.',
    guidance: '≤ −2.22 clean · > −1.78 elevated earnings-manipulation risk (triggers Optimizer Trap Shield).',
  },
  {
    id: 'altman',
    term: "Altman Z''-Score",
    category: 'Scores & Safety',
    definition: 'Emerging-market insolvency and balance-sheet distress model designed for non-financial companies.',
    guidance: '> 2.60 safe · 1.10–2.60 caution · < 1.10 distress zone (caps score at 49.0 and rating at Hold).',
  },
  {
    id: 'piotroski',
    term: 'Piotroski F-Score (0–9)',
    category: 'Scores & Safety',
    definition: 'Nine-point fundamental checklist evaluating profitability, leverage, liquidity, and operating efficiency trends.',
    guidance: '7–9 strong · 4–6 average · ≤ 2 weak (triggers Hold cap).',
  },
  {
    id: 'value-trap',
    term: 'Value Trap',
    category: 'Scores & Safety',
    definition: 'Warning flag triggered when cheap valuation multiples (low P/E or P/B) mask deteriorating earnings, weak profitability, or sustained downtrend.',
    guidance: 'Blocks actionable trade targets and triggers Optimizer exclusion.',
  },
  {
    id: 'paper-profit',
    term: 'Paper-Profit Trap',
    category: 'Scores & Safety',
    definition: 'Flagged when non-cash fair-value revaluation gains make up more than 50% of profit before tax.',
    guidance: 'Caps composite score at 49.0 and rating at Hold.',
  },
  {
    id: 'illiquid',
    term: 'Illiquid / Avg TOV',
    category: 'Scores & Safety',
    definition: 'Avg TOV is typical daily LKR turnover traded on the CSE. Illiquid flags thinly traded stocks where orders face wide spreads or exit risk.',
    guidance: '≥ Rs. 5M/day generally liquid · < Rs. 0.5M/day thin trading risk (blocked by Optimizer Trap Shield).',
  },
  {
    id: 'stale-18m',
    term: 'Stale >18m / Filing Freshness',
    category: 'Scores & Safety',
    definition: 'Flags companies whose latest verified financial statement is outdated (>365–450 days triggers caution; >18 months severely stale).',
    guidance: 'Severely stale filings cap Buy/Strong Buy at Hold and exclude the stock from Optimizer allocation.',
  },
  {
    id: 'confidence',
    term: 'Confidence (High / Medium / Low)',
    category: 'Scores & Safety',
    definition: 'Indicates completeness and freshness of the underlying financial metrics used to score a stock — not a prediction of future profit.',
  },

  // Signals & Playbooks
  {
    id: 'buy-now',
    term: 'BUY NOW (Aligned)',
    category: 'Signals & Playbooks',
    definition: 'Highest-alignment action status: Buy/Strong Buy fundamentals match Stage 2 uptrend (or Stage 1 bullish RS ≥ 60), non-Distribution flow, liquid trading, no warnings, and Net R:R ≥ 1.80×.',
    guidance: 'Indicates research alignment, not a guarantee or personal buy advice.',
  },
  {
    id: 'accumulate',
    term: 'ACCUMULATE (Value Dip)',
    category: 'Signals & Playbooks',
    definition: 'Safe-tier Buy/Strong Buy stock with Margin of Safety ≥ 20% trading in a neutral or basing dip without Distribution flow.',
  },
  {
    id: 'wait',
    term: 'WAIT / WAIT FOR BREAKOUT',
    category: 'Signals & Playbooks',
    definition: 'Strong fundamental stock held back by timing or market conditions — e.g., Stage 4 downtrend, Net R:R below 1.80×, Distribution flow, low liquidity, or quarterly earnings dip.',
    guidance: 'Explains why a "Buy"-rated stock can simultaneously display "WAIT".',
  },
  {
    id: 'trader-momentum',
    term: 'TRADER MOMENTUM',
    category: 'Signals & Playbooks',
    definition: 'Hold-rated stock displaying Stage 2 leadership (RS ≥ 75), Safe/Moderate tier, liquidity, and 10D Accumulation.',
  },
  {
    id: 'watchlist-avoid',
    term: 'WATCHLIST / AVOID / EXIT',
    category: 'Signals & Playbooks',
    definition: 'WATCHLIST marks neutral setups awaiting catalysts. AVOID / EXIT marks Sell/Strong Sell, High Risk, Value Trap, or weak Stage 4 stocks under Distribution.',
  },
  {
    id: 'stage-1-4',
    term: 'Market Stage (Stage 1–4)',
    category: 'Signals & Playbooks',
    definition: 'Classic price-cycle classification: Stage 1 (Basing), Stage 2 (Advancing Uptrend), Stage 3 (Topping), Stage 4 (Declining Downtrend).',
    guidance: 'Stage 4 blocks actionable trade targets (shows Ref badge instead) and triggers Optimizer exclusion.',
  },
  {
    id: 'rs-rating',
    term: 'RS Rating / RS vs ASPI',
    category: 'Signals & Playbooks',
    definition: 'Relative Strength percentile (1–99) ranking a stock’s price performance against the broad CSE All Share Price Index (ASPI) over recent months.',
    guidance: '≥ 70 market leader · < 30 lagging the index.',
  },
  {
    id: 'smart-money',
    term: 'Flow: Accum / Neutral / Dist',
    category: 'Signals & Playbooks',
    definition: '10-day Smart Money Flow compares up-day trading volume against down-day volume (Accum = Accumulation ≥ 1.25×, Dist = Distribution ≤ 0.65× with selling pressure).',
  },
  {
    id: 'rvol',
    term: 'RVOL (20D)',
    category: 'Signals & Playbooks',
    definition: 'Relative Volume comparing latest trading session volume against its 20-day moving average.',
    guidance: '≥ 1.5× elevated market interest · < 0.5× quiet session.',
  },
  {
    id: 'tech-tags',
    term: 'GC / OS / OB / BB_BREAK / VOL',
    category: 'Signals & Playbooks',
    definition: 'Compact technical badges: GC (Golden Cross, EMA50 above EMA200), OS (RSI Oversold < 35), OB (RSI Overbought), BB_BREAK (price above upper Bollinger Band), VOL (Volume Spike).',
  },
  {
    id: 'vcp-52w',
    term: '52W % & VCP Tightness',
    category: 'Signals & Playbooks',
    definition: '52W % shows distance below the 52-week high. VCP (Volatility Contraction Pattern) measures how tightly recent price swings are coiling (lower = tighter base).',
  },
  {
    id: 'ema-rsi-macd',
    term: 'EMA 9/21/50/200 · RSI · MACD',
    category: 'Signals & Playbooks',
    definition: 'Standard trend and momentum indicators: Exponential Moving Averages (EMA), 14-day Relative Strength Index (RSI), and Moving Average Convergence Divergence (MACD).',
  },
  {
    id: 'playbooks',
    term: 'Playbooks (Buffett / Minervini / Lynch / Dividend)',
    category: 'Signals & Playbooks',
    definition: 'Pre-built multi-condition screens: Buffett Moat (Safe + MoS ≥ 20% + Quality ≥ 70), Minervini Leader (Stage 2 + RS ≥ 75 + tight base), Lynch GARP (Growth ≥ 58 + low P/E/PEG), Dividend Fortress (5.5%–18% sustainable yield).',
  },

  // Trade Levels & Fees
  {
    id: 'sl-target',
    term: 'SL (Stop-Loss) & T (Target Price)',
    category: 'Trade Levels & Fees',
    definition: 'SL is the formula-derived downside exit level (ATR/swing-based). T is the upside target price, capped at min(Fair Value, 2× Price) when deriving reference levels.',
    guidance: 'Partial displays such as "SL X · T —" appear when a valid stop-loss exists but Fair Value does not exceed the fee hurdle.',
  },
  {
    id: 'net-rr',
    term: 'Net R:R (Fee-Adjusted)',
    category: 'Trade Levels & Fees',
    definition: 'Net reward-to-risk ratio deducting realistic ~2.24% CSE round-trip transaction fees (~1.12% buy + ~1.12% sell; 1.023× breakeven hurdle).',
    formula: '((Target − Price)/Price × 100 − 2.24) ÷ ((Price − SL)/Price × 100 + 2.24)',
    guidance: '≥ 2.0× strong · 1.2–2.0× moderate · < 1.2× weak (capped at 15.0×).',
  },
  {
    id: 'ref-badge',
    term: 'Ref Badge (Reference Display)',
    category: 'Trade Levels & Fees',
    definition: 'Muted amber "Ref" tag shown beside SL, T, or Net R:R when a stock is blocked by an action gate (e.g., Stage 4). Shows the exact underlying formula math read-only without overriding the safety gate.',
  },
  {
    id: 'gate-reasons',
    term: 'FV < Px · No FV · No Data · Stage 4',
    category: 'Trade Levels & Fees',
    definition: 'Explicit reasons why an actionable Net R:R is gated or uncomputable: FV < Px (Fair Value below 1.023× Price), No FV (insufficient financials), No Data (incomplete history), Stage 4 (downtrend), Sell, High Risk, Stale >18m, Value Trap.',
  },
  {
    id: 'cse-fees',
    term: 'CSE Round-Trip Fee (~2.24% / 1.023×)',
    category: 'Trade Levels & Fees',
    definition: 'Standard Sri Lankan equity brokerage, SEC, CDS, CSE, and Share Transaction Levy estimate (~1.12% each way). Any trade needs > +2.3% gross move to clear breakeven.',
  },
  {
    id: 'entry-zone',
    term: 'Entry Zone',
    category: 'Trade Levels & Fees',
    definition: 'Estimated price range derived from recent technical support/breakout structure for staging an entry evaluation.',
  },

  // Macro & Sectors
  {
    id: 'top10-macro',
    term: 'top10_v2_calibrated (SL Macro Engine)',
    category: 'Macro & Sectors',
    definition: 'Current 10-pillar Sri Lanka macroeconomic & policy framework scored from −100 to +100 using weighted official indicators, freshness decay, and capped political continuity (5%).',
    guidance: 'Bounded equity composite impact is ±6.0 points so fundamentals remain the primary rating driver.',
  },
  {
    id: 'legacy-6f',
    term: 'Legacy 6-Factor Score',
    category: 'Macro & Sectors',
    definition: 'Older 6-category snapshot summary score kept for backward compatibility inside synced snapshot metadata. Always distinguished from the live Top-10 Calibrated score.',
  },
  {
    id: 'ccpi-imf',
    term: 'CCPI vs IMF CPI',
    category: 'Macro & Sectors',
    definition: 'CCPI is the latest monthly headline year-on-year inflation reading from CBSL/DCS. IMF CPI is the IMF’s full-year annual projection. Both are labeled with their exact periods and are never mixed silently.',
  },
  {
    id: 'macro-coverage',
    term: 'Coverage % & Freshness Decay',
    category: 'Macro & Sectors',
    definition: 'Coverage % shows the freshness-weighted share of Top-10 pillars populated with verified data (≤90d release-date guard prevents stale readings from pretending to be today). Missing sources remain "Missing" — never fabricated.',
  },
  {
    id: 'vol-mult',
    term: 'VolMult (Volatility Multiplier)',
    category: 'Macro & Sectors',
    definition: 'Global tail-risk scaling factor in [0.85×, 1.40×] reflecting broad Sri Lankan macro stress or relief.',
    guidance: '> 1.0× widens downside risk assumptions during stressed macro conditions.',
  },
  {
    id: 'sector-stance',
    term: 'Macro Impact (Tailwind / Neutral / Headwind)',
    category: 'Macro & Sectors',
    definition: 'Sector-specific macro score from −100 to +100 combining all 10 pillar scores via sector sensitivity betas plus active tilt. ≥ +12 Tailwind · −12 to +12 Neutral · ≤ −12 Headwind.',
  },
  {
    id: 'delta-num',
    term: 'Delta (×10 num.) & Raw Ratio',
    category: 'Macro & Sectors',
    definition: 'Inside the Macro Reference & Audit modal, Delta (×10 num.) shows each pillar’s weighted numerator contribution scaled by 10 for readability. Dividing sum(Delta ÷ 10) by the denominator yields Raw Ratio.',
    formula: 'Raw Ratio = sum(beta × score × weight × freshness × confidence) ÷ sum(|beta| × weight × freshness × confidence)',
  },
  {
    id: 'negative-fx-beta',
    term: 'Negative FX Beta (Exporter Tailwind)',
    category: 'Macro & Sectors',
    definition: 'Export-oriented sectors (e.g., Software & Services, Apparel, Hotels) carry negative USD/LKR betas — so a negative Rupee-weakness pillar score multiplies to a positive tailwind.',
  },
  {
    id: 'macro-1y-range',
    term: '1Y Macro-Conditioned Range & Macro 1Y R:R',
    category: 'Macro & Sectors',
    definition: 'Scenario-based 1-year Bear / Base / Bull price band reflecting Sri Lanka macro sensitivity and asymmetric downside shocks. Distinct from long-term Intrinsic Fair Value.',
    guidance: 'Macro 1Y R:R compares expected 1Y Bull upside against Bear downside.',
  },
  {
    id: 'macro-audit',
    term: 'Reference & Audit Modal (ⓘ / Why?)',
    category: 'Macro & Sectors',
    definition: 'Read-only popup showing exact pillar scores, official source links, release dates, keyword-matching rules, and per-pillar sector contributions. Explicitly states when no news article matched.',
  },

  // Portfolio & Risk
  {
    id: 'hhi',
    term: 'HHI (Diversification Score)',
    category: 'Portfolio & Risk',
    definition: 'Herfindahl–Hirschman Index summing squared sector percentage weights (0–10,000). Lower values indicate broader sector diversification.',
    formula: 'sum(sector_weight_pct²)',
    guidance: '≤ 1,800 with ≥ 5 sectors = Excellent · ≤ 2,500 with ≥ 4 = Good · ≤ 3,500 = Moderate · > 3,500 = Concentrated.',
  },
  {
    id: 'xirr-exp-ret',
    term: 'Expected Return / Projected XIRR',
    category: 'Portfolio & Risk',
    definition: 'Blended annual return estimate combining weighted equity expected returns with your risk-free (T-Bill/fixed-income) allocation percentage. Stored as Projected XIRR in saved scenarios.',
    guidance: 'Scenario projection only — not a guaranteed future return.',
  },
  {
    id: 'sharpe',
    term: 'Sharpe Ratio',
    category: 'Portfolio & Risk',
    definition: 'Risk-adjusted excess return earned per unit of estimated portfolio volatility above the risk-free rate.',
    formula: '(Expected Return − Risk-Free Rate) ÷ Expected Volatility',
    guidance: 'Higher indicates better expected reward relative to portfolio swings.',
  },
  {
    id: 'trap-shield',
    term: 'Institutional Trap Shield',
    category: 'Portfolio & Risk',
    definition: 'Optimizer pre-filter that removes Beneish flags, Value Traps, Stale >18m filings, Illiquid stocks, severe 252D drawdowns (≥ 75%), High Risk tier, Sell ratings, and Stage 3/4 downtrends.',
  },
  {
    id: 'crisis-aristocrat',
    term: 'Crisis Survivor & Dividend Aristocrat',
    category: 'Portfolio & Risk',
    definition: 'Optimizer quality badges highlighting companies with Crisis Survival Score ≥ 80 or consistent multi-year dividend payout records.',
  },
  {
    id: 'mdd',
    term: 'MDD (252D Max Drawdown)',
    category: 'Portfolio & Risk',
    definition: 'Largest peak-to-trough percentage drop observed over the past 252 trading sessions (~1 market year).',
    guidance: '≥ 50% severe volatility · ≥ 75% automatically excluded by the Optimizer Trap Shield.',
  },
  {
    id: 'sip-wealth',
    term: 'Projected Wealth Range (Bull / Base / Bear)',
    category: 'Portfolio & Risk',
    definition: 'Deterministic compounding chart projecting lump-sum capital plus optional monthly SIP contributions over your chosen horizon using expected return ± scaled volatility.',
  },

  // Data & Share Classes
  {
    id: 'dual-class',
    term: '.N0000 (Voting) vs .X0000 (Non-Voting)',
    category: 'Data & Share Classes',
    definition: 'Dual-class Colombo Stock Exchange ordinary shares sharing identical underlying company earnings. Non-voting .X0000 shares lack AGM voting rights and apply a 0.85× valuation adjustment.',
  },
  {
    id: 'sp-sl20',
    term: 'S&P SL20',
    category: 'Data & Share Classes',
    definition: 'Flagship index badge marking the 20 largest and most liquid stocks listed on the Colombo Stock Exchange.',
  },
  {
    id: 'fye',
    term: 'FYE (Fiscal Year-End)',
    category: 'Data & Share Classes',
    definition: 'The calendar month in which a company closes its annual financial year (commonly March or December on the CSE).',
  },
  {
    id: 'synced-snapshot',
    term: 'Read-Only Synced Snapshot',
    category: 'Data & Share Classes',
    definition: 'Cloud Web displays periodically synced verified CSE ordinary equities, daily end-of-day prices, and official macro releases — not live intraday order-book quotes. Non-equity units (.U0000), rights (.R0000), and 0-equity buckets such as Listed Equity are excluded from equity screener and sector views.',
  },
  {
    id: 'consolidated',
    term: 'Consolidated Group Priority',
    category: 'Data & Share Classes',
    definition: 'When a company reports both Group (consolidated) and standalone Company financial statements, Group statements are prioritized for comparability.',
  },
  {
    id: 'cross-check',
    term: 'Cross-Check Warning',
    category: 'Data & Share Classes',
    definition: 'Flag raised when computed ratios from filed statements diverge materially from external market snapshot feeds; temporarily holds BUY NOW until verified.',
  },
];
