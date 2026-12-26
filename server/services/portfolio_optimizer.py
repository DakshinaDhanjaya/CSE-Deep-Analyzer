import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple
import numpy as np
from ..db.companies import list_companies
from ..db.holdings import list_holdings
from ..db.pipelines import (
    compute_fair_value_and_risk,
    get_latest_technical_signals_map,
    get_latest_usable_reports_map,
    get_merged_fundamentals_map,
    get_technical_signals_pair_map,
)
from ..db.prices import get_latest_price, get_prices_by_symbol
from ..db.scores import list_all_scores
from ..extraction.qualitative_scanner import list_latest_qualitative_summary_map
from .math_utils import clamp, to_fixed
from .macro_regime import (
    apply_ephemeral_macro_override,
    compute_stock_macro_overlay,
    compute_stock_macro_price_band,
    get_current_macro_regime,
    normalize_sector as _normalize_sector,
)
from .symbols import base_symbol, canonicalize_symbol, is_equity_symbol
from .tech_confluence import compute_tech_confluence
from .trader_radar import compute_net_rr_block_reason

RiskProfile = Literal['conservative', 'balanced', 'growth']
OptimizerMode = Literal['new_portfolio', 'fresh_capital', 'full_rebalance']

RISK_PROFILE_DEFAULTS: Dict[RiskProfile, Dict[str, Any]] = {
    'conservative': {
        'max_sector_weight': 0.25,
        'max_stock_weight': 0.12,
        'target_holdings_count': 10,
        'min_safety_score': 65.0,
        'exclude_illiquid': True,
        'min_confidence': 'Medium',
    },
    'balanced': {
        'max_sector_weight': 0.30,
        'max_stock_weight': 0.15,
        'target_holdings_count': 8,
        'min_safety_score': 50.0,
        'exclude_illiquid': True,
        'min_confidence': 'Medium',
    },
    'growth': {
        'max_sector_weight': 0.35,
        'max_stock_weight': 0.20,
        'target_holdings_count': 8,
        'min_safety_score': 35.0,
        'exclude_illiquid': True,
        'min_confidence': 'Low',
    },
}

CONFIDENCE_RANK = {'Low': 1, 'Medium': 2, 'High': 3}
SAFETY_BASE_SCORE = {'Safe': 85.0, 'Moderate': 68.0, 'Caution': 45.0, 'High Risk': 20.0}
SEVERE_TRAP_FLAGS = {'Negative Equity', 'Going Concern / Audit Flag', 'Altman Distress Zone', 'Paper-Profit Trap'}

# DEPRECATED (legacy 6-category fallback only — do NOT use in active optimization).
# Active optimizer macro overlays strictly use Top-10 macro_regime.py scores & betas.
DEFAULT_SECTOR_MACRO_BETAS: Dict[str, float] = {
    'interest_rates_cbsl': 0.45,
    'fx_lkr_stability': 0.25,
    'inflation_purchasing_power': 0.40,
    'fiscal_imf_tax_policy': 0.45,
    'political_stability': 0.50,
    'external_tourism_commodities': 0.30,
}

# DEPRECATED (legacy 6-category fallback only; see macro_regime.SECTOR_TOP10_BETAS).
SECTOR_MACRO_BETAS: Dict[str, Dict[str, float]] = {
    'Banks': {
        'interest_rates_cbsl': 0.70,
        'fx_lkr_stability': 0.35,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.80,
        'political_stability': 0.65,
        'external_tourism_commodities': 0.20,
    },
    'Diversified Financials': {
        'interest_rates_cbsl': 0.80,
        'fx_lkr_stability': 0.30,
        'inflation_purchasing_power': 0.35,
        'fiscal_imf_tax_policy': 0.70,
        'political_stability': 0.60,
        'external_tourism_commodities': 0.20,
    },
    'Insurance': {
        'interest_rates_cbsl': 0.25,
        'fx_lkr_stability': 0.25,
        'inflation_purchasing_power': 0.30,
        'fiscal_imf_tax_policy': 0.55,
        'political_stability': 0.50,
        'external_tourism_commodities': 0.20,
    },
    'Food, Beverage & Tobacco': {
        'interest_rates_cbsl': 0.30,
        'fx_lkr_stability': 0.20,
        'inflation_purchasing_power': 0.65,
        'fiscal_imf_tax_policy': 0.25,
        'political_stability': 0.35,
        'external_tourism_commodities': 0.40,
    },
    'Materials': {
        'interest_rates_cbsl': 0.45,
        'fx_lkr_stability': -0.25,
        'inflation_purchasing_power': 0.30,
        'fiscal_imf_tax_policy': 0.35,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.55,
    },
    'Capital Goods': {
        'interest_rates_cbsl': 0.65,
        'fx_lkr_stability': 0.25,
        'inflation_purchasing_power': 0.40,
        'fiscal_imf_tax_policy': 0.55,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.35,
    },
    'Consumer Services': {
        'interest_rates_cbsl': 0.40,
        'fx_lkr_stability': -0.45,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.90,
    },
    'Retailing': {
        'interest_rates_cbsl': 0.50,
        'fx_lkr_stability': 0.45,
        'inflation_purchasing_power': 0.80,
        'fiscal_imf_tax_policy': 0.35,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.25,
    },
    'Telecommunication Services': {
        'interest_rates_cbsl': 0.45,
        'fx_lkr_stability': 0.35,
        'inflation_purchasing_power': 0.45,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.25,
    },
    'Utilities': {
        'interest_rates_cbsl': 0.50,
        'fx_lkr_stability': 0.30,
        'inflation_purchasing_power': 0.20,
        'fiscal_imf_tax_policy': 0.60,
        'political_stability': 0.65,
        'external_tourism_commodities': 0.20,
    },
    'Energy': {
        'interest_rates_cbsl': 0.35,
        'fx_lkr_stability': 0.50,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.50,
        'political_stability': 0.55,
        'external_tourism_commodities': 0.45,
    },
    'Health Care Equipment & Services': {
        'interest_rates_cbsl': 0.30,
        'fx_lkr_stability': 0.40,
        'inflation_purchasing_power': 0.45,
        'fiscal_imf_tax_policy': 0.30,
        'political_stability': 0.35,
        'external_tourism_commodities': 0.20,
    },
    'Real Estate': {
        'interest_rates_cbsl': 0.80,
        'fx_lkr_stability': 0.20,
        'inflation_purchasing_power': 0.35,
        'fiscal_imf_tax_policy': 0.50,
        'political_stability': 0.70,
        'external_tourism_commodities': 0.30,
    },
    'Transportation': {
        'interest_rates_cbsl': 0.35,
        'fx_lkr_stability': -0.35,
        'inflation_purchasing_power': 0.25,
        'fiscal_imf_tax_policy': 0.40,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.80,
    },
    'Automobiles & Components': {
        'interest_rates_cbsl': 0.60,
        'fx_lkr_stability': 0.60,
        'inflation_purchasing_power': 0.65,
        'fiscal_imf_tax_policy': 0.45,
        'political_stability': 0.45,
        'external_tourism_commodities': 0.20,
    },
}


@dataclass
class _CandidateStock:
    symbol: str
    stem: str
    name: str
    sector: str
    price: float
    rating: str
    confidence: str
    composite: float
    safety_grade: str
    stock_safety_score: float
    investability_score: float
    mos_pct: float
    div_yield_pct: float
    pe: Optional[float]
    roe_pct: float
    tech_score: float
    liquidity_penalty: float
    illiquid: bool
    is_trap: bool
    expected_annual_return: float
    div_component: float
    growth_component: float
    reversion_component: float
    flags: List[str]
    red_flags: List[str]
    debt_to_equity: Optional[float] = None
    interest_coverage: Optional[float] = None
    is_net_cash: bool = False
    macro_impact_score: float = 0.0
    macro_stance: str = 'Neutral'
    macro_return_adj_pct: float = 0.0
    macro_drivers: str = ''
    macro_downside_risk_pct: Optional[float] = None
    macro_risk_level: Optional[str] = None
    macro_price_bear: Optional[float] = None
    macro_price_base: Optional[float] = None
    macro_price_bull: Optional[float] = None
    macro_risk_reward_ratio: Optional[float] = None
    safety_tier: str = 'Moderate'
    market_stage: str = ''
    fair_value: Optional[float] = None
    net_rr_ratio: Optional[float] = None
    net_rr_block_reason: Optional[str] = None
    persisted_macro_version: Optional[str] = None
    persisted_macro_impact_score: Optional[float] = None
    persisted_macro_stance: Optional[str] = None
    persisted_macro_drivers: Optional[str] = None
    persisted_macro_return_shift_pct: Optional[float] = None
    persisted_macro_price_bear: Optional[float] = None
    persisted_macro_price_base: Optional[float] = None
    persisted_macro_price_bull: Optional[float] = None
    persisted_macro_downside_risk_pct: Optional[float] = None
    persisted_macro_risk_level: Optional[str] = None
    persisted_macro_risk_reward_ratio: Optional[float] = None


def _safety_grade_from_score(score: float) -> str:
    if score >= 85.0:
        return 'A+'
    if score >= 75.0:
        return 'A'
    if score >= 65.0:
        return 'B+'
    if score >= 55.0:
        return 'B'
    if score >= 40.0:
        return 'C'
    return 'D'


