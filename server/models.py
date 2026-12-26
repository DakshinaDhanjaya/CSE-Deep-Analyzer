from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field

Rating = Literal['Strong Buy', 'Buy', 'Hold', 'Sell', 'Strong Sell', 'Insufficient data']
ConfidenceLevel = Literal['High', 'Medium', 'Low']
AnnouncementCategory = Literal[
    'dividend',
    'rights_issue',
    'profit_warning',
    'going_concern',
    'mergers_acquisition',
    'neutral',
]
PillarKey = Literal['valuation', 'quality', 'growth', 'momentum', 'liquidity']
PillarRole = Literal['fundamental', 'market', 'risk_modifier']
MomentumLabel = Literal['Positive', 'Neutral', 'Negative']
UnitsSource = Literal['extracted', 'auto', 'manual', 'legacy_unverified']
UnitMultiplier = Literal[1, 1000, 1000000]
BenchmarkBasis = Literal['sector', 'market', 'absolute']
CalibrationBasis = Literal['fixed', 'percentile']
BacktestStrategy = Literal['sma_crossover', 'rsi', 'macd', 'momentum_threshold']
BacktestExecutionMode = Literal['next_open', 'next_close']
IngestionJobStatus = Literal['pending', 'running', 'done', 'failed']


class StrictBase(BaseModel):
    model_config = ConfigDict(extra='ignore')


class PillarWeights(StrictBase):
    valuation: float = 30
    quality: float = 30
    growth: float = 15
    momentum: float = 15
    liquidity: float = 0


class AppSettings(StrictBase):
    risk_free_rate: float = 0.1
    market_risk_premium: float = 0.06
    transaction_cost_pct: float = 0.0112
    pillar_weights: PillarWeights = Field(default_factory=PillarWeights)
    min_pillar_metrics: int = 2
    shrinkage_full_coverage: float = 0.8
    ingestion_delay_ms: int = 2500
    ingestion_daily_cap: int = 200
    performance_profile: Literal['eco', 'balanced', 'max'] = 'balanced'
    offline_mode: bool = True
    stale_filing_warn_days: int = 110
    stale_filing_cap_days: int = 390
    tv_divergence_threshold_pct: float = 35.0
    optimizer_risk_profile: Literal['conservative', 'balanced', 'growth'] = 'balanced'
    optimizer_mode: Literal['new_portfolio', 'fresh_capital', 'full_rebalance'] = 'new_portfolio'
    optimizer_capital_lkr: float = 1000000.0
    optimizer_monthly_sip_lkr: float = 25000.0
    optimizer_horizon_years: float = 3.0
    optimizer_include_cse_fees: bool = True
    optimizer_fee_rate_pct: float = 1.12
    optimizer_dividend_wht_pct: float = 15.0
    optimizer_reinvest_dividends: bool = True
    optimizer_expected_inflation_pct: float = 5.5
    optimizer_enable_macro_overlay: bool = True


class CompanyRecord(StrictBase):
    symbol: str
    name: str
    sector: str = 'Unknown'
    isin: Optional[str] = None
    last_synced_at: Optional[str] = None
    stock_id: Optional[int] = None
    market_cap: Optional[float] = None
    quantity_issued: Optional[float] = None
    is_sp_sl20: int = 0
    fiscal_year_end_month: Optional[int] = None


class PriceBar(StrictBase):
    symbol: str
    date: str
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    close: float
    volume: Optional[float] = None
    turnover: Optional[float] = None


