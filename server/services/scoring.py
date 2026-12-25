import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Union
from ..models import (
    BenchmarkBasis,
    CompletenessInfo,
    ConfidenceLevel,
    MomentumLabel,
    PillarKey,
    PillarRole,
    PillarScore,
    Rating,
    ReportRecord,
    ScoreDriver,
    ScoreDriversMetrics,
    ScoreDriversPayload,
    ScoreRecord,
    ScoringInput,
    SectorBenchmarkRecord,
)
from .calibration import apply_overrides_to_rating, score_to_fixed_rating
from .math_utils import (
    PiotroskiInput,
    altman_z_double_prime,
    annualized_volatility,
    cagr,
    clamp,
    compute_paper_profit_ratio,
    compute_roce,
    compute_roic,
    compute_sloan_accrual,
    graham_number,
    js_round,
    linear_score,
    macd,
    max_drawdown,
    mean,
    median,
    piotroski_f_score,
    rsi,
    sma,
    to_fixed,
)
from .validators import (
    check_stale_data,
    derive_report_liabilities,
    derive_report_shares,
    is_financial_sector,
    is_valid_valuation_ratio,
    select_scoring_reports,
)

CONFIDENCE_CONFIG = {
    'high': {'minPillars': 4, 'minAvgCoverage': 0.65, 'minVerifiedReports': 2, 'minPriceBars': 200},
    'medium': {'minPillars': 3, 'minAvgCoverage': 0.45, 'minVerifiedReports': 1, 'minPriceBars': 50},
}

COMPOSITE_PILLARS: Tuple[PillarKey, ...] = ('valuation', 'quality', 'growth', 'momentum')


@dataclass
class _SubMetricResult:
    key: str
    label: str
    pillar: PillarKey
    score: float
    detail: str


def _classify_sector_model(sector: str) -> str:
    s = (sector or '').lower()
    if 'insurance' in s:
        return 'insurance'
    if 'bank' in s:
        return 'bank'
    if is_financial_sector(sector):
        return 'finance_lfc'
    if any(k in s for k in ('telecom', 'utilities', 'energy', 'power')):
        return 'telecom_utilities'
    if any(k in s for k in ('real estate', 'consumer services', 'hotel')):
        return 'real_estate_hotels'
    if any(k in s for k in ('food', 'beverage', 'tobacco', 'plantation')):
        return 'plantations_fb'
    return 'capital_goods_general'


def _is_financial_model(sector_model: str) -> bool:
    return sector_model in ('bank', 'finance_lfc', 'insurance', 'bank_finance')


def _applicable_keys(key: PillarKey, sector_model: str) -> List[str]:
    if key == 'valuation':
        if not _is_financial_model(sector_model):
            return ['pe', 'pe_vs_history', 'pb', 'graham_mos', 'ey_spread', 'ev_ebit', 'fcf_yield', 'dividend_yield']
        return ['pe', 'pe_vs_history', 'pb', 'graham_mos', 'ey_spread', 'dividend_yield']
    if key == 'quality':
        if sector_model in ('bank', 'finance_lfc', 'bank_finance'):
            return ['roe', 'roa', 'equity_assets', 'cost_to_income', 'impairment_to_nii']
        if sector_model == 'insurance':
            return ['roe', 'net_margin', 'accrual_quality', 'roa', 'equity_assets']
        return ['roe', 'roic', 'roce', 'net_margin', 'gross_margin', 'accrual_quality', 'sloan_accrual', 'debt_equity', 'interest_coverage', 'current_ratio', 'piotroski_f', 'altman_z2']
    if key == 'growth':
        return ['revenue_yoy', 'eps_yoy', 'revenue_cagr_3y', 'eps_cagr_3y', 'quarterly_trend', 'sustainable_growth']
    if key == 'momentum':
        return [
            'price_vs_sma50',
            'price_vs_sma200',
            'rsi_14',
            'macd_hist',
            'range_52w',
            'volume_trend',
            'rel_strength_aspi',
        ]
    return ['avg_turnover', 'days_traded', 'volatility', 'max_drawdown']


PILLAR_ANCHORS: Dict[PillarKey, List[str]] = {
    'valuation': ['pe', 'pb', 'graham_mos', 'ev_ebit', 'fcf_yield'],
    'quality': ['roe', 'roic', 'roce', 'net_margin', 'piotroski_f', 'roa'],
    'growth': ['revenue_yoy', 'eps_yoy', 'revenue_cagr_3y', 'eps_cagr_3y', 'quarterly_trend', 'sustainable_growth'],
    'momentum': ['price_vs_sma50', 'price_vs_sma200', 'rsi_14'],
    'liquidity': ['avg_turnover'],
}


def _derive_parent_equity(r: ReportRecord) -> Optional[float]:
    if r.equity_attributable_to_parent is not None:
        return r.equity_attributable_to_parent
    if r.total_equity is not None and r.non_controlling_interest is not None:
        return r.total_equity - r.non_controlling_interest
    return r.total_equity


def _derive_parent_profit(r: ReportRecord) -> Optional[float]:
    if r.profit_attributable_to_parent is not None:
        return r.profit_attributable_to_parent
    return r.net_profit


def _derive_total_debt(r: ReportRecord) -> Optional[float]:
    if r.total_debt is not None:
        return r.total_debt
    parts = [v for v in (r.short_term_debt, r.long_term_debt, r.lease_liabilities) if v is not None]
    if parts:
        return sum(parts)
    # Do NOT fall back to total_liabilities — payables/deposits are not interest-bearing debt.
    return None


def _derive_bvps(r: ReportRecord) -> Optional[float]:
    shares = derive_report_shares(r)
    parent_eq = _derive_parent_equity(r)
    if parent_eq is not None and shares is not None and shares > 0:
        return parent_eq / shares
    return None


def _derive_ebit(r: ReportRecord) -> Optional[float]:
    if r.ebit is not None:
        return r.ebit
    if r.results_from_operating_activities is not None:
        return r.results_from_operating_activities
    if r.profit_before_tax is not None and r.interest_expense is not None:
        return r.profit_before_tax + abs(r.interest_expense)
    if r.profit_before_tax is not None:
        return r.profit_before_tax
    return None


def _resolve_benchmark_basis(
    sector_bench: Optional[SectorBenchmarkRecord],
    market_bench: Optional[SectorBenchmarkRecord],
) -> Tuple[BenchmarkBasis, Optional[SectorBenchmarkRecord]]:
    if sector_bench is not None and sector_bench.sample_size >= 5:
        return 'sector', sector_bench
    if market_bench is not None and market_bench.sample_size >= 5:
        return 'market', market_bench
    return 'absolute', None


def _lower_confidence(level: ConfidenceLevel) -> ConfidenceLevel:
    return 'Medium' if level == 'High' else 'Low'


