from concurrent.futures import ThreadPoolExecutor
import calendar
import html as html_lib
import math
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET
import requests
from ..db.connection import get_db
from .math_utils import clamp

# DEPRECATED (legacy 6-category compatibility only — do NOT use in Top-10 scoring or coverage).
# Top-10 scoring & coverage strictly use TOP10_MACRO_WEIGHTS below.
MACRO_CATEGORY_WEIGHTS: Dict[str, float] = {
    'interest_rates_cbsl': 0.25,          # Monetary Policy, Rates & Liquidity
    'fx_lkr_stability': 0.20,             # FX & External Buffers
    'inflation_purchasing_power': 0.15,   # Inflation & Cost Pressure
    'fiscal_imf_tax_policy': 0.15,        # Real Growth, Fiscal & Debt Sustainability
    'external_tourism_commodities': 0.10, # External Inflows & Commodities
    'political_stability': 0.15,          # Political, Regulatory & Sovereign Risk (capped)
}

# (grace_days, decay_lambda_per_day) for exponential staleness decay
CATEGORY_DECAY_PARAMS: Dict[str, Tuple[int, float]] = {
    'interest_rates_cbsl': (14, 0.004),
    'fx_lkr_stability': (7, 0.006),
    'inflation_purchasing_power': (45, 0.003),
    'fiscal_imf_tax_policy': (120, 0.002),
    'external_tourism_commodities': (45, 0.003),
    'political_stability': (21, 0.005),
}

_INDICATOR_STALE_THRESHOLD_DAYS: Dict[str, int] = {
    'usd_lkr_spot': 7,
    'cbsl_opr_pct': 45,
    'cbsl_srr_pct': 90,
    'cbsl_awpr_pct': 30,
    'cbsl_tbill_364d_pct': 21,
    'ccpi_yoy_pct': 60,
    'ncpi_yoy_pct': 60,
    'cse_aspi_30d_pct': 10,
    'gross_reserves_usd_bn': 60,
    'remittances_yoy_pct': 60,
    'tourism_revenue_yoy_pct': 60,
}


