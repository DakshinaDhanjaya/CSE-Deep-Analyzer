import type {
  AnnouncementRow,
  CalibrationRow,
  Company,
  ComputedRatio,
  MacroEventOverlay,
  MacroOfficialIndicator,
  MacroRegimeSnapshot,
  MergedFundamental,
  OptimizerInput,
  PriceDaily,
  PriceMonthly,
  QualitativeScan,
  ReportRow,
  ScoreRow,
  ScreenerItem,
  SectorBenchmark,
  SyncMetadata,
  TechnicalSignalLatest,
} from '../types.ts';
import { supabase } from './supabase.ts';

let screenerCache: ScreenerItem[] | null = null;
let syncMetaCache: SyncMetadata | null = null;
let companiesCache: Company[] | null = null;

const INDEX_SYMBOLS = new Set(['ASPI', 'SNP', 'SNP20']);
const NON_EQUITY_SUFFIXES = new Set(['.R0000', '.R0001', '.U0000', '.W0000', '.P0000', '.D0000']);

export function isEquitySymbol(symbol: string): boolean {
  const clean = symbol.trim().toUpperCase();
  if (!clean || INDEX_SYMBOLS.has(clean)) return false;
  const dot = clean.indexOf('.');
  if (dot !== -1) {
    const suffix = clean.slice(dot);
    if (NON_EQUITY_SUFFIXES.has(suffix) || suffix.startsWith('.R')) return false;
  }
  return true;
}

function numOrNull(v: unknown): number | null {
  if (typeof v === 'number' && Number.isFinite(v)) return v;
  if (typeof v === 'string' && v.trim() !== '') {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function deriveTechTags(tech: TechnicalSignalLatest | null, price: number | null): string[] {
  if (!tech) return [];
  const tags: string[] = [];
  if (tech.signal_golden_cross || tech.signal_golden_cross_entry) tags.push('GC');
  if (tech.signal_rsi_oversold) tags.push('OS');
  if (tech.signal_rsi_overbought) tags.push('OB');
  if (price != null && tech.bb_upper != null && price > tech.bb_upper) tags.push('BB_BREAK');
  if (tech.signal_volume_spike) tags.push('VOL');
  return tags;
}

function parsePlaybooks(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.filter((x): x is string => typeof x === 'string');
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const p = JSON.parse(raw);
      return Array.isArray(p) ? p.filter((x): x is string => typeof x === 'string') : [];
    } catch {
      return [];
    }
  }
  return [];
}

export async function fetchSyncMetadata(): Promise<SyncMetadata | null> {
  if (!supabase) return null;
  if (syncMetaCache) return syncMetaCache;
  const { data } = await supabase.from('sync_metadata').select('*').eq('id', 1).maybeSingle();
  syncMetaCache = (data as SyncMetadata) || null;
  return syncMetaCache;
}

export async function fetchCompanies(): Promise<Company[]> {
  if (!supabase) return [];
  if (companiesCache) return companiesCache;
  const { data } = await supabase.from('companies').select('*').order('symbol');
  companiesCache = (data as Company[]) || [];
  return companiesCache;
}

