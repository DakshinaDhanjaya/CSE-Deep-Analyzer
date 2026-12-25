"""5-10 Year Longitudinal Financial Timeline Engine (Pure Functions).

Analyzes a company's full validated historical reports (annual + quarterly)
to produce institutional through-the-cycle metrics:
  1. Timeline coverage classification (Full Cycle 8Y+ / 5Y+ / 3Y / Snapshot Only)
  2. Multi-year compounding CAGRs & Sri Lanka inflation-adjusted real revenue growth
  3. Through-the-cycle medians & normalized cyclical ROE/EPS/margin anchors
  4. Capital allocation, moat durability (Novy-Marx GP/Assets, ROIIC 5Y), dilution shield
     (with stock-split false-positive protection), and deleveraging trend
  5. Multi-year cash reality (5Y cumulative CCR, FCF) & Mohanram stability score
  6. Sri Lanka 2020-2023 Crisis Survival Score (0-100)
  7. Quarterly YoY inflection & CSE bad-news early-warning shield
  8. Multi-year Dividend Aristocrat & coverage profile
"""

from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

_Q_ORDER = {'q1': 1, 'q2': 2, 'q3': 3, 'q4': 4}
_FINANCIAL_MODELS = {'bank', 'finance_lfc', 'insurance', 'bank_finance'}


def _f(obj: Any, key: str) -> Optional[float]:
    val = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    if val is None or val == '':
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _s(obj: Any, key: str) -> str:
    val = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return str(val or '').strip()


def _i(obj: Any, key: str) -> int:
    val = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    try:
        return int(val or 0)
    except (TypeError, ValueError):
        return 0


def _to_dict(r: Any) -> Dict[str, Any]:
    if isinstance(r, dict):
        return r
    if hasattr(r, 'model_dump'):
        return r.model_dump()
    return {
        'id': getattr(r, 'id', ''),
        'symbol': getattr(r, 'symbol', ''),
        'fiscal_year': getattr(r, 'fiscal_year', 0),
        'period': getattr(r, 'period', ''),
        'level': getattr(r, 'level', ''),
        'status': getattr(r, 'status', ''),
        'period_end_date': getattr(r, 'period_end_date', None),
        'extraction_checks_json': getattr(r, 'extraction_checks_json', None),
        'revenue': getattr(r, 'revenue', None),
        'gross_profit': getattr(r, 'gross_profit', None),
        'ebit': getattr(r, 'ebit', None),
        'results_from_operating_activities': getattr(r, 'results_from_operating_activities', None),
        'net_profit': getattr(r, 'net_profit', None),
        'profit_attributable_to_parent': getattr(r, 'profit_attributable_to_parent', None),
        'eps': getattr(r, 'eps', None),
        'total_assets': getattr(r, 'total_assets', None),
        'total_liabilities': getattr(r, 'total_liabilities', None),
        'total_equity': getattr(r, 'total_equity', None),
        'equity_attributable_to_parent': getattr(r, 'equity_attributable_to_parent', None),
        'operating_cash_flow': getattr(r, 'operating_cash_flow', None),
        'capex': getattr(r, 'capex', None),
        'free_cash_flow': getattr(r, 'free_cash_flow', None),
        'cash_at_end': getattr(r, 'cash_at_end', None),
        'total_debt': getattr(r, 'total_debt', None),
        'long_term_debt': getattr(r, 'long_term_debt', None),
        'short_term_debt': getattr(r, 'short_term_debt', None),
        'lease_liabilities': getattr(r, 'lease_liabilities', None),
        'interest_expense': getattr(r, 'interest_expense', None),
        'shares_outstanding': getattr(r, 'shares_outstanding', None),
        'dividends_per_share': getattr(r, 'dividends_per_share', None),
        'dividends_paid': getattr(r, 'dividends_paid', None),
    }


def _cagr(start_val: Optional[float], end_val: Optional[float], years: int) -> Optional[float]:
    if start_val is None or end_val is None or years <= 0:
        return None
    if start_val <= 0 or end_val <= 0:
        return None
    try:
        return (end_val / start_val) ** (1.0 / float(years)) - 1.0
    except (OverflowError, ZeroDivisionError, ValueError):
        return None


