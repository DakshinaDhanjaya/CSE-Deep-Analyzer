export interface QuantInsights {
  investorConviction: number | null;
  traderSetup: number | null;
  timelineTier: string | null;
  annualYearsCount: number | null;
  revCagr5y: number | null; // decimal (0.15 = 15%)
  realRevCagr5y: number | null; // decimal
  epsCagr5y: number | null; // decimal
  bvpsCagr5y: number | null; // decimal
  profitableYearsRatio: number | null; // decimal (0..1)
  roe5yMedian: number | null; // percent
  roic5yMedian: number | null; // percent
  gpToAssets: number | null; // ratio
  roiic5y: number | null; // decimal
  ccr5yCum: number | null; // ratio (x)
  shareDilution5yPct: number | null; // percent
  earningsStability: number | null; // 0..100
  crisisSurvival: number | null; // 0..100
  qRevYoyPct: number | null; // percent
  qNpYoyPct: number | null; // percent
  qYoyGrowthStreak: number | null;
  quarterlyDeterioration: boolean;
  dividendYearsPaid5y: string | null;
  dividendAristocrat: boolean;
  tbillRfUsed: number | null; // decimal
  costOfEquity: number | null; // decimal
  eySpreadVsTbill: number | null; // decimal
  bankJustifiedPb: number | null; // multiple (x)
  beneishM5: number | null;
  beneishFlag: boolean;
  valueTrapFlag: boolean;
  maxDrawdown252d: number | null; // percent
  ivolAnnualized: number | null; // decimal
  zeroVolRatio60d: number | null; // decimal (0..1)
  amihudIlliq60d: number | null;
  cmf10d: number | null;
  riskAdjustedRs: number | null;
  severelyStale: boolean;
  accrualDivergenceOnly: boolean;
  hasLongitudinalStripData: boolean;
  hasAnyProfileData: boolean;
}