class ReportRecord(StrictBase):
    id: str = ''
    symbol: str
    fiscal_year: int
    period: str
    level: str
    revenue: Optional[float] = None
    net_profit: Optional[float] = None
    total_assets: Optional[float] = None
    total_liabilities: Optional[float] = None
    total_equity: Optional[float] = None
    eps: Optional[float] = None
    operating_cash_flow: Optional[float] = None
    cash_at_end: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None
    long_term_debt: Optional[float] = None
    interest_expense: Optional[float] = None
    ebit: Optional[float] = None
    retained_earnings: Optional[float] = None
    dividends_per_share: Optional[float] = None
    shares_outstanding: Optional[float] = None
    gross_profit: Optional[float] = None
    eps_diluted: Optional[float] = None
    profit_attributable_to_parent: Optional[float] = None
    results_from_operating_activities: Optional[float] = None
    profit_before_tax: Optional[float] = None
    investing_cash_flow: Optional[float] = None
    financing_cash_flow: Optional[float] = None
    capex: Optional[float] = None
    free_cash_flow: Optional[float] = None
    non_current_liabilities: Optional[float] = None
    net_interest_income: Optional[float] = None
    npl_ratio: Optional[float] = None
    capital_adequacy_ratio: Optional[float] = None
    cost_of_sales: Optional[float] = None
    income_tax_expense: Optional[float] = None
    finance_income: Optional[float] = None
    equity_attributable_to_parent: Optional[float] = None
    non_controlling_interest: Optional[float] = None
    stated_capital: Optional[float] = None
    short_term_debt: Optional[float] = None
    lease_liabilities: Optional[float] = None
    total_debt: Optional[float] = None
    depreciation_amortization: Optional[float] = None
    fair_value_gains: Optional[float] = None
    inventories: Optional[float] = None
    trade_receivables: Optional[float] = None
    dividends_paid: Optional[float] = None
    impairment_charges: Optional[float] = None
    status: str = 'valid'
    verified_at: Optional[str] = None
    created_at: str = ''
    units_multiplier: int = 1
    units_source: UnitsSource = 'legacy_unverified'
    unit_check_json: Optional[str] = None
    original_values_json: Optional[str] = None
    needs_unit_confirmation: int = 0
    extraction_status: Optional[str] = None
    extraction_checks_json: Optional[str] = None
    profile_used: Optional[str] = None
    pdf_path: Optional[str] = None
    period_end_date: Optional[str] = None
    months_covered: Optional[int] = None
    fiscal_year_end_month: Optional[int] = None
    cumulative_values_json: Optional[str] = None


class PillarScore(StrictBase):
    key: PillarKey
    label: str
    role: Optional[PillarRole] = None
    score: Optional[float] = None
    raw_score: Optional[float] = None
    weight: float
    effective_weight: float
    usable_count: Optional[int] = None
    total_count: Optional[int] = None
    coverage: Optional[float] = None
    coverage_weight: Optional[float] = None
    anchor_present: Optional[bool] = None
    metrics: Dict[str, Optional[Union[float, str]]] = Field(default_factory=dict)


class ScoreDriver(StrictBase):
    pillar: PillarKey
    label: str
    impact: float
    detail: str


class ScoreDriversMetrics(StrictBase):
    pe: Optional[float] = None
    pb: Optional[float] = None
    parent_pb: Optional[float] = None
    roe: Optional[float] = None
    roic: Optional[float] = None
    roce: Optional[float] = None
    net_margin: Optional[float] = None
    gross_margin: Optional[float] = None
    operating_margin: Optional[float] = None
    debt_equity: Optional[float] = None
    dividend_yield: Optional[float] = None
    dividend_coverage: Optional[float] = None
    graham_number: Optional[float] = None
    piotroski_f: Optional[float] = None
    altman_z2: Optional[float] = None
    ev_ebit: Optional[float] = None
    ev_ebitda: Optional[float] = None
    fcf_yield: Optional[float] = None
    fcf_margin: Optional[float] = None
    net_debt_ebitda: Optional[float] = None
    interest_coverage: Optional[float] = None
    cash_conversion: Optional[float] = None
    sloan_accrual: Optional[float] = None
    current_ratio: Optional[float] = None
    quick_ratio: Optional[float] = None
    paper_profit_ratio: Optional[float] = None
    enterprise_value: Optional[float] = None
    net_debt: Optional[float] = None
    cost_to_income: Optional[float] = None
    impairment_to_nii: Optional[float] = None
    rsi_14: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    avg_daily_turnover: Optional[float] = None


class CompletenessInfo(StrictBase):
    non_null_pillars: int
    total_pillars: int
    usable_metrics: int
    total_metrics: int
    avg_coverage: float