def _build_candidate_universe(
    horizon_years: float,
    risk_free_rate_pct: Optional[float] = None,
) -> Dict[str, _CandidateStock]:
    companies = [c for c in list_companies() if is_equity_symbol(c.symbol)]
    scores = {s.symbol: s for s in list_all_scores()}
    tv_map = get_merged_fundamentals_map()
    rep_map = get_latest_usable_reports_map()
    tech_pair_map = get_technical_signals_pair_map()
    tech_single_map = get_latest_technical_signals_map()
    qual_map = list_latest_qualitative_summary_map()

    out: Dict[str, _CandidateStock] = {}
    for comp in companies:
        sym = comp.symbol
        sc = scores.get(sym)
        latest_px = get_latest_price(sym)
        tv = tv_map.get(sym, {})
        px = latest_px.close if (latest_px and latest_px.close > 0) else float(tv.get('tv_close') or 0.0)
        if px <= 0:
            continue

        rating = sc.rating if sc else 'Insufficient data'
        confidence = sc.confidence if sc else 'Low'
        composite = float(sc.composite) if (sc and sc.composite is not None) else 45.0
        safety_grade = (sc.drivers.safety_grade if sc and sc.drivers.safety_grade else None) or 'Moderate'
        flags = list(sc.flags) if sc else []
        red_flags = list(sc.drivers.red_flags) if sc else []
        green_flags = list(sc.drivers.green_flags) if sc else []
        liq_pen = float(sc.drivers.liquidity_penalty or 0.0) if sc else 8.0
        illiquid = ('Illiquid' in flags) or liq_pen >= 12.0

        db_metrics = sc.drivers.metrics.model_dump() if sc else {}
        rep = rep_map.get(sym)
        pair = tech_pair_map.get(sym)
        tech_sig = pair[0] if pair else tech_single_map.get(sym)
        prev_tech_sig = pair[1] if pair else None
        mom_metrics = dict(sc.pillars['momentum'].metrics) if (sc and 'momentum' in sc.pillars) else {}
        tech_conf = compute_tech_confluence(
            tech_sig=tech_sig,
            prev_tech_sig=prev_tech_sig,
            momentum_metrics={**db_metrics, **mom_metrics},
            price=px,
        )
        tech_score = float(tech_conf['tech_score']) if tech_conf['tech_score'] is not None else 0.0

        # Reuse persisted scores.fair_value & scores.mos_pct so Optimizer matches Screener/Signals
        # (preserving Bank Justified P/B blend and .X0000 = 0.85 * .N0000 rule).
        eff_fv: Optional[float] = (
            float(sc.fair_value)
            if (sc and sc.fair_value is not None and float(sc.fair_value) > 0)
            else None
        )
        if eff_fv is not None:
            if sc and sc.mos_pct is not None:
                mos_pct = float(sc.mos_pct)
            else:
                mos_pct = ((eff_fv - px) / eff_fv) * 100.0
        else:
            fv = compute_fair_value_and_risk(
                price=px,
                sector=comp.sector or 'Unknown',
                db_metrics=db_metrics,
                report=rep,
                tv=tv,
                tech_sig=tech_sig,
                qual_summary=qual_map.get(sym),
                symbol=sym,
                risk_free_rate=(risk_free_rate_pct / 100.0) if risk_free_rate_pct is not None else None,
            )
            eff_fv = float(fv['fair_value']) if (fv.get('fair_value') is not None and float(fv['fair_value']) > 0) else None
            mos_pct = float(fv['margin_of_safety_pct']) if fv.get('margin_of_safety_pct') is not None else 0.0

        raw_dy = db_metrics.get('dividend_yield')
        if raw_dy is None:
            raw_dy = tv.get('tv_div_yield')
        div_yield_pct = float(raw_dy) if raw_dy is not None else 0.0
        div_yield_pct = clamp(div_yield_pct, 0.0, 20.0)

        raw_pe = db_metrics.get('pe') if db_metrics.get('pe') is not None else tv.get('tv_pe_ttm')
        pe_val = float(raw_pe) if (raw_pe is not None and float(raw_pe) > 0) else None

        raw_roe = db_metrics.get('roe') if db_metrics.get('roe') is not None else tv.get('tv_roe')
        roe_pct = float(raw_roe) if raw_roe is not None else 10.0
        if abs(roe_pct) <= 1.5:
            roe_pct *= 100.0

        base_safe = SAFETY_BASE_SCORE.get(safety_grade, 60.0)
        conf_adj = 8.0 if confidence == 'High' else (3.0 if confidence == 'Medium' else -8.0)
        stock_safety = clamp(
            base_safe + conf_adj - 0.8 * liq_pen - 5.0 * len(red_flags) + 2.0 * min(3, len(green_flags)),
            0.0,
            100.0,
        )

        # Institutional Phase 1-7 shields & unified conviction blend from persisted drivers_json
        drv = sc.drivers
        beneish_flag = bool(getattr(drv, 'beneish_flag', False))
        value_trap_flag = bool(getattr(drv, 'value_trap_flag', False))
        q_det_flag = bool(getattr(drv, 'quarterly_deterioration_flag', False))
        zv60 = getattr(drv, 'zero_vol_ratio_60d', None)
        mdd252 = getattr(drv, 'max_drawdown_252d', None)
        ivol_ann = getattr(drv, 'ivol_annualized', None)
        inv_conv = getattr(drv, 'investor_conviction_score', None)
        crisis_s = getattr(drv, 'crisis_survival_score', None)
        div_arist = bool(getattr(drv, 'dividend_aristocrat', False))
        rating_note_low = str(getattr(sc, 'rating_note', '') or '').lower()
        is_severely_stale = (
            'Severely stale filing (>18m)' in flags
            or 'severely stale filing' in rating_note_low
        )

        is_trap = (
            safety_grade == 'High Risk'
            or beneish_flag
            or value_trap_flag
            or is_severely_stale
            or (zv60 is not None and float(zv60) > 0.35)
            or (mdd252 is not None and float(mdd252) >= 75.0)
            or any(f in SEVERE_TRAP_FLAGS for f in flags)
            or any(f in SEVERE_TRAP_FLAGS for f in red_flags)
        )

        mos_score = clamp(((mos_pct + 30.0) / 80.0) * 100.0, 0.0, 100.0)
        tech_norm = clamp(((tech_score + 100.0) / 200.0) * 100.0, 0.0, 100.0)
        liq_norm = clamp(100.0 - liq_pen * 6.5, 0.0, 100.0)
        eff_inv_conv = float(inv_conv) if inv_conv is not None else composite
        investability = (
            0.26 * composite
            + 0.16 * eff_inv_conv
            + 0.20 * mos_score
            + 0.20 * stock_safety
            + 0.10 * tech_norm
            + 0.08 * liq_norm
        )
        if q_det_flag:
            investability -= 8.0
        if ivol_ann is not None and float(ivol_ann) > 0.45:
            investability -= 6.0
        if crisis_s is not None and float(crisis_s) >= 80.0:
            investability += 2.0
        if div_arist:
            investability += 2.0
        investability = clamp(investability, 0.0, 100.0)

        div_comp = clamp(div_yield_pct / 100.0, 0.0, 0.12)
        roe_dec = clamp(roe_pct / 100.0, -0.10, 0.30)
        payout_proxy = clamp(div_comp / max(0.04, roe_dec * 0.5), 0.15, 0.65) if roe_dec > 0 else 0.0
        retention = 1.0 - payout_proxy
        sustainable_raw = clamp(roe_dec * retention, -0.05, 0.18)
        growth_comp = 0.60 * sustainable_raw + 0.40 * 0.09
        mos_dec = clamp(mos_pct / 100.0, -0.25, 0.40)
        reversion_comp = (mos_dec * 0.50) / max(1.0, horizon_years)
        exp_return = clamp(div_comp + growth_comp + reversion_comp, -0.05, 0.28)

        de_raw = db_metrics.get('debt_equity') if db_metrics.get('debt_equity') is not None else db_metrics.get('debt_to_equity')
        ic_raw = db_metrics.get('interest_coverage')
        de_val = float(de_raw) if de_raw is not None else None
        ic_val = float(ic_raw) if ic_raw is not None else None
        is_net_cash = (de_val is not None and de_val <= 0.10) or ('Net Cash' in green_flags)
        macro_roe = float(db_metrics['roe']) if db_metrics.get('roe') is not None else 0.0

        out[sym] = _CandidateStock(
            symbol=sym,
            stem=base_symbol(sym),
            name=comp.name,
            sector=_normalize_sector(comp.sector),
            price=px,
            rating=rating,
            confidence=confidence,
            composite=composite,
            safety_grade=safety_grade,
            stock_safety_score=round(stock_safety, 1),
            investability_score=round(investability, 1),
            mos_pct=round(mos_pct, 1),
            div_yield_pct=round(div_yield_pct, 2),
            pe=round(pe_val, 2) if pe_val is not None else None,
            roe_pct=round(macro_roe, 1),
            tech_score=round(tech_score, 1),
            liquidity_penalty=round(liq_pen, 1),
            illiquid=illiquid,
            is_trap=is_trap,
            expected_annual_return=round(exp_return, 4),
            div_component=round(div_comp, 4),
            growth_component=round(growth_comp, 4),
            reversion_component=round(reversion_comp, 4),
            flags=flags,
            red_flags=red_flags,
            debt_to_equity=de_val,
            interest_coverage=ic_val,
            is_net_cash=is_net_cash,
            safety_tier=str(sc.safety_tier or sc.drivers.safety_grade or 'Moderate'),
            market_stage=str(sc.market_stage or ''),
            fair_value=eff_fv,
            net_rr_ratio=sc.net_rr_ratio if sc else None,
            net_rr_block_reason=compute_net_rr_block_reason(sc, px) if sc else None,
            persisted_macro_version=sc.macro_regime_version if sc else None,
            persisted_macro_impact_score=sc.macro_impact_score if sc else None,
            persisted_macro_stance=sc.macro_stance if sc else None,
            persisted_macro_drivers=sc.macro_drivers if sc else None,
            persisted_macro_return_shift_pct=sc.macro_return_shift_pct if sc else None,
            persisted_macro_price_bear=sc.macro_price_bear if sc else None,
            persisted_macro_price_base=sc.macro_price_base if sc else None,
            persisted_macro_price_bull=sc.macro_price_bull if sc else None,
            persisted_macro_downside_risk_pct=sc.macro_downside_risk_pct if sc else None,
            persisted_macro_risk_level=sc.macro_risk_level if sc else None,
            persisted_macro_risk_reward_ratio=sc.macro_risk_reward_ratio if sc else None,
        )
    return out


def _compute_stock_macro_overlay(
    c: _CandidateStock,
    macro_snap: Dict[str, Any],
) -> Tuple[float, str, float, str]:
    return compute_stock_macro_overlay(
        sector=c.sector,
        macro_snap=macro_snap,
        debt_to_equity=c.debt_to_equity,
        interest_coverage=c.interest_coverage,
        is_net_cash=c.is_net_cash,
        mos_pct=c.mos_pct,
        roe_pct=c.roe_pct,
    )


def _compute_fallback_annual_vol(symbol: str) -> Optional[float]:
    bars = get_prices_by_symbol(symbol)
    closes = [
        float(b.close)
        for b in sorted(bars, key=lambda x: str(x.date))
        if b.close is not None and float(b.close) > 0
    ]
    if len(closes) < 21:
        return None
    lrs = [
        max(-0.25, min(0.25, math.log(closes[i] / closes[i - 1])))
        for i in range(1, len(closes))
    ]
    mean_lr = sum(lrs) / len(lrs)
    var_lr = sum((x - mean_lr) ** 2 for x in lrs) / max(1, len(lrs) - 1)
    daily_vol = math.sqrt(max(0.0, var_lr))
    return (daily_vol * math.sqrt(252.0)) if daily_vol > 0.0 else None


def _apply_macro_overlay_to_universe(
    universe: Dict[str, _CandidateStock],
    macro_snap: Dict[str, Any],
    *,
    has_override: bool = False,
) -> None:
    active_ver = str(macro_snap.get('macro_regime_version') or 'top10_v2_calibrated')
    for c in universe.values():
        can_reuse_persisted = (
            not has_override
            and c.persisted_macro_version == active_ver
            and c.persisted_macro_impact_score is not None
            and c.persisted_macro_risk_level is not None
        )
        if can_reuse_persisted:
            impact_score = float(c.persisted_macro_impact_score)  # type: ignore[arg-type]
            stance = str(c.persisted_macro_stance or 'Neutral')
            ret_adj_pct = float(c.persisted_macro_return_shift_pct or 0.0)
            drivers = str(c.persisted_macro_drivers or '')
            c.macro_impact_score = impact_score
            c.macro_stance = stance
            c.macro_return_adj_pct = ret_adj_pct
            c.macro_drivers = drivers
            c.macro_downside_risk_pct = c.persisted_macro_downside_risk_pct
            c.macro_risk_level = c.persisted_macro_risk_level
            c.macro_price_bear = c.persisted_macro_price_bear
            c.macro_price_base = c.persisted_macro_price_base
            c.macro_price_bull = c.persisted_macro_price_bull
            c.macro_risk_reward_ratio = c.persisted_macro_risk_reward_ratio
        else:
            band = compute_stock_macro_price_band(
                price=c.price,
                sector=c.sector,
                macro_snap=macro_snap,
                fair_value=c.fair_value,
                mos_pct=c.mos_pct,
                base_annual_vol=_compute_fallback_annual_vol(c.symbol),
                debt_to_equity=c.debt_to_equity,
                interest_coverage=c.interest_coverage,
                is_net_cash=c.is_net_cash,
                roe_pct=c.roe_pct,
                flags=c.flags,
                symbol=c.symbol,
            )
            impact_score = float(band['macro_impact_score'])
            stance = str(band['macro_stance'])
            ret_adj_pct = float(band['macro_return_shift_pct'])
            drivers = str(band['macro_drivers'])
            c.macro_impact_score = impact_score
            c.macro_stance = stance
            c.macro_return_adj_pct = ret_adj_pct
            c.macro_drivers = drivers
            c.macro_downside_risk_pct = band['macro_downside_risk_pct']
            c.macro_risk_level = band['macro_risk_level']
            c.macro_price_bear = band['macro_price_bear']
            c.macro_price_base = band['macro_price_base']
            c.macro_price_bull = band['macro_price_bull']
            c.macro_risk_reward_ratio = band['macro_risk_reward_ratio']
        macro_norm = clamp((impact_score + 100.0) / 2.0, 0.0, 100.0)
        risk_penalty = 3.5 if c.macro_risk_level == 'High' else (1.5 if c.macro_risk_level == 'Elevated' else 0.0)
        c.investability_score = round(clamp(0.87 * c.investability_score + 0.13 * macro_norm - risk_penalty, 0.0, 100.0), 1)
        c.expected_annual_return = round(clamp(c.expected_annual_return + (ret_adj_pct / 100.0), -0.08, 0.30), 4)


