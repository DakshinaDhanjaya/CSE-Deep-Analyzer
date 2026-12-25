import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from ..models import (
    CalibrationBasis,
    CalibrationCutoffs,
    CalibrationRecord,
    Rating,
    ScoreRecord,
)
from .math_utils import to_fixed

FIXED_RATING_CUTOFFS = CalibrationCutoffs(strong_buy=70.5, buy=60, hold=40, sell=25)
RATING_ORDER: List[Rating] = ['Strong Sell', 'Sell', 'Hold', 'Buy', 'Strong Buy']


def score_to_fixed_rating(score: float) -> Rating:
    if score >= FIXED_RATING_CUTOFFS.strong_buy:
        return 'Strong Buy'
    if score >= FIXED_RATING_CUTOFFS.buy:
        return 'Buy'
    if score >= FIXED_RATING_CUTOFFS.hold:
        return 'Hold'
    if score >= FIXED_RATING_CUTOFFS.sell:
        return 'Sell'
    return 'Strong Sell'


def cap_rating_at(rating: Rating, max_rating: Rating) -> Rating:
    if rating not in RATING_ORDER or max_rating not in RATING_ORDER:
        return rating
    r_idx = RATING_ORDER.index(rating)
    m_idx = RATING_ORDER.index(max_rating)
    return max_rating if r_idx > m_idx else rating


