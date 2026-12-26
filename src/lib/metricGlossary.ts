export interface GlossaryEntry {
  term: string;
  summary: string;
  guidance?: string;
}

const ENTRIES: Record<string, GlossaryEntry> = {
  'net r:r': {
    term: 'Net R:R (Fee-Adjusted)',
    summary: 'Reward-to-risk ratio from entry to target vs stop-loss after deducting ~2.24% CSE round-trip fees.',
    guidance: '≥ 2.0× attractive · 1.2–2.0× fair · < 1.2× weak.',
  },
  'macro 1y r:r': {
    term: 'Macro 1Y R:R',
    summary: 'Expected 1-year upside to Bull case divided by downside to Bear case under the active SL macro regime.',
    guidance: 'Higher indicates skewed upside; distinct from trade stop/target Net R:R.',
  },
  'mos %': {
    term: 'Margin of Safety (MoS %)',
    summary: 'Discount of current market price relative to authoritative Intrinsic Fair Value.',
    guidance: '≥ +15% undervalued · −15% to +15% fair · ≤ −15% overvalued.',
  },
  'base mos': {
    term: 'Base MoS %',
    summary: 'Pre-adjustment Margin of Safety before post-blend bank or voting-class (.X0000 0.85×) adjustments.',
  },
  '1y macro range': {
    term: '1Y Macro-Conditioned Range (≠ Intrinsic FV)',
    summary: 'Scenario-based 1-year Bear / Base / Bull price band reflecting SL macro conditions, volatility & asymmetry.',
    guidance: 'Do not confuse with long-term Intrinsic Fair Value.',
  },
  '95% risk': {
    term: '95% Downside Risk',
    summary: 'Tail downside estimate (5th percentile 1-year loss) incorporating asymmetric negative macro shocks.',
    guidance: 'Lower magnitude is safer; >35% indicates elevated downside risk.',
  },
  'ret shift': {
    term: 'Macro Return Shift',
    summary: 'Expected 1-year return tilt added or subtracted based on sector sensitivity to the current SL macro regime.',
    guidance: 'Positive = tailwind · Negative = headwind.',
  },
  'cov %': {
    term: 'Macro / Pillar Coverage %',
    summary: 'Share of underlying indicators currently populated with verified non-missing data.',
    guidance: '≥ 75% reliable · < 50% lower conviction.',
  },
  'beneish m-score': {
    term: 'Beneish M-Score (M5)',
    summary: 'Statistical earnings-manipulation screen using receivables, margins, asset quality, growth & accruals.',
    guidance: '≤ −2.22 clean · > −1.78 elevated manipulation risk.',
  },
  "altman z''": {
    term: "Altman Z''-Score",
    summary: 'Emerging-market insolvency/distress predictor using liquidity, retained earnings, EBIT & book equity.',
    guidance: '> 2.60 safe · 1.10–2.60 grey · < 1.10 distress risk (not used for banks).',
  },
  'piotroski f-score': {
    term: 'Piotroski F-Score (0–9)',
    summary: 'Financial strength checklist across profitability, leverage/liquidity, and operating efficiency.',
    guidance: '7–9 strong · 4–6 average · 0–3 weak.',
  },
  ccr: {
    term: 'Cash Conversion Ratio (CCR)',
    summary: 'Operating Cash Flow divided by Net Profit, checking if accounting earnings convert into real cash.',
    guidance: '≥ 0.9× healthy · < 0.6× weak accrual-heavy earnings.',
  },
  '5y cash conv': {
    term: '5Y Cumulative Cash Conversion',
    summary: 'Five-year total Operating Cash Flow divided by total Net Profit to smooth single-year working-capital swings.',
    guidance: '≥ 0.8× strong cash reality · < 0.6× earnings quality warning.',
  },
  ivol: {
    term: 'Annualized IVOL',
    summary: 'Idiosyncratic (stock-specific) volatility after removing broad market ASPI variance.',
    guidance: 'Lower means steadier price action; high IVOL often signals speculative noise.',
  },
  'mdd (252d)': {
    term: '252D Max Drawdown',
    summary: 'Worst peak-to-trough percentage drop over the past ~1 trading year.',
    guidance: '≥ 50% severe volatility · ≥ 75% blocks Portfolio Optimizer entry.',
  },
  vcp: {
    term: 'VCP Tightness',
    summary: 'Volatility Contraction Pattern score measuring how tightly recent price swings are compressing.',
    guidance: 'Lower values signal coiled breakout bases.',
  },
  'rs rating': {
    term: 'RS Rating (1–99 vs ASPI)',
    summary: 'Percentile rank of recent price strength relative to the Colombo All Share Price Index (ASPI).',
    guidance: '≥ 70 leader · < 30 laggard.',
  },
  'rvol 20d': {
    term: 'Relative Volume (20D)',
    summary: 'Latest trading volume compared to its 20-day average.',
    guidance: '≥ 1.5× breakout/institutional activity · < 0.5× quiet session.',
  },
  '10d accum': {
    term: '10D Smart Money Accumulation',
    summary: 'Ratio of up-day volume to down-day volume over the last 10 trading sessions.',
    guidance: '≥ 1.25× accumulation · ≤ 0.65× (with negative CMF) distribution.',
  },
  'amihud illiq': {
    term: 'Amihud Illiquidity (60D)',
    summary: 'Average daily absolute price move per LKR traded — measures price impact cost of executing trades.',
    guidance: 'Lower = deeper liquidity · Higher = slippage risk.',
  },
  'avg tov': {
    term: 'Average Daily Turnover',
    summary: 'Typical LKR value traded per day; critical on the CSE to ensure you can enter and exit cleanly.',
    guidance: '≥ Rs. 5M institutional · < Rs. 0.5M illiquid risk.',
  },
  'days traded': {
    term: 'Days Traded (60D)',
    summary: 'Percentage of the last 60 market sessions where the stock traded non-zero volume.',
    guidance: '≥ 80% active · < 65% (>35% zero-vol) blocks Optimizer.',
  },
  'justified p/b': {
    term: 'Bank Justified P/B',
    summary: 'Gordon-style fair price-to-book multiple: (Normalized ROE − g) / (Cost of Equity − g).',
    guidance: 'Primary valuation anchor for Banks, Finance & Insurance.',
  },
  graham: {
    term: 'Graham Number',
    summary: 'Classic conservative intrinsic estimate: √(22.5 × EPS × BVPS).',
    guidance: 'Excluded for Banks/Financials where book leverage behaves differently.',
  },
  ncavps: {
    term: 'NCAVPS (Net-Net)',
    summary: 'Net Current Asset Value per share: (Current Assets − Total Liabilities) / Shares.',
    guidance: 'Deep-value liquidation floor for asset-rich non-financials.',
  },
  lynch: {
    term: 'Peter Lynch Fair Value',
    summary: 'Earnings-power estimate scaling EPS by sustainable growth and dividend yield.',
    guidance: 'Works best for steady profitable compounders.',
  },
  ddm: {
    term: 'Dividend Discount Model (DDM)',
    summary: 'Present value of expected future dividends discounted at Cost of Equity (Ke).',
    guidance: 'Meaningful only for consistent dividend payers.',
  },
  'sector p/e': {
    term: 'Sector P/E Anchor',
    summary: 'Normalized EPS multiplied by the peer sector median P/E multiple.',
    guidance: 'Provides relative valuation context against CSE peers.',
  },
  ke: {
    term: 'Cost of Equity (Ke)',
    summary: 'Required annual shareholder return estimated from CBSL 1Y T-Bill Rf + Beta × Market Risk Premium.',
    guidance: 'Higher Ke lowers DCF/DDM/Justified P/B fair values.',
  },
  'normalized roe': {
    term: 'Normalized ROE (5Y Median)',
    summary: 'Median return on equity across 5 years to prevent peak-cycle or one-off earnings distortion.',
    guidance: 'Sustained ROE > Ke creates shareholder value.',
  },
  'stage 1–4': {
    term: 'Stan Weinstein Market Stage',
    summary: 'Stage 1 Basing · Stage 2 Advancing/Uptrend · Stage 3 Topping · Stage 4 Declining/Downtrend.',
    guidance: 'Stage 2 favors entries; Stage 4 blocks Strong Buy & Optimizer.',
  },
  'dual-class 0.85x': {
    term: 'Dual-Class Non-Voting Discount (0.85×)',
    summary: 'CSE .X0000 non-voting shares apply a 15% liquidity/governance discount vs voting .N0000 intrinsic value.',
  },
  'value trap': {
    term: 'Value Trap Shield',
    summary: 'Flags stocks that look statistically cheap on P/E or P/B while profitability or price trends deteriorate.',
    guidance: 'ACTIVE blocks Optimizer entry & trade R:R targets.',
  },
  'stale >18m': {
    term: 'Severely Stale Filing (>18m)',
    summary: 'Effective financial report used for scoring is older than 18 months.',
    guidance: 'Update or extract a newer filing before acting.',
  },
  'q-drop': {
    term: 'Quarterly Deterioration',
    summary: 'Detects sharp year-over-year contraction in recent quarterly revenue or net profit.',
    guidance: 'Review latest interim filing for cyclical vs structural decline.',
  },
  'optimizer gate': {
    term: 'Portfolio Optimizer Eligibility',
    summary: 'Shared Institutional Trap Shield verifying rating, safety, liquidity, drawdown, Beneish, stage & confidence.',
    guidance: 'Excluded stocks remain visible in Screener for transparency.',
  },
  'fv < px': {
    term: 'Blocked: FV < Price',
    summary: 'Intrinsic Fair Value sits below current market price, leaving no positive target upside.',
  },
  'no fv': {
    term: 'Blocked: No Fair Value',
    summary: 'Insufficient verified earnings/book inputs to compute a reliable Fair Value target.',
  },
  'no data': {
    term: 'Blocked: No Data',
    summary: 'Missing price history, ATR, or fundamental coverage needed to size stop-loss and target.',
  },
  'high risk': {
    term: 'Blocked: High Risk / Sell',
    summary: 'Trade targets and R:R ratios are suppressed whenever Rating is Sell/Strong Sell, High Risk, or Avoid.',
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
  // Partial / prefix smart match for dynamic block reasons & aliases
  if (k.includes('net r:r') || k === 'r:r') return ENTRIES['net r:r'];
  if (k.includes('macro 1y r:r')) return ENTRIES['macro 1y r:r'];
  if (k.includes('base mos')) return ENTRIES['base mos'];
  if (k.includes('mos')) return ENTRIES['mos %'];
  if (k.includes('macro range') || k.includes('1y macro')) return ENTRIES['1y macro range'];
  if (k.includes('95%') || k.includes('downside risk')) return ENTRIES['95% risk'];
  if (k.includes('ret shift') || k.includes('return shift')) return ENTRIES['ret shift'];
  if (k.includes('cov %') || k.includes('coverage')) return ENTRIES['cov %'];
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
  if (k.includes('accum')) return ENTRIES['10d accum'];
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
  if (k.includes('stale')) return ENTRIES['stale >18m'];
  if (k.includes('q-drop') || k.includes('deterioration')) return ENTRIES['q-drop'];
  if (k.includes('optimizer')) return ENTRIES['optimizer gate'];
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
