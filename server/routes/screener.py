import asyncio
import math
from typing import Any, Dict, List, Optional, Union
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from ..services.ops_jobs import start_ops_job
from ..db.calibration import get_calibration
from ..db.companies import list_companies
from ..db.pipelines import (
    apply_valuation_and_core_guards,
    compute_fair_value_and_risk,
    compute_institutional_factors,
    compute_tv_preview_scores,
    get_latest_technical_signals_map,
    get_latest_usable_reports_map,
    get_merged_fundamentals_map,
    get_technical_signals_pair_map,
)
from ..db.prices import get_latest_price
from ..db.scores import list_all_scores
from ..db.sector_benchmarks import list_sector_benchmarks
from ..db.settings import get_settings
from ..extraction.qualitative_scanner import list_latest_qualitative_summary_map
from ..services.benchmarks import recompute_sector_benchmarks
from ..services.calibration import apply_institutional_rating_gates
from ..services.cse_client import OfflineModeError, sync_daily_prices_for_all_companies
from ..services.macro_regime import (
    compute_symbol_macro_impact,
    get_current_macro_regime,
    normalize_sector,
)
from ..services.portfolio_optimizer import evaluate_optimizer_eligibility
from ..services.recompute import get_recompute_status, recompute_all_scores
from ..services.symbols import is_equity_symbol
from ..services.tech_confluence import compute_tech_confluence
from ..services.trader_radar import compute_net_rr_block_reason, compute_reference_trade_levels, score_to_radar_dict

router = APIRouter(prefix='/api/screener')


