/**
 * Read-only Top-10 SL Macro & Sector Impact Reference Engine for cloud-web.
 * Mirrors exact constants & deterministic formulas from:
 *   - server/services/macro_sources.py (TOP10_MACRO_WEIGHTS, TOP10_DECAY_PARAMS, compute_top10_macro_score)
 *   - server/services/macro_regime.py (SECTOR_TOP10_BETAS, DEFAULT_SECTOR_TOP10_BETAS, build_macro_reference_payload)
 *
 * Strictly zero fabrication: missing indicators stay status='missing' and never
 * receive invented values or fake 0.0 confidence.
 */

import type {
  MacroEventOverlay,
  MacroOfficialIndicator,
  MacroRegimeSnapshot,
} from '../types.ts';

export const TOP10_MACRO_WEIGHTS: Record<string, number> = {
  rates_curve: 0.18,
  inflation: 0.14,
  fx_usd_lkr: 0.13,
  reserves_cover: 0.10,
  fiscal_tax: 0.10,
  imf_debt: 0.09,
  gdp_credit: 0.08,
  remittances_tourism: 0.07,
  commodities_freight: 0.06,
  political_regulatory: 0.05,
};

export const TOP10_DECAY_PARAMS: Record<string, [number, number]> = {
  rates_curve: [14, 0.004],
  inflation: [45, 0.003],
  fx_usd_lkr: [3, 0.010],
  reserves_cover: [45, 0.004],
  fiscal_tax: [180, 0.002],
  imf_debt: [180, 0.002],
  gdp_credit: [180, 0.002],
  remittances_tourism: [45, 0.004],
  commodities_freight: [14, 0.006],
  political_regulatory: [21, 0.005],
};

export const TOP10_LABELS: Record<string, string> = {
  rates_curve: 'CBSL Rates & Curve',
  inflation: 'Inflation (CCPI)',
  fx_usd_lkr: 'FX (USD/LKR)',
  reserves_cover: 'FX Reserves & Cover',
  fiscal_tax: 'Fiscal & Tax Policy',
  imf_debt: 'IMF & Debt',
  gdp_credit: 'GDP & Credit',
  remittances_tourism: 'Remittances & Tourism',
  commodities_freight: 'Commodities & Freight',
  political_regulatory: 'Political & Regulatory',
};

export const TOP10_PRIMARY_SOURCES: Record<string, string[]> = {
  rates_curve: [
    'https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates',
    'https://www.cbsl.gov.lk/en/rates-and-indicators',
  ],
  inflation: [
    'https://www.statistics.gov.lk/InflationAndPrices/StaticalInformation',
    'https://www.cbsl.gov.lk/en/rates-and-indicators',
  ],
  fx_usd_lkr: [
    'https://www.cbsl.gov.lk/en/rates-and-indicators',
    'https://open.er-api.com/v6/latest/USD',
  ],
  reserves_cover: [
    'https://www.cbsl.gov.lk/en/rates-and-indicators',
    'https://www.imf.org/external/datamapper/api/help',
  ],
  fiscal_tax: ['https://www.imf.org/external/datamapper/profile/LKA'],
  imf_debt: [
    'https://www.imf.org/external/datamapper/api/help',
    'https://www.imf.org/external/datamapper/profile/LKA',
  ],
  gdp_credit: [
    'https://data.worldbank.org/country/sri-lanka',
    'https://api.worldbank.org/v2/country/LKA/indicator/',
  ],
  remittances_tourism: [
    'https://www.cbsl.gov.lk/en/rates-and-indicators',
    'https://www.sltda.gov.lk',
  ],
  commodities_freight: ['https://economynext.com/feed/'],
  political_regulatory: [
    'https://www.fitchratings.com',
    'https://www.moodys.com',
    'https://www.spglobal.com',
    'https://www.adb.org',
  ],
};

export const PILLAR_INDICATOR_KEYS: Record<string, string[]> = {
  rates_curve: ['cbsl_opr_pct', 'cbsl_policy_stance', 'cbsl_srr_pct', 'cbsl_awpr_pct', 'cbsl_tbill_364d_pct'],
  inflation: ['ccpi_yoy_pct', 'cbsl_ccpi_yoy_pct', 'imf_cpi_yoy_pct', 'wb_cpi_yoy_pct'],
  fx_usd_lkr: ['usd_lkr_spot', 'cbsl_usd_lkr'],
  reserves_cover: ['gross_reserves_usd_bn', 'wb_fx_reserves_usd', 'wb_current_account_pct'],
  fiscal_tax: ['imf_fiscal_balance_gdp_pct'],
  imf_debt: ['imf_gross_debt_gdp_pct'],
  gdp_credit: ['imf_gdp_growth_pct', 'wb_gdp_growth_pct', 'cse_aspi_30d_pct'],
  remittances_tourism: ['remittances_yoy_pct', 'tourism_revenue_yoy_pct'],
  commodities_freight: ['brent_crude_usd', 'fuel_import_shock'],
  political_regulatory: ['imf_eff_review', 'sovereign_rating', 'political_regulatory_score'],
};

