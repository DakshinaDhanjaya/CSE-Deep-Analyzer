export interface SyncMetadata {
  id: number;
  synced_at: string;
  db_user_version: number | null;
  latest_price_date: string | null;
  latest_report_period: string | null;
  companies_count: number;
  scores_count: number;
  reports_count: number;
  notes: string | null;
}

export interface Company {
  symbol: string;
  name: string;
  sector: string;
  isin: string | null;
  last_synced_at: string | null;
  stock_id: number | null;
  market_cap: number | null;
  quantity_issued: number | null;
  is_sp_sl20: boolean;
  fiscal_year_end_month: number | null;
}

export interface PillarDetail {
  score?: number | null;
  weight?: number;
  effective_weight?: number;
  coverage?: number;
  coverage_weight?: number;
}

export interface ScoreDriverItem {
  pillar: string;
  label: string;
  impact: number;
  detail: string;
}

export interface ScoreRow {
  symbol: string;
  composite: number | null;
  rating: string;
  confidence: string;
  pillars_json: Record<string, PillarDetail>;
  drivers_json: {
    positive_drivers?: ScoreDriverItem[];
    negative_drivers?: ScoreDriverItem[];
    metrics?: Record<string, number | string | null>;
    green_flags?: string[];
    red_flags?: string[];
    rating_eligible?: boolean | null;
    technical_only?: boolean | null;
    sector_model?: string | null;
    sector_benchmark_note?: string | null;
    cross_check_warning?: string | null;
    stale_filing_warning?: string | null;
    extraction_method?: string | null;
  };
  flags_json: string[];
  report_period_used: string | null;
  computed_at: string;
  macro_impact_score: number | null;
  macro_stance: string | null;
  macro_drivers: string | null;
  macro_regime_version?: string | null;
  macro_coverage?: number | null;
  macro_adjustment_pts?: number | null;
  macro_return_shift_pct?: number | null;
  macro_price_bear?: number | null;
  macro_price_base?: number | null;
  macro_price_bull?: number | null;
  macro_upside_pct?: number | null;
  macro_downside_pct?: number | null;
  macro_downside_risk_pct?: number | null;
  macro_risk_level?: string | null;
  macro_risk_reward_ratio?: number | null;
  base_composite: number | null;
  base_rating: string | null;
  base_mos_pct: number | null;
  data_source: string | null;
  fair_value: number | null;
  mos_pct: number | null;
  safety_tier: string | null;
  tech_signal: string | null;
  rating_note: string | null;
  rs_rating: number | null;
  rs_vs_aspi_63d_pct: number | null;
  rvol_20d: number | null;
  accum_ratio_10d: number | null;
  smart_money_signal: string | null;
  market_stage: string | null;
  pct_from_52w_high: number | null;
  vcp_tightness: number | null;
  action_status: string | null;
  action_reason: string | null;
  playbooks_json: string[] | null;
  entry_zone_low: number | null;
  entry_zone_high: number | null;
  stop_loss: number | null;
  target_price: number | null;
  net_rr_ratio: number | null;
  net_upside_pct: number | null;
  net_risk_pct: number | null;
}

export interface ComputedRatio {
  symbol: string;
  std_symbol: string;
  cse_name: string | null;
  sector: string | null;
  latest_price: number | null;
  latest_price_date: string | null;
  market_cap: number | null;
  beta: number | null;
  week_52_high: number | null;
  week_52_low: number | null;
  quantity_issued: number | null;
  pe_ttm: number | null;
  pe_reason: string | null;
  pb: number | null;
  pb_reason: string | null;
  roe: number | null;
  roe_reason: string | null;
  debt_to_equity: number | null;
  de_reason: string | null;
  div_yield: number | null;
  div_yield_reason: string | null;
  net_margin: number | null;
  net_margin_reason: string | null;
  report_period: string | null;
  source: string;
  computed_at: string;
}

export interface MergedFundamental {
  std_symbol: string;
  cse_symbol: string | null;
  cse_name: string | null;
  sector: string | null;
  cse_close: number | null;
  market_cap: number | null;
  beta: number | null;
  week_52_high: number | null;
  week_52_low: number | null;
  quantity_issued: number | null;
  tv_ticker: string | null;
  tv_name: string | null;
  tv_close: number | null;
  price_earnings_ttm: number | null;
  price_book_fq: number | null;
  return_on_equity: number | null;
  return_on_assets: number | null;
  earnings_per_share_basic_ttm: number | null;
  debt_to_equity: number | null;
  dividends_yield: number | null;
  fetched_at: string | null;
}

