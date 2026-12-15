import math
from typing import Any, Dict, List, Optional
from ..db.announcements import list_announcements_by_symbol
from ..db.calibration import get_calibration
from ..db.companies import get_company_by_symbol, list_companies
from ..db.prices import get_prices_by_symbol
from ..db.reports import list_reports_by_symbol
from ..db.scores import get_score_by_symbol
from ..db.sector_benchmarks import get_sector_benchmark
from ..db.settings import get_settings
from ..models import CompanyRecord, PillarKey, ReportRecord, ScoreRecord, ScoringInput
from .calibration import calibrate_universe_ratings
from .math_utils import (
    altman_z_double_prime,
    annualized_volatility,
    graham_number,
    js_round,
    macd,
    max_drawdown,
    mean,
    piotroski_f_score_details,
    rsi,
    sma,
    to_fixed,
)
from .scoring import compute_stock_score
from .symbols import canonicalize_symbol
from .validators import (
    derive_report_liabilities,
    derive_report_shares,
    is_financial_sector,
    select_scoring_reports,
)


def _build_piotroski_diagnostics(
    curr: Optional[ReportRecord],
    prev: Optional[ReportRecord],
) -> List[Dict[str, Any]]:
    if curr is None or prev is None:
        reason = 'no prior-year consecutive annual report' if curr is not None else 'no usable annual report'
        return [
            {'item': i + 1, 'name': f'Piotroski #{i + 1}', 'pass': None, 'reason': reason}
            for i in range(9)
        ]

    curr_ta = curr.total_assets
    prev_ta = prev.total_assets
    roa_curr = curr.net_profit / curr_ta if curr.net_profit is not None and curr_ta and curr_ta > 0 else None
    roa_prev = prev.net_profit / prev_ta if prev.net_profit is not None and prev_ta and prev_ta > 0 else None
    ltd_curr = curr.long_term_debt if curr.long_term_debt is not None else curr.non_current_liabilities
    ltd_prev = prev.long_term_debt if prev.long_term_debt is not None else prev.non_current_liabilities
    shares_curr = derive_report_shares(curr)
    shares_prev = derive_report_shares(prev)

    return [
        {
            'item': 1,
            'name': 'ROA > 0',
            'pass': roa_curr > 0 if roa_curr is not None else None,
            'reason': 'missing net_profit or total_assets' if roa_curr is None else f'ROA={roa_curr * 100:.2f}%',
        },
        {
            'item': 2,
            'name': 'CFO > 0',
            'pass': curr.operating_cash_flow > 0 if curr.operating_cash_flow is not None else None,
            'reason': 'missing operating_cash_flow' if curr.operating_cash_flow is None else f'CFO={curr.operating_cash_flow}',
        },
        {
            'item': 3,
            'name': 'Delta ROA > 0',
            'pass': roa_curr > roa_prev if roa_curr is not None and roa_prev is not None else None,
            'reason': (
                'missing ROA in current or prior year'
                if roa_curr is None or roa_prev is None
                else f'{roa_curr * 100:.2f}% vs {roa_prev * 100:.2f}%'
            ),
        },
        {
            'item': 4,
            'name': 'CFO > Net Profit',
            'pass': (
                curr.operating_cash_flow > curr.net_profit
                if curr.operating_cash_flow is not None and curr.net_profit is not None
                else None
            ),
            'reason': (
                'missing operating_cash_flow or net_profit'
                if curr.operating_cash_flow is None or curr.net_profit is None
                else f'{curr.operating_cash_flow} vs {curr.net_profit}'
            ),
        },
        {
            'item': 5,
            'name': 'Delta Leverage <= 0',
            'pass': (
                ltd_curr / curr_ta <= ltd_prev / prev_ta
                if ltd_curr is not None and ltd_prev is not None and curr_ta and prev_ta and curr_ta > 0 and prev_ta > 0
                else None
            ),
            'reason': (
                'missing long_term_debt or non_current_liabilities'
                if ltd_curr is None or ltd_prev is None
                else f'{ltd_curr / (curr_ta or 1):.3f} vs {ltd_prev / (prev_ta or 1):.3f}'
            ),
        },
        {
            'item': 6,
            'name': 'Delta Current Ratio > 0',
            'pass': (
                curr.current_assets / curr.current_liabilities > prev.current_assets / prev.current_liabilities
                if curr.current_assets is not None
                and curr.current_liabilities
                and curr.current_liabilities > 0
                and prev.current_assets is not None
                and prev.current_liabilities
                and prev.current_liabilities > 0
                else None
            ),
            'reason': (
                'missing current_assets or current_liabilities'
                if curr.current_assets is None
                or not curr.current_liabilities
                or prev.current_assets is None
                or not prev.current_liabilities
                else f'{curr.current_assets / curr.current_liabilities:.2f}x vs {prev.current_assets / prev.current_liabilities:.2f}x'
            ),
        },
        {
            'item': 7,
            'name': 'No Share Dilution',
            'pass': shares_curr <= shares_prev if shares_curr is not None and shares_prev is not None else None,
            'reason': (
                'missing shares_outstanding'
                if shares_curr is None or shares_prev is None
                else f'{js_round(shares_curr)} vs {js_round(shares_prev)}'
            ),
        },
        {
            'item': 8,
            'name': 'Delta Gross Margin > 0',
            'pass': (
                curr.gross_profit / curr.revenue > prev.gross_profit / prev.revenue
                if curr.gross_profit is not None
                and curr.revenue
                and curr.revenue > 0
                and prev.gross_profit is not None
                and prev.revenue
                and prev.revenue > 0
                else None
            ),
            'reason': (
                'missing gross_profit or revenue'
                if curr.gross_profit is None or not curr.revenue or prev.gross_profit is None or not prev.revenue
                else f'{(curr.gross_profit / curr.revenue) * 100:.1f}% vs {(prev.gross_profit / prev.revenue) * 100:.1f}%'
            ),
        },
        {
            'item': 9,
            'name': 'Delta Asset Turnover > 0',
            'pass': (
                curr.revenue / curr_ta > prev.revenue / prev_ta
                if curr.revenue is not None and prev.revenue is not None and curr_ta and prev_ta and curr_ta > 0 and prev_ta > 0
                else None
            ),
            'reason': (
                'missing revenue'
                if curr.revenue is None or prev.revenue is None
                else f'{curr.revenue / (curr_ta or 1):.2f}x vs {prev.revenue / (prev_ta or 1):.2f}x'
            ),
        },
    ]


