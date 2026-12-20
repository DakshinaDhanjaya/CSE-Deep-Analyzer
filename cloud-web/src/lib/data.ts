import type {
  AnnouncementRow,
  CalibrationRow,
  Company,
  ComputedRatio,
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
  const [compRes, scoreRes, ratioRes, mergedRes, optRes] = await Promise.all([
    supabase.from('companies').select('*').order('symbol'),
    supabase.from('scores').select('*'),
    supabase.from('computed_ratios').select('*'),
    supabase.from('merged_fundamentals').select('*'),
    supabase.from('optimizer_inputs').select('*'),
  ]);
  const companies = (compRes.data as Company[]) || [];
  companiesCache = companies;
  const scoreMap = new Map(((scoreRes.data as ScoreRow[]) || []).map((s) => [s.symbol, s]));
  const ratioMap = new Map(((ratioRes.data as ComputedRatio[]) || []).map((r) => [r.symbol, r]));
  // IMPORTANT: merged_fundamentals is keyed on std_symbol, NOT symbol
  const mergedMap = new Map(((mergedRes.data as MergedFundamental[]) || []).map((m) => [m.std_symbol, m]));
  const optMap = new Map(((optRes.data as OptimizerInput[]) || []).map((o) => [o.symbol, o]));

  const items: ScreenerItem[] = companies.map((c) => {
    const sc = scoreMap.get(c.symbol);
    const rt = ratioMap.get(c.symbol);
    const mf = mergedMap.get(rt?.std_symbol || c.symbol);
    const op = optMap.get(c.symbol);
    return {
      symbol: c.symbol,
      name: c.name,
      sector: c.sector,
      is_sp_sl20: c.is_sp_sl20,
      fiscal_year_end_month: c.fiscal_year_end_month,
      market_cap: rt?.market_cap ?? mf?.market_cap ?? c.market_cap,
      price: rt?.latest_price ?? mf?.cse_close ?? mf?.tv_close ?? null,
      price_date: rt?.latest_price_date ?? null,
      composite: sc?.composite ?? null,
      rating: sc?.rating ?? 'Insufficient data',
      confidence: sc?.confidence ?? 'Low',
      safety_tier: sc?.safety_tier ?? null,
      fair_value: sc?.fair_value ?? null,
      mos_pct: sc?.mos_pct ?? null,
      pe: rt?.pe_ttm ?? mf?.price_earnings_ttm ?? null,
      pb: rt?.pb ?? mf?.price_book_fq ?? null,
      roe: rt?.roe ?? mf?.return_on_equity ?? null,
      roa: mf?.return_on_assets ?? null,
      debt_to_equity: rt?.debt_to_equity ?? mf?.debt_to_equity ?? null,
      div_yield: rt?.div_yield ?? mf?.dividends_yield ?? null,
      net_margin: rt?.net_margin ?? null,
      beta: op?.beta_vs_aspi ?? rt?.beta ?? mf?.beta ?? null,
      macro_impact_score: sc?.macro_impact_score ?? null,
      macro_stance: sc?.macro_stance ?? null,
      tech_signal: sc?.tech_signal ?? null,
      action_status: sc?.action_status ?? null,
      report_period_used: sc?.report_period_used ?? null,
      avg_daily_turnover: op?.avg_daily_turnover ?? null,
      annualized_return: op?.annualized_return ?? null,
      annualized_vol: op?.annualized_vol ?? null,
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

export async function fetchRecentAnnouncements(limit = 12): Promise<AnnouncementRow[]> {
  if (!supabase) return [];
  const { data } = await supabase
    .from('announcements')
    .select('id, symbol, published_at, title, category')
    .order('published_at', { ascending: false })
    .limit(limit);
  return (data as AnnouncementRow[]) || [];
}

export async function fetchCompanyBundle(symbol: string) {
  if (!supabase) {
    return {
      company: null,
      score: null,
      ratio: null,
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
      .limit(15),
  ]);
  return {
    company: (compRes.data as Company) || null,
    score: (scoreRes.data as ScoreRow) || null,
    ratio: (ratioRes.data as ComputedRatio) || null,
    reports: (repRes.data as ReportRow[]) || [],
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
