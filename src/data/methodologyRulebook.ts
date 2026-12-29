export type RuleCategory = 'scoring' | 'caps' | 'checklist';
export type RuleLanguage = 'en' | 'si';
export type RuleTone = 'emerald' | 'amber' | 'blue' | 'rose' | 'slate';

export interface LocalizedRuleText {
  title: string;
  summary: string;
  details: string[];
  example: string;
}

export interface RulebookEntry {
  letter: string;
  category: RuleCategory;
  badge: string;
  badgeTone: RuleTone;
  tickers: string[];
  en: LocalizedRuleText;
  si: LocalizedRuleText;
}

export const RULEBOOK_CATEGORIES: Array<{
  id: 'all' | RuleCategory;
  enLabel: string;
  siLabel: string;
}> = [
  { id: 'all', enLabel: 'All (A–Z)', siLabel: 'සියල්ල (A–Z)' },
  { id: 'scoring', enLabel: 'A–K: Score Calculation', siLabel: 'A–K: ලකුණු ගණනය' },
  {
    id: 'caps',
    enLabel: 'L–R: Why High Scores Get Capped (Hold | Cap)',
    siLabel: 'L–R: ඉහළ ලකුණු Hold | Cap වන හේතු',
  },
  { id: 'checklist', enLabel: 'S–Z: Pre-Buy Checklist', siLabel: 'S–Z: මිලදී ගැනීමට පෙර පිරික්සුම' },
];

