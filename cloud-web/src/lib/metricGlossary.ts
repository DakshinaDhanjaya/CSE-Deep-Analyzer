export interface GlossaryEntry {
  term: string;
  summary: string;
  guidance?: string;
}

const ENTRIES: Record<string, GlossaryEntry> = {
  'fair value': {
    term: 'Intrinsic Fair Value',
    summary: 'Blended long-term value estimate combining applicable valuation models adjusted for share class and balance-sheet quality.',
    guidance: 'Compare against current price to judge upside or overvaluation.',
  },
  'net r:r': {
    term: 'Net R:R (Fee-Adjusted)',
    summary: 'Reward-to-risk ratio from entry to target vs stop-loss after deducting ~2.24% CSE round-trip fees.',
    guidance: '≥ 2.0× attractive · 1.2–2.0× fair · < 1.2× weak.',
  },
  'macro 1y r:r': {
    term: 'Macro 1Y R:R',
    summary: 'Expected 1-year upside to Bull case divided by downside to Bear case under the active Sri Lanka macro backdrop.',
    guidance: 'Distinct from short-term trade stop/target Net R:R.',
  },
  'mos %': {
    term: 'Margin of Safety (MoS %)',
    summary: 'Percentage discount of current market price relative to Intrinsic Fair Value.',
    guidance: '≥ +15% undervalued · −15% to +15% fair · ≤ −15% overvalued.',
  },
  'base mos': {
    term: 'Base MoS %',
    summary: 'Baseline Margin of Safety before bank justified-multiple or non-voting (.X0000 0.85×) adjustments.',
  },
  '1y macro range': {
    term: '1Y Macro-Conditioned Range (≠ Intrinsic FV)',
    summary: 'Scenario-based 1-year Bear / Base / Bull price band reflecting Sri Lanka macro conditions, volatility & downside asymmetry.',
    guidance: 'Short-to-medium horizon range — not long-term Intrinsic Fair Value.',
  },
  '95% risk': {
    term: '95% Downside Risk',
    summary: 'Tail downside estimate (5th percentile 1-year loss) accounting for asymmetric negative macro shocks.',
    guidance: 'Lower magnitude is safer; >35% indicates elevated risk.',
  },
  'ret shift': {
    term: 'Macro Return Shift',
    summary: 'Expected 1-year return tilt added or subtracted based on sector sensitivity to Sri Lanka macro conditions.',
    guidance: 'Positive = tailwind · Negative = headwind.',
  },
  'beneish m-score': {
    term: 'Beneish M-Score',
    summary: 'Earnings-manipulation screen evaluating receivables, margins, asset quality, growth & accruals.',
    guidance: '≤ −2.22 clean · > −1.78 elevated manipulation risk.',
  },
  "altman z''": {
    term: "Altman Z''-Score",
    summary: 'Insolvency and balance-sheet distress indicator tailored for emerging markets.',
    guidance: '> 2.60 safe · 1.10–2.60 caution zone · < 1.10 distress risk (not used for banks).',
  },
  'piotroski f-score': {
    term: 'Piotroski F-Score (0–9)',
    summary: 'Financial strength checklist covering profitability, leverage, liquidity & operating efficiency.',
    guidance: '7–9 strong · 4–6 average · 0–3 weak.',
  },
  ccr: {
    term: 'Cash Conversion (CCR)',
    summary: 'Operating Cash Flow divided by Net Profit, checking whether reported profit converts into real cash.',
    guidance: '≥ 0.9× healthy · < 0.6× accrual-heavy warning.',
  },
  '5y cash conv': {
    term: '5Y Cash Conversion (CCR)',
    summary: 'Five-year cumulative Operating Cash Flow divided by cumulative Net Profit.',
    guidance: '≥ 0.8× strong cash reality · < 0.6× weak cash backing.',
  },
  ivol: {
    term: 'Annualized IVOL',
    summary: 'Stock-specific volatility after stripping out broad Colombo ASPI market swings.',
    guidance: 'Lower indicates steadier price behavior.',
  },
  'mdd (252d)': {
    term: '252D Max Drawdown',
    summary: 'Largest peak-to-trough percentage drop over the past trading year.',
    guidance: '≥ 50% severe volatility · ≥ 75% excluded by risk shield.',
  },
  vcp: {
    term: 'VCP Tightness',
    summary: 'Volatility Contraction Pattern score measuring how tightly recent price swings are narrowing.',
    guidance: 'Lower values signal coiled breakout bases.',
  },
  'rs rating': {
    term: 'RS Rating (1–99 vs ASPI)',
    summary: 'Percentile rank of recent price strength relative to the Colombo All Share Price Index (ASPI).',
    guidance: '≥ 70 market leader · < 30 laggard.',
  },
  'rvol 20d': {
    term: 'Relative Volume (20D)',
    summary: 'Latest session trading volume compared with its 20-day average.',
    guidance: '≥ 1.5× elevated activity · < 0.5× quiet session.',
  },
  '10d accum': {
    term: '10D Smart Money Flow',
    summary: 'Up-day volume versus down-day volume over the past 10 sessions, cross-checked with money flow.',
    guidance: '≥ 1.25× accumulation · ≤ 0.65× (with selling pressure) distribution.',
  },
  'amihud illiq': {
    term: 'Liquidity Impact Cost (60D)',
    summary: 'Average daily price movement per LKR traded — measures how much orders move the share price.',
    guidance: 'Lower = deeper liquidity and easier exits.',
  },
  'avg tov': {
    term: 'Average Daily Turnover',
    summary: 'Typical LKR value traded per day on the CSE.',
    guidance: '≥ Rs. 5M liquid · < Rs. 0.5M thin trading risk.',
  },
  'days traded': {
    term: 'Days Traded (60D)',
    summary: 'Percentage of the last 60 market sessions with active trading volume.',
    guidance: '≥ 80% active · < 65% illiquid risk.',
  },
  'justified p/b': {
    term: 'Bank Justified P/B',
    summary: 'Fair price-to-book multiple derived from normalized ROE, growth & Cost of Equity: (ROE − g) / (Ke − g).',
    guidance: 'Core anchor for Banks, Finance & Insurance.',
  },
  graham: {
    term: 'Graham Number',
    summary: 'Conservative intrinsic value benchmark: √(22.5 × EPS × BVPS).',
    guidance: 'Not applicable to Banks or Insurance companies.',
  },
  ncavps: {
    term: 'NCAVPS (Net-Net)',
    summary: 'Net Current Asset Value per share: (Current Assets − Total Liabilities) / Shares.',
    guidance: 'Asset-backing liquidation floor for non-financials.',
  },
  lynch: {
    term: 'Peter Lynch Fair Value',
    summary: 'Earnings-power benchmark scaling EPS by sustainable growth and dividend yield.',
    guidance: 'Best suited for steady profitable growers.',
  },
  ddm: {
    term: 'Dividend Discount Model (DDM)',
    summary: 'Present value of future expected dividends discounted at Cost of Equity (Ke).',
    guidance: 'Best suited for consistent dividend payers.',
  },
  'sector p/e': {
    term: 'Sector P/E Anchor',
    summary: 'Normalized EPS valued at the peer sector median P/E multiple.',
    guidance: 'Shows relative valuation versus CSE industry peers.',
  },
  ke: {
    term: 'Cost of Equity (Ke)',
    summary: 'Required annual shareholder return based on Sri Lanka 1Y T-Bill yield, stock Beta & equity risk premium.',
    guidance: 'Higher Ke lowers intrinsic valuation multiples.',
  },
  'normalized roe': {
    term: 'Normalized ROE (5Y Median)',
    summary: 'Five-year median return on equity smoothing out peak or one-off earnings years.',
    guidance: 'ROE consistently above Ke builds long-term value.',
  },
  'stage 1–4': {
    term: 'Market Stage (1–4)',
    summary: 'Stage 1 Basing · Stage 2 Advancing Uptrend · Stage 3 Topping · Stage 4 Declining Downtrend.',
    guidance: 'Stage 2 favors entries; Stage 4 caps Strong Buy and blocks Optimizer.',
  },
  'dual-class 0.85x': {
    term: 'Non-Voting Share Discount (0.85×)',
    summary: 'CSE .X0000 non-voting shares reflect a 15% governance/liquidity discount versus voting .N0000 shares.',
  },
  'value trap': {
    term: 'Value Trap Check',
    summary: 'Flags cheap valuation multiples accompanied by weakening profitability or downward momentum.',
    guidance: 'Active warning blocks Optimizer allocation and trade targets.',
  },
  'stale >18m': {
    term: 'Filing Freshness (>18m)',
    summary: 'Flags companies whose latest available financial statement is older than 18 months.',
  },
  'q-drop': {
    term: 'Quarterly Earnings Trend',
    summary: 'Checks for sharp year-over-year drops in recent quarterly revenue or net profit.',
  },
  'optimizer gate': {
    term: 'Portfolio Risk Shield',
    summary: 'Checks rating, safety tier, liquidity, drawdown, earnings quality, trend stage & data completeness before Portfolio Optimizer selection.',
  },
  'fv < px': {
    term: 'Overvalued (FV < Price)',
    summary: 'Intrinsic Fair Value sits below the current market price, leaving no positive target upside.',
  },
  'no fv': {
    term: 'No Fair Value Available',
    summary: 'Insufficient financial history to calculate a reliable Fair Value target.',
  },
  'no data': {
    term: 'Insufficient History',
    summary: 'Price or financial statement history is incomplete for sizing entry, stop-loss and target.',
  },
  'high risk': {
    term: 'Blocked: High Risk / Sell',
    summary: 'Trade targets and R:R ratios are suppressed on Sell, Strong Sell, High Risk, or Avoid ratings.',
  },
};

