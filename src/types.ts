export type UnitsSource = 'extracted' | 'auto' | 'manual' | 'legacy_unverified';
export type UnitMultiplier = 1 | 1000 | 1000000;
export type BenchmarkBasis = 'sector' | 'market' | 'absolute';
export type CalibrationBasis = 'fixed' | 'percentile';

export interface Company {
  symbol: string;
  name: string;
  sector: string;
  isin?: string | null;
  last_synced_at?: string | null;
}

export interface FinancialData {
  _id?: string;
  company_symbol: string;
  fiscal_year: number;
  period_type: string;
  reporting_level: string;
  units?: string;
  units_multiplier?: number;
  units_source?: UnitsSource;
  unit_check_json?: string | null;
  needs_unit_confirmation?: boolean;
  period_end_date?: string | null;
  months_covered?: number | null;
  fiscal_year_end_month?: number | null;
  is_future_period?: boolean;
  validation_issues?: string[];
  total_revenue?: number;
  cost_of_sales?: number;
  gross_profit?: number;
  results_from_operating_activities?: number;
  ebit?: number;
  finance_income?: number;
  interest_expense?: number;
  profit_before_tax?: number;
  income_tax_expense?: number;
  net_profit?: number;
  profit_attributable_to_parent?: number;
  depreciation_amortization?: number;
  fair_value_gains?: number;
  impairment_charges?: number;
  eps_basic?: number;
  eps_diluted?: number;
  dps?: number;
  dividends_per_share?: number;
  shares_outstanding?: number;
  total_assets?: number;
  total_current_assets?: number;
  inventories?: number;
  trade_receivables?: number;
  total_equity?: number;
  equity_attributable_to_parent?: number;
  non_controlling_interest?: number;
  stated_capital?: number;
  retained_earnings?: number;
  total_current_liabilities?: number;
  total_non_current_liabilities?: number;
  short_term_debt?: number;
  long_term_debt?: number;
  lease_liabilities?: number;
  total_debt?: number;
  total_liabilities?: number;
  operating_cash_flow?: number;
  investing_cash_flow?: number;
  financing_cash_flow?: number;
  capex?: number;
  free_cash_flow?: number;
  dividends_paid?: number;
  cash_at_end?: number;
  net_asset_value_per_share?: number;
  net_interest_income?: number;
  npl_ratio?: number;
  capital_adequacy_ratio?: number;
  raw_text_used?: string;
  extraction_status?: string | null;
  status?: string;
  verified_at?: string | null;
  created_at?: string;
  has_pdf?: boolean;
  source_filename?: string | null;
  original_values_json?: string | null;
  cumulative_values_json?: string | null;
  extraction_checks_json?: string | null;
  llm_assisted?: boolean | null;
  sync_status?: string | null;
  last_synced_at?: string | null;
  updated_at?: string | null;
  verification_method?: 'manual' | 'ai_verified' | 'pdfplumber' | 'rule';
  has_derived_component?: boolean;
  has_ytd_adjustment?: boolean;
  profile_used?: string | null;
  needs_review: boolean;
}

export interface RatiosNewsResponse {
  symbol: string;
  ratio: Record<string, any> | null;
  merged: Record<string, any> | null;
  scans: Array<{
    id: number | string;
    report_id?: string | null;
    symbol: string;
    scanned_at: string;
    provider_model?: string | null;
    status?: string | null;
    overall_risk_level: string;
    summary_short?: string | null;
    total_one_off_net_lkr?: number | null;
    one_off_items_json?: any[];
    red_flags_json?: any[];
    catalysts_json?: any[];
  }>;
  announcements: Array<{
    id: string;
    symbol: string;
    published_at: string;
    title: string;
    category: string;
  }>;
}

export type PerformanceProfile = 'eco' | 'balanced' | 'max';

export interface SystemHardwareInfo {
  cpu_logical: number;
  cpu_physical: number;
  total_ram_gb: number;
  free_ram_gb: number;
  free_ram_pct: number;
  has_gpu: boolean;
  gpu_name?: string | null;
  vram_total_mb?: number | null;
}

export interface SystemProfileOption {
  profile: PerformanceProfile;
  label: string;
  parse_workers: number;
  min_free_ram_pct: number;
  low_priority: boolean;
  description: string;
}

export interface SystemStorageInfo {
  data_dir: string;
  db_path: string;
  db_size_bytes: number;
  db_size_mb: number;
  pdfs_dir: string;
  pdfs_count: number;
  pdfs_size_bytes: number;
  pdfs_size_mb: number;
  backups_dir: string;
  backups_count: number;
  free_disk_gb: number;
  free_disk_mb: number;
}

export interface SystemStatusResponse {
  hardware: SystemHardwareInfo;
  performance_profile: PerformanceProfile;
  parse_workers: number;
  offline_mode: boolean;
  profiles: SystemProfileOption[];
  storage: SystemStorageInfo;
}

export interface ExtractedReport {
  group?: Partial<FinancialData>;
  company?: Partial<FinancialData>;
}

export type Rating =
  | 'Strong Buy'
  | 'Buy'
  | 'Hold'
  | 'Sell'
  | 'Strong Sell'
  | 'Insufficient data';

export type ConfidenceLevel = 'High' | 'Medium' | 'Low';
export type PillarKey = 'valuation' | 'quality' | 'growth' | 'momentum' | 'liquidity';
export type PillarRole = 'fundamental' | 'market' | 'risk_modifier';
export type MomentumLabel = 'Positive' | 'Neutral' | 'Negative';

export interface TechDimensionStatus {
  score: number | null;
  status: string;
}

