"""Deterministic recomputation of `computed_ratios` from verified `reports`, `prices`, and `companies`.

Keeps `computed_ratios` synchronized whenever reports are saved, manually edited,
confirmed, or batch-extracted. Includes a clearly-flagged dividend yield estimate
from `dividends_paid / shares` when verbatim `dividends_per_share` is NULL.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..db.connection import get_db, transaction
from ..extraction.sector_rules import classify_sector_archetype, is_ratio_applicable
from .symbols import canonicalize_symbol

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _num(v: Any) -> Optional[float]:
    if v is None or v == '':
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _has_leak_check(r: Dict[str, Any]) -> bool:
    raw = r.get('extraction_checks_json')
    if not raw:
        return False
    try:
        checks = json.loads(raw) if isinstance(raw, str) else raw
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        logger.warning(
            'Malformed extraction_checks_json for report_id=%s symbol=%s; fail-safe excluding: %s',
            r.get('id'),
            r.get('symbol'),
            exc,
        )
        return True
    if not isinstance(checks, list):
        logger.warning(
            'Non-list extraction_checks_json for report_id=%s symbol=%s; fail-safe excluding',
            r.get('id'),
            r.get('symbol'),
        )
        return True
    for c in checks:
        if isinstance(c, dict) and c.get('code') in (
            'q4_annual_leak',
            'cumulative_ytd_leak',
            'comparative_annual_leak',
            'foreign_currency_usd',
        ):
            return True
    return False


def _are_quarters_contiguous(ttm_quarters: List[Dict[str, Any]], q_rank: Dict[str, int]) -> bool:
    if len(ttm_quarters) != 4:
        return False
    # Primary check: period_end_date span <= 395 days (~13 months)
    dates: List[datetime] = []
    for q in ttm_quarters:
        raw_dt = str(q.get('period_end_date') or '').strip()[:10]
        if raw_dt:
            try:
                dates.append(datetime.strptime(raw_dt, '%Y-%m-%d'))
            except ValueError:
                pass
    if len(dates) == 4:
        span_days = (max(dates) - min(dates)).days
        if span_days > 395 or span_days < 200:
            return False
    # Secondary check: span <= 4 quarter slots (allows 1 excluded leak quarter, rejects multi-quarter gaps)
    indices = sorted(
        int(q.get('fiscal_year') or 0) * 4 + q_rank.get((q.get('period') or '').strip().lower(), 0)
        for q in ttm_quarters
    )
    return (indices[-1] - indices[0]) <= 4


def _pick_effective_reports(reports: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], str]:
    """Return (latest_bs_report, ttm_flow_reports, report_period_label).

    Prefers `valid` (auto_verified) reports, `Group` level over `Company`.
    Uses TTM sum of latest 4 distinct quarters if at least as recent as the latest
    Annual report and none of the quarters are flagged with a Q4/YTD leak;
    otherwise uses the latest Annual report.
    """
    valid = [
        r for r in reports
        if (r.get('status') or '').lower() == 'valid' and not _has_leak_check(r)
    ]
    if not valid:
        return None, [], ''

    def _level_rank(r: Dict[str, Any]) -> int:
        return 1 if (r.get('level') or '').lower() == 'group' else 0

    def _fy_key(r: Dict[str, Any]) -> Tuple[int, str, int]:
        return (int(r.get('fiscal_year') or 0), str(r.get('period_end_date') or ''), _level_rank(r))

    annuals = [r for r in valid if (r.get('period') or '').lower() == 'annual']
    annuals.sort(key=_fy_key, reverse=True)
    latest_annual = annuals[0] if annuals else None

    q_rank = {'q1': 1, 'q2': 2, 'q3': 3, 'q4': 4}
    # Deduplicate quarters by (fiscal_year, period), preferring Group
    q_map: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for r in valid:
        p = (r.get('period') or '').strip().lower()
        if p not in q_rank:
            continue
        key = (int(r.get('fiscal_year') or 0), p)
        prev = q_map.get(key)
        if prev is None or _level_rank(r) > _level_rank(prev):
            q_map[key] = r
    quarters = sorted(
        q_map.values(),
        key=lambda r: (int(r.get('fiscal_year') or 0), q_rank.get((r.get('period') or '').lower(), 0)),
        reverse=True,
    )

    latest_q = quarters[0] if quarters else None
    use_ttm_q = False
    if len(quarters) >= 4 and latest_q is not None and _are_quarters_contiguous(quarters[:4], q_rank):
        if latest_annual is None:
            use_ttm_q = True
        else:
            q_fy = int(latest_q.get('fiscal_year') or 0)
            a_fy = int(latest_annual.get('fiscal_year') or 0)
            q_dt = str(latest_q.get('period_end_date') or '')
            a_dt = str(latest_annual.get('period_end_date') or '')
            if (q_dt and a_dt and q_dt > a_dt) or (not (q_dt and a_dt) and q_fy > a_fy):
                use_ttm_q = True

    if use_ttm_q:
        ttm = quarters[:4]
        bs = latest_q
        lbl = f"TTM to FY{latest_q.get('fiscal_year')} {latest_q.get('period')}"
        return bs, ttm, lbl
    if latest_annual is not None:
        lbl = f"FY{latest_annual.get('fiscal_year')} Annual"
        return latest_annual, [latest_annual], lbl
    if latest_q is not None:
        # Fallback: single quarter (insufficient for TTM flows, still gives BS)
        lbl = f"FY{latest_q.get('fiscal_year')} {latest_q.get('period')}"
        return latest_q, [], lbl
    return None, [], ''


def _sum_col(rows: List[Dict[str, Any]], col: str) -> Optional[float]:
    if not rows:
        return None
    vals = [_num(r.get(col)) for r in rows]
    if any(v is None for v in vals):
        return None
    return float(sum(v for v in vals if v is not None))


def _compute_row_for_company(
    company: Dict[str, Any],
    reports: List[Dict[str, Any]],
    latest_price: Optional[float],
    latest_price_date: Optional[str],
    week_52_high: Optional[float],
    week_52_low: Optional[float],
    merged_row: Optional[Dict[str, Any]],
    now_iso: str,
) -> Dict[str, Any]:
    symbol = company['symbol']
    std_symbol = symbol
    sector = company.get('sector') or 'Unknown'
    qty_issued = _num(company.get('quantity_issued'))
    market_cap = _num(company.get('market_cap'))
    if market_cap is None and latest_price is not None and qty_issued is not None and qty_issued > 0:
        market_cap = latest_price * qty_issued
    beta = _num((merged_row or {}).get('beta'))
    w52h = week_52_high if week_52_high is not None else _num((merged_row or {}).get('week_52_high'))
    w52l = week_52_low if week_52_low is not None else _num((merged_row or {}).get('week_52_low'))

    bs_rep, flow_reps, period_lbl = _pick_effective_reports(reports)

    pe_ttm: Optional[float] = None
    pe_reason: Optional[str] = None
    pb: Optional[float] = None
    pb_reason: Optional[str] = None
    roe: Optional[float] = None
    roe_reason: Optional[str] = None
    debt_to_equity: Optional[float] = None
    de_reason: Optional[str] = None
    div_yield: Optional[float] = None
    div_yield_reason: Optional[str] = None
    net_margin: Optional[float] = None
    net_margin_reason: Optional[str] = None

    if bs_rep is None:
        pe_reason = pb_reason = roe_reason = de_reason = div_yield_reason = net_margin_reason = 'no_verified_report'
        return {
            'symbol': symbol,
            'std_symbol': std_symbol,
            'cse_name': company.get('name') or symbol,
            'sector': sector,
            'latest_price': latest_price,
            'latest_price_date': latest_price_date,
            'market_cap': market_cap,
            'beta': beta,
            'week_52_high': w52h,
            'week_52_low': w52l,
            'quantity_issued': qty_issued,
            'pe_ttm': None,
            'pe_reason': pe_reason,
            'pb': None,
            'pb_reason': pb_reason,
            'roe': None,
            'roe_reason': roe_reason,
            'debt_to_equity': None,
            'de_reason': de_reason,
            'div_yield': None,
            'div_yield_reason': div_yield_reason,
            'net_margin': None,
            'net_margin_reason': net_margin_reason,
            'report_period': None,
            'source': 'computed',
            'computed_at': now_iso,
        }

    shares = _num(bs_rep.get('shares_outstanding')) or qty_issued
    shares_source = 'report' if _num(bs_rep.get('shares_outstanding')) else ('company_qty' if qty_issued else None)
    if shares is None:
        # Fallback 1: most recent positive shares_outstanding from any report for this symbol
        other_shares = sorted(
            [r for r in reports if _num(r.get('shares_outstanding')) and (_num(r.get('shares_outstanding')) or 0) > 0],
            key=lambda r: (int(r.get('fiscal_year') or 0), str(r.get('period_end_date') or '')),
            reverse=True,
        )
        if other_shares:
            shares = _num(other_shares[0].get('shares_outstanding'))
            shares_source = 'prior_report'
    if shares is None:
        mf_qty = _num((merged_row or {}).get('quantity_issued'))
        if mf_qty is not None and mf_qty > 0:
            shares = mf_qty
            shares_source = 'merged_qty'
    if shares is None and market_cap is not None and market_cap > 0 and latest_price is not None and latest_price > 0:
        shares = market_cap / latest_price
        shares_source = 'market_cap_implied'
    equity = _num(bs_rep.get('total_equity'))
    total_debt = _num(bs_rep.get('total_debt'))
    if total_debt is None:
        debt_parts = [_num(bs_rep.get('short_term_debt')), _num(bs_rep.get('long_term_debt')), _num(bs_rep.get('lease_liabilities'))]
        present_debt = [d for d in debt_parts if d is not None]
        if present_debt:
            total_debt = sum(present_debt)

    np_ttm = _sum_col(flow_reps, 'net_profit')
    pa_ttm = _sum_col(flow_reps, 'profit_attributable_to_parent')
    rev_ttm = _sum_col(flow_reps, 'revenue')
    eps_ttm = _sum_col(flow_reps, 'eps')
    if eps_ttm is None and np_ttm is not None and shares is not None and shares > 0:
        eps_ttm = np_ttm / shares

    # Split-safe P/E guard: if summed historical raw eps * shares diverges > 1.5x from
    # TTM attributable/net profit (e.g. post-split price vs pre-split EPS), use
    # profit / current shares so stock splits never produce bogus P/E = 1-2x.
    profit_for_pe = pa_ttm if (pa_ttm is not None and pa_ttm > 0) else np_ttm
    if (
        eps_ttm is not None
        and eps_ttm > 0
        and profit_for_pe is not None
        and profit_for_pe > 0
        and shares is not None
        and shares > 0
    ):
        eps_implied_profit = eps_ttm * shares
        div_ratio = max(eps_implied_profit / profit_for_pe, profit_for_pe / eps_implied_profit)
        if div_ratio > 1.5:
            eps_ttm = profit_for_pe / shares
            pe_reason = 'split_adjusted_from_profit'

    # P/E (TTM)
    if latest_price is None or latest_price <= 0:
        pe_reason = 'missing_price'
    elif eps_ttm is None:
        pe_reason = 'missing_eps'
    elif eps_ttm <= 0:
        pe_reason = 'negative_earnings'
    else:
        pe_ttm = round(latest_price / eps_ttm, 2)

    # P/B
    if latest_price is None or latest_price <= 0:
        pb_reason = 'missing_price'
    elif equity is None:
        pb_reason = 'missing_equity'
    elif equity <= 0:
        pb_reason = 'negative_equity'
    elif shares is None or shares <= 0:
        pb_reason = 'missing_shares'
    else:
        bvps = equity / shares
        if bvps > 0:
            pb = round(latest_price / bvps, 2)
            if shares_source in ('prior_report', 'merged_qty', 'market_cap_implied'):
                pb_reason = f'shares_from_{shares_source}'
        else:
            pb_reason = 'negative_equity'

    # ROE (%)
    if np_ttm is None:
        roe_reason = 'missing_net_profit'
    elif equity is None:
        roe_reason = 'missing_equity'
    elif equity <= 0:
        roe_reason = 'negative_equity'
    else:
        roe = round((np_ttm / equity) * 100.0, 2)

    # Debt / Equity (sector-aware N/A guard for Banks & Insurance)
    if not is_ratio_applicable('debt_to_equity', sector, symbol):
        arch = classify_sector_archetype(sector, symbol)
        debt_to_equity = None
        de_reason = f'{arch}_not_applicable'
    elif total_debt is None:
        de_reason = 'missing_debt'
    elif equity is None:
        de_reason = 'missing_equity'
    elif equity <= 0:
        de_reason = 'negative_equity'
    else:
        debt_to_equity = round(total_debt / equity, 2)

    # Net Margin (%)
    if np_ttm is None:
        net_margin_reason = 'missing_net_profit'
    elif rev_ttm is None or rev_ttm <= 0:
        net_margin_reason = 'missing_revenue'
    else:
        net_margin = round((np_ttm / rev_ttm) * 100.0, 2)

    # Dividend Yield (%):
    # 1) verbatim DPS across flow_reps (e.g. Annual or full TTM)
    # 2) latest valid Annual report's verbatim DPS
    # 3) latest valid Annual report's abs(dividends_paid) / shares (never double-count YTD quarters)
    # 4) latest single quarterly report's abs(dividends_paid) / shares (YTD cash flow proxy)
    dps_ttm = _sum_col(flow_reps, 'dividends_per_share')
    valid_annuals = sorted(
        [
            r for r in reports
            if (r.get('status') or '').lower() == 'valid' and (r.get('period') or '').lower() == 'annual'
        ],
        key=lambda r: (
            int(r.get('fiscal_year') or 0),
            str(r.get('period_end_date') or ''),
            1 if (r.get('level') or '').lower() == 'group' else 0,
        ),
        reverse=True,
    )
    latest_annual_with_dps = next(
        (r for r in valid_annuals if _num(r.get('dividends_per_share')) is not None and (_num(r.get('dividends_per_share')) or 0) > 0),
        None,
    )
    latest_annual_with_div_paid = next(
        (r for r in valid_annuals if _num(r.get('dividends_paid')) is not None and abs(_num(r.get('dividends_paid')) or 0) > 0),
        None,
    )
    def _div_paid_fallback() -> tuple[Optional[float], str]:
        if latest_annual_with_div_paid is not None and shares is not None and shares > 0:
            ann_div_paid = abs(float(latest_annual_with_div_paid['dividends_paid']))
            est_dps = ann_div_paid / shares
            est_yield = (est_dps / latest_price) * 100.0
            if 0 < est_yield <= 30.0:
                return round(est_yield, 2), 'estimated_from_annual_dividends_paid'
            return None, 'outlier_estimated_dividend'
        latest_q_with_div_paid = next(
            (r for r in flow_reps if _num(r.get('dividends_paid')) is not None and abs(_num(r.get('dividends_paid')) or 0) > 0),
            None,
        )
        if latest_q_with_div_paid is not None and shares is not None and shares > 0:
            q_div_paid = abs(float(latest_q_with_div_paid['dividends_paid']))
            est_dps = q_div_paid / shares
            est_yield = (est_dps / latest_price) * 100.0
            if 0 < est_yield <= 30.0:
                return round(est_yield, 2), 'estimated_from_latest_ytd_dividends_paid'
            return None, 'outlier_estimated_dividend'
        return None, 'missing_dividends'

    if latest_price is None or latest_price <= 0:
        div_yield_reason = 'missing_price'
    elif dps_ttm is not None and dps_ttm > 0:
        ttm_yield = (dps_ttm / latest_price) * 100.0
        if 0 < ttm_yield <= 30.0:
            div_yield = round(ttm_yield, 2)
            div_yield_reason = None
        else:
            div_yield, div_yield_reason = _div_paid_fallback()
            if div_yield is None:
                div_yield_reason = 'outlier_annual_dps'
    elif latest_annual_with_dps is not None:
        ann_dps = float(latest_annual_with_dps['dividends_per_share'])
        ann_yield = (ann_dps / latest_price) * 100.0
        if 0 < ann_yield <= 30.0:
            div_yield = round(ann_yield, 2)
            div_yield_reason = 'annual_dps_fallback'
        else:
            div_yield, div_yield_reason = _div_paid_fallback()
            if div_yield is None:
                div_yield_reason = 'outlier_annual_dps'
    else:
        div_yield, div_yield_reason = _div_paid_fallback()

    return {
        'symbol': symbol,
        'std_symbol': std_symbol,
        'cse_name': company.get('name') or symbol,
        'sector': sector,
        'latest_price': latest_price,
        'latest_price_date': latest_price_date,
        'market_cap': market_cap,
        'beta': beta,
        'week_52_high': w52h,
        'week_52_low': w52l,
        'quantity_issued': qty_issued,
        'pe_ttm': pe_ttm,
        'pe_reason': pe_reason,
        'pb': pb,
        'pb_reason': pb_reason,
        'roe': roe,
        'roe_reason': roe_reason,
        'debt_to_equity': debt_to_equity,
        'de_reason': de_reason,
        'div_yield': div_yield,
        'div_yield_reason': div_yield_reason,
        'net_margin': net_margin,
        'net_margin_reason': net_margin_reason,
        'report_period': period_lbl or None,
        'source': 'computed',
        'computed_at': now_iso,
    }


_UPSERT_SQL = """
INSERT INTO computed_ratios (
    symbol, std_symbol, cse_name, sector, latest_price, latest_price_date,
    market_cap, beta, week_52_high, week_52_low, quantity_issued,
    pe_ttm, pe_reason, pb, pb_reason, roe, roe_reason,
    debt_to_equity, de_reason, div_yield, div_yield_reason,
    net_margin, net_margin_reason, report_period, source, computed_at
) VALUES (
    :symbol, :std_symbol, :cse_name, :sector, :latest_price, :latest_price_date,
    :market_cap, :beta, :week_52_high, :week_52_low, :quantity_issued,
    :pe_ttm, :pe_reason, :pb, :pb_reason, :roe, :roe_reason,
    :debt_to_equity, :de_reason, :div_yield, :div_yield_reason,
    :net_margin, :net_margin_reason, :report_period, :source, :computed_at
)
ON CONFLICT(symbol) DO UPDATE SET
    std_symbol = excluded.std_symbol,
    cse_name = excluded.cse_name,
    sector = excluded.sector,
    latest_price = excluded.latest_price,
    latest_price_date = excluded.latest_price_date,
    market_cap = excluded.market_cap,
    beta = excluded.beta,
    week_52_high = excluded.week_52_high,
    week_52_low = excluded.week_52_low,
    quantity_issued = excluded.quantity_issued,
    pe_ttm = excluded.pe_ttm,
    pe_reason = excluded.pe_reason,
    pb = excluded.pb,
    pb_reason = excluded.pb_reason,
    roe = excluded.roe,
    roe_reason = excluded.roe_reason,
    debt_to_equity = excluded.debt_to_equity,
    de_reason = excluded.de_reason,
    div_yield = excluded.div_yield,
    div_yield_reason = excluded.div_yield_reason,
    net_margin = excluded.net_margin,
    net_margin_reason = excluded.net_margin_reason,
    report_period = excluded.report_period,
    source = excluded.source,
    computed_at = excluded.computed_at