def build_symbol_debug_report(
    symbol: str,
    precomputed_score: Optional[ScoreRecord] = None,
) -> Dict[str, Any]:
    clean_symbol = canonicalize_symbol(symbol)
    company = get_company_by_symbol(clean_symbol) or CompanyRecord(
        symbol=clean_symbol,
        name=clean_symbol,
        sector='Unknown',
    )

    reports = list_reports_by_symbol(clean_symbol)
    prices = get_prices_by_symbol(clean_symbol)
    aspi_prices = get_prices_by_symbol('ASPI')
    benchmark = get_sector_benchmark(company.sector)
    market_benchmark = get_sector_benchmark('__MARKET__')
    announcements = list_announcements_by_symbol(clean_symbol)
    settings = get_settings()
    persisted_score = precomputed_score if precomputed_score is not None else get_score_by_symbol(clean_symbol)

    fresh_score = compute_stock_score(
        ScoringInput(
            company=company,
            reports=reports,
            prices=prices,
            aspiPrices=aspi_prices,
            benchmark=benchmark,
            marketBenchmark=market_benchmark,
            announcements=announcements,
            settings=settings,
        )
    )
    score = persisted_score or fresh_score

    sorted_prices = sorted(prices, key=lambda p: p.date)
    closes = [p.close for p in sorted_prices if math.isfinite(p.close) and p.close > 0]
    latest_close = closes[-1] if closes else None

    bundle = select_scoring_reports(reports)
    latest = bundle.latest_annual_or_ttm
    annuals = bundle.annual_history
    prior_annual = bundle.prior_annual

    shares_used = derive_report_shares(latest) if latest else None
    bvps = latest.total_equity / shares_used if latest and latest.total_equity is not None and shares_used and shares_used > 0 else None
    eps = latest.eps if latest else None
    raw_pe = latest_close / eps if latest_close and eps and eps > 0 else None
    raw_pb = latest_close / bvps if latest_close and bvps and bvps > 0 else None
    graham = graham_number(eps, bvps) if eps and eps > 0 and bvps and bvps > 0 else None
    graham_mos = ((graham - latest_close) / graham) * 100.0 if graham and latest_close and graham > 0 else None

    liab = derive_report_liabilities(latest) if latest else None
    if latest is None:
        ebit = None
    elif latest.ebit is not None:
        ebit = latest.ebit
    elif latest.results_from_operating_activities is not None:
        ebit = latest.results_from_operating_activities
    elif latest.profit_before_tax is not None and latest.interest_expense is not None:
        ebit = latest.profit_before_tax + abs(latest.interest_expense)
    else:
        ebit = latest.profit_before_tax

    altman_val = (
        altman_z_double_prime(
            current_assets=latest.current_assets,
            current_liabilities=latest.current_liabilities,
            retained_earnings=latest.retained_earnings,
            ebit=ebit,
            total_assets=latest.total_assets,
            total_equity=latest.total_equity,
            total_liabilities=liab,
        )
        if latest
        and latest.current_assets is not None
        and latest.current_liabilities is not None
        and latest.retained_earnings is not None
        and ebit is not None
        and latest.total_assets is not None
        and latest.total_equity is not None
        and liab is not None
        else None
    )

    altman_reason: Optional[str] = None
    if altman_val is None:
        if latest is None:
            altman_reason = 'no usable financial report'
        elif is_financial_sector(company.sector):
            altman_reason = 'not applicable for financial sector'
        else:
            altman_reason = 'missing current_assets, current_liabilities, retained_earnings, ebit, or liabilities'

    altman_diag = {
        'z_score': to_fixed(altman_val, 3) if altman_val is not None else None,
        'x1_working_capital_ta': (
            to_fixed((latest.current_assets - latest.current_liabilities) / latest.total_assets, 4)
            if latest and latest.current_assets is not None and latest.current_liabilities is not None and latest.total_assets and latest.total_assets > 0
            else None
        ),
        'x2_retained_earnings_ta': (
            to_fixed(latest.retained_earnings / latest.total_assets, 4)
            if latest and latest.retained_earnings is not None and latest.total_assets and latest.total_assets > 0
            else None
        ),
        'x3_ebit_ta': (
            to_fixed(ebit / latest.total_assets, 4)
            if latest and ebit is not None and latest.total_assets and latest.total_assets > 0
            else None
        ),
        'x4_equity_liab': (
            to_fixed(latest.total_equity / liab, 4)
            if latest and latest.total_equity is not None and liab and liab > 0
            else None
        ),
        'reason': altman_reason,
    }

    has_consec = len(annuals) >= 2 and annuals[0].fiscal_year == annuals[1].fiscal_year + 1
    consec_curr = annuals[0] if has_consec else None
    consec_prev = annuals[1] if has_consec else None
    piotroski_items = _build_piotroski_diagnostics(consec_curr, consec_prev)
    piotroski_res = (
        piotroski_f_score_details(
            {
                'net_profit': consec_curr.net_profit,
                'total_assets': consec_curr.total_assets,
                'operating_cash_flow': consec_curr.operating_cash_flow,
                'long_term_debt': consec_curr.long_term_debt if consec_curr.long_term_debt is not None else consec_curr.non_current_liabilities,
                'current_assets': consec_curr.current_assets,
                'current_liabilities': consec_curr.current_liabilities,
                'shares_outstanding': derive_report_shares(consec_curr),
                'gross_profit': consec_curr.gross_profit,
                'revenue': consec_curr.revenue,
            },
            {
                'net_profit': consec_prev.net_profit,
                'total_assets': consec_prev.total_assets,
                'operating_cash_flow': consec_prev.operating_cash_flow,
                'long_term_debt': consec_prev.long_term_debt if consec_prev.long_term_debt is not None else consec_prev.non_current_liabilities,
                'current_assets': consec_prev.current_assets,
                'current_liabilities': consec_prev.current_liabilities,
                'shares_outstanding': derive_report_shares(consec_prev),
                'gross_profit': consec_prev.gross_profit,
                'revenue': consec_prev.revenue,
            },
        )
        if consec_curr is not None and consec_prev is not None
        else {'score': None, 'passed': 0, 'computable': 0}
    )

    sma50_val = sma(closes, 50)
    sma200_val = sma(closes, 200)
    rsi14_val = rsi(closes, 14)
    macd_val = macd(closes)
    w52 = closes[-252:]
    range52w = (
        ((latest_close - min(w52)) / (max(w52) - min(w52))) * 100.0
        if len(w52) >= 20 and latest_close and max(w52) > min(w52)
        else None
    )
    vols = [float(p.volume) if p.volume is not None else 0.0 for p in sorted_prices]
    avg20 = mean(vols[-20:]) if len(vols) >= 60 else None
    avg60 = mean(vols[-60:]) if len(vols) >= 60 else None
    vol_trend = avg20 / avg60 if avg20 is not None and avg60 is not None and avg60 > 0 else None
    aspi_closes = [p.close for p in sorted(aspi_prices, key=lambda p: p.date) if p.close > 0]
    rel_str = (
        (closes[-1] / closes[-60] - aspi_closes[-1] / aspi_closes[-60]) * 100.0
        if len(aspi_closes) >= 60 and len(closes) >= 60
        else None
    )

    recent90 = sorted_prices[-90:]
    turnovers = [
        t
        for p in recent90
        for t in [p.turnover if p.turnover is not None else (p.volume * p.close if p.volume is not None else None)]
        if t is not None and math.isfinite(t)
    ]
    avg_turnover = mean(turnovers) if turnovers else None
    active_vol_bars = [p for p in recent90 if p.volume is not None]
    days_traded_pct = (
        (sum(1 for p in active_vol_bars if (p.volume or 0) > 0) / len(active_vol_bars)) * 100.0
        if active_vol_bars
        else None
    )
    ann_vol = annualized_volatility(w52)
    mdd = max_drawdown(w52)

    m = score.drivers.metrics
    growth_metrics = score.pillars['growth'].metrics
    metric_diagnostics = [
        {
            'metric': 'pe',
            'pillar': 'valuation',
            'present': m.pe is not None,
            'value': m.pe,
            'reason': (
                None
                if m.pe is not None
                else f'outlier P/E ({raw_pe:.1f}x) excluded'
                if raw_pe is not None
                else (bundle.validation_notes[0] if bundle.validation_notes else 'no usable financial report')
                if not latest
                else 'no price data'
                if not latest_close
                else 'missing or non-positive EPS'
            ),
        },
        {
            'metric': 'pb',
            'pillar': 'valuation',
            'present': m.pb is not None,
            'value': m.pb,
            'reason': (
                None
                if m.pb is not None
                else f'outlier P/B ({raw_pb:.1f}x) excluded'
                if raw_pb is not None
                else 'no usable financial report'
                if not latest
                else 'missing shares_outstanding'
                if not shares_used
                else 'missing or non-positive total_equity'
            ),
        },
        {
            'metric': 'graham_number',
            'pillar': 'valuation',
            'present': graham is not None,
            'value': to_fixed(graham, 2) if graham is not None else None,
            'reason': None if graham is not None else 'requires positive EPS and BVPS',
        },
        {
            'metric': 'dividend_yield',
            'pillar': 'valuation',
            'present': m.dividend_yield is not None,
            'value': m.dividend_yield,
            'reason': None if m.dividend_yield is not None else 'missing dividends_per_share',
        },
        {
            'metric': 'roe',
            'pillar': 'quality',
            'present': m.roe is not None,
            'value': m.roe,
            'reason': (
                None
                if m.roe is not None
                else 'no usable financial report'
                if not latest
                else 'missing net_profit, non-positive total_equity, or outlier |ROE| > 150%'
            ),
        },
        {
            'metric': 'piotroski_f',
            'pillar': 'quality',
            'present': piotroski_res['score'] is not None,
            'value': piotroski_res['score'],
            'reason': (
                None
                if piotroski_res['score'] is not None
                else 'not applicable for financial sector'
                if is_financial_sector(company.sector)
                else 'no consecutive annual reports'
                if not consec_curr
                else f"only {piotroski_res['computable']} of 9 criteria computable (need 6)"
            ),
        },
        {
            'metric': 'altman_z2',
            'pillar': 'quality',
            'present': altman_val is not None,
            'value': to_fixed(altman_val, 2) if altman_val is not None else None,
            'reason': altman_reason,
        },
        {
            'metric': 'revenue_yoy',
            'pillar': 'growth',
            'present': 'revenue_yoy_pct' in growth_metrics,
            'value': growth_metrics.get('revenue_yoy_pct'),
            'reason': (
                None
                if 'revenue_yoy_pct' in growth_metrics
                else 'no prior-year annual report'
                if len(annuals) < 2
                else 'non-consecutive annual reports or missing revenue'
            ),
        },
        {
            'metric': 'cagr_3y',
            'pillar': 'growth',
            'present': 'revenue_cagr_3y_pct' in growth_metrics,
            'value': growth_metrics.get('revenue_cagr_3y_pct'),
            'reason': (
                None
                if 'revenue_cagr_3y_pct' in growth_metrics
                else 'fewer than 4 annual reports'
                if len(annuals) < 4
                else 'non-positive revenue'
            ),
        },
        {
            'metric': 'sma50',
            'pillar': 'momentum',
            'present': sma50_val is not None,
            'value': to_fixed(sma50_val, 2) if sma50_val is not None else None,
            'reason': None if sma50_val is not None else f'only {len(closes)} price bars (need 50)',
        },
        {
            'metric': 'sma200',
            'pillar': 'momentum',
            'present': sma200_val is not None,
            'value': to_fixed(sma200_val, 2) if sma200_val is not None else None,
            'reason': None if sma200_val is not None else f'only {len(closes)} price bars (need 200)',
        },
        {
            'metric': 'rsi14',
            'pillar': 'momentum',
            'present': rsi14_val is not None,
            'value': to_fixed(rsi14_val, 1) if rsi14_val is not None else None,
            'reason': None if rsi14_val is not None else f'only {len(closes)} price bars (need 15)',
        },
        {
            'metric': 'macd',
            'pillar': 'momentum',
            'present': macd_val is not None,
            'value': to_fixed(macd_val['histogram'], 3) if macd_val is not None else None,
            'reason': None if macd_val is not None else f'only {len(closes)} price bars (need 35)',
        },
        {
            'metric': 'avg_daily_turnover',
            'pillar': 'liquidity',
            'present': len(sorted_prices) >= 15 and avg_turnover is not None,
            'value': js_round(avg_turnover) if len(sorted_prices) >= 15 and avg_turnover is not None else None,
            'reason': (
                f'only {len(sorted_prices)} price bars (need 15)'
                if len(sorted_prices) < 15
                else None
                if avg_turnover is not None
                else 'no volume or turnover history in last 90 bars'
            ),
        },
    ]

    return {
        'symbol': clean_symbol,
        'company': {
            'symbol': company.symbol,
            'name': company.name,
            'sector': company.sector,
            'financial_sector': is_financial_sector(company.sector),
        },
        'raw_inputs': {
            'reports_total': len(reports),
            'reports_usable': len(bundle.annual_history) + len(bundle.quarterly_history),
            'level_used': bundle.level_used,
            'is_ttm': bundle.is_ttm,
            'validation_notes': bundle.validation_notes,
            'latest_report': latest.model_dump() if latest else None,
            'prior_annual_report': prior_annual.model_dump() if prior_annual else None,
            'prices_count': len(sorted_prices),
            'first_price_date': sorted_prices[0].date if sorted_prices else None,
            'last_price_date': sorted_prices[-1].date if sorted_prices else None,
            'latest_close': latest_close,
            'aspi_prices_count': len(aspi_prices),
            'announcements_count': len(announcements),
            'sector_benchmark': benchmark.model_dump() if benchmark else None,
            'market_benchmark': market_benchmark.model_dump() if market_benchmark else None,
            'benchmark_basis': score.drivers.benchmark_basis or 'absolute',
            'calibration_basis': score.drivers.calibration_basis or 'fixed',
            'settings': settings.model_dump(),
        },
        'intermediate': {
            'pe': m.pe,
            'pb': m.pb,
            'bvps': to_fixed(bvps, 2) if bvps is not None else None,
            'eps': eps,
            'shares_used': js_round(shares_used) if shares_used is not None else None,
            'graham_number': to_fixed(graham, 2) if graham is not None else None,
            'graham_margin_of_safety_pct': to_fixed(graham_mos, 1) if graham_mos is not None else None,
            'earnings_yield_spread_pct': (
                to_fixed((1.0 / m.pe - settings.risk_free_rate) * 100.0, 2)
                if m.pe and m.pe > 0
                else None
            ),
            'dividend_yield_pct': m.dividend_yield,
            'roe_pct': m.roe,
            'net_margin_pct': m.net_margin,
            'debt_equity': m.debt_equity,
            'interest_coverage': (
                to_fixed(ebit / abs(latest.interest_expense), 2)
                if latest and ebit is not None and latest.interest_expense and abs(latest.interest_expense) > 0
                else None
            ),
            'cfo_to_net_profit': (
                to_fixed(latest.operating_cash_flow / latest.net_profit, 2)
                if latest and latest.operating_cash_flow is not None and latest.net_profit and latest.net_profit > 0
                else None
            ),
            'piotroski_total': piotroski_res['score'],
            'piotroski_computable': piotroski_res['computable'],
            'piotroski_items': piotroski_items,
            'altman': altman_diag,
            'sma50': to_fixed(sma50_val, 2) if sma50_val is not None else None,
            'sma200': to_fixed(sma200_val, 2) if sma200_val is not None else None,
            'rsi14': to_fixed(rsi14_val, 1) if rsi14_val is not None else None,
            'macd': macd_val,
            'range_52w_pct': to_fixed(range52w, 1) if range52w is not None else None,
            'volume_trend_ratio': to_fixed(vol_trend, 2) if vol_trend is not None else None,
            'rel_strength_aspi_pct': to_fixed(rel_str, 1) if rel_str is not None else None,
            'avg_daily_turnover': js_round(avg_turnover) if avg_turnover is not None else None,
            'days_traded_pct': to_fixed(days_traded_pct, 1) if days_traded_pct is not None else None,
            'annualized_volatility_pct': to_fixed(ann_vol * 100.0, 1) if ann_vol is not None else None,
            'max_drawdown_1y_pct': to_fixed(mdd * 100.0, 1) if mdd is not None else None,
        },
        'metric_diagnostics': metric_diagnostics,
        'pillar_scores': {k: v.model_dump() for k, v in score.pillars.items()},
        'pillar_roles': {
            'valuation': 'fundamental',
            'quality': 'fundamental',
            'growth': 'fundamental',
            'momentum': 'market',
            'liquidity': 'risk_modifier',
        },
        'weights_applied': {
            'valuation': score.pillars['valuation'].effective_weight,
            'quality': score.pillars['quality'].effective_weight,
            'growth': score.pillars['growth'].effective_weight,
            'momentum': score.pillars['momentum'].effective_weight,
            'liquidity': 0,
        },
        'liquidity_penalty': score.drivers.liquidity_penalty or 0,
        'rating_eligible': (
            score.drivers.rating_eligible
            if score.drivers.rating_eligible is not None
            else score.rating != 'Insufficient data'
        ),
        'ineligibility_reason': score.drivers.ineligibility_reason,
        'technical_only': score.drivers.technical_only or False,
        'momentum_label': score.drivers.momentum_label,
        'composite': score.composite,
        'pre_override_rating': score.drivers.pre_override_rating or score.rating,
        'post_override_rating': score.rating,
        'overrides_fired': score.drivers.overrides,
        'flags': score.flags,
        'confidence': score.confidence,
    }