export interface TechBreakdown {
  trend: TechDimensionStatus;
  momentum: TechDimensionStatus;
  volatility: TechDimensionStatus;
  volume: TechDimensionStatus;
  rsi_14: number | null;
  macd_hist: number | null;
  ema_50: number | null;
  ema_200: number | null;
  atr_pct: number | null;
  as_of_date: string | null;
}

export interface TechConfluence {
  tech_score: number | null;
  tech_signal: string | null;
  tech_tags: string[];
  tech_breakdown: TechBreakdown | null;
}

export interface PillarScore {
  key: PillarKey;
  label: string;
  role?: PillarRole;
  score: number | null;
  raw_score?: number | null;
  weight: number;
  effective_weight: number;
  usable_count?: number;
  total_count?: number;
  coverage?: number;
  coverage_weight?: number;
  anchor_present?: boolean;
  metrics: Record<string, number | string | null>;
}

export interface ScoreDriver {
  pillar: PillarKey;
  label: string;
  impact: number;
  detail: string;
}

export interface CalibrationRecord {
  active_basis: CalibrationBasis;
  cutoffs: {
    strong_buy: number;
    buy: number;
    hold: number;
    sell: number;
  };
  distribution: Record<Rating, number>;
  computed_at: string | null;
}

export interface ScoreRecord {
  symbol: string;
  composite: number | null;
  rating: Rating;
  rating_note?: string | null;
  base_composite?: number | null;
  base_rating?: string | null;
  base_mos_pct?: number | null;
  fair_value?: number | null;
  mos_pct?: number | null;
  fair_value_source?: string | null;
  confidence: ConfidenceLevel;
  pillars: Record<PillarKey, PillarScore>;
  drivers: {
    positive: ScoreDriver[];
    negative: ScoreDriver[];
    metrics: Record<string, number | null>;
    overrides: string[];
    data_as_of: string | null;
    benchmark_basis?: BenchmarkBasis;
    calibration_basis?: CalibrationBasis;
    pre_override_rating?: Rating;
    rating_eligible?: boolean;
    ineligibility_reason?: string | null;
    technical_only?: boolean;
    momentum_label?: MomentumLabel | null;
    liquidity_penalty?: number;
    safety_grade?: 'Safe' | 'Moderate' | 'Caution' | 'High Risk' | null;
    red_flags?: string[];
    green_flags?: string[];
    [key: string]: any;
    sector_model?:
      | 'bank'
      | 'finance_lfc'
      | 'insurance'
      | 'telecom_utilities'
      | 'real_estate_hotels'
      | 'plantations_fb'
      | 'capital_goods_general'
      | 'non_financial'
      | 'bank_finance'
      | null;
    sector_benchmark_note?: string | null;
  cross_check_warning?: string | null;
  stale_filing_warning?: string | null;
  extraction_method?: string | null;
  report_period_used?: string | null;
    completeness?: {
      non_null_pillars: number;
      total_pillars: number;
      usable_metrics: number;
      total_metrics: number;
      avg_coverage: number;
    };
  };
  flags: string[];
  report_period_used: string | null;
  macro_impact_score?: number | null;
  macro_stance?: string | null;
  macro_drivers?: string | null;
  rs_rating?: number | null;
  rs_vs_aspi_63d_pct?: number | null;
  rvol_20d?: number | null;
  accum_ratio_10d?: number | null;
  smart_money_signal?: string | null;
  market_stage?: string | null;
  pct_from_52w_high?: number | null;
  vcp_tightness?: number | null;
  action_status?: string | null;
  action_reason?: string | null;
  playbooks?: string[];
  entry_zone_low?: number | null;
  entry_zone_high?: number | null;
  stop_loss?: number | null;
  target_price?: number | null;
  net_rr_ratio?: number | null;
  net_upside_pct?: number | null;
  net_risk_pct?: number | null;
  computed_at: string;
}

export interface TraderRadarSummary {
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
  playbooks: string[];
  entry_zone_low: number | null;
  entry_zone_high: number | null;
  stop_loss: number | null;
  target_price: number | null;
  net_rr_ratio: number | null;
  net_upside_pct: number | null;
  net_risk_pct: number | null;
  net_rr_block_reason?: string | null;
  ref_stop_loss?: number | null;
  ref_target_price?: number | null;
  ref_net_rr_ratio?: number | null;
  is_actionable_setup?: boolean;
  setup_gate_reason?: string | null;
}

export interface MacroImpactSummary {
  macro_impact_score: number;
  macro_stance: string;
  macro_return_adj_pct?: number | null;
  macro_drivers: string;
  regime_label?: string | null;
  overall_macro_score?: number | null;
  as_of_date?: string | null;
  source?: string | null;
  sector?: string | null;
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
}

export interface ExplorerValuationInputs {
  risk_free_rate?: number | null;
  market_risk_premium?: number | null;
  tbill_rf_used?: number | null;
  cost_of_equity?: number | null;
  bank_justified_pb?: number | null;
  normalized_roe?: number | null;
  ey_spread_vs_tbill?: number | null;
  beta?: number | null;
  total_one_off_net_lkr?: number | null;
  base_mos_pct?: number | null;
  authoritative_fair_value?: number | null;
  authoritative_mos_pct?: number | null;
  authoritative_fv_source?: string | null;
  is_non_voting_discount?: boolean;
  voting_discount_factor?: number | null;
}

export interface ScoreExplanation {
  summary: string;
  pillar_notes: string[];
  risks: string[];
  generated_at: string;
}

export interface AnnouncementItem {
  id: string;
  symbol: string;
  published_at: string;
  title: string;
  category: string;
}