"""


def recompute_computed_ratios_for_symbol(symbol: str, db: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    canon = canonicalize_symbol(symbol)
    conn = db or get_db()
    crow = conn.execute(
        'SELECT symbol, name, sector, market_cap, quantity_issued FROM companies WHERE symbol = ?',
        (canon,),
    ).fetchone()
    if not crow:
        return None
    company = dict(crow)

    rrows = conn.execute(
        """
        SELECT symbol, fiscal_year, period, level, period_end_date, status,
               revenue, net_profit, eps, total_equity, total_debt,
               short_term_debt, long_term_debt, lease_liabilities,
               dividends_per_share, dividends_paid, shares_outstanding
        FROM reports
        WHERE symbol = ?
        """,
        (canon,),
    ).fetchall()
    reports = [dict(r) for r in rrows]

    prow = conn.execute(
        'SELECT close, date FROM prices WHERE symbol = ? ORDER BY date DESC LIMIT 1',
        (canon,),
    ).fetchone()
    latest_price = _num(prow['close']) if prow else None
    latest_price_date = str(prow['date']) if prow else None

    w52 = conn.execute(
        """
        SELECT MAX(COALESCE(high, close)) AS hi, MIN(COALESCE(low, close)) AS lo
        FROM prices
        WHERE symbol = ? AND date >= date('now', '-365 days')
        """,
        (canon,),
    ).fetchone()
    w52h = _num(w52['hi']) if w52 else None
    w52l = _num(w52['lo']) if w52 else None

    mrow = conn.execute(
        'SELECT beta, week_52_high, week_52_low, quantity_issued, market_cap FROM merged_fundamentals WHERE std_symbol = ?',
        (canon,),
    ).fetchone()
    merged = dict(mrow) if mrow else None

    payload = _compute_row_for_company(
        company=company,
        reports=reports,
        latest_price=latest_price,
        latest_price_date=latest_price_date,
        week_52_high=w52h,
        week_52_low=w52l,
        merged_row=merged,
        now_iso=_now_iso(),
    )
    with transaction(conn):
        conn.execute(_UPSERT_SQL, payload)
        cols = {r[1] for r in conn.execute('PRAGMA table_info(computed_ratios)').fetchall()}
        if 'sync_status' in cols:
            conn.execute(
                "UPDATE computed_ratios SET sync_status = 'pending', updated_at = ? WHERE symbol = ?",
                (payload['computed_at'], canon),
            )
    return payload


def recompute_all_computed_ratios(db: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    conn = db or get_db()
    now_iso = _now_iso()

    companies = [dict(r) for r in conn.execute('SELECT symbol, name, sector, market_cap, quantity_issued FROM companies')]

    reps_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    for r in conn.execute(
        """
        SELECT symbol, fiscal_year, period, level, period_end_date, status,
               revenue, net_profit, eps, total_equity, total_debt,
               short_term_debt, long_term_debt, lease_liabilities,
               dividends_per_share, dividends_paid, shares_outstanding
        FROM reports
        """
    ):
        d = dict(r)
        reps_by_sym.setdefault(d['symbol'], []).append(d)

    latest_price_by_sym: Dict[str, Tuple[Optional[float], Optional[str]]] = {}
    for r in conn.execute(
        """
        SELECT p.symbol, p.close, p.date
        FROM prices p
        INNER JOIN (
            SELECT symbol, MAX(date) AS max_dt FROM prices GROUP BY symbol
        ) lp ON p.symbol = lp.symbol AND p.date = lp.max_dt
        """
    ):
        latest_price_by_sym[r['symbol']] = (_num(r['close']), str(r['date']))

    w52_by_sym: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    for r in conn.execute(
        """
        SELECT symbol, MAX(COALESCE(high, close)) AS hi, MIN(COALESCE(low, close)) AS lo
        FROM prices
        WHERE date >= date('now', '-365 days')
        GROUP BY symbol
        """
    ):
        w52_by_sym[r['symbol']] = (_num(r['hi']), _num(r['lo']))

    merged_by_sym: Dict[str, Dict[str, Any]] = {}
    for r in conn.execute('SELECT std_symbol, beta, week_52_high, week_52_low, quantity_issued, market_cap FROM merged_fundamentals'):
        merged_by_sym[r['std_symbol']] = dict(r)

    payloads: List[Dict[str, Any]] = []
    for c in companies:
        sym = c['symbol']
        lp, lpd = latest_price_by_sym.get(sym, (None, None))
        hi, lo = w52_by_sym.get(sym, (None, None))
        payloads.append(
            _compute_row_for_company(
                company=c,
                reports=reps_by_sym.get(sym, []),
                latest_price=lp,
                latest_price_date=lpd,
                week_52_high=hi,
                week_52_low=lo,
                merged_row=merged_by_sym.get(sym),
                now_iso=now_iso,
            )
        )

    with transaction(conn):
        conn.executemany(_UPSERT_SQL, payloads)
        cols = {r[1] for r in conn.execute('PRAGMA table_info(computed_ratios)').fetchall()}
        if 'sync_status' in cols and payloads:
            conn.execute(
                "UPDATE computed_ratios SET sync_status = 'pending', updated_at = ?",
                (now_iso,),
            )

    logger.info('Recomputed computed_ratios for %d companies at %s', len(payloads), now_iso)
    return {'count': len(payloads), 'computed_at': now_iso}