def compute_stock_score(inp: ScoringInput) -> ScoreRecord:
    now_iso = inp.nowIso or datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    sector_model = _classify_sector_model(inp.company.sector)
    financial_sector = _is_financial_model(sector_model)
    bundle = select_scoring_reports(inp.reports)
    latest = bundle.latest_annual_or_ttm
    annual = bundle.annual_history
    quarterly = bundle.quarterly_history

    sorted_prices = sorted(inp.prices, key=lambda p: p.date)
    closes = [p.close for p in sorted_prices if math.isfinite(p.close) and p.close > 0]
    latest_price = closes[-1] if closes else None
    latest_price_date = sorted_prices[-1].date if sorted_prices else None

    benchmark_basis, benchmark_ref = _resolve_benchmark_basis(inp.benchmark, inp.marketBenchmark)

    sub_metrics: List[_SubMetricResult] = []
    flags: List[str] = []

    if bundle.has_unconfirmed_units:
        flags.append('Unit Unconfirmed')
    if bundle.has_unusable_reports:
        flags.append('Unusable Report Excluded')

    stale_status = check_stale_data(sorted_prices, latest, now_iso)
    if stale_status.stale_price:
        flags.append('Stale Price')
    if stale_status.stale_report:
        flags.append('Stale Report')

    for ann in inp.announcements:
        if ann.category == 'going_concern' and 'Going Concern / Audit Flag' not in flags:
            flags.append('Going Concern / Audit Flag')
        elif ann.category == 'profit_warning' and 'Profit Warning' not in flags:
            flags.append('Profit Warning')
        elif ann.category == 'rights_issue' and 'Rights Issue' not in flags:
            flags.append('Rights Issue')
        elif ann.category == 'dividend' and 'Dividend Announcement' not in flags:
            flags.append('Dividend Announcement')
        elif ann.category == 'mergers_acquisition' and 'M&A Activity' not in flags:
            flags.append('M&A Activity')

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
    graham: Optional[float] = None
    piotroski: Optional[int] = None
    altman: Optional[float] = None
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
    roa: Optional[float] = None
    eq_assets: Optional[float] = None

    shares = derive_report_shares(latest) if latest is not None else None
    market_cap = (
        inp.company_market_cap
        if inp.company_market_cap is not None and inp.company_market_cap > 0
        else (
            inp.company.market_cap
            if inp.company.market_cap is not None and inp.company.market_cap > 0
            else (latest_price * shares if latest_price is not None and latest_price > 0 and shares is not None and shares > 0 else None)
        )
    )
    total_debt_val = _derive_total_debt(latest) if latest is not None else None
    net_debt = (
        total_debt_val - (latest.cash_at_end or 0.0)
        if latest is not None and total_debt_val is not None
        else None
    )
    enterprise_value = (
        market_cap + total_debt_val + (latest.non_controlling_interest or 0.0) - (latest.cash_at_end or 0.0)
        if latest is not None and market_cap is not None and total_debt_val is not None
        else None
    )
    ebit_val = _derive_ebit(latest) if latest is not None else None
    ebitda_val = (
        ebit_val + latest.depreciation_amortization
        if latest is not None and ebit_val is not None and latest.depreciation_amortization is not None
        else None
    )
    fcf_val = (
        latest.free_cash_flow
        if latest is not None and latest.free_cash_flow is not None
        else (
            latest.operating_cash_flow - abs(latest.capex)
            if latest is not None and latest.operating_cash_flow is not None and latest.capex is not None
            else None
        )
    )

    roic_val = (
        compute_roic(
            ebit_val,
            latest.income_tax_expense,
            latest.profit_before_tax,
            total_debt_val,
            latest.total_equity,
            latest.cash_at_end,
        )
        if latest is not None and not financial_sector
        else None
    )

    valuation_metrics: Dict[str, Optional[Union[float, str]]] = {}
    if latest is not None and latest_price is not None and latest_price > 0:
        eps = latest.eps
        bvps = _derive_bvps(latest)

        if eps is not None and eps > 0:
            raw_pe = latest_price / eps
            if is_valid_valuation_ratio('pe', raw_pe):
                pe = raw_pe
                valuation_metrics['pe'] = to_fixed(pe, 2)
                bench_pe = (
                    benchmark_ref.median_pe
                    if benchmark_ref is not None and benchmark_basis in ('sector', 'market')
                    else None
                )
                if bench_pe and bench_pe > 0:
                    rel = pe / bench_pe
                    sub_metrics.append(
                        _SubMetricResult(
                            key='pe',
                            label='P/E vs Sector Median' if benchmark_basis == 'sector' else 'P/E vs Market Median',
                            pillar='valuation',
                            score=linear_score(rel, 1.8, 0.55),
                            detail=f'P/E {pe:.1f}x vs {benchmark_basis} median {bench_pe:.1f}x',
                        )
                    )
                else:
                    pe_bad = 30.0 if (roic_val is not None and roic_val > 0.25) else 22.0
                    pe_good = 7.0 if (roic_val is not None and roic_val > 0.25) else 5.0
                    sub_metrics.append(
                        _SubMetricResult(
                            key='pe',
                            label='Price-to-Earnings Ratio',
                            pillar='valuation',
                            score=linear_score(pe, pe_bad, pe_good),
                            detail=f'P/E {pe:.1f}x (CSE band)',
                        )
                    )

                historical_pes: List[float] = []
                for r in annual:
                    if r.eps is not None and r.eps > 0:
                        yr_prefix = str(r.fiscal_year)
                        year_prices = [p for p in sorted_prices if p.date.startswith(yr_prefix)]
                        ref_price = year_prices[-1].close if year_prices else latest_price
                        hist_pe = ref_price / r.eps
                        if is_valid_valuation_ratio('pe', hist_pe):
                            historical_pes.append(hist_pe)
                hist_med_pe = median(historical_pes)
                if hist_med_pe is not None and len(historical_pes) >= 2 and hist_med_pe > 0:
                    rel_hist = pe / hist_med_pe
                    sub_metrics.append(
                        _SubMetricResult(
                            key='pe_vs_history',
                            label='P/E vs Own History',
                            pillar='valuation',
                            score=linear_score(rel_hist, 1.6, 0.65),
                            detail=f'P/E {pe:.1f}x vs historical {hist_med_pe:.1f}x',
                        )
                    )

                ey_spread = 1.0 / pe - inp.settings.risk_free_rate
                valuation_metrics['earnings_yield_spread'] = to_fixed(ey_spread * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='ey_spread',
                        label='Earnings Yield vs Risk-Free',
                        pillar='valuation',
                        score=linear_score(ey_spread, -0.06, 0.08),
                        detail=f'EY spread {ey_spread * 100:.1f}% over {inp.settings.risk_free_rate * 100:.1f}% T-bill',
                    )
                )
            else:
                if 'Outlier Valuation Ratio' not in flags:
                    flags.append('Outlier Valuation Ratio')

        if bvps is not None and bvps > 0:
            raw_pb = latest_price / bvps
            if is_valid_valuation_ratio('pb', raw_pb):
                pb = raw_pb
                parent_pb = raw_pb
                valuation_metrics['pb'] = to_fixed(pb, 2)
                bench_pb = (
                    benchmark_ref.median_pb
                    if benchmark_ref is not None and benchmark_basis in ('sector', 'market')
                    else None
                )
                if bench_pb and bench_pb > 0:
                    rel_pb = pb / bench_pb
                    sub_metrics.append(
                        _SubMetricResult(
                            key='pb',
                            label='P/B vs Sector Median' if benchmark_basis == 'sector' else 'P/B vs Market Median',
                            pillar='valuation',
                            score=linear_score(rel_pb, 2.0, 0.5),
                            detail=f'P/B {pb:.2f}x vs {benchmark_basis} median {bench_pb:.2f}x',
                        )
                    )
                else:
                    sub_metrics.append(
                        _SubMetricResult(
                            key='pb',
                            label='Price-to-Book Ratio',
                            pillar='valuation',
                            score=linear_score(pb, 2.5, 0.6),
                            detail=f'P/B {pb:.2f}x (absolute band)',
                        )
                    )
            else:
                if 'Outlier Valuation Ratio' not in flags:
                    flags.append('Outlier Valuation Ratio')

        if eps is not None and eps > 0 and bvps is not None and bvps > 0:
            graham = graham_number(eps, bvps)
            if graham is not None and graham > 0:
                mos = (graham - latest_price) / graham
                valuation_metrics['graham_number'] = to_fixed(graham, 2)
                valuation_metrics['graham_mos_pct'] = to_fixed(mos * 100.0, 1)
                sub_metrics.append(
                    _SubMetricResult(
                        key='graham_mos',
                        label='Graham Margin of Safety',
                        pillar='valuation',
                        score=linear_score(mos, -0.4, 0.35),
                        detail=f'Graham Rs.{graham:.2f} vs price Rs.{latest_price:.2f}',
                    )
                )

        if latest.dividends_per_share is not None and latest.dividends_per_share >= 0:
            dividend_yield = latest.dividends_per_share / latest_price
        elif latest.dividends_paid is not None and abs(latest.dividends_paid) > 0 and market_cap is not None and market_cap > 0:
            raw_dy = abs(latest.dividends_paid) / market_cap
            if 0.0 <= raw_dy <= 0.25:
                dividend_yield = raw_dy
        elif inp.tv_div_yield is not None and math.isfinite(inp.tv_div_yield) and inp.tv_div_yield >= 0:
            raw_dy = inp.tv_div_yield / 100.0
            if 0.0 <= raw_dy <= 0.25:
                dividend_yield = raw_dy
        if dividend_yield is not None:
            valuation_metrics['dividend_yield'] = to_fixed(dividend_yield * 100.0, 2)
            sub_metrics.append(
                _SubMetricResult(
                    key='dividend_yield',
                    label='Dividend Yield',
                    pillar='valuation',
                    score=linear_score(dividend_yield, 0, 0.08, 25, 95),
                    detail=f'Dividend yield {dividend_yield * 100:.2f}%',
                )
            )

        if not financial_sector:
            if enterprise_value is not None and enterprise_value > 0 and ebit_val is not None and ebit_val > 0:
                ev_ebit = enterprise_value / ebit_val
                if 0 < ev_ebit <= 150:
                    valuation_metrics['ev_ebit'] = to_fixed(ev_ebit, 2)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='ev_ebit',
                            label='EV / EBIT',
                            pillar='valuation',
                            score=linear_score(ev_ebit, 20.0, 5.0),
                            detail=f'EV/EBIT {ev_ebit:.1f}x',
                        )
                    )
            if enterprise_value is not None and enterprise_value > 0 and ebitda_val is not None and ebitda_val > 0:
                raw_ev_ebitda = enterprise_value / ebitda_val
                if 0 < raw_ev_ebitda <= 150:
                    ev_ebitda = raw_ev_ebitda
                    valuation_metrics['ev_ebitda'] = to_fixed(ev_ebitda, 2)
            if fcf_val is not None and market_cap is not None and market_cap > 0:
                raw_fcf_yield = fcf_val / market_cap
                if -0.5 <= raw_fcf_yield <= 0.6:
                    fcf_yield = raw_fcf_yield
                    valuation_metrics['fcf_yield'] = to_fixed(fcf_yield * 100.0, 2)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='fcf_yield',
                            label='Free Cash Flow Yield',
                            pillar='valuation',
                            score=linear_score(fcf_yield, -0.02, 0.12),
                            detail=f'FCF yield {fcf_yield * 100:.1f}%',
                        )
                    )

        if fcf_val is not None and latest.dividends_paid is not None and abs(latest.dividends_paid) > 0:
            dividend_coverage = fcf_val / abs(latest.dividends_paid)
            valuation_metrics['dividend_coverage'] = to_fixed(dividend_coverage, 2)

        # Unified pre-scoring quant_context (only when explicitly supplied; preserves parity tests when None)
        q_ctx = inp.quant_context or {}
        if q_ctx:
            tbill_rf = q_ctx.get('tbill_rf')
            if pe is not None and pe > 0 and tbill_rf is not None:
                ey_spread = (1.0 / pe) - float(tbill_rf)
                sub_metrics.append(
                    _SubMetricResult(
                        key='ey_spread_tbill',
                        label='Earnings Yield Spread vs T-Bill',
                        pillar='valuation',
                        score=linear_score(ey_spread, -0.06, 0.12),
                        detail=f'EY spread {ey_spread * 100:.1f}% vs {float(tbill_rf) * 100:.1f}% T-Bill',
                    )
                )

    quality_metrics: Dict[str, Optional[Union[float, str]]] = {}
    if latest is not None:
        parent_eq = _derive_parent_equity(latest)
        parent_prof = _derive_parent_profit(latest)
        if latest.total_equity is not None and latest.total_equity <= 0:
            flags.append('Negative Equity')

        if parent_prof is not None and parent_eq is not None and parent_eq > 0:
            raw_roe = parent_prof / parent_eq
            if is_valid_valuation_ratio('roe', raw_roe):
                roe = raw_roe
                quality_metrics['roe'] = to_fixed(roe * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='roe',
                        label='Return on Equity',
                        pillar='quality',
                        score=linear_score(roe, -0.05, 0.22),
                        detail=f'ROE {roe * 100:.1f}%',
                    )
                )
            else:
                flags.append('Outlier ROE')

        if latest.net_profit is not None and latest.revenue is not None and latest.revenue > 0:
            net_margin = latest.net_profit / latest.revenue
            quality_metrics['net_margin'] = to_fixed(net_margin * 100.0, 2)
            if not financial_sector or sector_model == 'insurance':
                sub_metrics.append(
                    _SubMetricResult(
                        key='net_margin',
                        label='Net Profit Margin',
                        pillar='quality',
                        score=linear_score(net_margin, 0, 0.2),
                        detail=f'Net margin {net_margin * 100:.1f}%',
                    )
                )

        if latest.gross_profit is not None and latest.revenue is not None and latest.revenue > 0:
            gross_margin = latest.gross_profit / latest.revenue
            quality_metrics['gross_margin'] = to_fixed(gross_margin * 100.0, 2)
            if not financial_sector:
                sub_metrics.append(
                    _SubMetricResult(
                        key='gross_margin',
                        label='Gross Profit Margin',
                        pillar='quality',
                        score=linear_score(gross_margin, 0.08, 0.45),
                        detail=f'Gross margin {gross_margin * 100:.1f}%',
                    )
                )

        if ebit_val is not None and latest.revenue is not None and latest.revenue > 0:
            operating_margin = ebit_val / latest.revenue
            quality_metrics['operating_margin'] = to_fixed(operating_margin * 100.0, 2)

        if fcf_val is not None and latest.revenue is not None and latest.revenue > 0:
            fcf_margin = fcf_val / latest.revenue
            quality_metrics['fcf_margin'] = to_fixed(fcf_margin * 100.0, 2)

        if latest.operating_cash_flow is not None and latest.net_profit is not None and latest.net_profit > 0:
            accrual = latest.operating_cash_flow / latest.net_profit
            cash_conversion = accrual
            quality_metrics['cfo_to_net_profit'] = to_fixed(accrual, 2)
            if sector_model not in ('bank', 'finance_lfc', 'bank_finance'):
                sub_metrics.append(
                    _SubMetricResult(
                        key='accrual_quality',
                        label='Cash Flow Accrual Quality',
                        pillar='quality',
                        score=linear_score(accrual, 0.2, 1.25),
                        detail=f'CFO/Net Profit {accrual:.2f}x',
                    )
                )

        sloan_accrual = compute_sloan_accrual(latest.net_profit, latest.operating_cash_flow, latest.total_assets)
        if sloan_accrual is not None:
            quality_metrics['sloan_accrual_pct'] = to_fixed(sloan_accrual * 100.0, 2)
            if not financial_sector:
                sub_metrics.append(
                    _SubMetricResult(
                        key='sloan_accrual',
                        label='Sloan Accrual Ratio',
                        pillar='quality',
                        score=linear_score(sloan_accrual, 0.12, -0.06),
                        detail=f'Sloan accrual {sloan_accrual * 100:.1f}%',
                    )
                )

        paper_profit_ratio = compute_paper_profit_ratio(latest.fair_value_gains, latest.profit_before_tax)
        if paper_profit_ratio is not None:
            quality_metrics['paper_profit_pct'] = to_fixed(paper_profit_ratio * 100.0, 1)
            if paper_profit_ratio > 0.50 and cash_conversion is not None and cash_conversion < 0.50:
                flags.append('Paper-Profit Trap')
            elif paper_profit_ratio > 0.30:
                flags.append('Paper-Profit Caution')

        if financial_sector:
            if latest.net_profit is not None and latest.total_assets is not None and latest.total_assets > 0:
                roa = latest.net_profit / latest.total_assets
                quality_metrics['roa'] = to_fixed(roa * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='roa',
                        label='Return on Assets',
                        pillar='quality',
                        score=linear_score(roa, 0, 0.022),
                        detail=f'ROA {roa * 100:.2f}%',
                    )
                )
            if latest.total_equity is not None and latest.total_assets is not None and latest.total_assets > 0:
                eq_assets = latest.total_equity / latest.total_assets
                quality_metrics['equity_to_assets'] = to_fixed(eq_assets * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='equity_assets',
                        label='Equity / Assets Ratio',
                        pillar='quality',
                        score=linear_score(eq_assets, 0.05, 0.16),
                        detail=f'Equity/Assets {eq_assets * 100:.1f}%',
                    )
                )
            if sector_model in ('bank', 'finance_lfc'):
                base_income = latest.net_interest_income if latest.net_interest_income is not None and latest.net_interest_income > 0 else latest.revenue
                if ebit_val is not None and base_income is not None and base_income > 0:
                    cost_to_income = clamp((base_income - ebit_val) / base_income, 0.0, 1.5)
                    quality_metrics['cost_to_income'] = to_fixed(cost_to_income * 100.0, 1)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='cost_to_income',
                            label='Cost-to-Income Ratio',
                            pillar='quality',
                            score=linear_score(cost_to_income, 0.85, 0.4),
                            detail=f'Cost-to-income {cost_to_income * 100:.1f}%',
                        )
                    )
                if latest.impairment_charges is not None and latest.net_interest_income is not None and latest.net_interest_income > 0:
                    impairment_to_nii = abs(latest.impairment_charges) / latest.net_interest_income
                    quality_metrics['impairment_to_nii'] = to_fixed(impairment_to_nii * 100.0, 1)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='impairment_to_nii',
                            label='Impairment / NII',
                            pillar='quality',
                            score=linear_score(impairment_to_nii, 0.40, 0.05),
                            detail=f'Impairment/NII {impairment_to_nii * 100:.1f}%',
                        )
                    )
        else:
            roic = compute_roic(
                ebit_val,
                latest.income_tax_expense,
                latest.profit_before_tax,
                total_debt_val,
                latest.total_equity,
                latest.cash_at_end,
            )
            if roic is not None and is_valid_valuation_ratio('roe', roic):
                quality_metrics['roic'] = to_fixed(roic * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='roic',
                        label='Return on Invested Capital',
                        pillar='quality',
                        score=linear_score(roic, 0.02, 0.22),
                        detail=f'ROIC {roic * 100:.1f}%',
                    )
                )

            roce = compute_roce(ebit_val, latest.total_assets, latest.current_liabilities)
            if roce is not None and is_valid_valuation_ratio('roe', roce):
                quality_metrics['roce'] = to_fixed(roce * 100.0, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='roce',
                        label='Return on Capital Employed',
                        pillar='quality',
                        score=linear_score(roce, 0.02, 0.24),
                        detail=f'ROCE {roce * 100:.1f}%',
                    )
                )

            liab = derive_report_liabilities(latest)
            if total_debt_val is not None and latest.total_equity is not None and latest.total_equity > 0:
                debt_equity = total_debt_val / latest.total_equity
                quality_metrics['debt_equity'] = to_fixed(debt_equity, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='debt_equity',
                        label='Debt / Equity Ratio',
                        pillar='quality',
                        score=linear_score(debt_equity, 2.5, 0.25),
                        detail=f'Debt/Equity {debt_equity:.2f}x',
                    )
                )

            if net_debt is not None and ebitda_val is not None and ebitda_val > 0:
                net_debt_ebitda = net_debt / ebitda_val
                quality_metrics['net_debt_ebitda'] = to_fixed(net_debt_ebitda, 2)

            if latest.current_assets is not None and latest.current_liabilities is not None and latest.current_liabilities > 0:
                current_ratio = latest.current_assets / latest.current_liabilities
                quality_metrics['current_ratio'] = to_fixed(current_ratio, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='current_ratio',
                        label='Current Ratio',
                        pillar='quality',
                        score=linear_score(current_ratio, 0.8, 2.2),
                        detail=f'Current ratio {current_ratio:.2f}x',
                    )
                )
                if latest.inventories is not None:
                    quick_ratio = (latest.current_assets - latest.inventories) / latest.current_liabilities
                    quality_metrics['quick_ratio'] = to_fixed(quick_ratio, 2)

            ebit = ebit_val
            if ebit is not None and latest.interest_expense is not None and abs(latest.interest_expense) > 0:
                coverage = ebit / abs(latest.interest_expense)
                interest_coverage = coverage
                quality_metrics['interest_coverage'] = to_fixed(coverage, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='interest_coverage',
                        label='Interest Coverage',
                        pillar='quality',
                        score=linear_score(coverage, 1.0, 8.0),
                        detail=f'EBIT/Interest {coverage:.1f}x',
                    )
                )
                if coverage < 1.0:
                    flags.append('Interest Coverage < 1.0x')

            if (
                len(annual) >= 2
                and annual[0].fiscal_year == annual[1].fiscal_year + 1
                and annual[0].level == annual[1].level
            ):
                p_curr: PiotroskiInput = {
                    'net_profit': annual[0].net_profit,
                    'total_assets': annual[0].total_assets,
                    'operating_cash_flow': annual[0].operating_cash_flow,
                    'long_term_debt': annual[0].long_term_debt if annual[0].long_term_debt is not None else annual[0].non_current_liabilities,
                    'current_assets': annual[0].current_assets,
                    'current_liabilities': annual[0].current_liabilities,
                    'shares_outstanding': derive_report_shares(annual[0]),
                    'gross_profit': annual[0].gross_profit,
                    'revenue': annual[0].revenue,
                }
                p_prev: PiotroskiInput = {
                    'net_profit': annual[1].net_profit,
                    'total_assets': annual[1].total_assets,
                    'operating_cash_flow': annual[1].operating_cash_flow,
                    'long_term_debt': annual[1].long_term_debt if annual[1].long_term_debt is not None else annual[1].non_current_liabilities,
                    'current_assets': annual[1].current_assets,
                    'current_liabilities': annual[1].current_liabilities,
                    'shares_outstanding': derive_report_shares(annual[1]),
                    'gross_profit': annual[1].gross_profit,
                    'revenue': annual[1].revenue,
                }
                piotroski = piotroski_f_score(p_curr, p_prev)
                if piotroski is not None:
                    quality_metrics['piotroski_f'] = float(piotroski)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='piotroski_f',
                            label='Piotroski F-Score',
                            pillar='quality',
                            score=clamp((piotroski / 9.0) * 100.0, 0.0, 100.0),
                            detail=f'F-Score {piotroski}/9',
                        )
                    )
                    if piotroski <= 2:
                        flags.append('Weak Piotroski Score')

            if (
                latest.current_assets is not None
                and latest.current_liabilities is not None
                and latest.retained_earnings is not None
                and ebit is not None
                and latest.total_assets is not None
                and latest.total_equity is not None
                and liab is not None
            ):
                altman = altman_z_double_prime(
                    current_assets=latest.current_assets,
                    current_liabilities=latest.current_liabilities,
                    retained_earnings=latest.retained_earnings,
                    ebit=ebit,
                    total_assets=latest.total_assets,
                    total_equity=latest.total_equity,
                    total_liabilities=liab,
                )
                if altman is not None:
                    quality_metrics['altman_z2'] = to_fixed(altman, 2)
                    sub_metrics.append(
                        _SubMetricResult(
                            key='altman_z2',
                            label="Altman Z'' Score",
                            pillar='quality',
                            score=linear_score(altman, 0.8, 3.2),
                            detail=f"Altman Z'' {altman:.2f}",
                        )
                    )
                    if altman < 1.1:
                        telecom_cash_healthy = (
                            sector_model == 'telecom_utilities'
                            and cash_conversion is not None
                            and cash_conversion >= 1.5
                            and roe is not None
                            and roe > 0
                        )
                        if not telecom_cash_healthy:
                            flags.append('Altman Distress Zone')

    growth_metrics: Dict[str, Optional[Union[float, str]]] = {}
    if len(annual) >= 2 and 1 <= (annual[0].fiscal_year - annual[1].fiscal_year) <= 2:
        curr_a = annual[0]
        prev_a = annual[1]
        gap = float(curr_a.fiscal_year - prev_a.fiscal_year)
        if curr_a.revenue is not None and prev_a.revenue is not None and prev_a.revenue > 0:
            rev_yoy = (curr_a.revenue - prev_a.revenue) / prev_a.revenue
            if gap > 1.0 and curr_a.revenue > 0:
                rev_yoy = ((curr_a.revenue / prev_a.revenue) ** (1.0 / gap)) - 1.0
            growth_metrics['revenue_yoy_pct'] = to_fixed(rev_yoy * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='revenue_yoy',
                    label='Revenue YoY Growth',
                    pillar='growth',
                    score=linear_score(rev_yoy, -0.15, 0.25),
                    detail=f'Revenue YoY {rev_yoy * 100:.1f}%',
                )
            )
        curr_eps_or_np = curr_a.eps if curr_a.eps is not None else curr_a.net_profit
        prev_eps_or_np = prev_a.eps if prev_a.eps is not None else prev_a.net_profit
        if curr_eps_or_np is not None and prev_eps_or_np is not None and prev_eps_or_np > 0:
            eps_yoy = (curr_eps_or_np - prev_eps_or_np) / prev_eps_or_np
            if gap > 1.0 and curr_eps_or_np > 0:
                eps_yoy = ((curr_eps_or_np / prev_eps_or_np) ** (1.0 / gap)) - 1.0
            growth_metrics['eps_yoy_pct'] = to_fixed(eps_yoy * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='eps_yoy',
                    label='EPS YoY Growth' if curr_a.eps is not None else 'Net Profit YoY Growth',
                    pillar='growth',
                    score=linear_score(eps_yoy, -0.2, 0.3),
                    detail=f"{'EPS' if curr_a.eps is not None else 'Profit'} YoY {eps_yoy * 100:.1f}%",
                )
            )

    if len(annual) >= 3:
        newest = annual[0]
        base = annual[min(3, len(annual) - 1)]
        year_span = newest.fiscal_year - base.fiscal_year
        if year_span >= 2 and newest.revenue is not None and base.revenue is not None and base.revenue > 0 and newest.revenue > 0:
            rev_cagr = cagr(base.revenue, newest.revenue, float(year_span))
            if rev_cagr is not None:
                growth_metrics['revenue_cagr_3y_pct'] = to_fixed(rev_cagr * 100.0, 1)
                sub_metrics.append(
                    _SubMetricResult(
                        key='revenue_cagr_3y',
                        label='3Y Revenue CAGR',
                        pillar='growth',
                        score=linear_score(rev_cagr, -0.05, 0.2),
                        detail=f'3Y Revenue CAGR {rev_cagr * 100:.1f}%',
                    )
                )
        newest_ep = newest.eps if newest.eps is not None else newest.net_profit
        base_ep = base.eps if base.eps is not None else base.net_profit
        if year_span >= 2 and newest_ep is not None and base_ep is not None and base_ep > 0 and newest_ep > 0:
            eps_cagr = cagr(base_ep, newest_ep, float(year_span))
            if eps_cagr is not None:
                growth_metrics['eps_cagr_3y_pct'] = to_fixed(eps_cagr * 100.0, 1)
                sub_metrics.append(
                    _SubMetricResult(
                        key='eps_cagr_3y',
                        label='3Y EPS CAGR' if newest.eps is not None else '3Y Profit CAGR',
                        pillar='growth',
                        score=linear_score(eps_cagr, -0.05, 0.22),
                        detail=f"3Y {'EPS' if newest.eps is not None else 'Profit'} CAGR {eps_cagr * 100:.1f}%",
                    )
                )

    if len(quarterly) >= 2:
        latest_q = quarterly[0]
        prior_same_q = next(
            (q for q in quarterly if q.period == latest_q.period and q.fiscal_year == latest_q.fiscal_year - 1),
            None,
        )
        if prior_same_q is not None and latest_q.net_profit is not None and prior_same_q.net_profit is not None and prior_same_q.net_profit > 0:
            q_growth = (latest_q.net_profit - prior_same_q.net_profit) / prior_same_q.net_profit
            growth_metrics['quarterly_profit_yoy_pct'] = to_fixed(q_growth * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='quarterly_trend',
                    label='Quarterly Profit YoY',
                    pillar='growth',
                    score=linear_score(q_growth, -0.2, 0.3),
                    detail=f'{latest_q.period} YoY profit {q_growth * 100:.1f}%',
                )
            )

    if not any(m.pillar == 'growth' for m in sub_metrics) and latest is not None and (len(sorted_prices) >= 15 or len(valuation_metrics) > 0):
        roe_val = quality_metrics.get('roe')
        if isinstance(roe_val, (int, float)) and float(roe_val) > 0:
            retention = 0.65
            if latest.dividends_per_share is not None and latest.eps is not None and latest.eps > 0:
                retention = 1.0 - clamp(float(latest.dividends_per_share) / float(latest.eps), 0.0, 1.0)
            elif latest.dividends_paid is not None and latest.net_profit is not None and latest.net_profit > 0:
                retention = 1.0 - clamp(abs(float(latest.dividends_paid)) / float(latest.net_profit), 0.0, 1.0)
            sust_g = clamp((float(roe_val) / 100.0) * retention, 0.0, 0.25) * 0.85
            growth_metrics['sustainable_growth_pct'] = to_fixed(sust_g * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='sustainable_growth',
                    label='Sustainable Growth (ROE x Retention)',
                    pillar='growth',
                    score=linear_score(sust_g, 0.0, 0.20),
                    detail=f'Sustainable growth {sust_g * 100:.1f}% (0.85x ROE*Retention)',
                )
            )

    # Unified longitudinal Quality & Growth integration (only when quant_context supplied; parity-safe)
    q_ctx_long = inp.quant_context or {}
    longi_ctx = q_ctx_long.get('longitudinal') if isinstance(q_ctx_long, dict) else None
    if isinstance(longi_ctx, dict):
        if not financial_sector:
            gp_ta = longi_ctx.get('gross_profit_to_assets')
            if gp_ta is not None:
                sub_metrics.append(
                    _SubMetricResult(
                        key='gross_profit_to_assets',
                        label='Novy-Marx GP / Assets',
                        pillar='quality',
                        score=linear_score(float(gp_ta), 0.05, 0.35),
                        detail=f'GP/Assets {float(gp_ta):.2f}',
                    )
                )
            ccr_5y = longi_ctx.get('ccr_5y_cum')
            if ccr_5y is not None:
                sub_metrics.append(
                    _SubMetricResult(
                        key='ccr_5y_cum',
                        label='5Y Cumulative Cash Conversion',
                        pillar='quality',
                        score=linear_score(float(ccr_5y), 0.40, 1.20),
                        detail=f'5Y OCF/NP {float(ccr_5y):.2f}x',
                    )
                )
        stab_s = longi_ctx.get('earnings_stability_score')
        if stab_s is not None:
            sub_metrics.append(
                _SubMetricResult(
                    key='earnings_stability_5y',
                    label='5Y Earnings Stability',
                    pillar='quality',
                    score=clamp(float(stab_s), 0.0, 100.0),
                    detail=f'Earnings stability {float(stab_s):.0f}/100',
                )
            )
        crisis_s = longi_ctx.get('crisis_survival_score')
        if crisis_s is not None:
            sub_metrics.append(
                _SubMetricResult(
                    key='crisis_survival_2020_2023',
                    label='SL Crisis Survival (2020-2023)',
                    pillar='quality',
                    score=clamp(float(crisis_s), 0.0, 100.0),
                    detail=f'Crisis survival {float(crisis_s):.0f}/100',
                )
            )
        rev_cagr_5y = longi_ctx.get('revenue_cagr_5y')
        if rev_cagr_5y is not None:
            sub_metrics.append(
                _SubMetricResult(
                    key='revenue_cagr_5y',
                    label='5Y Revenue CAGR',
                    pillar='growth',
                    score=linear_score(float(rev_cagr_5y), -0.05, 0.25),
                    detail=f'5Y Rev CAGR {float(rev_cagr_5y) * 100:.1f}%',
                )
            )
        eps_cagr_5y = longi_ctx.get('eps_cagr_5y')
        if eps_cagr_5y is not None:
            sub_metrics.append(
                _SubMetricResult(
                    key='eps_cagr_5y',
                    label='5Y EPS CAGR',
                    pillar='growth',
                    score=linear_score(float(eps_cagr_5y), -0.05, 0.25),
                    detail=f'5Y EPS CAGR {float(eps_cagr_5y) * 100:.1f}%',
                )
            )

    momentum_metrics: Dict[str, Optional[Union[float, str]]] = {}
    sma50_val: Optional[float] = None
    sma200_val: Optional[float] = None
    rsi14_val: Optional[float] = None

    if latest_price is not None and len(closes) >= 15:
        sma50_val = sma(closes, 50)
        sma200_val = sma(closes, 200)
        rsi14_val = rsi(closes, 14)
        macd_val = macd(closes)

        if sma50_val is not None and sma50_val > 0:
            momentum_metrics['sma_50'] = to_fixed(sma50_val, 2)
            diff50 = (latest_price - sma50_val) / sma50_val
            sub_metrics.append(
                _SubMetricResult(
                    key='price_vs_sma50',
                    label='Price vs SMA50',
                    pillar='momentum',
                    score=linear_score(diff50, -0.15, 0.15),
                    detail=f'{diff50 * 100:.1f}% vs SMA50',
                )
            )

        if sma200_val is not None and sma200_val > 0:
            momentum_metrics['sma_200'] = to_fixed(sma200_val, 2)
            diff200 = (latest_price - sma200_val) / sma200_val
            sub_metrics.append(
                _SubMetricResult(
                    key='price_vs_sma200',
                    label='Price vs SMA200',
                    pillar='momentum',
                    score=linear_score(diff200, -0.25, 0.25),
                    detail=f'{diff200 * 100:.1f}% vs SMA200',
                )
            )

        if rsi14_val is not None:
            momentum_metrics['rsi_14'] = to_fixed(rsi14_val, 1)
            rsi_score = (
                linear_score(rsi14_val, 25, 65, 25, 90)
                if rsi14_val <= 70
                else linear_score(rsi14_val, 90, 70, 45, 75)
            )
            sub_metrics.append(
                _SubMetricResult(
                    key='rsi_14',
                    label='RSI (14)',
                    pillar='momentum',
                    score=rsi_score,
                    detail=f'RSI(14) at {rsi14_val:.1f}',
                )
            )

        if macd_val is not None:
            momentum_metrics['macd_histogram'] = to_fixed(macd_val['histogram'], 3)
            rel_hist = macd_val['histogram'] / latest_price if latest_price > 0 else 0.0
            sign_label = 'positive' if macd_val['histogram'] >= 0 else 'negative'
            sub_metrics.append(
                _SubMetricResult(
                    key='macd_hist',
                    label='MACD Histogram',
                    pillar='momentum',
                    score=linear_score(rel_hist, -0.02, 0.02),
                    detail=f"MACD histogram {sign_label} ({macd_val['histogram']:.2f})",
                )
            )

        window_52w = closes[-252:]
        if len(window_52w) >= 20:
            low52 = min(window_52w)
            high52 = max(window_52w)
            if high52 > low52:
                pos = (latest_price - low52) / (high52 - low52)
                momentum_metrics['range_52w_pct'] = to_fixed(pos * 100.0, 1)
                sub_metrics.append(
                    _SubMetricResult(
                        key='range_52w',
                        label='52-Week Range Position',
                        pillar='momentum',
                        score=linear_score(pos, 0.05, 0.85),
                        detail=f'At {pos * 100:.0f}% of 52W range',
                    )
                )

        vols = [float(p.volume) if p.volume is not None else 0.0 for p in sorted_prices]
        if len(vols) >= 60:
            avg20 = mean(vols[-20:])
            avg60 = mean(vols[-60:])
            if avg20 is not None and avg60 is not None and avg60 > 0:
                vol_ratio = avg20 / avg60
                momentum_metrics['volume_trend_ratio'] = to_fixed(vol_ratio, 2)
                sub_metrics.append(
                    _SubMetricResult(
                        key='volume_trend',
                        label='Volume Trend (20D/60D)',
                        pillar='momentum',
                        score=linear_score(vol_ratio, 0.5, 1.8),
                        detail=f'20D/60D volume {vol_ratio:.2f}x',
                    )
                )

        if inp.aspiPrices and len(inp.aspiPrices) >= 60 and len(closes) >= 60:
            aspi_sorted = sorted(inp.aspiPrices, key=lambda p: p.date)
            aspi_closes = [p.close for p in aspi_sorted if p.close > 0]
            if len(aspi_closes) >= 60:
                stock_ret = closes[-1] / closes[-60] - 1.0
                aspi_ret = aspi_closes[-1] / aspi_closes[-60] - 1.0
                rel_str = stock_ret - aspi_ret
                momentum_metrics['rel_strength_aspi_pct'] = to_fixed(rel_str * 100.0, 1)
                sub_metrics.append(
                    _SubMetricResult(
                        key='rel_strength_aspi',
                        label='Relative Strength vs ASPI',
                        pillar='momentum',
                        score=linear_score(rel_str, -0.2, 0.2),
                        detail=f'{rel_str * 100:.1f}% vs ASPI (60D)',
                    )
                )

    liquidity_metrics: Dict[str, Optional[Union[float, str]]] = {}
    avg_daily_turnover: Optional[float] = None
    if len(sorted_prices) >= 15:
        recent90 = sorted_prices[-90:]
        turnovers: List[float] = []
        for p in recent90:
            t_val = p.turnover if p.turnover is not None else (p.volume * p.close if p.volume is not None else None)
            if t_val is not None and math.isfinite(t_val):
                turnovers.append(t_val)

        if turnovers:
            avg_daily_turnover = mean(turnovers)
            if avg_daily_turnover is not None:
                rounded_t = js_round(avg_daily_turnover)
                liquidity_metrics['avg_daily_turnover'] = float(rounded_t)
                sub_metrics.append(
                    _SubMetricResult(
                        key='avg_turnover',
                        label='Average Daily Turnover',
                        pillar='liquidity',
                        score=linear_score(math.log10(max(avg_daily_turnover, 1.0)), 4, 7.2),
                        detail=f'Avg turnover Rs. {rounded_t:,}',
                    )
                )

        active_vol_bars = [p for p in recent90 if p.volume is not None]
        traded_frac: Optional[float] = None
        if active_vol_bars:
            traded_frac = sum(1 for p in active_vol_bars if (p.volume or 0) > 0) / len(active_vol_bars)
            liquidity_metrics['days_traded_pct'] = to_fixed(traded_frac * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='days_traded',
                    label='90D Trading Frequency',
                    pillar='liquidity',
                    score=linear_score(traded_frac, 0.25, 0.98),
                    detail=f'Traded {traded_frac * 100:.0f}% of sessions',
                )
            )

        window_1y = closes[-252:]
        vol = annualized_volatility(window_1y)
        if vol is not None:
            liquidity_metrics['annualized_volatility_pct'] = to_fixed(vol * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='volatility',
                    label='Annualized Volatility',
                    pillar='liquidity',
                    score=linear_score(vol, 0.75, 0.15),
                    detail=f'Volatility {vol * 100:.1f}%',
                )
            )

        mdd = max_drawdown(window_1y)
        if mdd is not None:
            liquidity_metrics['max_drawdown_1y_pct'] = to_fixed(mdd * 100.0, 1)
            sub_metrics.append(
                _SubMetricResult(
                    key='max_drawdown',
                    label='1Y Max Drawdown',
                    pillar='liquidity',
                    score=linear_score(mdd, 0.55, 0.08),
                    detail=f'1Y max drawdown {mdd * 100:.1f}%',
                )
            )

        is_very_illiquid = (traded_frac is not None and traded_frac < 0.35) or (
            avg_daily_turnover is not None and avg_daily_turnover < 100_000
        )
        if is_very_illiquid:
            flags.append('Illiquid')

    min_metrics = max(1, inp.settings.min_pillar_metrics or 2)
    full_coverage = clamp(inp.settings.shrinkage_full_coverage or 0.8, 0.2, 1.0)

    pillar_defs: List[Tuple[PillarKey, str, PillarRole, float, Dict[str, Optional[Union[float, str]]]]] = [
        ('valuation', 'Valuation', 'fundamental', inp.settings.pillar_weights.valuation, valuation_metrics),
        ('quality', 'Quality', 'fundamental', inp.settings.pillar_weights.quality, quality_metrics),
        ('growth', 'Growth', 'fundamental', inp.settings.pillar_weights.growth, growth_metrics),
        ('momentum', 'Momentum', 'market', inp.settings.pillar_weights.momentum, momentum_metrics),
        ('liquidity', 'Liquidity & Risk', 'risk_modifier', 0.0, liquidity_metrics),
    ]

    computed_pillars: Dict[PillarKey, Dict[str, object]] = {}
    total_usable_metrics = 0
    total_possible_metrics = 0

    for key, label, role, weight, metrics in pillar_defs:
        app_keys = _applicable_keys(key, sector_model)
        items = [m for m in sub_metrics if m.pillar == key and m.key in app_keys]
        usable_count = len(items)
        total_count = len(app_keys)
        total_usable_metrics += usable_count
        total_possible_metrics += total_count

        anchor_present = any(any(m.key == anchor for m in items) for anchor in PILLAR_ANCHORS[key])
        coverage = usable_count / total_count if total_count > 0 else 0.0
        coverage_weight = min(1.0, coverage / full_coverage)

        raw_score: Optional[float] = mean([m.score for m in items]) if usable_count > 0 else None
        if key == 'liquidity' and raw_score is not None and 'Illiquid' in flags:
            raw_score = min(raw_score, 25.0)

        req_metrics = 1 if (key == 'growth' and anchor_present and len(sorted_prices) >= 15) else min_metrics
        is_computable = usable_count >= req_metrics and anchor_present and raw_score is not None
        shrunk_score: Optional[float] = (
            to_fixed(clamp(50.0 + coverage_weight * (raw_score - 50.0), 0.0, 100.0), 1)
            if is_computable and raw_score is not None
            else None
        )

        computed_pillars[key] = {
            'score': shrunk_score,
            'raw_score': to_fixed(raw_score, 1) if raw_score is not None else None,
            'usable_count': usable_count,
            'total_count': total_count,
            'coverage': to_fixed(coverage, 2),
            'coverage_weight': to_fixed(coverage_weight, 2),
            'anchor_present': anchor_present,
        }

    # Apply bounded upstream quant_context blends (Valuation <=15%, Quality <=25%, Growth <=35%)
    # Only executed when inp.quant_context is provided; preserves bit-for-bit parity when None.
    if inp.quant_context:
        ey_items = [m.score for m in sub_metrics if m.key == 'ey_spread_tbill']
        if ey_items and computed_pillars.get('valuation', {}).get('score') is not None:
            v_base = float(computed_pillars['valuation']['score'])
            computed_pillars['valuation']['score'] = to_fixed(clamp(0.85 * v_base + 0.15 * ey_items[0], 0.0, 100.0), 1)
        q_long_keys = ('gross_profit_to_assets', 'ccr_5y_cum', 'earnings_stability_5y', 'crisis_survival_2020_2023')
        q_long_scores = [m.score for m in sub_metrics if m.key in q_long_keys]
        if q_long_scores and computed_pillars.get('quality', {}).get('score') is not None:
            q_base = float(computed_pillars['quality']['score'])
            computed_pillars['quality']['score'] = to_fixed(clamp(0.75 * q_base + 0.25 * mean(q_long_scores), 0.0, 100.0), 1)
        g_long_keys = ('revenue_cagr_5y', 'eps_cagr_5y')
        g_long_scores = [m.score for m in sub_metrics if m.key in g_long_keys]
        if g_long_scores and computed_pillars.get('growth', {}).get('score') is not None:
            g_base = float(computed_pillars['growth']['score'])
            computed_pillars['growth']['score'] = to_fixed(clamp(0.65 * g_base + 0.35 * mean(g_long_scores), 0.0, 100.0), 1)

    computable_composite = [
        d
        for d in pillar_defs
        if d[0] in COMPOSITE_PILLARS and computed_pillars[d[0]]['score'] is not None and d[3] > 0
    ]
    weight_sum = sum(d[3] for d in computable_composite)

    pillars: Dict[str, PillarScore] = {}
    for key, label, role, weight, metrics in pillar_defs:
        cp = computed_pillars[key]
        is_comp = key in COMPOSITE_PILLARS
        eff_weight = (
            to_fixed((weight / weight_sum) * 100.0, 1)
            if is_comp and cp['score'] is not None and weight_sum > 0
            else 0.0
        )
        pillars[key] = PillarScore(
            key=key,
            label=label,
            role=role,
            score=cp['score'],
            raw_score=cp['raw_score'],
            weight=weight if is_comp else 0.0,
            effective_weight=eff_weight,
            usable_count=cp['usable_count'],
            total_count=cp['total_count'],
            coverage=cp['coverage'],
            coverage_weight=cp['coverage_weight'],
            anchor_present=cp['anchor_present'],
            metrics=metrics,
        )

    liq_cp = computed_pillars['liquidity']
    liq_metric_for_penalty = liq_cp['score'] if liq_cp['score'] is not None else liq_cp['raw_score']
    liquidity_penalty = 0.0
    if 'Illiquid' in flags:
        if liq_metric_for_penalty is not None:
            liquidity_penalty = clamp(((70.0 - float(liq_metric_for_penalty)) / 70.0) * 10.0, 1.0, 10.0)
        else:
            liquidity_penalty = 5.0
        liquidity_penalty = to_fixed(clamp(liquidity_penalty, 1.0, 10.0), 1)

    has_fundamental_anchor = pillars['valuation'].score is not None or pillars['quality'].score is not None
    has_two_scored_pillars = len(computable_composite) >= 2
    has_price_history = latest_price is not None and len(sorted_prices) > 0
    rating_eligible = has_fundamental_anchor and has_two_scored_pillars and has_price_history and weight_sum > 0

    mom_score = pillars['momentum'].score
    momentum_label: Optional[MomentumLabel] = (
        None
        if mom_score is None
        else ('Positive' if mom_score >= 60 else ('Negative' if mom_score <= 40 else 'Neutral'))
    )
    technical_only = (not rating_eligible) and (mom_score is not None)

    ineligibility_reason: Optional[str] = None
    if not rating_eligible:
        reasons: List[str] = []
        if not inp.reports:
            reasons.append('no reports')
        elif not has_fundamental_anchor and bundle.validation_notes:
            reasons.append(bundle.validation_notes[0])
        elif not has_fundamental_anchor:
            reasons.append('no usable Valuation or Quality fundamentals')
        if not has_price_history:
            reasons.append('no price history')
        elif stale_status.stale_price:
            reasons.append('stale prices')
        if not reasons and not has_two_scored_pillars:
            reasons.append('fewer than 2 scored pillars')
        ineligibility_reason = '; '.join(reasons)

    div_thresh = max(0.05, float(inp.settings.tv_divergence_threshold_pct or 35.0) / 100.0)
    cross_check_warning: Optional[str] = None
    if pe is not None and inp.tv_pe_ttm is not None and inp.tv_pe_ttm > 0:
        if abs(pe - inp.tv_pe_ttm) / inp.tv_pe_ttm > div_thresh:
            cross_check_warning = f'DB P/E {pe:.1f}x vs TV {inp.tv_pe_ttm:.1f}x — verify recent split/filing'
    if cross_check_warning is None and pb is not None and inp.tv_pb_fq is not None and inp.tv_pb_fq > 0:
        if abs(pb - inp.tv_pb_fq) / inp.tv_pb_fq > div_thresh:
            cross_check_warning = f'DB P/B {pb:.2f}x vs TV {inp.tv_pb_fq:.2f}x — verify recent split/filing'

    verified_dated_reports = [
        r
        for r in inp.reports
        if r.period_end_date and (r.extraction_status == 'auto_verified' or r.status == 'valid')
    ]
    latest_dated_rep = (
        max(verified_dated_reports, key=lambda r: r.period_end_date[:10])
        if verified_dated_reports
        else None
    )
    eff_rep_for_stale = latest_dated_rep or latest
    is_annual_stale_ref = eff_rep_for_stale is not None and str(eff_rep_for_stale.period or '').strip().lower() == 'annual'
    configured_warn = int(inp.settings.stale_filing_warn_days or 110)
    configured_cap = int(inp.settings.stale_filing_cap_days or 390)
    if is_annual_stale_ref:
        warn_days = max(390, configured_warn if configured_warn != 240 else 390)
        cap_days = max(450, configured_cap if configured_cap != 400 else 450)
        stale_period_kind = 'annual'
    else:
        warn_days = 110 if configured_warn == 240 else configured_warn
        cap_days = 390 if configured_cap == 400 else configured_cap
        stale_period_kind = 'quarterly' if eff_rep_for_stale is not None else 'latest'

    stale_filing_warning: Optional[str] = None
    ref_dt_str = (
        latest_dated_rep.period_end_date[:10]
        if latest_dated_rep is not None and latest_dated_rep.period_end_date
        else (latest.period_end_date[:10] if latest and latest.period_end_date else None)
    )
    if latest is not None or ref_dt_str:
        age_days: Optional[int] = None
        if ref_dt_str:
            try:
                now_dt = datetime.fromisoformat(now_iso.replace('Z', '+00:00'))
                ref_dt = datetime.fromisoformat(ref_dt_str).replace(tzinfo=timezone.utc)
                age_days = (now_dt - ref_dt).days
            except Exception:
                age_days = None
        if age_days is None and stale_status.report_age_months is not None:
            age_days = int(round(stale_status.report_age_months * 30.4375))
        if age_days is not None:
            if age_days > cap_days:
                stale_filing_warning = f'Latest verified {stale_period_kind} filing is {age_days}d old (>{cap_days}d)'
                flags.append(f'Stale Filing (>{cap_days}d)')
            elif age_days > warn_days:
                stale_filing_warning = f'Latest verified {stale_period_kind} filing is {age_days}d old (>{warn_days}d)'
                flags.append(f'Stale Filing (>{warn_days}d)')

    extraction_method: Optional[str] = None
    if latest is not None:
        raw_checks = latest.extraction_checks_json or ''
        if 'ai_math_verified' in raw_checks.lower() or 'gemini' in raw_checks.lower():
            extraction_method = 'AI-Verified'
        elif 'rapidocr' in raw_checks.lower():
            extraction_method = 'OCR'
        elif 'pdfplumber' in raw_checks.lower():
            extraction_method = 'PDFPlumber'
        elif latest.extraction_status == 'auto_verified' or latest.units_source == 'extracted':
            extraction_method = 'Rule'
        else:
            extraction_method = 'Manual'

    red_flags: List[str] = []
    for rf_candidate in (
        'Negative Equity',
        'Altman Distress Zone',
        'Interest Coverage < 1.0x',
        'Paper-Profit Trap',
        'Paper-Profit Caution',
        'Weak Piotroski Score',
        'Going Concern / Audit Flag',
    ):
        if rf_candidate in flags:
            red_flags.append(rf_candidate)

    if sector_model == 'bank':
        if roe is not None and roe < 0.08:
            red_flags.append('Low Bank ROE (<8%)')
        if roa is not None and roa < 0.006:
            red_flags.append('Low Bank ROA (<0.6%)')
        if cost_to_income is not None and cost_to_income > 0.62:
            red_flags.append('High Cost/Income (>62%)')
        if eq_assets is not None and eq_assets < 0.06:
            red_flags.append('Thin Bank Capital (<6% Eq/Assets)')
        if impairment_to_nii is not None and impairment_to_nii > 0.30:
            red_flags.append('Elevated Credit Impairment (>30% NII)')
    elif sector_model == 'finance_lfc':
        if eq_assets is not None and eq_assets < 0.11:
            red_flags.append('Thin LFC Capital (<11% Eq/Assets)')
        if roa is not None and roa < 0.012:
            red_flags.append('Low LFC ROA (<1.2%)')
        if roe is not None and roe < 0.10:
            red_flags.append('Low LFC ROE (<10%)')
        if impairment_to_nii is not None and impairment_to_nii > 0.30:
            red_flags.append('Elevated Credit Impairment (>30% NII)')
    elif sector_model == 'insurance':
        if eq_assets is not None and eq_assets < 0.09:
            red_flags.append('Thin Insurance Solvency (<9% Eq/Assets)')
        if roe is not None and roe < 0.08:
            red_flags.append('Low Insurance ROE (<8%)')
    else:
        if sloan_accrual is not None and sloan_accrual > 0.10:
            red_flags.append('High Sloan Accruals')
        if net_debt_ebitda is not None and net_debt_ebitda > 4.0:
            red_flags.append('High Leverage (>4x EBITDA)')
        if sector_model != 'telecom_utilities' and current_ratio is not None and current_ratio < 1.0:
            red_flags.append('Tight Liquidity (CR < 1.0x)')
        if fcf_val is not None and fcf_val < 0 and latest is not None and latest.net_profit is not None and latest.net_profit > 0:
            red_flags.append('Negative FCF Despite Profit')

    green_flags: List[str] = []
    if sector_model == 'bank':
        if eq_assets is not None and eq_assets >= 0.075:
            green_flags.append('Basel III Capital Buffer (>=7.5% Eq/Assets)')
        if roe is not None and roe >= 0.14:
            green_flags.append('Strong Bank ROE (>=14%)')
        if roa is not None and roa >= 0.011:
            green_flags.append('Healthy Bank ROA (>=1.1%)')
        if cost_to_income is not None and cost_to_income <= 0.50:
            green_flags.append('Efficient Cost/Income (<=50%)')
        if impairment_to_nii is not None and impairment_to_nii <= 0.22:
            green_flags.append('Controlled Impairment (<=22% NII)')
    elif sector_model == 'finance_lfc':
        if eq_assets is not None and eq_assets >= 0.14:
            green_flags.append('Strong LFC Capital (>=14% Eq/Assets)')
        if roe is not None and roe >= 0.15:
            green_flags.append('Strong LFC ROE (>=15%)')
        if roa is not None and roa >= 0.02:
            green_flags.append('Strong LFC ROA (>=2.0%)')
        if cost_to_income is not None and cost_to_income <= 0.54:
            green_flags.append('Efficient Cost/Income (<=54%)')
        if impairment_to_nii is not None and impairment_to_nii <= 0.22:
            green_flags.append('Controlled Impairment (<=22% NII)')
    elif sector_model == 'insurance':
        if eq_assets is not None and eq_assets >= 0.12:
            green_flags.append('IRCSL Solvency Buffer (>=12% Eq/Assets)')
        if roe is not None and roe >= 0.12:
            green_flags.append('Strong Insurance ROE (>=12%)')
        if roa is not None and roa >= 0.015:
            green_flags.append('Healthy Insurance ROA (>=1.5%)')
        if net_margin is not None and net_margin >= 0.10:
            green_flags.append('Strong Profit Margin (>=10%)')
    else:
        if piotroski is not None and piotroski >= 7:
            green_flags.append('Strong Piotroski (F>=7)')
        if altman is not None and (
            (sector_model == 'capital_goods_general' and altman >= 2.6)
            or (sector_model != 'capital_goods_general' and altman > 2.6)
        ):
            green_flags.append('Altman Safe Zone')
        roic_target = 0.12 if sector_model == 'plantations_fb' else 0.10
        if roic is not None and roic >= roic_target:
            green_flags.append(f'Strong ROIC (>={int(roic_target * 100)}%)')
        if fcf_yield is not None and fcf_yield >= 0.08:
            green_flags.append('Strong FCF Yield (>=8%)')
        ocf_target = 0.75 if sector_model == 'plantations_fb' else 1.0
        if cash_conversion is not None and cash_conversion >= ocf_target:
            green_flags.append(f'Healthy Cash Conversion (>={ocf_target:.2f}x)')
        if net_debt is not None and net_debt < 0:
            green_flags.append('Net Cash Balance Sheet')
        ic_target = 2.5 if sector_model == 'real_estate_hotels' else (3.5 if sector_model == 'plantations_fb' else 3.0)
        if interest_coverage is not None and interest_coverage >= ic_target:
            green_flags.append(f'Strong Interest Coverage (>={ic_target:.1f}x)')

    severe_red = any(
        rf in red_flags
        for rf in (
            'Negative Equity',
            'Altman Distress Zone',
            'Going Concern / Audit Flag',
            'Interest Coverage < 1.0x',
            'Paper-Profit Trap',
        )
    )
    bank_safe = (
        sector_model == 'bank'
        and latest is not None
        and latest.net_profit is not None
        and latest.net_profit > 0
        and roe is not None
        and roe >= 0.14
        and roa is not None
        and roa >= 0.011
        and eq_assets is not None
        and eq_assets >= 0.075
        and (cost_to_income is None or cost_to_income <= 0.50)
        and (impairment_to_nii is None or impairment_to_nii <= 0.22)
    )
    lfc_safe = (
        sector_model == 'finance_lfc'
        and latest is not None
        and latest.net_profit is not None
        and latest.net_profit > 0
        and eq_assets is not None
        and eq_assets >= 0.14
        and roe is not None
        and roe >= 0.15
        and roa is not None
        and roa >= 0.02
        and (cost_to_income is None or cost_to_income <= 0.54)
        and (impairment_to_nii is None or impairment_to_nii <= 0.22)
    )
    ins_safe = (
        sector_model == 'insurance'
        and latest is not None
        and latest.net_profit is not None
        and latest.net_profit > 0
        and roe is not None
        and roe >= 0.12
        and (roa is None or roa >= 0.015)
        and (eq_assets is None or eq_assets >= 0.12 or (eq_assets >= 0.09 and roe >= 0.15))
    )
    nonfin_safe = (
        not financial_sector
        and (
            len(green_flags) >= 2
            or (altman is not None and altman >= 2.6)
            or (piotroski is not None and piotroski >= 7)
        )
    )
    if severe_red or len(red_flags) >= 3:
        safety_grade = 'High Risk'
    elif len(red_flags) >= 1:
        safety_grade = 'Caution'
    elif bank_safe or lfc_safe or ins_safe or nonfin_safe:
        safety_grade = 'Safe'
    else:
        safety_grade = 'Moderate'

    note_parts: List[str] = []
    if sector_model == 'bank':
        if roe is not None:
            note_parts.append(f'ROE {roe * 100:.1f}% (Safe >=14%)')
        if roa is not None:
            note_parts.append(f'ROA {roa * 100:.2f}% (>=1.1%)')
        if eq_assets is not None:
            note_parts.append(f'Eq/Assets {eq_assets * 100:.1f}% (>=7.5%)')
        if cost_to_income is not None:
            note_parts.append(f'C/I {cost_to_income * 100:.1f}% (<=50%)')
        sector_benchmark_note = 'CSE Bank (CBSL): ' + (', '.join(note_parts) if note_parts else 'Insufficient bank ratios')
    elif sector_model == 'finance_lfc':
        if eq_assets is not None:
            note_parts.append(f'Eq/Assets {eq_assets * 100:.1f}% (Safe >=14%)')
        if roe is not None:
            note_parts.append(f'ROE {roe * 100:.1f}% (>=15%)')
        if roa is not None:
            note_parts.append(f'ROA {roa * 100:.2f}% (>=2.0%)')
        sector_benchmark_note = 'CSE Finance (CBSL LFC): ' + (', '.join(note_parts) if note_parts else 'Insufficient LFC ratios')
    elif sector_model == 'insurance':
        if roe is not None:
            note_parts.append(f'ROE {roe * 100:.1f}% (Safe >=12%)')
        if eq_assets is not None:
            note_parts.append(f'Eq/Assets {eq_assets * 100:.1f}% (>=12%)')
        if roa is not None:
            note_parts.append(f'ROA {roa * 100:.2f}% (>=1.5%)')
        sector_benchmark_note = 'CSE Insurance (IRCSL): ' + (', '.join(note_parts) if note_parts else 'Insufficient insurance ratios')
    else:
        if roic is not None:
            note_parts.append(f'ROIC {roic * 100:.1f}%')
        if interest_coverage is not None:
            note_parts.append(f'IntCov {interest_coverage:.1f}x')
        if altman is not None:
            note_parts.append(f"Z'' {altman:.2f}")
        if piotroski is not None:
            note_parts.append(f'F {piotroski}/9')
        label_map = {
            'telecom_utilities': 'CSE Telecom/Utilities',
            'real_estate_hotels': 'CSE Real Estate/Hotels',
            'plantations_fb': 'CSE F&B/Plantations',
            'capital_goods_general': 'CSE Industrials/General',
        }
        sector_benchmark_note = f"{label_map.get(sector_model, 'CSE Non-Financial')}: " + (', '.join(note_parts) if note_parts else 'Limited balance-sheet ratios')

    composite: Optional[float] = None
    pre_override_rating: Rating = 'Insufficient data'
    rating: Rating = 'Insufficient data'
    overrides: List[str] = []

    if rating_eligible:
        weighted_sum = 0.0
        for d in computable_composite:
            s = float(computed_pillars[d[0]]['score'] or 0.0)
            weighted_sum += s * (d[3] / weight_sum)
        missing_core_deduction = 2.5 if len(computable_composite) < len(COMPOSITE_PILLARS) else 0.0
        composite = to_fixed(clamp(weighted_sum - liquidity_penalty - missing_core_deduction, 0.0, 100.0), 1)
        if 'Negative Equity' in flags or 'Going Concern / Audit Flag' in flags:
            composite = min(composite, 35.0)
        elif 'Altman Distress Zone' in flags or 'Paper-Profit Trap' in flags or 'Interest Coverage < 1.0x' in flags:
            composite = min(composite, 49.0)
        elif safety_grade == 'High Risk':
            composite = min(composite, 54.0)
        pre_override_rating = score_to_fixed_rating(composite)
        rating, overrides = apply_overrides_to_rating(pre_override_rating, flags)

    usable_sub_metrics = [m for m in sub_metrics if pillars[m.pillar].score is not None]
    sorted_desc = sorted(usable_sub_metrics, key=lambda m: m.score, reverse=True)
    positive_drivers = [
        ScoreDriver(
            pillar=m.pillar,
            label=m.label,
            impact=to_fixed(m.score - 50.0, 1),
            detail=m.detail,
        )
        for m in sorted_desc
        if m.score >= 55
    ][:3]

    sorted_asc = sorted(usable_sub_metrics, key=lambda m: m.score)
    negative_drivers = [
        ScoreDriver(
            pillar=m.pillar,
            label=m.label,
            impact=to_fixed(m.score - 50.0, 1),
            detail=m.detail,
        )
        for m in sorted_asc
        if m.score < 55
    ][:3]

    avg_coverage = (
        sum(float(computed_pillars[d[0]]['coverage']) for d in computable_composite) / len(computable_composite)
        if computable_composite
        else 0.0
    )
    verified_count = sum(
        1
        for r in inp.reports
        if r.status == 'valid'
        and r.needs_unit_confirmation != 1
        and r.units_source != 'legacy_unverified'
    )

    confidence: ConfidenceLevel = 'Low'
    if (
        rating_eligible
        and len(computable_composite) >= CONFIDENCE_CONFIG['high']['minPillars']
        and avg_coverage >= CONFIDENCE_CONFIG['high']['minAvgCoverage']
        and verified_count >= CONFIDENCE_CONFIG['high']['minVerifiedReports']
        and len(closes) >= CONFIDENCE_CONFIG['high']['minPriceBars']
        and not stale_status.stale_price
        and not stale_status.stale_report
        and not bundle.has_unconfirmed_units
    ):
        confidence = 'High'
    elif (
        rating_eligible
        and len(computable_composite) >= CONFIDENCE_CONFIG['medium']['minPillars']
        and avg_coverage >= CONFIDENCE_CONFIG['medium']['minAvgCoverage']
        and verified_count >= CONFIDENCE_CONFIG['medium']['minVerifiedReports']
        and len(closes) >= CONFIDENCE_CONFIG['medium']['minPriceBars']
    ):
        confidence = 'Medium'

    if confidence != 'Low' and (
        stale_status.stale_price
        or stale_status.stale_report
        or bundle.has_unconfirmed_units
        or bundle.has_unusable_reports
    ):
        confidence = _lower_confidence(confidence)

    if (
        confidence == 'Low'
        and rating_eligible
        and len(computable_composite) >= 4
        and pillars['valuation'].score is not None
        and pillars['quality'].score is not None
        and pillars['growth'].score is not None
        and not stale_status.stale_price
        and verified_count >= 1
        and 'Negative Equity' not in flags
        and 'Going Concern / Audit Flag' not in flags
        and 'Unit Mismatch' not in flags
    ):
        confidence = 'Medium'

    report_period_used = (
        f'{latest.fiscal_year} {latest.period} ({latest.level})' if latest is not None else None
    )


    return ScoreRecord(
        symbol=inp.company.symbol,
        composite=composite,
        rating=rating,
        confidence=confidence,
        pillars=pillars,
        drivers=ScoreDriversPayload(
            positive=positive_drivers,
            negative=negative_drivers,
            metrics=ScoreDriversMetrics(
                pe=to_fixed(pe, 2) if pe is not None else None,
                pb=to_fixed(pb, 2) if pb is not None else None,
                parent_pb=to_fixed(parent_pb, 2) if parent_pb is not None else None,
                roe=to_fixed(roe * 100.0, 2) if roe is not None else None,
                roic=to_fixed(roic * 100.0, 2) if roic is not None else None,
                roce=to_fixed(roce * 100.0, 2) if roce is not None else None,
                net_margin=to_fixed(net_margin * 100.0, 2) if net_margin is not None else None,
                gross_margin=to_fixed(gross_margin * 100.0, 2) if gross_margin is not None else None,
                operating_margin=to_fixed(operating_margin * 100.0, 2) if operating_margin is not None else None,
                debt_equity=to_fixed(debt_equity, 2) if debt_equity is not None else None,
                dividend_yield=to_fixed(dividend_yield * 100.0, 2) if dividend_yield is not None else None,
                dividend_coverage=to_fixed(dividend_coverage, 2) if dividend_coverage is not None else None,
                graham_number=to_fixed(graham, 2) if graham is not None else None,
                piotroski_f=float(piotroski) if piotroski is not None else None,
                altman_z2=to_fixed(altman, 2) if altman is not None else None,
                ev_ebit=to_fixed(ev_ebit, 2) if ev_ebit is not None else None,
                ev_ebitda=to_fixed(ev_ebitda, 2) if ev_ebitda is not None else None,
                fcf_yield=to_fixed(fcf_yield * 100.0, 2) if fcf_yield is not None else None,
                fcf_margin=to_fixed(fcf_margin * 100.0, 2) if fcf_margin is not None else None,
                net_debt_ebitda=to_fixed(net_debt_ebitda, 2) if net_debt_ebitda is not None else None,
                interest_coverage=to_fixed(interest_coverage, 2) if interest_coverage is not None else None,
                cash_conversion=to_fixed(cash_conversion, 2) if cash_conversion is not None else None,
                sloan_accrual=to_fixed(sloan_accrual * 100.0, 2) if sloan_accrual is not None else None,
                current_ratio=to_fixed(current_ratio, 2) if current_ratio is not None else None,
                quick_ratio=to_fixed(quick_ratio, 2) if quick_ratio is not None else None,
                paper_profit_ratio=to_fixed(paper_profit_ratio * 100.0, 1) if paper_profit_ratio is not None else None,
                enterprise_value=float(js_round(enterprise_value)) if enterprise_value is not None else None,
                net_debt=float(js_round(net_debt)) if net_debt is not None else None,
                cost_to_income=to_fixed(cost_to_income * 100.0, 1) if cost_to_income is not None else None,
                impairment_to_nii=to_fixed(impairment_to_nii * 100.0, 1) if impairment_to_nii is not None else None,
                rsi_14=to_fixed(rsi14_val, 1) if rsi14_val is not None else None,
                sma_50=to_fixed(sma50_val, 2) if sma50_val is not None else None,
                sma_200=to_fixed(sma200_val, 2) if sma200_val is not None else None,
                avg_daily_turnover=float(js_round(avg_daily_turnover))
                if avg_daily_turnover is not None
                else None,
            ),
            overrides=overrides,
            data_as_of=latest_price_date or now_iso,
            benchmark_basis=benchmark_basis,
            calibration_basis='fixed',
            pre_override_rating=pre_override_rating,
            rating_eligible=rating_eligible,
            ineligibility_reason=ineligibility_reason,
            technical_only=technical_only,
            momentum_label=momentum_label,
            liquidity_penalty=liquidity_penalty,
            completeness=CompletenessInfo(
                non_null_pillars=len(computable_composite),
                total_pillars=len(COMPOSITE_PILLARS),
                usable_metrics=total_usable_metrics,
                total_metrics=total_possible_metrics,
                avg_coverage=to_fixed(avg_coverage, 2),
            ),
            safety_grade=safety_grade if rating_eligible else None,
            red_flags=red_flags,
            green_flags=green_flags,
            sector_model=sector_model,
            sector_benchmark_note=sector_benchmark_note,
            cross_check_warning=cross_check_warning,
            stale_filing_warning=stale_filing_warning,
            extraction_method=extraction_method,
        ),
        flags=flags,
        report_period_used=report_period_used,
        computed_at=now_iso,
    )