export interface ScreenerRow {
  symbol: string;
  name: string;
  sector: string;
  data_source?: 'db' | 'tv_estimate' | 'none' | string;
  price: number | null;
  price_date: string | null;
  composite: number | null;
  rating: Rating;
  rating_note?: string | null;
  rating_eligible: boolean;
  ineligibility_reason: string | null;
  technical_only: boolean;
  momentum_label: MomentumLabel | null;
  tech_score?: number | null;
  tech_signal?: string | null;
  tech_tags?: string[];
  tech_breakdown?: TechBreakdown | null;
  liquidity_penalty: number;
  confidence: ConfidenceLevel;
  pillars: Record<PillarKey, PillarScore> | null;
  pe: number | null;
  pb: number | null;
  parent_pb?: number | null;
  roe?: number | null;
  debt_equity?: number | null;
  dividend_yield: number | null;
  roic?: number | null;
  roce?: number | null;
  ev_ebit?: number | null;
  ev_ebitda?: number | null;
  fcf_yield?: number | null;
  altman_z2?: number | null;
  piotroski_f?: number | null;
  interest_coverage?: number | null;
  net_debt_ebitda?: number | null;
  cash_conversion?: number | null;
  sloan_accrual?: number | null;
  paper_profit_ratio?: number | null;
  safety_grade?: 'Safe' | 'Moderate' | 'Caution' | 'High Risk' | null;
  red_flags?: string[];
  green_flags?: string[];
  sector_model?:
    | 'bank'
    | 'finance_lfc'
    | 'insurance'
    | 'telecom_utilities'
    | 'real_estate_hotels'
    | 'plantations_fb'
    | 'capital_goods_general'
    | 'non_financial'
    | 'bank_finance'
    | null;
  sector_benchmark_note?: string | null;
  cross_check_warning?: string | null;
  stale_filing_warning?: string | null;
  extraction_method?: string | null;
  report_period_used?: string | null;
  tv_pe_ttm?: number | null;
  tv_pb_fq?: number | null;
  tv_roe?: number | null;
  tv_debt_to_equity?: number | null;
  tv_div_yield?: number | null;
  tv_val?: number | null;
  tv_qual?: number | null;
  tv_grw?: number | null;
  tv_score?: number | null;
  tv_rating?: Rating | null;
  conviction?: 'High' | 'Medium' | 'Low' | 'Caution';
  risk_flags?: string[];
  factor_breakdown?: {
    magic_value: number | null;
    capital_efficiency: number | null;
    solvency: number | null;
    trend: number | null;
  };
  fair_value?: number | null;
  fair_value_source?: 'DB' | 'TV Est.' | 'Mixed' | null;
  margin_of_safety_pct?: number | null;
  upside_pct?: number | null;
  valuation_status?: 'Undervalued' | 'Fairly Valued' | 'Overvalued' | 'N/A';
  valuation_models?: {
    graham: ValuationModelEstimate;
    ncavps: ValuationModelEstimate;
    lynch: ValuationModelEstimate;
    ddm: ValuationModelEstimate;
  };
  stop_loss_atr?: number | null;
  risk_per_share?: number | null;
  atr_14?: number | null;
  illiquid: boolean;
  flags: string[];
  computed_at: string | null;
  overall_risk_level?: 'clean' | 'watch' | 'high_risk' | null;
  red_flag_count?: number;
  has_material_one_off?: boolean;
  qual_summary_short?: string | null;
  used_core_earnings?: boolean;
  core_pe?: number | null;
  valuation_confidence?: string;
  valuation_guard_reason?: string | null;
  rating_cap_reason?: string | null;
  base_mos_pct?: number | null;
  valuation_method_label?: string | null;
  investor_conviction_score?: number | null;
  trader_setup_score?: number | null;
  qual_red_flags?: Array<any>;
  qual_catalysts?: Array<any>;
  qual_one_off_items?: Array<any>;
  qual_total_one_off_net_lkr?: number | null;
  qual_provider_model?: string | null;
  qual_scanned_at?: string | null;
  macro_impact_score?: number | null;
  macro_stance?: string | null;
  macro_return_adj_pct?: number | null;
  macro_drivers?: string | null;
  base_composite?: number | null;
  base_rating?: string | null;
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
  macro_regime_stale?: boolean;
  optimizer_eligible?: boolean;
  optimizer_exclusion_reason?: string | null;
  net_rr_block_reason?: string | null;
  ref_stop_loss?: number | null;
  ref_target_price?: number | null;
  ref_net_rr_ratio?: number | null;
  is_actionable_setup?: boolean;
  setup_gate_reason?: string | null;
  beneish_flag?: boolean;
  value_trap_flag?: boolean;
  quarterly_deterioration_flag?: boolean;
  ccr_5y_cum?: number | null;
  drivers_json?: Record<string, any> | null;
  avg_daily_turnover?: number | null;
  tech?: {
    ema_9?: number | null;
    ema_21?: number | null;
    ema_50?: number | null;
    ema_200?: number | null;
    rsi_14?: number | null;
    atr_14?: number | null;
    macd_hist?: number | null;
    bb_lower?: number | null;
    bb_upper?: number | null;
  } | null;
  rs_rating?: number | null;
  rs_vs_aspi_63d_pct?: number | null;
  rvol_20d?: number | null;
  accum_ratio_10d?: number | null;
  smart_money_signal?: string | null;
  market_stage?: string | null;
  pct_from_52w_high?: number | null;
  vcp_tightness?: number | null;
  action_status?: string | null;
  action_reason?: string | null;
  playbooks?: string[];
  entry_zone_low?: number | null;
  entry_zone_high?: number | null;
  stop_loss?: number | null;
  target_price?: number | null;
  net_rr_ratio?: number | null;
  net_upside_pct?: number | null;
  net_risk_pct?: number | null;
}