function normalizeKey(raw: string): string {
  return raw
    .toLowerCase()
    .replace(/×/g, 'x')
    .replace(/’/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

export function lookupGlossary(term: string): GlossaryEntry | null {
  const k = normalizeKey(term);
  if (ENTRIES[k]) return ENTRIES[k];
  if (k.includes('fair value') && !k.includes('lynch')) return ENTRIES['fair value'];
  if (k.includes('net r:r') || k === 'r:r') return ENTRIES['net r:r'];
  if (k.includes('macro 1y r:r') || k.includes('macro r:r')) return ENTRIES['macro 1y r:r'];
  if (k.includes('base mos')) return ENTRIES['base mos'];
  if (k.includes('mos')) return ENTRIES['mos %'];
  if (k.includes('macro range') || k.includes('1y macro')) return ENTRIES['1y macro range'];
  if (k.includes('95%') || k.includes('downside risk')) return ENTRIES['95% risk'];
  if (k.includes('ret shift') || k.includes('return shift')) return ENTRIES['ret shift'];
  if (k.includes('beneish')) return ENTRIES['beneish m-score'];
  if (k.includes('altman') || k.includes("z''")) return ENTRIES["altman z''"];
  if (k.includes('piotroski') || k.includes('f-score')) return ENTRIES['piotroski f-score'];
  if (k.includes('5y cash conv')) return ENTRIES['5y cash conv'];
  if (k.includes('ccr') || k.includes('cash conv')) return ENTRIES['ccr'];
  if (k.includes('ivol')) return ENTRIES['ivol'];
  if (k.includes('mdd') || k.includes('drawdown')) return ENTRIES['mdd (252d)'];
  if (k.includes('vcp')) return ENTRIES['vcp'];
  if (k.includes('rs rating') || k.includes('rs vs aspi')) return ENTRIES['rs rating'];
  if (k.includes('rvol')) return ENTRIES['rvol 20d'];
  if (k.includes('accum') || k.includes('smart money')) return ENTRIES['10d accum'];
  if (k.includes('amihud') || k.includes('illiq')) return ENTRIES['amihud illiq'];
  if (k.includes('avg tov') || k.includes('turnover')) return ENTRIES['avg tov'];
  if (k.includes('days traded') || k.includes('zero-vol')) return ENTRIES['days traded'];
  if (k.includes('justified p/b')) return ENTRIES['justified p/b'];
  if (k.includes('graham')) return ENTRIES['graham'];
  if (k.includes('ncav')) return ENTRIES['ncavps'];
  if (k.includes('lynch')) return ENTRIES['lynch'];
  if (k.includes('ddm') || k.includes('dividend discount')) return ENTRIES['ddm'];
  if (k.includes('sector p/e')) return ENTRIES['sector p/e'];
  if (k === 'ke' || k.includes('cost of equity')) return ENTRIES['ke'];
  if (k.includes('normalized roe') || k.includes('5y roe')) return ENTRIES['normalized roe'];
  if (k.includes('stage')) return ENTRIES['stage 1–4'];
  if (k.includes('0.85') || k.includes('dual-class') || k.includes('.x0000')) return ENTRIES['dual-class 0.85x'];
  if (k.includes('value trap')) return ENTRIES['value trap'];
  if (k.includes('stale') || k.includes('freshness')) return ENTRIES['stale >18m'];
  if (k.includes('q-drop') || k.includes('deterioration') || k.includes('quarterly trend')) return ENTRIES['q-drop'];
  if (k.includes('optimizer') || k.includes('shield')) return ENTRIES['optimizer gate'];
  if (k.includes('fv < px') || k.includes('overvalued')) return ENTRIES['fv < px'];
  if (k.includes('no fv') || k.includes('no target')) return ENTRIES['no fv'];
  if (k.includes('no data')) return ENTRIES['no data'];
  if (k.includes('high risk') || k.includes('sell') || k.includes('avoid')) return ENTRIES['high risk'];
  return null;
}

export function formatExactLkr(val: number | null | undefined): string | undefined {
  if (val == null || !Number.isFinite(val)) return undefined;
  return `Rs. ${val.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
}

export function formatCompactLkrSmart(val: number | null | undefined): {
  short: string;
  exact?: string;
} {
  if (val == null || !Number.isFinite(val)) return { short: 'Not reported' };
  const abs = Math.abs(val);
  const exact = formatExactLkr(val);
  if (abs >= 1e9) return { short: `Rs. ${(val / 1e9).toFixed(2)}B`, exact };
  if (abs >= 1e6) return { short: `Rs. ${(val / 1e6).toFixed(1)}M`, exact };
  if (abs >= 1e3) return { short: `Rs. ${(val / 1e3).toFixed(0)}K`, exact };
  return { short: `Rs. ${val.toFixed(0)}`, exact };
}