class ScoreDriversPayload(StrictBase):
    positive: List[ScoreDriver] = Field(default_factory=list)
    negative: List[ScoreDriver] = Field(default_factory=list)
    metrics: ScoreDriversMetrics = Field(default_factory=ScoreDriversMetrics)
    overrides: List[str] = Field(default_factory=list)
    data_as_of: Optional[str] = None
    benchmark_basis: Optional[BenchmarkBasis] = None
    calibration_basis: Optional[CalibrationBasis] = None
    pre_override_rating: Optional[Rating] = None
    rating_eligible: Optional[bool] = None
    ineligibility_reason: Optional[str] = None
    technical_only: Optional[bool] = None
    momentum_label: Optional[MomentumLabel] = None
    liquidity_penalty: Optional[float] = None
    completeness: Optional[CompletenessInfo] = None
    safety_grade: Optional[Literal['Safe', 'Moderate', 'Caution', 'High Risk']] = None
    red_flags: List[str] = Field(default_factory=list)
    green_flags: List[str] = Field(default_factory=list)
    sector_model: Optional[
        Literal[
            'bank',
            'finance_lfc',
            'insurance',
            'telecom_utilities',
            'real_estate_hotels',
            'plantations_fb',
            'capital_goods_general',
            'non_financial',
            'bank_finance',
        ]
    ] = None
    sector_benchmark_note: Optional[str] = None
    cross_check_warning: Optional[str] = None
    stale_filing_warning: Optional[str] = None
    extraction_method: Optional[str] = None
    # Additive Institutional Quant Diagnostics (nullable, backward-compatible)
    investor_conviction_score: Optional[float] = None
    trader_setup_score: Optional[float] = None
    tbill_rf_used: Optional[float] = None
    cost_of_equity: Optional[float] = None
    earnings_yield_spread_vs_tbill: Optional[float] = None
    bank_justified_pb: Optional[float] = None
    beneish_m5: Optional[float] = None
    beneish_flag: Optional[bool] = None
    value_trap_flag: Optional[bool] = None
    ivol_annualized: Optional[float] = None
    max_drawdown_252d: Optional[float] = None
    amihud_illiq_60d: Optional[float] = None
    zero_vol_ratio_60d: Optional[float] = None
    cmf_10d: Optional[float] = None
    risk_adjusted_rs: Optional[float] = None
    # Additive 5-10Y Longitudinal Engine Diagnostics (nullable, backward-compatible)
    timeline_tier: Optional[str] = None
    annual_years_count: Optional[int] = None
    revenue_cagr_5y: Optional[float] = None
    eps_cagr_5y: Optional[float] = None
    bvps_cagr_5y: Optional[float] = None
    real_revenue_cagr_5y: Optional[float] = None
    profitable_years_ratio: Optional[float] = None
    roe_5y_median: Optional[float] = None
    roic_5y_median: Optional[float] = None
    gross_profit_to_assets: Optional[float] = None
    roiic_5y: Optional[float] = None
    ccr_5y_cum: Optional[float] = None
    share_dilution_5y_pct: Optional[float] = None
    earnings_stability_score: Optional[float] = None
    crisis_survival_score: Optional[float] = None
    q_rev_yoy_pct: Optional[float] = None
    q_np_yoy_pct: Optional[float] = None
    q_yoy_growth_streak: Optional[int] = None
    quarterly_deterioration_flag: Optional[bool] = None
    dividend_years_paid_5y: Optional[str] = None
    dividend_aristocrat: Optional[bool] = None
    normalized_fv_blend_used: Optional[bool] = None