export interface ReportRow {
  id: string;
  symbol: string;
  fiscal_year: number;
  period: string;
  level: string;
  revenue: number | null;
  net_profit: number | null;
  total_assets: number | null;
  total_liabilities: number | null;
  total_equity: number | null;
  eps: number | null;
  operating_cash_flow: number | null;
  cash_at_end: number | null;
  current_assets: number | null;
  current_liabilities: number | null;
  long_term_debt: number | null;
  interest_expense: number | null;
  ebit: number | null;
  retained_earnings: number | null;
  dividends_per_share: number | null;
  shares_outstanding: number | null;
  gross_profit: number | null;
  eps_diluted: number | null;
  profit_attributable_to_parent: number | null;
  results_from_operating_activities: number | null;
  profit_before_tax: number | null;
  investing_cash_flow: number | null;
  financing_cash_flow: number | null;
  capex: number | null;
  free_cash_flow: number | null;
  non_current_liabilities: number | null;
  net_interest_income: number | null;
  npl_ratio: number | null;
  capital_adequacy_ratio: number | null;
  cost_of_sales: number | null;
  income_tax_expense: number | null;
  finance_income: number | null;
  equity_attributable_to_parent: number | null;
  non_controlling_interest: number | null;
  stated_capital: number | null;
  short_term_debt: number | null;
  lease_liabilities: number | null;
  total_debt: number | null;
  depreciation_amortization: number | null;
  fair_value_gains: number | null;
  inventories: number | null;
  trade_receivables: number | null;
  dividends_paid: number | null;
  impairment_charges: number | null;
  status: string;
  verified_at: string | null;
  created_at: string;
  units_multiplier: number;
  units_source: string;
  needs_unit_confirmation: boolean;
  extraction_status: string | null;
  profile_used: string | null;
  period_end_date: string | null;
  months_covered: number | null;
  fiscal_year_end_month: number | null;
  llm_assisted: boolean;
  verification_method: 'manual' | 'ai_verified' | 'pdfplumber' | 'rule';
  has_derived_component: boolean;
  has_ytd_adjustment: boolean;
}

export interface SectorBenchmark {
  sector: string;
  median_pe: number | null;
  median_pb: number | null;
  median_roe: number | null;
  median_net_margin: number | null;
  median_debt_equity: number | null;
  sample_size: number;
  computed_at: string;
}

export interface MacroRegimeSnapshot {
  id: number;
  as_of_date: string;
  source: string;
  regime_label: string;
  overall_macro_score: number;
  volatility_multiplier: number;
  factors_json: Array<{ key: string; label: string; short_label?: string; score: number; confidence?: number; trend?: string; rationale?: string }>;
  sector_tilts_json: Record<string, number>;
  summary: string;
  catalysts_json: string[];
  created_at: string;
  official_indicators_json?: Record<string, unknown> | Array<Record<string, unknown>> | null;
  sources_json?: Array<{ title?: string; url?: string; name?: string } | string> | null;
  forward_risks_json?: string[] | null;
  sector_catalysts_json?: Record<string, string | string[]> | null;
}

export interface MacroOfficialIndicator {
  key: string;
  indicator_key?: string;
  label: string;
  value: number | null;
  text_value: string | null;
  unit: string;
  as_of_date: string | null;
  source_org: string;
  source_tier: string;
  source_url: string | null;
  fetched_at: string | null;
}

export interface MacroEventOverlay {
  id: string;
  title: string;
  category: string;
  effective_from: string;
  expires_at: string;
  sectors: string[];
  symbols: string[];
  score_delta: number;
  notes?: string;
  is_active?: boolean;
}

export interface CalibrationRow {
  id: number;
  active_basis: string;
  cutoffs_json: { strong_buy?: number; buy?: number; hold?: number; sell?: number };
  distribution_json: Record<string, number>;
  computed_at: string;
}

export interface PriceDaily {
  symbol: string;
  date: string;
  high: number | null;
  low: number | null;
  close: number;
  volume: number | null;
  turnover: number | null;
}

export interface PriceMonthly {
  symbol: string;
  month: string;
  month_end_date: string;
  close: number;
  monthly_return: number | null;
  volume: number | null;
  turnover: number | null;
  obs_count: number;
}

export interface OptimizerInput {
  symbol: string;
  annualized_return: number | null;
  annualized_vol: number | null;
  avg_daily_turnover: number | null;
  beta_vs_aspi: number | null;
  obs_count: number;
  as_of_date: string | null;
}

export interface TechnicalSignalLatest {
  symbol: string;
  trade_date: string;
  close: number;
  ema_9: number | null;
  ema_21: number | null;
  ema_50: number | null;
  ema_200: number | null;
  rsi_14: number | null;
  macd: number | null;
  macd_hist: number | null;
  macd_signal: number | null;
  bb_lower: number | null;
  bb_mid: number | null;
  bb_upper: number | null;
  atr_14: number | null;
  obv: number | null;
  signal_golden_cross: boolean;
  signal_golden_cross_entry: boolean;
  signal_rsi_overbought: boolean;
  signal_rsi_oversold: boolean;
  signal_volume_spike: boolean;
  computed_at: string;
}

export interface AnnouncementRow {
  id: string;
  symbol: string;
  published_at: string | null;
  title: string;
  category: string;
}