export interface QualitativeOneOffItem {
  category: string;
  description: string;
  amount_lkr: number | null;
  direction: 'gain' | 'loss';
  page: number | null;
  quote: string;
}

export interface QualitativeRedFlagItem {
  severity: 'high' | 'medium' | 'low';
  category: string;
  summary: string;
  page: number | null;
  quote: string;
}

export interface QualitativeCatalystItem {
  summary: string;
  page: number | null;
  quote: string;
}

export interface QualitativeScanResponse {
  ticker: string;
  scan: {
    id: number;
    report_id: string;
    ticker: string;
    scanned_at: string;
    provider_model: string | null;
    status: 'completed' | 'failed';
    error_message: string | null;
    one_off_items: QualitativeOneOffItem[];
    total_one_off_net_lkr: number | null;
    red_flags: QualitativeRedFlagItem[];
    catalysts: QualitativeCatalystItem[];
    overall_risk_level: 'clean' | 'watch' | 'high_risk';
    summary_short: string | null;
  } | null;
  normalized: {
    reported_net_profit: number | null;
    normalized_net_profit: number | null;
    one_off_impact_pct: number | null;
    has_material_one_off: boolean;
    reported_pe: number | null;
    normalized_pe: number | null;
  };
}

export interface ValuationModelEstimate {
  value: number | null;
  source: 'DB' | 'TV Est.' | null;
}

export interface FairValueSummary {
  fair_value: number | null;
  fair_value_source: 'DB' | 'TV Est.' | 'Mixed' | null;
  margin_of_safety_pct: number | null;
  upside_pct: number | null;
  valuation_status: 'Undervalued' | 'Fairly Valued' | 'Overvalued' | 'N/A';
  valuation_models: {
    graham: ValuationModelEstimate;
    ncavps: ValuationModelEstimate;
    lynch: ValuationModelEstimate;
    ddm: ValuationModelEstimate;
    justified_pb?: ValuationModelEstimate;
    sector_pe?: ValuationModelEstimate;
  };
  implied_eps?: number | null;
  implied_eps_source?: 'DB' | 'TV Est.' | null;
  implied_bvps?: number | null;
  implied_bvps_source?: 'DB' | 'TV Est.' | null;
  pe_ratio?: number | null;
  pb_ratio?: number | null;
  stop_loss_atr: number | null;
  risk_per_share: number | null;
  atr_14: number | null;
  used_core_earnings?: boolean;
  core_net_profit?: number | null;
  core_pe?: number | null;
  valuation_confidence?: string;
  valuation_guard_reason?: string | null;
  rating_cap_reason?: string | null;
  base_mos_pct?: number | null;
  valuation_method_label?: string | null;
  investor_conviction_score?: number | null;
  trader_setup_score?: number | null;
  qual_red_flags?: Array<any>;
  qual_catalysts?: Array<any>;
  qual_one_off_items?: Array<any>;
  qual_total_one_off_net_lkr?: number | null;
  qual_provider_model?: string | null;
  qual_scanned_at?: string | null;
  macro_impact_score?: number | null;
  macro_stance?: string | null;
  macro_return_adj_pct?: number | null;
  macro_drivers?: string | null;
  base_composite?: number | null;
  base_rating?: string | null;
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
  macro_regime_stale?: boolean;
  optimizer_eligible?: boolean;
  optimizer_exclusion_reason?: string | null;
  net_rr_block_reason?: string | null;
  ref_stop_loss?: number | null;
  ref_target_price?: number | null;
  ref_net_rr_ratio?: number | null;
  is_actionable_setup?: boolean;
  setup_gate_reason?: string | null;
  beneish_flag?: boolean;
  value_trap_flag?: boolean;
  quarterly_deterioration_flag?: boolean;
  ccr_5y_cum?: number | null;
  drivers_json?: Record<string, any> | null;
  avg_daily_turnover?: number | null;
  tech?: {
    ema_9?: number | null;
    ema_21?: number | null;
    ema_50?: number | null;
    ema_200?: number | null;
    rsi_14?: number | null;
    atr_14?: number | null;
    macd_hist?: number | null;
    bb_lower?: number | null;
    bb_upper?: number | null;
  } | null;
  rs_rating?: number | null;
  rs_vs_aspi_63d_pct?: number | null;
  rvol_20d?: number | null;
  accum_ratio_10d?: number | null;
  smart_money_signal?: string | null;
  market_stage?: string | null;
  pct_from_52w_high?: number | null;
  vcp_tightness?: number | null;
  action_status?: string | null;
  action_reason?: string | null;
  playbooks?: string[];
  entry_zone_low?: number | null;
  entry_zone_high?: number | null;
  stop_loss?: number | null;
  target_price?: number | null;
  net_rr_ratio?: number | null;
  net_upside_pct?: number | null;
  net_risk_pct?: number | null;
}

export interface TvSignalReference {
  tv_pe_ttm: number | null;
  tv_pb_fq: number | null;
  tv_roe: number | null;
  tv_roa: number | null;
  tv_eps_ttm: number | null;
  tv_debt_to_equity: number | null;
  tv_div_yield: number | null;
  tv_val: number | null;
  tv_qual: number | null;
  tv_grw: number | null;
  tv_score: number | null;
  tv_rating: Rating | null;
  conviction: 'High' | 'Medium' | 'Low' | 'Caution' | null;
  risk_flags: string[];
}

export interface AppSettings {
  risk_free_rate: number;
  market_risk_premium: number;
  transaction_cost_pct: number;
  min_pillar_metrics: number;
  shrinkage_full_coverage: number;
  pillar_weights: Record<PillarKey, number>;
  ingestion_delay_ms?: number;
  ingestion_daily_cap?: number;
  stale_filing_warn_days?: number;
  stale_filing_cap_days?: number;
  tv_divergence_threshold_pct?: number;
}