def _build_return_matrix(
    symbols: Sequence[str],
    universe: Dict[str, _CandidateStock],
    lookback_bars: int = 750,
) -> Tuple[np.ndarray, np.ndarray, Dict[str, List[Tuple[str, float]]]]:
    n = len(symbols)
    if n == 0:
        return np.zeros((0, 0)), np.zeros(0), {}

    ret_maps: Dict[str, Dict[str, float]] = {}
    price_series: Dict[str, List[Tuple[str, float]]] = {}
    sector_vols: Dict[str, List[float]] = {}

    for sym in symbols:
        bars = get_prices_by_symbol(sym, lookback_bars)
        bars_sorted = sorted((b for b in bars if b.close and b.close > 0), key=lambda b: b.date)
        price_series[sym] = [(b.date, float(b.close)) for b in bars_sorted]
        r_map: Dict[str, float] = {}
        for i in range(1, len(bars_sorted)):
            prev_c = bars_sorted[i - 1].close
            cur_c = bars_sorted[i].close
            if prev_c > 0 and cur_c > 0:
                lr = clamp(math.log(cur_c / prev_c), -0.25, 0.25)
                r_map[bars_sorted[i].date] = lr
        ret_maps[sym] = r_map
        if len(r_map) >= 20:
            daily_vol = float(np.std(list(r_map.values()), ddof=1))
            sec = universe[sym].sector if sym in universe else 'Unknown'
            sector_vols.setdefault(sec, []).append(daily_vol)

    all_vols = [v for vs in sector_vols.values() for v in vs]
    global_daily_vol = float(np.median(all_vols)) if all_vols else 0.016

    daily_vols = np.zeros(n)
    for idx, sym in enumerate(symbols):
        r_map = ret_maps[sym]
        if len(r_map) >= 20:
            daily_vols[idx] = max(0.004, float(np.std(list(r_map.values()), ddof=1)))
        else:
            sec = universe[sym].sector if sym in universe else 'Unknown'
            sec_list = sector_vols.get(sec, [])
            daily_vols[idx] = float(np.median(sec_list)) if sec_list else global_daily_vol

    corr = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            ri = ret_maps[symbols[i]]
            rj = ret_maps[symbols[j]]
            common = [d for d in ri.keys() if d in rj]
            if len(common) >= 20:
                xi = np.array([ri[d] for d in common], dtype=float)
                xj = np.array([rj[d] for d in common], dtype=float)
                si = float(np.std(xi, ddof=1))
                sj = float(np.std(xj, ddof=1))
                if si > 1e-8 and sj > 1e-8:
                    c_val = float(np.corrcoef(xi, xj)[0, 1])
                    if not math.isfinite(c_val):
                        c_val = 0.25
                    c_val = clamp(c_val, -0.5, 0.92)
                else:
                    c_val = 0.25
            else:
                same_sec = (
                    symbols[i] in universe
                    and symbols[j] in universe
                    and universe[symbols[i]].sector == universe[symbols[j]].sector
                )
                c_val = 0.45 if same_sec else 0.22
            corr[i, j] = c_val
            corr[j, i] = c_val

    cov_sample = np.outer(daily_vols, daily_vols) * corr
    prior_corr = np.full((n, n), 0.25)
    np.fill_diagonal(prior_corr, 1.0)
    cov_target = np.outer(daily_vols, daily_vols) * prior_corr
    cov_reg = 0.75 * cov_sample + 0.25 * cov_target

    eigvals, eigvecs = np.linalg.eigh(cov_reg)
    eigvals = np.maximum(eigvals, 1e-6)
    cov_psd = (eigvecs * eigvals) @ eigvecs.T
    cov_psd = 0.5 * (cov_psd + cov_psd.T)

    return cov_psd, daily_vols, price_series


def _project_weights_with_caps(
    raw_weights: Dict[str, float],
    sectors_by_sym: Dict[str, str],
    max_stock_weight: float,
    max_sector_weight: float,
) -> Dict[str, float]:
    if not raw_weights:
        return {}
    syms = list(raw_weights.keys())
    n = len(syms)
    unique_sectors = set(sectors_by_sym[s] for s in syms)
    eff_stock_cap = max(max_stock_weight, 1.0 / max(1, n) + 1e-6)
    eff_sector_cap = max(max_sector_weight, 1.0 / max(1, len(unique_sectors)) + 1e-6)

    w = {s: max(0.0, float(raw_weights[s])) for s in syms}
    total = sum(w.values())
    if total <= 0:
        w = {s: 1.0 / n for s in syms}
    else:
        w = {s: v / total for s, v in w.items()}

    for _ in range(40):
        changed = False
        for s in syms:
            if w[s] > eff_stock_cap + 1e-9:
                w[s] = eff_stock_cap
                changed = True

        sec_totals: Dict[str, float] = {}
        for s in syms:
            sec = sectors_by_sym[s]
            sec_totals[sec] = sec_totals.get(sec, 0.0) + w[s]

        for sec, stot in sec_totals.items():
            if stot > eff_sector_cap + 1e-9 and stot > 0:
                scale = eff_sector_cap / stot
                for s in syms:
                    if sectors_by_sym[s] == sec:
                        w[s] *= scale
                changed = True

        cur_sum = sum(w.values())
        deficit = 1.0 - cur_sum
        if deficit > 1e-7:
            sec_totals = {}
            for s in syms:
                sec = sectors_by_sym[s]
                sec_totals[sec] = sec_totals.get(sec, 0.0) + w[s]
            eligible = [
                s
                for s in syms
                if w[s] < eff_stock_cap - 1e-7 and sec_totals[sectors_by_sym[s]] < eff_sector_cap - 1e-7
            ]
            if eligible:
                elig_sum = sum(w[s] for s in eligible)
                for s in eligible:
                    add_share = (w[s] / elig_sum) if elig_sum > 0 else (1.0 / len(eligible))
                    sec = sectors_by_sym[s]
                    headroom = min(eff_stock_cap - w[s], eff_sector_cap - sec_totals[sec])
                    delta = min(headroom, deficit * add_share)
                    w[s] += max(0.0, delta)
                    sec_totals[sec] += max(0.0, delta)
                changed = True

        if not changed and abs(sum(w.values()) - 1.0) <= 1e-6:
            break

    final_sum = sum(w.values())
    if final_sum > 0:
        w = {s: v / final_sum for s, v in w.items()}
    return w


def _adaptive_holdings_count(budget_lkr: float, profile_default: int) -> int:
    if budget_lkr < 30_000.0:
        return 3 if budget_lkr < 15_000.0 else 4
    if budget_lkr <= 100_000.0:
        return 5
    if budget_lkr <= 300_000.0:
        return min(7, max(5, profile_default))
    return max(7, min(10, profile_default))


SEVERITY_EXCLUDED_RATINGS = {'Sell', 'Strong Sell', 'Insufficient data'}


def evaluate_optimizer_eligibility(
    score_row: Any,
    *,
    exclude_illiquid: bool = True,
    min_confidence: str = 'Medium',
) -> Dict[str, Any]:
    """Shared Institutional Trap Shield diagnostics matching _select_diversified_candidates()."""
    if score_row is None:
        return {'optimizer_eligible': False, 'optimizer_exclusion_reason': 'No score'}

    if isinstance(score_row, dict):
        rating = str(score_row.get('rating') or 'Insufficient data')
        confidence = str(score_row.get('confidence') or 'Low')
        safety_tier = str(score_row.get('safety_tier') or score_row.get('safety_grade') or 'Moderate')
        market_stage = str(score_row.get('market_stage') or '')
        flags = list(score_row.get('flags') or [])
        red_flags = list(score_row.get('red_flags') or [])
        drv = score_row.get('drivers') if isinstance(score_row.get('drivers'), dict) else {}
        beneish_flag = bool(score_row.get('beneish_flag') or drv.get('beneish_flag'))
        value_trap_flag = bool(score_row.get('value_trap_flag') or drv.get('value_trap_flag'))
        zv60 = score_row.get('zero_vol_ratio_60d') if score_row.get('zero_vol_ratio_60d') is not None else drv.get('zero_vol_ratio_60d')
        mdd252 = score_row.get('max_drawdown_252d') if score_row.get('max_drawdown_252d') is not None else drv.get('max_drawdown_252d')
        liq_pen = float(score_row.get('liquidity_penalty') if score_row.get('liquidity_penalty') is not None else (drv.get('liquidity_penalty') or 0.0))
        rating_note = str(score_row.get('rating_note') or '')
    else:
        drv_obj = getattr(score_row, 'drivers', None)
        rating = str(getattr(score_row, 'rating', 'Insufficient data') or 'Insufficient data')
        confidence = str(getattr(score_row, 'confidence', 'Low') or 'Low')
        safety_tier = str(getattr(score_row, 'safety_tier', None) or getattr(drv_obj, 'safety_grade', None) or 'Moderate')
        market_stage = str(getattr(score_row, 'market_stage', '') or '')
        flags = list(getattr(score_row, 'flags', None) or [])
        red_flags = list(getattr(drv_obj, 'red_flags', None) or [])
        beneish_flag = bool(getattr(drv_obj, 'beneish_flag', False))
        value_trap_flag = bool(getattr(drv_obj, 'value_trap_flag', False))
        zv60 = getattr(drv_obj, 'zero_vol_ratio_60d', None)
        mdd252 = getattr(drv_obj, 'max_drawdown_252d', None)
        liq_pen = float(getattr(drv_obj, 'liquidity_penalty', 0.0) or 0.0)
        rating_note = str(getattr(score_row, 'rating_note', '') or '')

    reasons: List[str] = []
    if rating in SEVERITY_EXCLUDED_RATINGS:
        reasons.append(f'Rating: {rating}')
    if safety_tier in ('Caution', 'High Risk'):
        reasons.append(f'Safety: {safety_tier}')
    if exclude_illiquid and (('Illiquid' in flags) or liq_pen >= 12.0):
        reasons.append('Illiquid')
    if zv60 is not None and float(zv60) > 0.35:
        reasons.append('Low trading days (>35% zero-vol)')
    if mdd252 is not None and float(mdd252) >= 75.0:
        reasons.append(f'Extreme drawdown ({float(mdd252):.0f}%)')
    if beneish_flag:
        reasons.append('Beneish risk')
    if value_trap_flag:
        reasons.append('Value trap')
    if 'Severely stale filing (>18m)' in flags or 'severely stale filing' in rating_note.lower():
        reasons.append('Stale filing (>18m)')
    if any(f in SEVERE_TRAP_FLAGS for f in flags) or any(f in SEVERE_TRAP_FLAGS for f in red_flags):
        reasons.append('Severe distress/audit flag')
    if market_stage.startswith('Stage 3') or market_stage.startswith('Stage 4'):
        reasons.append(market_stage)
    if CONFIDENCE_RANK.get(confidence, 1) < CONFIDENCE_RANK.get(min_confidence, 2):
        reasons.append(f'Low confidence ({confidence})')

    return {
        'optimizer_eligible': len(reasons) == 0,
        'optimizer_exclusion_reason': '; '.join(reasons) if reasons else None,
    }