export async function fetchScreenerData(): Promise<ScreenerItem[]> {
  if (!supabase) return [];
  if (screenerCache) return screenerCache;

  const [compRes, scoreRes, ratioRes, mergedRes, optRes, techRes, qualRes] = await Promise.all([
    supabase.from('companies').select('*').order('symbol'),
    supabase.from('scores').select('*'),
    supabase.from('computed_ratios').select('*'),
    supabase.from('merged_fundamentals').select('*'),
    supabase.from('optimizer_inputs').select('*'),
    supabase.from('technical_signals_latest').select('*'),
    supabase.from('report_qualitative_scans').select('*').order('scanned_at', { ascending: false }),
  ]);

  const companies = (compRes.data as Company[]) || [];
  companiesCache = companies;
  const scoreMap = new Map(((scoreRes.data as ScoreRow[]) || []).map((s) => [s.symbol, s]));
  const ratioMap = new Map(((ratioRes.data as ComputedRatio[]) || []).map((r) => [r.symbol, r]));
  // merged_fundamentals is keyed on std_symbol, also index cse_symbol for safety
  const mergedMap = new Map<string, MergedFundamental>();
  for (const m of (mergedRes.data as MergedFundamental[]) || []) {
    if (m.std_symbol) mergedMap.set(m.std_symbol, m);
    if (m.cse_symbol) mergedMap.set(m.cse_symbol.toUpperCase(), m);
  }
  const optMap = new Map(((optRes.data as OptimizerInput[]) || []).map((o) => [o.symbol, o]));
  const techMap = new Map(((techRes.data as TechnicalSignalLatest[]) || []).map((t) => [t.symbol, t]));
  const qualMap = new Map<string, QualitativeScan>();
  for (const q of (qualRes.data as QualitativeScan[]) || []) {
    if (!qualMap.has(q.ticker)) qualMap.set(q.ticker, q);
  }

  const items: ScreenerItem[] = companies
    .filter((c) => isEquitySymbol(c.symbol))
    .map((c) => {
    const sc = scoreMap.get(c.symbol);
    const rt = ratioMap.get(c.symbol);
    const mf = mergedMap.get(rt?.std_symbol || c.symbol) || mergedMap.get(c.symbol.toUpperCase());
    const op = optMap.get(c.symbol);
    const tech = techMap.get(c.symbol) ?? null;
    const qual = qualMap.get(c.symbol) ?? null;
    const flags = Array.isArray(sc?.flags_json) ? sc.flags_json : [];
    const drivers = sc?.drivers_json ?? {};
    const metrics = (drivers.metrics ?? {}) as Record<string, unknown>;
    const price = rt?.latest_price ?? tech?.close ?? mf?.cse_close ?? mf?.tv_close ?? null;
    const ratingEligible =
      drivers.rating_eligible != null
        ? Boolean(drivers.rating_eligible)
        : Boolean(sc && sc.rating !== 'Insufficient data');
    const technicalOnly =
      drivers.technical_only != null
        ? Boolean(drivers.technical_only)
        : Boolean(!ratingEligible && sc?.pillars_json?.momentum?.score != null);

    return {
      symbol: c.symbol,
      name: c.name,
      sector: c.sector,
      is_sp_sl20: c.is_sp_sl20,
      fiscal_year_end_month: c.fiscal_year_end_month,
      market_cap: rt?.market_cap ?? mf?.market_cap ?? c.market_cap,
      price,
      price_date: rt?.latest_price_date ?? tech?.trade_date ?? null,
      week_52_high: rt?.week_52_high ?? mf?.week_52_high ?? null,
      week_52_low: rt?.week_52_low ?? mf?.week_52_low ?? null,
      tv_ticker: mf?.tv_ticker ?? null,
      eps_ttm: mf?.earnings_per_share_basic_ttm ?? null,

      composite: ratingEligible ? (sc?.composite ?? null) : null,
      base_composite: sc?.base_composite ?? null,
      rating: ratingEligible ? (sc?.rating ?? 'Insufficient data') : 'Insufficient data',
      base_rating: sc?.base_rating ?? null,
      rating_note: sc?.rating_note ?? null,
      confidence: sc?.confidence ?? 'Low',
      data_source: sc?.data_source ?? (ratingEligible && sc ? 'db' : 'none'),
      safety_tier: sc?.safety_tier ?? null,
      fair_value: sc?.fair_value ?? null,
      mos_pct: sc?.mos_pct ?? null,
      base_mos_pct: sc?.base_mos_pct ?? null,
      macro_impact_score: sc?.macro_impact_score ?? null,
      macro_stance: sc?.macro_stance ?? null,
      macro_drivers: sc?.macro_drivers ?? null,
      macro_regime_version: sc?.macro_regime_version ?? null,
      macro_coverage: sc?.macro_coverage ?? null,
      macro_adjustment_pts: sc?.macro_adjustment_pts ?? null,
      macro_return_shift_pct: sc?.macro_return_shift_pct ?? null,
      macro_price_bear: sc?.macro_price_bear ?? null,
      macro_price_base: sc?.macro_price_base ?? null,
      macro_price_bull: sc?.macro_price_bull ?? null,
      macro_upside_pct: sc?.macro_upside_pct ?? null,
      macro_downside_pct: sc?.macro_downside_pct ?? null,
      macro_downside_risk_pct: sc?.macro_downside_risk_pct ?? null,
      macro_risk_level: sc?.macro_risk_level ?? null,
      macro_risk_reward_ratio: sc?.macro_risk_reward_ratio ?? null,
      pillars_json: sc?.pillars_json ?? {},
      drivers_json: drivers,
      flags_json: flags,
      playbooks: parsePlaybooks(sc?.playbooks_json),
      report_period_used: sc?.report_period_used ?? null,
      computed_at: sc?.computed_at ?? null,

      pe: numOrNull(metrics.pe) ?? rt?.pe_ttm ?? mf?.price_earnings_ttm ?? null,
      pe_reason: rt?.pe_reason ?? null,
      pb: numOrNull(metrics.pb) ?? rt?.pb ?? mf?.price_book_fq ?? null,
      pb_reason: rt?.pb_reason ?? null,
      roe: numOrNull(metrics.roe) ?? rt?.roe ?? mf?.return_on_equity ?? null,
      roe_reason: rt?.roe_reason ?? null,
      roa: mf?.return_on_assets ?? null,
      debt_to_equity: numOrNull(metrics.debt_equity) ?? rt?.debt_to_equity ?? mf?.debt_to_equity ?? null,
      de_reason: rt?.de_reason ?? null,
      div_yield: numOrNull(metrics.dividend_yield) ?? rt?.div_yield ?? mf?.dividends_yield ?? null,
      div_yield_reason: rt?.div_yield_reason ?? null,
      net_margin: numOrNull(metrics.net_margin) ?? rt?.net_margin ?? null,
      net_margin_reason: rt?.net_margin_reason ?? null,
      beta: op?.beta_vs_aspi ?? rt?.beta ?? mf?.beta ?? null,

      tech_signal: sc?.tech_signal ?? null,
      rs_rating: sc?.rs_rating ?? null,
      rs_vs_aspi_63d_pct: sc?.rs_vs_aspi_63d_pct ?? null,
      rvol_20d: sc?.rvol_20d ?? null,
      accum_ratio_10d: sc?.accum_ratio_10d ?? null,
      smart_money_signal: sc?.smart_money_signal ?? null,
      market_stage: sc?.market_stage ?? null,
      pct_from_52w_high: sc?.pct_from_52w_high ?? null,
      vcp_tightness: sc?.vcp_tightness ?? null,
      action_status: sc?.action_status ?? null,
      action_reason: sc?.action_reason ?? null,
      entry_zone_low: sc?.entry_zone_low ?? null,
      entry_zone_high: sc?.entry_zone_high ?? null,
      stop_loss: sc?.stop_loss ?? null,
      target_price: sc?.target_price ?? null,
      net_rr_ratio: sc?.net_rr_ratio ?? null,
      net_upside_pct: sc?.net_upside_pct ?? null,
      net_risk_pct: sc?.net_risk_pct ?? null,

      rating_eligible: ratingEligible,
      technical_only: technicalOnly,
      illiquid: flags.includes('Illiquid'),
      sector_model: typeof drivers.sector_model === 'string' ? drivers.sector_model : null,
      sector_benchmark_note: typeof drivers.sector_benchmark_note === 'string' ? drivers.sector_benchmark_note : null,
      cross_check_warning: typeof drivers.cross_check_warning === 'string' ? drivers.cross_check_warning : null,
      stale_filing_warning: typeof drivers.stale_filing_warning === 'string' ? drivers.stale_filing_warning : null,
      extraction_method: null,
      red_flags: Array.isArray(drivers.red_flags) ? drivers.red_flags : [],
      green_flags: Array.isArray(drivers.green_flags) ? drivers.green_flags : [],
      parent_pb: numOrNull(metrics.parent_pb),
      roic: numOrNull(metrics.roic),
      roce: numOrNull(metrics.roce),
      ev_ebit: numOrNull(metrics.ev_ebit),
      ev_ebitda: numOrNull(metrics.ev_ebitda),
      fcf_yield: numOrNull(metrics.fcf_yield),
      altman_z2: numOrNull(metrics.altman_z2),
      piotroski_f: numOrNull(metrics.piotroski_f),
      interest_coverage: numOrNull(metrics.interest_coverage),
      cash_conversion: numOrNull(metrics.cash_conversion),
      tech_tags: deriveTechTags(tech, price),

      tech,
      avg_daily_turnover: op?.avg_daily_turnover ?? null,
      annualized_return: op?.annualized_return ?? null,
      annualized_vol: op?.annualized_vol ?? null,
      qual,
    };
  });

  screenerCache = items;
  return items;
}