class ScoreRecord(StrictBase):
    symbol: str
    composite: Optional[float] = None
    rating: Rating
    confidence: ConfidenceLevel
    pillars: Dict[str, PillarScore]
    drivers: ScoreDriversPayload
    flags: List[str]
    report_period_used: Optional[str] = None
    computed_at: str
    macro_impact_score: Optional[float] = None
    macro_stance: Optional[str] = None
    macro_drivers: Optional[str] = None
    macro_regime_version: Optional[str] = None
    macro_coverage: Optional[float] = None
    macro_adjustment_pts: Optional[float] = None
    macro_return_shift_pct: Optional[float] = None
    macro_price_bear: Optional[float] = None
    macro_price_base: Optional[float] = None
    macro_price_bull: Optional[float] = None
    macro_upside_pct: Optional[float] = None
    macro_downside_pct: Optional[float] = None
    macro_downside_risk_pct: Optional[float] = None
    macro_risk_level: Optional[str] = None
    macro_risk_reward_ratio: Optional[float] = None
    base_composite: Optional[float] = None
    base_rating: Optional[str] = None
    base_mos_pct: Optional[float] = None
    data_source: Optional[str] = None
    fair_value: Optional[float] = None
    mos_pct: Optional[float] = None
    safety_tier: Optional[str] = None
    tech_signal: Optional[str] = None
    rating_note: Optional[str] = None
    rs_rating: Optional[int] = None
    rs_vs_aspi_63d_pct: Optional[float] = None
    rvol_20d: Optional[float] = None
    accum_ratio_10d: Optional[float] = None
    smart_money_signal: Optional[str] = None
    market_stage: Optional[str] = None
    pct_from_52w_high: Optional[float] = None
    vcp_tightness: Optional[float] = None
    action_status: Optional[str] = None
    action_reason: Optional[str] = None
    playbooks: List[str] = Field(default_factory=list)
    entry_zone_low: Optional[float] = None
    entry_zone_high: Optional[float] = None
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    net_rr_ratio: Optional[float] = None
    net_upside_pct: Optional[float] = None
    net_risk_pct: Optional[float] = None


class SectorBenchmarkRecord(StrictBase):
    sector: str
    median_pe: Optional[float] = None
    median_pb: Optional[float] = None
    median_roe: Optional[float] = None
    median_net_margin: Optional[float] = None
    median_debt_equity: Optional[float] = None
    sample_size: int
    computed_at: str


class CalibrationCutoffs(StrictBase):
    strong_buy: float
    buy: float
    hold: float
    sell: float


class CalibrationRecord(StrictBase):
    active_basis: CalibrationBasis
    cutoffs: CalibrationCutoffs
    distribution: Dict[str, int]
    computed_at: str


class AnnouncementRecord(StrictBase):
    id: str
    symbol: str
    published_at: str
    title: str
    category: AnnouncementCategory
    raw_json: str


class WatchlistRecord(StrictBase):
    symbol: str
    added_at: str


class HoldingRecord(StrictBase):
    id: str
    symbol: str
    quantity: float
    buy_price: float
    buy_date: str
    last_seen_rating: Optional[str] = None


class ScoreExplanation(StrictBase):
    summary: str
    pillar_notes: List[str]
    risks: List[str]
    generated_at: str


class BacktestParams(StrictBase):
    symbol: str = Field(min_length=1, max_length=24)
    strategy: BacktestStrategy
    short_window: Optional[int] = Field(default=None, ge=2, le=100)
    long_window: Optional[int] = Field(default=None, ge=5, le=300)
    rsi_low: Optional[float] = Field(default=None, ge=1, le=99)
    rsi_high: Optional[float] = Field(default=None, ge=1, le=99)
    macd_fast: Optional[int] = Field(default=None, ge=2, le=100)
    macd_slow: Optional[int] = Field(default=None, ge=3, le=200)
    macd_signal: Optional[int] = Field(default=None, ge=1, le=100)
    momentum_threshold: Optional[float] = Field(default=None, ge=10, le=95)
    transaction_cost_pct: Optional[float] = Field(default=None, ge=0, lt=0.25)
    initial_capital: Optional[float] = Field(default=None, gt=0)
    start_date: Optional[str] = Field(default=None, max_length=10)
    end_date: Optional[str] = Field(default=None, max_length=10)
    execution_mode: BacktestExecutionMode = 'next_open'


class BacktestPoint(StrictBase):
    date: str
    strategy_equity: float
    buy_hold_equity: float
    aspi_equity: Optional[float] = None
    signal_event: Optional[Literal['entry', 'exit']] = None