def _select_diversified_candidates(
    universe: Dict[str, _CandidateStock],
    profile: RiskProfile,
    max_sector_weight: float,
    max_stock_weight: float,
    target_holdings_count: int,
    min_safety_score: float,
    exclude_illiquid: bool,
    min_confidence: str,
    budget_lkr: Optional[float] = None,
    fee_rate: float = 0.0112,
    excluded_symbols: Optional[set[str]] = None,
    strict_buy_only: bool = False,
) -> List[_CandidateStock]:
    min_conf_rank = CONFIDENCE_RANK.get(min_confidence, 2)
    pool: List[_CandidateStock] = []
    for c in universe.values():
        if exclude_illiquid and c.illiquid:
            continue
        if c.is_trap:
            continue
        if c.rating in ('Sell', 'Strong Sell', 'Insufficient data'):
            continue
        if c.safety_tier in ('Caution', 'High Risk'):
            continue
        if c.market_stage.startswith('Stage 3') or c.market_stage.startswith('Stage 4'):
            continue
        if CONFIDENCE_RANK.get(c.confidence, 1) < min_conf_rank:
            continue
        if c.stock_safety_score < min_safety_score:
            continue
        pool.append(c)

    if strict_buy_only:
        buy_pool = [c for c in pool if c.rating in ('Buy', 'Strong Buy')]
        if len(buy_pool) >= min(3, target_holdings_count):
            pool = buy_pool

    if len(pool) < max(3, min(5, target_holdings_count)):
        fallback_pool = [
            c
            for c in universe.values()
            if (not exclude_illiquid or not c.illiquid)
            and not c.is_trap
            and c.safety_tier not in ('Caution', 'High Risk')
            and not (c.market_stage.startswith('Stage 3') or c.market_stage.startswith('Stage 4'))
            and c.rating not in ('Sell', 'Strong Sell', 'Insufficient data')
        ]
        if fallback_pool:
            pool = fallback_pool

    if not pool:
        pool = [c for c in universe.values() if not c.is_trap]

    by_stem: Dict[str, _CandidateStock] = {}
    for c in sorted(pool, key=lambda x: (-x.investability_score, 0 if x.symbol.endswith('.N0000') else 1)):
        if excluded_symbols and c.symbol in excluded_symbols:
            continue
        if c.stem not in by_stem:
            by_stem[c.stem] = c

    deduped = list(by_stem.values())
    if budget_lkr is not None and budget_lkr > 0.0:
        net_budget = budget_lkr / (1.0 + max(0.0, fee_rate))
        slot_budget = (net_budget / max(1, target_holdings_count)) * 0.85
        affordable_deduped = [c for c in deduped if c.price > 0.0 and c.price <= slot_budget]
        if len(affordable_deduped) >= min(3, target_holdings_count):
            deduped = affordable_deduped
        else:
            loose_affordable = [c for c in deduped if c.price > 0.0 and c.price * (1.0 + max(0.0, fee_rate)) <= budget_lkr]
            if loose_affordable:
                deduped = loose_affordable

    by_sector: Dict[str, List[_CandidateStock]] = {}
    for c in deduped:
        by_sector.setdefault(c.sector, []).append(c)
    for sec in by_sector:
        by_sector[sec].sort(key=lambda x: x.investability_score, reverse=True)

    ranked_sectors = sorted(
        by_sector.keys(),
        key=lambda sec: sum(x.investability_score for x in by_sector[sec][:2]) / min(2, len(by_sector[sec])),
        reverse=True,
    )

    selected: List[_CandidateStock] = []
    selected_syms: set[str] = set()
    if budget_lkr is not None and budget_lkr <= 100_000.0 and target_holdings_count <= 5 and len(ranked_sectors) >= target_holdings_count:
        max_per_sector = 1
    else:
        max_per_sector = max(1, min(3, math.ceil(max_sector_weight / max(0.05, max_stock_weight))))

    for round_idx in range(max_per_sector):
        for sec in ranked_sectors:
            if len(selected) >= target_holdings_count:
                break
            cands = by_sector[sec]
            if round_idx < len(cands) and cands[round_idx].symbol not in selected_syms:
                selected.append(cands[round_idx])
                selected_syms.add(cands[round_idx].symbol)
        if len(selected) >= target_holdings_count:
            break

    if len(selected) < target_holdings_count:
        remaining = sorted(
            (c for c in deduped if c.symbol not in selected_syms),
            key=lambda x: x.investability_score,
            reverse=True,
        )
        for c in remaining:
            if len(selected) >= target_holdings_count:
                break
            selected.append(c)
            selected_syms.add(c.symbol)

    return selected


def _compute_portfolio_analytics(
    weights: Dict[str, float],
    universe: Dict[str, _CandidateStock],
    risk_free_rate_pct: float,
    volatility_multiplier: float = 1.0,
) -> Dict[str, Any]:
    syms = [s for s, w in weights.items() if w > 1e-6 and s in universe]
    if not syms:
        return {
            'safety_score': 0.0,
            'safety_grade': 'D',
            'hhi_sector': 1.0,
            'effective_sectors': 0.0,
            'avg_correlation': 0.0,
            'annualized_volatility_pct': 0.0,
            'expected_cagr_pct': 0.0,
            'sharpe_ratio': 0.0,
            'sortino_ratio': 0.0,
            'historical_max_drawdown_pct': 0.0,
            'weighted_mos_pct': 0.0,
            'weighted_div_yield_pct': 0.0,
            'weighted_pe': None,
            'sector_weights': {},
        }

    total_w = sum(weights[s] for s in syms)
    w_norm = {s: weights[s] / total_w for s in syms}
    w_vec = np.array([w_norm[s] for s in syms], dtype=float)

    cov_daily, daily_vols, price_series = _build_return_matrix(syms, universe)
    vol_mult = clamp(float(volatility_multiplier), 0.75, 1.60)
    cov_ann = cov_daily * 252.0 * (vol_mult ** 2)
    port_var = float(w_vec.T @ cov_ann @ w_vec)
    ann_vol = math.sqrt(max(1e-8, port_var))

    corr_sum = 0.0
    corr_weight_sum = 0.0
    for i in range(len(syms)):
        for j in range(i + 1, len(syms)):
            denom = max(1e-10, daily_vols[i] * daily_vols[j])
            c_ij = clamp(float(cov_daily[i, j]) / denom, -1.0, 1.0)
            pw = w_vec[i] * w_vec[j]
            corr_sum += pw * c_ij
            corr_weight_sum += pw
    avg_corr = (corr_sum / corr_weight_sum) if corr_weight_sum > 0 else 0.0

    sector_weights: Dict[str, float] = {}
    for s in syms:
        sec = universe[s].sector
        sector_weights[sec] = sector_weights.get(sec, 0.0) + w_norm[s]
    hhi = sum(sw * sw for sw in sector_weights.values())
    eff_sectors = (1.0 / hhi) if hhi > 0 else 0.0

    exp_cagr = sum(w_norm[s] * universe[s].expected_annual_return for s in syms)
    rf_dec = risk_free_rate_pct / 100.0
    sharpe = (exp_cagr - rf_dec) / max(0.02, ann_vol)

    date_maps: Dict[str, Dict[str, float]] = {}
    for s in syms:
        bars = price_series.get(s, [])
        d_map: Dict[str, float] = {}
        for i in range(1, len(bars)):
            if bars[i - 1][1] > 0:
                d_map[bars[i][0]] = clamp((bars[i][1] / bars[i - 1][1]) - 1.0, -0.25, 0.25)
        date_maps[s] = d_map

    all_dates = sorted({d for dm in date_maps.values() for d in dm.keys()})[-365:]
    port_daily_rets: List[float] = []
    for d in all_dates:
        avail = [(s, w_norm[s], date_maps[s][d]) for s in syms if d in date_maps[s]]
        if not avail:
            continue
        w_avail = sum(a[1] for a in avail)
        if w_avail >= 0.40:
            port_daily_rets.append(sum((a[1] / w_avail) * a[2] for a in avail))

    max_dd = 0.0
    if len(port_daily_rets) >= 5:
        eq = 1.0
        peak = 1.0
        for r in port_daily_rets:
            eq *= 1.0 + r
            if eq > peak:
                peak = eq
            dd = (eq - peak) / peak
            if dd < max_dd:
                max_dd = dd
        downside = [min(0.0, r) for r in port_daily_rets]
        down_dev = math.sqrt(sum(x * x for x in downside) / len(downside)) * math.sqrt(252.0)
    else:
        max_dd = -min(0.45, ann_vol * 1.4)
        down_dev = ann_vol * 0.72

    sortino = (exp_cagr - rf_dec) / max(0.02, down_dev)

    w_fund_safety = sum(w_norm[s] * universe[s].stock_safety_score for s in syms)
    w_liq = sum(w_norm[s] * clamp(100.0 - universe[s].liquidity_penalty * 6.5, 0.0, 100.0) for s in syms)
    div_score = clamp((1.0 - hhi) * 110.0, 0.0, 100.0)
    vol_score = clamp(100.0 - (ann_vol * 100.0 - 10.0) * 2.5, 15.0, 100.0)
    dd_score = clamp(100.0 - abs(max_dd) * 180.0, 15.0, 100.0)
    corr_score = clamp((1.0 - max(0.0, avg_corr)) * 100.0, 10.0, 100.0)
    safety_score = clamp(
        0.35 * w_fund_safety
        + 0.25 * div_score
        + 0.12 * vol_score
        + 0.08 * dd_score
        + 0.10 * corr_score
        + 0.10 * w_liq,
        0.0,
        100.0,
    )

    w_mos = sum(w_norm[s] * universe[s].mos_pct for s in syms)
    w_dy = sum(w_norm[s] * universe[s].div_yield_pct for s in syms)
    pe_pairs = [(w_norm[s], universe[s].pe) for s in syms if universe[s].pe is not None and universe[s].pe > 0]
    w_pe = None
    if pe_pairs:
        pe_w_sum = sum(p[0] for p in pe_pairs)
        w_pe = round(sum(p[0] * p[1] for p in pe_pairs) / pe_w_sum, 2) if pe_w_sum > 0 else None

    return {
        'safety_score': round(safety_score, 1),
        'safety_grade': _safety_grade_from_score(safety_score),
        'hhi_sector': round(hhi, 4),
        'effective_sectors': round(eff_sectors, 2),
        'avg_correlation': round(avg_corr, 3),
        'annualized_volatility_pct': round(ann_vol * 100.0, 2),
        'expected_cagr_pct': round(exp_cagr * 100.0, 2),
        'sharpe_ratio': round(sharpe, 2),
        'sortino_ratio': round(sortino, 2),
        'historical_max_drawdown_pct': round(max_dd * 100.0, 2),
        'weighted_mos_pct': round(w_mos, 1),
        'weighted_div_yield_pct': round(w_dy, 2),
        'weighted_pe': w_pe,
        'sector_weights': {k: round(v * 100.0, 2) for k, v in sorted(sector_weights.items(), key=lambda kv: -kv[1])},
    }