function asNum(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

function asStr(v: unknown): string | null {
  if (typeof v !== 'string') return null;
  const s = v.trim();
  return s.length > 0 ? s : null;
}

function parseDrivers(raw: unknown): Record<string, unknown> {
  if (!raw) return {};
  if (typeof raw === 'object' && !Array.isArray(raw)) {
    return raw as Record<string, unknown>;
  }
  if (typeof raw === 'string') {
    try {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return {};
    }
  }
  return {};
}

export function extractQuantInsights(row: Record<string, any> | null | undefined): QuantInsights {
  const r = row || {};
  const d = parseDrivers(r.drivers ?? r.drivers_json);
  const pick = (key: string) => (r[key] !== undefined && r[key] !== null ? r[key] : d[key]);

  const flags: string[] = Array.isArray(r.flags)
    ? r.flags.map(String)
    : Array.isArray(d.flags)
    ? d.flags.map(String)
    : [];
  const redFlags: string[] = Array.isArray(r.red_flags)
    ? r.red_flags.map(String)
    : Array.isArray(d.red_flags)
    ? d.red_flags.map(String)
    : [];
  const ratingNote = String(r.rating_note || '');

  const investorConviction = asNum(pick('investor_conviction_score'));
  const traderSetup = asNum(pick('trader_setup_score'));
  const timelineTier = asStr(pick('timeline_tier'));
  const annualYearsCount = asNum(pick('annual_years_count'));
  const revCagr5y = asNum(pick('revenue_cagr_5y'));
  const realRevCagr5y = asNum(pick('real_revenue_cagr_5y'));
  const epsCagr5y = asNum(pick('eps_cagr_5y'));
  const bvpsCagr5y = asNum(pick('bvps_cagr_5y'));
  const profitableYearsRatio = asNum(pick('profitable_years_ratio'));
  const roe5yMedian = asNum(pick('roe_5y_median'));
  const roic5yMedian = asNum(pick('roic_5y_median'));
  const gpToAssets = asNum(pick('gross_profit_to_assets'));
  const roiic5y = asNum(pick('roiic_5y'));
  const ccr5yCum = asNum(pick('ccr_5y_cum'));
  const shareDilution5yPct = asNum(pick('share_dilution_5y_pct'));
  const earningsStability = asNum(pick('earnings_stability_score'));
  const crisisSurvival = asNum(pick('crisis_survival_score'));
  const qRevYoyPct = asNum(pick('q_rev_yoy_pct'));
  const qNpYoyPct = asNum(pick('q_np_yoy_pct'));
  const qYoyGrowthStreak = asNum(pick('q_yoy_growth_streak'));
  const quarterlyDeterioration = Boolean(pick('quarterly_deterioration_flag'));
  const dividendYearsPaid5y = asStr(pick('dividend_years_paid_5y'));
  const dividendAristocrat = Boolean(pick('dividend_aristocrat'));
  const tbillRfUsed = asNum(pick('tbill_rf_used'));
  const costOfEquity = asNum(pick('cost_of_equity'));
  const eySpreadVsTbill = asNum(pick('earnings_yield_spread_vs_tbill'));
  const bankJustifiedPb = asNum(pick('bank_justified_pb'));
  const beneishM5 = asNum(pick('beneish_m5'));
  const beneishFlag = Boolean(pick('beneish_flag'));
  const valueTrapFlag = Boolean(pick('value_trap_flag'));
  const maxDrawdown252d = asNum(pick('max_drawdown_252d'));
  const ivolAnnualized = asNum(pick('ivol_annualized'));
  const zeroVolRatio60d = asNum(pick('zero_vol_ratio_60d'));
  const amihudIlliq60d = asNum(pick('amihud_illiq_60d'));
  const cmf10d = asNum(pick('cmf_10d'));
  const riskAdjustedRs = asNum(pick('risk_adjusted_rs'));

  const severelyStale =
    flags.some((f) => f.toLowerCase().includes('severely stale')) ||
    ratingNote.toLowerCase().includes('severely stale');
  const accrualDivergenceOnly =
    beneishFlag &&
    redFlags.some((f) => f.toLowerCase().includes('high accrual / negative ocf')) &&
    !redFlags.some((f) => f.toLowerCase().includes('beneish'));

  const hasLongitudinalStripData = Boolean(
    timelineTier ||
      revCagr5y !== null ||
      ccr5yCum !== null ||
      crisisSurvival !== null ||
      dividendYearsPaid5y ||
      qNpYoyPct !== null ||
      costOfEquity !== null ||
      bankJustifiedPb !== null
  );

  const hasAnyProfileData =
    hasLongitudinalStripData ||
    investorConviction !== null ||
    traderSetup !== null ||
    maxDrawdown252d !== null ||
    beneishM5 !== null;

  return {
    investorConviction,
    traderSetup,
    timelineTier,
    annualYearsCount,
    revCagr5y,
    realRevCagr5y,
    epsCagr5y,
    bvpsCagr5y,
    profitableYearsRatio,
    roe5yMedian,
    roic5yMedian,
    gpToAssets,
    roiic5y,
    ccr5yCum,
    shareDilution5yPct,
    earningsStability,
    crisisSurvival,
    qRevYoyPct,
    qNpYoyPct,
    qYoyGrowthStreak,
    quarterlyDeterioration,
    dividendYearsPaid5y,
    dividendAristocrat,
    tbillRfUsed,
    costOfEquity,
    eySpreadVsTbill,
    bankJustifiedPb,
    beneishM5,
    beneishFlag,
    valueTrapFlag,
    maxDrawdown252d,
    ivolAnnualized,
    zeroVolRatio60d,
    amihudIlliq60d,
    cmf10d,
    riskAdjustedRs,
    severelyStale,
    accrualDivergenceOnly,
    hasLongitudinalStripData,
    hasAnyProfileData,
  };
}

export function fmtDecPct(v: number | null, digits = 1, signed = false): string {
  if (v === null || !Number.isFinite(v)) return '—';
  const pct = v * 100;
  const prefix = signed && pct > 0 ? '+' : '';
  return `${prefix}${pct.toFixed(digits)}%`;
}

export function fmtPct(v: number | null, digits = 1, signed = false): string {
  if (v === null || !Number.isFinite(v)) return '—';
  const prefix = signed && v > 0 ? '+' : '';
  return `${prefix}${v.toFixed(digits)}%`;
}

export function fmtMult(v: number | null, digits = 2): string {
  if (v === null || !Number.isFinite(v)) return '—';
  return `${v.toFixed(digits)}x`;
}

export function fmtScore(v: number | null, digits = 0): string {
  if (v === null || !Number.isFinite(v)) return '—';
  return v.toFixed(digits);
}

export interface MergedDriverItem {
  label: string;
  detail?: string;
  synthesized?: boolean;
}

function normalizeDriverEntry(raw: unknown): MergedDriverItem | null {
  if (raw === null || raw === undefined) return null;
  if (typeof raw === 'string') {
    const s = raw.trim();
    return s ? { label: s } : null;
  }
  if (typeof raw === 'object' && !Array.isArray(raw)) {
    const obj = raw as Record<string, unknown>;
    const lbl = typeof obj.label === 'string' && obj.label.trim()
      ? obj.label.trim()
      : typeof obj.title === 'string' && obj.title.trim()
      ? obj.title.trim()
      : '';
    const det = typeof obj.detail === 'string' && obj.detail.trim() ? obj.detail.trim() : undefined;
    if (!lbl && !det) return null;
    return { label: lbl || det!, detail: lbl ? det : undefined };
  }
  return null;
}

function pushUniqueDriver(list: MergedDriverItem[], seen: Set<string>, item: MergedDriverItem | null) {
  if (!item) return;
  const key = item.label.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  if (!key || seen.has(key)) return;
  // Also skip if a near-identical shorter/longer phrase is already present for synthesized tags
  if (item.synthesized) {
    for (const existing of seen) {
      if (existing.includes(key) || key.includes(existing)) return;
    }
  }
  seen.add(key);
  list.push(item);
}

export function extractScoreDrivers(scoreRow: Record<string, any> | null | undefined): {
  positive: MergedDriverItem[];
  negative: MergedDriverItem[];
} {
  const positive: MergedDriverItem[] = [];
  const negative: MergedDriverItem[] = [];
  if (!scoreRow) return { positive, negative };

  const d = parseDrivers(scoreRow.drivers ?? scoreRow.drivers_json);
  const q = extractQuantInsights(scoreRow);
  const seenPos = new Set<string>();
  const seenNeg = new Set<string>();

  const posSources = [d.positive, d.positive_drivers, d.green_flags, d.strengths];
  for (const src of posSources) {
    if (!Array.isArray(src)) continue;
    for (const entry of src) {
      pushUniqueDriver(positive, seenPos, normalizeDriverEntry(entry));
    }
  }

  // Synthesize missing Phase 1–7 positive badges
  if (q.crisisSurvival !== null && q.crisisSurvival >= 80) {
    pushUniqueDriver(positive, seenPos, {
      label: 'SL Crisis Survivor (2020–2023)',
      detail: `Crisis score ${q.crisisSurvival.toFixed(0)}/100`,
      synthesized: true,
    });
  }
  if (q.dividendAristocrat) {
    pushUniqueDriver(positive, seenPos, {
      label: 'Dividend Aristocrat (5Y)',
      detail: q.dividendYearsPaid5y ? `${q.dividendYearsPaid5y} yrs paid` : undefined,
      synthesized: true,
    });
  }
  if (q.ccr5yCum !== null && q.ccr5yCum >= 1.0) {
    pushUniqueDriver(positive, seenPos, {
      label: 'Strong 5Y Cash Conversion',
      detail: `${q.ccr5yCum.toFixed(2)}x cumulative OCF/NP`,
      synthesized: true,
    });
  }
  if (q.revCagr5y !== null && q.revCagr5y >= 0.12) {
    pushUniqueDriver(positive, seenPos, {
      label: '5Y Compounder',
      detail: `${(q.revCagr5y * 100).toFixed(1)}% 5Y revenue CAGR`,
      synthesized: true,
    });
  }

  const negSources = [d.negative, d.negative_drivers, d.red_flags, d.risks];
  for (const src of negSources) {
    if (!Array.isArray(src)) continue;
    for (const entry of src) {
      pushUniqueDriver(negative, seenNeg, normalizeDriverEntry(entry));
    }
  }

  const ratingNote = typeof scoreRow.rating_note === 'string' ? scoreRow.rating_note.trim() : '';
  if (ratingNote && /\bcap(ped)?\b/i.test(ratingNote)) {
    pushUniqueDriver(negative, seenNeg, { label: 'Active Rating Cap', detail: ratingNote });
  }

  // Synthesize active Phase 1–7 forensic flags
  if (q.beneishFlag) {
    pushUniqueDriver(negative, seenNeg, {
      label: q.accrualDivergenceOnly
        ? 'High Accrual / Negative OCF Divergence'
        : 'Earnings Manipulation Risk (Beneish M-Score)',
      detail: q.beneishM5 !== null ? `M5 score ${q.beneishM5.toFixed(2)}` : undefined,
      synthesized: true,
    });
  }
  if (q.valueTrapFlag) {
    pushUniqueDriver(negative, seenNeg, {
      label: 'Value Trap Risk',
      detail: 'Low valuation paired with deteriorating fundamentals or trend',
      synthesized: true,
    });
  }
  if (q.quarterlyDeterioration) {
    pushUniqueDriver(negative, seenNeg, {
      label: 'Quarterly Earnings Deterioration (YoY <= -30%)',
      detail: q.qNpYoyPct !== null ? `Latest Q-YoY NP ${q.qNpYoyPct.toFixed(1)}%` : undefined,
      synthesized: true,
    });
  }
  if (q.ccr5yCum !== null && q.ccr5yCum < 0.6) {
    pushUniqueDriver(negative, seenNeg, {
      label: 'Weak 5Y Cash Conversion (<0.60x)',
      detail: `${q.ccr5yCum.toFixed(2)}x cumulative OCF/NP`,
      synthesized: true,
    });
  }
  if (q.shareDilution5yPct !== null && q.shareDilution5yPct > 25) {
    pushUniqueDriver(negative, seenNeg, {
      label: 'Heavy Share Dilution (>25% / 5Y)',
      detail: `${q.shareDilution5yPct > 0 ? '+' : ''}${q.shareDilution5yPct.toFixed(1)}% share count change`,
      synthesized: true,
    });
  }
  if (q.severelyStale) {
    pushUniqueDriver(negative, seenNeg, {
      label: 'Severely stale filing (>18m)',
      detail: 'Effective financial statements are older than 18 months',
      synthesized: true,
    });
  }

  return { positive, negative };
}
