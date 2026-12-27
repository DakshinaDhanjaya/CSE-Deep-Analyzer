import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from ..db.announcements import list_announcements_by_symbol
from ..db.companies import get_company_by_symbol, list_companies
from ..db.pipelines import (
    apply_valuation_and_core_guards,
    compute_fair_value_and_risk,
    compute_institutional_factors,
    compute_mos_pct,
    compute_tv_preview_scores,
    get_latest_technical_signals_map,
    get_latest_usable_reports_map,
    get_merged_fundamentals_map,
    get_technical_signals_pair_map,
)
from ..db.prices import get_latest_price, get_prices_by_symbol
from ..db.reports import list_reports_by_symbol
from ..db.scores import upsert_score, upsert_scores_bulk
from ..db.sector_benchmarks import get_sector_benchmark
from ..db.settings import get_settings
from ..models import CompanyRecord, ScoreRecord, ScoringInput
from .calibration import (
    apply_institutional_rating_gates,
    calibrate_universe_ratings,
    compute_investor_trader_scores,
)
from .longitudinal import compute_longitudinal_profile
from .math_utils import (
    beneish_m_score_5,
    compute_bank_justified_pb,
    compute_cost_of_equity,
    detect_value_trap,
)
from .scoring import compute_stock_score
from .symbols import (
    base_symbol,
    canonicalize_symbol,
    is_equity_symbol,
    is_ordinary_equity_symbol,
    normalize_sector_name,
    ordinary_sibling_symbol,
    repair_orphan_symbols,
)
from .tech_confluence import compute_tech_confluence
from .trader_radar import (
    assign_cse_rs_ratings,
    classify_action_and_playbooks,
    compute_cse_trader_radar,
)
from .validators import derive_report_shares, select_scoring_reports

_recompute_status: Dict[str, Any] = {
    'running': False,
    'processed': 0,
    'total': 0,
    'failed': 0,
    'errors': [],
    'updated_at': None,
}


def get_recompute_status() -> Dict[str, Any]:
    return {**_recompute_status, 'errors': list(_recompute_status['errors'])}


def _merge_dual_class_reports(own_reports: List[Any], sib_reports: List[Any]) -> List[Any]:
    """Merge valid reports by (fiscal_year, period, level), preferring own valid report and inheriting missing periods from sibling."""
    if not own_reports:
        return list(sib_reports)
    if not sib_reports:
        return list(own_reports)

    def _key(r: Any) -> tuple:
        return (
            int(getattr(r, 'fiscal_year', 0) or 0),
            str(getattr(r, 'period', '') or '').strip().lower(),
            str(getattr(r, 'level', '') or '').strip().lower(),
        )

    def _is_valid(r: Any) -> bool:
        return str(getattr(r, 'status', '') or '').strip().lower() == 'valid'

    merged: Dict[tuple, Any] = {}
    # First seed with sibling reports
    for sr in sib_reports:
        k = _key(sr)
        if k not in merged or (_is_valid(sr) and not _is_valid(merged[k])):
            merged[k] = sr
    # Overlay own reports: always prefer own valid report; only let valid sibling beat non-valid own
    for orp in own_reports:
        k = _key(orp)
        if k not in merged:
            merged[k] = orp
        elif _is_valid(orp) or not _is_valid(merged[k]):
            merged[k] = orp
    return list(merged.values())


def _resolve_effective_reports(
    symbol: str,
    own_reports: List[Any],
    reports_cache: Optional[Dict[str, List[Any]]] = None,
) -> List[Any]:
    if not is_ordinary_equity_symbol(symbol):
        return own_reports
    sib = ordinary_sibling_symbol(symbol)
    if not sib:
        return own_reports
    if reports_cache is not None:
        sib_reports = reports_cache.get(sib)
        if sib_reports is None:
            sib_reports = list_reports_by_symbol(sib)
            reports_cache[sib] = sib_reports
    else:
        sib_reports = list_reports_by_symbol(sib)
    if not sib_reports:
        return own_reports
    if not own_reports:
        sib_bundle = select_scoring_reports(sib_reports)
        return sib_reports if sib_bundle.latest_annual_or_ttm is not None else own_reports

    merged = _merge_dual_class_reports(own_reports, sib_reports)
    merged_bundle = select_scoring_reports(merged)
    if merged_bundle.latest_annual_or_ttm is not None:
        return merged
    return own_reports


def _compute_company_market_cap(
    company: CompanyRecord,
    ordinary_by_stem: Dict[str, List[CompanyRecord]],
    latest_price_by_symbol: Dict[str, Optional[float]],
    effective_reports: List[Any],
) -> Optional[float]:
    stem = base_symbol(company.symbol)
    classes = ordinary_by_stem.get(stem) or [company]
    if len(classes) <= 1:
        if company.market_cap is not None and company.market_cap > 0:
            return company.market_cap
        px = latest_price_by_symbol.get(company.symbol)
        if px is not None and px > 0 and company.quantity_issued is not None and company.quantity_issued > 0:
            return px * company.quantity_issued
        return None

    class_mcaps: List[float] = []
    all_classes_have_mcap = True
    for cls in classes:
        px = latest_price_by_symbol.get(cls.symbol)
        sh = cls.quantity_issued
        if px is not None and px > 0 and sh is not None and sh > 0:
            class_mcaps.append(px * sh)
        elif cls.market_cap is not None and cls.market_cap > 0:
            class_mcaps.append(cls.market_cap)
        else:
            all_classes_have_mcap = False
            break

    if all_classes_have_mcap and class_mcaps:
        return sum(class_mcaps)

    bundle = select_scoring_reports(effective_reports)
    latest_rep = bundle.latest_annual_or_ttm
    combined_shares = derive_report_shares(latest_rep) if latest_rep is not None else None
    primary_sym = f'{stem}.N0000'
    primary_px = latest_price_by_symbol.get(primary_sym)
    if primary_px is None or primary_px <= 0:
        primary_px = latest_price_by_symbol.get(company.symbol)
    if combined_shares is not None and combined_shares > 0 and primary_px is not None and primary_px > 0:
        return combined_shares * primary_px
    return company.market_cap