def _derive_debt(r: Dict[str, Any]) -> Optional[float]:
    td = _f(r, 'total_debt')
    if td is not None and td >= 0:
        return td
    parts = [_f(r, 'long_term_debt'), _f(r, 'short_term_debt'), _f(r, 'lease_liabilities')]
    non_null = [p for p in parts if p is not None and p >= 0]
    if non_null:
        return sum(non_null)
    return None


def _derive_ebit(r: Dict[str, Any]) -> Optional[float]:
    eb = _f(r, 'ebit')
    if eb is not None:
        return eb
    return _f(r, 'results_from_operating_activities')


def _derive_fcf(r: Dict[str, Any]) -> Optional[float]:
    fcf = _f(r, 'free_cash_flow')
    if fcf is not None:
        return fcf
    ocf = _f(r, 'operating_cash_flow')
    capex = _f(r, 'capex')
    if ocf is not None and capex is not None:
        return ocf - abs(capex)
    return None


def _derive_div_total(r: Dict[str, Any]) -> Optional[float]:
    dp = _f(r, 'dividends_paid')
    if dp is not None and dp >= 0:
        return abs(dp)
    dps = _f(r, 'dividends_per_share')
    sh = _f(r, 'shares_outstanding')
    if dps is not None and dps >= 0 and sh is not None and sh > 0:
        return dps * sh
    return None


def _derive_bvps(r: Dict[str, Any]) -> Optional[float]:
    eq = _f(r, 'equity_attributable_to_parent')
    if eq is None:
        eq = _f(r, 'total_equity')
    sh = _f(r, 'shares_outstanding')
    if eq is not None and sh is not None and sh > 0:
        return eq / sh
    return None


def _derive_roe(r: Dict[str, Any]) -> Optional[float]:
    np_ = _f(r, 'net_profit')
    eq = _f(r, 'total_equity')
    if np_ is not None and eq is not None and eq > 0:
        return (np_ / eq) * 100.0
    return None


def _derive_roa(r: Dict[str, Any]) -> Optional[float]:
    np_ = _f(r, 'net_profit')
    ta = _f(r, 'total_assets')
    if np_ is not None and ta is not None and ta > 0:
        return (np_ / ta) * 100.0
    return None


def _derive_roic(r: Dict[str, Any]) -> Optional[float]:
    ebit = _derive_ebit(r)
    eq = _f(r, 'total_equity')
    debt = _derive_debt(r) or 0.0
    cash = _f(r, 'cash_at_end') or 0.0
    if ebit is None or eq is None:
        return None
    ic = eq + debt - cash
    if ic <= 0:
        return None
    nopat = ebit * 0.70  # standard SL statutory 30% corporate tax proxy
    return (nopat / ic) * 100.0


def _derive_ic(r: Dict[str, Any]) -> Optional[float]:
    eq = _f(r, 'total_equity')
    if eq is None:
        return None
    debt = _derive_debt(r) or 0.0
    cash = _f(r, 'cash_at_end') or 0.0
    ic = eq + debt - cash
    return ic if ic > 0 else None