def run_universe_audit() -> Dict[str, Any]:
    companies = list_companies()
    settings = get_settings()
    aspi_prices = get_prices_by_symbol('ASPI')
    market_benchmark = get_sector_benchmark('__MARKET__')

    raw_scores: List[ScoreRecord] = []
    for c in companies:
        raw_scores.append(
            compute_stock_score(
                ScoringInput(
                    company=c,
                    reports=list_reports_by_symbol(c.symbol),
                    prices=get_prices_by_symbol(c.symbol),
                    aspiPrices=aspi_prices,
                    benchmark=get_sector_benchmark(c.sector),
                    marketBenchmark=market_benchmark,
                    announcements=list_announcements_by_symbol(c.symbol),
                    settings=settings,
                )
            )
        )

    calibrated_scores, calibration = calibrate_universe_ratings(raw_scores)
    calibrated_map = {s.symbol: s for s in calibrated_scores}
    stored_calibration = get_calibration() or calibration

    rating_dist: Dict[str, int] = {
        'Strong Buy': 0,
        'Buy': 0,
        'Hold': 0,
        'Sell': 0,
        'Strong Sell': 0,
        'Insufficient data': 0,
    }
    pillar_keys: List[PillarKey] = ['valuation', 'quality', 'growth', 'momentum', 'liquidity']
    pillar_values: Dict[str, List[float]] = {k: [] for k in pillar_keys}
    pillar_coverages: Dict[str, List[float]] = {k: [] for k in pillar_keys}
    pillar_skipped: Dict[str, int] = {k: 0 for k in pillar_keys}

    metric_null_counts: Dict[str, int] = {}
    eligible_count = 0
    technical_only_count = 0
    ineligible_no_reports = 0
    liquidity_penalties: List[float] = []
    suspicious: List[Dict[str, Any]] = []

    for c in companies:
        dbg = build_symbol_debug_report(c.symbol, calibrated_map.get(c.symbol))
        r_key = dbg['post_override_rating']
        rating_dist[r_key] = rating_dist.get(r_key, 0) + 1
        if dbg['rating_eligible']:
            eligible_count += 1
        if dbg['technical_only']:
            technical_only_count += 1
        if not dbg['rating_eligible'] and dbg['raw_inputs']['reports_total'] == 0:
            ineligible_no_reports += 1
        liquidity_penalties.append(float(dbg['liquidity_penalty']))

        for k in pillar_keys:
            p = dbg['pillar_scores'][k]
            pillar_coverages[k].append(float(p.get('coverage') or 0))
            if p.get('score') is None:
                pillar_skipped[k] += 1
            else:
                pillar_values[k].append(float(p['score']))

        for m in dbg['metric_diagnostics']:
            if not m['present']:
                metric_null_counts[m['metric']] = metric_null_counts.get(m['metric'], 0) + 1

        reasons: List[str] = []
        if dbg['composite'] in (0, 100):
            reasons.append(f"composite={dbg['composite']}")
        non_null_ps = [
            dbg['pillar_scores'][k]['score']
            for k in ('valuation', 'quality', 'growth', 'momentum')
            if dbg['pillar_scores'][k]['score'] is not None
        ]
        if len(non_null_ps) >= 2 and len(set(non_null_ps)) == 1:
            reasons.append(f'all_pillars_equal={non_null_ps[0]}')
        inter = dbg['intermediate']
        if inter['pe'] is not None and (inter['pe'] > 200 or inter['pe'] < 0):
            reasons.append(f"extreme_pe={inter['pe']}")
        if inter['pb'] is not None and (inter['pb'] > 30 or inter['pb'] < 0):
            reasons.append(f"extreme_pb={inter['pb']}")
        if inter['roe_pct'] is not None and abs(inter['roe_pct']) > 150:
            reasons.append(f"extreme_roe={inter['roe_pct']}%")
        if reasons:
            suspicious.append(
                {
                    'symbol': c.symbol,
                    'sector': c.sector,
                    'reasons': reasons,
                    'composite': dbg['composite'],
                    'rating': dbg['post_override_rating'],
                    'pe': inter['pe'],
                    'pb': inter['pb'],
                    'roe': inter['roe_pct'],
                }
            )

    def calc_stats(vals: List[float], covs: List[float]) -> Dict[str, Any]:
        avg_cov = to_fixed((sum(covs) / len(covs)) * 100.0, 1) if covs else 0.0
        if not vals:
            return {'min': None, 'median': None, 'max': None, 'count': 0, 'avg_coverage_pct': avg_cov}
        s = sorted(vals)
        mid = len(s) // 2
        med = (s[mid - 1] + s[mid]) / 2.0 if len(s) % 2 == 0 else s[mid]
        return {
            'min': s[0],
            'median': to_fixed(med, 1),
            'max': s[-1],
            'count': len(s),
            'avg_coverage_pct': avg_cov,
        }

    total = len(companies)
    null_rates = {
        metric: {
            'null_count': count,
            'null_pct': to_fixed((count / total) * 100.0, 1) if total > 0 else 0.0,
        }
        for metric, count in metric_null_counts.items()
    }

    return {
        'total_companies': total,
        'rating_eligible_count': eligible_count,
        'technical_only_count': technical_only_count,
        'insufficient_data_count': rating_dist.get('Insufficient data', 0),
        'no_reports_count': ineligible_no_reports,
        'calibration': stored_calibration.model_dump(),
        'rating_distribution': rating_dist,
        'pillar_roles': {
            'valuation': 'fundamental',
            'quality': 'fundamental',
            'growth': 'fundamental',
            'momentum': 'market',
            'liquidity': 'risk_modifier (0 to -15 pt penalty)',
        },
        'pillar_stats': {k: calc_stats(pillar_values[k], pillar_coverages[k]) for k in pillar_keys},
        'liquidity_penalty_stats': calc_stats(liquidity_penalties, []),
        'pillar_skipped_counts': pillar_skipped,
        'metric_null_rates': null_rates,
        'suspicious_top_20': suspicious[:20],
    }