def percentile_value(sorted_asc: List[float], p: float) -> float:
    if not sorted_asc:
        return 0.0
    if len(sorted_asc) == 1:
        return sorted_asc[0]
    idx = (len(sorted_asc) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return sorted_asc[lo]
    return sorted_asc[lo] + (sorted_asc[hi] - sorted_asc[lo]) * (idx - lo)


def empty_distribution() -> Dict[str, int]:
    return {
        'Strong Buy': 0,
        'Buy': 0,
        'Hold': 0,
        'Sell': 0,
        'Strong Sell': 0,
        'Insufficient data': 0,
    }


def apply_overrides_to_rating(
    pre_override_rating: Rating,
    flags: List[str],
    confidence: Optional[str] = None,
    scored_pillars: Optional[List[str]] = None,
) -> Tuple[Rating, List[str]]:
    if pre_override_rating == 'Insufficient data':
        return 'Insufficient data', []

    rating: Rating = pre_override_rating
    overrides: List[str] = []

    hold_reasons: List[str] = []
    if 'Negative Equity' in flags:
        hold_reasons.append('Negative shareholders equity')
    if 'Altman Distress Zone' in flags:
        hold_reasons.append("Altman Z'' in distress zone (< 1.1)")
    if 'Weak Piotroski Score' in flags:
        hold_reasons.append('Weak Piotroski F-Score (<= 2/9)')
    if 'Going Concern / Audit Flag' in flags:
        hold_reasons.append('Going concern / audit flag')
    if 'Paper-Profit Trap' in flags:
        hold_reasons.append('Fair value gains exceed 50% of PBT')
    if 'Interest Coverage < 1.0x' in flags:
        hold_reasons.append('Interest coverage below 1.0x')

    if hold_reasons:
        before = rating
        rating = cap_rating_at(rating, 'Hold')
        joined = '; '.join(hold_reasons)
        if rating != before:
            overrides.append(f'Rating capped because {joined} ({before} -> {rating})')
        else:
            overrides.append(f'Hold cap active because {joined}')

    if 'Negative Equity' in flags or 'Going Concern / Audit Flag' in flags:
        before = rating
        rating = cap_rating_at(rating, 'Sell')
        if rating != before:
            overrides.append(f'Rating capped at Sell due to severe distress/audit flag ({before} -> {rating})')
        else:
            overrides.append('Sell cap active due to severe distress/audit flag')

    stale_cap_flag = next(
        (
            f
            for f in flags
            if f in ('Stale Filing (>450d)', 'Stale Filing (>400d)', 'Stale Filing (>390d)', 'Stale Filing (>365d)')
        ),
        None,
    )
    stale_warn_flag = next(
        (
            f
            for f in flags
            if f.startswith('Stale Filing (>') and f != stale_cap_flag
        ),
        None,
    )
    if stale_cap_flag:
        before = rating
        rating = cap_rating_at(rating, 'Hold')
        if rating != before:
            overrides.append(f'Rating capped at Hold due to {stale_cap_flag.lower()} ({before} -> {rating})')
    elif stale_warn_flag:
        before = rating
        rating = cap_rating_at(rating, 'Buy')
        if rating != before:
            overrides.append(f'Rating capped at Buy due to {stale_warn_flag.lower()} ({before} -> {rating})')

    if 'Illiquid' in flags:
        before = rating
        rating = cap_rating_at(rating, 'Buy')
        if rating != before:
            overrides.append(f'Rating capped because stock is Illiquid ({before} -> {rating})')
        else:
            overrides.append('Illiquid cap active (max rating Buy)')

    p2_reasons: List[str] = []
    if 'Missing Quality Pillar' in flags or (scored_pillars is not None and 'quality' not in scored_pillars):
        p2_reasons.append('Quality pillar unscored')
    if 'Incomplete Pillars (<3)' in flags or (
        scored_pillars is not None and (len(scored_pillars) < 3 or 'valuation' not in scored_pillars)
    ):
        p2_reasons.append('Fewer than 3 scored pillars (requires Valuation + Quality)')
    if 'Low Data Confidence' in flags or confidence == 'Low':
        p2_reasons.append('Low data confidence')

    if p2_reasons:
        before = rating
        rating = cap_rating_at(rating, 'Hold')
        joined_p2 = '; '.join(p2_reasons)
        if rating != before:
            overrides.append(f'Rating capped at Hold: {joined_p2} ({before} -> {rating})')
        elif before == 'Hold':
            overrides.append(f'Hold cap active: {joined_p2}')

    return rating, overrides


def apply_institutional_rating_gates(
    *,
    composite: Optional[float],
    rating_eligible: bool,
    data_source: str,
    confidence: str,
    safety_tier: Optional[str],
    valuation_score: Optional[float],
    quality_score: Optional[float],
    momentum_score: Optional[float],
    mos_pct: Optional[float],
    macro_impact_score: Optional[float],
    macro_stance: Optional[str],
    flags: List[str],
    red_flags: Optional[List[str]] = None,
    scored_pillars: Optional[List[str]] = None,
    base_composite: Optional[float] = None,
    ivol_annualized: Optional[float] = None,
    beneish_flag: bool = False,
    value_trap_flag: bool = False,
    market_stage: Optional[str] = None,
) -> Tuple[Rating, Optional[str]]:
    if not rating_eligible or composite is None or not math.isfinite(composite):
        return 'Insufficient data', None

    comp = float(composite)
    pre_macro_comp = float(base_composite) if (base_composite is not None and math.isfinite(base_composite)) else comp
    if comp < 25.0:
        base_rating: Rating = 'Strong Sell'
    elif comp < 40.0:
        base_rating = 'Sell'
    elif comp < 60.0:
        base_rating = 'Hold'
    elif comp < 70.5:
        base_rating = 'Buy'
    else:
        base_rating = 'Strong Buy'

    overridden, existing_notes = apply_overrides_to_rating(
        base_rating,
        flags,
        confidence=confidence,
        scored_pillars=scored_pillars,
    )
    rating: Rating = overridden
    rating_note: Optional[str] = existing_notes[0] if existing_notes else None

    if rating in ('Strong Sell', 'Sell', 'Hold'):
        return rating, rating_note

    all_red = set(red_flags or [])
    caution_reds = {
        'Negative Profitability',
        'Low Solvency',
        'Accounting Caution',
        'Earnings Manipulation Risk (Beneish M-Score)',
        'Value Trap Risk',
    }
    has_caution_red = bool(all_red & caution_reds)

    if beneish_flag or 'Earnings Manipulation Risk (Beneish M-Score)' in all_red or 'Earnings Manipulation Risk (Beneish M-Score)' in flags:
        return 'Hold', 'Capped at Hold: Earnings Manipulation Risk (Beneish M-Score)'

    if value_trap_flag or 'Value Trap Risk' in all_red or 'Value Trap Risk' in flags:
        return 'Hold', 'Capped at Hold: Value Trap Risk'

    if scored_pillars is not None and len(scored_pillars) < 3:
        return 'Hold', 'Capped at Hold: Incomplete Pillars (<3)'

    if data_source != 'db':
        if rating == 'Strong Buy':
            rating = 'Buy'
            rating_note = 'Capped at Buy: Unverified TV Estimate'

    if (
        safety_tier in ('Caution', 'High Risk')
        or has_caution_red
    ):
        return 'Hold', 'Capped at Hold: Safety/Profitability Caution'

    if (mos_pct is not None and float(mos_pct) < 5.0) or (
        mos_pct is None and (valuation_score is None or float(valuation_score) < 52.0)
    ):
        return 'Hold', 'Capped at Hold: Insufficient Margin of Safety'

    if momentum_score is None or float(momentum_score) < 38.0:
        return 'Hold', 'Capped at Hold: Weak Momentum'

    m_score = float(macro_impact_score) if macro_impact_score is not None else 0.0
    # Evaluate headwind exemption against pre-macro base_composite to prevent double penalty
    macro_headwind_exempt = (
        safety_tier in ('Safe', 'Moderate')
        and pre_macro_comp >= 70.0
        and mos_pct is not None
        and float(mos_pct) >= 20.0
    )
    if (macro_stance == 'Headwind' or round(m_score) <= -12) and not macro_headwind_exempt:
        return 'Hold', 'Capped at Hold: Macro Headwind'

    if confidence == 'Low':
        return 'Hold', 'Capped at Hold: Low Data Confidence'

    if rating == 'Strong Buy':
        sb_fails: List[str] = []
        if data_source != 'db':
            sb_fails.append('Unverified TV Estimate')
        if confidence not in ('High', 'Medium'):
            sb_fails.append('Low confidence')
        if comp < 70.5:
            sb_fails.append(f'Score {comp:.1f} < 70.5')
        if scored_pillars is not None and len(scored_pillars) < 4:
            sb_fails.append('Fewer than 4 pillars')
        if safety_tier != 'Safe':
            sb_fails.append(f'Safety {safety_tier or "Unknown"}')
        if ivol_annualized is not None and float(ivol_annualized) > 0.45:
            sb_fails.append(f'IVOL {float(ivol_annualized) * 100:.0f}% > 45%')
        if valuation_score is None:
            sb_fails.append('Valuation N/A')
        elif float(valuation_score) < 62.0:
            sb_fails.append(f'Valuation {float(valuation_score):.0f} < 62')
        if mos_pct is None:
            sb_fails.append('MoS N/A')
        elif float(mos_pct) < 10.0:
            sb_fails.append(f'MoS {float(mos_pct):.1f}% < 10%')
        if quality_score is None:
            sb_fails.append('Quality N/A')
        elif float(quality_score) < 65.0:
            sb_fails.append(f'Quality {float(quality_score):.0f} < 65')
        if momentum_score is None:
            sb_fails.append('Momentum N/A')
        elif float(momentum_score) < 42.0:
            sb_fails.append(f'Momentum {float(momentum_score):.0f} < 42')
        if isinstance(market_stage, str) and market_stage.startswith('Stage 4'):
            sb_fails.append('Stage 4 (Downtrend)')
        if m_score < -15.0 or macro_stance == 'Headwind':
            sb_fails.append(f'Macro Headwind ({m_score:+.1f})')
        if has_caution_red:
            sb_fails.append('Caution flag active')
        if sb_fails:
            rating = 'Buy'
            if not rating_note:
                rating_note = f"Capped at Buy: {', '.join(sb_fails)}"

    return rating, rating_note


def _apply_percentile_guardrails(raw_rating: Rating, composite: float) -> Rating:
    rating = raw_rating
    if rating == 'Strong Buy' and composite < 60:
        rating = 'Buy'
    if rating == 'Buy' and composite < 50:
        rating = 'Hold'
    if rating == 'Strong Sell' and composite > 45:
        rating = 'Sell'
    if rating == 'Sell' and composite > 55:
        rating = 'Hold'
    return rating


def is_score_rating_eligible(s: ScoreRecord) -> bool:
    if s.composite is None or not math.isfinite(s.composite):
        return False
    if s.rating == 'Insufficient data':
        return False
    if s.drivers.rating_eligible is False:
        return False
    return True


def calibrate_universe_ratings(
    scores: List[ScoreRecord],
    now_iso: Optional[str] = None,
) -> Tuple[List[ScoreRecord], CalibrationRecord]:
    computed_at = now_iso or datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    rated = [s for s in scores if is_score_rating_eligible(s)]

    fixed_dist = empty_distribution()
    for s in rated:
        r = score_to_fixed_rating(s.composite or 0.0)
        fixed_dist[r] += 1

    rated_count = len(rated)
    use_percentile = False
    if rated_count >= 5:
        max_share = max(
            fixed_dist['Strong Buy'],
            fixed_dist['Buy'],
            fixed_dist['Hold'],
            fixed_dist['Sell'],
            fixed_dist['Strong Sell'],
        ) / rated_count
        buy_sell_share = (fixed_dist['Buy'] + fixed_dist['Sell']) / rated_count
        if max_share > 0.6 or buy_sell_share < 0.1:
            use_percentile = True

    basis: CalibrationBasis = 'percentile' if use_percentile else 'fixed'
    sorted_composites = sorted(float(s.composite) for s in rated if s.composite is not None)

    cutoffs = (
        CalibrationCutoffs(
            strong_buy=to_fixed(percentile_value(sorted_composites, 0.9), 2),
            buy=to_fixed(percentile_value(sorted_composites, 0.7), 2),
            hold=to_fixed(percentile_value(sorted_composites, 0.3), 2),
            sell=to_fixed(percentile_value(sorted_composites, 0.1), 2),
        )
        if use_percentile
        else FIXED_RATING_CUTOFFS.model_copy()
    )

    final_distribution = empty_distribution()
    updated_scores: List[ScoreRecord] = []

    for s in scores:
        if not is_score_rating_eligible(s) or s.composite is None:
            final_distribution['Insufficient data'] += 1
            updated_drivers = s.drivers.model_copy(
                update={
                    'rating_eligible': False,
                    'calibration_basis': basis,
                    'pre_override_rating': 'Insufficient data',
                }
            )
            updated_scores.append(
                s.model_copy(
                    update={
                        'composite': None,
                        'rating': 'Insufficient data',
                        'drivers': updated_drivers,
                    }
                )
            )
            continue

        comp = float(s.composite)
        if not use_percentile:
            calibrated_rating = score_to_fixed_rating(comp)
        else:
            if comp > cutoffs.strong_buy:
                pct_rating: Rating = 'Strong Buy'
            elif comp >= cutoffs.buy:
                pct_rating = 'Buy'
            elif comp >= cutoffs.hold:
                pct_rating = 'Hold'
            elif comp >= cutoffs.sell:
                pct_rating = 'Sell'
            else:
                pct_rating = 'Strong Sell'
            calibrated_rating = _apply_percentile_guardrails(pct_rating, comp)

        final_rating, overrides = apply_overrides_to_rating(calibrated_rating, s.flags)
        final_distribution[final_rating] += 1
        updated_drivers = s.drivers.model_copy(
            update={
                'overrides': overrides,
                'calibration_basis': basis,
                'pre_override_rating': calibrated_rating,
            }
        )
        updated_scores.append(
            s.model_copy(update={'rating': final_rating, 'drivers': updated_drivers})
        )

    calibration = CalibrationRecord(
        active_basis=basis,
        cutoffs=cutoffs,
        distribution=final_distribution,
        computed_at=computed_at,
    )
    return updated_scores, calibration


def compress_conviction_score(raw_score: float) -> float:
    """Smooth upper-tail compression above 88.0 (asymptote 99.9) to prevent flat 100.0 pile-ups."""
    val = float(raw_score)
    if val <= 0.0:
        return 0.0
    if val <= 88.0:
        return round(val, 1)
    compressed = 88.0 + 11.9 * math.tanh((val - 88.0) / 18.0)
    return round(min(99.9, compressed), 1)


def compute_investor_trader_scores(
    *,
    valuation_score: Optional[float],
    quality_score: Optional[float],
    growth_score: Optional[float],
    momentum_score: Optional[float],
    liquidity_score: Optional[float],
    safety_tier: Optional[str],
    mos_pct: Optional[float],
    rs_rating: Optional[int],
    market_stage: Optional[str],
    smart_money_signal: Optional[str],
    vcp_tightness: Optional[float],
    net_rr_ratio: Optional[float],
    beneish_flag: bool = False,
    value_trap_flag: bool = False,
    rating: Optional[str] = None,
    flags: Optional[List[str]] = None,
    max_drawdown_252d: Optional[float] = None,
    ivol_annualized: Optional[float] = None,
    longitudinal_bonus: float = 0.0,
) -> Dict[str, float]:
    """Unified 0-100 Investor Conviction & Trader Setup sub-scores."""
    val = float(valuation_score) if valuation_score is not None else 45.0
    qual = float(quality_score) if quality_score is not None else 45.0
    gr = float(growth_score) if growth_score is not None else 45.0
    mom = float(momentum_score) if momentum_score is not None else 45.0
    liq = float(liquidity_score) if liquidity_score is not None else 40.0

    safety_bonus = 8.0 if safety_tier == 'Safe' else (2.0 if safety_tier == 'Moderate' else (-10.0 if safety_tier == 'Caution' else (-20.0 if safety_tier == 'High Risk' else 0.0)))
    mos_bonus = max(-10.0, min(12.0, (float(mos_pct) * 0.35))) if mos_pct is not None else 0.0
    trap_pen = (15.0 if beneish_flag else 0.0) + (12.0 if value_trap_flag else 0.0)
    investor_raw = 0.35 * qual + 0.30 * val + 0.20 * gr + 0.15 * liq + safety_bonus + mos_bonus - trap_pen + float(longitudinal_bonus)
    investor_score = compress_conviction_score(investor_raw)

    rs_score = float(rs_rating) if rs_rating is not None else 50.0
    stage_pts = 85.0 if market_stage == 'Stage 2 (Uptrend)' else (55.0 if market_stage == 'Stage 1 (Basing)' else (35.0 if market_stage == 'Stage 3 (Topping)' else 15.0))
    flow_pts = 85.0 if smart_money_signal == 'Accumulation' else (50.0 if smart_money_signal == 'Neutral' else 20.0)
    rr_pts = min(100.0, max(0.0, (float(net_rr_ratio) / 3.0) * 100.0)) if (net_rr_ratio is not None and net_rr_ratio > 0) else 20.0
    vcp_pts = 85.0 if (vcp_tightness is not None and vcp_tightness <= 0.75) else (65.0 if (vcp_tightness is not None and vcp_tightness <= 0.95) else 45.0)
    trader_raw = 0.25 * stage_pts + 0.25 * rs_score + 0.15 * flow_pts + 0.15 * rr_pts + 0.10 * liq + 0.10 * vcp_pts
    trader_score = round(max(0.0, min(100.0, trader_raw)), 1)

    # Fix #6: Hard sub-score ceiling on Sell / High Risk / Negative Equity
    has_neg_eq = 'Negative Equity' in (flags or [])
    if rating in ('Sell', 'Strong Sell') or safety_tier == 'High Risk' or has_neg_eq:
        investor_score = min(investor_score, 35.0)
        trader_score = min(trader_score, 40.0)

    # Fix #4: Extreme crash/volatility cap on investor conviction
    if (max_drawdown_252d is not None and max_drawdown_252d >= 75.0) or (
        ivol_annualized is not None and ivol_annualized >= 1.00
    ):
        investor_score = min(investor_score, 40.0)

    return {
        'investor_conviction_score': investor_score,
        'trader_setup_score': trader_score,
    }