export interface QualitativeScan {
  id: number;
  report_id: string;
  ticker: string;
  scanned_at: string;
  provider_model: string | null;
  status: string;
  one_off_items_json: Array<Record<string, unknown> | string>;
  total_one_off_net_lkr: number | null;
  red_flags_json: Array<Record<string, unknown> | string>;
  catalysts_json: Array<Record<string, unknown> | string>;
  overall_risk_level: string;
  summary_short: string | null;
}

export interface ScreenerItem {
  symbol: string;
  name: string;
  sector: string;
  is_sp_sl20: boolean;
  fiscal_year_end_month: number | null;
  market_cap: number | null;
  price: number | null;
  price_date: string | null;
  week_52_high: number | null;
  week_52_low: number | null;
  tv_ticker: string | null;
  eps_ttm: number | null;
  // Score & Macro
  composite: number | null;
  base_composite: number | null;
  rating: string;
  base_rating: string | null;
  rating_note: string | null;
  confidence: string;
  data_source: string | null;
  safety_tier: string | null;
  fair_value: number | null;
  mos_pct: number | null;
  base_mos_pct: number | null;
  macro_impact_score: number | null;
  macro_stance: string | null;
  macro_drivers: string | null;
  macro_regime_version?: string | null;
  macro_coverage?: number | null;
  macro_adjustment_pts?: number | null;
  macro_return_shift_pct?: number | null;
  macro_price_bear?: number | null;
  macro_price_base?: number | null;
  macro_price_bull?: number | null;
  macro_upside_pct?: number | null;
  macro_downside_pct?: number | null;
  macro_downside_risk_pct?: number | null;
  macro_risk_level?: string | null;
  macro_risk_reward_ratio?: number | null;
  pillars_json: Record<string, PillarDetail>;
  drivers_json: ScoreRow['drivers_json'];
  flags_json: string[];
  playbooks: string[];
  report_period_used: string | null;
  computed_at: string | null;
  // Ratios + reasons
  pe: number | null;
  pe_reason: string | null;
  pb: number | null;
  pb_reason: string | null;
  roe: number | null;
  roe_reason: string | null;
  roa: number | null;
  debt_to_equity: number | null;
  de_reason: string | null;
  div_yield: number | null;
  div_yield_reason: string | null;
  net_margin: number | null;
  net_margin_reason: string | null;
  beta: number | null;
  // Trader Radar & Trade Setup
  tech_signal: string | null;
  rs_rating: number | null;
  rs_vs_aspi_63d_pct: number | null;
  rvol_20d: number | null;
  accum_ratio_10d: number | null;
  smart_money_signal: string | null;
  market_stage: string | null;
  pct_from_52w_high: number | null;
  vcp_tightness: number | null;
  action_status: string | null;
  action_reason: string | null;
  entry_zone_low: number | null;
  entry_zone_high: number | null;
  stop_loss: number | null;
  target_price: number | null;
  net_rr_ratio: number | null;
  net_upside_pct: number | null;
  net_risk_pct: number | null;
  // Local-parity derived & driver fields
  rating_eligible: boolean;
  technical_only: boolean;
  illiquid: boolean;
  sector_model: string | null;
  sector_benchmark_note: string | null;
  cross_check_warning: string | null;
  stale_filing_warning: string | null;
  extraction_method: string | null;
  red_flags: string[];
  green_flags: string[];
  parent_pb: number | null;
  roic: number | null;
  roce: number | null;
  ev_ebit: number | null;
  ev_ebitda: number | null;
  fcf_yield: number | null;
  altman_z2: number | null;
  piotroski_f: number | null;
  interest_coverage: number | null;
  cash_conversion: number | null;
  tech_tags: string[];
  // Technical Signals Latest
  tech: TechnicalSignalLatest | null;
  // Optimizer inputs
  avg_daily_turnover: number | null;
  annualized_return: number | null;
  annualized_vol: number | null;
  // Qualitative Scan Latest
  qual: QualitativeScan | null;
}

export interface UserProfile {
  id: string;
  email: string | null;
  display_name: string | null;
  avatar_url: string | null;
  default_fee_pct: number;
  default_wht_pct: number;
}

export interface UserWatchlistRow {
  symbol: string;
  last_seen_rating: string | null;
  added_at: string;
}

export interface UserHoldingRow {
  id: string;
  symbol: string;
  quantity: number;
  buy_price: number;
  buy_date: string | null;
  last_seen_rating: string | null;
  notes: string | null;
}

export interface UserTransactionRow {
  id: string;
  symbol: string;
  tx_type: 'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT';
  quantity: number | null;
  price: number | null;
  fee_amount: number;
  tx_date: string;
  notes: string | null;
}

export interface ComparisonHistoryItem {
  id: string;
  symbols: string[];
  symbols_key: string;
  title: string | null;
  pinned: boolean;
  view_count: number;
  last_viewed_at: string;
}

export interface OptimizerScenarioRow {
  id: string;
  name: string;
  config_json: Record<string, unknown>;
  allocations_json: unknown[];
  summary_json: Record<string, unknown>;
  updated_at: string;
}