export interface ApiKeyModelState {
  model: string;
  is_active: boolean;
  supports_vision?: boolean;
  supports_text?: boolean;
  status: string;
  cooldown_until: string | null;
  cooldown_remaining_sec: number;
  rpd_exhausted_date?: string | null;
  requests_today: number;
  requests_total: number;
  prompt_tokens_today: number;
  output_tokens_today: number;
  tokens_today: number;
  total_tokens: number;
  model_daily_limit?: number | null;
  limit_source?: 'header' | 'observed_rpd' | 'manual' | 'default' | string;
  header_limit_requests?: number | null;
  header_remaining_requests?: number | null;
  header_limit_tokens?: number | null;
  header_remaining_tokens?: number | null;
  header_updated_at?: string | null;
  last_error?: string | null;
}

export interface ApiKeyPoolItem {
  id: number;
  provider: 'gemini' | 'groq' | 'openrouter' | 'cerebras' | 'mistral' | 'sambanova';
  label: string;
  masked_key: string;
  model: string;
  enabled: boolean;
  priority: number;
  daily_request_limit: number;
  effective_daily_limit?: number;
  limit_source?: 'header' | 'observed_rpd' | 'manual' | 'default' | string;
  ready_model_count?: number;
  total_model_count?: number;
  rpm_limit: number;
  requests_today: number;
  requests_total?: number;
  tokens_today: number;
  prompt_tokens_today?: number;
  output_tokens_today?: number;
  total_tokens?: number;
  remaining_requests_header: number | null;
  remaining_tokens_header: number | null;
  limit_requests_header: number | null;
  limit_tokens_header: number | null;
  cooldown_until: string | null;
  cooldown_remaining_sec?: number;
  last_status: string;
  last_error: string | null;
  last_used_at: string | null;
  last_tested_at?: string | null;
  last_latency_ms?: number | null;
  auto_rotated_from?: string | null;
  model_states?: ApiKeyModelState[];
}

export interface ApiPoolShiftEvent {
  ts: string;
  event_type: string;
  from_key: string;
  from_model: string;
  reason: string;
  to_key?: string | null;
  to_model?: string | null;
}

export interface ApiPoolSummary {
  total_keys: number;
  ready_keys: number;
  cooldown_keys: number;
  exhausted_keys: number;
  invalid_keys: number;
  disabled_keys: number;
  requests_today: number;
  requests_total: number;
  prompt_tokens_today: number;
  output_tokens_today: number;
  total_tokens_today: number;
  total_tokens: number;
  next_active: { id: number; label: string; provider: string; model: string } | null;
}

export interface ApiPoolStatusResponse {
  items: ApiKeyPoolItem[];
  summary: ApiPoolSummary;
  per_model_summary: Array<{
    model: string;
    ready_keys: number;
    cooldown_keys: number;
    exhausted_keys: number;
    requests_today: number;
    tokens_today: number;
    prompt_tokens_today: number;
    output_tokens_today: number;
  }>;
  recent_shifts: ApiPoolShiftEvent[];
}

export interface BulkVerifyKeysResponse {
  total_checked: number;
  ready_count: number;
  exhausted_count: number;
  error_count: number;
  results: Array<{
    id: number;
    label: string;
    provider: string;
    model: string;
    ok: boolean;
    last_status: string;
    last_error: string | null;
    daily_request_limit: number;
    key: ApiKeyPoolItem;
  }>;
  items?: ApiKeyPoolItem[];
}

export interface AiControlSettings {
  rotation_mode: 'exhaust_first' | 'round_robin';
  provider_order: string[];
  smart_vision_routing: boolean;
  multimodal_enabled: boolean;
  max_pages: number;
  page_mode?: 'auto' | 'manual';
  request_delay_sec: number;
  retry_failed_with_stronger_model: boolean;
  auto_recompute_after_batch: boolean;
  concurrency?: number;
}

export interface PipelineReconciliation {
  disk_pdfs: number;
  tracked_downloaded_files: number;
  unique_report_pdfs?: number;
  linked_reports: number;
  unlinked_pdfs: number;
  unlinked_missing_on_disk?: number;
  dual_class_sibling_rows: number;
  deduped_group_company_rows?: number;
  total_companies?: number;
  covered_companies?: number;
  missing_companies?: number;
  total_unique_reports?: number;
  complete_reports?: number;
  complete_pct?: number;
  partial_reports?: number;
  unverified_reports?: number;
  ai_recovered_reports?: number;
  actionable_queue?: number;
  active_download_jobs?: number;
  paused_download_jobs?: number;
  failed_download_items?: number;
  total_pdf_files_on_disk?: number;
  extracted_reports_count?: number;
  unlinked_pdfs_count?: number;
  verified_count?: number;
  partial_count?: number;
  failed_count?: number;
  files_extracted_pct?: number;
  verified_of_extracted_pct?: number;
  overall_clean_read_pct?: number;
  partial_pct_of_disk?: number;
  failed_pct_of_disk?: number;
  unlinked_pct_of_disk?: number;
}

export interface VerificationSummary {
  total_reports: number;
  goal_80_remaining: number;
  complete: {
    count: number;
    pct: number;
    methods: Record<string, number>;
    has_fcf_and_debt: number;
  };
  partial: {
    count: number;
    pct: number;
    missing_1_2_fields: number;
    math_or_unit_only: number;
    other_partial?: number;
  };
  unverified: {
    count: number;
    pct: number;
    statement_not_found: number;
    scanned: number;
    ai_gate_failed: number;
    other: number;
  };
  reconciliation?: PipelineReconciliation;
}