export async function fetchLatestMacroRegime(): Promise<MacroRegimeSnapshot | null> {
  if (!supabase) return null;
  const { data } = await supabase
    .from('macro_regime_snapshots')
    .select('*')
    .order('as_of_date', { ascending: false })
    .order('id', { ascending: false })
    .limit(1)
    .maybeSingle();
  return (data as MacroRegimeSnapshot) || null;
}

export async function fetchMacroOfficialIndicators(): Promise<MacroOfficialIndicator[]> {
  if (!supabase) return [];
  try {
    const { data, error } = await supabase
      .from('macro_official_indicators')
      .select('indicator_key, label, value, text_value, unit, as_of_date, source_org, source_tier, source_url, fetched_at');
    if (error || !Array.isArray(data)) return [];
    return (data as Record<string, unknown>[]).map((row) => {
      const k = String(row.indicator_key || row.key || '');
      return {
        key: k,
        indicator_key: k,
        label: String(row.label || k),
        value: numOrNull(row.value),
        text_value: typeof row.text_value === 'string' ? row.text_value : null,
        unit: typeof row.unit === 'string' ? row.unit : '',
        as_of_date: typeof row.as_of_date === 'string' ? row.as_of_date : null,
        source_org: typeof row.source_org === 'string' ? row.source_org : '',
        source_tier: typeof row.source_tier === 'string' ? row.source_tier : '',
        source_url: typeof row.source_url === 'string' ? row.source_url : null,
        fetched_at: typeof row.fetched_at === 'string' ? row.fetched_at : null,
      };
    });
  } catch {
    return [];
  }
}