def _solve_monthly_xirr_pct(
    initial_capital: float,
    monthly_sip: float,
    total_months: int,
    ending_value: float,
) -> float:
    if total_months <= 0 or ending_value <= 0:
        return 0.0
    total_in = initial_capital + monthly_sip * total_months
    if total_in <= 0:
        return 0.0
    if monthly_sip <= 0:
        yrs = total_months / 12.0
        return round(((ending_value / initial_capital) ** (1.0 / yrs) - 1.0) * 100.0, 2)

    def _npv(rm: float) -> float:
        base = 1.0 + rm
        if base <= 1e-6:
            return 1e18
        if abs(rm) < 1e-8:
            pv_sip = monthly_sip * total_months
        else:
            pv_sip = monthly_sip * (1.0 - (base ** (-total_months))) / rm
        pv_end = ending_value * (base ** (-total_months))
        return pv_end - initial_capital - pv_sip

    lo, hi = -0.25, 0.25
    if _npv(lo) < 0:
        return -95.0
    if _npv(hi) > 0:
        hi = 0.60
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        if _npv(mid) > 0:
            lo = mid
        else:
            hi = mid
    rm_sol = 0.5 * (lo + hi)
    ann = ((1.0 + rm_sol) ** 12.0 - 1.0) * 100.0
    return round(clamp(ann, -95.0, 250.0), 2)


