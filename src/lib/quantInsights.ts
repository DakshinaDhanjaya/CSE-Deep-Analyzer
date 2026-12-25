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