def _derive_margin(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if num is None or den is None or den <= 0:
        return None
    return (num / den) * 100.0


def _clean_and_split_reports(reports: Sequence[Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Filter strictly valid non-leak reports, prefer Group over Company, dedupe and sort chronologically."""
    from .ratios import _has_leak_check

    best: Dict[Tuple[int, str], Tuple[int, Dict[str, Any]]] = {}
    for raw in reports:
        d = _to_dict(raw)
        if _s(d, 'status').lower() != 'valid':
            continue
        if _has_leak_check(d):
            continue
        fy = _i(d, 'fiscal_year')
        if fy <= 0:
            continue
        period = _s(d, 'period').lower()
        if period != 'annual' and period not in _Q_ORDER:
            continue
        lvl_rank = 1 if _s(d, 'level').lower() == 'group' else 0
        key = (fy, period)
        prev = best.get(key)
        if prev is None or lvl_rank > prev[0]:
            best[key] = (lvl_rank, d)

    annuals = sorted(
        (d for (fy, p), (_, d) in best.items() if p == 'annual'),
        key=lambda x: _i(x, 'fiscal_year'),
    )
    quarters = sorted(
        (d for (fy, p), (_, d) in best.items() if p in _Q_ORDER),
        key=lambda x: (_i(x, 'fiscal_year'), _Q_ORDER.get(_s(x, 'period').lower(), 0)),
    )
    return annuals, quarters


def _pick_span_pair(annuals: List[Dict[str, Any]], target_years: int, min_years: int = 3) -> Optional[Tuple[Dict[str, Any], Dict[str, Any], int]]:
    if len(annuals) < 2:
        return None
    end_r = annuals[-1]
    end_fy = _i(end_r, 'fiscal_year')
    target_fy = end_fy - target_years
    # Find closest report <= target_fy, or oldest available if span >= min_years
    candidates = [r for r in annuals[:-1] if _i(r, 'fiscal_year') <= target_fy]
    if candidates:
        start_r = candidates[-1]
    else:
        start_r = annuals[0]
    span = end_fy - _i(start_r, 'fiscal_year')
    if span < min_years:
        return None
    return start_r, end_r, span


def _is_probable_stock_split(start_r: Dict[str, Any], end_r: Dict[str, Any], sh0: float, sh1: float) -> bool:
    if sh0 <= 0 or sh1 <= sh0:
        return False
    ratio = sh1 / sh0
    nearest_int = round(ratio)
    if nearest_int < 2:
        return False
    # Exact integer split ratio (within 4%) while total equity changed < 15%
    if abs(ratio - nearest_int) / nearest_int <= 0.04:
        eq0 = _f(start_r, 'total_equity')
        eq1 = _f(end_r, 'total_equity')
        if eq0 is not None and eq1 is not None and eq0 > 0:
            eq_change = abs((eq1 - eq0) / eq0)
            if eq_change < 0.15:
                return True
        else:
            bvps0 = _derive_bvps(start_r)
            bvps1 = _derive_bvps(end_r)
            if bvps0 and bvps1 and bvps1 > 0:
                if abs((bvps0 / bvps1) - nearest_int) / nearest_int <= 0.15:
                    return True
    return False


def _compute_crisis_survival_score(
    annuals: List[Dict[str, Any]],
    is_financial: bool,
) -> Optional[float]:
    crisis = [r for r in annuals if 2020 <= _i(r, 'fiscal_year') <= 2023]
    if len(crisis) < 2:
        return None
    n = len(crisis)
    score = 0.0

    # +35: Positive Net Profit in all available crisis years (proportional)
    np_vals = [_f(r, 'net_profit') for r in crisis]
    np_pos = sum(1 for v in np_vals if v is not None and v > 0)
    score += 35.0 * (np_pos / n)

    # +25: Positive OCF (non-fin) or Equity/Assets >= 7.5% & ROA > 0.5% (financials)
    if is_financial:
        fin_ok = 0
        for r in crisis:
            eq = _f(r, 'total_equity')
            ta = _f(r, 'total_assets')
            roa = _derive_roa(r)
            eq_ratio = (eq / ta) if (eq is not None and ta is not None and ta > 0) else None
            if (eq_ratio is not None and eq_ratio >= 0.075) and (roa is not None and roa > 0.5):
                fin_ok += 1
        score += 25.0 * (fin_ok / n)
    else:
        ocf_vals = [_f(r, 'operating_cash_flow') for r in crisis]
        ocf_known = [v for v in ocf_vals if v is not None]
        if ocf_known:
            score += 25.0 * (sum(1 for v in ocf_known if v > 0) / len(ocf_known))

    # +20: Maintained positive Equity & healthy solvency
    solv_ok = True
    for r in crisis:
        eq = _f(r, 'total_equity')
        ta = _f(r, 'total_assets')
        if eq is not None and eq <= 0:
            solv_ok = False
            break
        if is_financial:
            if eq is not None and ta is not None and ta > 0 and (eq / ta) < 0.075:
                solv_ok = False
                break
        else:
            debt = _derive_debt(r)
            ebit = _derive_ebit(r)
            int_exp = _f(r, 'interest_expense')
            de = (debt / eq) if (debt is not None and eq is not None and eq > 0) else None
            icov = (ebit / abs(int_exp)) if (ebit is not None and int_exp is not None and abs(int_exp) > 0) else None
            if (de is not None and de > 1.5) and (icov is None or icov < 1.5):
                solv_ok = False
                break
    if solv_ok:
        score += 20.0

    # +20: No emergency heavy dilution (<= 25%) and ROE positive in 2022-2023
    dil_ok = True
    sh_pairs = [(r, _f(r, 'shares_outstanding')) for r in crisis if (_f(r, 'shares_outstanding') or 0) > 0]
    if len(sh_pairs) >= 2:
        r0, sh0 = sh_pairs[0]
        r1, sh1 = sh_pairs[-1]
        if sh0 and sh1 and sh1 > sh0:
            if not _is_probable_stock_split(r0, r1, sh0, sh1):
                if ((sh1 - sh0) / sh0) * 100.0 > 25.0:
                    dil_ok = False
    late_crisis = [r for r in crisis if _i(r, 'fiscal_year') in (2022, 2023)]
    roe_ok = all((_derive_roe(r) or 0.0) > 0.0 for r in late_crisis) if late_crisis else True
    if dil_ok and roe_ok:
        score += 20.0
    elif dil_ok or roe_ok:
        score += 10.0

    return round(min(100.0, max(0.0, score)), 1)


def _compute_quarterly_inflection(quarters: List[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        'q_rev_yoy_pct': None,
        'q_np_yoy_pct': None,
        'q_prev_rev_yoy_pct': None,
        'q_prev_np_yoy_pct': None,
        'earnings_accelerating': False,
        'q_yoy_growth_streak': 0,
        'quarterly_deterioration_flag': False,
    }
    if len(quarters) < 5:
        return out

    q_lookup: Dict[Tuple[int, str], Dict[str, Any]] = {
        (_i(q, 'fiscal_year'), _s(q, 'period').lower()): q for q in quarters
    }

    def _yoy(q: Dict[str, Any], field: str) -> Optional[float]:
        prev_q = q_lookup.get((_i(q, 'fiscal_year') - 1, _s(q, 'period').lower()))
        if not prev_q:
            return None
        v_cur = _f(q, field)
        v_prv = _f(prev_q, field)
        if v_cur is None or v_prv is None or v_prv <= 0:
            return None
        return ((v_cur - v_prv) / abs(v_prv)) * 100.0

    latest = quarters[-1]
    prev = quarters[-2]
    q_rev_yoy = _yoy(latest, 'revenue')
    q_np_yoy = _yoy(latest, 'net_profit')
    q_prev_rev_yoy = _yoy(prev, 'revenue')
    q_prev_np_yoy = _yoy(prev, 'net_profit')

    out['q_rev_yoy_pct'] = round(q_rev_yoy, 2) if q_rev_yoy is not None else None
    out['q_np_yoy_pct'] = round(q_np_yoy, 2) if q_np_yoy is not None else None
    out['q_prev_rev_yoy_pct'] = round(q_prev_rev_yoy, 2) if q_prev_rev_yoy is not None else None
    out['q_prev_np_yoy_pct'] = round(q_prev_np_yoy, 2) if q_prev_np_yoy is not None else None

    if (
        q_np_yoy is not None
        and q_prev_np_yoy is not None
        and q_np_yoy > q_prev_np_yoy
        and (q_rev_yoy is None or q_rev_yoy > 0.0)
    ):
        out['earnings_accelerating'] = True

    streak = 0
    for q in reversed(quarters[-4:]):
        np_yoy = _yoy(q, 'net_profit')
        if np_yoy is not None and np_yoy > 0.0:
            streak += 1
        else:
            break
    out['q_yoy_growth_streak'] = streak

    # Negative Surprise Early-Warning Shield (CSE Event-Study Lag Exploit)
    prev_yr_latest = q_lookup.get((_i(latest, 'fiscal_year') - 1, _s(latest, 'period').lower()))
    cur_np = _f(latest, 'net_profit')
    prv_np = _f(prev_yr_latest, 'net_profit') if prev_yr_latest else None
    strictly_lower = (cur_np is not None and prv_np is not None and cur_np < prv_np)

    two_q_decline = (
        q_np_yoy is not None and q_np_yoy <= -20.0
        and q_prev_np_yoy is not None and q_prev_np_yoy <= -20.0
    )
    severe_drop_with_rev = (
        q_np_yoy is not None and q_np_yoy <= -30.0
        and strictly_lower
        and (q_rev_yoy is not None and q_rev_yoy <= -10.0)
    )
    if severe_drop_with_rev or two_q_decline:
        out['quarterly_deterioration_flag'] = True

    return out


def compute_longitudinal_profile(
    reports: Sequence[Any],
    sector_model: Optional[str] = None,
    sl_infl_5y: float = 0.12,
) -> Dict[str, Any]:
    """Compute the full 5-10Y longitudinal financial profile from validated historical reports."""
    is_financial = (sector_model or '').lower() in _FINANCIAL_MODELS
    annuals, quarters = _clean_and_split_reports(reports)
    n_ann = len(annuals)
    n_qtr = len(quarters)

    if n_ann >= 8:
        timeline_tier = 'Full Cycle (8Y+)'
    elif n_ann >= 5:
        timeline_tier = '5Y+ Cycle'
    elif n_ann >= 3:
        timeline_tier = '3Y Short'
    else:
        timeline_tier = 'Snapshot Only (<3Y)'

    green_flags: List[str] = []
    red_flags: List[str] = []

    profile: Dict[str, Any] = {
        'timeline_tier': timeline_tier,
        'annual_years_count': n_ann,
        'quarterly_count': n_qtr,
        'revenue_cagr_3y': None,
        'revenue_cagr_5y': None,
        'revenue_cagr_10y': None,
        'ebit_cagr_5y': None,
        'net_profit_cagr_5y': None,
        'eps_cagr_5y': None,
        'bvps_cagr_5y': None,
        'ocf_cagr_5y': None,
        'real_revenue_cagr_5y': None,
        'profitable_years_ratio': None,
        'ocf_positive_years_ratio': None,
        'roe_5y_median': None,
        'roa_5y_median': None,
        'roic_5y_median': None,
        'gross_margin_5y_median': None,
        'op_margin_5y_median': None,
        'net_margin_5y_median': None,
        'latest_net_margin': None,
        'roe_normalized': None,
        'normalized_eps_5y': None,
        'qmj_profitability_growth_5y': None,
        'gross_profit_to_assets': None,
        'gross_profit_to_assets_5y_median': None,
        'gm_5y_std': None,
        'gm_5y_trend_bps': None,
        'roiic_5y': None,
        'share_dilution_5y_pct': None,
        'probable_stock_split': False,
        'debt_equity_5y_delta': None,
        'ccr_5y_cum': None,
        'fcf_5y_cum_positive': None,
        'roa_5y_std': None,
        'sales_growth_5y_std': None,
        'earnings_stability_score': None,
        'crisis_survival_score': None,
        'dividend_years_paid_5y': None,
        'dividend_streak_years': 0,
        'dps_cagr_5y': None,
        'payout_ratio_5y_avg': None,
        'fcf_div_coverage_5y': None,
        'dividend_aristocrat': False,
        'green_flags': green_flags,
        'red_flags': red_flags,
    }

    # Quarterly inflection works even if annual history is short
    profile.update(_compute_quarterly_inflection(quarters))
    if profile['quarterly_deterioration_flag']:
        red_flags.append('Quarterly Earnings Deterioration (YoY <= -30%)')

    if n_ann == 0:
        return profile

    latest_a = annuals[-1]
    tail5 = annuals[-5:]

    # Hit-rates
    np_all = [_f(r, 'net_profit') for r in annuals if _f(r, 'net_profit') is not None]
    if np_all:
        profile['profitable_years_ratio'] = round(sum(1 for v in np_all if v > 0) / len(np_all), 3)
    ocf_all = [_f(r, 'operating_cash_flow') for r in annuals if _f(r, 'operating_cash_flow') is not None]
    if ocf_all:
        profile['ocf_positive_years_ratio'] = round(sum(1 for v in ocf_all if v > 0) / len(ocf_all), 3)

    # CAGRs
    pair3 = _pick_span_pair(annuals, 3, min_years=3)
    if pair3:
        r0, r1, sp = pair3
        c = _cagr(_f(r0, 'revenue'), _f(r1, 'revenue'), sp)
        profile['revenue_cagr_3y'] = round(c, 4) if c is not None else None

    pair5 = _pick_span_pair(annuals, 5, min_years=3)
    if pair5:
        r0, r1, sp = pair5
        rev_c = _cagr(_f(r0, 'revenue'), _f(r1, 'revenue'), sp)
        eb_c = _cagr(_derive_ebit(r0), _derive_ebit(r1), sp)
        np_c = _cagr(_f(r0, 'net_profit'), _f(r1, 'net_profit'), sp)
        eps_c = _cagr(_f(r0, 'eps'), _f(r1, 'eps'), sp)
        bvps_c = _cagr(_derive_bvps(r0), _derive_bvps(r1), sp)
        ocf_c = _cagr(_f(r0, 'operating_cash_flow'), _f(r1, 'operating_cash_flow'), sp)
        profile['revenue_cagr_5y'] = round(rev_c, 4) if rev_c is not None else None
        profile['ebit_cagr_5y'] = round(eb_c, 4) if eb_c is not None else None
        profile['net_profit_cagr_5y'] = round(np_c, 4) if np_c is not None else None
        profile['eps_cagr_5y'] = round(eps_c, 4) if eps_c is not None else None
        profile['bvps_cagr_5y'] = round(bvps_c, 4) if bvps_c is not None else None
        profile['ocf_cagr_5y'] = round(ocf_c, 4) if ocf_c is not None else None
        if rev_c is not None and sl_infl_5y > -0.99:
            real_c = ((1.0 + rev_c) / (1.0 + sl_infl_5y)) - 1.0
            profile['real_revenue_cagr_5y'] = round(real_c, 4)

        # Dilution shield (with split protection)
        sh0 = _f(r0, 'shares_outstanding')
        sh1 = _f(r1, 'shares_outstanding')
        if sh0 and sh1 and sh0 > 0:
            if _is_probable_stock_split(r0, r1, sh0, sh1):
                profile['probable_stock_split'] = True
                profile['share_dilution_5y_pct'] = 0.0
            else:
                dil = ((sh1 - sh0) / sh0) * 100.0
                profile['share_dilution_5y_pct'] = round(dil, 2)
                if dil > 25.0:
                    red_flags.append('Heavy Share Dilution (>25% / 5Y)')

        # 5Y Deleveraging & ROIIC (non-financials)
        if not is_financial:
            d0, e0 = _derive_debt(r0), _f(r0, 'total_equity')
            d1, e1 = _derive_debt(r1), _f(r1, 'total_equity')
            if d0 is not None and e0 and e0 > 0 and d1 is not None and e1 and e1 > 0:
                profile['debt_equity_5y_delta'] = round((d1 / e1) - (d0 / e0), 3)
            ic0, ic1 = _derive_ic(r0), _derive_ic(r1)
            eb0, eb1 = _derive_ebit(r0), _derive_ebit(r1)
            if ic0 and ic1 and eb0 is not None and eb1 is not None and (ic1 - ic0) > 0.10 * ic0:
                roiic = ((eb1 * 0.70) - (eb0 * 0.70)) / (ic1 - ic0)
                profile['roiic_5y'] = round(max(-1.0, min(2.0, roiic)), 4)

        # QMJ 5Y Profitability Growth
        roe0, roe1 = _derive_roe(r0), _derive_roe(r1)
        roa0, roa1 = _derive_roa(r0), _derive_roa(r1)
        qmj_parts: List[float] = []
        if roe0 is not None and roe1 is not None:
            qmj_parts.append(roe1 - roe0)
        if roa0 is not None and roa1 is not None:
            qmj_parts.append(roa1 - roa0)
        if not is_financial:
            gm0 = _derive_margin(_f(r0, 'gross_profit'), _f(r0, 'revenue'))
            gm1 = _derive_margin(_f(r1, 'gross_profit'), _f(r1, 'revenue'))
            if gm0 is not None and gm1 is not None:
                qmj_parts.append(gm1 - gm0)
                profile['gm_5y_trend_bps'] = round((gm1 - gm0) * 100.0, 1)
        if qmj_parts:
            profile['qmj_profitability_growth_5y'] = round(sum(qmj_parts) / len(qmj_parts), 2)

    pair10 = _pick_span_pair(annuals, 9, min_years=7)
    if pair10:
        r0, r1, sp = pair10
        c10 = _cagr(_f(r0, 'revenue'), _f(r1, 'revenue'), sp)
        profile['revenue_cagr_10y'] = round(c10, 4) if c10 is not None else None

    # Through-the-cycle medians (min 3 annuals)
    roes = [v for v in (_derive_roe(r) for r in tail5) if v is not None]
    roas = [v for v in (_derive_roa(r) for r in tail5) if v is not None]
    nms = [v for v in (_derive_margin(_f(r, 'net_profit'), _f(r, 'revenue')) for r in tail5) if v is not None]
    gms = [v for v in (_derive_margin(_f(r, 'gross_profit'), _f(r, 'revenue')) for r in tail5) if v is not None]
    oms = [v for v in (_derive_margin(_derive_ebit(r), _f(r, 'revenue')) for r in tail5) if v is not None]
    roics = [v for v in (_derive_roic(r) for r in tail5) if v is not None] if not is_financial else []

    if len(roes) >= 3:
        roe_med = statistics.median(roes)
        profile['roe_5y_median'] = round(roe_med, 2)
        latest_roe = _derive_roe(latest_a)
        if latest_roe is not None:
            profile['roe_normalized'] = round(0.60 * latest_roe + 0.40 * roe_med, 2)
    if len(roas) >= 3:
        profile['roa_5y_median'] = round(statistics.median(roas), 2)
        profile['roa_5y_std'] = round(statistics.pstdev(roas), 2)
    if len(roics) >= 3:
        profile['roic_5y_median'] = round(statistics.median(roics), 2)
    if len(gms) >= 3 and not is_financial:
        profile['gross_margin_5y_median'] = round(statistics.median(gms), 2)
        profile['gm_5y_std'] = round(statistics.pstdev(gms), 2)
    if len(oms) >= 3 and not is_financial:
        profile['op_margin_5y_median'] = round(statistics.median(oms), 2)
    if len(nms) >= 3:
        nm_med = statistics.median(nms)
        profile['net_margin_5y_median'] = round(nm_med, 2)
        latest_rev = _f(latest_a, 'revenue')
        latest_sh = _f(latest_a, 'shares_outstanding')
        if latest_rev and latest_rev > 0 and latest_sh and latest_sh > 0 and not is_financial:
            profile['normalized_eps_5y'] = round((nm_med / 100.0) * latest_rev / latest_sh, 4)
    profile['latest_net_margin'] = round(_derive_margin(_f(latest_a, 'net_profit'), _f(latest_a, 'revenue')), 2) if _derive_margin(_f(latest_a, 'net_profit'), _f(latest_a, 'revenue')) is not None else None

    # Novy-Marx Gross Profitability (non-financials)
    if not is_financial:
        gp_ta_vals: List[float] = []
        for r in tail5:
            gp, ta = _f(r, 'gross_profit'), _f(r, 'total_assets')
            if gp is not None and ta is not None and ta > 0:
                gp_ta_vals.append(gp / ta)
        if gp_ta_vals:
            profile['gross_profit_to_assets'] = round(gp_ta_vals[-1], 4)
            if len(gp_ta_vals) >= 3:
                profile['gross_profit_to_assets_5y_median'] = round(statistics.median(gp_ta_vals), 4)

    # 5Y Cumulative Cash Conversion & FCF (non-financials + general)
    if len(tail5) >= 3:
        sum_np = sum(_f(r, 'net_profit') or 0.0 for r in tail5 if _f(r, 'net_profit') is not None)
        ocf_pairs = [(r, _f(r, 'operating_cash_flow')) for r in tail5 if _f(r, 'operating_cash_flow') is not None]
        if len(ocf_pairs) >= 3 and sum_np > 0:
            sum_ocf = sum(v for _, v in ocf_pairs if v is not None)
            np_for_ocf = sum(_f(r, 'net_profit') or 0.0 for r, _ in ocf_pairs)
            if np_for_ocf > 0:
                ccr = sum_ocf / np_for_ocf
                profile['ccr_5y_cum'] = round(ccr, 3)
                if not is_financial:
                    if ccr < 0.60 and n_ann >= 4:
                        red_flags.append('Weak 5Y Cash Conversion (<0.60x)')
                    elif ccr >= 0.85:
                        green_flags.append('Strong 5Y Cash Conversion')

        fcf_vals = [v for v in (_derive_fcf(r) for r in tail5) if v is not None]
        if len(fcf_vals) >= 3:
            profile['fcf_5y_cum_positive'] = sum(fcf_vals) > 0
        elif ocf_pairs:
            profile['fcf_5y_cum_positive'] = sum(v for _, v in ocf_pairs if v is not None) > 0

    # Sales growth volatility
    sg_vals: List[float] = []
    for i in range(1, len(tail5)):
        r_prev, r_cur = _f(tail5[i - 1], 'revenue'), _f(tail5[i], 'revenue')
        if r_prev and r_prev > 0 and r_cur is not None:
            sg_vals.append(((r_cur - r_prev) / r_prev) * 100.0)
    if len(sg_vals) >= 2:
        profile['sales_growth_5y_std'] = round(statistics.pstdev(sg_vals), 2)

    # Earnings Stability Score (0-100 Mohanram-inspired)
    if n_ann >= 3:
        stab = 0.0
        prof_r = profile['profitable_years_ratio'] or 0.0
        stab += 35.0 * prof_r
        roa_sd = profile['roa_5y_std']
        if roa_sd is not None:
            stab += 25.0 * max(0.0, min(1.0, 1.0 - (roa_sd / 10.0)))
        else:
            stab += 12.5
        sg_sd = profile['sales_growth_5y_std']
        if sg_sd is not None:
            stab += 20.0 * max(0.0, min(1.0, 1.0 - (sg_sd / 40.0)))
        else:
            stab += 10.0
        ccr_val = profile['ccr_5y_cum']
        if is_financial:
            stab += 20.0 if prof_r >= 0.8 else 10.0
        elif ccr_val is not None:
            if ccr_val >= 0.80:
                stab += 20.0
            elif ccr_val >= 0.60:
                stab += 10.0
        profile['earnings_stability_score'] = round(min(100.0, max(0.0, stab)), 1)

    # 5Y Compounder green flag
    if (
        timeline_tier in ('Full Cycle (8Y+)', '5Y+ Cycle')
        and (profile['revenue_cagr_5y'] or 0.0) >= 0.12
        and (profile['profitable_years_ratio'] or 0.0) >= 0.80
        and (profile['earnings_stability_score'] or 0.0) >= 65.0
    ):
        green_flags.append('5Y Compounder')

    # Sri Lanka 2020-2023 Crisis Survival Score
    cs = _compute_crisis_survival_score(annuals, is_financial=is_financial)
    profile['crisis_survival_score'] = cs
    crisis_cnt = sum(1 for r in annuals if 2020 <= _i(r, 'fiscal_year') <= 2023)
    if cs is not None and cs >= 80.0 and crisis_cnt >= 3:
        green_flags.append('SL Crisis Survivor (2020–2023)')

    # Multi-Year Dividend Aristocrat Profile
    div_paid_flags = []
    div_totals = []
    np_for_div = []
    fcf_for_div = []
    for r in tail5:
        dt = _derive_div_total(r)
        dps = _f(r, 'dividends_per_share')
        paid = (dt is not None and dt > 0) or (dps is not None and dps > 0)
        div_paid_flags.append(paid)
        if dt is not None and dt >= 0:
            div_totals.append(dt)
            np_r = _f(r, 'net_profit')
            if np_r is not None:
                np_for_div.append(np_r)
            fcf_r = _derive_fcf(r)
            if fcf_r is not None:
                fcf_for_div.append(fcf_r)
    paid_cnt = sum(1 for f in div_paid_flags if f)
    profile['dividend_years_paid_5y'] = f'{paid_cnt}/{len(tail5)}'

    streak = 0
    for r in reversed(annuals):
        dt = _derive_div_total(r)
        dps = _f(r, 'dividends_per_share')
        if (dt is not None and dt > 0) or (dps is not None and dps > 0):
            streak += 1
        else:
            break
    profile['dividend_streak_years'] = streak

    if pair5:
        r0, r1, sp = pair5
        dps_c = _cagr(_f(r0, 'dividends_per_share'), _f(r1, 'dividends_per_share'), sp)
        profile['dps_cagr_5y'] = round(dps_c, 4) if dps_c is not None else None

    sum_div = sum(div_totals)
    sum_np_div = sum(np_for_div)
    sum_fcf_div = sum(fcf_for_div)
    if sum_div > 0 and sum_np_div > 0:
        payout = (sum_div / sum_np_div) * 100.0
        profile['payout_ratio_5y_avg'] = round(payout, 1)
        if is_financial:
            cov = sum_np_div / sum_div
        else:
            cov = (sum_fcf_div / sum_div) if fcf_for_div else (sum_np_div / sum_div)
        profile['fcf_div_coverage_5y'] = round(cov, 2)
        if len(tail5) >= 4 and paid_cnt >= 4 and payout <= 90.0 and cov >= 1.0:
            profile['dividend_aristocrat'] = True
            green_flags.append('Dividend Aristocrat (5Y)')

    return profile