class BacktestTradeRecord(StrictBase):
    trade_no: int
    entry_date: str
    entry_price: float
    exit_date: Optional[str] = None
    exit_price: Optional[float] = None
    shares: float
    gross_return_pct: Optional[float] = None
    net_return_pct: Optional[float] = None
    fees_lkr: float
    pnl_lkr: Optional[float] = None
    holding_days: int
    status: Literal['closed', 'open']


class BacktestResult(StrictBase):
    symbol: str
    strategy: BacktestStrategy
    start_date: str
    end_date: str
    aligned_start_date: str = ''
    aligned_end_date: str = ''
    trading_days: int = 0
    aspi_forward_filled_days: int = 0
    initial_capital: float = 100000.0
    final_strategy_equity: float = 100000.0
    final_buy_hold_equity: float = 100000.0
    final_aspi_equity: Optional[float] = None
    transaction_cost_pct: float = 0.0112
    round_trip_cost_pct: float = 2.22
    execution_mode_requested: BacktestExecutionMode = 'next_open'
    execution_mode_used: str = 'next_open'
    open_fallback_count: int = 0
    total_return: float
    cagr: float
    max_drawdown: float
    sharpe: float
    win_rate: Optional[float] = None
    num_trades: int
    closed_trades: int = 0
    winning_trades: int = 0
    open_position: bool = False
    total_fees_lkr: float = 0.0
    buy_hold_return: float
    buy_hold_total_return_pct: float = 0.0
    buy_hold_cagr_pct: float = 0.0
    buy_hold_max_drawdown_pct: float = 0.0
    buy_hold_sharpe_ratio: float = 0.0
    aspi_return: Optional[float] = None
    aspi_total_return_pct: Optional[float] = None
    aspi_cagr_pct: Optional[float] = None
    aspi_max_drawdown_pct: Optional[float] = None
    aspi_sharpe_ratio: Optional[float] = None
    alpha_pct: Optional[float] = None
    cagr_alpha_pct: Optional[float] = None
    trade_log: List[BacktestTradeRecord] = Field(default_factory=list)
    equity_curve: List[BacktestPoint]
    note: str


class IngestionJobRecord(StrictBase):
    id: str
    symbol: str
    report_path: str
    report_type: Literal['Annual', 'Quarterly']
    file_text: Optional[str] = None
    fiscal_year_hint: Optional[int] = None
    period_hint: Optional[str] = None
    priority: float = 0
    status: IngestionJobStatus = 'pending'
    attempts: int = 0
    error: Optional[str] = None
    updated_at: str


class CompanyCoverageRow(StrictBase):
    symbol: str
    name: str
    sector: str
    is_sp_sl20: bool
    market_cap: Optional[float] = None
    annual_reports_saved: int
    quarterly_reports_saved: int
    ttm_available: bool
    units_confirmed_count: int
    valid_reports_count: int
    needs_review_count: int
    rating_eligible: bool
    technical_only: bool
    rating: Rating
    momentum_label: Optional[MomentumLabel] = None


class CandidateCheckResult(StrictBase):
    multiplier: UnitMultiplier
    passed: bool
    implied_shares: Optional[int] = None
    reference_shares: Optional[int] = None
    shares_diff_pct: Optional[float] = None
    pb: Optional[float] = None
    roa_pct: Optional[float] = None
    failure_reasons: List[str] = Field(default_factory=list)


class UnitDetectionResult(StrictBase):
    status: Literal['detected', 'ambiguous', 'legacy_unverified']
    multiplier: Optional[UnitMultiplier] = None
    confidence: Literal['high', 'low']
    source: UnitsSource
    reason: str
    candidates: List[CandidateCheckResult] = Field(default_factory=list)


class ScoringInput(StrictBase):
    company: CompanyRecord
    reports: List[ReportRecord]
    prices: List[PriceBar]
    aspiPrices: List[PriceBar] = Field(default_factory=list)
    benchmark: Optional[SectorBenchmarkRecord] = None
    marketBenchmark: Optional[SectorBenchmarkRecord] = None
    announcements: List[AnnouncementRecord] = Field(default_factory=list)
    settings: AppSettings = Field(default_factory=AppSettings)
    nowIso: Optional[str] = None
    tv_pe_ttm: Optional[float] = None
    tv_pb_fq: Optional[float] = None
    tv_div_yield: Optional[float] = None
    company_market_cap: Optional[float] = None
    quant_context: Optional[Dict[str, Any]] = None