export async function fetchSectorBenchmarks(): Promise<SectorBenchmark[]> {
  if (!supabase) return [];
  const { data } = await supabase.from('sector_benchmarks').select('*').order('sector');
  return (data as SectorBenchmark[]) || [];
}

export async function fetchCalibration(): Promise<CalibrationRow | null> {
  if (!supabase) return null;
  const { data } = await supabase.from('calibration').select('*').order('id', { ascending: false }).limit(1).maybeSingle();
  return (data as CalibrationRow) || null;
}

export async function fetchActiveMacroEvents(): Promise<MacroEventOverlay[]> {
  if (!supabase) return [];
  try {
    const { data, error } = await supabase
      .from('macro_event_overlays')
      .select('*')
      .order('expires_at', { ascending: true });
    if (error || !Array.isArray(data)) return [];
    const today = new Date().toISOString().slice(0, 10);
    const out: MacroEventOverlay[] = [];
    for (const row of data as Record<string, unknown>[]) {
      if (row.is_active === false || row.is_active === 0) continue;
      const eff = String(row.effective_from || '').slice(0, 10);
      const exp = String(row.expires_at || '').slice(0, 10);
      if (!exp || today > exp) continue;
      if (eff && today < eff) continue;
      let sectors: string[] = [];
      let symbols: string[] = [];
      try {
        const rawSec = row.sectors_json ?? row.sectors;
        sectors = Array.isArray(rawSec)
          ? rawSec.map(String)
          : typeof rawSec === 'string' && rawSec.trim()
            ? JSON.parse(rawSec)
            : [];
      } catch {
        sectors = [];
      }
      try {
        const rawSym = row.symbols_json ?? row.symbols;
        symbols = Array.isArray(rawSym)
          ? rawSym.map(String)
          : typeof rawSym === 'string' && rawSym.trim()
            ? JSON.parse(rawSym)
            : [];
      } catch {
        symbols = [];
      }
      out.push({
        id: String(row.id || ''),
        title: String(row.title || ''),
        category: String(row.category || ''),
        effective_from: eff,
        expires_at: exp,
        sectors,
        symbols,
        score_delta: Number(row.score_delta ?? 0) || 0,
        notes: typeof row.notes === 'string' ? row.notes : undefined,
        is_active: true,
      });
    }
    return out;
  } catch {
    return [];
  }
}

export async function fetchRecentAnnouncements(limit = 12): Promise<AnnouncementRow[]> {
  if (!supabase) return [];
  const { data } = await supabase
    .from('announcements')
    .select('id, symbol, published_at, title, category')
    .order('published_at', { ascending: false })
    .limit(limit);
  return (data as AnnouncementRow[]) || [];
}

