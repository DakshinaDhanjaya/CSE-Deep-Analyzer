from typing import List, Optional
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from ..db.calibration import get_calibration
from ..db.companies import get_company_by_symbol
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
from ..services.tech_confluence import compute_tech_confluence
from ..extraction.qualitative_scanner import list_latest_qualitative_summary_map
from ..db.prices import get_latest_price, get_prices_by_symbol
from ..db.reports import count_reports_needing_unit_confirmation, list_reports_by_symbol
from ..db.scores import get_score_by_symbol
from ..db.sector_benchmarks import get_sector_benchmark
from ..db.settings import get_settings
from ..models import CompanyRecord
from ..services.announcements_sync import sync_all_announcements, sync_and_classify_announcements
from ..services.calibration import FIXED_RATING_CUTOFFS, apply_institutional_rating_gates, empty_distribution
from ..services.cse_client import get_company_chart_data, get_company_info_summary
from ..services.diagnostics import build_symbol_debug_report
from ..services.explain import explain_score_locally
from ..services.macro_regime import (
    compute_stock_macro_price_band,
    compute_symbol_macro_impact,
    get_current_macro_regime,
    normalize_sector,
)
from ..services.ops_jobs import start_ops_job
from ..services.recompute import get_recompute_status, recompute_score_for_symbol
from ..services.portfolio_optimizer import evaluate_optimizer_eligibility
from ..services.symbols import canonicalize_symbol
from ..services.trader_radar import compute_net_rr_block_reason, score_to_radar_dict

router = APIRouter(prefix='/api/signals')
announcements_router = APIRouter(prefix='/api/announcements')


class SyncAnnouncementsPayload(BaseModel):
    model_config = ConfigDict(extra='ignore')
    limit_per_symbol: int = 15
    symbols: Optional[List[str]] = None


@announcements_router.post('/sync-all')
async def announcements_sync_all(
    payload: Optional[SyncAnnouncementsPayload] = Body(default=None),
    background: bool = False,
):
    limit = max(1, min(50, int((payload.limit_per_symbol if payload else 15) or 15)))
    symbols = payload.symbols if payload else None

    async def _do_ann_sync():
        result = await sync_all_announcements(limit_per_symbol=limit, symbols=symbols)
        return {'success': True, **result}

    if background:
        started, job = start_ops_job('sync_announcements', 'Sync Announcements', _do_ann_sync, is_async_fn=True, stage='Fetching CSE announcements')
        return JSONResponse(status_code=202, content={'started': started, 'already_running': not started, 'job_key': 'sync_announcements', 'job': job})

    return await _do_ann_sync()


@router.get('/debug')
async def signals_debug():
    calibration = get_calibration()
    needs_unit = count_reports_needing_unit_confirmation()
    return {
        'active_basis': calibration.active_basis if calibration else 'fixed',
        'cutoffs': calibration.cutoffs.model_dump() if calibration else FIXED_RATING_CUTOFFS.model_dump(),
        'distribution': calibration.distribution if calibration else empty_distribution(),
        'computed_at': calibration.computed_at if calibration else None,
        'needs_unit_confirmation_count': needs_unit,
        'recompute_status': get_recompute_status(),
    }


@router.get('/{symbol}/debug')
async def signal_symbol_debug(symbol: str):
    clean = canonicalize_symbol(symbol)
    return build_symbol_debug_report(clean)