class ReportUnitAuditRow(StrictBase):
    id: int
    report_id: str
    changed_at: str
    old_multiplier: Optional[int] = None
    new_multiplier: int
    source: str
    reason: Optional[str] = None


class SyncCompanyInput(StrictBase):
    symbol: str = Field(min_length=1)
    name: Optional[str] = None
    sector: Optional[str] = None
    isin: Optional[str] = None


class SyncCompaniesRequest(StrictBase):
    companies: List[SyncCompanyInput]


class ConfirmUnitsRequest(StrictBase):
    units_multiplier: UnitMultiplier


class CreateHoldingRequest(StrictBase):
    symbol: str = Field(min_length=1, max_length=24)
    quantity: float = Field(gt=0)
    buy_price: float = Field(gt=0)
    buy_date: str = Field(min_length=4, max_length=32)


class WatchlistRequest(StrictBase):
    symbol: str = Field(min_length=1, max_length=24)


class PillarWeightsUpdate(StrictBase):
    valuation: float = Field(ge=0, le=100)
    quality: float = Field(ge=0, le=100)
    growth: float = Field(ge=0, le=100)
    momentum: float = Field(ge=0, le=100)
    liquidity: Optional[float] = Field(default=0, ge=0, le=100)


class SettingsUpdateRequest(StrictBase):
    risk_free_rate: Optional[float] = Field(default=None, ge=0, le=1)
    market_risk_premium: Optional[float] = Field(default=None, ge=0, le=1)
    transaction_cost_pct: Optional[float] = Field(default=None, ge=0, le=0.1)
    min_pillar_metrics: Optional[int] = Field(default=None, ge=1, le=5)
    shrinkage_full_coverage: Optional[float] = Field(default=None, ge=0.2, le=1)
    ingestion_delay_ms: Optional[int] = Field(default=None, ge=200, le=60000)
    ingestion_daily_cap: Optional[int] = Field(default=None, ge=1, le=10000)
    pillar_weights: Optional[PillarWeightsUpdate] = None
    performance_profile: Optional[Literal['eco', 'balanced', 'max']] = None
    offline_mode: Optional[bool] = None
    stale_filing_warn_days: Optional[int] = Field(default=None, ge=30, le=730)
    stale_filing_cap_days: Optional[int] = Field(default=None, ge=60, le=1095)
    tv_divergence_threshold_pct: Optional[float] = Field(default=None, ge=5, le=200)
    optimizer_risk_profile: Optional[Literal['conservative', 'balanced', 'growth']] = None
    optimizer_mode: Optional[Literal['new_portfolio', 'fresh_capital', 'full_rebalance']] = None
    optimizer_capital_lkr: Optional[float] = Field(default=None, ge=1000)
    optimizer_monthly_sip_lkr: Optional[float] = Field(default=None, ge=0)
    optimizer_horizon_years: Optional[float] = Field(default=None, ge=0.5, le=15.0)
    optimizer_include_cse_fees: Optional[bool] = None
    optimizer_fee_rate_pct: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    optimizer_dividend_wht_pct: Optional[float] = Field(default=None, ge=0.0, le=50.0)
    optimizer_reinvest_dividends: Optional[bool] = None
    optimizer_expected_inflation_pct: Optional[float] = Field(default=None, ge=0.0, le=40.0)
    optimizer_enable_macro_overlay: Optional[bool] = None


class StartIngestionRequest(StrictBase):
    limitCompanies: Optional[int] = Field(default=None, ge=1, le=500)


class SymbolRequest(StrictBase):
    symbol: str = ''


class AnyDict(StrictBase):
    model_config = ConfigDict(extra='allow')
    data: Optional[Dict[str, Any]] = None