export interface VerificationReportItem {
  id: string;
  symbol: string;
  fiscal_year: number;
  period: string;
  level: string;
  pdf_path: string | null;
  extraction_status: string;
  bucket: 'complete' | 'partial' | 'unverified';
  core_fields_count: number;
  extraction_method: string;
  error_codes: string[];
  ai_gate_reason: string | null;
  last_attempted_at: string | null;
}

export interface IngestionJobItem {
  id: string;
  symbol: string;
  report_path: string;
  report_type: 'Annual' | 'Quarterly';
  file_text: string | null;
  fiscal_year_hint: number | null;
  period_hint: string | null;
  priority: number;
  status: 'pending' | 'running' | 'done' | 'failed';
  attempts: number;
  error: string | null;
  updated_at: string;
}

export interface CompanyCoverageRow {
  symbol: string;
  name: string;
  sector: string;
  is_sp_sl20: boolean;
  market_cap: number | null;
  annual_reports_saved: number;
  quarterly_reports_saved: number;
  ttm_available: boolean;
  units_confirmed_count: number;
  valid_reports_count: number;
  needs_review_count: number;
  rating_eligible: boolean;
  technical_only: boolean;
  rating: Rating;
  momentum_label: MomentumLabel | null;
}

export interface IngestionStatusResponse {
  worker: {
    state: 'idle' | 'running' | 'paused';
    paused_reason: string | null;
    current_symbol: string | null;
    current_report_type: string | null;
  };
  queue_counts: {
    pending: number;
    running: number;
    done: number;
    failed: number;
    total: number;
  };
  daily_usage: {
    date: string;
    requests_count: number;
    daily_cap: number;
    delay_ms: number;
  };
  summary: {
    total_companies: number;
    annual_reports_saved: number;
    quarterly_reports_saved: number;
    ttm_available_companies: number;
    units_confirmed_reports: number;
    rating_eligible_companies: number;
    technical_only_companies: number;
  };
  reconciliation?: PipelineReconciliation;
  coverage: CompanyCoverageRow[];
  failed_jobs: IngestionJobItem[];
}

export interface HoldingItem {
  id: string;
  symbol: string;
  name: string;
  sector: string;
  quantity: number;
  buy_price: number;
  buy_date: string;
  current_price: number;
  cost_basis: number;
  gross_cost?: number;
  market_value: number;
  pnl: number;
  pnl_pct: number;
  gross_pnl?: number;
  gross_pnl_pct?: number;
  net_cost?: number;
  net_exit_value?: number;
  est_round_trip_fees?: number;
  net_pnl?: number;
  net_pnl_pct?: number;
  breakeven_price?: number;
  last_seen_rating: string | null;
  current_rating: Rating;
  base_rating?: string | null;
  composite: number | null;
  composite_score?: number | null;
  rating_changed: boolean;
  fair_value?: number | null;
  mos_pct?: number | null;
  net_rr_ratio?: number | null;
  net_rr_block_reason?: string | null;
  ref_stop_loss?: number | null;
  ref_target_price?: number | null;
  ref_net_rr_ratio?: number | null;
  is_actionable_setup?: boolean;
  setup_gate_reason?: string | null;
  safety_tier?: string | null;
  market_stage?: string | null;
  target_price?: number | null;
  stop_loss?: number | null;
  pe_ratio?: number | null;
  dividend_yield_pct?: number | null;
  macro_impact_score?: number | null;
  macro_stance?: string | null;
  macro_drivers?: string | null;
  macro_downside_risk_pct?: number | null;
  macro_price_bear?: number | null;
  macro_price_base?: number | null;
  macro_price_bull?: number | null;
}

export interface WatchlistItem {
  symbol: string;
  name: string;
  sector: string;
  added_at: string;
  current_price: number | null;
  current_rating: Rating;
  base_rating?: string | null;
  composite: number | null;
  composite_score?: number | null;
  fair_value?: number | null;
  mos_pct?: number | null;
  net_rr_ratio?: number | null;
  net_rr_block_reason?: string | null;
  ref_stop_loss?: number | null;
  ref_target_price?: number | null;
  ref_net_rr_ratio?: number | null;
  is_actionable_setup?: boolean;
  setup_gate_reason?: string | null;
  safety_tier?: string | null;
  market_stage?: string | null;
  target_price?: number | null;
  stop_loss?: number | null;
  pe_ratio?: number | null;
  dividend_yield_pct?: number | null;
  macro_impact_score?: number | null;
  macro_stance?: string | null;
  macro_drivers?: string | null;
  macro_downside_risk_pct?: number | null;
  macro_price_bear?: number | null;
  macro_price_base?: number | null;
  macro_price_bull?: number | null;
}

export interface PortfolioTransactionItem {
  id: string;
  symbol: string;
  tx_type: 'BUY' | 'SELL' | 'DIVIDEND' | 'SPLIT';
  tx_date: string;
  quantity: number | null;
  price: number | null;
  fee_lkr: number;
  notes?: string;
  created_at?: string;
}

export interface PortfolioSummary {
  total_gross_cost_lkr: number;
  total_market_value_lkr: number;
  total_net_cost_lkr: number;
  total_net_exit_value_lkr: number;
  gross_unrealized_pnl_lkr: number;
  gross_unrealized_pnl_pct: number;
  net_unrealized_pnl_lkr: number;
  net_unrealized_pnl_pct: number;
  est_round_trip_fees_lkr: number;
  realized_pnl_lkr: number;
  total_dividends_lkr: number;
  total_fees_paid_lkr: number;
  total_net_return_lkr: number;
  weighted_composite_score: number | null;
  weighted_pe: number | null;
  weighted_div_yield_pct: number | null;
  weighted_mos_pct: number | null;
  weighted_macro_impact: number | null;
  fee_rate_per_side_pct: number;
}