export async function fetchLatestQualitativeScans(limit = 10): Promise<QualitativeScan[]> {
  if (!supabase) return [];
  const { data } = await supabase
    .from('report_qualitative_scans')
    .select('*')
    .order('scanned_at', { ascending: false })
    .limit(limit);
  return (data as QualitativeScan[]) || [];
}

export async function fetchCompanyBundle(symbol: string) {
  if (!supabase) {
    return {
      company: null,
      score: null,
      ratio: null,
      merged: null,
      reports: [] as ReportRow[],
      prices: [] as PriceDaily[],
      signal: null,
      scans: [] as QualitativeScan[],
      announcements: [] as AnnouncementRow[],
    };
  }
  const sym = symbol.toUpperCase();
  const [compRes, scoreRes, ratioRes, repRes, priceRes, sigRes, scanRes, annRes] = await Promise.all([
    supabase.from('companies').select('*').eq('symbol', sym).maybeSingle(),
    supabase.from('scores').select('*').eq('symbol', sym).maybeSingle(),
    supabase.from('computed_ratios').select('*').eq('symbol', sym).maybeSingle(),
    supabase
      .from('reports')
      .select('*')
      .eq('symbol', sym)
      .order('fiscal_year', { ascending: false })
      .order('period', { ascending: false }),
    supabase.from('prices_daily').select('*').eq('symbol', sym).order('date', { ascending: true }).limit(400),
    supabase.from('technical_signals_latest').select('*').eq('symbol', sym).maybeSingle(),
    supabase.from('report_qualitative_scans').select('*').eq('ticker', sym).order('scanned_at', { ascending: false }),
    supabase
      .from('announcements')
      .select('id, symbol, published_at, title, category')
      .eq('symbol', sym)
      .order('published_at', { ascending: false })
      .limit(100),
  ]);
  const ratio = (ratioRes.data as ComputedRatio) || null;
  const stdSym = ratio?.std_symbol || sym.split('.')[0];
  let { data: mergedData } = await supabase.from('merged_fundamentals').select('*').eq('std_symbol', stdSym).maybeSingle();
  if (!mergedData) {
    const byCse = await supabase.from('merged_fundamentals').select('*').eq('cse_symbol', sym).maybeSingle();
    mergedData = byCse.data;
  }
  const allReports = (repRes.data as ReportRow[]) || [];
  const verifiedReports = allReports.filter((r) => {
    const st = String(r.status || '').toLowerCase();
    return st === 'valid' || st === 'verified';
  });
  return {
    company: (compRes.data as Company) || null,
    score: (scoreRes.data as ScoreRow) || null,
    ratio,
    merged: (mergedData as MergedFundamental) || null,
    reports: verifiedReports.length > 0 ? verifiedReports : allReports,
    prices: (priceRes.data as PriceDaily[]) || [],
    signal: (sigRes.data as TechnicalSignalLatest) || null,
    scans: (scanRes.data as QualitativeScan[]) || [],
    announcements: (annRes.data as AnnouncementRow[]) || [],
  };
}

export async function fetchMonthlyPricesForSymbols(symbols: string[]): Promise<PriceMonthly[]> {
  if (!supabase || !symbols.length) return [];
  const unique = Array.from(new Set([...symbols.map((s) => s.toUpperCase()), 'ASPI']));
  const { data } = await supabase
    .from('price_monthly')
    .select('*')
    .in('symbol', unique)
    .order('month', { ascending: true });
  return (data as PriceMonthly[]) || [];
}

export async function fetchReportsForSymbols(symbols: string[]): Promise<ReportRow[]> {
  if (!supabase || !symbols.length) return [];
  const { data } = await supabase
    .from('reports')
    .select('*')
    .in('symbol', symbols.map((s) => s.toUpperCase()))
    .order('fiscal_year', { ascending: false });
  return (data as ReportRow[]) || [];
}

export async function fetchFullScoresForSymbols(symbols: string[]): Promise<ScoreRow[]> {
  if (!supabase || !symbols.length) return [];
  const { data } = await supabase.from('scores').select('*').in('symbol', symbols.map((s) => s.toUpperCase()));
  return (data as ScoreRow[]) || [];
}