def _finalize_scored_record(
    sc: ScoreRecord,
    *,
    company: CompanyRecord,
    price: Optional[float],
    price_bars_count: int,
    has_voting_sibling: bool,
    tv: Dict[str, Any],
    usable_rep: Any,
    tech_sig: Optional[Dict[str, Any]],
    prev_tech_sig: Optional[Dict[str, Any]],
    qual_sum: Optional[Dict[str, Any]],
    macro_snap: Dict[str, Any],
    settings: Any,
    prices: Sequence[Any] = (),
    aspi_prices: Sequence[Any] = (),
    raw_rs_out: Optional[Dict[str, Optional[float]]] = None,
    reports: Sequence[Any] = (),
    valid_market_dates: Optional[set] = None,
) -> ScoreRecord:
    from .macro_regime import (
        apply_bounded_macro_rating_adjustment,
        compute_stock_macro_price_band,
        compute_symbol_macro_impact,
    )

    canon_sector = normalize_sector_name(company.sector)
    sec_low = canon_sector.strip().lower()
    if sec_low in ('banks', 'diversified financials'):
        sc.drivers.positive = [
            d
            for d in sc.drivers.positive
            if 'cash flow accrual quality' not in (d.label or '').lower()
        ]
        sc.drivers.negative = [
            d
            for d in sc.drivers.negative
            if 'cash flow accrual quality' not in (d.label or '').lower()
        ]
    if sec_low in ('banks', 'diversified financials', 'insurance'):
        sc.drivers.positive = [
            d
            for d in sc.drivers.positive
            if 'graham margin of safety' not in (d.label or '').lower()
            and 'ncavps' not in (d.label or '').lower()
        ]
        sc.drivers.negative = [
            d
            for d in sc.drivers.negative
            if 'graham margin of safety' not in (d.label or '').lower()
            and 'ncavps' not in (d.label or '').lower()
        ]
    mom_score = sc.pillars['momentum'].score if 'momentum' in sc.pillars else None
    mom_metrics = dict(sc.pillars['momentum'].metrics) if 'momentum' in sc.pillars else {}
    db_metrics_dict = sc.drivers.metrics.model_dump()
    tech_conf = compute_tech_confluence(
        tech_sig=tech_sig,
        prev_tech_sig=prev_tech_sig,
        momentum_metrics={**db_metrics_dict, **mom_metrics},
        price=price,
    )
    sc.tech_signal = tech_conf.get('tech_signal')

    data_source = 'db' if sc.drivers.rating_eligible else 'none'
    liq_penalty = float(sc.drivers.liquidity_penalty or 0.0)

    if not sc.drivers.rating_eligible and price is not None and tv:
        factors = compute_institutional_factors(
            tv=tv,
            sector=canon_sector,
            mom_score=mom_score,
            liquidity_penalty=liq_penalty,
            db_metrics={},
            db_flags=list(sc.flags),
            tech_sig=tech_sig,
            rating_eligible=False,
        )
        tv_preview = compute_tv_preview_scores(
            tv=tv,
            sector=canon_sector,
            mom_score=mom_score,
            liquidity_penalty=liq_penalty,
            tech_sig=tech_sig,
            risk_flags=factors['risk_flags'],
        )
        if (
            tv_preview['tv_score'] is not None
            and tv_preview['tv_val'] is not None
            and tv_preview['tv_qual'] is not None
        ):
            data_source = 'tv_estimate'
            sc.pillars['valuation'].score = tv_preview['tv_val']
            sc.pillars['quality'].score = tv_preview['tv_qual']
            if tv_preview['tv_grw'] is not None:
                sc.pillars['growth'].score = tv_preview['tv_grw']
            raw_tv_comp = float(tv_preview['tv_score']) - 5.0
            if sc.pillars['growth'].score is None or sc.pillars['momentum'].score is None:
                raw_tv_comp -= 2.5
            sc.composite = round(max(0.0, min(100.0, raw_tv_comp)), 1)
            sc.drivers.rating_eligible = True
            sc.drivers.technical_only = False
            sc.drivers.ineligibility_reason = None
            sc.confidence = 'Medium' if price_bars_count >= 50 else 'Low'
            if sc.drivers.metrics.pe is None and tv.get('tv_pe_ttm') is not None:
                sc.drivers.metrics.pe = round(float(tv.get('tv_pe_ttm')), 2)
            if sc.drivers.metrics.pb is None and tv.get('tv_pb_fq') is not None:
                sc.drivers.metrics.pb = round(float(tv.get('tv_pb_fq')), 2)
            if sc.drivers.metrics.roe is None and tv.get('tv_roe') is not None:
                sc.drivers.metrics.roe = round(float(tv.get('tv_roe')), 2)
            if sc.drivers.metrics.debt_equity is None and tv.get('tv_debt_to_equity') is not None:
                sc.drivers.metrics.debt_equity = round(float(tv.get('tv_debt_to_equity')), 2)
            if sc.drivers.metrics.dividend_yield is None and tv.get('tv_div_yield') is not None:
                sc.drivers.metrics.dividend_yield = round(float(tv.get('tv_div_yield')), 2)
            tv_reds = [
                rf
                for rf in (factors.get('risk_flags') or [])
                if rf in ('Negative Profitability', 'Low Solvency', 'Accounting Caution')
            ]
            for rf in tv_reds:
                if rf not in sc.drivers.red_flags:
                    sc.drivers.red_flags.append(rf)
            if len(tv_reds) >= 2:
                sc.drivers.safety_grade = 'High Risk'
            elif len(tv_reds) == 1:
                sc.drivers.safety_grade = 'Caution'
            else:
                sc.drivers.safety_grade = 'Moderate'

    if sc.drivers.rating_eligible and sc.composite is not None and has_voting_sibling and sc.symbol.endswith('.X0000'):
        sc.composite = round(max(0.0, float(sc.composite) - 3.5), 1)
        note_nv = 'Non-voting share discount (-3.5 pts)'
        if note_nv not in sc.drivers.overrides:
            sc.drivers.overrides.append(note_nv)

    # Compute longitudinal profile + live CBSL cost-of-equity BEFORE Fair Value so Justified P/B runs ONCE
    sl_infl_5y = 0.12
    ind_map_pre = (macro_snap or {}).get('official_indicators') or {}
    if isinstance(ind_map_pre, dict):
        infl_entry = ind_map_pre.get('ccpi_yoy_pct') or ind_map_pre.get('ncpi_yoy_pct')
        if isinstance(infl_entry, dict) and infl_entry.get('value') is not None:
            sl_infl_5y = max(0.04, min(0.25, float(infl_entry['value']) / 100.0))
    longi = compute_longitudinal_profile(
        reports,
        sector_model=sc.drivers.sector_model,
        sl_infl_5y=sl_infl_5y,
    )
    div_paid_cnt: Optional[int] = None
    if longi.get('dividend_years_paid_5y'):
        try:
            div_paid_cnt = int(str(longi['dividend_years_paid_5y']).split('/')[0])
        except (ValueError, IndexError):
            div_paid_cnt = None

    ind_map = (macro_snap or {}).get('official_indicators') or {}
    rf_raw: Optional[float] = None
    if isinstance(ind_map, dict):
        opr = ind_map.get('cbsl_opr_pct')
        if isinstance(opr, dict) and opr.get('value') is not None:
            rf_raw = float(opr['value']) / 100.0
        elif isinstance(opr, (int, float)):
            rf_raw = float(opr) / 100.0
    from .math_utils import compute_raw_beta as _compute_raw_beta
    _stock_by_dt = {str(getattr(b, 'date', '') if not isinstance(b, dict) else b.get('date', '')): float(getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0)) for b in prices if (getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0)) > 0}
    _aspi_by_dt = {str(getattr(b, 'date', '') if not isinstance(b, dict) else b.get('date', '')): float(getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0)) for b in aspi_prices if (getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0)) > 0}
    _pre_beta = _compute_raw_beta(_stock_by_dt, _aspi_by_dt)
    if _pre_beta is not None:
        beta_raw = float(_pre_beta)
    elif isinstance(tv, dict) and tv.get('beta') is not None:
        beta_raw = float(tv['beta'])
    else:
        beta_raw = 1.0
    ke_info = compute_cost_of_equity(rf_raw, beta_raw)
    tbill_rf = ke_info['rf']
    ke = ke_info['ke']
    sc.drivers.tbill_rf_used = tbill_rf
    sc.drivers.cost_of_equity = ke

    pe_val = sc.drivers.metrics.pe
    if pe_val is not None and pe_val > 0:
        sc.drivers.earnings_yield_spread_vs_tbill = round((1.0 / float(pe_val)) - tbill_rf, 4)

    is_fin_sector = sec_low in ('banks', 'diversified financials', 'insurance')
    norm_roe_pct: Optional[float] = None
    if is_fin_sector and sc.drivers.metrics.roe is not None:
        roe_base = longi.get('roe_normalized') if longi.get('roe_normalized') is not None else sc.drivers.metrics.roe
        roe_dec = float(roe_base) / 100.0 if abs(float(roe_base)) > 1.0 else float(roe_base)
        norm_roe_pct = roe_dec * 100.0
        sc.drivers.bank_justified_pb = compute_bank_justified_pb(roe_dec, ke)

    mos_val: Optional[float] = None
    fv_val: Optional[float] = None
    rating_note: Optional[str] = None

    if sc.drivers.rating_eligible:
        fv = compute_fair_value_and_risk(
            price=price,
            sector=canon_sector,
            db_metrics=sc.drivers.metrics.model_dump(),
            report=usable_rep,
            tv=tv,
            tech_sig=tech_sig,
            qual_summary=qual_sum,
            symbol=sc.symbol,
            risk_free_rate=settings.risk_free_rate,
            market_risk_premium=settings.market_risk_premium,
            cost_of_equity=ke,
            normalized_roe_pct=norm_roe_pct,
        )
        fv_val = fv.get('fair_value')
        mos_val = fv.get('margin_of_safety_pct')
        scored_pillars = [
            k
            for k, p in sc.pillars.items()
            if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
        ]
        _, new_safety, new_flags, val_guard_reason = apply_valuation_and_core_guards(
            rating=sc.rating,
            safety_grade=sc.drivers.safety_grade,
            flags=list(sc.flags),
            fv=fv,
            db_metrics=sc.drivers.metrics.model_dump(),
            confidence=sc.confidence,
            scored_pillars=scored_pillars,
        )
        sc.drivers.safety_grade = new_safety
        sc.flags = new_flags

        m_score, m_stance, _, m_drivers = compute_symbol_macro_impact(
            sector=canon_sector,
            macro_snap=macro_snap,
            db_metrics=sc.drivers.metrics.model_dump(),
            green_flags=sc.drivers.green_flags,
            mos_pct=float(mos_val or 0.0),
        )
        sc.macro_impact_score = m_score
        sc.macro_stance = m_stance
        sc.macro_drivers = m_drivers
        sc.base_composite = sc.composite
        sc.base_mos_pct = mos_val

        val_s = sc.pillars['valuation'].score if 'valuation' in sc.pillars else None
        qual_s = sc.pillars['quality'].score if 'quality' in sc.pillars else None
        # True PRE-MACRO base_rating evaluated strictly against base_composite and neutral macro
        pre_macro_rating, pre_macro_note = apply_institutional_rating_gates(
            composite=sc.base_composite,
            base_composite=sc.base_composite,
            rating_eligible=True,
            data_source=data_source,
            confidence=sc.confidence,
            safety_tier=sc.drivers.safety_grade,
            valuation_score=val_s,
            quality_score=qual_s,
            momentum_score=mom_score,
            mos_pct=mos_val,
            macro_impact_score=0.0,
            macro_stance='Neutral',
            flags=list(sc.flags),
            red_flags=list(sc.drivers.red_flags),
            scored_pillars=scored_pillars,
        )
        sc.base_rating = pre_macro_rating

        adj_comp = apply_bounded_macro_rating_adjustment(
            sc.base_composite,
            pre_macro_rating,
            True,
            list(sc.flags),
            m_score,
        )[0]
        sc.composite = adj_comp

        final_rating, rating_note = apply_institutional_rating_gates(
            composite=sc.composite,
            base_composite=sc.base_composite,
            rating_eligible=True,
            data_source=data_source,
            confidence=sc.confidence,
            safety_tier=sc.drivers.safety_grade,
            valuation_score=val_s,
            quality_score=qual_s,
            momentum_score=mom_score,
            mos_pct=mos_val,
            macro_impact_score=m_score,
            macro_stance=m_stance,
            flags=list(sc.flags),
            red_flags=list(sc.drivers.red_flags),
            scored_pillars=scored_pillars,
        )
        if not rating_note and val_guard_reason and final_rating == 'Hold':
            rating_note = val_guard_reason
        elif not rating_note and pre_macro_note and final_rating == pre_macro_rating:
            rating_note = pre_macro_note
        sc.rating = final_rating
    else:
        m_score, m_stance, _, m_drivers = compute_symbol_macro_impact(
            sector=canon_sector,
            macro_snap=macro_snap,
            db_metrics=sc.drivers.metrics.model_dump(),
            green_flags=sc.drivers.green_flags,
            mos_pct=0.0,
        )
        sc.macro_impact_score = m_score
        sc.macro_stance = m_stance
        sc.macro_drivers = m_drivers
        sc.base_composite = None
        sc.base_rating = 'Insufficient data'
        sc.base_mos_pct = None
        sc.rating = 'Insufficient data'

    sc.data_source = data_source
    sc.fair_value = round(float(fv_val), 2) if fv_val is not None else None
    sc.mos_pct = compute_mos_pct(sc.fair_value, price) if sc.fair_value is not None else None
    sc.safety_tier = sc.drivers.safety_grade
    sc.rating_note = rating_note

    val_s = sc.pillars['valuation'].score if 'valuation' in sc.pillars else None
    qual_s = sc.pillars['quality'].score if 'quality' in sc.pillars else None
    grw_s = sc.pillars['growth'].score if 'growth' in sc.pillars else None
    liq_s = sc.pillars['liquidity'].score if 'liquidity' in sc.pillars else None
    illiquid = 'Illiquid' in sc.flags

    normalized_fv_blend_used = False
    sec_model_low = (sc.drivers.sector_model or '').lower()
    if (
        not is_fin_sector
        and sec_model_low in ('plantations_fb', 'real_estate_hotels', 'capital_goods_general')
        and int(longi.get('annual_years_count') or 0) >= 4
        and longi.get('latest_net_margin') is not None
        and longi.get('net_margin_5y_median') is not None
        and float(longi['net_margin_5y_median']) > 0.0
        and float(longi['latest_net_margin']) > 1.5 * float(longi['net_margin_5y_median'])
    ):
        normalized_fv_blend_used = True
        cyc_note = 'Cyclical Peak Earnings — Normalized Margin Applied'
        if cyc_note not in sc.flags:
            sc.flags.append(cyc_note)
        if sc.fair_value is not None and price is not None and price > 0:
            norm_ratio = float(longi['net_margin_5y_median']) / float(longi['latest_net_margin'])
            norm_ratio = max(0.50, min(0.95, norm_ratio))
            blended_fv = sc.fair_value * (0.50 + 0.50 * norm_ratio)
            sc.fair_value = round(blended_fv, 2)
            sc.mos_pct = compute_mos_pct(sc.fair_value, price)

    radar = compute_cse_trader_radar(
        prices=prices,
        aspi_prices=aspi_prices,
        rating=sc.rating,
        safety_tier=sc.safety_tier,
        data_source=data_source,
        fair_value=sc.fair_value,
        mos_pct=sc.mos_pct,
        quality=qual_s,
        valuation=val_s,
        growth=grw_s,
        momentum=mom_score,
        liquidity=liq_s,
        roe=sc.drivers.metrics.roe,
        roic=sc.drivers.metrics.roic,
        pe=sc.drivers.metrics.pe,
        div_yield_pct=sc.drivers.metrics.dividend_yield,
        peg_ratio=None,
        tech_signal=sc.tech_signal,
        illiquid=illiquid,
        red_flags=list(sc.drivers.red_flags),
        rating_note=sc.rating_note,
        has_cross_check_warning=bool(sc.drivers.cross_check_warning),
        valid_market_dates=valid_market_dates,
        quarterly_deterioration_flag=bool(longi.get('quarterly_deterioration_flag')),
        dividend_aristocrat=bool(longi.get('dividend_aristocrat')),
        dividend_years_paid_count=div_paid_cnt,
        annual_years_count=int(longi.get('annual_years_count') or 0),
    )
    if raw_rs_out is not None:
        raw_rs_out[sc.symbol] = radar.get('_raw_rs_composite')
    sc.rs_rating = radar.get('rs_rating')
    sc.rs_vs_aspi_63d_pct = radar.get('rs_vs_aspi_63d_pct')
    sc.rvol_20d = radar.get('rvol_20d')
    sc.accum_ratio_10d = radar.get('accum_ratio_10d')
    sc.smart_money_signal = radar.get('smart_money_signal')
    sc.market_stage = radar.get('market_stage')
    sc.pct_from_52w_high = radar.get('pct_from_52w_high')
    sc.vcp_tightness = radar.get('vcp_tightness')
    sc.action_status = radar.get('action_status')
    sc.action_reason = radar.get('action_reason')
    sc.playbooks = list(radar.get('playbooks') or [])
    sc.entry_zone_low = radar.get('entry_zone_low')
    sc.entry_zone_high = radar.get('entry_zone_high')
    sc.stop_loss = radar.get('stop_loss')
    sc.target_price = radar.get('target_price')
    sc.net_rr_ratio = radar.get('net_rr_ratio')
    sc.net_upside_pct = radar.get('net_upside_pct')
    sc.net_risk_pct = radar.get('net_risk_pct')

    # Persist Longitudinal Engine fields & flags into drivers_json
    sc.drivers.timeline_tier = longi.get('timeline_tier')
    sc.drivers.annual_years_count = longi.get('annual_years_count')
    sc.drivers.revenue_cagr_5y = longi.get('revenue_cagr_5y')
    sc.drivers.eps_cagr_5y = longi.get('eps_cagr_5y')
    sc.drivers.bvps_cagr_5y = longi.get('bvps_cagr_5y')
    sc.drivers.real_revenue_cagr_5y = longi.get('real_revenue_cagr_5y')
    sc.drivers.profitable_years_ratio = longi.get('profitable_years_ratio')
    sc.drivers.roe_5y_median = longi.get('roe_5y_median')
    sc.drivers.roic_5y_median = longi.get('roic_5y_median')
    sc.drivers.gross_profit_to_assets = longi.get('gross_profit_to_assets')
    sc.drivers.roiic_5y = longi.get('roiic_5y')
    sc.drivers.ccr_5y_cum = longi.get('ccr_5y_cum')
    sc.drivers.share_dilution_5y_pct = longi.get('share_dilution_5y_pct')
    sc.drivers.earnings_stability_score = longi.get('earnings_stability_score')
    sc.drivers.crisis_survival_score = longi.get('crisis_survival_score')
    sc.drivers.q_rev_yoy_pct = longi.get('q_rev_yoy_pct')
    sc.drivers.q_np_yoy_pct = longi.get('q_np_yoy_pct')
    sc.drivers.q_yoy_growth_streak = longi.get('q_yoy_growth_streak')
    sc.drivers.quarterly_deterioration_flag = bool(longi.get('quarterly_deterioration_flag'))
    sc.drivers.dividend_years_paid_5y = longi.get('dividend_years_paid_5y')
    sc.drivers.dividend_aristocrat = bool(longi.get('dividend_aristocrat'))
    sc.drivers.normalized_fv_blend_used = normalized_fv_blend_used

    for gf in longi.get('green_flags') or ():
        if gf not in sc.drivers.green_flags:
            sc.drivers.green_flags.append(gf)
    for rf in longi.get('red_flags') or ():
        if rf not in sc.drivers.red_flags:
            sc.drivers.red_flags.append(rf)

    # Beneish M-Score (non-financials with >= 2 annual/TTM reports)
    beneish_flag = False
    beneish_m5: Optional[float] = None
    if not is_fin_sector and len(reports) >= 2:
        annual_reps = sorted(
            [r for r in reports if (getattr(r, 'period', '') or '').lower() == 'annual' and (getattr(r, 'status', '') or '').lower() == 'valid'],
            key=lambda r: int(getattr(r, 'fiscal_year', 0) or 0),
            reverse=True,
        )
        if len(annual_reps) >= 2:
            def _rep_dict(rep: Any) -> Dict[str, Optional[float]]:
                return {
                    'revenue': getattr(rep, 'revenue', None),
                    'trade_receivables': getattr(rep, 'trade_receivables', None),
                    'gross_profit': getattr(rep, 'gross_profit', None),
                    'current_assets': getattr(rep, 'current_assets', None),
                    'ppe': getattr(rep, 'property_plant_equipment', None),
                    'total_assets': getattr(rep, 'total_assets', None),
                    'net_profit': getattr(rep, 'net_profit', None),
                    'operating_cash_flow': getattr(rep, 'operating_cash_flow', None),
                    'depreciation_amortization': getattr(rep, 'depreciation_amortization', None),
                }
            b_res = beneish_m_score_5(_rep_dict(annual_reps[0]), _rep_dict(annual_reps[1]))
            beneish_m5 = b_res.get('m_score')
            beneish_flag = bool(b_res.get('flag'))
            if beneish_flag:
                msg = b_res.get('reason') or 'Earnings Manipulation Risk (Beneish M-Score)'
                if msg not in sc.drivers.red_flags:
                    sc.drivers.red_flags.append(msg)
                if sc.drivers.safety_grade == 'Safe':
                    sc.drivers.safety_grade = 'Caution'
                    sc.safety_tier = 'Caution'

    # Value Trap Detector (uses radar stage & RS)
    rev_yoy_pct = None
    if sc.drivers.metrics.operating_margin is not None and len(reports) >= 2:
        pass
    annual_for_vt = sorted(
        [r for r in reports if (getattr(r, 'period', '') or '').lower() == 'annual' and (getattr(r, 'status', '') or '').lower() == 'valid'],
        key=lambda r: int(getattr(r, 'fiscal_year', 0) or 0),
        reverse=True,
    )
    margin_delta_bps = None
    if len(annual_for_vt) >= 2:
        r0, r1 = annual_for_vt[0], annual_for_vt[1]
        rev0, rev1 = getattr(r0, 'revenue', None), getattr(r1, 'revenue', None)
        np0, np1 = getattr(r0, 'net_profit', None), getattr(r1, 'net_profit', None)
        if rev0 and rev1 and rev1 > 0:
            rev_yoy_pct = ((rev0 - rev1) / rev1) * 100.0
        if rev0 and rev1 and rev0 > 0 and rev1 > 0 and np0 is not None and np1 is not None:
            margin_delta_bps = ((np0 / rev0) - (np1 / rev1)) * 10000.0
    vt_res = detect_value_trap(
        mos_pct=sc.mos_pct,
        pe=sc.drivers.metrics.pe,
        revenue_yoy_pct=rev_yoy_pct,
        margin_or_roe_delta_bps=margin_delta_bps,
        market_stage=sc.market_stage,
        rs_rating=sc.rs_rating,
        is_financial=is_fin_sector,
    )
    value_trap_flag = bool(vt_res['is_value_trap'])
    if value_trap_flag:
        vt_msg = 'Value Trap Risk'
        if vt_msg not in sc.drivers.red_flags:
            sc.drivers.red_flags.append(vt_msg)

    # Record additive radar/liquidity diagnostics into drivers_json
    sc.drivers.beneish_m5 = beneish_m5
    sc.drivers.beneish_flag = beneish_flag
    sc.drivers.value_trap_flag = value_trap_flag
    sc.drivers.ivol_annualized = radar.get('ivol_annualized')
    sc.drivers.max_drawdown_252d = radar.get('max_drawdown_252d')
    sc.drivers.amihud_illiq_60d = radar.get('amihud_illiq_60d')
    sc.drivers.zero_vol_ratio_60d = radar.get('zero_vol_ratio_60d')
    sc.drivers.cmf_10d = radar.get('cmf_10d')
    sc.drivers.risk_adjusted_rs = radar.get('risk_adjusted_rs')

    if radar.get('speculative_flow_flag') and 'Speculative Flow — High Fundamental Risk' not in sc.flags:
        sc.flags.append('Speculative Flow — High Fundamental Risk')
    if radar.get('stop_clamped_flag') and 'Wide Volatility: Stop clamped at -15%' not in sc.flags:
        sc.flags.append('Wide Volatility: Stop clamped at -15%')

    # Fix #4: Extreme crash/vol guard prevents Safety == 'Safe'
    max_dd_val = radar.get('max_drawdown_252d')
    ivol_val = radar.get('ivol_annualized')
    if (
        (max_dd_val is not None and float(max_dd_val) >= 75.0)
        or (ivol_val is not None and float(ivol_val) >= 1.00)
    ):
        if sc.drivers.safety_grade == 'Safe':
            sc.drivers.safety_grade = 'Caution'
            sc.safety_tier = 'Caution'

    # Part A #1 + Stage 1 fix: Severe stale filing guard derived from the ACTUAL EFFECTIVE report_period_used
    severe_stale = False
    now_dt = datetime.now(timezone.utc)
    eff_age_days: Optional[int] = None
    eff_fy: Optional[int] = None
    # Primary authority: fiscal year parsed from sc.report_period_used (avoids older usable_rep false-flagging CINS.X0000!)
    if sc.report_period_used:
        m_fy = re.search(r'(20\d{2})', str(sc.report_period_used))
        if m_fy:
            eff_fy = int(m_fy.group(1))
    # Match actual report row in merged `reports` for exact period_end_date
    if reports:
        valid_reports = [r for r in reports if (getattr(r, 'status', '') or '').lower() == 'valid']
        if valid_reports:
            if eff_fy is not None:
                matching_fy = [r for r in valid_reports if int(getattr(r, 'fiscal_year', 0) or 0) == eff_fy]
                pool = matching_fy if matching_fy else valid_reports
            else:
                pool = valid_reports
                eff_fy = max((int(getattr(r, 'fiscal_year', 0) or 0) for r in valid_reports), default=0) or None
            latest_pe_str = max(
                (str(getattr(r, 'period_end_date', '') or '') for r in pool if getattr(r, 'period_end_date', None)),
                default='',
            )
            if latest_pe_str:
                try:
                    pe_dt = datetime.strptime(latest_pe_str[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
                    eff_age_days = (now_dt - pe_dt).days
                except ValueError:
                    eff_age_days = None
    # Secondary fallback ONLY when neither report_period_used nor reports provided a date/fy
    if eff_age_days is None and eff_fy is None and usable_rep is not None:
        u_pe = (usable_rep.get('period_end_date') if isinstance(usable_rep, dict) else getattr(usable_rep, 'period_end_date', None))
        u_fy = (usable_rep.get('fiscal_year') if isinstance(usable_rep, dict) else getattr(usable_rep, 'fiscal_year', None))
        if u_fy is not None:
            try:
                eff_fy = int(u_fy)
            except (TypeError, ValueError):
                pass
        if u_pe:
            try:
                pe_dt = datetime.strptime(str(u_pe)[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
                eff_age_days = (now_dt - pe_dt).days
            except ValueError:
                eff_age_days = None
    if (eff_age_days is not None and eff_age_days > 540) or (eff_fy is not None and eff_fy > 0 and eff_fy < now_dt.year - 2):
        severe_stale = True

    if severe_stale:
        sc.confidence = 'Low'
        if sc.drivers.safety_grade in ('Safe', 'Moderate'):
            sc.drivers.safety_grade = 'Caution'
            sc.safety_tier = 'Caution'
        stale_note = 'Severely stale filing (>18m)'
        if stale_note not in sc.flags:
            sc.flags.append(stale_note)
        if sc.rating in ('Buy', 'Strong Buy'):
            sc.rating = 'Hold'
        sc.rating_note = stale_note
        sc.target_price = None
        sc.net_rr_ratio = None
        sc.net_upside_pct = None

    # Keep forensic flag for macro-band hygiene (L936), while suppressing trade targets / Net R:R for ALL Stage 4
    stage4_forensic_block = (
        isinstance(sc.market_stage, str)
        and sc.market_stage.startswith('Stage 4')
        and sc.safety_tier in ('Caution', 'High Risk')
        and (
            beneish_flag
            or value_trap_flag
            or (max_dd_val is not None and float(max_dd_val) >= 50.0)
        )
    )
    if isinstance(sc.market_stage, str) and sc.market_stage.startswith('Stage 4'):
        sc.target_price = None
        sc.net_rr_ratio = None
        sc.net_upside_pct = None

    weak_5y_ccr_flag = 'Weak 5Y Cash Conversion (<0.60x)' in (longi.get('red_flags') or ())
    q_det_flag = bool(longi.get('quarterly_deterioration_flag'))

    # Phase 2 & 3: Stock-level Top-10 v2 calibrated macro price levels & asymmetric risk
    import math as _math
    _sorted_closes = [
        float(getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0))
        for b in sorted(
            prices,
            key=lambda b: str(getattr(b, 'date', '') if not isinstance(b, dict) else b.get('date', '')),
        )
        if (getattr(b, 'close', 0) if not isinstance(b, dict) else (b.get('close') or 0)) > 0
    ]
    _base_ann_vol: Optional[float] = None
    if len(_sorted_closes) >= 21:
        _lrs = [
            max(-0.25, min(0.25, _math.log(_sorted_closes[i] / _sorted_closes[i - 1])))
            for i in range(1, len(_sorted_closes))
        ]
        _mean_lr = sum(_lrs) / len(_lrs)
        _var_lr = sum((x - _mean_lr) ** 2 for x in _lrs) / max(1, len(_lrs) - 1)
        _daily_vol = _math.sqrt(max(0.0, _var_lr))
        if _daily_vol > 0.0:
            _base_ann_vol = _daily_vol * _math.sqrt(252.0)

    _de_val = sc.drivers.metrics.debt_equity
    _ic_val = sc.drivers.metrics.interest_coverage
    _is_net_cash = (_de_val is not None and float(_de_val) <= 0.10) or ('Net Cash' in sc.drivers.green_flags)
    macro_band = compute_stock_macro_price_band(
        price=price,
        sector=canon_sector,
        macro_snap=macro_snap,
        fair_value=sc.fair_value,
        mos_pct=sc.mos_pct,
        base_annual_vol=_base_ann_vol,
        debt_to_equity=float(_de_val) if _de_val is not None else None,
        interest_coverage=float(_ic_val) if _ic_val is not None else None,
        is_net_cash=_is_net_cash,
        roe_pct=float(sc.drivers.metrics.roe) if sc.drivers.metrics.roe is not None else None,
        flags=list(sc.flags),
        symbol=sc.symbol,
        risk_free_rate=tbill_rf,
    )
    sc.macro_regime_version = macro_snap.get('macro_regime_version') or 'top10_v2_calibrated'
    sc.macro_coverage = macro_snap.get('macro_coverage')
    sc.macro_impact_score = macro_band['macro_impact_score']
    sc.macro_stance = macro_band['macro_stance']
    sc.macro_drivers = macro_band['macro_drivers']
    sc.macro_return_shift_pct = macro_band['macro_return_shift_pct']
    sc.macro_price_bear = macro_band['macro_price_bear']
    sc.macro_price_base = macro_band['macro_price_base']
    sc.macro_price_bull = macro_band['macro_price_bull']
    sc.macro_upside_pct = macro_band['macro_upside_pct']
    sc.macro_downside_pct = macro_band['macro_downside_pct']
    sc.macro_downside_risk_pct = macro_band['macro_downside_risk_pct']
    sc.macro_risk_level = macro_band['macro_risk_level']
    sc.macro_risk_reward_ratio = macro_band['macro_risk_reward_ratio']

    if sc.drivers.rating_eligible and sc.base_composite is not None:
        _adj_c, _ = apply_bounded_macro_rating_adjustment(
            sc.base_composite,
            sc.rating,
            True,
            list(sc.flags),
            float(macro_band['macro_impact_score']),
            macro_risk_level=macro_band['macro_risk_level'],
            macro_risk_reward_ratio=macro_band['macro_risk_reward_ratio'],
        )
        sc.composite = _adj_c
        sc.macro_adjustment_pts = (
            round(float(_adj_c) - float(sc.base_composite), 1)
            if _adj_c is not None
            else None
        )
    else:
        sc.macro_adjustment_pts = None

    macro_downgrade_triggered = (
        float(macro_band['macro_impact_score']) <= -35.0
        or macro_band['macro_risk_level'] == 'High'
        or (
            macro_band['macro_risk_reward_ratio'] is not None
            and float(macro_band['macro_risk_reward_ratio']) < 0.85
        )
    )

    # Re-apply institutional gates with full radar/forensic context (IVOL, Beneish, Value Trap, base_composite)
    if sc.drivers.rating_eligible and sc.composite is not None:
        scored_pillars_list = [
            k for k, p in sc.pillars.items()
            if k in ('valuation', 'quality', 'growth', 'momentum') and p.score is not None
        ]
        # Refresh true PRE-MACRO base_rating using final post-blend MoS & forensic flags (neutral macro)
        pre_macro_gated, _ = apply_institutional_rating_gates(
            composite=sc.base_composite,
            base_composite=sc.base_composite,
            rating_eligible=True,
            data_source=data_source,
            confidence=sc.confidence,
            safety_tier=sc.drivers.safety_grade,
            valuation_score=val_s,
            quality_score=qual_s,
            momentum_score=mom_score,
            mos_pct=sc.mos_pct,
            macro_impact_score=0.0,
            macro_stance='Neutral',
            flags=list(sc.flags),
            red_flags=list(sc.drivers.red_flags),
            scored_pillars=scored_pillars_list,
            ivol_annualized=radar.get('ivol_annualized'),
            beneish_flag=beneish_flag,
            value_trap_flag=value_trap_flag,
            market_stage=sc.market_stage,
        )
        if severe_stale and pre_macro_gated in ('Buy', 'Strong Buy'):
            pre_macro_gated = 'Hold'
        elif q_det_flag and pre_macro_gated == 'Strong Buy':
            pre_macro_gated = 'Buy'
        elif weak_5y_ccr_flag and pre_macro_gated == 'Strong Buy':
            pre_macro_gated = 'Buy'
        sc.base_rating = pre_macro_gated

        gated_rating, gated_note = apply_institutional_rating_gates(
            composite=sc.composite,
            base_composite=sc.base_composite,
            rating_eligible=True,
            data_source=data_source,
            confidence=sc.confidence,
            safety_tier=sc.drivers.safety_grade,
            valuation_score=val_s,
            quality_score=qual_s,
            momentum_score=mom_score,
            mos_pct=sc.mos_pct,
            macro_impact_score=sc.macro_impact_score,
            macro_stance=sc.macro_stance,
            flags=list(sc.flags),
            red_flags=list(sc.drivers.red_flags),
            scored_pillars=scored_pillars_list,
            ivol_annualized=radar.get('ivol_annualized'),
            beneish_flag=beneish_flag,
            value_trap_flag=value_trap_flag,
            market_stage=sc.market_stage,
        )
        sc.rating = gated_rating
        if severe_stale:
            if sc.rating in ('Buy', 'Strong Buy'):
                sc.rating = 'Hold'
            sc.rating_note = 'Severely stale filing (>18m)'
        elif q_det_flag and sc.rating == 'Strong Buy':
            sc.rating = 'Buy'
            sc.rating_note = 'Capped at Buy: Quarterly earnings deterioration (YoY <= -30%)'
        elif weak_5y_ccr_flag and sc.rating == 'Strong Buy':
            sc.rating = 'Buy'
            sc.rating_note = 'Capped at Buy: Weak 5Y cash conversion (<0.60x)'
        elif gated_note:
            sc.rating_note = gated_note
        elif sc.rating in ('Buy', 'Strong Buy') and sc.rating_note and 'insufficient margin of safety' in sc.rating_note.lower():
            # Clear obsolete pre-blend MoS cap note when post-blend FV cleanly upgraded rating
            sc.rating_note = None
        else:
            sc.rating_note = None
        if sc.rating == 'Strong Buy' and macro_downgrade_triggered:
            sc.rating = 'Buy'
            _mw_msg = 'Macro Headwind / High Downside Risk'
            if sc.rating_note and _mw_msg not in sc.rating_note:
                sc.rating_note = f'{sc.rating_note} | {_mw_msg}'
            elif not sc.rating_note:
                sc.rating_note = _mw_msg
        if value_trap_flag and sc.action_status not in ('AVOID / EXIT', 'WATCHLIST'):
            sc.action_status = 'WATCHLIST'
            sc.action_reason = f"Value Trap Risk: {', '.join(vt_res['triggers'])}"
        if q_det_flag and sc.action_status == 'BUY NOW (Aligned)':
            sc.action_status = 'WAIT FOR BREAKOUT'
            sc.action_reason = 'Quarterly earnings deteriorating (YoY <= -30%); wait for earnings stabilization.'

    # Hygiene: null macro price bands on severely stale (>18m), Stage-4 forensic-blocked, or Insufficient data stocks
    if severe_stale or stage4_forensic_block or sc.rating == 'Insufficient data':
        sc.macro_price_bear = None
        sc.macro_price_base = None
        sc.macro_price_bull = None
        sc.macro_upside_pct = None
        sc.macro_downside_pct = None
        sc.macro_risk_reward_ratio = None

    # Unified Investor Conviction & Trader Setup sub-scores (single upper-tail compression curve)
    longi_bonus = 0.0
    if (longi.get('crisis_survival_score') or 0.0) >= 80.0:
        longi_bonus += 2.0
    if (longi.get('ccr_5y_cum') or 0.0) >= 0.85 and not is_fin_sector:
        longi_bonus += 1.0
    if (longi.get('gross_profit_to_assets') or 0.0) >= 0.25 and not is_fin_sector:
        longi_bonus += 1.0
    if (longi.get('earnings_stability_score') or 0.0) >= 70.0:
        longi_bonus += 1.0
    if weak_5y_ccr_flag:
        longi_bonus -= 10.0
    if 'Heavy Share Dilution (>25% / 5Y)' in (longi.get('red_flags') or ()):
        longi_bonus -= 8.0
    sub_scores = compute_investor_trader_scores(
        valuation_score=val_s,
        quality_score=qual_s,
        growth_score=grw_s,
        momentum_score=mom_score,
        liquidity_score=liq_s,
        safety_tier=sc.safety_tier,
        mos_pct=sc.mos_pct,
        rs_rating=sc.rs_rating,
        market_stage=sc.market_stage,
        smart_money_signal=sc.smart_money_signal,
        vcp_tightness=sc.vcp_tightness,
        net_rr_ratio=sc.net_rr_ratio,
        beneish_flag=beneish_flag,
        value_trap_flag=value_trap_flag,
        rating=sc.rating,
        flags=list(sc.flags),
        max_drawdown_252d=max_dd_val,
        ivol_annualized=ivol_val,
        longitudinal_bonus=longi_bonus,
    )
    inv_score = sub_scores['investor_conviction_score']
    if severe_stale:
        inv_score = min(inv_score, 45.0)
    sc.drivers.investor_conviction_score = inv_score
    sc.drivers.trader_setup_score = sub_scores['trader_setup_score']
    return sc


def recompute_score_for_symbol(symbol: str) -> Optional[ScoreRecord]:
    clean_symbol = canonicalize_symbol(symbol)
    try:
        from scripts.technical_analysis import refresh_stale_technical_signals
        refresh_stale_technical_signals([clean_symbol])
    except Exception:
        pass
    company = get_company_by_symbol(clean_symbol) or CompanyRecord(
        symbol=clean_symbol,
        name=clean_symbol,
        sector='Unknown',
    )
    own_reports = list_reports_by_symbol(clean_symbol)
    reports = _resolve_effective_reports(clean_symbol, own_reports)
    prices = get_prices_by_symbol(clean_symbol)
    aspi_prices = get_prices_by_symbol('ASPI')
    canon_sector = normalize_sector_name(company.sector)
    benchmark = get_sector_benchmark(canon_sector) or get_sector_benchmark(company.sector)
    market_benchmark = get_sector_benchmark('__MARKET__')
    announcements = list_announcements_by_symbol(clean_symbol)
    settings = get_settings()
    tv = get_merged_fundamentals_map().get(clean_symbol, {})
    from ..extraction.qualitative_scanner import list_latest_qualitative_summary_map
    qual_sum = list_latest_qualitative_summary_map().get(clean_symbol)
    usable_rep = get_latest_usable_reports_map().get(clean_symbol)
    tech_pair = get_technical_signals_pair_map().get(clean_symbol)
    tech_sig = tech_pair[0] if tech_pair else get_latest_technical_signals_map().get(clean_symbol)
    prev_tech_sig = tech_pair[1] if tech_pair else None
    latest_px = get_latest_price(clean_symbol)

    stem = base_symbol(clean_symbol)
    all_companies = list_companies()
    stem_classes = [c for c in all_companies if is_ordinary_equity_symbol(c.symbol) and base_symbol(c.symbol) == stem]
    has_voting_sibling = any(c.symbol == f'{stem}.N0000' for c in stem_classes)
    latest_px_map: Dict[str, Optional[float]] = {
        clean_symbol: latest_px.close if latest_px else None,
    }
    for cls in stem_classes:
        if cls.symbol not in latest_px_map:
            cpx = get_latest_price(cls.symbol)
            latest_px_map[cls.symbol] = cpx.close if cpx else None
    company_mcap = _compute_company_market_cap(
        company,
        {stem: stem_classes},
        latest_px_map,
        reports,
    )

    score = compute_stock_score(
        ScoringInput(
            company=company.model_copy(update={'sector': canon_sector}),
            reports=reports,
            prices=prices,
            aspiPrices=aspi_prices,
            benchmark=benchmark,
            marketBenchmark=market_benchmark,
            announcements=announcements,
            settings=settings,
            tv_pe_ttm=tv.get('tv_pe_ttm'),
            tv_pb_fq=tv.get('tv_pb_fq'),
            tv_div_yield=tv.get('tv_div_yield'),
            company_market_cap=company_mcap,
        )
    )
    from .macro_regime import get_current_macro_regime
    macro_snap = get_current_macro_regime()
    score = _finalize_scored_record(
        score,
        company=company,
        price=latest_px.close if latest_px else None,
        price_bars_count=len(prices),
        has_voting_sibling=has_voting_sibling,
        tv=tv,
        usable_rep=usable_rep,
        tech_sig=tech_sig,
        prev_tech_sig=prev_tech_sig,
        qual_sum=qual_sum,
        macro_snap=macro_snap,
        settings=settings,
        prices=prices,
        aspi_prices=aspi_prices,
        reports=reports,
    )
    upsert_score(score)
    try:
        from .ratios import recompute_computed_ratios_for_symbol
        recompute_computed_ratios_for_symbol(symbol)
    except Exception:
        pass
    return score


def recompute_all_scores() -> Dict[str, Any]:
    _recompute_status['running'] = True
    _recompute_status['processed'] = 0
    _recompute_status['failed'] = 0
    _recompute_status['errors'] = []

    try:
        repair_orphan_symbols()
        try:
            from ..db.companies import reconcile_company_fiscal_year_end_months
            reconcile_company_fiscal_year_end_months()
        except Exception:
            pass
        try:
            from scripts.technical_analysis import refresh_stale_technical_signals
            refresh_stale_technical_signals()
        except Exception:
            pass
        companies = [c for c in list_companies() if is_equity_symbol(c.symbol)]
        settings = get_settings()
        aspi_prices = get_prices_by_symbol('ASPI')
        market_benchmark = get_sector_benchmark('__MARKET__')
        tv_map = get_merged_fundamentals_map()

        ordinary_by_stem: Dict[str, List[CompanyRecord]] = {}
        latest_px_map: Dict[str, Optional[float]] = {}
        for comp in companies:
            if is_ordinary_equity_symbol(comp.symbol):
                ordinary_by_stem.setdefault(base_symbol(comp.symbol), []).append(comp)
            cpx = get_latest_price(comp.symbol)
            latest_px_map[comp.symbol] = cpx.close if cpx else None

        reports_cache: Dict[str, List[Any]] = {}
        effective_reports_map: Dict[str, List[Any]] = {}

        _recompute_status['total'] = len(companies)
        raw_computed: List[ScoreRecord] = []
        price_bars_count_map: Dict[str, int] = {}
        prices_map: Dict[str, List[Any]] = {}

        for company in companies:
            try:
                own_reports = reports_cache.get(company.symbol)
                if own_reports is None:
                    own_reports = list_reports_by_symbol(company.symbol)
                    reports_cache[company.symbol] = own_reports
                reports = _resolve_effective_reports(company.symbol, own_reports, reports_cache)
                effective_reports_map[company.symbol] = reports
                prices = get_prices_by_symbol(company.symbol)
                prices_map[company.symbol] = prices
                price_bars_count_map[company.symbol] = len(prices)
                if not reports and not prices:
                    # Stamp existing orphan score rows (0 reports, 0 prices) so macro_regime_version never stays NULL
                    from ..db.scores import get_score_by_symbol as _get_sc
                    existing_orphan = _get_sc(company.symbol)
                    if existing_orphan is not None:
                        from .macro_regime import get_current_macro_regime as _get_m_orph
                        _m_orph = _get_m_orph()
                        existing_orphan.rating = 'Insufficient data'
                        existing_orphan.base_rating = 'Insufficient data'
                        existing_orphan.composite = None
                        existing_orphan.base_composite = None
                        existing_orphan.macro_regime_version = _m_orph.get('macro_regime_version') or 'top10_v2_calibrated'
                        existing_orphan.macro_coverage = _m_orph.get('macro_coverage')
                        existing_orphan.macro_price_bear = None
                        existing_orphan.macro_price_base = None
                        existing_orphan.macro_price_bull = None
                        existing_orphan.macro_upside_pct = None
                        existing_orphan.macro_downside_pct = None
                        existing_orphan.macro_risk_reward_ratio = None
                        existing_orphan.target_price = None
                        existing_orphan.net_rr_ratio = None
                        upsert_score(existing_orphan)
                    continue
                canon_sector = normalize_sector_name(company.sector)
                benchmark = get_sector_benchmark(canon_sector) or get_sector_benchmark(company.sector)
                announcements = list_announcements_by_symbol(company.symbol)
                tv = tv_map.get(company.symbol, {})
                company_mcap = _compute_company_market_cap(
                    company,
                    ordinary_by_stem,
                    latest_px_map,
                    reports,
                )
                # Build pre-scoring quant_context so Valuation/Quality/Growth pillars consume longitudinal + live T-Bill Rf
                from .macro_regime import get_current_macro_regime as _get_macro_pre
                if '_macro_snap_pre' not in locals():
                    _macro_snap_pre = _get_macro_pre()
                ind_pre = (_macro_snap_pre or {}).get('official_indicators') or {}
                rf_pre: Optional[float] = None
                if isinstance(ind_pre, dict):
                    opr_pre = ind_pre.get('cbsl_opr_pct')
                    if isinstance(opr_pre, dict) and opr_pre.get('value') is not None:
                        rf_pre = float(opr_pre['value']) / 100.0
                    elif isinstance(opr_pre, (int, float)):
                        rf_pre = float(opr_pre) / 100.0
                sec_low_pre = canon_sector.lower()
                sec_model_pre = 'bank' if 'bank' in sec_low_pre else ('insurance' if 'insurance' in sec_low_pre else ('finance_lfc' if 'diversified financial' in sec_low_pre else 'non_financial'))
                longi_pre = compute_longitudinal_profile(reports, sector_model=sec_model_pre, sl_infl_5y=0.12)
                ke_pre = compute_cost_of_equity(rf_pre, 1.0)
                quant_ctx_pre = {
                    'tbill_rf': ke_pre['rf'],
                    'cost_of_equity': ke_pre['ke'],
                    'longitudinal': longi_pre,
                }
                raw_computed.append(
                    compute_stock_score(
                        ScoringInput(
                            company=company.model_copy(update={'sector': canon_sector}),
                            reports=reports,
                            prices=prices,
                            aspiPrices=aspi_prices,
                            benchmark=benchmark,
                            marketBenchmark=market_benchmark,
                            announcements=announcements,
                            settings=settings,
                            tv_pe_ttm=tv.get('tv_pe_ttm'),
                            tv_pb_fq=tv.get('tv_pb_fq'),
                            tv_div_yield=tv.get('tv_div_yield'),
                            company_market_cap=company_mcap,
                            quant_context=quant_ctx_pre,
                        )
                    )
                )
            except Exception as err:
                _recompute_status['failed'] += 1
                _recompute_status['errors'].append({'symbol': company.symbol, 'error': str(err)})
            finally:
                _recompute_status['processed'] += 1

        calibrated, calibration = calibrate_universe_ratings(raw_computed)
        from ..extraction.qualitative_scanner import list_latest_qualitative_summary_map
        qual_map = list_latest_qualitative_summary_map()
        rep_map = get_latest_usable_reports_map()
        tech_pair_map = get_technical_signals_pair_map()
        comp_map = {c.symbol: c for c in companies}
        from .macro_regime import get_current_macro_regime
        macro_snap = get_current_macro_regime()
        finalized: List[ScoreRecord] = []
        raw_rs_map: Dict[str, Optional[float]] = {}
        # Build real CSE equity trading dates to filter ASPI holiday/scraper artifacts
        valid_market_dates = {
            str(getattr(b, 'date', '') or '')
            for p_list in prices_map.values()
            for b in p_list
            if (getattr(b, 'volume', None) or 0.0) > 0
        }
        for sc in calibrated:
            comp_obj = comp_map.get(sc.symbol) or CompanyRecord(symbol=sc.symbol, name=sc.symbol, sector='Unknown')
            stem = base_symbol(sc.symbol)
            has_voting_sibling = f'{stem}.N0000' in comp_map
            t_pair = tech_pair_map.get(sc.symbol)
            eff_reps = effective_reports_map.get(sc.symbol) or reports_cache.get(sc.symbol, ())
            eff_usable_rep = rep_map.get(sc.symbol)
            if eff_reps:
                _eff_bundle = select_scoring_reports(eff_reps)
                if _eff_bundle.latest_annual_or_ttm is not None:
                    _lat = _eff_bundle.latest_annual_or_ttm
                    eff_usable_rep = _lat.model_dump() if hasattr(_lat, 'model_dump') else _lat
            finalized.append(
                _finalize_scored_record(
                    sc,
                    company=comp_obj,
                    price=latest_px_map.get(sc.symbol),
                    price_bars_count=price_bars_count_map.get(sc.symbol, 0),
                    has_voting_sibling=has_voting_sibling,
                    tv=tv_map.get(sc.symbol, {}),
                    usable_rep=eff_usable_rep,
                    tech_sig=t_pair[0] if t_pair else None,
                    prev_tech_sig=t_pair[1] if t_pair else None,
                    qual_sum=qual_map.get(sc.symbol),
                    macro_snap=macro_snap,
                    settings=settings,
                    prices=prices_map.get(sc.symbol, ()),
                    aspi_prices=aspi_prices,
                    raw_rs_out=raw_rs_map,
                    reports=eff_reps,
                    valid_market_dates=valid_market_dates,
                )
            )
        # Strict dual-class Fair Value consistency: .X0000 sharing fundamentals with .N0000 gets 0.85 * voting FV
        voting_fv_by_stem: Dict[str, float] = {}
        for sc in finalized:
            if sc.symbol.endswith('.N0000') and sc.fair_value is not None and float(sc.fair_value) > 0:
                voting_fv_by_stem[base_symbol(sc.symbol)] = float(sc.fair_value)
        for sc in finalized:
            if sc.symbol.endswith('.X0000'):
                v_fv = voting_fv_by_stem.get(base_symbol(sc.symbol))
                if v_fv is not None and v_fv > 0:
                    capped_x_fv = round(v_fv * 0.85, 2)
                    sc.fair_value = capped_x_fv
                    sc.mos_pct = compute_mos_pct(capped_x_fv, latest_px_map.get(sc.symbol))

        rs_percentiles = assign_cse_rs_ratings(raw_rs_map)
        for sc in finalized:
            pct_rs = rs_percentiles.get(sc.symbol)
            if pct_rs is None:
                continue
            sc.rs_rating = pct_rs
            d_paid_cnt: Optional[int] = None
            if sc.drivers.dividend_years_paid_5y:
                try:
                    d_paid_cnt = int(str(sc.drivers.dividend_years_paid_5y).split('/')[0])
                except (ValueError, IndexError):
                    d_paid_cnt = None
            re_radar = classify_action_and_playbooks(
                {
                    'rs_rating': pct_rs,
                    'rs_vs_aspi_63d_pct': sc.rs_vs_aspi_63d_pct,
                    'rvol_20d': sc.rvol_20d,
                    'accum_ratio_10d': sc.accum_ratio_10d,
                    'smart_money_signal': sc.smart_money_signal,
                    'market_stage': sc.market_stage,
                    'pct_from_52w_high': sc.pct_from_52w_high,
                    'vcp_tightness': sc.vcp_tightness,
                    'entry_zone_low': sc.entry_zone_low,
                    'entry_zone_high': sc.entry_zone_high,
                    'stop_loss': sc.stop_loss,
                    'target_price': sc.target_price,
                    'net_upside_pct': sc.net_upside_pct,
                    'net_risk_pct': sc.net_risk_pct,
                    'net_rr_ratio': sc.net_rr_ratio,
                    'max_drawdown_252d': sc.drivers.max_drawdown_252d,
                },
                rating=sc.rating,
                safety_tier=sc.safety_tier,
                data_source=sc.data_source or 'none',
                mos_pct=sc.mos_pct,
                quality=sc.pillars['quality'].score if 'quality' in sc.pillars else None,
                valuation=sc.pillars['valuation'].score if 'valuation' in sc.pillars else None,
                growth=sc.pillars['growth'].score if 'growth' in sc.pillars else None,
                momentum=sc.pillars['momentum'].score if 'momentum' in sc.pillars else None,
                liquidity=sc.pillars['liquidity'].score if 'liquidity' in sc.pillars else None,
                roe=sc.drivers.metrics.roe,
                roic=sc.drivers.metrics.roic,
                pe=sc.drivers.metrics.pe,
                div_yield_pct=sc.drivers.metrics.dividend_yield,
                peg_ratio=None,
                tech_signal=sc.tech_signal,
                illiquid='Illiquid' in sc.flags,
                red_flags=list(sc.drivers.red_flags),
                rating_note=sc.rating_note,
                has_cross_check_warning=bool(sc.drivers.cross_check_warning),
                quarterly_deterioration_flag=bool(sc.drivers.quarterly_deterioration_flag),
                dividend_aristocrat=bool(sc.drivers.dividend_aristocrat),
                dividend_years_paid_count=d_paid_cnt,
                annual_years_count=int(sc.drivers.annual_years_count or 0),
                beneish_flag=bool(sc.drivers.beneish_flag),
                value_trap_flag=bool(sc.drivers.value_trap_flag),
            )
            sc.action_status = re_radar.get('action_status')
            sc.action_reason = re_radar.get('action_reason')
            sc.playbooks = list(re_radar.get('playbooks') or [])
            sc.target_price = re_radar.get('target_price')
            sc.net_rr_ratio = re_radar.get('net_rr_ratio')
            sc.net_upside_pct = re_radar.get('net_upside_pct')

            # Recompute Investor Conviction & Trader Setup AFTER true percentile rs_rating & final radar
            sec_low_p = normalize_sector_name((comp_map.get(sc.symbol).sector if sc.symbol in comp_map else '') or '').lower()
            is_fin_p = sec_low_p in ('banks', 'diversified financials', 'insurance')
            post_longi_bonus = 0.0
            if (sc.drivers.crisis_survival_score or 0.0) >= 80.0:
                post_longi_bonus += 2.0
            if (sc.drivers.ccr_5y_cum or 0.0) >= 0.85 and not is_fin_p:
                post_longi_bonus += 1.0
            if (sc.drivers.gross_profit_to_assets or 0.0) >= 0.25 and not is_fin_p:
                post_longi_bonus += 1.0
            if (sc.drivers.earnings_stability_score or 0.0) >= 70.0:
                post_longi_bonus += 1.0
            if any('Weak 5Y Cash Conversion' in rf for rf in (sc.drivers.red_flags or ())):
                post_longi_bonus -= 10.0
            if any('Heavy Share Dilution' in rf for rf in (sc.drivers.red_flags or ())):
                post_longi_bonus -= 8.0
            post_sub = compute_investor_trader_scores(
                valuation_score=sc.pillars['valuation'].score if 'valuation' in sc.pillars else None,
                quality_score=sc.pillars['quality'].score if 'quality' in sc.pillars else None,
                growth_score=sc.pillars['growth'].score if 'growth' in sc.pillars else None,
                momentum_score=sc.pillars['momentum'].score if 'momentum' in sc.pillars else None,
                liquidity_score=sc.pillars['liquidity'].score if 'liquidity' in sc.pillars else None,
                safety_tier=sc.safety_tier,
                mos_pct=sc.mos_pct,
                rs_rating=sc.rs_rating,
                market_stage=sc.market_stage,
                smart_money_signal=sc.smart_money_signal,
                vcp_tightness=sc.vcp_tightness,
                net_rr_ratio=sc.net_rr_ratio,
                beneish_flag=bool(sc.drivers.beneish_flag),
                value_trap_flag=bool(sc.drivers.value_trap_flag),
                rating=sc.rating,
                flags=list(sc.flags),
                max_drawdown_252d=sc.drivers.max_drawdown_252d,
                ivol_annualized=sc.drivers.ivol_annualized,
                longitudinal_bonus=post_longi_bonus,
            )
            inv_s = post_sub['investor_conviction_score']
            if 'Severely stale filing (>18m)' in sc.flags:
                inv_s = min(inv_s, 45.0)
            sc.drivers.investor_conviction_score = inv_s
            sc.drivers.trader_setup_score = post_sub['trader_setup_score']
        saved_count = upsert_scores_bulk(finalized, calibration)
        # Stamp any leftover non-equity / orphan rows in scores (e.g., .U0000 Units, .R0000 Rights)
        # so macro_regime_version is never NULL anywhere in the scores table.
        try:
            from ..db.connection import get_db as _get_db_stamp
            from .macro_regime import get_current_macro_regime as _get_m_stamp
            _m_stamp = _get_m_stamp()
            _stamp_ver = _m_stamp.get('macro_regime_version') or 'top10_v2_calibrated'
            _stamp_cov = _m_stamp.get('macro_coverage')
            _db_s = _get_db_stamp()
            _stale_rows = _db_s.execute(
                'SELECT symbol, rating FROM scores WHERE macro_regime_version IS NULL OR macro_regime_version != ?',
                (_stamp_ver,),
            ).fetchall()
            _non_eq_or_insuff = [
                (r['symbol'] if isinstance(r, dict) or hasattr(r, 'keys') else r[0],)
                for r in _stale_rows
                if (not is_equity_symbol(r['symbol'] if hasattr(r, 'keys') else r[0]))
                or ((r['rating'] if hasattr(r, 'keys') else r[1]) == 'Insufficient data')
            ]
            if _non_eq_or_insuff:
                _db_s.executemany(
                    """
                    UPDATE scores
                       SET rating = 'Insufficient data',
                           base_rating = 'Insufficient data',
                           composite = NULL,
                           base_composite = NULL,
                           macro_regime_version = ?,
                           macro_coverage = ?,
                           macro_price_bear = NULL,
                           macro_price_base = NULL,
                           macro_price_bull = NULL,
                           macro_upside_pct = NULL,
                           macro_downside_pct = NULL,
                           macro_risk_reward_ratio = NULL,
                           target_price = NULL,
                           net_rr_ratio = NULL
                     WHERE symbol = ?
                    """,
                    [(_stamp_ver, _stamp_cov, sym_t[0]) for sym_t in _non_eq_or_insuff],
                )
                _db_s.commit()
        except Exception:
            pass
        try:
            from .ratios import recompute_all_computed_ratios
            recompute_all_computed_ratios()
        except Exception:
            pass
        _recompute_status['updated_at'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        return {'count': saved_count, 'failed': _recompute_status['failed'], 'calibration': calibration}
    finally:
        _recompute_status['running'] = False
