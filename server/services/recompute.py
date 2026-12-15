from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence
from ..db.announcements import list_announcements_by_symbol
from ..db.companies import get_company_by_symbol, list_companies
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
from ..db.prices import get_latest_price, get_prices_by_symbol
from ..db.reports import list_reports_by_symbol
from ..db.scores import upsert_score, upsert_scores_bulk
from ..db.sector_benchmarks import get_sector_benchmark
from ..db.settings import get_settings
from ..models import CompanyRecord, ScoreRecord, ScoringInput
from .calibration import apply_institutional_rating_gates, calibrate_universe_ratings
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


def _resolve_effective_reports(
    symbol: str,
    own_reports: List[Any],
    reports_cache: Optional[Dict[str, List[Any]]] = None,
) -> List[Any]:
    if not is_ordinary_equity_symbol(symbol):
        return own_reports
    own_bundle = select_scoring_reports(own_reports)
    if own_bundle.latest_annual_or_ttm is not None:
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
    sib_bundle = select_scoring_reports(sib_reports)
    if sib_bundle.latest_annual_or_ttm is not None:
        return sib_reports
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
) -> ScoreRecord:
    from .macro_regime import (
        apply_bounded_macro_rating_adjustment,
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
        qual_p = sc.pillars.get('quality')
        if qual_p is not None and qual_p.score is not None:
            cfo_np = qual_p.metrics.get('cfo_to_net_profit')
            if cfo_np is not None and float(cfo_np) < 0.7:
                accrual_s = max(0.0, min(100.0, ((float(cfo_np) - 0.2) / 1.05) * 100.0))
                denom = max(1, len([k for k, v in qual_p.metrics.items() if v is not None]))
                delta = (50.0 - accrual_s) / float(denom)
                old_q = float(qual_p.score)
                new_q = round(max(0.0, min(100.0, old_q + delta)), 1)
                qual_p.score = new_q
                if sc.composite is not None and qual_p.effective_weight > 0:
                    sc.composite = round(
                        max(0.0, min(100.0, float(sc.composite) + (new_q - old_q) * float(qual_p.effective_weight))),
                        1,
                    )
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

        adj_comp = apply_bounded_macro_rating_adjustment(
            sc.composite,
            sc.rating,
            True,
            list(sc.flags),
            m_score,
        )[0]
        sc.composite = adj_comp

        val_s = sc.pillars['valuation'].score if 'valuation' in sc.pillars else None
        qual_s = sc.pillars['quality'].score if 'quality' in sc.pillars else None
        final_rating, rating_note = apply_institutional_rating_gates(
            composite=sc.composite,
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
        sc.rating = final_rating
        sc.base_rating = final_rating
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
    sc.mos_pct = round(float(mos_val), 2) if mos_val is not None else None
    sc.safety_tier = sc.drivers.safety_grade
    sc.rating_note = rating_note

    val_s = sc.pillars['valuation'].score if 'valuation' in sc.pillars else None
    qual_s = sc.pillars['quality'].score if 'quality' in sc.pillars else None
    grw_s = sc.pillars['growth'].score if 'growth' in sc.pillars else None
    liq_s = sc.pillars['liquidity'].score if 'liquidity' in sc.pillars else None
    illiquid = 'Illiquid' in sc.flags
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
    )
    upsert_score(score)
    return score


def recompute_all_scores() -> Dict[str, Any]:
    _recompute_status['running'] = True
    _recompute_status['processed'] = 0
    _recompute_status['failed'] = 0
    _recompute_status['errors'] = []

    try:
        repair_orphan_symbols()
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
                prices = get_prices_by_symbol(company.symbol)
                prices_map[company.symbol] = prices
                price_bars_count_map[company.symbol] = len(prices)
                if not reports and not prices:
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
        for sc in calibrated:
            comp_obj = comp_map.get(sc.symbol) or CompanyRecord(symbol=sc.symbol, name=sc.symbol, sector='Unknown')
            stem = base_symbol(sc.symbol)
            has_voting_sibling = f'{stem}.N0000' in comp_map
            t_pair = tech_pair_map.get(sc.symbol)
            finalized.append(
                _finalize_scored_record(
                    sc,
                    company=comp_obj,
                    price=latest_px_map.get(sc.symbol),
                    price_bars_count=price_bars_count_map.get(sc.symbol, 0),
                    has_voting_sibling=has_voting_sibling,
                    tv=tv_map.get(sc.symbol, {}),
                    usable_rep=rep_map.get(sc.symbol),
                    tech_sig=t_pair[0] if t_pair else None,
                    prev_tech_sig=t_pair[1] if t_pair else None,
                    qual_sum=qual_map.get(sc.symbol),
                    macro_snap=macro_snap,
                    settings=settings,
                    prices=prices_map.get(sc.symbol, ()),
                    aspi_prices=aspi_prices,
                    raw_rs_out=raw_rs_map,
                )
            )
        rs_percentiles = assign_cse_rs_ratings(raw_rs_map)
        for sc in finalized:
            pct_rs = rs_percentiles.get(sc.symbol)
            if pct_rs is None:
                continue
            sc.rs_rating = pct_rs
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
            )
            sc.action_status = re_radar.get('action_status')
            sc.action_reason = re_radar.get('action_reason')
            sc.playbooks = list(re_radar.get('playbooks') or [])
        saved_count = upsert_scores_bulk(finalized, calibration)
        _recompute_status['updated_at'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        return {'count': saved_count, 'failed': _recompute_status['failed'], 'calibration': calibration}
    finally:
        _recompute_status['running'] = False