export interface PortfolioAlert {
  holding_id: string;
  symbol: string;
  previous_rating: string | null;
  current_rating: Rating;
  source?: string;
}

export type BacktestExecutionMode = 'next_open' | 'next_close';

export interface BacktestTradeRecord {
  trade_no: number;
  entry_date: string;
  entry_price: number;
  exit_date: string | null;
  exit_price: number | null;
  shares: number;
  gross_return_pct: number | null;
  net_return_pct: number | null;
  fees_lkr: number;
  pnl_lkr: number | null;
  holding_days: number;
  status: 'closed' | 'open';
}

export interface BacktestResult {
  symbol: string;
  strategy: string;
  start_date: string;
  end_date: string;
  aligned_start_date: string;
  aligned_end_date: string;
  trading_days: number;
  aspi_forward_filled_days: number;
  initial_capital: number;
  final_strategy_equity: number;
  final_buy_hold_equity: number;
  final_aspi_equity: number | null;
  transaction_cost_pct: number;
  round_trip_cost_pct: number;
  execution_mode_requested: BacktestExecutionMode;
  execution_mode_used: string;
  open_fallback_count: number;
  total_return: number;
  cagr: number;
  max_drawdown: number;
  sharpe: number;
  win_rate: number | null;
  num_trades: number;
  closed_trades: number;
  winning_trades: number;
  open_position: boolean;
  total_fees_lkr: number;
  buy_hold_return: number;
  buy_hold_total_return_pct: number;
  buy_hold_cagr_pct: number;
  buy_hold_max_drawdown_pct: number;
  buy_hold_sharpe_ratio: number;
  aspi_return: number | null;
  aspi_total_return_pct: number | null;
  aspi_cagr_pct: number | null;
  aspi_max_drawdown_pct: number | null;
  aspi_sharpe_ratio: number | null;
  alpha_pct: number | null;
  cagr_alpha_pct: number | null;
  trade_log: BacktestTradeRecord[];
  equity_curve: Array<{
    date: string;
    strategy_equity: number;
    buy_hold_equity: number;
    aspi_equity: number | null;
    signal_event?: 'entry' | 'exit' | null;
  }>;
  note: string;
}

export type DownloaderWhoMode = 'companies' | 'sectors' | 'spsl20' | 'all';
export type DownloaderWhatMode = 'annual' | 'quarterly' | 'both';
export type DownloaderRangeMode = 'latest' | 'last_n_years' | 'fy_range' | 'date_range';
export type DownloadActionMode = 'download_only' | 'download_and_extract';

export interface DownloaderCompanyOption {
  symbol: string;
  name: string;
  sector: string;
  canonical_sector: string;
  is_sp_sl20: boolean;
  market_cap: number | null;
  fiscal_year_end_month: number | null;
}

export interface DownloaderSectorOption {
  name: string;
  company_count: number;
  raw_sectors: string[];
  symbols: string[];
}

export interface DownloaderLookupResponse {
  companies: DownloaderCompanyOption[];
  sectors: DownloaderSectorOption[];
  sp_sl20_count: number;
  total_companies: number;
}

export interface DownloadScopeConfig {
  who_mode: DownloaderWhoMode;
  symbols: string[];
  sectors: string[];
  what: DownloaderWhatMode;
  include_amended: boolean;
  range_mode: DownloaderRangeMode;
  last_n_years: number;
  fy_from: number | null;
  fy_to: number | null;
  date_from: string | null;
  date_to: string | null;
  action_mode: DownloadActionMode;
  throttle_ms: number;
}

export interface DownloadPreviewItem {
  key: string;
  symbol: string;
  company_name: string;
  canonical_sector: string;
  report_path: string;
  file_text: string;
  report_type: 'Annual' | 'Quarterly';
  is_amended: boolean;
  fiscal_year: number | null;
  fiscal_period: string | null;
  fiscal_period_label: string;
  period_end_date: string | null;
  filed_date: string | null;
  already_downloaded: boolean;
  existing_path: string | null;
  target_path: string;
  fye_month: number;
}

export interface DownloadScanState {
  scan_id: string | null;
  status: 'scanning' | 'completed' | 'failed';
  scanned: number;
  total: number;
  current_symbol: string | null;
  progress_label: string;
  companies_matched: number;
  items: DownloadPreviewItem[];
  summary: {
    total_files: number;
    new_files: number;
    already_downloaded_count: number;
    estimated_seconds: number;
    throttle_ms: number;
    free_disk_bytes: number;
    free_disk_mb: number;
    free_disk_gb: number;
    low_disk_warning: boolean;
  } | null;
  error: string | null;
}