export const DEFAULT_SECTOR_TOP10_BETAS: Record<string, number> = {
  rates_curve: 0.45,
  inflation: 0.40,
  fx_usd_lkr: 0.25,
  reserves_cover: 0.30,
  fiscal_tax: 0.40,
  imf_debt: 0.40,
  gdp_credit: 0.45,
  remittances_tourism: 0.30,
  commodities_freight: 0.25,
  political_regulatory: 0.45,
};

const REAL_ESTATE_TOP10_BETAS: Record<string, number> = {
  rates_curve: 0.75, inflation: 0.30, fx_usd_lkr: 0.20, reserves_cover: 0.25,
  fiscal_tax: 0.45, imf_debt: 0.40, gdp_credit: 0.60, remittances_tourism: 0.35,
  commodities_freight: 0.20, political_regulatory: 0.65,
};

export const SECTOR_TOP10_BETAS: Record<string, Record<string, number>> = {
  Banks: {
    rates_curve: 0.65, inflation: 0.20, fx_usd_lkr: 0.25, reserves_cover: 0.35,
    fiscal_tax: 0.70, imf_debt: 0.75, gdp_credit: 0.70, remittances_tourism: 0.25,
    commodities_freight: 0.10, political_regulatory: 0.55,
  },
  'Diversified Financials': {
    rates_curve: 0.75, inflation: 0.30, fx_usd_lkr: 0.25, reserves_cover: 0.30,
    fiscal_tax: 0.65, imf_debt: 0.60, gdp_credit: 0.70, remittances_tourism: 0.20,
    commodities_freight: 0.10, political_regulatory: 0.50,
  },
  Insurance: {
    rates_curve: 0.20, inflation: 0.30, fx_usd_lkr: 0.25, reserves_cover: 0.25,
    fiscal_tax: 0.50, imf_debt: 0.55, gdp_credit: 0.40, remittances_tourism: 0.20,
    commodities_freight: 0.10, political_regulatory: 0.45,
  },
  'Food, Beverage & Tobacco': {
    rates_curve: 0.25, inflation: 0.65, fx_usd_lkr: 0.20, reserves_cover: 0.20,
    fiscal_tax: 0.25, imf_debt: 0.20, gdp_credit: 0.40, remittances_tourism: 0.45,
    commodities_freight: 0.40, political_regulatory: 0.30,
  },
  Materials: {
    rates_curve: 0.40, inflation: 0.25, fx_usd_lkr: -0.30, reserves_cover: 0.20,
    fiscal_tax: 0.30, imf_debt: 0.25, gdp_credit: 0.45, remittances_tourism: 0.25,
    commodities_freight: 0.50, political_regulatory: 0.40,
  },
  'Capital Goods': {
    rates_curve: 0.60, inflation: 0.35, fx_usd_lkr: 0.25, reserves_cover: 0.30,
    fiscal_tax: 0.50, imf_debt: 0.45, gdp_credit: 0.60, remittances_tourism: 0.30,
    commodities_freight: 0.30, political_regulatory: 0.65,
  },
  'Consumer Services': {
    rates_curve: 0.35, inflation: 0.20, fx_usd_lkr: -0.45, reserves_cover: 0.15,
    fiscal_tax: 0.35, imf_debt: 0.30, gdp_credit: 0.35, remittances_tourism: 0.90,
    commodities_freight: 0.25, political_regulatory: 0.65,
  },
  Retailing: {
    rates_curve: 0.45, inflation: 0.80, fx_usd_lkr: 0.55, reserves_cover: 0.50,
    fiscal_tax: 0.30, imf_debt: 0.25, gdp_credit: 0.45, remittances_tourism: 0.30,
    commodities_freight: 0.40, political_regulatory: 0.40,
  },
  'Telecommunication Services': {
    rates_curve: 0.40, inflation: 0.45, fx_usd_lkr: 0.35, reserves_cover: 0.25,
    fiscal_tax: 0.40, imf_debt: 0.35, gdp_credit: 0.40, remittances_tourism: 0.25,
    commodities_freight: 0.15, political_regulatory: 0.40,
  },
  Utilities: {
    rates_curve: 0.45, inflation: 0.20, fx_usd_lkr: 0.30, reserves_cover: 0.25,
    fiscal_tax: 0.55, imf_debt: 0.50, gdp_credit: 0.25, remittances_tourism: 0.15,
    commodities_freight: 0.35, political_regulatory: 0.60,
  },
  Energy: {
    rates_curve: 0.30, inflation: 0.25, fx_usd_lkr: 0.45, reserves_cover: 0.45,
    fiscal_tax: 0.45, imf_debt: 0.40, gdp_credit: 0.30, remittances_tourism: 0.20,
    commodities_freight: 0.55, political_regulatory: 0.50,
  },
  'Health Care Equipment & Services': {
    rates_curve: 0.25, inflation: 0.45, fx_usd_lkr: 0.40, reserves_cover: 0.35,
    fiscal_tax: 0.25, imf_debt: 0.20, gdp_credit: 0.30, remittances_tourism: 0.20,
    commodities_freight: 0.20, political_regulatory: 0.30,
  },
  'Real Estate': { ...REAL_ESTATE_TOP10_BETAS },
  'Real Estate Management & Development': { ...REAL_ESTATE_TOP10_BETAS },
  'Consumer Durables & Apparel': {
    rates_curve: 0.30, inflation: 0.20, fx_usd_lkr: -0.40, reserves_cover: 0.15,
    fiscal_tax: 0.30, imf_debt: 0.20, gdp_credit: 0.25, remittances_tourism: 0.20,
    commodities_freight: 0.55, political_regulatory: 0.35,
  },
  'Commercial & Professional Services': {
    rates_curve: 0.45, inflation: 0.35, fx_usd_lkr: 0.15, reserves_cover: 0.25,
    fiscal_tax: 0.50, imf_debt: 0.35, gdp_credit: 0.60, remittances_tourism: 0.25,
    commodities_freight: 0.20, political_regulatory: 0.45,
  },
  'Household & Personal Products': {
    rates_curve: 0.30, inflation: 0.60, fx_usd_lkr: 0.45, reserves_cover: 0.35,
    fiscal_tax: 0.35, imf_debt: 0.20, gdp_credit: 0.35, remittances_tourism: 0.25,
    commodities_freight: 0.45, political_regulatory: 0.30,
  },
  'Software & Services': {
    rates_curve: 0.15, inflation: 0.15, fx_usd_lkr: -0.55, reserves_cover: 0.15,
    fiscal_tax: 0.45, imf_debt: 0.20, gdp_credit: 0.25, remittances_tourism: 0.15,
    commodities_freight: 0.05, political_regulatory: 0.45,
  },
  'Listed Equity': { ...DEFAULT_SECTOR_TOP10_BETAS },
  Transportation: {
    rates_curve: 0.30, inflation: 0.25, fx_usd_lkr: -0.35, reserves_cover: 0.20,
    fiscal_tax: 0.35, imf_debt: 0.25, gdp_credit: 0.40, remittances_tourism: 0.75,
    commodities_freight: 0.50, political_regulatory: 0.40,
  },
  'Automobiles & Components': {
    rates_curve: 0.55, inflation: 0.65, fx_usd_lkr: 0.65, reserves_cover: 0.65,
    fiscal_tax: 0.45, imf_debt: 0.35, gdp_credit: 0.50, remittances_tourism: 0.25,
    commodities_freight: 0.40, political_regulatory: 0.40,
  },
};