def compute_staleness_days(as_of_date: Optional[str], now_dt: Optional[datetime] = None) -> Optional[int]:
    """Compute non-negative age in days from YYYY-MM-DD, ISO timestamp, or YYYY."""
    if not as_of_date or not isinstance(as_of_date, str):
        return None
    s = as_of_date.strip()
    if not s:
        return None
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        if len(s) == 4 and s.isdigit():
            dt = datetime(int(s), 12, 31, tzinfo=timezone.utc)
        elif re.match(r'^\d{4}-\d{2}-\d{2}', s):
            dt = datetime.strptime(s[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
        else:
            raw = s[:-1] + '+00:00' if s.endswith('Z') else s
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (now.date() - dt.date()).days)
    except Exception:
        return None


def compute_freshness_multiplier(factor_key: str, staleness_days: Optional[int]) -> float:
    """Exponential decay multiplier in [0.35, 1.00] based on category grace window."""
    if staleness_days is None:
        return 0.70
    grace, lam = CATEGORY_DECAY_PARAMS.get(factor_key, (30, 0.004))
    excess = max(0, int(staleness_days) - grace)
    return round(max(0.35, math.exp(-lam * excess)), 3)


def enrich_indicator_freshness(
    indicators: Dict[str, Dict[str, Any]],
    now_dt: Optional[datetime] = None,
) -> Tuple[Dict[str, Dict[str, Any]], List[str], Dict[str, Any]]:
    """Annotate indicators with staleness_days and degraded_source flag."""
    enriched: Dict[str, Dict[str, Any]] = {}
    degraded: List[str] = []
    ages: List[int] = []
    for k, raw in (indicators or {}).items():
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        age = compute_staleness_days(str(item.get('as_of_date') or ''), now_dt=now_dt)
        threshold = _INDICATOR_STALE_THRESHOLD_DAYS.get(k, 400)
        is_stale = age is not None and age > threshold
        item['staleness_days'] = age
        item['degraded_source'] = bool(is_stale)
        if is_stale:
            degraded.append(k)
        if age is not None:
            ages.append(age)
        enriched[k] = item
    summary = {
        'total_indicators': len(enriched),
        'degraded_count': len(degraded),
        'max_staleness_days': max(ages) if ages else None,
        'median_staleness_days': sorted(ages)[len(ages) // 2] if ages else None,
    }
    return enriched, sorted(degraded), summary


# ==========================================================================
# Top-10 CSE Macro & Political Regime Taxonomy (Zero-Quota First + TTL Cache)
# ==========================================================================
TOP10_MACRO_WEIGHTS: Dict[str, float] = {
    'rates_curve': 0.18,
    'inflation': 0.14,
    'fx_usd_lkr': 0.13,
    'reserves_cover': 0.10,
    'fiscal_tax': 0.10,
    'imf_debt': 0.09,
    'gdp_credit': 0.08,
    'remittances_tourism': 0.07,
    'commodities_freight': 0.06,
    'political_regulatory': 0.05,  # Strictly capped at 0.05
}

# (grace_days, decay_lambda_per_day) — daily=3d, monthly=45d, annual=180d
TOP10_DECAY_PARAMS: Dict[str, Tuple[int, float]] = {
    'rates_curve': (14, 0.004),
    'inflation': (45, 0.003),
    'fx_usd_lkr': (3, 0.010),
    'reserves_cover': (45, 0.004),
    'fiscal_tax': (180, 0.002),
    'imf_debt': (180, 0.002),
    'gdp_credit': (180, 0.002),
    'remittances_tourism': (45, 0.004),
    'commodities_freight': (14, 0.006),
    'political_regulatory': (21, 0.005),
}

TOP10_PRIMARY_SOURCES: Dict[str, List[str]] = {
    'rates_curve': [
        'https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates',
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
    ],
    'inflation': [
        'https://www.statistics.gov.lk/InflationAndPrices/StaticalInformation',
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
    ],
    'fx_usd_lkr': [
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
        'https://open.er-api.com/v6/latest/USD',
    ],
    'reserves_cover': [
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
        'https://www.imf.org/external/datamapper/api/help',
    ],
    'fiscal_tax': ['https://www.imf.org/external/datamapper/profile/LKA'],
    'imf_debt': [
        'https://www.imf.org/external/datamapper/api/help',
        'https://www.imf.org/external/datamapper/profile/LKA',
    ],
    'gdp_credit': [
        'https://data.worldbank.org/country/sri-lanka',
        'https://api.worldbank.org/v2/country/LKA/indicator/',
    ],
    'remittances_tourism': [
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
        'https://www.sltda.gov.lk',
    ],
    'commodities_freight': ['https://economynext.com/feed/'],
    'political_regulatory': [
        'https://www.fitchratings.com',
        'https://www.moodys.com',
        'https://www.spglobal.com',
        'https://www.adb.org',
    ],
}


def compute_top10_freshness_mult(category_key: str, age_days: Optional[int]) -> float:
    """Exponential decay multiplier in [0.20, 1.00] from as_of_date age."""
    if age_days is None:
        return 0.50
    grace, lam = TOP10_DECAY_PARAMS.get(category_key, (45, 0.004))
    excess = max(0, int(age_days) - grace)
    return round(max(0.20, math.exp(-lam * excess)), 3)


def should_skip_ttl_fetch(
    cached_row: Optional[Dict[str, Any]],
    *,
    ttl_hours: int = 24,
    force: bool = False,
    now_dt: Optional[datetime] = None,
) -> bool:
    """Return True when cached indicator is still within TTL window."""
    if force or not cached_row:
        return False
    fetched_raw = str(cached_row.get('fetched_at') or '').strip()
    if not fetched_raw:
        return False
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        norm = fetched_raw[:-1] + '+00:00' if fetched_raw.endswith('Z') else fetched_raw
        ft = datetime.fromisoformat(norm)
        if ft.tzinfo is None:
            ft = ft.replace(tzinfo=timezone.utc)
        elapsed_hrs = (now - ft).total_seconds() / 3600.0
        return 0.0 <= elapsed_hrs < max(1, int(ttl_hours))
    except Exception:
        return False


def compute_top10_macro_score(
    indicators: Dict[str, Dict[str, Any]],
    *,
    event_overlays: Optional[List[Dict[str, Any]]] = None,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Deterministic Top-10 CSE Macro Score (0 AI quota).

    Missing indicators are skipped (never assigned fake 0.0 certainty).
    """
    now = now_dt or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    def _ind(k: str) -> Optional[Dict[str, Any]]:
        obj = indicators.get(k)
        return obj if isinstance(obj, dict) and obj.get('value') is not None else None

    def _combine(parts: List[Tuple[float, float, Optional[int], str]]) -> Tuple[Optional[float], float, Optional[int], str]:
        if not parts:
            return None, 0.0, None, 'Missing live indicator data'
        sc = sum(p[0] for p in parts) / len(parts)
        cf = sum(p[1] for p in parts) / len(parts)
        ages = [p[2] for p in parts if p[2] is not None]
        age = min(ages) if ages else None
        note = ' · '.join(p[3] for p in parts)
        return round(clamp(sc, -1.0, 1.0), 3), round(clamp(cf, 0.1, 1.0), 3), age, note

    cat_raw: Dict[str, Tuple[Optional[float], float, Optional[int], str]] = {}

    # 1. rates_curve
    rp: List[Tuple[float, float, Optional[int], str]] = []
    opr = _ind('cbsl_opr_pct')
    if opr:
        v = float(opr['value'])
        rp.append((_piecewise_linear(v, [(6.5, 0.75), (7.75, 0.45), (8.5, 0.05), (9.0, -0.20), (11.0, -0.55), (15.0, -0.90)]), 0.90, compute_staleness_days(opr.get('as_of_date'), now), f'OPR {v:.2f}%'))
    srr = _ind('cbsl_srr_pct')
    if srr:
        v = float(srr['value'])
        rp.append((_piecewise_linear(v, [(2.0, 0.15), (3.0, -0.35), (4.5, -0.75)]), 0.85, compute_staleness_days(srr.get('as_of_date'), now), f'SRR {v:.2f}%'))
    awpr = _ind('cbsl_awpr_pct')
    if awpr:
        v = float(awpr['value'])
        rp.append((_piecewise_linear(v, [(8.5, 0.65), (10.5, 0.25), (12.5, -0.15), (16.0, -0.55), (22.0, -0.90)]), 0.90, compute_staleness_days(awpr.get('as_of_date'), now), f'AWPR {v:.2f}%'))
    tbill = _ind('cbsl_tbill_364d_pct')
    if tbill:
        v = float(tbill['value'])
        rp.append((_piecewise_linear(v, [(7.5, 0.65), (9.5, 0.25), (11.5, -0.15), (14.5, -0.55), (20.0, -0.90)]), 0.92, compute_staleness_days(tbill.get('as_of_date'), now), f'364D T-Bill {v:.2f}%'))
    cat_raw['rates_curve'] = _combine(rp)

    # 2. inflation (prefer DCS/CBSL monthly CCPI over lagging annual IMF/WB CPI)
    ccpi = _ind('ccpi_yoy_pct') or _ind('cbsl_ccpi_yoy_pct')
    imf_cpi = _ind('imf_cpi_yoy_pct')
    wb_cpi = _ind('wb_cpi_yoy_pct')
    chosen_cpi = ccpi or imf_cpi or wb_cpi
    if chosen_cpi:
        cv = float(chosen_cpi['value'])
        c_score = _piecewise_linear(cv, [(-3.0, 0.10), (1.5, 0.40), (4.8, 0.55), (6.0, 0.10), (7.5, -0.35), (10.0, -0.65), (15.0, -0.90), (25.0, -1.0)])
        c_conf = 0.92 if ccpi else (0.72 if imf_cpi else 0.55)
        cpi_label = 'CCPI' if ccpi else ('IMF CPI' if imf_cpi else 'WB CPI')
        cat_raw['inflation'] = (round(clamp(c_score, -1.0, 1.0), 3), c_conf, compute_staleness_days(chosen_cpi.get('as_of_date'), now), f'{cpi_label} {cv:.2f}% vs 5.0% target')
    else:
        cat_raw['inflation'] = (None, 0.0, None, 'Missing CPI/CCPI data')

    # 3. fx_usd_lkr
    fx = _ind('usd_lkr_spot') or _ind('cbsl_usd_lkr')
    if fx:
        fv = float(fx['value'])
        f_score = _piecewise_linear(fv, [(285.0, 0.40), (305.0, 0.20), (320.0, -0.10), (340.0, -0.50), (370.0, -0.85)])
        cat_raw['fx_usd_lkr'] = (round(clamp(f_score, -1.0, 1.0), 3), 0.88, compute_staleness_days(fx.get('as_of_date'), now), f'USD/LKR {fv:.2f}')
    else:
        cat_raw['fx_usd_lkr'] = (None, 0.0, None, 'Missing USD/LKR spot')

    # 4. reserves_cover
    res_parts: List[Tuple[float, float, Optional[int], str]] = []
    res_bn = _ind('gross_reserves_usd_bn')
    if res_bn:
        rv = float(res_bn['value'])
        res_parts.append((_piecewise_linear(rv, [(1.5, -0.85), (3.0, -0.25), (5.0, 0.25), (6.5, 0.55), (9.0, 0.85)]), 0.90, compute_staleness_days(res_bn.get('as_of_date'), now), f'Reserves ${rv:.2f}B'))
    else:
        wb_res = _ind('wb_fx_reserves_usd')
        if wb_res:
            rv = float(wb_res['value']) / 1e9
            res_parts.append((_piecewise_linear(rv, [(1.5, -0.85), (3.0, -0.25), (5.0, 0.25), (6.5, 0.55), (9.0, 0.85)]), 0.60, compute_staleness_days(wb_res.get('as_of_date'), now), f'WB Reserves ${rv:.2f}B'))
    ca = _ind('wb_current_account_pct')
    if ca:
        cv = float(ca['value'])
        res_parts.append((_piecewise_linear(cv, [(-6.0, -0.75), (-2.0, -0.25), (0.0, 0.10), (2.0, 0.45), (5.0, 0.70)]), 0.62, compute_staleness_days(ca.get('as_of_date'), now), f'CA {cv:+.2f}% GDP'))
    cat_raw['reserves_cover'] = _combine(res_parts)

    # 5. fiscal_tax
    fb = _ind('imf_fiscal_balance_gdp_pct')
    if fb:
        fv = float(fb['value'])
        cat_raw['fiscal_tax'] = (round(clamp(_piecewise_linear(fv, [(-12.0, -0.90), (-8.0, -0.50), (-5.0, -0.10), (-2.0, 0.35), (0.0, 0.65)]), -1.0, 1.0), 3), 0.72, compute_staleness_days(fb.get('as_of_date'), now), f'Fiscal {fv:+.1f}% GDP')
    else:
        cat_raw['fiscal_tax'] = (None, 0.0, None, 'Missing fiscal balance')

    # 6. imf_debt
    dg = _ind('imf_gross_debt_gdp_pct')
    if dg:
        dv = float(dg['value'])
        cat_raw['imf_debt'] = (round(clamp(_piecewise_linear(dv, [(70.0, 0.60), (90.0, 0.10), (105.0, -0.35), (125.0, -0.80)]), -1.0, 1.0), 3), 0.72, compute_staleness_days(dg.get('as_of_date'), now), f'Debt/GDP {dv:.1f}%')
    else:
        cat_raw['imf_debt'] = (None, 0.0, None, 'Missing gross debt/GDP')

    # 7. gdp_credit
    gp: List[Tuple[float, float, Optional[int], str]] = []
    gdp = _ind('imf_gdp_growth_pct') or _ind('wb_gdp_growth_pct')
    if gdp:
        gv = float(gdp['value'])
        gp.append((_piecewise_linear(gv, [(-5.0, -0.90), (0.0, -0.20), (3.0, 0.35), (5.0, 0.65), (7.0, 0.85)]), 0.75 if gdp is _ind('imf_gdp_growth_pct') else 0.60, compute_staleness_days(gdp.get('as_of_date'), now), f'GDP {gv:+.1f}%'))
    aspi = _ind('cse_aspi_30d_pct')
    if aspi:
        av = float(aspi['value'])
        gp.append((_piecewise_linear(av, [(-15.0, -0.75), (-5.0, -0.30), (0.0, 0.0), (5.0, 0.35), (12.0, 0.70)]), 0.85, compute_staleness_days(aspi.get('as_of_date'), now), f'ASPI 30D {av:+.1f}%'))
    cat_raw['gdp_credit'] = _combine(gp)

    # 8. remittances_tourism
    rtp: List[Tuple[float, float, Optional[int], str]] = []
    rem = _ind('remittances_yoy_pct')
    if rem:
        rv = float(rem['value'])
        rtp.append((_piecewise_linear(rv, [(-15.0, -0.60), (0.0, 0.0), (12.0, 0.40), (25.0, 0.70)]), 0.85, compute_staleness_days(rem.get('as_of_date'), now), f'Remit {rv:+.1f}%'))
    tour = _ind('tourism_revenue_yoy_pct')
    if tour:
        tv = float(tour['value'])
        rtp.append((_piecewise_linear(tv, [(-20.0, -0.70), (0.0, 0.0), (15.0, 0.40), (40.0, 0.75)]), 0.85, compute_staleness_days(tour.get('as_of_date'), now), f'Tourism {tv:+.1f}%'))
    cat_raw['remittances_tourism'] = _combine(rtp)

    # 9. commodities_freight
    fuel = _ind('fuel_import_shock')
    brent = _ind('brent_crude_usd')
    if fuel:
        fv = float(fuel['value'])
        f_note = f'Fuel Shock {fv:+.2f}'
        if brent:
            f_note = f"Brent ${float(brent['value']):.2f} · {f_note}"
        cat_raw['commodities_freight'] = (round(clamp(fv, -1.0, 1.0), 3), 0.78 if brent else 0.75, compute_staleness_days(fuel.get('as_of_date'), now), f_note)
    elif brent:
        bv = float(brent['value'])
        fv = compute_fuel_import_shock_from_brent(bv)
        cat_raw['commodities_freight'] = (fv, 0.72, compute_staleness_days(brent.get('as_of_date'), now), f'Brent ${bv:.2f} · Fuel Shock {fv:+.2f}')
    else:
        cat_raw['commodities_freight'] = (None, 0.0, None, 'Missing commodity/freight proxy')

    # 10. political_regulatory (capped at 0.05 weight; only populated when verified score supplied)
    pol = _ind('political_regulatory_score')
    if pol:
        pv = float(pol['value'])
        cat_raw['political_regulatory'] = (round(clamp(pv, -1.0, 1.0), 3), 0.70, compute_staleness_days(pol.get('as_of_date'), now), f'Pol/Reg {pv:+.2f}')
    else:
        cat_raw['political_regulatory'] = (None, 0.0, None, 'No verified political/regulatory override')

    weighted_sum = 0.0
    eff_weight_sum = 0.0
    cov_num = 0.0
    categories: List[Dict[str, Any]] = []

    top10_labels = {
        'rates_curve': 'CBSL Rates & Curve',
        'inflation': 'Inflation (CCPI)',
        'fx_usd_lkr': 'FX (USD/LKR)',
        'reserves_cover': 'FX Reserves & Cover',
        'fiscal_tax': 'Fiscal & Tax Policy',
        'imf_debt': 'IMF & Debt',
        'gdp_credit': 'GDP & Credit',
        'remittances_tourism': 'Remittances & Tourism',
        'commodities_freight': 'Commodities & Freight',
        'political_regulatory': 'Political & Regulatory',
    }

    for key, w in TOP10_MACRO_WEIGHTS.items():
        sc, cf, age, note = cat_raw[key]
        fm = compute_top10_freshness_mult(key, age) if sc is not None else 0.0
        ei = (w * fm * cf) if (sc is not None and cf > 0.0) else 0.0
        if ei > 0.0 and sc is not None:
            weighted_sum += ei * sc
            eff_weight_sum += ei
            cov_num += w * fm
        categories.append(
            {
                'key': key,
                'label': top10_labels.get(key, key.replace('_', ' ').title()),
                'weight': w,
                'score': sc,
                'confidence': cf,
                'age_days': age,
                'freshness_mult': fm,
                'effective_weight': round(ei, 4),
                'status': 'ok' if sc is not None else 'missing',
                'note': note,
                'evidence': note if sc is not None else 'No verified live data',
                'sources': TOP10_PRIMARY_SOURCES.get(key, []),
            }
        )

    base_score = round(clamp(100.0 * (weighted_sum / eff_weight_sum), -100.0, 100.0), 1) if eff_weight_sum > 0 else 0.0
    coverage = round(clamp(cov_num / sum(TOP10_MACRO_WEIGHTS.values()), 0.0, 1.0), 3)

    # Time-boxed global event overlay clamped to [-15, +15]
    event_pts = 0.0
    active_events = 0
    for ev in (event_overlays or []):
        if not isinstance(ev, dict):
            continue
        if ev.get('symbols') or ev.get('sectors'):
            continue  # Stock/sector-scoped events apply at overlay layer, never double-counted globally
        exp_raw = str(ev.get('expires_at') or '').strip()
        if not exp_raw:
            continue
        try:
            exp_dt = datetime.strptime(exp_raw[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
            if now > exp_dt:
                continue
        except Exception:
            continue
        eff_raw = str(ev.get('effective_from') or '').strip()
        if eff_raw:
            try:
                eff_dt = datetime.strptime(eff_raw[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
                if now < eff_dt:
                    continue
            except Exception:
                continue
        d = clamp(float(ev.get('score_delta') or 0.0), -10.0, 10.0)
        c = clamp(float(ev.get('confidence') if ev.get('confidence') is not None else 0.75), 0.1, 1.0)
        event_pts += d * c
        active_events += 1
    event_pts = round(clamp(event_pts, -15.0, 15.0), 1)
    overall_score = round(clamp(base_score + event_pts, -100.0, 100.0), 1)

    return {
        'weights_sum': round(sum(TOP10_MACRO_WEIGHTS.values()), 4),
        'base_score': base_score,
        'event_overlay_pts': event_pts,
        'active_global_events': active_events,
        'overall_score': overall_score,
        'coverage': coverage,
        'low_confidence': bool(coverage < 0.60),
        'categories': categories,
    }


def validate_ai_claim_against_evidence(
    *,
    source_url: str,
    numeric_value: Optional[float],
    evidence_items: List[Dict[str, Any]],
) -> bool:
    """Zero-hallucination gate: reject unallowlisted domains or ungrounded numbers."""
    if not source_url or classify_source_tier(source_url) is None:
        return False
    if numeric_value is None:
        return True
    needle_variants = {
        f'{numeric_value:.2f}',
        f'{numeric_value:.1f}',
        f'{numeric_value:.0f}',
        f'{abs(numeric_value):.2f}',
        f'{abs(numeric_value):.1f}',
    }
    for item in (evidence_items or []):
        if not isinstance(item, dict):
            continue
        blob = f"{item.get('title') or ''} {item.get('snippet') or ''}"
        if any(nv in blob for nv in needle_variants):
            return True
    return False


def compute_fuel_import_shock_from_brent(
    spot_usd: float,
    pct_change_3m: Optional[float] = None,
) -> float:
    """Objective [-1.0, +1.0] fuel-import shock score for net oil importer Sri Lanka.

    Higher Brent prices / surges produce negative shocks; lower Brent / drops produce positive relief.
    """
    level_sc = _piecewise_linear(
        float(spot_usd),
        [(55.0, 0.70), (70.0, 0.25), (82.0, -0.10), (95.0, -0.55), (115.0, -0.90)],
    )
    if pct_change_3m is not None and math.isfinite(pct_change_3m):
        mom_sc = _piecewise_linear(
            float(pct_change_3m),
            [(-25.0, 0.75), (-10.0, 0.30), (0.0, 0.0), (15.0, -0.40), (35.0, -0.85)],
        )
        return round(clamp(0.60 * level_sc + 0.40 * mom_sc, -1.0, 1.0), 3)
    return round(clamp(level_sc, -1.0, 1.0), 3)


def extract_missing_top10_from_evidence(
    evidence_items: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Deterministically extract verified missing Top-10 macro signals from allowlisted items.

    Never invents numbers when evidence is absent.
    """
    extracted: Dict[str, Dict[str, Any]] = {}
    for item in (evidence_items or []):
        if not isinstance(item, dict):
            continue
        url = str(item.get('url') or '').strip()
        if not url or classify_source_tier(url, str(item.get('source_name') or '')) is None:
            continue
        blob = f"{item.get('title') or ''} {item.get('snippet') or ''}"
        pub = str(item.get('published_date') or '')[:10] or datetime.now(timezone.utc).date().isoformat()
        src = str(item.get('source_name') or 'Official Feed')

        if 'remittances_yoy_pct' not in extracted:
            m = re.search(r'remittance[s]?[^.%]{0,45}?(?:up|rise[sn]?|grow[sn]?|increase[sd]?|drop[a-z]*|fall[a-z]*|decline[sd]?)[^0-9\-+]{0,15}([+\-]?\d{1,3}(?:\.\d{1,2})?)\s*%', blob, re.I)
            if m:
                val = float(m.group(1))
                if re.search(r'drop|fall|decline', m.group(0), re.I) and val > 0:
                    val = -val
                if -60.0 <= val <= 200.0:
                    extracted['remittances_yoy_pct'] = {'value': round(val, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'tourism_revenue_yoy_pct' not in extracted:
            m = re.search(r'touris[mt][^.%]{0,45}?(?:up|rise[sn]?|grow[sn]?|increase[sd]?|drop[a-z]*|fall[a-z]*|decline[sd]?)[^0-9\-+]{0,15}([+\-]?\d{1,3}(?:\.\d{1,2})?)\s*%', blob, re.I)
            if m:
                val = float(m.group(1))
                if re.search(r'drop|fall|decline', m.group(0), re.I) and val > 0:
                    val = -val
                if -80.0 <= val <= 300.0:
                    extracted['tourism_revenue_yoy_pct'] = {'value': round(val, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'cbsl_awpr_pct' not in extracted:
            m = re.search(r'(?:AWPR|prime lending rate)[^0-9]{0,30}(\d{1,2}\.\d{1,2})\s*%', blob, re.I)
            if m:
                val = float(m.group(1))
                if 4.0 <= val <= 35.0:
                    extracted['cbsl_awpr_pct'] = {'value': round(val, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'cbsl_tbill_364d_pct' not in extracted:
            m = re.search(r'(?:364[\-\s]?day|12[\-\s]?month|1[\-\s]?year)\s*(?:treasury\s*bill|t[\-\s]?bill)[^0-9]{0,35}(\d{1,2}\.\d{1,2})\s*%', blob, re.I)
            if m:
                val = float(m.group(1))
                if 4.0 <= val <= 35.0:
                    extracted['cbsl_tbill_364d_pct'] = {'value': round(val, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'gross_reserves_usd_bn' not in extracted:
            m = re.search(r'(?:official|gross|foreign)\s*reserves?[^0-9$]{0,30}\$?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:bn|billion)', blob, re.I)
            if m:
                val = float(m.group(1))
                if 0.5 <= val <= 25.0:
                    extracted['gross_reserves_usd_bn'] = {'value': round(val, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'fuel_import_shock' not in extracted:
            m = re.search(r'brent[^0-9$]{0,25}\$?\s*(\d{2,3}(?:\.\d{1,2})?)', blob, re.I)
            if m:
                bv = float(m.group(1))
                if 25.0 <= bv <= 250.0:
                    extracted['brent_crude_usd'] = {'value': round(bv, 2), 'as_of_date': pub, 'source_org': src, 'source_url': url}
                    extracted['fuel_import_shock'] = {'value': compute_fuel_import_shock_from_brent(bv), 'as_of_date': pub, 'source_org': src, 'source_url': url}

        if 'political_regulatory_score' not in extracted:
            if re.search(r'(?:fitch|moody|s&p|rating).{0,35}(?:upgrade|positive|affirm)', blob, re.I):
                extracted['political_regulatory_score'] = {'value': 0.35, 'as_of_date': pub, 'source_org': src, 'source_url': url}
            elif re.search(r'(?:fitch|moody|s&p|rating).{0,35}(?:downgrade|negative|default)', blob, re.I):
                extracted['political_regulatory_score'] = {'value': -0.50, 'as_of_date': pub, 'source_org': src, 'source_url': url}
    return extracted

TIER1_OFFICIAL = ('cbsl.gov.lk', 'treasury.gov.lk', 'statistics.gov.lk', 'cse.lk', 'sltda.gov.lk', 'open.er-api.com', 'currency-api')
TIER2_MULTILATERAL = ('imf.org', 'worldbank.org', 'fitchratings.com', 'moodys.com', 'spglobal.com', 'adb.org')
TIER3_VERIFIED_FINANCE = ('economynext.com', 'tradingeconomics.com', 'reuters.com', 'bloomberg.com', 'kpmg.com')
OFFICIAL_SOURCES_ALLOWLIST = TIER1_OFFICIAL + TIER2_MULTILATERAL + TIER3_VERIFIED_FINANCE

_BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
}
_RSS_HEADERS = {
    'User-Agent': _BROWSER_HEADERS['User-Agent'],
    'Accept': 'application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8',
}


def classify_source_tier(url: str, org: str = '') -> Optional[str]:
    low = f'{url} {org}'.lower()
    if any(d in low for d in TIER1_OFFICIAL):
        return 'Tier 1'
    if any(d in low for d in TIER2_MULTILATERAL):
        return 'Tier 2'
    if any(d in low for d in TIER3_VERIFIED_FINANCE):
        return 'Tier 3'
    if 'central bank of sri lanka' in low or 'cbsl' in low or 'colombo stock exchange' in low:
        return 'Tier 1'
    if 'world bank' in low or 'international monetary fund' in low or 'imf' in low:
        return 'Tier 2'
    return None


def ensure_official_indicators_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS macro_official_indicators (
            indicator_key TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            value REAL,
            text_value TEXT,
            unit TEXT NOT NULL,
            as_of_date TEXT NOT NULL,
            source_org TEXT NOT NULL,
            source_tier TEXT NOT NULL DEFAULT 'Tier 2',
            source_url TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        '''
    )
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(macro_official_indicators)').fetchall()}
    if 'text_value' not in cols:
        conn.execute('ALTER TABLE macro_official_indicators ADD COLUMN text_value TEXT')
    if 'source_tier' not in cols:
        conn.execute("ALTER TABLE macro_official_indicators ADD COLUMN source_tier TEXT NOT NULL DEFAULT 'Tier 2'")
    for col_name, col_def in (
        ('etag', 'TEXT'),
        ('last_modified', 'TEXT'),
        ('checksum', 'TEXT'),
        ('ttl_hours', 'INTEGER'),
    ):
        if col_name not in cols:
            conn.execute(f'ALTER TABLE macro_official_indicators ADD COLUMN {col_name} {col_def}')


def save_official_indicator(
    conn: sqlite3.Connection,
    *,
    key: str,
    label: str,
    value: Optional[float] = None,
    text_value: Optional[str] = None,
    unit: str = '',
    as_of_date: str = '',
    source_org: str = '',
    source_url: str = '',
    source_tier: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_official_indicators_table(conn)
    now_iso = datetime.now(timezone.utc).isoformat()
    tier = source_tier or classify_source_tier(source_url, source_org) or 'Tier 3'
    if value is not None or (text_value is not None and str(text_value).strip() != ''):
        conn.execute(
            '''
            INSERT INTO macro_official_indicators (
                indicator_key, label, value, text_value, unit, as_of_date, source_org, source_tier, source_url, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(indicator_key) DO UPDATE SET
                label = excluded.label,
                value = excluded.value,
                text_value = excluded.text_value,
                unit = excluded.unit,
                as_of_date = excluded.as_of_date,
                source_org = excluded.source_org,
                source_tier = excluded.source_tier,
                source_url = excluded.source_url,
                fetched_at = excluded.fetched_at
            ''',
            (
                key,
                label,
                float(value) if value is not None else None,
                str(text_value).strip() if text_value is not None else None,
                unit,
                as_of_date,
                source_org,
                tier,
                source_url,
                now_iso,
            ),
        )
        _icols = {r[1] for r in conn.execute('PRAGMA table_info(macro_official_indicators)').fetchall()}
        if 'sync_status' in _icols:
            conn.execute(
                "UPDATE macro_official_indicators SET sync_status = 'pending', updated_at = ? WHERE indicator_key = ?",
                (now_iso.replace('+00:00', 'Z'), key),
            )
    return {
        'key': key,
        'label': label,
        'value': round(float(value), 4) if value is not None else None,
        'text_value': str(text_value).strip() if text_value is not None else None,
        'unit': unit,
        'as_of_date': as_of_date,
        'source_org': source_org,
        'source_tier': tier,
        'source_url': source_url,
        'fetched_at': now_iso,
    }


def load_cached_official_indicators(conn: Optional[sqlite3.Connection] = None) -> Dict[str, Dict[str, Any]]:
    db = conn or get_db()
    ensure_official_indicators_table(db)
    rows = db.execute('SELECT * FROM macro_official_indicators').fetchall()
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        keys = r.keys() if hasattr(r, 'keys') else ()
        out[str(r['indicator_key'])] = {
            'key': str(r['indicator_key']),
            'label': str(r['label']),
            'value': float(r['value']) if r['value'] is not None else None,
            'text_value': str(r['text_value']) if ('text_value' in keys and r['text_value'] is not None) else None,
            'unit': str(r['unit']),
            'as_of_date': str(r['as_of_date']),
            'source_org': str(r['source_org']),
            'source_tier': str(r['source_tier']) if 'source_tier' in keys and r['source_tier'] else 'Tier 2',
            'source_url': str(r['source_url']),
            'fetched_at': str(r['fetched_at']),
        }
    return out


def _strip_html(raw: str) -> str:
    txt = re.sub(r'<[^>]+>', ' ', html_lib.unescape(raw or ''))
    return re.sub(r'\s+', ' ', txt).strip()


def _parse_rss_feed(url: str, default_org: str = '') -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        resp = requests.get(
            url,
            headers=_RSS_HEADERS,
            timeout=7,
        )
        if resp.status_code != 200 or not resp.text.strip():
            return items
        root = ET.fromstring(resp.text)
        for node in root.findall('.//item')[:30]:
            title = _strip_html(node.findtext('title') or '')
            link = (node.findtext('link') or '').strip()
            pub_date = (node.findtext('pubDate') or '').strip()[:32]
            desc = _strip_html(node.findtext('description') or '')[:220]
            src_el = node.find('source')
            src_url = (src_el.attrib.get('url') if src_el is not None else '') or link
            src_name = (src_el.text if src_el is not None and src_el.text else default_org) or ''
            if not src_name and link:
                m_dom = re.search(r'https?://(?:www\.)?([^/]+)', link)
                src_name = m_dom.group(1) if m_dom else 'Official Feed'
            tier = classify_source_tier(src_url or link, src_name)
            if tier is None:
                continue
            if not title:
                continue
            items.append(
                {
                    'title': title[:160],
                    'snippet': desc,
                    'url': link[:280],
                    'published_date': pub_date,
                    'source_name': src_name[:60],
                    'source_tier': tier,
                }
            )
    except Exception:
        pass
    return items


def _fetch_live_usd_lkr_spot() -> Optional[Tuple[float, str, str, str]]:
    today_iso = datetime.now(timezone.utc).date().isoformat()
    try:
        r = requests.get('https://open.er-api.com/v6/latest/USD', headers=_BROWSER_HEADERS, timeout=7)
        if r.status_code == 200:
            data = r.json()
            lkr = (data.get('rates') or {}).get('LKR')
            if lkr is not None and 150.0 <= float(lkr) <= 600.0:
                dt = today_iso
                raw_dt = str(data.get('time_last_update_utc') or '')
                if raw_dt:
                    try:
                        dt = datetime.strptime(raw_dt[:25].strip(), '%a, %d %b %Y %H:%M:%S').date().isoformat()
                    except Exception:
                        dt = today_iso
                return round(float(lkr), 2), dt, 'ExchangeRate-API', 'https://open.er-api.com/v6/latest/USD'
    except Exception:
        pass
    try:
        fb_url = 'https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json'
        r2 = requests.get(fb_url, headers=_BROWSER_HEADERS, timeout=7)
        if r2.status_code == 200:
            data2 = r2.json()
            lkr2 = (data2.get('usd') or {}).get('lkr')
            if lkr2 is not None and 150.0 <= float(lkr2) <= 600.0:
                dt2 = str(data2.get('date') or today_iso)[:16]
                return round(float(lkr2), 2), dt2, 'Currency-API', fb_url
    except Exception:
        pass
    return None


_MONTH_NAME_TO_NUM: Dict[str, int] = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4,
    'may': 5, 'june': 6, 'july': 7, 'august': 8,
    'september': 9, 'october': 10, 'november': 11, 'december': 12,
}


def _parse_release_month_end_date(text: str, fallback: str) -> str:
    """Derive YYYY-MM-DD month-end date from CBSL release slug/title (e.g. 'october-2026')."""
    if not text:
        return fallback
    m = re.search(
        r'\b(january|february|march|april|may|june|july|august|september|october|november|december)[\s\-_]+(20\d{2})\b',
        text,
        re.I,
    )
    if not m:
        return fallback
    mo = _MONTH_NAME_TO_NUM[m.group(1).lower()]
    yr = int(m.group(2))
    last_day = calendar.monthrange(yr, mo)[1]
    return f'{yr:04d}-{mo:02d}-{last_day:02d}'


def _parse_cbsl_external_sector_html(html_text: str, source_url: str, fallback_date: str) -> Dict[str, Dict[str, Any]]:
    """Deterministically parse Gross Reserves, Workers' Remittances YoY, and Tourism Earnings YoY from CBSL release HTML."""
    out: Dict[str, Dict[str, Any]] = {}
    txt = _strip_html(html_text)
    rel_date = _parse_release_month_end_date(source_url, '') or _parse_release_month_end_date(txt[:600], fallback_date)

    # Gross official reserves (GOR) ... US$ 7.1 billion
    m_res = re.search(
        r'Gross official reserves(?:\s*\(GOR\))?[^.]{0,160}?(?:US\$|\$)\s*(\d{1,2}(?:\.\d{1,2})?)\s*billion',
        txt,
        re.I,
    )
    if m_res:
        val_r = float(m_res.group(1))
        if 0.5 <= val_r <= 25.0:
            out['gross_reserves_usd_bn'] = {
                'label': 'Gross Official Reserves (CBSL)',
                'value': round(val_r, 2),
                'unit': 'USD Bn',
                'as_of_date': rel_date,
                'source_org': 'Central Bank of Sri Lanka',
                'source_tier': 'Tier 1',
                'source_url': source_url,
            }

    # Workers' remittances increased/decreased by 3.3% (year-on-year)
    m_rem = re.search(
        r'Workers.{0,3}\s+remittances\s+(increased|decreased|rose|fell|declined|grew|dropped)\s+by\s+(\d{1,3}(?:\.\d{1,2})?)\s*%',
        txt,
        re.I,
    )
    if m_rem:
        verb = m_rem.group(1).lower()
        val_rem = float(m_rem.group(2))
        if verb in ('decreased', 'fell', 'declined', 'dropped') and val_rem > 0:
            val_rem = -val_rem
        if -60.0 <= val_rem <= 200.0:
            out['remittances_yoy_pct'] = {
                'label': 'Worker Remittances YoY (CBSL)',
                'value': round(val_rem, 2),
                'unit': '%',
                'as_of_date': rel_date,
                'source_org': 'Central Bank of Sri Lanka',
                'source_tier': 'Tier 1',
                'source_url': source_url,
            }

    # Tourism earnings were estimated at US$ 193 million ..., reflecting a 3.5% increase/decrease
    m_tour = re.search(
        r'tourism earnings[^.]{0,120}?(?:reflecting|recording|marking|showing)?\s*(?:a|an)?\s*(\d{1,3}(?:\.\d{1,2})?)\s*%\s*(increase|decrease|rise|decline|drop|growth)',
        txt,
        re.I,
    )
    if not m_tour:
        m_tour = re.search(
            r'tourism earnings[^.]{0,90}?(increased|decreased|rose|fell|declined|grew|dropped)\s+by\s+(\d{1,3}(?:\.\d{1,2})?)\s*%',
            txt,
            re.I,
        )
        if m_tour:
            t_verb = m_tour.group(1).lower()
            val_t = float(m_tour.group(2))
        else:
            t_verb = ''
            val_t = None
    else:
        val_t = float(m_tour.group(1))
        t_verb = m_tour.group(2).lower()
    if val_t is not None:
        if t_verb in ('decrease', 'decreased', 'decline', 'declined', 'drop', 'dropped', 'fell') and val_t > 0:
            val_t = -val_t
        if -80.0 <= val_t <= 300.0:
            out['tourism_revenue_yoy_pct'] = {
                'label': 'Tourism Earnings YoY (CBSL)',
                'value': round(val_t, 2),
                'unit': '%',
                'as_of_date': rel_date,
                'source_org': 'Central Bank of Sri Lanka',
                'source_tier': 'Tier 1',
                'source_url': source_url,
            }
    return out


def _fetch_cbsl_direct_indicators() -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, str]]]:
    parsed: Dict[str, Dict[str, Any]] = {}
    news_items: List[Dict[str, str]] = []
    today_iso = datetime.now(timezone.utc).date().isoformat()

    try:
        r_rates = requests.get(
            'https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates',
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        if r_rates.status_code == 200:
            txt_rates = _strip_html(r_rates.text)
            m_opr = re.search(r'(?:Overnight Policy Rate|OPR)\s*(?:\(OPR\))?\s*[:\-]?\s*(\d{1,2}\.\d{1,2})\s*%?', txt_rates, re.I)
            if m_opr:
                val = float(m_opr.group(1))
                if 3.0 <= val <= 25.0:
                    parsed['cbsl_opr_pct'] = {
                        'label': 'CBSL OPR',
                        'value': val,
                        'unit': '%',
                        'as_of_date': today_iso,
                        'source_org': 'Central Bank of Sri Lanka',
                        'source_tier': 'Tier 1',
                        'source_url': 'https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates',
                    }
            m_srr = re.search(r'Statutory Reserve Ratio\s*(?:\(SRR\))?\s*[:\-]?\s*(\d{1,2}\.\d{1,2})\s*%?', txt_rates, re.I)
            if m_srr:
                val_srr = float(m_srr.group(1))
                if 0.5 <= val_srr <= 15.0:
                    parsed['cbsl_srr_pct'] = {
                        'label': 'CBSL SRR',
                        'value': val_srr,
                        'unit': '%',
                        'as_of_date': today_iso,
                        'source_org': 'Central Bank of Sri Lanka',
                        'source_tier': 'Tier 1',
                        'source_url': 'https://www.cbsl.gov.lk/en/rates-and-indicators/policy-rates',
                    }
    except Exception:
        pass

    try:
        r_news = requests.get('https://www.cbsl.gov.lk/en/news', headers=_BROWSER_HEADERS, timeout=8)
        if r_news.status_code == 200:
            links = re.findall(r'href="(/en/news/[^"]+)"[^>]*>([^<]+)<', r_news.text)
            seen_hrefs: set[str] = set()
            mpr_url = ''
            ccpi_url = ''
            ext_url = ''
            for href, raw_title in links:
                if href in seen_hrefs:
                    continue
                seen_hrefs.add(href)
                title = _strip_html(raw_title)
                full_url = f'https://www.cbsl.gov.lk{href}'
                if title:
                    news_items.append(
                        {
                            'title': title[:160],
                            'snippet': 'Official CBSL press release.',
                            'url': full_url[:280],
                            'published_date': today_iso,
                            'source_name': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                        }
                    )
                low_href = href.lower()
                if not mpr_url and ('monetary-policy-review' in low_href or 'policy rate' in title.lower()):
                    mpr_url = full_url
                if not ccpi_url and 'ccpi-inflation' in low_href:
                    ccpi_url = full_url
                if not ext_url and 'external-sector-performance' in low_href:
                    ext_url = full_url

            def _get_page(page_url: str) -> str:
                if not page_url:
                    return ''
                try:
                    rr = requests.get(page_url, headers=_BROWSER_HEADERS, timeout=8)
                    return rr.text if rr.status_code == 200 else ''
                except Exception:
                    return ''

            with ThreadPoolExecutor(max_workers=3) as sub_pool:
                f_mpr = sub_pool.submit(_get_page, mpr_url)
                f_ccpi = sub_pool.submit(_get_page, ccpi_url)
                f_ext = sub_pool.submit(_get_page, ext_url)
                mpr_html = f_mpr.result()
                ccpi_html = f_ccpi.result()
                ext_html = f_ext.result()

            if mpr_url and mpr_html:
                try:
                    tm = _strip_html(mpr_html)
                    m_opr2 = re.search(
                        r'(?:Overnight Policy Rate|OPR)[^.]{0,120}?(?:to|at)\s+(\d{1,2}\.\d{1,2})\s*(?:%|per\s*cent)',
                        tm,
                        re.I,
                    )
                    if m_opr2:
                        val2 = float(m_opr2.group(1))
                        if 3.0 <= val2 <= 25.0:
                            parsed['cbsl_opr_pct'] = {
                                'label': 'CBSL OPR',
                                'value': val2,
                                'unit': '%',
                                'as_of_date': today_iso,
                                'source_org': 'Central Bank of Sri Lanka',
                                'source_tier': 'Tier 1',
                                'source_url': mpr_url,
                            }
                    m_st = re.search(r'decided to (increase|raise|hike|maintain|hold|reduce|cut|lower)', tm, re.I)
                    if m_st:
                        verb = m_st.group(1).lower()
                        stance = 'tightening' if verb in ('increase', 'raise', 'hike') else 'easing' if verb in ('reduce', 'cut', 'lower') else 'neutral'
                        parsed['cbsl_policy_stance'] = {
                            'label': 'CBSL Policy Stance',
                            'text_value': stance,
                            'unit': '',
                            'as_of_date': today_iso,
                            'source_org': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                            'source_url': mpr_url,
                        }
                    m_srr2 = re.search(
                        r'Statutory Reserve Ratio[^.]{0,100}?(?:to|at)\s+(\d{1,2}\.\d{1,2})\s*(?:%|per\s*cent)',
                        tm,
                        re.I,
                    )
                    if m_srr2:
                        val_s2 = float(m_srr2.group(1))
                        if 0.5 <= val_s2 <= 15.0:
                            parsed['cbsl_srr_pct'] = {
                                'label': 'CBSL SRR',
                                'value': val_s2,
                                'unit': '%',
                                'as_of_date': today_iso,
                                'source_org': 'Central Bank of Sri Lanka',
                                'source_tier': 'Tier 1',
                                'source_url': mpr_url,
                            }
                    for ni in news_items:
                        if ni['url'] == mpr_url:
                            m_dec = re.search(r'(The Monetary Policy Board.{0,220})', tm)
                            if m_dec:
                                ni['snippet'] = m_dec.group(1)[:220]
                            break
                except Exception:
                    pass

            if ccpi_url and ccpi_html:
                try:
                    tc = _strip_html(ccpi_html)
                    m_ccpi = re.search(
                        r'(?:headline inflation|CCPI)[^.]{0,140}?(?:increased|accelerated|decelerated|eased|remained|stood|at|to)\s+(\-?\d{1,2}\.\d{1,2})\s*%',
                        tc,
                        re.I,
                    )
                    if m_ccpi:
                        val_c = float(m_ccpi.group(1))
                        if -10.0 <= val_c <= 80.0:
                            ccpi_dt = _parse_release_month_end_date(ccpi_url, today_iso)
                            parsed['ccpi_yoy_pct'] = {
                                'label': 'Monthly CCPI YoY',
                                'value': val_c,
                                'unit': '%',
                                'as_of_date': ccpi_dt,
                                'source_org': 'Central Bank of Sri Lanka',
                                'source_tier': 'Tier 1',
                                'source_url': ccpi_url,
                            }
                    for ni in news_items:
                        if ni['url'] == ccpi_url:
                            m_cs = re.search(r'(CCPI[^.]{0,200}\.)', tc)
                            if m_cs:
                                ni['snippet'] = m_cs.group(1)[:220]
                            break
                except Exception:
                    pass

            if ext_url and ext_html:
                try:
                    ext_parsed = _parse_cbsl_external_sector_html(ext_html, ext_url, today_iso)
                    parsed.update(ext_parsed)
                except Exception:
                    pass
    except Exception:
        pass

    return parsed, news_items


def _fetch_cbsl_rss_or_indicators() -> List[Dict[str, str]]:
    _, news_items = _fetch_cbsl_direct_indicators()
    items = list(news_items)
    for url in (
        'https://www.cbsl.gov.lk/en/rss-feeds',
        'https://www.cbsl.gov.lk/en/statistics/economic-indicators/daily-indicators',
    ):
        try:
            resp = requests.get(
                url,
                headers=_BROWSER_HEADERS,
                timeout=6,
            )
            if resp.status_code != 200:
                continue
            body = resp.text.strip()
            if body.startswith('<?xml') or '<rss' in body[:400]:
                items.extend(_parse_rss_feed(url, default_org='Central Bank of Sri Lanka'))
            else:
                text = _strip_html(body)
                if len(text) > 120:
                    snippet = text[:260]
                    items.append(
                        {
                            'title': 'CBSL Official Daily Economic Indicators & Releases',
                            'snippet': snippet,
                            'url': url,
                            'published_date': datetime.now(timezone.utc).date().isoformat(),
                            'source_name': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                        }
                    )
        except Exception:
            pass
    return items


def fetch_live_sl_official_evidence() -> Dict[str, Any]:
    gnews_base = 'https://news.google.com/rss/search?hl=en-US&gl=LK&ceid=LK:en&q='
    queries = {
        'monetary_inflation': 'site:cbsl.gov.lk OR site:economynext.com ("policy rate" OR OPR OR inflation OR CCPI OR SRR OR AWPR) "Sri Lanka" when:45d',
        'fx_reserves': 'site:cbsl.gov.lk OR site:economynext.com (reserves OR remittances OR rupee OR "USD/LKR" OR fuel) "Sri Lanka" when:45d',
        'fiscal_political': 'site:imf.org OR site:treasury.gov.lk OR site:fitchratings.com OR site:economynext.com (IMF OR budget OR parliament OR Fitch OR Moody OR debt) "Sri Lanka" when:60d',
        'sectors_external': 'site:economynext.com OR site:sltda.gov.lk OR site:cse.lk (tourism OR "credit growth" OR exports OR CSE OR stocks) "Sri Lanka" when:45d',
    }

    with ThreadPoolExecutor(max_workers=6) as pool:
        fut_econ = pool.submit(_parse_rss_feed, 'https://economynext.com/feed/', 'EconomyNext')
        fut_cbsl = pool.submit(_fetch_cbsl_rss_or_indicators)
        fut_q = {k: pool.submit(_parse_rss_feed, gnews_base + quote_plus(q)) for k, q in queries.items()}
        econ_items = fut_econ.result()
        cbsl_items = fut_cbsl.result()
        q_items = {k: f.result() for k, f in fut_q.items()}

    kw_map = {
        'monetary_inflation': ('policy rate', 'opr', 'inflation', 'ccpi', 'ncpi', 'srr', 'awpr', 'monetary', 't-bill'),
        'fx_reserves': ('reserve', 'remittance', 'rupee', 'usd/lkr', 'forex', 'fx', 'exchange rate', 'fuel', 'oil'),
        'fiscal_political': ('imf', 'budget', 'parliament', 'fitch', 'moody', 's&p', 'debt', 'tax', 'fiscal', 'cabinet'),
        'sectors_external': ('tourism', 'tourist', 'credit', 'export', 'tea', 'cse', 'aspi', 'bank', 'stock', 'gdp'),
    }

    buckets: Dict[str, List[Dict[str, str]]] = {}
    all_urls: set[str] = set()
    for bucket, kws in kw_map.items():
        combined = list(q_items.get(bucket) or [])
        for item in cbsl_items + econ_items:
            hay = f"{item['title']} {item['snippet']}".lower()
            if any(kw in hay for kw in kws):
                combined.append(item)
        dedup: List[Dict[str, str]] = []
        seen_t: set[str] = set()
        seen_u: set[str] = set()
        for it in combined:
            t_key = it['title'].lower()[:70]
            u_key = it['url']
            if t_key in seen_t or (u_key and u_key in seen_u):
                continue
            seen_t.add(t_key)
            if u_key:
                seen_u.add(u_key)
                all_urls.add(u_key)
            dedup.append(it)
            if len(dedup) >= 10:
                break
        buckets[bucket] = dedup

    total_items = sum(len(v) for v in buckets.values())
    return {
        'buckets': buckets,
        'total_items': total_items,
        'unique_urls': len(all_urls),
    }


def _fetch_world_bank_indicator(indicator_id: str) -> Optional[Tuple[float, str, str]]:
    url = f'https://api.worldbank.org/v2/country/LKA/indicator/{indicator_id}?format=json&mrv=3'
    resp = requests.get(url, timeout=7)
    if resp.status_code != 200:
        return None
    payload = resp.json()
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        return None
    for row in payload[1]:
        if isinstance(row, dict) and row.get('value') is not None:
            return float(row['value']), str(row.get('date') or ''), url
    return None


def _fetch_imf_indicator(indicator_id: str) -> Optional[Tuple[float, str, str]]:
    url = f'https://www.imf.org/external/datamapper/api/v1/{indicator_id}/LKA'
    resp = requests.get(url, timeout=7)
    if resp.status_code != 200:
        return None
    data = resp.json()
    series = (((data or {}).get('values') or {}).get(indicator_id) or {}).get('LKA')
    if not isinstance(series, dict) or not series:
        return None
    cur_year = datetime.now(timezone.utc).year
    years = sorted((int(y) for y in series.keys() if str(y).isdigit() and series[y] is not None))
    if not years:
        return None
    target_y = next((y for y in reversed(years) if y <= cur_year), years[-1])
    return float(series[str(target_y)]), str(target_y), url


def _fetch_local_cse_context(conn: sqlite3.Connection) -> Dict[str, Tuple[float, str, str]]:
    out: Dict[str, Tuple[float, str, str]] = {}
    try:
        rows = conn.execute(
            "SELECT date, close FROM prices WHERE symbol = 'ASPI' ORDER BY date DESC LIMIT 25"
        ).fetchall()
        if len(rows) >= 2:
            latest_c = float(rows[0]['close'])
            oldest_c = float(rows[-1]['close'])
            if oldest_c > 0:
                ret_pct = ((latest_c / oldest_c) - 1.0) * 100.0
                out['cse_aspi_30d_pct'] = (round(ret_pct, 2), str(rows[0]['date']), 'https://www.cse.lk')
    except Exception:
        pass
    return out


def _fetch_brent_crude_fuel_shock() -> Dict[str, Dict[str, Any]]:
    """Tier-0 zero-quota Brent crude spot & 3M momentum -> objective fuel_import_shock."""
    out: Dict[str, Dict[str, Any]] = {}
    today_iso = datetime.now(timezone.utc).date().isoformat()
    # 1) Yahoo Finance public v8 chart endpoint (BZ=F)
    try:
        yf_url = 'https://query1.finance.yahoo.com/v8/finance/chart/BZ=F?range=3mo&interval=1d'
        resp = requests.get(yf_url, headers=_BROWSER_HEADERS, timeout=6)
        if resp.status_code == 200:
            data = resp.json()
            result = (((data or {}).get('chart') or {}).get('result') or [None])[0] or {}
            closes_raw = (((result.get('indicators') or {}).get('quote') or [{}])[0]).get('close') or []
            closes = [float(c) for c in closes_raw if isinstance(c, (int, float)) and math.isfinite(c) and 25.0 <= float(c) <= 250.0]
            if closes:
                spot = closes[-1]
                pct_3m = ((spot / closes[0]) - 1.0) * 100.0 if len(closes) >= 2 and closes[0] > 0 else None
                shock = compute_fuel_import_shock_from_brent(spot, pct_3m)
                out['brent_crude_usd'] = {
                    'label': 'Brent Crude Spot',
                    'value': round(spot, 2),
                    'unit': 'USD/bbl',
                    'as_of_date': today_iso,
                    'source_org': 'ICE Brent (Yahoo Finance)',
                    'source_tier': 'Tier 3',
                    'source_url': yf_url,
                }
                out['fuel_import_shock'] = {
                    'label': 'Fuel/Energy Import Shock',
                    'value': shock,
                    'unit': 'score',
                    'as_of_date': today_iso,
                    'source_org': 'ICE Brent Objective Model',
                    'source_tier': 'Tier 3',
                    'source_url': yf_url,
                }
                return out
    except Exception:
        pass

    # 2) Stooq public daily CSV fallback (cb.f = Brent Crude Futures)
    try:
        stq_url = 'https://stooq.com/q/d/l/?s=cb.f&i=d'
        r2 = requests.get(stq_url, headers=_BROWSER_HEADERS, timeout=6)
        if r2.status_code == 200 and 'Close' in r2.text:
            lines = [ln.strip() for ln in r2.text.splitlines() if ln.strip() and not ln.startswith('Date')]
            parsed_pts: List[Tuple[str, float]] = []
            for ln in lines[-90:]:
                cols = ln.split(',')
                if len(cols) >= 5:
                    try:
                        cval = float(cols[4])
                        if 25.0 <= cval <= 250.0:
                            parsed_pts.append((cols[0][:10], cval))
                    except ValueError:
                        continue
            if parsed_pts:
                dt_last, spot = parsed_pts[-1]
                base_idx = max(0, len(parsed_pts) - 63)
                base_val = parsed_pts[base_idx][1]
                pct_3m = ((spot / base_val) - 1.0) * 100.0 if base_val > 0 and len(parsed_pts) > 5 else None
                shock = compute_fuel_import_shock_from_brent(spot, pct_3m)
                out['brent_crude_usd'] = {
                    'label': 'Brent Crude Spot',
                    'value': round(spot, 2),
                    'unit': 'USD/bbl',
                    'as_of_date': dt_last,
                    'source_org': 'ICE Brent (Stooq)',
                    'source_tier': 'Tier 3',
                    'source_url': stq_url,
                }
                out['fuel_import_shock'] = {
                    'label': 'Fuel/Energy Import Shock',
                    'value': shock,
                    'unit': 'score',
                    'as_of_date': dt_last,
                    'source_org': 'ICE Brent Objective Model',
                    'source_tier': 'Tier 3',
                    'source_url': stq_url,
                }
    except Exception:
        pass
    return out


def _fetch_cbsl_weekly_indicators() -> Dict[str, Dict[str, Any]]:
    """Tier-0 resilient CBSL parser for AWPR, 364D T-Bill, Gross Reserves & Remittances YoY."""
    parsed: Dict[str, Dict[str, Any]] = {}
    today_iso = datetime.now(timezone.utc).date().isoformat()
    urls = (
        'https://www.cbsl.gov.lk/en/rates-and-indicators',
        'https://www.cbsl.gov.lk/en/statistics/economic-indicators/daily-indicators',
        'https://www.cbsl.gov.lk/en/statistics/economic-indicators/weekly-indicators',
    )
    for url in urls:
        try:
            resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=7)
            if resp.status_code != 200 or len(resp.text) < 200:
                continue
            txt = _strip_html(resp.text)
            if 'cbsl_awpr_pct' not in parsed:
                m = re.search(r'(?:AWPR|Average Weighted Prime Lending Rate)[^0-9]{0,45}(\d{1,2}\.\d{1,2})\s*%?', txt, re.I)
                if m:
                    v = float(m.group(1))
                    if 4.0 <= v <= 35.0:
                        parsed['cbsl_awpr_pct'] = {
                            'label': 'CBSL AWPR',
                            'value': round(v, 2),
                            'unit': '%',
                            'as_of_date': today_iso,
                            'source_org': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                            'source_url': url,
                        }
            if 'cbsl_tbill_364d_pct' not in parsed:
                m = re.search(r'(?:364[\-\s]?day|12[\-\s]?month)[^0-9]{0,55}(\d{1,2}\.\d{1,2})\s*%?', txt, re.I)
                if m:
                    v = float(m.group(1))
                    if 4.0 <= v <= 35.0:
                        parsed['cbsl_tbill_364d_pct'] = {
                            'label': 'CBSL 364D T-Bill',
                            'value': round(v, 2),
                            'unit': '%',
                            'as_of_date': today_iso,
                            'source_org': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                            'source_url': url,
                        }
            if 'gross_reserves_usd_bn' not in parsed:
                m = re.search(r'(?:Gross Official Reserves|Official Reserves)[^0-9$]{0,45}\$?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:bn|billion)', txt, re.I)
                if m:
                    v = float(m.group(1))
                    if 0.5 <= v <= 25.0:
                        parsed['gross_reserves_usd_bn'] = {
                            'label': 'Gross Official Reserves',
                            'value': round(v, 2),
                            'unit': 'USD Bn',
                            'as_of_date': today_iso,
                            'source_org': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                            'source_url': url,
                        }
            if 'remittances_yoy_pct' not in parsed:
                m = re.search(r'remittance[s]?[^.%]{0,50}?(?:up|rise[sn]?|grow[sn]?|increase[sd]?|drop[a-z]*|fall[a-z]*|decline[sd]?)[^0-9\-+]{0,15}([+\-]?\d{1,3}(?:\.\d{1,2})?)\s*%', txt, re.I)
                if m:
                    v = float(m.group(1))
                    if re.search(r'drop|fall|decline', m.group(0), re.I) and v > 0:
                        v = -v
                    if -60.0 <= v <= 200.0:
                        parsed['remittances_yoy_pct'] = {
                            'label': 'Worker Remittances YoY',
                            'value': round(v, 2),
                            'unit': '%',
                            'as_of_date': today_iso,
                            'source_org': 'Central Bank of Sri Lanka',
                            'source_tier': 'Tier 1',
                            'source_url': url,
                        }
        except Exception:
            continue
    return parsed


def _fetch_sltda_tourism_indicator() -> Dict[str, Dict[str, Any]]:
    """Tier-0 resilient SLTDA tourism arrivals/earnings YoY % parser."""
    parsed: Dict[str, Dict[str, Any]] = {}
    today_iso = datetime.now(timezone.utc).date().isoformat()
    for url in (
        'https://www.sltda.gov.lk/en/statistics',
        'https://www.sltda.gov.lk/en',
    ):
        try:
            resp = requests.get(url, headers=_BROWSER_HEADERS, timeout=7)
            if resp.status_code != 200 or len(resp.text) < 200:
                continue
            txt = _strip_html(resp.text)
            m = re.search(
                r'(?:tourist arrivals|tourism earnings|tourism revenue)[^.%]{0,55}?(?:up|rise[sn]?|grow[sn]?|increase[sd]?|drop[a-z]*|fall[a-z]*|decline[sd]?)[^0-9\-+]{0,15}([+\-]?\d{1,3}(?:\.\d{1,2})?)\s*%',
                txt,
                re.I,
            )
            if m:
                v = float(m.group(1))
                if re.search(r'drop|fall|decline', m.group(0), re.I) and v > 0:
                    v = -v
                if -80.0 <= v <= 300.0:
                    parsed['tourism_revenue_yoy_pct'] = {
                        'label': 'Tourism Arrivals/Revenue YoY',
                        'value': round(v, 2),
                        'unit': '%',
                        'as_of_date': today_iso,
                        'source_org': 'SLTDA',
                        'source_tier': 'Tier 1',
                        'source_url': url,
                    }
                    break
        except Exception:
            continue
    return parsed


def fetch_all_official_indicators(force_live: bool = True) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, str]]]:
    conn = get_db()
    ensure_official_indicators_table(conn)
    cached = load_cached_official_indicators(conn)
    if not force_live and cached:
        return cached, build_source_badges(cached)

    wb_specs = [
        ('wb_gdp_growth_pct', 'World Bank Real GDP Growth', 'NY.GDP.MKTP.KD.ZG', '%'),
        ('wb_cpi_yoy_pct', 'World Bank CPI Inflation', 'FP.CPI.TOTL.ZG', '%'),
        ('wb_fx_reserves_usd', 'World Bank Gross FX Reserves', 'FI.RES.TOTL.CD', 'USD'),
        ('wb_current_account_pct', 'World Bank Current Account (% GDP)', 'BN.CAB.XOKA.GD.ZS', '% GDP'),
    ]
    imf_specs = [
        ('imf_gdp_growth_pct', 'IMF Projected Real GDP Growth', 'NGDP_RPCH', '%'),
        ('imf_cpi_yoy_pct', 'IMF Projected CPI Inflation', 'PCPIPCH', '%'),
        ('imf_gross_debt_gdp_pct', 'IMF General Govt Gross Debt (% GDP)', 'GGXWDG_NGDP', '% GDP'),
        ('imf_fiscal_balance_gdp_pct', 'IMF Fiscal Net Lending (% GDP)', 'GGXCNL_NGDP', '% GDP'),
    ]

    def _safe_call(fn, *args):
        try:
            return fn(*args)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        fut_fx = pool.submit(_safe_call, _fetch_live_usd_lkr_spot)
        fut_cbsl = pool.submit(_safe_call, _fetch_cbsl_direct_indicators)
        fut_cbsl_wk = pool.submit(_safe_call, _fetch_cbsl_weekly_indicators)
        fut_sltda = pool.submit(_safe_call, _fetch_sltda_tourism_indicator)
        fut_brent = pool.submit(_safe_call, _fetch_brent_crude_fuel_shock)
        wb_futs = {spec: pool.submit(_safe_call, _fetch_world_bank_indicator, spec[2]) for spec in wb_specs}
        imf_futs = {spec: pool.submit(_safe_call, _fetch_imf_indicator, spec[2]) for spec in imf_specs}

        fx_res = fut_fx.result()
        cbsl_pair = fut_cbsl.result()
        cbsl_direct = cbsl_pair[0] if isinstance(cbsl_pair, tuple) else {}
        cbsl_weekly = fut_cbsl_wk.result() or {}
        sltda_data = fut_sltda.result() or {}
        brent_data = fut_brent.result() or {}
        wb_results = {spec: fut.result() for spec, fut in wb_futs.items()}
        imf_results = {spec: fut.result() for spec, fut in imf_futs.items()}

    if fx_res is not None:
        fx_val, fx_dt, fx_org, fx_url = fx_res
        cached['usd_lkr_spot'] = save_official_indicator(
            conn,
            key='usd_lkr_spot',
            label='USD/LKR Spot',
            value=fx_val,
            unit='LKR',
            as_of_date=fx_dt,
            source_org=fx_org,
            source_tier='Tier 1',
            source_url=fx_url,
        )

    for bundle in (cbsl_direct, cbsl_weekly, sltda_data, brent_data):
        for c_key, c_obj in bundle.items():
            cached[c_key] = save_official_indicator(
                conn,
                key=c_key,
                label=str(c_obj.get('label') or c_key),
                value=c_obj.get('value'),
                text_value=c_obj.get('text_value'),
                unit=str(c_obj.get('unit') or ''),
                as_of_date=str(c_obj.get('as_of_date') or ''),
                source_org=str(c_obj.get('source_org') or 'Central Bank of Sri Lanka'),
                source_tier=str(c_obj.get('source_tier') or 'Tier 1'),
                source_url=str(c_obj.get('source_url') or 'https://www.cbsl.gov.lk'),
            )

    for (key, label, _code, unit), res in wb_results.items():
        if res is not None:
            val, dt, url = res
            cached[key] = save_official_indicator(
                conn,
                key=key,
                label=label,
                value=val,
                unit=unit,
                as_of_date=dt,
                source_org='World Bank',
                source_tier='Tier 2',
                source_url=url,
            )

    for (key, label, _code, unit), res in imf_results.items():
        if res is not None:
            val, dt, url = res
            cached[key] = save_official_indicator(
                conn,
                key=key,
                label=label,
                value=val,
                unit=unit,
                as_of_date=dt,
                source_org='IMF DataMapper',
                source_tier='Tier 2',
                source_url=url,
            )

    cse_data = _fetch_local_cse_context(conn)
    for key, (val, dt, url) in cse_data.items():
        cached[key] = save_official_indicator(
            conn,
            key=key,
            label='CSE ASPI 25-Session Return',
            value=val,
            unit='%',
            as_of_date=dt,
            source_org='Colombo Stock Exchange',
            source_tier='Tier 1',
            source_url=url,
        )

    conn.commit()
    return cached, build_source_badges(cached)


def build_source_badges(indicators: Dict[str, Dict[str, Any]]) -> List[Dict[str, str]]:
    seen: Dict[str, Dict[str, str]] = {}
    for item in indicators.values():
        org = str(item.get('source_org') or '')
        if org and org not in seen:
            seen[org] = {
                'organization': org,
                'tier': str(item.get('source_tier') or 'Tier 2'),
                'title': f'{org} Sri Lanka Data',
                'url': str(item.get('source_url') or ''),
                'date': str(item.get('as_of_date') or ''),
            }
    return list(seen.values())


def _piecewise_linear(val: float, points: List[Tuple[float, float]]) -> float:
    if val <= points[0][0]:
        return points[0][1]
    if val >= points[-1][0]:
        return points[-1][1]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        if x0 <= val <= x1:
            t = (val - x0) / max(1e-9, x1 - x0)
            return y0 + t * (y1 - y0)
    return 0.0


def compute_deterministic_macro_factors(
    indicators: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    def _val(k: str) -> Optional[float]:
        obj = indicators.get(k)
        return float(obj['value']) if obj and obj.get('value') is not None else None

    def _txt(k: str) -> str:
        obj = indicators.get(k)
        return str(obj.get('text_value') or '').strip().lower() if obj else ''

    opr = _val('cbsl_opr_pct')
    srr = _val('cbsl_srr_pct')
    awpr = _val('cbsl_awpr_pct')
    tbill = _val('cbsl_tbill_364d_pct')
    stance = _txt('cbsl_policy_stance')

    rate_parts: List[float] = []
    rate_notes: List[str] = []
    if opr is not None:
        s_opr = _piecewise_linear(opr, [(6.5, 0.75), (7.75, 0.45), (8.5, 0.05), (9.0, -0.20), (11.0, -0.55), (15.0, -0.90)])
        rate_parts.append(s_opr)
        rate_notes.append(f'OPR {opr:.2f}%')
    if 'tight' in stance or 'hik' in stance:
        rate_parts.append(-0.60)
        rate_notes.append(f'Stance: {stance.title()}')
    elif 'eas' in stance or 'cut' in stance:
        rate_parts.append(0.55)
        rate_notes.append(f'Stance: {stance.title()}')
    elif stance:
        rate_parts.append(0.0)
        rate_notes.append(f'Stance: {stance.title()}')
    if srr is not None:
        s_srr = _piecewise_linear(srr, [(2.0, 0.15), (3.0, -0.35), (4.5, -0.75)])
        rate_parts.append(s_srr)
        rate_notes.append(f'SRR {srr:.2f}%')
    if awpr is not None:
        s_aw = _piecewise_linear(awpr, [(8.5, 0.65), (10.5, 0.25), (12.5, -0.15), (16.0, -0.55), (22.0, -0.90)])
        rate_parts.append(s_aw)
        rate_notes.append(f'AWPR {awpr:.2f}%')
    if tbill is not None:
        s_tb = _piecewise_linear(tbill, [(7.5, 0.65), (9.5, 0.25), (11.5, -0.15), (14.5, -0.55), (20.0, -0.90)])
        rate_parts.append(s_tb)
        rate_notes.append(f'364D T-Bill {tbill:.2f}%')

    if rate_parts:
        rate_score = round(clamp(sum(rate_parts) / len(rate_parts), -1.0, 1.0), 3)
        rate_conf = 0.90
        rate_rat = f"CBSL {', '.join(rate_notes)}."
    else:
        rate_score = 0.0
        rate_conf = 0.45
        rate_rat = 'Missing live CBSL rate data; defaulted to neutral (0.00).'

    res_bn = _val('gross_reserves_usd_bn')
    if res_bn is None:
        wb_res = _val('wb_fx_reserves_usd')
        res_bn = (wb_res / 1e9) if wb_res is not None else None
    usd_lkr = _val('usd_lkr_spot') if _val('usd_lkr_spot') is not None else _val('cbsl_usd_lkr')
    remit_yoy = _val('remittances_yoy_pct')
    fuel_shock = _val('fuel_import_shock')

    fx_parts: List[float] = []
    fx_notes: List[str] = []
    if res_bn is not None:
        s_res = _piecewise_linear(res_bn, [(1.5, -0.85), (3.0, -0.25), (5.0, 0.25), (6.5, 0.55), (9.0, 0.85)])
        fx_parts.append(s_res)
        fx_notes.append(f'Reserves ${res_bn:.2f}B')
    if remit_yoy is not None:
        s_rem = _piecewise_linear(remit_yoy, [(-15.0, -0.60), (0.0, 0.0), (12.0, 0.40), (25.0, 0.70)])
        fx_parts.append(s_rem)
        fx_notes.append(f'Remittances {remit_yoy:+.1f}% YoY')
    if usd_lkr is not None:
        s_fx = _piecewise_linear(usd_lkr, [(285.0, 0.40), (305.0, 0.20), (320.0, -0.10), (340.0, -0.50), (370.0, -0.85)])
        fx_parts.append(s_fx)
        fx_notes.append(f'USD/LKR {usd_lkr:.2f}')
    if fuel_shock is not None:
        fx_parts.append(clamp(fuel_shock, -1.0, 1.0))
        fx_notes.append(f'Fuel Shock {fuel_shock:+.2f}')

    if fx_parts:
        fx_score = round(clamp(sum(fx_parts) / len(fx_parts), -1.0, 1.0), 3)
        fx_conf = 0.88 if len(fx_parts) >= 2 else 0.70
        fx_rat = f"{', '.join(fx_notes)}."
    else:
        fx_score = 0.0
        fx_conf = 0.45
        fx_rat = 'Missing live FX/reserves data; defaulted to neutral (0.00).'

    ccpi = _val('ccpi_yoy_pct') if _val('ccpi_yoy_pct') is not None else _val('cbsl_ccpi_yoy_pct')
    imf_cpi = _val('imf_cpi_yoy_pct')
    wb_cpi = _val('wb_cpi_yoy_pct')
    eff_cpi = ccpi if ccpi is not None else (imf_cpi if imf_cpi is not None else wb_cpi)
    cpi_src = 'Monthly CCPI' if ccpi is not None else ('IMF Annual CPI' if imf_cpi is not None else 'World Bank CPI')
    if eff_cpi is not None:
        infl_score = round(
            clamp(
                _piecewise_linear(
                    eff_cpi,
                    [(-3.0, 0.10), (1.5, 0.40), (4.8, 0.55), (6.0, 0.10), (7.5, -0.35), (10.0, -0.65), (15.0, -0.90), (25.0, -1.0)],
                ),
                -1.0,
                1.0,
            ),
            3,
        )
        infl_conf = 0.92 if ccpi is not None else 0.72
        infl_rat = f'{cpi_src} YoY at {eff_cpi:.2f}% vs 5.0% CBSL target.'
    else:
        infl_score = 0.0
        infl_conf = 0.45
        infl_rat = 'Missing live CPI/CCPI data; defaulted to neutral (0.00).'

    imf_gdp = _val('imf_gdp_growth_pct')
    wb_gdp = _val('wb_gdp_growth_pct')
    cab = _val('wb_current_account_pct')
    tourism_yoy = _val('tourism_revenue_yoy_pct')
    aspi_30d = _val('cse_aspi_30d_pct')
    ext_parts: List[float] = []
    ext_notes: List[str] = []
    eff_gdp = imf_gdp if imf_gdp is not None else wb_gdp
    if eff_gdp is not None:
        s_gdp = _piecewise_linear(eff_gdp, [(-5.0, -0.90), (0.0, -0.20), (3.0, 0.35), (5.0, 0.65), (7.0, 0.85)])
        ext_parts.append(s_gdp)
        ext_notes.append(f'Real GDP {eff_gdp:.1f}%')
    if tourism_yoy is not None:
        s_tour = _piecewise_linear(tourism_yoy, [(-25.0, -0.75), (-5.0, -0.25), (5.0, 0.20), (20.0, 0.60), (40.0, 0.85)])
        ext_parts.append(s_tour)
        ext_notes.append(f'Tourism {tourism_yoy:+.1f}% YoY')
    if fuel_shock is not None:
        ext_parts.append(clamp(fuel_shock, -1.0, 1.0))
        ext_notes.append(f'Energy Shock {fuel_shock:+.2f}')
    if cab is not None:
        s_cab = _piecewise_linear(cab, [(-6.0, -0.65), (-2.0, -0.10), (0.0, 0.20), (2.5, 0.55)])
        ext_parts.append(s_cab)
        ext_notes.append(f'CurrAcct {cab:.1f}% GDP')
    if aspi_30d is not None:
        s_aspi = _piecewise_linear(aspi_30d, [(-12.0, -0.50), (0.0, 0.0), (6.0, 0.35), (15.0, 0.65)])
        ext_parts.append(s_aspi)
        ext_notes.append(f'ASPI 25d {aspi_30d:+.1f}%')

    if ext_parts:
        ext_score = round(clamp(sum(ext_parts) / len(ext_parts), -1.0, 1.0), 3)
        ext_conf = 0.85
        ext_rat = f"{', '.join(ext_notes)}."
    else:
        ext_score = 0.0
        ext_conf = 0.45
        ext_rat = 'Missing external/tourism/GDP data; defaulted to neutral (0.00).'

    return {
        'interest_rates_cbsl': {
            'score': rate_score,
            'confidence': rate_conf,
            'trend': 'Tightening' if rate_score <= -0.20 else 'Easing' if rate_score >= 0.25 else 'Neutral',
            'rationale': rate_rat,
            'method': 'Official Math',
        },
        'fx_lkr_stability': {
            'score': fx_score,
            'confidence': fx_conf,
            'trend': 'Stable' if fx_score >= 0.15 else 'Pressure' if fx_score <= -0.20 else 'Mixed',
            'rationale': fx_rat,
            'method': 'Official Math',
        },
        'inflation_purchasing_power': {
            'score': infl_score,
            'confidence': infl_conf,
            'trend': 'Benign' if infl_score >= 0.20 else 'Elevated' if infl_score <= -0.20 else 'Moderate',
            'rationale': infl_rat,
            'method': 'Official Math',
        },
        'external_tourism_commodities': {
            'score': ext_score,
            'confidence': ext_conf,
            'trend': 'Improving' if ext_score >= 0.20 else 'Headwind' if ext_score <= -0.20 else 'Mixed',
            'rationale': ext_rat,
            'method': 'Official Math',
        },
    }