export interface DownloadJobRecord {
  id: string;
  mode: DownloadActionMode;
  status: 'pending' | 'running' | 'paused' | 'cancelled' | 'completed' | 'completed_with_errors';
  throttle_ms: number;
  total_items: number;
  completed_items: number;
  skipped_items: number;
  failed_items: number;
  upstream_blocked_items?: number;
  retryable_failed_items?: number;
  preset_id: string | null;
  logs: string[];
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface DownloadItemRecord {
  id: string;
  job_id: string;
  symbol: string;
  company_name: string;
  report_path: string;
  file_text: string | null;
  report_type: 'Annual' | 'Quarterly';
  is_amended: number;
  fiscal_year: number | null;
  fiscal_period: string | null;
  period_end_date: string | null;
  filed_date: string | null;
  target_path: string | null;
  content_hash: string | null;
  file_size_bytes: number | null;
  deduped_from_path: string | null;
  status: 'pending' | 'downloading' | 'extracting' | 'done' | 'skipped' | 'failed' | 'cancelled';
  extraction_status: string | null;
  failure_category?: 'upstream_blocked' | 'retryable' | null;
  error: string | null;
  attempts: number;
  created_at: string;
  updated_at: string;
}

export interface DownloadCompanyProgress {
  symbol: string;
  company_name: string;
  total: number;
  done: number;
  skipped: number;
  failed: number;
  pending: number;
}

export interface DownloadJobDetail {
  job: DownloadJobRecord;
  items: DownloadItemRecord[];
  per_company: DownloadCompanyProgress[];
}

export interface DownloadPresetRecord {
  id: string;
  name: string;
  config: DownloadScopeConfig;
  created_at: string;
  updated_at: string;
}

export interface DownloadedFileRecord {
  id: string;
  symbol: string;
  report_path: string;
  report_type: 'Annual' | 'Quarterly';
  is_amended: number;
  fiscal_year: number | null;
  fiscal_period: string | null;
  period_end_date: string | null;
  filed_date: string | null;
  local_path: string;
  content_hash: string;
  file_size_bytes: number;
  original_filename?: string | null;
  source_url?: string | null;
  sha256?: string | null;
  created_at: string;
}

export interface LibraryFileEntry {
  id: string;
  symbol: string;
  filename: string;
  original_filename: string;
  report_type: 'Annual' | 'Quarterly';
  fiscal_year: number | null;
  fiscal_period: string | null;
  period_end_date: string | null;
  file_size_bytes: number;
  sha256: string;
  local_path: string;
  source_url: string;
  extraction_status: string | null;
}

export interface LibraryYearGroup {
  fiscal_year_label: string;
  files: LibraryFileEntry[];
}

export interface LibraryCompanyGroup {
  symbol: string;
  company_name: string;
  file_count: number;
  years: LibraryYearGroup[];
}

export interface LibraryTreeResponse {
  companies: LibraryCompanyGroup[];
  total_files: number;
  total_size_bytes: number;
}

export interface ReorganizePlanEntry {
  current_path: string;
  current_name: string;
  new_path: string | null;
  new_name: string;
  symbol: string | null;
  report_type: string | null;
  period_end_date: string | null;
  how_identified: string;
  action: string;
}

export interface ReorganizePlanResponse {
  entries: ReorganizePlanEntry[];
  summary: {
    total_scanned: number;
    to_move: number;
    to_deduplicate: number;
    conflicts: number;
    already_organized: number;
    unidentified: string[];
  };
}

export interface LearningCardStats {
  pending_groups: number;
  pending_blocking_groups: number;
  active_learned_aliases: number;
  learned_by_scope: {
    company: number;
    sector: number;
    global: number;
  };
  revoked_aliases: number;
  layout_memory_templates: number;
  layout_memory_reuses: number;
  auto_verified_reports: number;
  needs_review_reports: number;
}

export interface LabelHint {
  field_name: string;
  score: number;
  matched_alias: string;
}

export interface UnmappedLabelGroup {
  label: string;
  normalized_label: string;
  statement_type: string;
  section: string | null;
  occurrences: number;
  blocks_required_field: boolean;
  blocks_count: number;
  symbols: string[];
  report_ids: string[];
  pages: number[];
  nearby_context: string[];
  status: string;
  hints: LabelHint[];
  is_per_share_or_note: boolean;
  default_sector_profile: string;
  review_reason?: 'ambiguous_match' | 'low_confidence' | 'missing_core_field';
  company_name?: string;
  period_label?: string;
}

export interface CanonicalFieldOption {
  field_name: string;
  statement_type: string;
  is_per_share: boolean;
  sample_aliases: string[];
}

export interface LearnedAliasRecord {
  id: string;
  raw_label: string;
  normalized_label: string;
  section: string | null;
  statement_type: string;
  target_field: string;
  scope: 'company' | 'sector' | 'global';
  scope_value: string | null;
  status: 'active' | 'revoked';
  batch_id: string | null;
  created_at: string;
  revoked_at: string | null;
  revoke_reason: string | null;
}

export interface LayoutMemoryTemplate {
  id: string;
  symbol: string;
  statement_type: string;
  fingerprint_hash: string;
  labels: string[];
  mappings: Array<{
    field_name: string;
    normalized_label: string;
    section: string | null;
  }>;
  source_report_id: string;
  reuse_count: number;
  last_reused_at: string | null;
  created_at: string;
}

export interface PreviewReportResult {
  report_id: string;
  symbol: string;
  fiscal_year: number | null;
  period: string | null;
  status_before: string;
  status_after: string;
  failed_before: string[];
  failed_after: string[];
  column_used: string;
  matched_row_label: string | null;
  page_index: number | null;
  bbox: number[];
  page_image_data_url: string | null;
  raw_value: string | null;
  unit_multiplier: number;
  final_value: number | null;
  anchor_checks: Record<string, unknown>;
  other_changed_fields: Array<{
    field_name: string;
    before: number | null;
    after: number | null;
  }>;
  verdict: 'Safe' | 'Warning' | 'Unsafe';
  verdict_reason: string;
}

export interface LabelPreviewResponse {
  raw_label: string;
  target_field: string;
  scope?: string;
  scope_value?: string | null;
  verdict: 'Safe' | 'Warning' | 'Unsafe';
  verdict_reason: string;
  reports: PreviewReportResult[];
}

export interface BlockerPreviewRow {
  raw_label: string;
  statement_type: string;
  section: string | null;
  symbols: string[];
  report_ids: string[];
  suggested_field: string;
  hint_score: number;
  scope: 'company' | 'sector' | 'global';
  scope_value: string;
  verdict: 'Safe' | 'Warning' | 'Unsafe';
  verdict_reason: string;
  status_before: string;
  status_after: string;
}