export const METHODOLOGY_RULEBOOK: RulebookEntry[] = [
  {
    letter: 'A',
    category: 'scoring',
    badge: 'SLFRS / LKAS • 5-Gate',
    badgeTone: 'blue',
    tickers: ['COMB.N0000', 'JKH.N0000'],
    en: {
      title: 'Accounting & SLFRS/LKAS Data Foundation',
      summary: 'Quarterly (TTM) and Annual CSE filings verified by the 5-Gate Verifier before scoring.',
      details: [
        'Every extracted report must pass strict balance-sheet identity (Assets = Liabilities + Equity) and unit/currency checks.',
        'TTM (Trailing Twelve Months) combines the latest 4 quarters cleanly without YTD cash-flow double counting.',
      ],
      example: 'Verified DB financials take priority over TV Estimate fallback.',
    },
    si: {
      title: 'SLFRS/LKAS ගිණුම් දත්ත පදනම',
      summary: 'ලකුණු ගණනය කිරීමට පෙර 5-Gate Verifier මඟින් සත්‍යාපනය කළ TTM සහ Annual CSE වාර්තා.',
      details: [
        'සෑම වාර්තාවක්ම Assets = Liabilities + Equity ගිණුම් සමීකරණය සහ LKR ඒකක පරීක්ෂාව සමත් විය යුතුය.',
        'TTM ගණනයේදී YTD මුදල් ප්‍රවාහ දෙවරක් ගණන් වීම වැළැක්වීමේ ආරක්ෂක පරීක්ෂා ක්‍රියාත්මක වේ.',
      ],
      example: 'TV Estimate දත්ත වලට වඩා සත්‍යාපිත DB වාර්තා වලට ප්‍රමුඛතාව ලැබේ.',
    },
  },
  {
    letter: 'B',
    category: 'scoring',
    badge: 'Fair Value (FV)',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'HHL.N0000'],
    en: {
      title: 'Base Intrinsic Fair Value (FV)',
      summary: 'Sector-matched multi-model intrinsic valuation rather than a single generic multiple.',
      details: [
        'General equities blend Graham Number, Peter Lynch Fair Value, NCAVPS, and DDM.',
        'Banks, Diversified Financials, and Insurance use T-bill-anchored Justified P/B (Excess ROE / Residual Income) + Sector P/E + DDM.',
        'When TTM EPS <= 0, asset-backed companies with BVPS > 0 and Debt/Equity < 2.0 receive a conservative 0.60x BVPS P/B floor fallback.',
      ],
      example: 'Outlier models > 4x median are trimmed and Fair Value is capped at 5.0x price.',
    },
    si: {
      title: 'මූලික සැබෑ වටිනාකම — Fair Value (FV)',
      summary: 'එක් සරල අගයක් වෙනුවට එක් එක් අංශයට ගැළපෙන බහු-ආකෘති Fair Value ගණනය.',
      details: [
        'සාමාන්‍ය සමාගම් සඳහා Graham, Lynch, NCAVPS සහ DDM මධ්‍යස්ථ අගය භාවිතා වේ.',
        'Banks, Diversified Financials සහ Insurance සඳහා Justified P/B (Residual Income) + Sector P/E + DDM යොදා ගැනේ.',
        'TTM EPS <= 0 වන නමුත් BVPS > 0 සහ Debt/Equity < 2.0 ඇති සමාගම් සඳහා 0.60x BVPS ආරක්ෂිත පදනමක් ලැබේ.',
      ],
      example: 'අසාමාන්‍ය ඉහළ අගයන් ඉවත් කර Fair Value උපරිමය මිල මෙන් 5.0x කට සීමා කෙරේ.',
    },
  },
  {
    letter: 'C',
    category: 'scoring',
    badge: '.N0000 vs .X0000 • 0.85x',
    badgeTone: 'blue',
    tickers: ['NTB.N0000', 'NTB.X0000', 'RHL.X0000'],
    en: {
      title: 'Canonical Dual-Class Rule (.N0000 vs .X0000)',
      summary: 'Non-voting (.X0000) shares share canonical .N0000 financials with a 15% voting-rights discount.',
      details: [
        '.X0000 tickers always resolve their fundamental reports from the canonical .N0000 voting sibling so fiscal periods never mismatch.',
        'Fair Value is scaled by 0.85x and Composite Score receives a -3.5 pt non-voting discount, while keeping .X0000 price and liquidity.',
      ],
      example: 'NTB.N0000 FV LKR 430.44 -> NTB.X0000 FV LKR 365.65 (2026 TTM parity).',
    },
    si: {
      title: 'ද්විත්ව කොටස් නීතිය (.N0000 vs .X0000)',
      summary: 'ඡන්ද බලය රහිත .X0000 කොටස් .N0000 මූල්‍ය වාර්තා මත 15% වට්ටමකින් (0.85x) අගය කෙරේ.',
      details: [
        '.X0000 කොටස් සෑම විටම .N0000 ප්‍රධාන කොටසේ මූල්‍ය වාර්තා භාවිතා කරන බැවින් කාල පරතර දෝෂ ඇති නොවේ.',
        'Fair Value 0.85x ලෙස ගණනය වන අතර .X0000 මිල සහ ද්‍රවශීලතාව වෙනම සැලකේ (-3.5 pts).',
      ],
      example: 'NTB.N0000 FV 430.44 -> NTB.X0000 FV 365.65 (එකම 2026 TTM වාර්තාව මත).',
    },
  },
  {
    letter: 'D',
    category: 'scoring',
    badge: 'MOS %',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'ELPL.N0000'],
    en: {
      title: 'Margin of Safety (MOS %)',
      summary: 'Percentage discount (+MOS %) or premium (-MOS %) of current market price relative to Fair Value.',
      details: [
        'Positive MOS % indicates the stock trades below estimated intrinsic Fair Value.',
        'Negative MOS % flags overvaluation relative to fundamentals, even if momentum or profitability is strong.',
      ],
      example: 'ELPL.N0000 MOS +38.8% (undervalued) vs SAMP.N0000 MOS -3.8% (above FV).',
    },
    si: {
      title: 'ආරක්ෂිත ආන්තිකය — Margin of Safety (MOS %)',
      summary: 'වත්මන් වෙළඳපොළ මිල Fair Value හා සැසඳීමේදී ඇති වට්ටම (+MOS %) හෝ වැඩිමිල (-MOS %).',
      details: [
        '+MOS % යනු කොටස Fair Value ට වඩා අඩු මිලකට (වට්ටමකට) වෙළඳාම් වන බවයි.',
        '-MOS % යනු සමාගමේ මූලික වටිනාකමට වඩා මිල ඉහළ ගොස් ඇති බව පෙන්වයි.',
      ],
      example: 'ELPL.N0000 MOS +38.8% (වට්ටමක් ඇත) vs SAMP.N0000 MOS -3.8%.',
    },
  },
  {
    letter: 'E',
    category: 'scoring',
    badge: 'V • 33.3% Weight',
    badgeTone: 'emerald',
    tickers: ['COMB.N0000', 'HNB.N0000'],
    en: {
      title: 'Pillar 1: Valuation (V — 33.3% Weight)',
      summary: 'Measures cheapness relative to Sri Lanka 364-day T-bill yields, sector peers, and intrinsic value.',
      details: [
        'Evaluates Earnings Yield spread over risk-free T-bill rate, P/E and P/B vs CSE sector median, own historical P/E, Dividend Yield, and MOS %.',
        'Graham and NCAVPS drivers are excluded for Banks, Diversified Financials, and Insurance where leveraged balance sheets distort industrial formulas.',
      ],
      example: 'High V score (>70) signals attractive valuation vs local fixed-income yields.',
    },
    si: {
      title: 'කුළුණ 1: Valuation — වටිනාකම (V — 33.3% බර)',
      summary: 'ශ්‍රී ලංකා T-bill පොලී අනුපාත, අංශයේ මධ්‍යස්ථ අගයන් සහ Fair Value සමඟ මිල සැසඳීම.',
      details: [
        'Earnings Yield vs T-bill පරතරය, අංශයේ P/E සහ P/B සැසඳුම, Dividend Yield සහ MOS % මෙහිදී මනිනු ලැබේ.',
        'Banks, Diversified Financials සහ Insurance සඳහා Graham හා NCAVPS ගණනයන් ඉවත් කර ඇත.',
      ],
      example: 'V ලකුණ >70 වීම T-bill ආදායමට සාපේක්ෂව ලාභදායී බව පෙන්වයි.',
    },
  },
  {
    letter: 'F',
    category: 'scoring',
    badge: 'Q • 33.3% • Basel III',
    badgeTone: 'blue',
    tickers: ['SAMP.N0000', 'DIAL.N0000'],
    en: {
      title: 'Pillar 2: Quality (Q — 33.3% Weight)',
      summary: 'Profitability, balance-sheet resilience, and sector-calibrated LKAS 7 / Basel III rules.',
      details: [
        'Non-financials score ROE, margins, CFO/Net Profit accrual quality, Sloan Accrual, Debt/Equity, Current Ratio, Piotroski F, and Altman Z\'\'.',
        'Banks & Diversified Financials skip the CFO/Net Profit penalty (LKAS 7 loan/deposit classification) and use Basel III Equity/Assets >=7.5%, ROE >=14%, ROA >=1.1%, Cost/Income <=50%, and Impairment/NII <=22%.',
        'Telecom & Utilities with CFO/NP >= 1.5 and positive ROE skip false Current Ratio < 1.0 distress penalties.',
      ],
      example: 'SAMP.N0000 & DIAL.N0000 retain Safe quality without false LKAS 7 or working-capital traps.',
    },
    si: {
      title: 'කුළුණ 2: Quality — ගුණාත්මකභාවය (Q — 33.3% බර)',
      summary: 'ලාභදායීතාව, ශේෂ පත්‍ර ශක්තිය සහ අංශයට විශේෂිත LKAS 7 / Basel III නීති.',
      details: [
        'සාමාන්‍ය සමාගම් සඳහා ROE, CFO/Net Profit, Sloan Accrual, Debt/Equity, Current Ratio, Piotroski F සහ Altman Z\'\' මනිනු ලැබේ.',
        'Banks සහ Diversified Financials සඳහා LKAS 7 නිසා CFO/NP දඬුවම ඉවත් කර Basel III (>=7.5% Eq/Assets), Cost/Income <=50%, Impairment <=22% යොදා ගැනේ.',
        'CFO/NP >= 1.5 සහ ධන ROE ඇති Telecom/Utilities සඳහා Current Ratio < 1.0 ව්‍යාජ අවදානම් දඬුවම ඉවත් කෙරේ.',
      ],
      example: 'SAMP.N0000 සහ DIAL.N0000 සඳහා නිවැරදි Safe ගුණාත්මක ලකුණු ලැබේ.',
    },
  },
  {
    letter: 'G',
    category: 'scoring',
    badge: 'G • 16.7% Weight',
    badgeTone: 'blue',
    tickers: ['HHL.N0000', 'LFIN.N0000'],
    en: {
      title: 'Pillar 3: Growth (G — 16.7% Weight)',
      summary: 'Tracks top-line revenue, earnings, and book-value compounding consistency.',
      details: [
        'Combines YoY and 3Y CAGR for Revenue, Net Profit, EPS, Operating Profit, and Book Value per share.',
        'Coverage shrinkage pulls sparse-history scores gently toward neutral (50) instead of exaggerating noisy single-year spikes.',
      ],
      example: 'Sustained multi-year EPS & BVPS expansion lifts Growth above 65.',
    },
    si: {
      title: 'කුළුණ 3: Growth — වර්ධනය (G — 16.7% බර)',
      summary: 'ආදායම, ශුද්ධ ලාභය, EPS සහ Book Value අඛණ්ඩව වර්ධනය වීම මනිනු ලැබේ.',
      details: [
        'YoY සහ 3-වසර CAGR (Revenue, Net Profit, EPS, Operating Profit, BVPS) ඒකාබද්ධ කරයි.',
        'දත්ත අඩු අවස්ථාවලදී Coverage Shrinkage මඟින් අසාමාන්‍ය ලකුණු උච්චාවචනයන් පාලනය කරයි.',
      ],
      example: 'අඛණ්ඩ EPS හා BVPS වර්ධනය G ලකුණ 65 ට ඉහළින් තබයි.',
    },
  },
  {
    letter: 'H',
    category: 'scoring',
    badge: 'M • 16.7% • RS 1–99',
    badgeTone: 'amber',
    tickers: ['NDB.N0000', 'COMB.N0000'],
    en: {
      title: 'Pillar 4: Momentum (M — 16.7% Weight)',
      summary: '4-Dimension Technical Confluence plus IBD-style Relative Strength (1–99) vs ASPI.',
      details: [
        'Blends Trend (35% — SMA200, EMA50/200 Golden Cross), Momentum (30% — RSI 14, MACD), Volatility (20% — Bollinger Bands, ATR), and Volume (15% — 20D/60D trend, RVOL).',
        'Includes 52-week range position and 63-day Relative Strength percentile (RS 1–99) against the ASPI index.',
      ],
      example: 'Momentum < 38.0 triggers the Weak Momentum Hold | Cap guard.',
    },
    si: {
      title: 'කුළුණ 4: Momentum — වෙළඳපොළ ප්‍රවේගය (M — 16.7% බර)',
      summary: '4-Dimension Technical Confluence සහ ASPI හා සැසඳෙන RS Rating (1–99).',
      details: [
        'Trend (35%), Momentum (30% — RSI/MACD), Volatility (20% — Bollinger/ATR) සහ Volume (15%) මත ගණනය වේ.',
        'සති 52 මිල පරාසය සහ දින 63 ASPI සාපේක්ෂ ශක්තිය (RS Rating 1–99) ඇතුළත් වේ.',
      ],
      example: 'Momentum < 38.0 නම් Weak Momentum Hold | Cap ක්‍රියාත්මක වේ.',
    },
  },
  {
    letter: 'I',
    category: 'scoring',
    badge: 'L • Risk Modifier',
    badgeTone: 'rose',
    tickers: ['NTB.X0000', 'JKH.N0000'],
    en: {
      title: 'Pillar 5: Liquidity & Risk (L — Penalty Modifier)',
      summary: 'Deducts risk points for thin CSE trading liquidity, high volatility, and red-flag balance sheets.',
      details: [
        'Evaluates average daily LKR turnover, traded-day ratio, 1Y max drawdown, and annualized volatility.',
        'Classifies Safety Tier into Safe, Mod, Caution, or Risk and subtracts a bounded liquidity/risk penalty from the weighted pillar average.',
      ],
      example: 'Thinly traded shares incur a higher L penalty and may receive the Illiq flag.',
    },
    si: {
      title: 'කුළුණ 5: Liquidity & Risk — ද්‍රවශීලතාව හා අවදානම (L)',
      summary: 'අඩු දෛනික ගනුදෙනු පරිමාව, මිල අස්ථාවරත්වය සහ මූල්‍ය අවදානම් සඳහා අඩු කිරීම්.',
      details: [
        'දෛනික LKR පිරිවැටුම, ගනුදෙනු වූ දින අනුපාතය සහ 1Y Max Drawdown පරීක්ෂා කෙරේ.',
        'Safety Tier (Safe, Mod, Caution, Risk) තීරණය කර Composite Score වෙතින් අවදානම් දඬුවම අඩු කරයි.',
      ],
      example: 'ගනුදෙනු අඩු කොටස් සඳහා ඉහළ L දඬුවමක් සහ Illiq ලේබලය හිමි වේ.',
    },
  },
  {
    letter: 'J',
    category: 'scoring',
    badge: 'Macro Overlay',
    badgeTone: 'amber',
    tickers: ['COMB.N0000', 'ELPL.N0000'],
    en: {
      title: 'Sri Lanka Macro & Political Overlay',
      summary: 'Adjusts sector scores for CBSL OPR, CCPI inflation, T-bill yields, FX reserves, and ASPI trend.',
      details: [
        'Scores each sector\'s macro sensitivity into Tailwind, Neut (Neutral), or Head (Headwind).',
        'Applies a bounded macro score tilt so macro cycles inform conviction without overriding strong company fundamentals.',
      ],
      example: 'Banks/Insurance currently sit at Neut while Diversified Financials/F&B face Head.',
    },
    si: {
      title: 'ශ්‍රී ලංකා සාර්ව ආර්ථික බලපෑම (Macro Overlay)',
      summary: 'CBSL පොලී අනුපාත, උද්ධමනය, T-bill ප්‍රතිලාභ, විදේශ සංචිත සහ ASPI ප්‍රවණතාව අනුව ගැළපීම.',
      details: [
        'එක් එක් අංශයට Tailwind, Neut හෝ Head (Headwind) ලෙස සාර්ව ආර්ථික තත්ත්වය නියම කෙරේ.',
        'සීමිත අගයකින් ලකුණු ගැළපීම සිදු කරන අතර සමාගමේ මූලික ශක්තිය සම්පූර්ණයෙන්ම යටපත් නොකරයි.',
      ],
      example: 'Banks/Insurance Neut මට්ටමේ පවතින අතර සමහර අංශ Head මට්ටමේ පවතී.',
    },
  },
  {
    letter: 'K',
    category: 'scoring',
    badge: '0–100 Composite',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'HHL.N0000'],
    en: {
      title: 'Base Composite Score & Pre-Override Rating (0–100)',
      summary: 'Weighted sum of V, Q, G, M minus Liquidity/Risk modifier mapped to institutional rating bands.',
      details: [
        'Default weights: Valuation 33.3%, Quality 33.3%, Growth 16.7%, Momentum 16.7% (Liquidity is penalty-only).',
        'Rating cutoffs: 70.5+ Strong Buy | 60.0–70.4 Buy | 40.0–59.9 Hold | 25.0–39.9 Sell | <25.0 Strong Sell.',
      ],
      example: 'Severe flags (Negative Equity, Altman Distress, Paper-Profit Trap) cap raw composite at <= 49.0.',
    },
    si: {
      title: 'සමස්ත Composite Score (0–100) සහ මූලික ශ්‍රේණිගත කිරීම',
      summary: 'V, Q, G, M බරිත එකතුවෙන් L දඬුවම අඩු කර 0–100 පරිමාණයෙන් ශ්‍රේණිය ලබා දීම.',
      details: [
        'පෙරනිමි බර: Valuation 33.3%, Quality 33.3%, Growth 16.7%, Momentum 16.7%.',
        'ශ්‍රේණි සීමා: 70.5+ Strong Buy | 60.0–70.4 Buy | 40.0–59.9 Hold | 25.0–39.9 Sell | <25.0 Strong Sell.',
      ],
      example: 'බරපතල අවදානම් ඇති විට Composite Score 49.0 ට සීමා කෙරේ.',
    },
  },
  {
    letter: 'L',
    category: 'caps',
    badge: 'Hold | Cap • MOS < 5%',
    badgeTone: 'amber',
    tickers: ['SAMP.N0000', 'SDF.N0000'],
    en: {
      title: 'Overvalued / Insufficient Margin of Safety',
      summary: 'Even a 75+ quality stock is capped at Hold | Cap if market price exceeds Fair Value.',
      details: [
        'Triggered when MOS % < 5.0% (or Valuation pillar < 52.0 when MOS is unavailable).',
        'Protects investors from overpaying for great companies after a sharp rally.',
      ],
      example: 'SAMP.N0000 (Composite 70+, Safe) with MOS -3.8% -> Capped at Hold: Insufficient Margin of Safety.',
    },
    si: {
      title: 'අධි-මිල හෝ ප්‍රමාණවත් MOS නොමැති වීම',
      summary: 'ලකුණු 75+ තිබුණද මිල Fair Value ට වඩා ඉහළ නම් Hold | Cap ලෙස සීමා වේ.',
      details: [
        'MOS % < 5.0% විට (හෝ Valuation < 52.0 විට) මෙම ආරක්ෂක සීමාව ක්‍රියාත්මක වේ.',
        'හොඳ සමාගමකට වුවද අධික මිලක් ගෙවීමෙන් ආයෝජකයා ආරක්ෂා කරයි.',
      ],
      example: 'SAMP.N0000 MOS -3.8% නිසා Hold | Cap ලෙස සටහන් වේ.',
    },
  },
  {
    letter: 'M',
    category: 'caps',
    badge: 'Hold | Cap • Macro',
    badgeTone: 'amber',
    tickers: ['LFIN.N0000', 'ELPL.N0000'],
    en: {
      title: 'Macro Headwind Gate (with High-Conviction Exemption)',
      summary: 'Sector Macro Headwind caps ratings at Hold unless the company clears strict Safe + MOS >= 20% hurdles.',
      details: [
        'Default: macro_stance == Headwind or macro_impact_score <= -12 caps Buy/Strong Buy at Hold.',
        'Exemption: Safe or Mod tier + Composite >= 70.0 + MOS >= 20.0% unlocks Buy despite sector headwinds.',
      ],
      example: 'ELPL.N0000 (71.7, Safe, MOS +38.8%) -> Buy (exempt) vs LFIN.N0000 (79.5, Safe, MOS +6.5%) -> Hold | Cap.',
    },
    si: {
      title: 'සාර්ව ආර්ථික බාධක සීමාව (Macro Headwind Gate)',
      summary: 'අංශයට Macro Headwind ඇති විට Hold වන නමුත් Safe + Composite >= 70 + MOS >= 20% සඳහා නිදහස ලැබේ.',
      details: [
        'සාමාන්‍යයෙන් Headwind හෝ macro_impact <= -12 විට Buy ශ්‍රේණිය Hold ලෙස සීමා කෙරේ.',
        'නමුත් Safe/Mod + Composite >= 70.0 + MOS >= 20.0% සපුරන ශක්තිමත් කොටස් Buy විය හැක.',
      ],
      example: 'ELPL.N0000 (MOS +38.8%) Buy වන අතර LFIN.N0000 (MOS +6.5%) Hold | Cap වේ.',
    },
  },
  {
    letter: 'N',
    category: 'caps',
    badge: 'Hold | Cap • Mom < 38',
    badgeTone: 'amber',
    tickers: ['LOFC.N0000', 'SHAW.N0000', 'RCL.N0000'],
    en: {
      title: 'Downtrend Protection (Stage 3 / Stage 4)',
      summary: 'Blocks Buy signals when Momentum < 38.0 to avoid catching falling knives.',
      details: [
        'Cheap valuation alone is not enough if price is in Weinstein Stage 3 distribution or Stage 4 downtrend below SMA200.',
        'Waits for technical stabilization before allowing Buy/Strong Buy upgrades.',
      ],
      example: 'LOFC.N0000 (73.8, Safe) & SHAW.N0000 (72.9, Safe) -> Capped at Hold: Weak Momentum.',
    },
    si: {
      title: 'පහළ වැටෙන ප්‍රවණතා ආරක්ෂණය (Stage 3 / Stage 4)',
      summary: 'Momentum < 38.0 විට පහළ වැටෙන කොටස් මිලදී ගැනීම වැළැක්වීමට Hold | Cap යොදයි.',
      details: [
        'කොටස ලාභදායී වුවද Stage 3 හෝ Stage 4 පහළ යාමේ ප්‍රවණතාවක සිටී නම් Buy ලබා නොදේ.',
        'මිල ස්ථාවර වී ප්‍රවණතාව හැරෙන තෙක් රැඳී සිටීමට උපකාරී වේ.',
      ],
      example: 'LOFC.N0000 (73.8) සහ SHAW.N0000 (72.9) Weak Momentum නිසා Hold | Cap වේ.',
    },
  },
  {
    letter: 'O',
    category: 'caps',
    badge: 'Hold | Cap • Safety',
    badgeTone: 'rose',
    tickers: ['BALA.N0000', 'ONAL.N0000'],
    en: {
      title: 'Safety & Paper-Profit Trap Gate',
      summary: 'Blocks Buy whenever Safety Tier is Caution/Risk or non-cash revaluation gains lack cash backing.',
      details: [
        'Paper-Profit Trap fires when LKAS 40/41 fair-value gains exceed 50% of PBT AND CFO/Net Profit < 0.50.',
        'High cash-conversion companies (e.g., BALA.N0000 CFO/NP 0.95x) receive Paper-Profit Caution instead of High Risk.',
      ],
      example: 'ONAL.N0000 (PE 3.26x, CFO/NP 0.17x) -> Paper-Profit Trap High Risk.',
    },
    si: {
      title: 'ආරක්ෂක තත්ත්වය සහ Paper-Profit Trap සීමාව',
      summary: 'Safety Tier Caution/Risk නම් හෝ මුදල් ප්‍රවාහ රහිත කඩදාසි ලාභ ඇති විට Buy නතර කරයි.',
      details: [
        'LKAS 40/41 Fair Value ලාභ PBT වලින් 50% ඉක්මවා CFO/Net Profit < 0.50 නම් Paper-Profit Trap ලෙස සැලකේ.',
        'BALA.N0000 (CFO/NP 0.95x) වැනි සැබෑ මුදල් ප්‍රවාහ ඇති සමාගම් ව්‍යාජ High Risk වලින් ආරක්ෂා වේ.',
      ],
      example: 'ONAL.N0000 (CFO/NP 0.17x) -> Paper-Profit Trap High Risk.',
    },
  },
  {
    letter: 'P',
    category: 'caps',
    badge: 'Hold | Cap • Illiq',
    badgeTone: 'rose',
    tickers: ['NTB.X0000', 'CINS.X0000'],
    en: {
      title: 'Illiquidity Gate (Illiq)',
      summary: 'Caps thinly traded equities (L <= 25 / Illiquid flag) where entering or exiting size is difficult.',
      details: [
        'Wide bid-ask spreads and low daily LKR turnover can trap capital even when fundamentals look cheap.',
        'Caps maximum rating so illiquid counters never appear as top institutional Buy ideas.',
      ],
      example: 'NTB.X0000 carries the Illiq cap despite 29%+ voting-sibling MOS.',
    },
    si: {
      title: 'අඩු ද්‍රවශීලතා සීමාව (Illiq Gate)',
      summary: 'දෛනික ගනුදෙනු ඉතා අඩු කොටස් (Illiq) සඳහා Buy/Strong Buy සීමා කෙරේ.',
      details: [
        'අවශ්‍ය විටෙක කොටස් විකුණා මුදල් කර ගැනීමේ අපහසුව (Slippage / Exit Risk) වළක්වයි.',
        'මූලික අගය හොඳ වුවද ප්‍රමාණවත් වෙළඳපොළ ගනුදෙනු නොමැති නම් ශ්‍රේණිය සීමා කෙරේ.',
      ],
      example: 'NTB.X0000 අඩු ගනුදෙනු නිසා Illiq සීමාවට යටත් වේ.',
    },
  },
  {
    letter: 'Q',
    category: 'caps',
    badge: 'Hold | Cap • FV -',
    badgeTone: 'slate',
    tickers: ['KHL.N0000'],
    en: {
      title: 'Missing Fair Value (FV -)',
      summary: 'Prevents Buy ratings when intrinsic Fair Value cannot be reliably anchored.',
      details: [
        'If earnings are negative and leverage is too high (D/E >= 2.0) for the 0.60x BVPS asset floor, Fair Value remains FV -.',
        'Without a verifiable MOS %, institutional rules disallow Buy recommendations.',
      ],
      example: 'Loss-making leveraged companies remain Hold/Sell until profitability or balance sheet recovers.',
    },
    si: {
      title: 'Fair Value නොමැති වීම (FV -)',
      summary: 'සැබෑ වටිනාකම විශ්වාසදායක ලෙස ගණනය කළ නොහැකි විට Buy ශ්‍රේණිය ලබා නොදේ.',
      details: [
        'ලාභ සෘණ වී ණය බර ඉහළ (D/E >= 2.0) නම් 0.60x BVPS පදනමද නොලැබී FV - ලෙස පවතී.',
        'නිශ්චිත MOS % නොමැතිව Buy නිර්දේශ නිකුත් නොකෙරේ.',
      ],
      example: 'අලාභ ලබන අධික ණය ඇති සමාගම් Hold/Sell ලෙස පවතී.',
    },
  },
  {
    letter: 'R',
    category: 'caps',
    badge: 'Hold | Cap • Low Conf',
    badgeTone: 'slate',
    tickers: ['SERV.N0000', 'TRAN.N0000'],
    en: {
      title: 'Low Data Confidence (L)',
      summary: 'Caps stocks with sparse financial filings or missing core ratios out of the 29 institutional metrics.',
      details: [
        'TV Estimate-only rows are capped at Buy (never Strong Buy), and Low-confidence rows are capped at Hold.',
        'Ensures high-conviction ratings are backed by complete, verified SLFRS/LKAS disclosures.',
      ],
      example: 'Upload or Tier-3 verify missing CSE quarterly/annual PDFs to unlock Full Confidence.',
    },
    si: {
      title: 'අඩු දත්ත විශ්වසනීයත්වය (Low Confidence)',
      summary: 'මූලික මූල්‍ය අනුපාත 29 න් වැඩි ප්‍රමාණයක් හිස් නම් Hold | Cap ක්‍රියාත්මක වේ.',
      details: [
        'TV Estimate දත්ත පමණක් ඇති විට උපරිමය Buy වන අතර Low Confidence විට Hold ට සීමා වේ.',
        'සම්පූර්ණ සත්‍යාපිත වාර්තා ඇති සමාගම් වලට පමණක් ඉහළම ශ්‍රේණි හිමි වේ.',
      ],
      example: 'අඩුපාඩු සහිත වාර්තා Tier-3 PDF සත්‍යාපනය මඟින් සම්පූර්ණ කළ හැක.',
    },
  },
  {
    letter: 'S',
    category: 'checklist',
    badge: 'Step 1 • Rating & Safe',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'HHL.N0000'],
    en: {
      title: 'Screener Rating & Safety Check',
      summary: 'Confirm Strong Buy or Buy (without Hold | Cap) paired with Safe or Mod safety tier.',
      details: [
        'Filter the Screener to Rating in [Strong Buy, Buy] and Safety in [Safe, Mod].',
        'Never ignore a Hold | Cap badge—always hover/check why the institutional gate stepped in.',
      ],
      example: 'Start with Safe/Mod + un-capped Buy/Strong Buy candidates.',
    },
    si: {
      title: '1. Screener ශ්‍රේණිය සහ Safety පරීක්ෂාව',
      summary: 'Hold | Cap රහිත Strong Buy හෝ Buy ශ්‍රේණියක් සහ Safe / Mod ආරක්ෂිත මට්ටම තහවුරු කරන්න.',
      details: [
        'Screener හිදී Rating = Strong Buy / Buy සහ Safety = Safe / Mod ලෙස පෙරහන් කරන්න.',
        'Hold | Cap ඇති විට එයට හේතුව (MOS, Macro, Momentum) අනිවාර්යයෙන්ම පරීක්ෂා කරන්න.',
      ],
      example: 'පළමුව Safe/Mod සහ Cap රහිත Buy කොටස් තෝරා ගන්න.',
    },
  },
  {
    letter: 'T',
    category: 'checklist',
    badge: 'Step 2 • MOS >= +15%',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'ELPL.N0000'],
    en: {
      title: 'Target Discount (MOS >= +15% to +20%)',
      summary: 'Enter at a meaningful discount to Intrinsic Fair Value to absorb CSE macro volatility.',
      details: [
        'Target MOS >= +15% for large-cap Safe leaders and >= +20% for cyclical or Macro Headwind sectors.',
        'Avoid chasing stocks where MOS has compressed below +5%.',
      ],
      example: 'NDB.N0000 (+27% MOS) & ELPL.N0000 (+38.8% MOS) provide strong valuation cushions.',
    },
    si: {
      title: '2. ඉලක්කගත වට්ටම (MOS >= +15% සිට +20%)',
      summary: 'CSE වෙළඳපොළ අවදානම් දරාගැනීමට Fair Value ට වඩා ප්‍රමාණවත් වට්ටමකින් ඇතුළු වන්න.',
      details: [
        'ප්‍රමුඛ Safe සමාගම් සඳහා MOS >= +15% ද, Macro Headwind අංශ සඳහා >= +20% ද සුදුසුය.',
        'MOS +5% ට වඩා අඩු වූ කොටස් පසුපස හඹා යාමෙන් වළකින්න.',
      ],
      example: 'NDB.N0000 (+27% MOS) සහ ELPL.N0000 (+38.8% MOS) හොඳ ආරක්ෂාවක් සපයයි.',
    },
  },
  {
    letter: 'U',
    category: 'checklist',
    badge: 'Step 3 • Stage 1 / 2',
    badgeTone: 'blue',
    tickers: ['COMB.N0000', 'HHL.N0000'],
    en: {
      title: 'Uptrend Stage & Timing Badge',
      summary: 'Confirm Weinstein Stage 1 (Base Accumulation) or Stage 2 (Uptrend) with BUY NOW or ACCUMULATE.',
      details: [
        'Stage 2 Advancing stocks above rising SMA150/200 offer the cleanest institutional trend alignment.',
        'If Timing reads WAIT FOR BREAKOUT, set an alert rather than buying prematurely inside resistance.',
      ],
      example: 'BUY NOW (Aligned) = Buy/Strong Buy + safety gates (not illiquid, no cross-check warning, no quarterly deterioration, Smart Money != Distribution) + RS >= 50 + (Stage 2 OR Stage 1 + Bullish + RS >= 60) + Net R:R >= 1.8.',
    },
    si: {
      title: '3. ප්‍රවණතා අදියර සහ Timing ලේබලය',
      summary: 'Stage 1 (Base) හෝ Stage 2 (Uptrend) සමඟ BUY NOW / ACCUMULATE තත්ත්වය තහවුරු කරන්න.',
      details: [
        'SMA150/200 ට ඉහළින් පවතින Stage 2 කොටස් වඩාත් ශක්තිමත් ප්‍රවණතාවක් පෙන්වයි.',
        'WAIT FOR BREAKOUT පෙන්වන විට කලබල නොවී Breakout එක තෙක් රැඳී සිටින්න.',
      ],
      example: 'BUY NOW (Aligned) = Buy/Strong Buy + ආරක්ෂක කොන්දේසි (ද්‍රවශීල, cross-check අනතුරු ඇඟවීම් නැති, කාර්තු පිරිහීම් නැති, Smart Money != Distribution) + RS >= 50 + (Stage 2 හෝ Stage 1 + Bullish + RS >= 60) + Net R:R >= 1.8.',
    },
  },
  {
    letter: 'V',
    category: 'checklist',
    badge: 'Step 4 • RS & Accum',
    badgeTone: 'blue',
    tickers: ['COMB.N0000', 'NDB.N0000'],
    en: {
      title: 'Volume & Smart Money Confirmation',
      summary: 'Verify RS Rating > 60 and genuine accumulation gated for CSE liquidity.',
      details: [
        'Smart Money ACCUMULATION requires 10D Accum Ratio >= 1.50x, RVOL >= 1.15x, Vol Trend 20D/60D >= 0.90x, and 10D avg turnover >= LKR 500,000.',
        'Quiet sideways consolidations are dampened (<= 2.50x) so thin-volume days never fake institutional buying.',
      ],
      example: 'High RS Rating (>70) + ACCUMULATION confirms institutional leadership vs ASPI.',
    },
    si: {
      title: '4. පරිමාව සහ Smart Money තහවුරු කිරීම',
      summary: 'RS Rating > 60 සහ සැබෑ ආයෝජන එකතු වීම (ACCUMULATION) පරීක්ෂා කරන්න.',
      details: [
        'ACCUMULATION සඳහා 10D Accum Ratio >= 1.50x, RVOL >= 1.15x, 20D/60D >= 0.90x සහ දෛනික පිරිවැටුම >= LKR 500,000 අවශ්‍ය වේ.',
        'අඩු පරිමා දින නිසා ව්‍යාජ 10.0x සංඥා ඇති නොවන ලෙස පද්ධතිය සකසා ඇත.',
      ],
      example: 'RS > 70 සහ ACCUMULATION මඟින් ASPI අභිබවා යන ශක්තිය පෙන්වයි.',
    },
  },
  {
    letter: 'W',
    category: 'checklist',
    badge: 'Step 5 • Net R:R >= 1:2',
    badgeTone: 'emerald',
    tickers: ['NDB.N0000', 'HHL.N0000'],
    en: {
      title: 'Worthwhile Net Risk-to-Reward (Net R:R >= 1 : 2.0)',
      summary: 'Require at least 1 : 2.0 reward-to-risk AFTER deducting 2.24% CSE round-trip transaction fees.',
      details: [
        'CSE buy + sell brokerage, SEC, CSE, and CDS levies total ~1.12% each way (2.24% round-trip).',
        'Net Upside % to Target must be at least 2x Net Risk % to Stop-Loss after fees.',
      ],
      example: 'Skip trades with Net R:R < 1.5 even if the company looks fundamentally cheap.',
    },
    si: {
      title: '5. ශුද්ධ අවදානම්-ප්‍රතිලාභ අනුපාතය (Net R:R >= 1 : 2.0)',
      summary: '2.24% CSE ගනුදෙනු ගාස්තු අඩු කළ පසු අවම වශයෙන් 1 : 2.0 ක Net R:R තිබිය යුතුය.',
      details: [
        'CSE මිලදී ගැනීමේ සහ විකිණීමේ මුළු ගාස්තු (1.12% x 2 = 2.24%) ගණනයට ඇතුළත් වේ.',
        'ගාස්තු වලින් පසු Target ලාභය Stop-Loss අවදානම මෙන් දෙගුණයක්වත් විය යුතුය.',
      ],
      example: 'Net R:R < 1.5 වන ගනුදෙනු මඟ හැරීම ආරක්ෂිතය.',
    },
  },
  {
    letter: 'X',
    category: 'checklist',
    badge: 'Step 6 • Entry & Stop',
    badgeTone: 'amber',
    tickers: ['COMB.N0000', 'NDB.N0000'],
    en: {
      title: 'Execution Zone & Stop-Loss Discipline',
      summary: 'Buy inside the calculated Entry Zone and pre-commit to the 2x ATR / support Stop-Loss.',
      details: [
        'Never chase extended breakouts > 5% above Entry Zone High.',
        'Stop-Loss is anchored using 2x ATR(14) and recent swing support so downside per trade stays bounded.',
      ],
      example: 'Use limit orders inside Entry Zone rather than market-chasing thin order books.',
    },
    si: {
      title: '6. ඇතුළු වීමේ කලාපය සහ Stop-Loss විනය',
      summary: 'නියමිත Entry Zone තුළ මිලදී ගෙන 2x ATR Stop-Loss සීමාවට අනුව ක්‍රියා කරන්න.',
      details: [
        'Entry Zone High ට වඩා 5% ඉහළ ගිය පසු කොටස් පසුපස හඹා යාමෙන් වළකින්න.',
        '2x ATR(14) මත පදනම් වූ Stop-Loss මඟින් එක් ගනුදෙනුවක උපරිම අලාභය පාලනය වේ.',
      ],
      example: 'Limit Orders භාවිතා කර Entry Zone තුළ මිලදී ගැනීම වඩාත් සුදුසුය.',
    },
  },
  {
    letter: 'Y',
    category: 'checklist',
    badge: 'Step 7 • AI Audit',
    badgeTone: 'rose',
    tickers: ['ONAL.N0000', 'SHAW.N0000'],
    en: {
      title: 'Yearly/Quarterly AI Red-Flag & One-Off Audit',
      summary: 'Inspect the Signal tab\'s AI Red-Flag section before committing capital.',
      details: [
        'Verify that reported EPS is not inflated by one-off asset disposals, LKAS 40/41 paper gains, or tax reversals.',
        'Check for going-concern notes, qualified audit opinions, related-party receivables, or pending litigation.',
      ],
      example: 'Core Earnings Ex-One-Off strips non-recurring gains automatically when detected.',
    },
    si: {
      title: '7. AI Red-Flag සහ එක්-වරක් ලැබෙන ලාභ පරීක්ෂාව',
      summary: 'මුදල් යෙදවීමට පෙර Signal පිටුවේ AI Red-Flag කොටස පරීක්ෂා කරන්න.',
      details: [
        'වත්කම් විකිණීමේ එක්-වරක් ලැබෙන ලාභ හෝ LKAS 40/41 කඩදාසි ලාභ නිසා EPS ඉහළ ගොස් ඇත්දැයි බලන්න.',
        'විගණන සටහන් (Audit Flags), ණය කොන්දේසි සහ නඩු කටයුතු පිළිබඳව අවධානය යොමු කරන්න.',
      ],
      example: 'Core Earnings මඟින් එක්-වරක් ලැබෙන ලාභ ඉවත් කර සැබෑ ඉපැයීම් පෙන්වයි.',
    },
  },
  {
    letter: 'Z',
    category: 'checklist',
    badge: 'Step 8 • Sizing',
    badgeTone: 'slate',
    tickers: ['Portfolio Optimizer'],
    en: {
      title: 'Zero Over-Concentration (Portfolio Allocation)',
      summary: 'Size positions via the Optimizer tab respecting sector caps and max position weights.',
      details: [
        'Use the Optimizer tab (1.12% fee-aware share sizing + 2,500-path Monte Carlo) to avoid over-allocating to a single sector.',
        'All outputs are strictly educational quantitative research—not licensed investment advice.',
      ],
      example: 'Diversify across uncorrelated CSE sectors rather than concentrating in one macro theme.',
    },
    si: {
      title: '8. අධික ඒකරාශී වීම වැළැක්වීම (Portfolio Allocation)',
      summary: 'Optimizer පිටුව හරහා අංශ සීමා සහ උපරිම කොටස් බරට අනුව ආයෝජනය බෙදා හරින්න.',
      details: [
        '1.12% ගාස්තු සහ 2,500 Monte Carlo අනුකරණ සහිත Optimizer මඟින් නිවැරදි කොටස් ප්‍රමාණය ගණනය කරන්න.',
        'මෙය අධ්‍යාපනික සහ ප්‍රමාණාත්මක පර්යේෂණ මෙවලමක් පමණක් වන අතර බලපත්‍රලාභී මූල්‍ය උපදෙස් නොවේ.',
      ],
      example: 'එක් අංශයකට පමණක් සීමා නොවී විවිධ CSE අංශ අතර ආයෝජනය බෙදා හරින්න.',
    },
  },
];