@router.get('/{symbol}')
async def get_signal(symbol: str):
    clean = canonicalize_symbol(symbol)
    stale = False

    if not get_prices_by_symbol(clean, 1):
        try:
            info = await get_company_info_summary(clean)
            if info.get('stale'):
                stale = True
        except Exception:
            stale = True
        try:
            chart = await get_company_chart_data(clean)
            if chart.get('stale'):
                stale = True
        except Exception:
            stale = True

    announcements = await sync_and_classify_announcements(clean)
    score = get_score_by_symbol(clean)
    if score is None:
        score = recompute_score_for_symbol(clean)

    company = get_company_by_symbol(clean)
    reports = list_reports_by_symbol(clean)
    calibration = get_calibration()
    benchmark = get_sector_benchmark(company.sector) if company else None

    tv = get_merged_fundamentals_map().get(clean, {})
    tech_pair = get_technical_signals_pair_map().get(clean)
    tech_sig = tech_pair[0] if tech_pair else get_latest_technical_signals_map().get(clean)
    prev_tech_sig = tech_pair[1] if tech_pair else None
    usable_report = get_latest_usable_reports_map().get(clean)
    latest_px = get_latest_price(clean)
    mom_score = score.pillars['momentum'].score if score and 'momentum' in score.pillars else None
    mom_metrics = dict(score.pillars['momentum'].metrics) if score and 'momentum' in score.pillars else {}
    liquidity_penalty = float((score.drivers.liquidity_penalty or 0) if score else 0)
    db_metrics = score.drivers.metrics.model_dump() if score else {}
    tech_conf = compute_tech_confluence(
        tech_sig=tech_sig,
        prev_tech_sig=prev_tech_sig,
        momentum_metrics={**db_metrics, **mom_metrics},
        price=latest_px.close if latest_px else None,
    )
    db_flags = score.flags if score else []
    rating_eligible = bool(
        score.drivers.rating_eligible
        if score and score.drivers.rating_eligible is not None
        else (score is not None and score.rating != 'Insufficient data')
    )
    sector_name = company.sector if company else 'Unknown'
    factors = compute_institutional_factors(
        tv=tv,
        sector=sector_name,
        mom_score=mom_score,
        liquidity_penalty=liquidity_penalty,
        db_metrics=db_metrics,
        db_flags=db_flags,
        tech_sig=tech_sig,
        rating_eligible=rating_eligible,
    )
    tv_preview = compute_tv_preview_scores(
        tv=tv,
        sector=sector_name,
        mom_score=mom_score,
        liquidity_penalty=liquidity_penalty,
        tech_sig=tech_sig,
        risk_flags=factors['risk_flags'],
    )
    tv_reference = (
        {
            'tv_pe_ttm': tv.get('tv_pe_ttm'),
            'tv_pb_fq': tv.get('tv_pb_fq'),
            'tv_roe': tv.get('tv_roe'),
            'tv_roa': tv.get('tv_roa'),
            'tv_eps_ttm': tv.get('tv_eps_ttm'),
            'tv_debt_to_equity': tv.get('tv_debt_to_equity'),
            'tv_div_yield': tv.get('tv_div_yield'),
            'tv_val': tv_preview.get('tv_val'),
            'tv_qual': tv_preview.get('tv_qual'),
            'tv_grw': tv_preview.get('tv_grw'),
            'tv_score': tv_preview.get('tv_score'),
            'tv_rating': tv_preview.get('tv_rating'),
            'conviction': factors.get('conviction'),
            'risk_flags': factors.get('risk_flags', []),
        }
        if tv
        else None
    )
    qual_sum = list_latest_qualitative_summary_map().get(clean)
    app_settings = get_settings()
    fair_value_summary = compute_fair_value_and_risk(
        price=latest_px.close if latest_px else None,
        sector=sector_name,
        db_metrics=db_metrics,
        report=usable_report,
        tv=tv,
        tech_sig=tech_sig,
        qual_summary=qual_sum,
        symbol=clean,
        risk_free_rate=app_settings.risk_free_rate,
        market_risk_premium=app_settings.market_risk_premium,
    )
    macro_snap = get_current_macro_regime()
    canon_sector = normalize_sector(company.sector if company else 'Unknown')
    has_persisted_v2 = bool(
        score
        and score.macro_regime_version == macro_snap.get('macro_regime_version')
        and score.macro_impact_score is not None
    )
    if has_persisted_v2 and score is not None:
        m_score = float(score.macro_impact_score)
        m_stance = str(score.macro_stance or 'Neutral')
        m_ret_adj = float(score.macro_return_shift_pct or 0.0)
        m_drivers = str(score.macro_drivers or '')
        m_band = {
            'macro_regime_version': score.macro_regime_version,
            'macro_coverage': score.macro_coverage,
            'macro_adjustment_pts': score.macro_adjustment_pts,
            'macro_return_shift_pct': score.macro_return_shift_pct,
            'macro_price_bear': score.macro_price_bear,
            'macro_price_base': score.macro_price_base,
            'macro_price_bull': score.macro_price_bull,
            'macro_upside_pct': score.macro_upside_pct,
            'macro_downside_pct': score.macro_downside_pct,
            'macro_downside_risk_pct': score.macro_downside_risk_pct,
            'macro_risk_level': score.macro_risk_level,
            'macro_risk_reward_ratio': score.macro_risk_reward_ratio,
        }
    else:
        de_v = db_metrics.get('debt_equity')
        ic_v = db_metrics.get('interest_coverage')
        g_fl = score.drivers.green_flags if score else []
        is_nc = (de_v is not None and float(de_v) <= 0.10) or ('Net Cash' in g_fl)
        px_v = latest_px.close if latest_px else None
        fv_v = (score.fair_value if (score and score.fair_value is not None) else fair_value_summary.get('fair_value'))
        mos_v = (score.mos_pct if (score and score.mos_pct is not None) else fair_value_summary.get('margin_of_safety_pct'))
        band_calc = compute_stock_macro_price_band(
            price=px_v,
            sector=canon_sector,
            macro_snap=macro_snap,
            fair_value=fv_v,
            mos_pct=mos_v,
            debt_to_equity=float(de_v) if de_v is not None else None,
            interest_coverage=float(ic_v) if ic_v is not None else None,
            is_net_cash=is_nc,
            roe_pct=float(db_metrics['roe']) if db_metrics.get('roe') is not None else None,
            flags=list(score.flags) if score else [],
            symbol=clean,
        )
        m_score = float(band_calc['macro_impact_score'])
        m_stance = str(band_calc['macro_stance'])
        m_ret_adj = float(band_calc['macro_return_shift_pct'])
        m_drivers = str(band_calc['macro_drivers'])
        m_band = {
            'macro_regime_version': macro_snap.get('macro_regime_version'),
            'macro_coverage': macro_snap.get('macro_coverage'),
            'macro_adjustment_pts': score.macro_adjustment_pts if score else None,
            'macro_return_shift_pct': band_calc['macro_return_shift_pct'],
            'macro_price_bear': band_calc['macro_price_bear'],
            'macro_price_base': band_calc['macro_price_base'],
            'macro_price_bull': band_calc['macro_price_bull'],
            'macro_upside_pct': band_calc['macro_upside_pct'],
            'macro_downside_pct': band_calc['macro_downside_pct'],
            'macro_downside_risk_pct': band_calc['macro_downside_risk_pct'],
            'macro_risk_level': band_calc['macro_risk_level'],
            'macro_risk_reward_ratio': band_calc['macro_risk_reward_ratio'],
        }
    if score and score.drivers.rating_eligible:
        scored_pillars = [
            k
            for k, p in score.pillars.items()
            if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
        ]
        if score.data_source is None:
            new_rating, new_safety, new_flags, guard_reason = apply_valuation_and_core_guards(
                rating=score.rating,
                safety_grade=score.drivers.safety_grade,
                flags=list(score.flags),
                fv=fair_value_summary,
                db_metrics=db_metrics,
                confidence=score.confidence,
                scored_pillars=scored_pillars,
            )
            val_s = score.pillars['valuation'].score if 'valuation' in score.pillars else None
            qual_s = score.pillars['quality'].score if 'quality' in score.pillars else None
            gated_rating, gated_note = apply_institutional_rating_gates(
                composite=score.composite,
                rating_eligible=True,
                data_source='db',
                confidence=score.confidence,
                safety_tier=new_safety,
                valuation_score=val_s,
                quality_score=qual_s,
                momentum_score=mom_score,
                mos_pct=fair_value_summary.get('margin_of_safety_pct'),
                macro_impact_score=m_score,
                macro_stance=m_stance,
                flags=new_flags,
                red_flags=list(score.drivers.red_flags),
                scored_pillars=scored_pillars,
            )
            score.rating = gated_rating
            score.rating_note = gated_note or guard_reason
            score.drivers.safety_grade = new_safety
            score.flags = new_flags
            if guard_reason and not fair_value_summary.get('valuation_guard_reason'):
                fair_value_summary['valuation_guard_reason'] = guard_reason
        elif score.rating_note and not fair_value_summary.get('valuation_guard_reason'):
            fair_value_summary['valuation_guard_reason'] = score.rating_note

    if score and not has_persisted_v2:
        score.macro_impact_score = m_score
        score.macro_stance = m_stance
        score.macro_drivers = m_drivers
        for bk, bv in m_band.items():
            if hasattr(score, bk):
                setattr(score, bk, bv)

    company_payload = company.model_dump() if company else {'symbol': clean, 'name': clean, 'sector': 'Unknown'}
    company_payload['sector'] = canon_sector

    opt_elig = evaluate_optimizer_eligibility(score)
    score_drv = score.drivers.model_dump() if score else {}
    valuation_inputs = {
        'risk_free_rate': app_settings.risk_free_rate,
        'market_risk_premium': app_settings.market_risk_premium,
        'tbill_rf_used': score_drv.get('tbill_rf_used'),
        'cost_of_equity': score_drv.get('cost_of_equity'),
        'bank_justified_pb': score_drv.get('bank_justified_pb'),
        'normalized_roe': score_drv.get('roe_5y_median'),
        'ey_spread_vs_tbill': score_drv.get('earnings_yield_spread_vs_tbill'),
        'beta': tv.get('beta') if isinstance(tv, dict) else None,
        'total_one_off_net_lkr': (
            qual_sum.get('total_one_off_net_lkr') if isinstance(qual_sum, dict) else None
        ),
        'base_mos_pct': score.base_mos_pct if score else None,
        'authoritative_fair_value': score.fair_value if score else None,
        'authoritative_mos_pct': score.mos_pct if score else None,
        'authoritative_fv_source': (
            fair_value_summary.get('fair_value_source')
            if isinstance(fair_value_summary, dict) and fair_value_summary.get('fair_value_source')
            else ('DB' if score and score.data_source == 'db' else ('TV Est.' if score and score.data_source == 'tv_estimate' else None))
        ),
        'is_non_voting_discount': bool(clean.endswith('.X0000')),
        'voting_discount_factor': 0.85 if clean.endswith('.X0000') else None,
    }

    return {
        'score': score.model_dump() if score else None,
        'company': company_payload,
        'benchmark': benchmark.model_dump() if benchmark else None,
        'calibration': calibration.model_dump() if calibration else None,
        'announcements': [a.model_dump() for a in announcements],
        'reports_count': len(reports),
        'has_needs_review_reports': any(r.extraction_status == 'needs_review' for r in reports),
        'tv_reference': tv_reference,
        'fair_value_summary': fair_value_summary,
        'valuation_inputs': valuation_inputs,
        'qual_summary': qual_sum,
        'optimizer_eligible': opt_elig['optimizer_eligible'],
        'optimizer_exclusion_reason': opt_elig['optimizer_exclusion_reason'],
        'latest_price': (
            {'close': latest_px.close, 'date': latest_px.date}
            if latest_px
            else None
        ),
        'tech_confluence': tech_conf,
        'trader_radar': {
            **score_to_radar_dict(score),
            'net_rr_block_reason': compute_net_rr_block_reason(score, latest_px.close if latest_px else None),
        },
        'macro_impact': {
            'macro_impact_score': m_score,
            'macro_stance': m_stance,
            'macro_return_adj_pct': m_ret_adj,
            'macro_drivers': m_drivers,
            **m_band,
            'regime_label': macro_snap.get('regime_label'),
            'overall_macro_score': macro_snap.get('overall_macro_score'),
            'as_of_date': macro_snap.get('as_of_date'),
            'source': macro_snap.get('source'),
        },
        'stale': stale,
    }


@router.post('/{symbol}/recompute')
async def recompute_signal(symbol: str):
    clean = canonicalize_symbol(symbol)
    await sync_and_classify_announcements(clean)
    score = recompute_score_for_symbol(clean)
    return {'score': score.model_dump() if score else None}


@router.post('/{symbol}/explain')
async def explain_signal(symbol: str):
    clean = canonicalize_symbol(symbol)
    score = get_score_by_symbol(clean)
    if score is None:
        score = recompute_score_for_symbol(clean)
    if score is None:
        return JSONResponse(status_code=404, content={'error': 'No score available for symbol'})
    company = get_company_by_symbol(clean) or CompanyRecord(symbol=clean, name=clean, sector='Unknown')
    announcements = await sync_and_classify_announcements(clean)
    explanation = explain_score_locally(company, score, announcements)
    return {'explanation': explanation.model_dump()}