export interface IndicatorRef {
  key: string;
  label: string;
  value: number | null;
  text_value: string | null;
  unit: string;
  as_of_date: string | null;
  source_org: string;
  source_tier: string;
  source_url: string | null;
}

export interface NewsEvidenceRef {
  headline: string;
  source: string;
  published_date: string | null;
  url: string | null;
  rule: string;
  score_delta: number | null;
}

export interface PillarRef {
  key: string;
  label: string;
  weight: number;
  score: number | null;
  confidence: number | null;
  age_days: number | null;
  freshness_mult: number | null;
  effective_weight: number;
  weighted_contribution_pts: number;
  status: 'ok' | 'missing';
  note: string;
  evidence: string;
  formula: string;
  indicators: IndicatorRef[];
  news_evidence: NewsEvidenceRef[];
  evidence_note: string | null;
  sources: string[];
}

export interface SectorContribRef {
  key: string;
  label: string;
  pillar_score: number;
  beta: number;
  weight: number;
  freshness_mult: number;
  confidence: number;
  raw_contribution: number;
  display_pts: number;
  direction: 'positive' | 'negative' | 'neutral';
  note: string;
}

export interface SectorRef {
  sector: string;
  macro_impact_score: number | null;
  macro_stance: string | null;
  expected_return_adj_pct: number | null;
  top_drivers: string | null;
  active_event_count: number;
  numerator_sum: number;
  denominator: number;
  raw_ratio: number;
  formula: string;
  contributions: SectorContribRef[];
  event_overlays: Array<{
    id?: string;
    title: string;
    category: string;
    score_delta: number | null;
    effective_from?: string;
    expires_at?: string;
    source_url: string | null;
    notes: string;
  }>;
  news_note: string | null;
}