def _r2(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return round(f, 2) if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


@router.get('')
async def get_screener(
    rating: Optional[str] = Query(default=None),
    sector: Optional[str] = Query(default=None),
    minScore: Optional[float] = Query(default=None),
    hideIlliquid: Optional[str] = Query(default=None),
    hideLowConfidence: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    playbook: Optional[str] = Query(default=None),
    actionStatus: Optional[str] = Query(default=None),
    sortBy: Optional[str] = Query(default='composite'),
    sortDir: Optional[str] = Query(default='desc'),
):
    companies = [c for c in list_companies() if is_equity_symbol(c.symbol)]
    scores = list_all_scores()
    benchmarks = list_sector_benchmarks()
    calibration = get_calibration()

    if not scores and companies:
        recompute_all_scores()
        scores = list_all_scores()
        calibration = get_calibration()

    score_map = {s.symbol: s for s in scores}
    tv_map = get_merged_fundamentals_map()
    tech_pair_map = get_technical_signals_pair_map()
    report_map = get_latest_usable_reports_map()
    rows: List[Dict[str, Any]] = []
    qual_map = list_latest_qualitative_summary_map()
    macro_snap = get_current_macro_regime()
    app_settings = get_settings()
    for c in companies:
        score = score_map.get(c.symbol)
        tv = tv_map.get(c.symbol, {})
        tech_pair = tech_pair_map.get(c.symbol)
        tech_sig = tech_pair[0] if tech_pair else None
        prev_tech_sig = tech_pair[1] if tech_pair else None
        rep = report_map.get(c.symbol)
        latest_price = get_latest_price(c.symbol)
        illiquid = ('Illiquid' in score.flags) if score else False
        rating_eligible = (
            score.drivers.rating_eligible
            if score and score.drivers.rating_eligible is not None
            else (score is not None and score.rating != 'Insufficient data')
        )
        mom_score = score.pillars['momentum'].score if score and 'momentum' in score.pillars else None
        mom_metrics = dict(score.pillars['momentum'].metrics) if score and 'momentum' in score.pillars else {}
        liquidity_penalty = (score.drivers.liquidity_penalty or 0) if score else 0
        db_metrics = score.drivers.metrics.model_dump() if score else {}
        merged_mom_metrics = {**db_metrics, **mom_metrics}
        tech_conf = compute_tech_confluence(
            tech_sig=tech_sig,
            prev_tech_sig=prev_tech_sig,
            momentum_metrics=merged_mom_metrics,
            price=latest_price.close if latest_price else None,
        )
        canon_sector = normalize_sector(c.sector)
        db_flags = score.flags if score else []
        factors = compute_institutional_factors(
            tv=tv,
            sector=canon_sector,
            mom_score=mom_score,
            liquidity_penalty=float(liquidity_penalty),
            db_metrics=db_metrics,
            db_flags=db_flags,
            tech_sig=tech_sig,
            rating_eligible=bool(rating_eligible),
        )
        tv_preview = compute_tv_preview_scores(
            tv=tv,
            sector=canon_sector,
            mom_score=mom_score,
            liquidity_penalty=float(liquidity_penalty),
            tech_sig=tech_sig,
            risk_flags=factors['risk_flags'],
        )
        qual_sum = qual_map.get(c.symbol)
        fv = compute_fair_value_and_risk(
            price=latest_price.close if latest_price else None,
            sector=canon_sector,
            db_metrics=db_metrics,
            report=rep,
            tv=tv,
            tech_sig=tech_sig,
            qual_summary=qual_sum,
            symbol=c.symbol,
            risk_free_rate=app_settings.risk_free_rate,
            market_risk_premium=app_settings.market_risk_premium,
        )
        data_source = (
            score.data_source
            if score and score.data_source
            else ('db' if rating_eligible and score else 'none')
        )
        eff_rating = score.rating if rating_eligible and score else 'Insufficient data'
        eff_safety = (score.safety_tier or score.drivers.safety_grade) if score else None
        eff_flags = list(score.flags) if score else []
        val_guard_reason = fv.get('valuation_guard_reason')
        m_score, m_stance, m_ret_adj, m_drivers = compute_symbol_macro_impact(
            sector=canon_sector,
            macro_snap=macro_snap,
            db_metrics=db_metrics,
            green_flags=score.drivers.green_flags if score else [],
            mos_pct=fv.get('margin_of_safety_pct'),
        )
        rating_note: Optional[str] = score.rating_note if score else None
        if rating_eligible and score:
            scored_pillars = [
                k
                for k, p in score.pillars.items()
                if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
            ]
            if score.data_source is None:
                eff_rating, eff_safety, eff_flags, val_guard_reason = apply_valuation_and_core_guards(
                    rating=eff_rating,
                    safety_grade=eff_safety,
                    flags=eff_flags,
                    fv=fv,
                    db_metrics=db_metrics,
                    confidence=score.confidence,
                    scored_pillars=scored_pillars,
                )
                val_s = score.pillars['valuation'].score if 'valuation' in score.pillars else None
                qual_s = score.pillars['quality'].score if 'quality' in score.pillars else None
                eff_rating, rating_note = apply_institutional_rating_gates(
                    composite=score.composite,
                    rating_eligible=True,
                    data_source=data_source,
                    confidence=score.confidence,
                    safety_tier=eff_safety,
                    valuation_score=val_s,
                    quality_score=qual_s,
                    momentum_score=mom_score,
                    mos_pct=fv.get('margin_of_safety_pct'),
                    macro_impact_score=m_score,
                    macro_stance=m_stance,
                    flags=eff_flags,
                    red_flags=list(score.drivers.red_flags),
                    scored_pillars=scored_pillars,
                )
        rating_cap_reason: Optional[str] = rating_note or val_guard_reason
        if not rating_cap_reason and score and score.drivers.overrides:
            cap_notes = [o for o in score.drivers.overrides if 'capped' in o.lower() or 'cap active' in o.lower()]
            if cap_notes:
                rating_cap_reason = cap_notes[0]
        technical_only = (
            score.drivers.technical_only
            if score and score.drivers.technical_only is not None
            else (not rating_eligible and mom_score is not None)
        )
        default_reason = 'no reports, no price history' if latest_price is None else 'no reports'
        opt_elig = evaluate_optimizer_eligibility(score)
        rows.append(
            {
                'symbol': c.symbol,
                'name': c.name,
                'sector': canon_sector,
                'data_source': data_source,
                'price': latest_price.close if latest_price else None,
                'price_date': latest_price.date if latest_price else None,
                'composite': score.composite if rating_eligible and score else None,
                'base_composite': _r2(score.base_composite) if score else None,
                'rating': eff_rating,
                'base_rating': score.base_rating if score else None,
                'rating_note': rating_cap_reason,
                'rating_eligible': bool(rating_eligible),
                'ineligibility_reason': (
                    None
                    if rating_eligible
                    else (score.drivers.ineligibility_reason if score and score.drivers.ineligibility_reason else default_reason)
                ),
                'technical_only': bool(technical_only),
                'momentum_label': score.drivers.momentum_label if score else None,
                'tech_score': tech_conf['tech_score'],
                'tech_signal': tech_conf['tech_signal'],
                'tech_tags': tech_conf['tech_tags'],
                'tech_breakdown': tech_conf['tech_breakdown'],
                'liquidity_penalty': (score.drivers.liquidity_penalty or 0) if score else 0,
                'confidence': score.confidence if score else 'Low',
                'pillars': {k: v.model_dump() for k, v in score.pillars.items()} if score else None,
                'pe': _r2(score.drivers.metrics.pe) if score else None,
                'pb': _r2(score.drivers.metrics.pb) if score else None,
                'parent_pb': _r2(score.drivers.metrics.parent_pb) if score else None,
                'roe': _r2(score.drivers.metrics.roe) if score else None,
                'debt_equity': _r2(
                    score.drivers.metrics.debt_equity
                    if score and score.drivers.metrics.debt_equity is not None
                    else tv.get('tv_debt_to_equity')
                ),
                'dividend_yield': _r2(score.drivers.metrics.dividend_yield) if score else None,
                'roic': _r2(score.drivers.metrics.roic) if score else None,
                'roce': _r2(score.drivers.metrics.roce) if score else None,
                'ev_ebit': _r2(score.drivers.metrics.ev_ebit) if score else None,
                'ev_ebitda': _r2(score.drivers.metrics.ev_ebitda) if score else None,
                'fcf_yield': _r2(score.drivers.metrics.fcf_yield) if score else None,
                'altman_z2': score.drivers.metrics.altman_z2 if score else None,
                'piotroski_f': score.drivers.metrics.piotroski_f if score else None,
                'interest_coverage': score.drivers.metrics.interest_coverage if score else None,
                'net_debt_ebitda': score.drivers.metrics.net_debt_ebitda if score else None,
                'cash_conversion': score.drivers.metrics.cash_conversion if score else None,
                'sloan_accrual': score.drivers.metrics.sloan_accrual if score else None,
                'paper_profit_ratio': score.drivers.metrics.paper_profit_ratio if score else None,
                'safety_grade': eff_safety,
                'safety_tier': eff_safety,
                'red_flags': score.drivers.red_flags if score else [],
                'green_flags': score.drivers.green_flags if score else [],
                'sector_model': score.drivers.sector_model if score else None,
                'sector_benchmark_note': score.drivers.sector_benchmark_note if score else None,
                'cross_check_warning': score.drivers.cross_check_warning if score else None,
                'stale_filing_warning': score.drivers.stale_filing_warning if score else None,
                'extraction_method': score.drivers.extraction_method if score else None,
                'report_period_used': score.report_period_used if score else None,
                'tv_pe_ttm': tv.get('tv_pe_ttm'),
                'tv_pb_fq': tv.get('tv_pb_fq'),
                'tv_roe': tv.get('tv_roe'),
                'tv_debt_to_equity': tv.get('tv_debt_to_equity'),
                'tv_div_yield': tv.get('tv_div_yield'),
                'tv_val': tv_preview['tv_val'],
                'tv_qual': tv_preview['tv_qual'],
                'tv_grw': tv_preview['tv_grw'],
                'tv_score': tv_preview['tv_score'],
                'tv_rating': tv_preview['tv_rating'],
                'conviction': factors['conviction'],
                'risk_flags': factors['risk_flags'],
                'factor_breakdown': {
                    'magic_value': factors['magic_value'],
                    'capital_efficiency': factors['capital_efficiency'],
                    'solvency': factors['solvency'],
                    'trend': factors['trend'],
                },
                'fair_value': _r2(score.fair_value if (score and score.fair_value is not None) else fv['fair_value']),
                'fair_value_source': fv['fair_value_source'],
                'margin_of_safety_pct': _r2(score.mos_pct if (score and score.mos_pct is not None) else fv['margin_of_safety_pct']),
                'upside_pct': _r2(
                    (((score.fair_value - latest_price.close) / latest_price.close) * 100.0)
                    if (score and score.fair_value is not None and latest_price and latest_price.close and latest_price.close > 0)
                    else fv['upside_pct']
                ),
                'valuation_status': fv['valuation_status'],
                'valuation_models': fv['valuation_models'],
                'stop_loss_atr': fv['stop_loss_atr'],
                'risk_per_share': fv['risk_per_share'],
                'atr_14': fv['atr_14'],
                'illiquid': illiquid,
                'flags': eff_flags,
                'computed_at': score.computed_at if score else None,
                'overall_risk_level': (qual_sum or {}).get('overall_risk_level'),
                'red_flag_count': (qual_sum or {}).get('red_flag_count', 0),
                'has_material_one_off': bool((qual_sum or {}).get('has_material_one_off')),
                'qual_summary_short': (qual_sum or {}).get('summary_short'),
                'qual_red_flags': (qual_sum or {}).get('red_flags') or [],
                'qual_catalysts': (qual_sum or {}).get('catalysts') or [],
                'qual_one_off_items': (qual_sum or {}).get('one_off_items') or [],
                'qual_total_one_off_net_lkr': _r2((qual_sum or {}).get('total_one_off_net_lkr')),
                'qual_provider_model': (qual_sum or {}).get('provider_model'),
                'qual_scanned_at': (qual_sum or {}).get('scanned_at'),
                'base_mos_pct': _r2(score.base_mos_pct) if score else None,
                'used_core_earnings': bool(fv.get('used_core_earnings')),
                'core_pe': fv.get('core_pe'),
                'valuation_confidence': fv.get('valuation_confidence'),
                'valuation_guard_reason': val_guard_reason,
                'rating_cap_reason': rating_cap_reason,
                'valuation_method_label': fv.get('valuation_method_label'),
                'non_voting_discount_applied': bool(fv.get('non_voting_discount_applied')),
                'macro_impact_score': _r2(score.macro_impact_score if (score and score.macro_impact_score is not None) else m_score),
                'macro_stance': (score.macro_stance if (score and score.macro_stance) else m_stance),
                'macro_return_adj_pct': _r2(score.macro_return_shift_pct if (score and score.macro_return_shift_pct is not None) else m_ret_adj),
                'macro_drivers': (score.macro_drivers if (score and score.macro_drivers) else m_drivers),
                'macro_regime_version': score.macro_regime_version if score else None,
                'macro_regime_stale': bool(
                    score is not None and score.macro_regime_version != macro_snap.get('macro_regime_version')
                ),
                'macro_coverage': score.macro_coverage if (score and score.macro_coverage is not None) else None,
                'macro_adjustment_pts': _r2(score.macro_adjustment_pts) if score else None,
                'macro_return_shift_pct': _r2(score.macro_return_shift_pct if (score and score.macro_return_shift_pct is not None) else m_ret_adj),
                'macro_price_bear': _r2(score.macro_price_bear) if score else None,
                'macro_price_base': _r2(score.macro_price_base) if score else None,
                'macro_price_bull': _r2(score.macro_price_bull) if score else None,
                'macro_upside_pct': _r2(score.macro_upside_pct) if score else None,
                'macro_downside_pct': _r2(score.macro_downside_pct) if score else None,
                'macro_downside_risk_pct': _r2(score.macro_downside_risk_pct) if score else None,
                'macro_risk_level': score.macro_risk_level if score else None,
                'macro_risk_reward_ratio': _r2(score.macro_risk_reward_ratio) if score else None,
                # Additive Phase 1-7 Institutional & Longitudinal fields (single source of truth from scores.drivers_json)
                'investor_conviction_score': _r2(score.drivers.investor_conviction_score) if score else None,
                'trader_setup_score': _r2(score.drivers.trader_setup_score) if score else None,
                'timeline_tier': score.drivers.timeline_tier if score else None,
                'revenue_cagr_5y': score.drivers.revenue_cagr_5y if score else None,
                'ccr_5y_cum': score.drivers.ccr_5y_cum if score else None,
                'crisis_survival_score': score.drivers.crisis_survival_score if score else None,
                'dividend_years_paid_5y': score.drivers.dividend_years_paid_5y if score else None,
                'dividend_aristocrat': bool(score.drivers.dividend_aristocrat) if score else False,
                'q_np_yoy_pct': score.drivers.q_np_yoy_pct if score else None,
                'quarterly_deterioration_flag': bool(score.drivers.quarterly_deterioration_flag) if score else False,
                'beneish_flag': bool(score.drivers.beneish_flag) if score else False,
                'value_trap_flag': bool(score.drivers.value_trap_flag) if score else False,
                'bank_justified_pb': score.drivers.bank_justified_pb if score else None,
                'cost_of_equity': score.drivers.cost_of_equity if score else None,
                'zero_vol_ratio_60d': score.drivers.zero_vol_ratio_60d if score else None,
                'ivol_annualized': score.drivers.ivol_annualized if score else None,
                'optimizer_eligible': opt_elig['optimizer_eligible'],
                'optimizer_exclusion_reason': opt_elig['optimizer_exclusion_reason'],
                'net_rr_block_reason': compute_net_rr_block_reason(score, latest_price.close if latest_price else None),
                **compute_reference_trade_levels(score, latest_price.close if latest_price else None),
                'drivers_json': score.drivers.model_dump() if score else None,
                'avg_daily_turnover': _r2(score.drivers.metrics.avg_daily_turnover) if score else None,
                'tech': (
                    {
                        'ema_9': _r2(tech_sig.get('ema_9')),
                        'ema_21': _r2(tech_sig.get('ema_21')),
                        'ema_50': _r2(tech_sig.get('ema_50')),
                        'ema_200': _r2(tech_sig.get('ema_200')),
                        'rsi_14': _r2(tech_sig.get('rsi_14')),
                        'atr_14': _r2(tech_sig.get('atr_14')),
                        'macd_hist': _r2(tech_sig.get('macd_hist')),
                        'bb_lower': _r2(tech_sig.get('bb_lower')),
                        'bb_upper': _r2(tech_sig.get('bb_upper')),
                    }
                    if tech_sig
                    else None
                ),
                **score_to_radar_dict(score),
            }
        )

    sectors = sorted({normalize_sector(c.sector) for c in companies if c.sector})

    filtered = rows
    if rating and rating != 'ALL':
        if rating == 'Technical only':
            filtered = [r for r in filtered if r['technical_only']]
        else:
            filtered = [r for r in filtered if r['rating'] == rating]
    if sector and sector != 'ALL':
        filtered = [r for r in filtered if r['sector'] == sector]
    if minScore is not None and math.isfinite(minScore):
        filtered = [r for r in filtered if (r['composite'] if r['composite'] is not None else -1) >= minScore]
    if hideIlliquid == 'true':
        filtered = [r for r in filtered if not r['illiquid']]
    if hideLowConfidence == 'true':
        filtered = [r for r in filtered if r['confidence'] != 'Low']
    if search and search.strip():
        term = search.strip().lower()
        filtered = [
            r
            for r in filtered
            if term in r['symbol'].lower() or term in r['name'].lower() or term in r['sector'].lower()
        ]
    if isinstance(playbook, str) and playbook and playbook != 'ALL':
        filtered = [r for r in filtered if playbook in (r.get('playbooks') or [])]
    if isinstance(actionStatus, str) and actionStatus and actionStatus != 'ALL':
        filtered = [r for r in filtered if r.get('action_status') == actionStatus]

    reverse = sortDir != 'asc'
    sort_key = sortBy or 'composite'

    _rating_rank = {
        'Strong Buy': 5,
        'Buy': 4,
        'Hold': 3,
        'Sell': 2,
        'Strong Sell': 1,
        'Insufficient data': 0,
    }

    def key_fn(item: Dict[str, Any]) -> Any:
        if sort_key == 'actionable':
            return (
                _rating_rank.get(str(item.get('rating')), 0),
                float(item['investor_conviction_score']) if item.get('investor_conviction_score') is not None else -1.0,
                float(item['composite']) if item['composite'] is not None else -1.0,
            )
        if sort_key == 'investor_conviction':
            return float(item['investor_conviction_score']) if item.get('investor_conviction_score') is not None else -1.0
        if sort_key == 'trader_setup':
            return float(item['trader_setup_score']) if item.get('trader_setup_score') is not None else -1.0
        if sort_key == 'symbol':
            return str(item['symbol'])
        if sort_key == 'sector':
            return str(item['sector'])
        if sort_key == 'price':
            return float(item['price']) if item['price'] is not None else -1.0
        if sort_key == 'pe':
            return float(item['pe']) if item['pe'] is not None else 999999.0
        if sort_key == 'pb':
            return float(item['pb']) if item['pb'] is not None else 999999.0
        if sort_key == 'dividend_yield':
            return float(item['dividend_yield']) if item['dividend_yield'] is not None else -1.0
        if sort_key == 'fair_value':
            return float(item['fair_value']) if item['fair_value'] is not None else -1.0
        if sort_key == 'margin_of_safety_pct':
            return float(item['margin_of_safety_pct']) if item['margin_of_safety_pct'] is not None else -999999.0
        if sort_key == 'macro_impact_score':
            return float(item['macro_impact_score']) if item.get('macro_impact_score') is not None else -999.0
        if sort_key == 'net_rr_ratio':
            return float(item['net_rr_ratio']) if item.get('net_rr_ratio') is not None else -1.0
        if sort_key == 'rs_rating':
            return float(item['rs_rating']) if item.get('rs_rating') is not None else -1.0
        return float(item['composite']) if item['composite'] is not None else -1.0

    filtered.sort(key=key_fn, reverse=reverse)

    active_ver = macro_snap.get('macro_regime_version')
    stale_macro_rows_count = sum(1 for r in rows if r.get('macro_regime_stale'))

    return {
        'items': filtered,
        'sectors': sectors,
        'benchmarks': [b.model_dump() for b in benchmarks if b.sector != '__MARKET__'],
        'calibration': calibration.model_dump() if calibration else None,
        'macro_context': {
            'regime_label': macro_snap.get('regime_label'),
            'overall_macro_score': macro_snap.get('overall_macro_score'),
            'volatility_multiplier': macro_snap.get('volatility_multiplier'),
            'as_of_date': macro_snap.get('as_of_date'),
            'source': macro_snap.get('source'),
            'macro_regime_version': active_ver,
            'macro_coverage': macro_snap.get('macro_coverage'),
            'stale_macro_rows_count': stale_macro_rows_count,
            'top10_macro': macro_snap.get('top10_macro'),
            'interactions': macro_snap.get('interactions'),
            'sector_macro_impacts': macro_snap.get('sector_macro_impacts'),
            'calibration_meta': macro_snap.get('calibration_meta'),
            'active_event_overlays': macro_snap.get('active_event_overlays') or [],
        },
    }


@router.post('/sync')
async def screener_sync(background: bool = False):
    try:
        from ..services.cse_client import ensure_online_mode
        ensure_online_mode()
    except OfflineModeError as err:
        return JSONResponse(status_code=400, content={'error': str(err)})

    async def _do_sync():
        result = await sync_daily_prices_for_all_companies()
        try:
            from scripts.technical_analysis import refresh_stale_technical_signals
            await asyncio.to_thread(refresh_stale_technical_signals)
        except Exception:
            pass
        try:
            from ..services.sync_scheduler import notify_data_updated
            notify_data_updated('screener_sync')
        except Exception:
            pass
        return {'success': True, **result}

    if background:
        started, job = start_ops_job('sync_prices', 'Sync CSE Prices', _do_sync, is_async_fn=True, stage='Fetching CSE prices')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'sync_prices', 'job': job})

    try:
        return await _do_sync()
    except OfflineModeError as err:
        return JSONResponse(status_code=400, content={'error': str(err)})


@router.post('/recompute-all')
async def screener_recompute_all(background: bool = False):
    def _do_recompute():
        recompute_sector_benchmarks()
        result = recompute_all_scores()
        try:
            from ..services.sync_scheduler import notify_data_updated
            notify_data_updated('recompute')
        except Exception:
            pass
        return {
            'success': True,
            'count': result['count'],
            'failed': result['failed'],
            'calibration': result['calibration'].model_dump(),
            'status': get_recompute_status(),
            'message': f"Recomputed {result['count']} scores ({result['failed']} failed).",
        }

    if background:
        started, job = start_ops_job('recompute_all', 'Recompute All Scores', _do_recompute, stage='Recomputing benchmarks & scores')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'recompute_all', 'job': job})

    return await asyncio.to_thread(_do_recompute)


@router.get('/recompute-status')
async def screener_recompute_status():
    return get_recompute_status()