DownloaderWhoMode = Literal['companies', 'sectors', 'spsl20', 'all']
DownloaderWhatMode = Literal['annual', 'quarterly', 'both']
DownloaderRangeMode = Literal['latest', 'last_n_years', 'fy_range', 'date_range']
DownloadActionMode = Literal['download_only', 'download_and_extract']
DownloadJobStatus = Literal['pending', 'running', 'paused', 'cancelled', 'completed', 'completed_with_errors']
DownloadItemStatus = Literal['pending', 'downloading', 'extracting', 'done', 'skipped', 'failed', 'cancelled']


class DownloadScopeConfig(StrictBase):
    who_mode: DownloaderWhoMode = 'companies'
    symbols: List[str] = Field(default_factory=list)
    sectors: List[str] = Field(default_factory=list)
    what: DownloaderWhatMode = 'both'
    include_amended: bool = True
    range_mode: DownloaderRangeMode = 'latest'
    last_n_years: int = Field(default=3, ge=1, le=20)
    fy_from: Optional[int] = Field(default=None, ge=1990, le=2099)
    fy_to: Optional[int] = Field(default=None, ge=1990, le=2099)
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    action_mode: DownloadActionMode = 'download_only'
    throttle_ms: int = Field(default=1500, ge=1500, le=60000)


class DownloadPreviewItem(StrictBase):
    key: str
    symbol: str
    company_name: str
    canonical_sector: str
    report_path: str
    file_text: str
    report_type: Literal['Annual', 'Quarterly']
    is_amended: bool = False
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    fiscal_period_label: str
    period_end_date: Optional[str] = None
    filed_date: Optional[str] = None
    already_downloaded: bool = False
    existing_path: Optional[str] = None
    target_path: str
    fye_month: int = 12


class DownloadJobCreateRequest(StrictBase):
    mode: DownloadActionMode = 'download_only'
    throttle_ms: int = Field(default=1500, ge=1500, le=60000)
    preset_id: Optional[str] = None
    items: List[DownloadPreviewItem]


class DownloadItemRecord(StrictBase):
    id: str
    job_id: str
    symbol: str
    company_name: str = ''
    report_path: str
    file_text: Optional[str] = None
    report_type: Literal['Annual', 'Quarterly']
    is_amended: int = 0
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    period_end_date: Optional[str] = None
    filed_date: Optional[str] = None
    target_path: Optional[str] = None
    content_hash: Optional[str] = None
    file_size_bytes: Optional[int] = None
    deduped_from_path: Optional[str] = None
    status: DownloadItemStatus = 'pending'
    extraction_status: Optional[str] = None
    error: Optional[str] = None
    attempts: int = 0
    created_at: str
    updated_at: str


class DownloadJobRecord(StrictBase):
    id: str
    mode: DownloadActionMode
    status: DownloadJobStatus
    throttle_ms: int = 1500
    total_items: int = 0
    completed_items: int = 0
    skipped_items: int = 0
    failed_items: int = 0
    preset_id: Optional[str] = None
    logs: List[str] = Field(default_factory=list)
    created_at: str
    updated_at: str
    finished_at: Optional[str] = None


class DownloadedFileRecord(StrictBase):
    id: str
    symbol: str
    report_path: str
    report_type: Literal['Annual', 'Quarterly']
    is_amended: int = 0
    fiscal_year: Optional[int] = None
    fiscal_period: Optional[str] = None
    period_end_date: Optional[str] = None
    filed_date: Optional[str] = None
    local_path: str
    content_hash: str
    file_size_bytes: int
    original_filename: Optional[str] = None
    source_url: Optional[str] = None
    sha256: Optional[str] = None
    created_at: str


class DownloadPresetCreateRequest(StrictBase):
    name: str = Field(min_length=1, max_length=120)
    config: DownloadScopeConfig


class DownloadPresetRecord(StrictBase):
    id: str
    name: str
    config: DownloadScopeConfig
    created_at: str
    updated_at: str


class ExportCopyRequest(StrictBase):
    target_dir: str = Field(min_length=1, max_length=500)
    job_id: Optional[str] = None
    item_ids: List[str] = Field(default_factory=list)


class OpenFolderRequest(StrictBase):
    path: Optional[str] = None
    symbol: Optional[str] = None


class ClearLegacyQueueRequest(StrictBase):
    confirm: bool = False