export interface MacroReferencePayload {
  disclaimer: string;
  macro_regime_version: string;
  as_of_date: string | null;
  overall_score: number | null;
  base_score: number | null;
  event_overlay_pts: number;
  legacy_snapshot_score: number | null;
  coverage: number | null;
  regime_label: string | null;
  categories: PillarRef[];
  pillars: Record<string, PillarRef>;
  sectors: Record<string, SectorRef>;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function roundN(v: number, digits: number): number {
  const m = 10 ** digits;
  return Math.round(v * m) / m;
}

export function safeHttpUrl(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  const u = raw.trim();
  const low = u.toLowerCase();
  if (low.startsWith('https://') || low.startsWith('http://')) return u;
  return null;
}

function piecewiseLinear(x: number, points: Array<[number, number]>): number {
  if (x <= points[0][0]) return points[0][1];
  for (let i = 0; i < points.length - 1; i++) {
    const [x0, y0] = points[i];
    const [x1, y1] = points[i + 1];
    if (x <= x1) {
      if (x1 === x0) return y1;
      const t = (x - x0) / (x1 - x0);
      return y0 + t * (y1 - y0);
    }
  }
  return points[points.length - 1][1];
}

export function computeStalenessDays(
  asOfDate: string | null | undefined,
  nowDate: Date = new Date(),
): number | null {
  if (!asOfDate || typeof asOfDate !== 'string') return null;
  const s = asOfDate.trim();
  if (!s) return null;
  let parsed: Date | null = null;
  if (/^\d{4}$/.test(s)) {
    parsed = new Date(Date.UTC(Number(s), 11, 31));
  } else if (/^\d{4}-\d{2}-\d{2}/.test(s)) {
    const [y, m, d] = s.slice(0, 10).split('-').map(Number);
    parsed = new Date(Date.UTC(y, m - 1, d));
  } else {
    const d = new Date(s);
    if (!Number.isNaN(d.getTime())) parsed = d;
  }
  if (!parsed) return null;
  const nowUtcDay = Date.UTC(nowDate.getUTCFullYear(), nowDate.getUTCMonth(), nowDate.getUTCDate());
  const parsedUtcDay = Date.UTC(parsed.getUTCFullYear(), parsed.getUTCMonth(), parsed.getUTCDate());
  return Math.max(0, Math.round((nowUtcDay - parsedUtcDay) / 86_400_000));
}

export function computeTop10FreshnessMult(categoryKey: string, ageDays: number | null): number {
  if (ageDays == null) return 0.5;
  const [grace, lam] = TOP10_DECAY_PARAMS[categoryKey] ?? [45, 0.004];
  const excess = Math.max(0, Math.trunc(ageDays) - grace);
  return roundN(Math.max(0.2, Math.exp(-lam * excess)), 3);
}

export function computeFuelImportShockFromBrent(spotUsd: number): number {
  const levelSc = piecewiseLinear(spotUsd, [
    [55.0, 0.70],
    [70.0, 0.25],
    [82.0, -0.10],
    [95.0, -0.55],
    [115.0, -0.90],
  ]);
  return roundN(clamp(levelSc, -1.0, 1.0), 3);
}

function normalizeIndicatorMap(
  indicators: MacroOfficialIndicator[] | Record<string, Record<string, unknown>> | null | undefined,
): Record<string, IndicatorRef> {
  const map: Record<string, IndicatorRef> = {};
  if (!indicators) return map;
  if (Array.isArray(indicators)) {
    for (const row of indicators) {
      if (!row) continue;
      const k = row.indicator_key || row.key;
      if (!k) continue;
      map[k] = {
        key: k,
        label: row.label || k,
        value: typeof row.value === 'number' && Number.isFinite(row.value) ? row.value : null,
        text_value: typeof row.text_value === 'string' ? row.text_value : null,
        unit: row.unit || '',
        as_of_date: row.as_of_date || null,
        source_org: row.source_org || '',
        source_tier: row.source_tier || '',
        source_url: safeHttpUrl(row.source_url),
      };
    }
    return map;
  }
  for (const [k, raw] of Object.entries(indicators)) {
    if (!raw || typeof raw !== 'object') continue;
    const val = typeof raw.value === 'number' && Number.isFinite(raw.value) ? raw.value : null;
    map[k] = {
      key: k,
      label: typeof raw.label === 'string' ? raw.label : k,
      value: val,
      text_value: typeof raw.text_value === 'string' ? raw.text_value : null,
      unit: typeof raw.unit === 'string' ? raw.unit : '',
      as_of_date: typeof raw.as_of_date === 'string' ? raw.as_of_date : null,
      source_org: typeof raw.source_org === 'string' ? raw.source_org : '',
      source_tier: typeof raw.source_tier === 'string' ? raw.source_tier : '',
      source_url: safeHttpUrl(raw.source_url),
    };
  }
  return map;
}

export function buildMacroReferencePayload(
  indicatorInput: MacroOfficialIndicator[] | Record<string, Record<string, unknown>> | null | undefined,
  snapshot?: MacroRegimeSnapshot | null,
  eventOverlays: MacroEventOverlay[] = [],
  nowDate: Date = new Date(),
): MacroReferencePayload {
  const fromTable = normalizeIndicatorMap(indicatorInput);
  const fromSnap =
    snapshot?.official_indicators_json && !Array.isArray(snapshot.official_indicators_json)
      ? normalizeIndicatorMap(snapshot.official_indicators_json as Record<string, Record<string, unknown>>)
      : {};
  const indicators: Record<string, IndicatorRef> = { ...fromSnap, ...fromTable };

  const getInd = (k: string): IndicatorRef | null => {
    const o = indicators[k];
    return o && o.value != null ? o : null;
  };

  type Part = [number, number, number | null, string];
  const combine = (parts: Part[]): [number | null, number, number | null, string] => {
    if (parts.length === 0) return [null, 0.0, null, 'Missing live indicator data'];
    const sc = parts.reduce((acc, p) => acc + p[0], 0) / parts.length;
    const cf = parts.reduce((acc, p) => acc + p[1], 0) / parts.length;
    const ages = parts.map((p) => p[2]).filter((a): a is number => a != null);
    const age = ages.length > 0 ? Math.min(...ages) : null;
    return [roundN(clamp(sc, -1.0, 1.0), 3), roundN(clamp(cf, 0.1, 1.0), 3), age, parts.map((p) => p[3]).join(' · ')];
  };

  const catRaw: Record<string, [number | null, number, number | null, string]> = {};

  // 1. rates_curve
  const rp: Part[] = [];
  const opr = getInd('cbsl_opr_pct');
  if (opr) {
    const v = opr.value!;
    rp.push([piecewiseLinear(v, [[6.5, 0.75], [7.75, 0.45], [8.5, 0.05], [9.0, -0.20], [11.0, -0.55], [15.0, -0.90]]), 0.90, computeStalenessDays(opr.as_of_date, nowDate), `OPR ${v.toFixed(2)}%`]);
  }
  const srr = getInd('cbsl_srr_pct');
  if (srr) {
    const v = srr.value!;
    rp.push([piecewiseLinear(v, [[2.0, 0.15], [3.0, -0.35], [4.5, -0.75]]), 0.85, computeStalenessDays(srr.as_of_date, nowDate), `SRR ${v.toFixed(2)}%`]);
  }
  const awpr = getInd('cbsl_awpr_pct');
  if (awpr) {
    const v = awpr.value!;
    rp.push([piecewiseLinear(v, [[8.5, 0.65], [10.5, 0.25], [12.5, -0.15], [16.0, -0.55], [22.0, -0.90]]), 0.90, computeStalenessDays(awpr.as_of_date, nowDate), `AWPR ${v.toFixed(2)}%`]);
  }
  const tbill = getInd('cbsl_tbill_364d_pct');
  if (tbill) {
    const v = tbill.value!;
    rp.push([piecewiseLinear(v, [[7.5, 0.65], [9.5, 0.25], [11.5, -0.15], [14.5, -0.55], [20.0, -0.90]]), 0.92, computeStalenessDays(tbill.as_of_date, nowDate), `364D T-Bill ${v.toFixed(2)}%`]);
  }
  catRaw.rates_curve = combine(rp);

  // 2. inflation
  const ccpi = getInd('ccpi_yoy_pct') || getInd('cbsl_ccpi_yoy_pct');
  const imfCpi = getInd('imf_cpi_yoy_pct');
  const wbCpi = getInd('wb_cpi_yoy_pct');
  const chosenCpi = ccpi || imfCpi || wbCpi;
  if (chosenCpi) {
    const cv = chosenCpi.value!;
    const sc = piecewiseLinear(cv, [[-3.0, 0.10], [1.5, 0.40], [4.8, 0.55], [6.0, 0.10], [7.5, -0.35], [10.0, -0.65], [15.0, -0.90], [25.0, -1.0]]);
    const cf = ccpi ? 0.92 : imfCpi ? 0.72 : 0.55;
    const lbl = ccpi ? 'CCPI' : imfCpi ? 'IMF CPI' : 'WB CPI';
    catRaw.inflation = [roundN(clamp(sc, -1.0, 1.0), 3), cf, computeStalenessDays(chosenCpi.as_of_date, nowDate), `${lbl} ${cv.toFixed(2)}% vs 5.0% target`];
  } else {
    catRaw.inflation = [null, 0.0, null, 'Missing CPI/CCPI data'];
  }

  // 3. fx_usd_lkr
  const fx = getInd('usd_lkr_spot') || getInd('cbsl_usd_lkr');
  if (fx) {
    const fv = fx.value!;
    const sc = piecewiseLinear(fv, [[285.0, 0.40], [305.0, 0.20], [320.0, -0.10], [340.0, -0.50], [370.0, -0.85]]);
    catRaw.fx_usd_lkr = [roundN(clamp(sc, -1.0, 1.0), 3), 0.88, computeStalenessDays(fx.as_of_date, nowDate), `USD/LKR ${fv.toFixed(2)}`];
  } else {
    catRaw.fx_usd_lkr = [null, 0.0, null, 'Missing USD/LKR spot'];
  }

  // 4. reserves_cover
  const resParts: Part[] = [];
  const resBn = getInd('gross_reserves_usd_bn');
  if (resBn) {
    const rv = resBn.value!;
    resParts.push([piecewiseLinear(rv, [[1.5, -0.85], [3.0, -0.25], [5.0, 0.25], [6.5, 0.55], [9.0, 0.85]]), 0.90, computeStalenessDays(resBn.as_of_date, nowDate), `Reserves $${rv.toFixed(2)}B`]);
  } else {
    const wbRes = getInd('wb_fx_reserves_usd');
    if (wbRes) {
      const rv = wbRes.value! / 1e9;
      resParts.push([piecewiseLinear(rv, [[1.5, -0.85], [3.0, -0.25], [5.0, 0.25], [6.5, 0.55], [9.0, 0.85]]), 0.60, computeStalenessDays(wbRes.as_of_date, nowDate), `WB Reserves $${rv.toFixed(2)}B`]);
    }
  }
  const ca = getInd('wb_current_account_pct');
  if (ca) {
    const cv = ca.value!;
    resParts.push([piecewiseLinear(cv, [[-6.0, -0.75], [-2.0, -0.25], [0.0, 0.10], [2.0, 0.45], [5.0, 0.70]]), 0.62, computeStalenessDays(ca.as_of_date, nowDate), `CA ${cv >= 0 ? '+' : ''}${cv.toFixed(2)}% GDP`]);
  }
  catRaw.reserves_cover = combine(resParts);

  // 5. fiscal_tax
  const fb = getInd('imf_fiscal_balance_gdp_pct');
  if (fb) {
    const fv = fb.value!;
    catRaw.fiscal_tax = [roundN(clamp(piecewiseLinear(fv, [[-12.0, -0.90], [-8.0, -0.50], [-5.0, -0.10], [-2.0, 0.35], [0.0, 0.65]]), -1.0, 1.0), 3), 0.72, computeStalenessDays(fb.as_of_date, nowDate), `Fiscal ${fv >= 0 ? '+' : ''}${fv.toFixed(1)}% GDP`];
  } else {
    catRaw.fiscal_tax = [null, 0.0, null, 'Missing fiscal balance'];
  }

  // 6. imf_debt
  const dg = getInd('imf_gross_debt_gdp_pct');
  if (dg) {
    const dv = dg.value!;
    catRaw.imf_debt = [roundN(clamp(piecewiseLinear(dv, [[70.0, 0.60], [90.0, 0.10], [105.0, -0.35], [125.0, -0.80]]), -1.0, 1.0), 3), 0.72, computeStalenessDays(dg.as_of_date, nowDate), `Debt/GDP ${dv.toFixed(1)}%`];
  } else {
    catRaw.imf_debt = [null, 0.0, null, 'Missing gross debt/GDP'];
  }

  // 7. gdp_credit
  const gp: Part[] = [];
  const imfGdp = getInd('imf_gdp_growth_pct');
  const wbGdp = getInd('wb_gdp_growth_pct');
  const gdp = imfGdp || wbGdp;
  if (gdp) {
    const gv = gdp.value!;
    gp.push([piecewiseLinear(gv, [[-5.0, -0.90], [0.0, -0.20], [3.0, 0.35], [5.0, 0.65], [7.0, 0.85]]), imfGdp ? 0.75 : 0.60, computeStalenessDays(gdp.as_of_date, nowDate), `GDP ${gv >= 0 ? '+' : ''}${gv.toFixed(1)}%`]);
  }
  const aspi = getInd('cse_aspi_30d_pct');
  if (aspi) {
    const av = aspi.value!;
    gp.push([piecewiseLinear(av, [[-15.0, -0.75], [-5.0, -0.30], [0.0, 0.0], [5.0, 0.35], [12.0, 0.70]]), 0.85, computeStalenessDays(aspi.as_of_date, nowDate), `ASPI 30D ${av >= 0 ? '+' : ''}${av.toFixed(1)}%`]);
  }
  catRaw.gdp_credit = combine(gp);

  // 8. remittances_tourism
  const rtp: Part[] = [];
  const rem = getInd('remittances_yoy_pct');
  if (rem) {
    const rv = rem.value!;
    rtp.push([piecewiseLinear(rv, [[-15.0, -0.60], [0.0, 0.0], [12.0, 0.40], [25.0, 0.70]]), 0.85, computeStalenessDays(rem.as_of_date, nowDate), `Remit ${rv >= 0 ? '+' : ''}${rv.toFixed(1)}%`]);
  }
  const tour = getInd('tourism_revenue_yoy_pct');
  if (tour) {
    const tv = tour.value!;
    rtp.push([piecewiseLinear(tv, [[-20.0, -0.70], [0.0, 0.0], [15.0, 0.40], [40.0, 0.75]]), 0.85, computeStalenessDays(tour.as_of_date, nowDate), `Tourism ${tv >= 0 ? '+' : ''}${tv.toFixed(1)}%`]);
  }
  catRaw.remittances_tourism = combine(rtp);

  // 9. commodities_freight
  const fuel = getInd('fuel_import_shock');
  const brent = getInd('brent_crude_usd');
  if (fuel) {
    const fv = fuel.value!;
    const fNote = brent ? `Brent $${brent.value!.toFixed(2)} · Fuel Shock ${fv >= 0 ? '+' : ''}${fv.toFixed(2)}` : `Fuel Shock ${fv >= 0 ? '+' : ''}${fv.toFixed(2)}`;
    catRaw.commodities_freight = [roundN(clamp(fv, -1.0, 1.0), 3), brent ? 0.78 : 0.75, computeStalenessDays(fuel.as_of_date, nowDate), fNote];
  } else if (brent) {
    const bv = brent.value!;
    const fv = computeFuelImportShockFromBrent(bv);
    catRaw.commodities_freight = [fv, 0.72, computeStalenessDays(brent.as_of_date, nowDate), `Brent $${bv.toFixed(2)} · Fuel Shock ${fv >= 0 ? '+' : ''}${fv.toFixed(2)}`];
  } else {
    catRaw.commodities_freight = [null, 0.0, null, 'Missing commodity/freight proxy'];
  }

  // 10. political_regulatory
  const pol = getInd('political_regulatory_score');
  if (pol) {
    const pv = pol.value!;
    catRaw.political_regulatory = [roundN(clamp(pv, -1.0, 1.0), 3), 0.70, computeStalenessDays(pol.as_of_date, nowDate), `Pol/Reg ${pv >= 0 ? '+' : ''}${pv.toFixed(2)}`];
  } else {
    catRaw.political_regulatory = [null, 0.0, null, 'No verified political/regulatory override'];
  }

  let weightedSum = 0;
  let effWeightSum = 0;
  let covNum = 0;
  let totalWeights = 0;
  const rawCats: Array<{ key: string; w: number; sc: number | null; cf: number; age: number | null; fm: number; ew: number; note: string }> = [];
  for (const [key, w] of Object.entries(TOP10_MACRO_WEIGHTS)) {
    totalWeights += w;
    const [sc, cf, age, note] = catRaw[key];
    const fm = sc != null ? computeTop10FreshnessMult(key, age) : 0;
    const ew = sc != null && cf > 0 ? w * fm * cf : 0;
    if (ew > 0 && sc != null) {
      weightedSum += ew * sc;
      effWeightSum += ew;
      covNum += w * fm;
    }
    rawCats.push({ key, w, sc, cf, age, fm, ew, note });
  }

  const baseScore = effWeightSum > 0 ? roundN(clamp((100.0 * weightedSum) / effWeightSum, -100.0, 100.0), 1) : 0.0;
  const coverage = totalWeights > 0 ? roundN(clamp(covNum / totalWeights, 0.0, 1.0), 3) : 0.0;

  let eventPts = 0;
  for (const ev of eventOverlays) {
    if (!ev || ev.is_active === false) continue;
    if ((ev.sectors && ev.sectors.length > 0) || (ev.symbols && ev.symbols.length > 0)) continue;
    eventPts += clamp(Number(ev.score_delta || 0), -10.0, 10.0) * 0.75;
  }
  eventPts = roundN(clamp(eventPts, -15.0, 15.0), 1);
  const overallScore = roundN(clamp(baseScore + eventPts, -100.0, 100.0), 1);

  const categories: PillarRef[] = [];
  const pillars: Record<string, PillarRef> = {};

  for (const rc of rawCats) {
    const indList: IndicatorRef[] = [];
    for (const ik of PILLAR_INDICATOR_KEYS[rc.key] ?? []) {
      const ind = indicators[ik];
      if (ind) indList.push(ind);
    }

    const newsEvidence: NewsEvidenceRef[] = [];
    if (rc.key === 'political_regulatory') {
      const imfEv = indicators.imf_eff_review;
      if (imfEv?.text_value) {
        const txt = imfEv.text_value;
        const low = txt.toLowerCase();
        let rule = 'No keyword match';
        let pts: number | null = null;
        for (const kw of ['stall', 'suspend', 'delay', 'miss', 'fail', 'cancel']) {
          if (low.includes(kw)) {
            rule = `keyword "${kw}" -> -0.45`;
            pts = -0.45;
            break;
          }
        }
        if (pts == null) {
          for (const kw of ['complet', 'approv', 'board', 'staff-level', 'on track', 'review']) {
            if (low.includes(kw)) {
              rule = `keyword "${kw}" -> +0.30`;
              pts = 0.30;
              break;
            }
          }
        }
        newsEvidence.push({
          headline: txt,
          source: imfEv.source_org || 'IMF',
          published_date: imfEv.as_of_date,
          url: safeHttpUrl(imfEv.source_url),
          rule,
          score_delta: pts,
        });
      }
      const sovEv = indicators.sovereign_rating;
      if (sovEv?.text_value) {
        const txt = sovEv.text_value;
        const low = txt.toLowerCase();
        let rule = 'No keyword match';
        let pts: number | null = null;
        if (['upgrade', 'positive', 'ccc+', 'b-', 'b ', 'stable outlook'].some((w) => low.includes(w))) {
          rule = 'sovereign upgrade/stable keyword -> +0.35';
          pts = 0.35;
        } else if (['downgrade', 'negative', 'default', 'sd', 'rd', 'selective default'].some((w) => low.includes(w))) {
          rule = 'sovereign downgrade/negative keyword -> -0.55';
          pts = -0.55;
        } else if (low.includes('affirm')) {
          rule = 'sovereign affirm keyword -> +0.10';
          pts = 0.10;
        }
        newsEvidence.push({
          headline: txt,
          source: sovEv.source_org || 'Rating Agency',
          published_date: sovEv.as_of_date,
          url: safeHttpUrl(sovEv.source_url),
          rule,
          score_delta: pts,
        });
      }
    }

    const contribPts = rc.sc != null && effWeightSum > 0 ? roundN((rc.ew * rc.sc * 100.0) / effWeightSum, 2) : 0.0;
    const pRef: PillarRef = {
      key: rc.key,
      label: TOP10_LABELS[rc.key] ?? rc.key,
      weight: rc.w,
      score: rc.sc,
      confidence: rc.cf,
      age_days: rc.age,
      freshness_mult: rc.fm,
      effective_weight: roundN(rc.ew, 4),
      weighted_contribution_pts: contribPts,
      status: rc.sc != null ? 'ok' : 'missing',
      note: rc.note,
      evidence: rc.sc != null ? rc.note : 'No verified live data',
      formula: 'pillar_contrib_pts = (weight × freshness × confidence × score × 100) / sum(effective_weights)',
      indicators: indList,
      news_evidence: newsEvidence,
      evidence_note:
        newsEvidence.length > 0
          ? null
          : 'Driven by deterministic macro sensitivity formula (no specific news article matched)',
      sources: (TOP10_PRIMARY_SOURCES[rc.key] ?? []).map((u) => safeHttpUrl(u)).filter((u): u is string => u != null),
    };
    categories.push(pRef);
    pillars[rc.key] = pRef;
  }

  const sectors: Record<string, SectorRef> = {};
  const allSectorKeys = new Set<string>(Object.keys(SECTOR_TOP10_BETAS));
  if (snapshot?.sector_tilts_json) {
    for (const sk of Object.keys(snapshot.sector_tilts_json)) allSectorKeys.add(sk);
  }
  for (const secName of allSectorKeys) {
    const lookupSec = secName === 'Plantations' ? 'Food, Beverage & Tobacco' : secName;
    const betas10 = SECTOR_TOP10_BETAS[lookupSec] ?? DEFAULT_SECTOR_TOP10_BETAS;
    const contribs: SectorContribRef[] = [];
    let weightedImpact = 0;
    let weightNorm = 0;

    for (const cat of categories) {
      if (cat.status === 'missing' || cat.score == null) continue;
      const beta = betas10[cat.key];
      if (beta == null) continue;
      const cScore = clamp(cat.score, -1.0, 1.0);
      const cConf = clamp(cat.confidence ?? 0.75, 0.1, 1.0);
      const cW = clamp(cat.weight ?? 0.10, 0.01, 0.50);
      const cFresh = clamp(cat.freshness_mult ?? 1.0, 0.20, 1.0);
      const effW = Math.abs(beta) * cW * cFresh * cConf;
      const rawC = beta * cScore * cW * cFresh * cConf;
      weightedImpact += rawC;
      weightNorm += effW;
      contribs.push({
        key: cat.key,
        label: cat.label,
        pillar_score: roundN(cScore, 3),
        beta: roundN(beta, 3),
        weight: roundN(cW, 3),
        freshness_mult: roundN(cFresh, 3),
        confidence: roundN(cConf, 3),
        raw_contribution: roundN(rawC, 5),
        display_pts: roundN(rawC * 10.0, 3),
        direction: rawC > 0.0001 ? 'positive' : rawC < -0.0001 ? 'negative' : 'neutral',
        note: cat.note,
      });
    }
    contribs.sort((a, b) => Math.abs(b.raw_contribution) - Math.abs(a.raw_contribution));
    const rawRatio = weightNorm > 0 ? weightedImpact / Math.max(1e-6, weightNorm) : 0.0;
    const rawTilt =
      snapshot?.sector_tilts_json?.[secName] ??
      snapshot?.sector_tilts_json?.[lookupSec];
    const aiTilt = typeof rawTilt === 'number' && Number.isFinite(rawTilt) ? clamp(rawTilt, -0.25, 0.25) : 0.0;

    const matchedEvents = eventOverlays
      .filter((ev) => {
        if (!ev || ev.is_active === false || (ev.symbols && ev.symbols.length > 0)) return false;
        if (!ev.sectors || ev.sectors.length === 0) return true;
        return ev.sectors.some((s) => s.toLowerCase() === secName.toLowerCase() || s.toLowerCase() === lookupSec.toLowerCase());
      })
      .map((ev) => ({
        id: ev.id,
        title: ev.title,
        category: ev.category,
        score_delta: ev.score_delta,
        effective_from: ev.effective_from,
        expires_at: ev.expires_at,
        source_url: null,
        notes: ev.notes || '',
      }));
    const eventDelta = clamp(
      matchedEvents.reduce((acc, ev) => acc + clamp(Number(ev.score_delta || 0), -10, 10) * 0.75, 0),
      -10,
      10,
    );
    const blendedRatio = clamp(0.85 * rawRatio + aiTilt, -1.0, 1.0);
    const impactScore = roundN(clamp(blendedRatio * 100.0 + eventDelta, -100.0, 100.0), 1);
    const stance =
      impactScore >= 35
        ? 'Strong Tailwind'
        : impactScore >= 12
          ? 'Tailwind'
          : impactScore > -12
            ? 'Neutral'
            : impactScore > -35
              ? 'Headwind'
              : 'Strong Headwind';
    const expRetAdj = roundN(clamp(blendedRatio * 4.0, -4.5, 3.5), 2);
    const topDrivers = contribs
      .filter((c) => Math.abs(c.raw_contribution) > 0.001)
      .slice(0, 2)
      .map((c) => `${c.label} (${c.display_pts >= 0 ? '+' : ''}${c.display_pts.toFixed(2)})`)
      .join(', ');

    sectors[secName] = {
      sector: secName,
      macro_impact_score: impactScore,
      macro_stance: stance,
      expected_return_adj_pct: expRetAdj,
      top_drivers: topDrivers || 'Balanced macro exposure',
      active_event_count: matchedEvents.length,
      numerator_sum: roundN(weightedImpact, 5),
      denominator: roundN(weightNorm, 5),
      raw_ratio: roundN(rawRatio, 4),
      formula: 'sector_ratio = sum(beta × score × weight × freshness × confidence) / sum(|beta| × weight × freshness × confidence)',
      contributions: contribs,
      event_overlays: matchedEvents,
      news_note:
        matchedEvents.length > 0
          ? null
          : 'Driven by deterministic macro sensitivity formula (no specific news article matched)',
    };
  }

  return {
    disclaimer: 'Reference & Audit Only — Not a Recommendation',
    macro_regime_version: 'top10_v2_calibrated',
    as_of_date: snapshot?.as_of_date ?? null,
    overall_score: overallScore,
    base_score: baseScore,
    event_overlay_pts: eventPts,
    legacy_snapshot_score: snapshot?.overall_macro_score ?? null,
    coverage,
    regime_label: snapshot?.regime_label ?? null,
    categories,
    pillars,
    sectors,
  };
}