def _simulate_multi_horizon_forecast(
    weights: Dict[str, float],
    universe: Dict[str, _CandidateStock],
    initial_capital_lkr: float,
    monthly_sip_lkr: float,
    horizon_years: float,
    risk_free_rate_pct: float,
    n_paths: int = 2500,
    volatility_multiplier: float = 1.0,
    execution_plan: Optional[Dict[str, Any]] = None,
    current_values: Optional[Dict[str, float]] = None,
    include_cse_fees: bool = True,
    fee_rate_pct: float = 1.12,
    dividend_wht_pct: float = 15.0,
    reinvest_dividends: bool = True,
    expected_inflation_pct: float = 5.5,
    strict_buy_only: Optional[bool] = None,
) -> Dict[str, Any]:
    syms = [s for s, w in weights.items() if w > 1e-6 and s in universe]
    total_months = max(6, int(round(horizon_years * 12)))
    eff_years = total_months / 12.0
    eff_fee_pct = round(clamp(float(fee_rate_pct), 0.0, 10.0), 4) if include_cse_fees else 0.0
    buy_fee_rate = eff_fee_pct / 100.0
    wht_rate = clamp(float(dividend_wht_pct), 0.0, 50.0) / 100.0
    infl_rate = clamp(float(expected_inflation_pct), 0.0, 40.0) / 100.0

    if not syms or initial_capital_lkr <= 0:
        return {
            'horizon_years': horizon_years,
            'monthly_sip_lkr': monthly_sip_lkr,
            'total_contributed_lkr': round(initial_capital_lkr + monthly_sip_lkr * total_months, 2),
            'expected_annual_dividend_lkr': 0.0,
            'expected_total_net_dividends_lkr': 0.0,
            'expected_total_fees_paid_lkr': 0.0,
            'prob_positive_return_pct': 0.0,
            'prob_beat_rf_pct': 0.0,
            'dividend_wht_pct': round(wht_rate * 100.0, 2),
            'reinvest_dividends': bool(reinvest_dividends),
            'expected_inflation_pct': round(infl_rate * 100.0, 2),
            'buy_sell_fee_pct': eff_fee_pct,
            'terminal_values': {'p10': 0.0, 'p25': 0.0, 'p50': 0.0, 'p75': 0.0, 'p90': 0.0},
            'real_terminal_values': {'p10': 0.0, 'p25': 0.0, 'p50': 0.0, 'p75': 0.0, 'p90': 0.0},
            'net_exit_p50_lkr': 0.0,
            'estimated_exit_fee_lkr': 0.0,
            'terminal_cagr_pct': {'p10': 0.0, 'p25': 0.0, 'p50': 0.0, 'p75': 0.0, 'p90': 0.0},
            'expected_cagr_p10': 0.0,
            'expected_cagr_p50': 0.0,
            'expected_cagr_p90': 0.0,
            'xirr_p10_pct': 0.0,
            'xirr_p50_pct': 0.0,
            'xirr_p90_pct': 0.0,
            'trajectory': [],
            'yearly_points': [],
            'stock_forecasts': [],
            'historical_backtest': [],
        }

    total_w = sum(weights[s] for s in syms)
    w_vec = np.array([weights[s] / total_w for s in syms], dtype=float)
    n_stocks = len(syms)
    cov_daily, _, price_series = _build_return_matrix(syms, universe)
    vol_mult = clamp(float(volatility_multiplier), 0.75, 1.60)
    cov_monthly = cov_daily * 21.0 * (vol_mult ** 2)
    chol = np.linalg.cholesky(cov_monthly)

    p0 = np.array([max(0.1, float(universe[s].price)) for s in syms], dtype=float)
    div_yield_ann = np.array([clamp(float(universe[s].div_component), 0.0, 0.12) for s in syms], dtype=float)
    price_ann = np.array(
        [clamp(float(universe[s].expected_annual_return) - float(universe[s].div_component), -0.08, 0.25) for s in syms],
        dtype=float,
    )
    vol_ann = np.sqrt(np.maximum(1e-8, np.diag(cov_daily) * 252.0)) * vol_mult
    base_drift_m = (price_ann - 0.5 * (vol_ann ** 2)) / 12.0

    q_init = np.zeros(n_stocks, dtype=float)
    plan_shares: Dict[str, int] = {}
    if execution_plan and isinstance(execution_plan.get('sectors'), list):
        for sec in execution_plan['sectors']:
            for st in sec.get('stocks') or []:
                plan_shares[str(st['symbol'])] = int(st.get('exact_shares') or 0)

    held_map = current_values or {}
    for i, s in enumerate(syms):
        held_sh = int(float(held_map.get(s, 0.0)) // p0[i]) if p0[i] > 0 else 0
        buy_sh = int(plan_shares.get(s, 0))
        q_init[i] = max(0, held_sh + buy_sh)

    init_fees_paid = float(execution_plan.get('estimated_fees_lkr') or 0.0) if execution_plan else 0.0
    if np.sum(q_init) == 0 and initial_capital_lkr > 0:
        net_init = initial_capital_lkr / (1.0 + buy_fee_rate)
        q_init = np.floor((net_init * w_vec) / p0)
        gross_init = float(np.sum(q_init * p0))
        init_fees_paid = round(gross_init * buy_fee_rate, 2)
        cash_init = max(0.0, initial_capital_lkr - gross_init - init_fees_paid)
    elif execution_plan and not held_map:
        cash_init = float(execution_plan.get('unallocated_cash_lkr') or 0.0)
    else:
        spent_init = float(np.sum(q_init * p0)) + init_fees_paid
        cash_init = max(0.0, initial_capital_lkr - spent_init)

    rng = np.random.default_rng(42)
    df = 5.0
    t_scale = math.sqrt((df - 2.0) / df)

    log_p0 = np.log(p0)
    log_p = np.broadcast_to(log_p0, (n_paths, n_stocks)).copy()
    fund_log_p = log_p0.copy()
    Q = np.broadcast_to(q_init, (n_paths, n_stocks)).copy()
    cash_bucket = np.full(n_paths, cash_init, dtype=float)
    cum_net_divs_stock = np.zeros((n_paths, n_stocks), dtype=float)
    cum_fees_paid = np.full(n_paths, init_fees_paid, dtype=float)

    rf_monthly = (risk_free_rate_pct / 100.0) / 12.0
    rf_terminal = float(initial_capital_lkr)

    snapshots: Dict[int, np.ndarray] = {0: np.sum(Q * p0, axis=1) + cash_bucket}
    contributed_at_month: Dict[int, float] = {0: float(initial_capital_lkr)}

    for m in range(1, total_months + 1):
        z = rng.standard_normal((n_paths, n_stocks))
        chi2 = rng.chisquare(df, size=(n_paths, 1))
        shocks = np.clip((z / np.sqrt(chi2 / df)) * t_scale, -4.0, 4.0)
        log_p = log_p + base_drift_m - 0.025 * (log_p - fund_log_p) + (shocks @ chol.T)
        fund_log_p = fund_log_p + (price_ann / 12.0)
        P = np.exp(np.clip(log_p, log_p0 - 3.0, log_p0 + 3.5))

        if m % 6 == 0:
            gross_divs = Q * P * (div_yield_ann / 2.0)
            net_divs = gross_divs * (1.0 - wht_rate)
            cum_net_divs_stock += net_divs
            path_div_cash = np.sum(net_divs, axis=1)
            if reinvest_dividends:
                cash_bucket += path_div_cash

        if monthly_sip_lkr > 0:
            cash_bucket += monthly_sip_lkr

        if np.any(cash_bucket > 1.0):
            equity_vals = Q * P
            port_eq = np.sum(equity_vals, axis=1, keepdims=True)
            cur_w = np.where(port_eq > 0.0, equity_vals / np.maximum(port_eq, 1e-8), w_vec)
            deficit = np.maximum(0.0, w_vec - cur_w)
            def_sum = np.sum(deficit, axis=1, keepdims=True)
            norm_def = np.where(def_sum > 1e-8, deficit / np.maximum(def_sum, 1e-8), w_vec)
            buy_w = 0.70 * norm_def + 0.30 * w_vec
            net_avail = cash_bucket[:, None] / (1.0 + buy_fee_rate)
            alloc_lkr = net_avail * buy_w
            new_shares = np.floor(alloc_lkr / np.maximum(P, 1e-6))
            gross_buy = np.sum(new_shares * P, axis=1)
            fee_buy = gross_buy * buy_fee_rate
            total_buy = gross_buy + fee_buy
            Q += new_shares
            cash_bucket -= total_buy
            cum_fees_paid += fee_buy

        rf_terminal = rf_terminal * (1.0 + rf_monthly) + monthly_sip_lkr
        if m % 12 == 0 or m == total_months:
            snapshots[m] = np.sum(Q * P, axis=1) + cash_bucket
            contributed_at_month[m] = float(initial_capital_lkr) + float(monthly_sip_lkr) * m

    P_final = np.exp(np.clip(log_p, log_p0 - 3.0, log_p0 + 3.5))
    equity_final = np.sum(Q * P_final, axis=1)
    div_uninvested = 0.0 if reinvest_dividends else np.sum(cum_net_divs_stock, axis=1)
    port_values = equity_final + cash_bucket + div_uninvested

    total_contributed = contributed_at_month[total_months]
    p10, p25, p50, p75, p90 = np.percentile(port_values, [10, 25, 50, 75, 90])

    deflator = (1.0 + infl_rate) ** eff_years
    real_values = {
        'p10': round(float(p10) / deflator, 2),
        'p25': round(float(p25) / deflator, 2),
        'p50': round(float(p50) / deflator, 2),
        'p75': round(float(p75) / deflator, 2),
        'p90': round(float(p90) / deflator, 2),
    }

    eq_p50 = float(np.percentile(equity_final, 50))
    exit_fee_p50 = round(eq_p50 * buy_fee_rate, 2)
    net_exit_p50 = round(float(p50) - exit_fee_p50, 2)

    def _cagr(end_val: float, contrib: float, yrs: float) -> float:
        if contrib <= 0 or end_val <= 0 or yrs <= 0:
            return 0.0
        return round(((end_val / contrib) ** (1.0 / yrs) - 1.0) * 100.0, 2)

    xirr_p10 = _solve_monthly_xirr_pct(initial_capital_lkr, monthly_sip_lkr, total_months, float(p10))
    xirr_p50 = _solve_monthly_xirr_pct(initial_capital_lkr, monthly_sip_lkr, total_months, float(p50))
    xirr_p90 = _solve_monthly_xirr_pct(initial_capital_lkr, monthly_sip_lkr, total_months, float(p90))

    trajectory: List[Dict[str, Any]] = []
    for m in sorted(snapshots.keys()):
        arr = snapshots[m]
        yrs = m / 12.0
        c_m = contributed_at_month[m]
        q10, q25, q50, q75, q90 = np.percentile(arr, [10, 25, 50, 75, 90])
        trajectory.append(
            {
                'year': round(yrs, 2),
                'month': m,
                'contributed_lkr': round(c_m, 2),
                'p10_lkr': round(float(q10), 2),
                'p25_lkr': round(float(q25), 2),
                'p50_lkr': round(float(q50), 2),
                'p75_lkr': round(float(q75), 2),
                'p90_lkr': round(float(q90), 2),
            }
        )

    stock_forecasts: List[Dict[str, Any]] = []
    final_vals_by_stock = Q * P_final
    for i, s in enumerate(syms):
        sp10, sp50, sp90 = np.percentile(P_final[:, i], [10, 50, 90])
        sh_p50 = int(round(float(np.percentile(Q[:, i], 50))))
        val_p50 = round(float(np.percentile(final_vals_by_stock[:, i], 50)), 2)
        div_p50 = round(float(np.percentile(cum_net_divs_stock[:, i], 50)), 2)
        stock_forecasts.append(
            {
                'symbol': s,
                'current_price': round(float(p0[i]), 2),
                'p10_price': round(float(sp10), 2),
                'p50_price': round(float(sp50), 2),
                'p90_price': round(float(sp90), 2),
                'expected_final_shares_p50': sh_p50,
                'expected_final_value_p50': val_p50,
                'expected_dividends_net_p50': div_p50,
            }
        )

    w_dy_dec = float(np.sum(w_vec * div_yield_ann))
    exp_annual_div = round(initial_capital_lkr * w_dy_dec * (1.0 - wht_rate), 2)
    exp_total_net_divs = round(float(np.percentile(np.sum(cum_net_divs_stock, axis=1), 50)), 2)
    exp_total_fees = round(float(np.percentile(cum_fees_paid, 50)) + exit_fee_p50, 2)
    prob_pos = round(float(np.mean(port_values > total_contributed) * 100.0), 1)
    prob_rf = round(float(np.mean(port_values > rf_terminal) * 100.0), 1)

    date_maps: Dict[str, Dict[str, float]] = {}
    for s in syms:
        bars = price_series.get(s, [])
        d_map: Dict[str, float] = {}
        for i in range(1, len(bars)):
            if bars[i - 1][1] > 0:
                d_map[bars[i][0]] = clamp((bars[i][1] / bars[i - 1][1]) - 1.0, -0.25, 0.25)
        date_maps[s] = d_map
    bt_dates = sorted({d for dm in date_maps.values() for d in dm.keys()})[-252:]
    hist_bt: List[Dict[str, Any]] = []
    if len(bt_dates) >= 10:
        eq = float(initial_capital_lkr)
        step = max(1, len(bt_dates) // 30)
        for idx, d in enumerate(bt_dates):
            avail = [(s, weights[s] / total_w, date_maps[s][d]) for s in syms if d in date_maps[s]]
            if avail:
                wa = sum(a[1] for a in avail)
                if wa >= 0.40:
                    eq *= 1.0 + sum((a[1] / wa) * a[2] for a in avail)
            if idx % step == 0 or idx == len(bt_dates) - 1:
                hist_bt.append({'date': d, 'portfolio_lkr': round(eq, 2)})

    cagr_p10 = _cagr(float(p10), total_contributed, eff_years)
    cagr_p25 = _cagr(float(p25), total_contributed, eff_years)
    cagr_p50 = _cagr(float(p50), total_contributed, eff_years)
    cagr_p75 = _cagr(float(p75), total_contributed, eff_years)
    cagr_p90 = _cagr(float(p90), total_contributed, eff_years)

    return {
        'horizon_years': round(eff_years, 2),
        'monthly_sip_lkr': round(monthly_sip_lkr, 2),
        'total_contributed_lkr': round(total_contributed, 2),
        'expected_annual_dividend_lkr': exp_annual_div,
        'expected_total_net_dividends_lkr': exp_total_net_divs,
        'expected_total_fees_paid_lkr': exp_total_fees,
        'prob_positive_return_pct': prob_pos,
        'prob_beat_rf_pct': prob_rf,
        'dividend_wht_pct': round(wht_rate * 100.0, 2),
        'reinvest_dividends': bool(reinvest_dividends),
        'expected_inflation_pct': round(infl_rate * 100.0, 2),
        'buy_sell_fee_pct': eff_fee_pct,
        'terminal_values': {
            'p10': round(float(p10), 2),
            'p25': round(float(p25), 2),
            'p50': round(float(p50), 2),
            'p75': round(float(p75), 2),
            'p90': round(float(p90), 2),
        },
        'real_terminal_values': real_values,
        'net_exit_p50_lkr': net_exit_p50,
        'estimated_exit_fee_lkr': exit_fee_p50,
        'terminal_cagr_pct': {
            'p10': cagr_p10,
            'p25': cagr_p25,
            'p50': cagr_p50,
            'p75': cagr_p75,
            'p90': cagr_p90,
        },
        'expected_cagr_p10': cagr_p10,
        'expected_cagr_p50': cagr_p50,
        'expected_cagr_p90': cagr_p90,
        'xirr_p10_pct': xirr_p10,
        'xirr_p50_pct': xirr_p50,
        'xirr_p90_pct': xirr_p90,
        'trajectory': trajectory,
        'yearly_points': trajectory,
        'stock_forecasts': stock_forecasts,
        'historical_backtest': hist_bt,
    }


def _build_execution_plan(
    allocations: List[Dict[str, Any]],
    *,
    mode: OptimizerMode,
    investment_capital_lkr: float,
    new_capital_lkr: Optional[float],
    deploy_capital: float,
    eff_max_stock: float,
    eff_max_sector: float,
    include_cse_fees: bool = True,
    fee_rate_pct: float = 1.12,
    enable_macro_overlay: bool = True,
    macro_override_factors: Optional[Dict[str, float]] = None,
    dividend_wht_pct: float = 15.0,
    reinvest_dividends: bool = True,
    expected_inflation_pct: float = 5.5,
    strict_buy_only: Optional[bool] = None,
) -> Dict[str, Any]:
    if mode == 'new_portfolio':
        planned_budget_lkr = max(0.0, float(investment_capital_lkr))
    elif mode == 'fresh_capital':
        planned_budget_lkr = max(0.0, float(new_capital_lkr if new_capital_lkr is not None else investment_capital_lkr))
    else:
        planned_budget_lkr = max(0.0, sum(float(r.get('action_lkr') or 0.0) for r in allocations if r.get('action') == 'BUY'))

    clamped_fee_pct = round(max(0.0, min(10.0, float(fee_rate_pct))), 4) if include_cse_fees else 0.0
    fee_rate = clamped_fee_pct / 100.0
    net_budget = planned_budget_lkr / (1.0 + fee_rate) if planned_budget_lkr > 0 else 0.0

    buy_rows = [
        r for r in allocations
        if r.get('action') == 'BUY' and float(r.get('price') or 0.0) > 0.0 and float(r.get('action_lkr') or 0.0) > 0.0
    ]

    if not buy_rows or planned_budget_lkr <= 0.0:
        return {
            'planned_budget_lkr': round(planned_budget_lkr, 2),
            'fee_rate_pct': clamped_fee_pct,
            'include_cse_fees': bool(include_cse_fees),
            'gross_share_cost_lkr': 0.0,
            'estimated_fees_lkr': 0.0,
            'total_cash_required_lkr': 0.0,
            'unallocated_cash_lkr': round(planned_budget_lkr, 2),
            'deployment_efficiency_pct': 0.0,
            'total_sectors': 0,
            'total_buy_stocks': 0,
            'total_shares_to_buy': 0,
            'sectors': [],
        }

    total_action_lkr = sum(float(r['action_lkr']) for r in buy_rows)
    cap_base = max(float(deploy_capital), planned_budget_lkr, 1.0)
    stock_cap_lkr = eff_max_stock * cap_base
    sector_cap_lkr = eff_max_sector * cap_base

    sector_existing_lkr: Dict[str, float] = {}
    for r in allocations:
        sec = _normalize_sector(r.get('sector'))
        sector_existing_lkr[sec] = sector_existing_lkr.get(sec, 0.0) + float(r.get('current_lkr') or 0.0)

    target_buy_lkr: Dict[str, float] = {}
    shares: Dict[str, int] = {}
    price_map: Dict[str, float] = {}
    row_map: Dict[str, Dict[str, Any]] = {}

    for r in buy_rows:
        sym = str(r['symbol'])
        px = float(r['price'])
        row_map[sym] = r
        price_map[sym] = px
        alloc_net = net_budget * (float(r['action_lkr']) / total_action_lkr) if total_action_lkr > 0 else 0.0
        target_buy_lkr[sym] = alloc_net
        shares[sym] = int(math.floor(alloc_net / px)) if px > 0 else 0

    def _calc_totals() -> Tuple[float, float, float]:
        gross = 0.0
        fees = 0.0
        for s_sym, qty in shares.items():
            cost = round(qty * price_map[s_sym], 2)
            gross += cost
            fees += round(cost * fee_rate, 2)
        gross = round(gross, 2)
        fees = round(fees, 2)
        return gross, fees, round(gross + fees, 2)

    def _can_add_share(sym: str) -> bool:
        px = price_map[sym]
        r = row_map[sym]
        cur_lkr = float(r.get('current_lkr') or 0.0)
        new_stock_total = cur_lkr + (shares[sym] + 1) * px
        if new_stock_total > stock_cap_lkr + 1e-6 and cur_lkr + shares[sym] * px <= stock_cap_lkr + 1e-6:
            return False
        sec = _normalize_sector(r.get('sector'))
        sec_buy_total = sum((shares[s] + (1 if s == sym else 0)) * price_map[s] for s in row_map if _normalize_sector(row_map[s].get('sector')) == sec)
        new_sec_total = sector_existing_lkr.get(sec, 0.0) + sec_buy_total
        cur_sec_total = sector_existing_lkr.get(sec, 0.0) + sum(shares[s] * price_map[s] for s in row_map if _normalize_sector(row_map[s].get('sector')) == sec)
        if new_sec_total > sector_cap_lkr + 1e-6 and cur_sec_total <= sector_cap_lkr + 1e-6:
            return False
        prev_cost = round(shares[sym] * px, 2)
        next_cost = round((shares[sym] + 1) * px, 2)
        prev_fee = round(prev_cost * fee_rate, 2)
        next_fee = round(next_cost * fee_rate, 2)
        gross, fees, total_cash = _calc_totals()
        candidate_total = round(total_cash - prev_cost - prev_fee + next_cost + next_fee, 2)
        return candidate_total <= planned_budget_lkr + 1e-6

    zero_syms = [s for s in row_map if shares[s] == 0]
    for z_sym in zero_syms:
        unspent = target_buy_lkr[z_sym]
        if unspent <= 0:
            continue
        z_sec = _normalize_sector(row_map[z_sym].get('sector'))
        same_sec = [s for s in row_map if s != z_sym and shares[s] > 0 and _normalize_sector(row_map[s].get('sector')) == z_sec]
        other_aff = [s for s in row_map if s != z_sym and shares[s] > 0]
        candidates = same_sec if same_sec else other_aff
        if not candidates:
            continue
        candidates.sort(key=lambda s: target_buy_lkr[s] - shares[s] * price_map[s], reverse=True)
        pool = unspent
        for cand in candidates:
            if pool <= 0:
                break
            px = price_map[cand]
            extra = int(math.floor(pool / px))
            added = 0
            while added < extra and _can_add_share(cand):
                shares[cand] += 1
                added += 1
            pool -= added * px

    _, _, total_cash_now = _calc_totals()
    while total_cash_now > planned_budget_lkr + 1e-6:
        positive_syms = [s for s in row_map if shares[s] > 0]
        if not positive_syms:
            break
        positive_syms.sort(key=lambda s: (shares[s] * price_map[s]) - target_buy_lkr[s], reverse=True)
        shares[positive_syms[0]] -= 1
        _, _, total_cash_now = _calc_totals()

    for _ in range(500):
        affordable = [s for s in row_map if shares[s] > 0 and _can_add_share(s)]
        if not affordable:
            affordable = [s for s in row_map if _can_add_share(s)]
        if not affordable:
            break
        affordable.sort(
            key=lambda s: (
                target_buy_lkr[s] - (shares[s] * price_map[s]),
                float(row_map[s].get('investability_score') or 0.0),
            ),
            reverse=True,
        )
        shares[affordable[0]] += 1

    gross_share_cost_lkr, estimated_fees_lkr, total_cash_required_lkr = _calc_totals()
    unallocated_cash_lkr = round(max(0.0, planned_budget_lkr - total_cash_required_lkr), 2)
    deployment_efficiency_pct = round((total_cash_required_lkr / planned_budget_lkr) * 100.0, 2) if planned_budget_lkr > 0 else 0.0

    sector_groups: Dict[str, List[Dict[str, Any]]] = {}
    for sym, r in row_map.items():
        qty = shares[sym]
        px = price_map[sym]
        share_cost = round(qty * px, 2)
        est_fees = round(share_cost * fee_rate, 2)
        total_cash = round(share_cost + est_fees, 2)
        actual_w = round((total_cash / total_cash_required_lkr) * 100.0, 2) if total_cash_required_lkr > 0 else 0.0
        sec = _normalize_sector(r.get('sector'))
        stock_entry = {
            'symbol': sym,
            'name': str(r.get('name') or sym),
            'sector': sec,
            'price': round(px, 2),
            'last_price': round(px, 2),
            'target_weight_pct': float(r.get('target_weight_pct') or 0.0),
            'actual_weight_pct': actual_w,
            'target_buy_lkr': round(target_buy_lkr[sym], 2),
            'exact_shares': qty,
            'share_cost_lkr': share_cost,
            'gross_cost_lkr': share_cost,
            'est_fees_lkr': est_fees,
            'est_fee_lkr': est_fees,
            'total_cash_lkr': total_cash,
            'skipped_too_expensive': bool(qty == 0 and px > target_buy_lkr[sym]),
            'macro_impact_score': float(r.get('macro_impact_score') or 0.0),
            'macro_stance': str(r.get('macro_stance') or 'Neutral'),
            'macro_return_adj_pct': float(r.get('macro_return_adj_pct') or 0.0),
            'macro_drivers': str(r.get('macro_drivers') or ''),
        }
        sector_groups.setdefault(sec, []).append(stock_entry)

    sectors_list: List[Dict[str, Any]] = []
    for sec, stock_list in sector_groups.items():
        stock_list.sort(key=lambda x: (x['share_cost_lkr'], x['target_weight_pct']), reverse=True)
        sec_share_cost = round(sum(s['share_cost_lkr'] for s in stock_list), 2)
        sec_fees = round(sum(s['est_fees_lkr'] for s in stock_list), 2)
        sec_total_cash = round(sec_share_cost + sec_fees, 2)
        sec_target_w = round(sum(s['target_weight_pct'] for s in stock_list), 2)
        sec_actual_w = round((sec_total_cash / total_cash_required_lkr) * 100.0, 2) if total_cash_required_lkr > 0 else 0.0
        sec_total_shares = sum(s['exact_shares'] for s in stock_list)
        sectors_list.append(
            {
                'sector': sec,
                'target_weight_pct': sec_target_w,
                'actual_weight_pct': sec_actual_w,
                'sector_share_cost_lkr': sec_share_cost,
                'sector_fees_lkr': sec_fees,
                'sector_total_cash_lkr': sec_total_cash,
                'stock_count': len(stock_list),
                'total_shares': sec_total_shares,
                'sector_total_shares': sec_total_shares,
                'stocks': stock_list,
            }
        )

    sectors_list.sort(key=lambda x: x['sector_total_cash_lkr'], reverse=True)

    return {
        'planned_budget_lkr': round(planned_budget_lkr, 2),
        'fee_rate_pct': clamped_fee_pct,
        'include_cse_fees': bool(include_cse_fees),
        'gross_share_cost_lkr': gross_share_cost_lkr,
        'estimated_fees_lkr': estimated_fees_lkr,
        'total_cash_required_lkr': total_cash_required_lkr,
        'unallocated_cash_lkr': unallocated_cash_lkr,
        'deployment_efficiency_pct': deployment_efficiency_pct,
        'total_sectors': len(sectors_list),
        'total_buy_stocks': len(row_map),
        'total_shares_to_buy': sum(shares.values()),
        'shares_by_symbol': dict(shares),
        'sectors': sectors_list,
    }


def optimize_portfolio(
    *,
    risk_profile: RiskProfile = 'balanced',
    mode: OptimizerMode = 'new_portfolio',
    investment_capital_lkr: float = 1_000_000.0,
    new_capital_lkr: Optional[float] = None,
    monthly_sip_lkr: float = 0.0,
    horizon_years: float = 3.0,
    risk_free_rate_pct: float = 9.5,
    max_sector_weight: Optional[float] = None,
    max_stock_weight: Optional[float] = None,
    target_holdings_count: Optional[int] = None,
    min_safety_score: Optional[float] = None,
    exclude_illiquid: Optional[bool] = None,
    min_confidence: Optional[str] = None,
    current_holdings: Optional[List[Dict[str, Any]]] = None,
    use_saved_portfolio: bool = False,
    include_cse_fees: bool = True,
    fee_rate_pct: float = 1.12,
    enable_macro_overlay: bool = True,
    macro_override_factors: Optional[Dict[str, float]] = None,
    dividend_wht_pct: float = 15.0,
    reinvest_dividends: bool = True,
    expected_inflation_pct: float = 5.5,
    strict_buy_only: Optional[bool] = None,
) -> Dict[str, Any]:
    defaults = RISK_PROFILE_DEFAULTS[risk_profile]
    eff_max_sector = clamp(float(max_sector_weight if max_sector_weight is not None else defaults['max_sector_weight']), 0.15, 0.60)
    eff_max_stock = clamp(float(max_stock_weight if max_stock_weight is not None else defaults['max_stock_weight']), 0.05, 0.40)
    eff_min_safety = float(min_safety_score if min_safety_score is not None else defaults['min_safety_score'])
    eff_excl_illiquid = bool(exclude_illiquid if exclude_illiquid is not None else defaults['exclude_illiquid'])
    eff_min_conf = str(min_confidence if min_confidence is not None else defaults['min_confidence'])
    eff_horizon = clamp(float(horizon_years), 0.5, 15.0)
    eff_fee_rate = (clamp(float(fee_rate_pct), 0.0, 10.0) / 100.0) if include_cse_fees else 0.0

    macro_snap = apply_ephemeral_macro_override(get_current_macro_regime(), macro_override_factors)
    eff_vol_mult = float(macro_snap.get('volatility_multiplier') or 1.0) if enable_macro_overlay else 1.0

    universe = _build_candidate_universe(eff_horizon, risk_free_rate_pct=risk_free_rate_pct)
    if enable_macro_overlay:
        _apply_macro_overlay_to_universe(universe, macro_snap, has_override=bool(macro_override_factors))

    held_raw: List[Dict[str, Any]] = []
    if use_saved_portfolio:
        for h in list_holdings():
            held_raw.append({'symbol': h.symbol, 'quantity': h.quantity, 'avg_cost': h.buy_price})
    elif current_holdings:
        held_raw = list(current_holdings)

    current_values: Dict[str, float] = {}
    for item in held_raw:
        raw_sym = str(item.get('symbol') or '').strip()
        if not raw_sym:
            continue
        sym = canonicalize_symbol(raw_sym, universe.keys())
        if sym not in universe:
            continue
        val_lkr = item.get('value_lkr')
        qty = item.get('quantity')
        if val_lkr is not None and float(val_lkr) > 0:
            v = float(val_lkr)
        elif qty is not None and float(qty) > 0:
            v = float(qty) * universe[sym].price
        else:
            continue
        current_values[sym] = current_values.get(sym, 0.0) + v

    current_total_lkr = sum(current_values.values())
    current_weights = {s: v / current_total_lkr for s, v in current_values.items()} if current_total_lkr > 0 else {}
    current_metrics = _compute_portfolio_analytics(current_weights, universe, risk_free_rate_pct, eff_vol_mult) if current_weights else None

    if mode != 'new_portfolio' and not current_weights:
        mode = 'new_portfolio'

    if mode == 'fresh_capital':
        active_budget_lkr = float(new_capital_lkr if new_capital_lkr is not None and new_capital_lkr > 0 else investment_capital_lkr)
    elif mode == 'full_rebalance' and current_total_lkr > 0:
        active_budget_lkr = current_total_lkr
    else:
        active_budget_lkr = float(investment_capital_lkr)

    if target_holdings_count is not None:
        eff_count = max(3, min(20, int(target_holdings_count)))
    else:
        eff_count = _adaptive_holdings_count(active_budget_lkr, int(defaults['target_holdings_count']))

    if max_stock_weight is None and eff_count <= 5:
        eff_max_stock = max(eff_max_stock, min(0.40, 1.0 / max(1, eff_count) + 0.05))
    if max_sector_weight is None and eff_count <= 4:
        eff_max_sector = max(eff_max_sector, min(0.40, 1.0 / max(1, eff_count) + 0.05))

    eff_strict_buy = bool(strict_buy_only) if strict_buy_only is not None else (mode == 'new_portfolio')
    excluded_expensive: set[str] = set()
    selected = _select_diversified_candidates(
        universe=universe,
        profile=risk_profile,
        max_sector_weight=eff_max_sector,
        max_stock_weight=eff_max_stock,
        target_holdings_count=eff_count,
        min_safety_score=eff_min_safety,
        exclude_illiquid=eff_excl_illiquid,
        min_confidence=eff_min_conf,
        budget_lkr=active_budget_lkr if mode in ('new_portfolio', 'fresh_capital') else None,
        fee_rate=eff_fee_rate,
        excluded_symbols=excluded_expensive,
        strict_buy_only=eff_strict_buy,
    )

    if mode == 'fresh_capital':
        fresh_lkr = float(new_capital_lkr if new_capital_lkr is not None and new_capital_lkr > 0 else investment_capital_lkr)
        total_post_lkr = current_total_lkr + fresh_lkr

        cur_sec_weights: Dict[str, float] = {}
        for s, w in current_weights.items():
            sec = universe[s].sector
            cur_sec_weights[sec] = cur_sec_weights.get(sec, 0.0) + w

        fresh_candidates = [c for c in selected if c.symbol not in current_values]
        if len(fresh_candidates) < 3:
            fresh_candidates = list(selected)

        fresh_syms = [c.symbol for c in fresh_candidates]
        _, fresh_vols, _ = _build_return_matrix(fresh_syms, universe)
        raw_fresh: Dict[str, float] = {}
        for idx, c in enumerate(fresh_candidates):
            sec_pen = 1.0 / (1.0 + 3.0 * cur_sec_weights.get(c.sector, 0.0))
            inv_vol = 1.0 / max(0.005, float(fresh_vols[idx]))
            tilt = 0.5 + 0.5 * (c.investability_score / 100.0)
            raw_fresh[c.symbol] = inv_vol * tilt * sec_pen

        fresh_weights = _project_weights_with_caps(
            raw_fresh,
            {c.symbol: c.sector for c in fresh_candidates},
            max_stock_weight=min(0.40, eff_max_stock * 1.5),
            max_sector_weight=min(0.50, eff_max_sector * 1.25),
        )

        post_values = dict(current_values)
        for s, fw in fresh_weights.items():
            post_values[s] = post_values.get(s, 0.0) + fw * fresh_lkr
        proposed_weights = {s: v / total_post_lkr for s, v in post_values.items()} if total_post_lkr > 0 else {}
        deploy_capital = total_post_lkr
    else:
        deploy_capital = current_total_lkr if (mode == 'full_rebalance' and current_total_lkr > 0) else float(investment_capital_lkr)
        for _ in range(3):
            sel_syms = [c.symbol for c in selected]
            _, sel_vols, _ = _build_return_matrix(sel_syms, universe)
            raw_target: Dict[str, float] = {}
            for idx, c in enumerate(selected):
                inv_vol = 1.0 / max(0.005, float(sel_vols[idx]))
                if risk_profile == 'conservative':
                    tilt = 0.4 + 0.4 * (c.stock_safety_score / 100.0) + 0.2 * clamp(c.div_yield_pct / 8.0, 0.0, 1.0)
                elif risk_profile == 'growth':
                    tilt = 0.35 + 0.4 * (c.investability_score / 100.0) + 0.25 * clamp((c.mos_pct + 20.0) / 60.0, 0.0, 1.0)
                else:
                    tilt = 0.45 + 0.55 * (c.investability_score / 100.0)
                raw_target[c.symbol] = inv_vol * tilt

            proposed_weights = _project_weights_with_caps(
                raw_target,
                {c.symbol: c.sector for c in selected},
                max_stock_weight=eff_max_stock,
                max_sector_weight=eff_max_sector,
            )
            if mode != 'new_portfolio':
                break
            net_deploy = deploy_capital / (1.0 + eff_fee_rate)
            too_pricey = [
                c.symbol
                for c in selected
                if c.price > net_deploy * proposed_weights.get(c.symbol, 0.0)
            ]
            if not too_pricey or len(selected) <= 1:
                break
            excluded_expensive.update(too_pricey)
            re_selected = _select_diversified_candidates(
                universe=universe,
                profile=risk_profile,
                max_sector_weight=eff_max_sector,
                max_stock_weight=eff_max_stock,
                target_holdings_count=eff_count,
                min_safety_score=eff_min_safety,
                exclude_illiquid=eff_excl_illiquid,
                min_confidence=eff_min_conf,
                budget_lkr=active_budget_lkr,
                fee_rate=eff_fee_rate,
                excluded_symbols=excluded_expensive,
            )
            if not re_selected or [c.symbol for c in re_selected] == sel_syms:
                break
            selected = re_selected

    proposed_metrics = _compute_portfolio_analytics(proposed_weights, universe, risk_free_rate_pct, eff_vol_mult)

    all_action_syms = sorted(
        set(proposed_weights.keys()) | set(current_weights.keys()),
        key=lambda s: (proposed_weights.get(s, 0.0), current_weights.get(s, 0.0)),
        reverse=True,
    )
    allocations: List[Dict[str, Any]] = []
    for sym in all_action_syms:
        c = universe[sym]
        cur_w = current_weights.get(sym, 0.0)
        tgt_w = proposed_weights.get(sym, 0.0)
        cur_lkr = current_values.get(sym, 0.0)
        tgt_lkr = tgt_w * deploy_capital
        delta_lkr = tgt_lkr - cur_lkr

        if mode == 'new_portfolio':
            action = 'BUY'
            action_lkr = tgt_lkr
        elif mode == 'fresh_capital':
            action = 'BUY' if delta_lkr > 500.0 else 'HOLD'
            action_lkr = max(0.0, delta_lkr)
        else:
            if delta_lkr > max(1000.0, 0.01 * deploy_capital):
                action = 'BUY'
            elif delta_lkr < -max(1000.0, 0.01 * deploy_capital):
                action = 'TRIM'
            else:
                action = 'HOLD'
            action_lkr = abs(delta_lkr)

        approx_shares = int(action_lkr // c.price) if c.price > 0 else 0
        rationale_parts = [f'{c.rating}', f'Safety {c.safety_grade} ({c.stock_safety_score})']
        if c.mos_pct != 0:
            rationale_parts.append(f'MOS {c.mos_pct:+.1f}%')
        if c.div_yield_pct > 0:
            rationale_parts.append(f'Div {c.div_yield_pct:.1f}%')

        allocations.append(
            {
                'symbol': sym,
                'name': c.name,
                'sector': c.sector,
                'price': round(c.price, 2),
                'action': action,
                'current_weight_pct': round(cur_w * 100.0, 2),
                'target_weight_pct': round(tgt_w * 100.0, 2),
                'current_lkr': round(cur_lkr, 2),
                'target_lkr': round(tgt_lkr, 2),
                'action_lkr': round(action_lkr, 2),
                'approx_shares': approx_shares,
                'rating': c.rating,
                'confidence': c.confidence,
                'safety_grade': c.safety_grade,
                'safety_score': c.stock_safety_score,
                'safety_tier': c.safety_tier,
                'market_stage': c.market_stage,
                'fair_value': round(c.fair_value, 2) if c.fair_value is not None else None,
                'net_rr_ratio': round(c.net_rr_ratio, 2) if c.net_rr_ratio is not None else None,
                'net_rr_block_reason': c.net_rr_block_reason,
                'investability_score': c.investability_score,
                'mos_pct': c.mos_pct,
                'div_yield_pct': c.div_yield_pct,
                'pe': c.pe,
                'expected_annual_return_pct': round(c.expected_annual_return * 100.0, 2),
                'tech_score': c.tech_score,
                'macro_impact_score': c.macro_impact_score if enable_macro_overlay else 0.0,
                'macro_stance': c.macro_stance if enable_macro_overlay else 'Neutral',
                'macro_return_adj_pct': c.macro_return_adj_pct if enable_macro_overlay else 0.0,
                'macro_drivers': c.macro_drivers if enable_macro_overlay else '',
                'macro_downside_risk_pct': c.macro_downside_risk_pct if enable_macro_overlay else None,
                'macro_risk_level': c.macro_risk_level if enable_macro_overlay else None,
                'macro_price_bear': c.macro_price_bear if enable_macro_overlay else None,
                'macro_price_base': c.macro_price_base if enable_macro_overlay else None,
                'macro_price_bull': c.macro_price_bull if enable_macro_overlay else None,
                'macro_risk_reward_ratio': c.macro_risk_reward_ratio if enable_macro_overlay else None,
                'rationale': ' | '.join(rationale_parts),
            }
        )

    execution_plan = _build_execution_plan(
        allocations,
        mode=mode,
        investment_capital_lkr=investment_capital_lkr,
        new_capital_lkr=new_capital_lkr,
        deploy_capital=deploy_capital,
        eff_max_stock=eff_max_stock,
        eff_max_sector=eff_max_sector,
        include_cse_fees=include_cse_fees,
        fee_rate_pct=fee_rate_pct,
    )
    shares_by_symbol = execution_plan.pop('shares_by_symbol', {})
    for row in allocations:
        if row['action'] == 'BUY' and row['symbol'] in shares_by_symbol:
            row['approx_shares'] = int(shares_by_symbol[row['symbol']])

    forecast = _simulate_multi_horizon_forecast(
        proposed_weights,
        universe,
        initial_capital_lkr=deploy_capital,
        monthly_sip_lkr=float(monthly_sip_lkr),
        horizon_years=eff_horizon,
        risk_free_rate_pct=float(risk_free_rate_pct),
        volatility_multiplier=eff_vol_mult,
        execution_plan=execution_plan,
        current_values=current_values if mode != 'new_portfolio' else None,
        include_cse_fees=include_cse_fees,
        fee_rate_pct=fee_rate_pct,
        dividend_wht_pct=dividend_wht_pct,
        reinvest_dividends=reinvest_dividends,
        expected_inflation_pct=expected_inflation_pct,
    )

    return {
        'mode': mode,
        'risk_profile': risk_profile,
        'constraints': {
            'max_sector_weight': eff_max_sector,
            'max_stock_weight': eff_max_stock,
            'target_holdings_count': eff_count,
            'min_safety_score': eff_min_safety,
            'exclude_illiquid': eff_excl_illiquid,
            'min_confidence': eff_min_conf,
            'risk_free_rate_pct': risk_free_rate_pct,
            'include_cse_fees': include_cse_fees,
            'fee_rate_pct': execution_plan['fee_rate_pct'],
        },
        'capital': {
            'current_lkr': round(current_total_lkr, 2),
            'new_capital_lkr': round(float(new_capital_lkr or (investment_capital_lkr if mode == 'fresh_capital' else 0.0)), 2),
            'total_portfolio_lkr': round(deploy_capital, 2),
            'monthly_sip_lkr': round(float(monthly_sip_lkr), 2),
        },
        'current_metrics': current_metrics,
        'proposed_metrics': proposed_metrics,
        'allocations': allocations,
        'execution_plan': execution_plan,
        'forecast': forecast,
        'macro_context': {
            'enabled': bool(enable_macro_overlay),
            'as_of_date': macro_snap.get('as_of_date'),
            'source': macro_snap.get('source'),
            'regime_label': macro_snap.get('regime_label'),
            'overall_macro_score': macro_snap.get('overall_macro_score'),
            'volatility_multiplier': eff_vol_mult,
            'summary': macro_snap.get('summary'),
            'catalysts': macro_snap.get('catalysts') or [],
            'factors': macro_snap.get('factors') or [],
            'macro_regime_version': macro_snap.get('macro_regime_version'),
            'macro_coverage': macro_snap.get('macro_coverage'),
            'top10_macro': macro_snap.get('top10_macro'),
            'interactions': macro_snap.get('interactions'),
            'sector_macro_impacts': macro_snap.get('sector_macro_impacts'),
            'calibration_meta': macro_snap.get('calibration_meta'),
            'degraded_sources': macro_snap.get('degraded_sources'),
            'freshness_summary': macro_snap.get('freshness_summary'),
            'active_event_overlays': macro_snap.get('active_event_overlays'),
        },
    }
