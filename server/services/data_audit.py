import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from ..db.connection import get_db

_FINANCIAL_SECTORS = (
    'banks',
    'bank',
    'diversified financials',
    'finance',
    'insurance',
    'capital goods & finance',
)


def _is_financial_sector(sector: Optional[str]) -> bool:
    s = (sector or '').strip().lower()
    if not s:
        return False
    return any(tok in s for tok in ('bank', 'insurance', 'diversified financial', 'finance', 'leasing'))


def _parse_checks(raw_json: Optional[str]) -> List[Dict[str, Any]]:
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _rel_diff(a: float, b: float) -> float:
    denom = max(abs(a), abs(b), 1e-9)
    return abs(a - b) / denom


def _is_within_pct(local_val: Optional[float], tv_val: Optional[float], pct: float) -> Optional[bool]:
    if local_val is None or tv_val is None:
        return None
    if tv_val == 0:
        return abs(local_val) == 0
    return abs(local_val - tv_val) / abs(tv_val) <= pct


def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f
    except (TypeError, ValueError):
        return None


def _safe_round(val: Optional[float], ndigits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(float(val), ndigits)
    except Exception:
        return None


def run_data_quality_audit(conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Run a strictly read-only, noise-free data quality & accuracy audit across SQLite."""
    db = conn if conn is not None else get_db()

    # Load company metadata
    companies: Dict[str, Dict[str, Any]] = {}
    for row in db.execute(
        'SELECT symbol, name, sector, is_sp_sl20, quantity_issued FROM companies'
    ).fetchall():
        companies[row['symbol']] = {
            'name': row['name'],
            'sector': row['sector'],
            'is_sp_sl20': bool(row['is_sp_sl20']),
            'quantity_issued': _safe_float(row['quantity_issued']),
        }

    # Load all reports (read-only)
    report_rows = db.execute(
        '''
        SELECT id, symbol, fiscal_year, period, level,
               revenue, gross_profit, net_profit, profit_attributable_to_parent,
               total_assets, total_liabilities, total_equity,
               eps, shares_outstanding,
               status, extraction_status, units_multiplier,
               extraction_checks_json
        FROM reports
        ORDER BY symbol, level, fiscal_year, period
        '''
    ).fetchall()

    total_reports = len(report_rows)
    auto_verified_count = 0
    needs_review_count = 0

    flagged_rows: List[Dict[str, Any]] = []
    flagged_report_ids = set()
    by_issue_type: Counter[str] = Counter()
    fy_totals: Counter[int] = Counter()
    fy_clean: Counter[int] = Counter()
    fy_critical: Counter[int] = Counter()
    fy_high: Counter[int] = Counter()

    def _add_flag(
        rep: sqlite3.Row,
        issue_type: str,
        severity: str,
        detail: str,
    ) -> None:
        sym = rep['symbol']
        comp = companies.get(sym, {})
        fy = int(rep['fiscal_year'] or 0)
        flagged_report_ids.add(rep['id'])
        by_issue_type[issue_type] += 1
        if severity == 'CRITICAL':
            fy_critical[fy] += 1
        else:
            fy_high[fy] += 1
        flagged_rows.append(
            {
                'report_id': rep['id'],
                'symbol': sym,
                'is_sp_sl20': bool(comp.get('is_sp_sl20', False)),
                'sector': comp.get('sector') or 'Unknown',
                'fiscal_year': fy,
                'period': rep['period'] or '',
                'level': rep['level'] or '',
                'verification_status': rep['extraction_status'] or rep['status'] or 'unknown',
                'issue_type': issue_type,
                'severity': severity,
                'detail': detail,
                'revenue': _safe_float(rep['revenue']),
                'gross_profit': _safe_float(rep['gross_profit']),
                'net_profit': _safe_float(rep['net_profit']),
                'total_assets': _safe_float(rep['total_assets']),
                'total_equity': _safe_float(rep['total_equity']),
            }
        )

    # Group for sequential checks (unit_scale_jump, q4_annual_leak, comparative_annual_leak)
    annual_by_sym_lvl: Dict[Tuple[str, str], List[sqlite3.Row]] = defaultdict(list)
    quarterly_by_sym_lvl: Dict[Tuple[str, str], List[sqlite3.Row]] = defaultdict(list)
    by_sym_lvl_fy_period: Dict[Tuple[str, str, int, str], sqlite3.Row] = {}

    for rep in report_rows:
        sym = rep['symbol']
        lvl = rep['level'] or 'Group'
        fy = int(rep['fiscal_year'] or 0)
        per = rep['period'] or ''
        comp = companies.get(sym, {})
        sector = comp.get('sector')
        qty = comp.get('quantity_issued')
        is_fin = _is_financial_sector(sector)

        fy_totals[fy] += 1
        ext_st = (rep['extraction_status'] or '').lower()
        st = (rep['status'] or '').lower()
        if ext_st in ('auto_verified', 'manual') or st == 'valid':
            auto_verified_count += 1
        if ext_st == 'needs_review' or st == 'needs_review':
            needs_review_count += 1

        by_sym_lvl_fy_period[(sym, lvl, fy, per)] = rep
        if per == 'Annual':
            annual_by_sym_lvl[(sym, lvl)].append(rep)
        elif per in ('Q1', 'Q2', 'Q3', 'Q4'):
            quarterly_by_sym_lvl[(sym, lvl)].append(rep)

        rev = _safe_float(rep['revenue'])
        gp = _safe_float(rep['gross_profit'])
        np_val = _safe_float(rep['net_profit'])
        ta = _safe_float(rep['total_assets'])
        tl = _safe_float(rep['total_liabilities'])
        te = _safe_float(rep['total_equity'])

        # CRITICAL: Foreign currency (USD / non-LKR) flagged in extraction checks
        checks = _parse_checks(rep['extraction_checks_json'])
        for chk in checks:
            if isinstance(chk, dict) and chk.get('code') in ('foreign_currency_usd', 'foreign_currency'):
                _add_flag(
                    rep,
                    'foreign_currency_usd',
                    'CRITICAL',
                    chk.get('message') or 'Non-LKR reporting currency flagged on report',
                )
                break

        # CRITICAL: Balance sheet imbalance > 2%
        if ta is not None and tl is not None and te is not None and ta != 0:
            imbalance = abs(ta - (tl + te)) / abs(ta)
            if imbalance > 0.02:
                _add_flag(
                    rep,
                    'bs_imbalance',
                    'CRITICAL',
                    f'TA ({ta:,.0f}) vs TL+TE ({tl + te:,.0f}) differs by {imbalance * 100:.1f}%',
                )

        # CRITICAL: Tiny total assets (note-number extraction) for real companies
        if ta is not None and 0 < ta < 1_000_000 and (qty is None or qty >= 10_000):
            _add_flag(
                rep,
                'tiny_assets_note_number',
                'CRITICAL',
                f'Total assets ({ta:,.0f}) < 1,000,000; likely note-number extraction or missed unit scale',
            )

        # CRITICAL: Mixed scale inside same report (|NP| > 2x TA)
        if ta is not None and ta > 0 and np_val is not None and abs(np_val) > ta * 2.0:
            _add_flag(
                rep,
                'mixed_scale_detected',
                'CRITICAL',
                f'Net profit ({np_val:,.0f}) exceeds 2x total assets ({ta:,.0f}); likely mixed IS/BS scale',
            )

        # HIGH: Gross profit > Revenue * 1.01 (non-financials only)
        if not is_fin and gp is not None and rev is not None and rev > 0 and gp > rev * 1.01:
            _add_flag(
                rep,
                'gp_gt_revenue',
                'HIGH',
                f'Gross profit ({gp:,.0f}) > revenue ({rev:,.0f}) ({gp / rev:.2f}x)',
            )

        # HIGH: Negative revenue
        if rev is not None and rev < 0:
            _add_flag(
                rep,
                'negative_revenue',
                'HIGH',
                f'Revenue is negative ({rev:,.0f})',
            )

        # HIGH: Pre-split EPS mismatch (> 2.5x divergence between eps*shares and profit)
        eps_val = _safe_float(rep['eps'])
        sh_val = _safe_float(rep['shares_outstanding'])
        pa_val = _safe_float(rep['profit_attributable_to_parent'])
        profit_ref = pa_val if (pa_val is not None and pa_val > 0) else np_val
        if (
            eps_val is not None and eps_val > 0
            and sh_val is not None and sh_val > 0
            and profit_ref is not None and profit_ref > 0
        ):
            implied_p = abs(eps_val * sh_val)
            p_ratio = max(implied_p / abs(profit_ref), abs(profit_ref) / implied_p)
            if p_ratio > 2.5:
                _add_flag(
                    rep,
                    'pre_split_eps_mismatch',
                    'HIGH',
                    f'eps*shares ({implied_p:,.0f}) diverges {p_ratio:.2f}x from profit ({profit_ref:,.0f})',
                )

    # Sequential checks: unit_scale_jump & comparative_annual_leak
    for (_sym, _lvl), ann_list in annual_by_sym_lvl.items():
        ann_sorted = sorted(ann_list, key=lambda r: int(r['fiscal_year'] or 0))
        prev = None
        for cur in ann_sorted:
            if prev is not None and int(cur['fiscal_year'] or 0) == int(prev['fiscal_year'] or 0) + 1:
                p_rev, c_rev = _safe_float(prev['revenue']), _safe_float(cur['revenue'])
                p_ta, c_ta = _safe_float(prev['total_assets']), _safe_float(cur['total_assets'])

                # Comparative column leak in Annual
                if (
                    p_rev is not None and c_rev is not None and p_rev > 0 and c_rev > 0
                    and p_ta is not None and c_ta is not None and p_ta > 0 and c_ta > 0
                    and _rel_diff(c_rev, p_rev) <= 0.0005
                    and _rel_diff(c_ta, p_ta) <= 0.0005
                ):
                    _add_flag(
                        cur,
                        'comparative_annual_leak',
                        'HIGH',
                        f"FY{cur['fiscal_year']} Annual rev & TA match FY{prev['fiscal_year']} Annual identically",
                    )

                # Consecutive >= 100x / <= 0.01x jump
                if p_ta is not None and c_ta is not None and p_ta > 0 and c_ta > 0:
                    ratio = c_ta / p_ta
                    if ratio >= 100.0 or ratio <= 0.01:
                        _add_flag(
                            cur,
                            'unit_scale_jump',
                            'CRITICAL',
                            f"Total assets jumped {ratio:.4g}x vs FY{prev['fiscal_year']} Annual ({p_ta:,.0f} -> {c_ta:,.0f})",
                        )
                elif p_rev is not None and c_rev is not None and p_rev > 0 and c_rev > 0:
                    ratio = c_rev / p_rev
                    if ratio >= 100.0 or ratio <= 0.01:
                        _add_flag(
                            cur,
                            'unit_scale_jump',
                            'CRITICAL',
                            f"Revenue jumped {ratio:.4g}x vs FY{prev['fiscal_year']} Annual ({p_rev:,.0f} -> {c_rev:,.0f})",
                        )
            prev = cur

    period_rank = {'Q1': 1, 'Q2': 2, 'Q3': 3, 'Q4': 4}
    for (sym, lvl), q_list in quarterly_by_sym_lvl.items():
        q_sorted = sorted(
            q_list,
            key=lambda r: (int(r['fiscal_year'] or 0), period_rank.get(r['period'] or '', 9)),
        )
        prev = None
        for cur in q_sorted:
            fy = int(cur['fiscal_year'] or 0)
            per = cur['period'] or ''

            # HIGH: Q4 duplicating same FY Annual
            if per == 'Q4':
                ann = by_sym_lvl_fy_period.get((sym, lvl, fy, 'Annual'))
                if ann is not None:
                    q_rev, a_rev = _safe_float(cur['revenue']), _safe_float(ann['revenue'])
                    q_np, a_np = _safe_float(cur['net_profit']), _safe_float(ann['net_profit'])
                    if (
                        q_rev is not None and a_rev is not None and q_rev > 0 and a_rev > 0
                        and q_np is not None and a_np is not None
                        and _rel_diff(q_rev, a_rev) <= 0.005
                        and _rel_diff(q_np, a_np) <= 0.005
                    ):
                        _add_flag(
                            cur,
                            'q4_annual_leak',
                            'HIGH',
                            f'Q4 rev ({q_rev:,.0f}) & NP ({q_np:,.0f}) match FY{fy} Annual within 0.5%',
                        )

            # HIGH: Q2/Q3 cumulative 6M/9M YTD leak (>= 1.85x same FY Q1 revenue)
            if per in ('Q2', 'Q3'):
                q1 = by_sym_lvl_fy_period.get((sym, lvl, fy, 'Q1'))
                if q1 is not None:
                    q1_rev = _safe_float(q1['revenue'])
                    c_rev = _safe_float(cur['revenue'])
                    if q1_rev is not None and c_rev is not None and q1_rev > 0 and c_rev >= 1.85 * q1_rev:
                        _add_flag(
                            cur,
                            'cumulative_ytd_leak',
                            'HIGH',
                            f'{per} rev ({c_rev:,.0f}) is {c_rev / q1_rev:.2f}x FY{fy} Q1 ({q1_rev:,.0f})',
                        )

            # Consecutive >= 100x / <= 0.01x jump across quarters
            if prev is not None:
                p_ta, c_ta = _safe_float(prev['total_assets']), _safe_float(cur['total_assets'])
                p_rev, c_rev = _safe_float(prev['revenue']), _safe_float(cur['revenue'])
                flagged_jump = False
                if p_ta is not None and c_ta is not None and p_ta > 0 and c_ta > 0:
                    ratio = c_ta / p_ta
                    if ratio >= 100.0 or ratio <= 0.01:
                        _add_flag(
                            cur,
                            'unit_scale_jump',
                            'CRITICAL',
                            f"Total assets jumped {ratio:.4g}x vs {prev['fiscal_year']} {prev['period']} ({p_ta:,.0f} -> {c_ta:,.0f})",
                        )
                        flagged_jump = True
                if not flagged_jump and p_rev is not None and c_rev is not None and p_rev > 0 and c_rev > 0:
                    ratio = c_rev / p_rev
                    if ratio >= 100.0 or ratio <= 0.01:
                        _add_flag(
                            cur,
                            'unit_scale_jump',
                            'CRITICAL',
                            f"Revenue jumped {ratio:.4g}x vs {prev['fiscal_year']} {prev['period']} ({p_rev:,.0f} -> {c_rev:,.0f})",
                        )
            prev = cur

    # Compute per-FY clean counts
    for rep in report_rows:
        fy = int(rep['fiscal_year'] or 0)
        if rep['id'] not in flagged_report_ids:
            fy_clean[fy] += 1

    # TradingView cross-check (computed_ratios vs merged_fundamentals joined on cse_symbol)
    tv_cross_check: Dict[str, Dict[str, Any]] = {}
    tv_outliers: List[Dict[str, Any]] = []
    tables = {
        r['name']
        for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    if 'computed_ratios' in tables and 'merged_fundamentals' in tables:
        tv_rows = db.execute(
            '''
            SELECT c.symbol, c.sector, c.pe_ttm AS local_pe, c.pb AS local_pb, c.roe AS local_roe,
                   m.price_earnings_ttm AS tv_pe, m.price_book_fq AS tv_pb, m.return_on_equity AS tv_roe
            FROM computed_ratios c
            INNER JOIN merged_fundamentals m ON m.cse_symbol = c.symbol
            '''
        ).fetchall()

        metrics = [
            ('pe_ttm', 'local_pe', 'tv_pe'),
            ('pb', 'local_pb', 'tv_pb'),
            ('roe', 'local_roe', 'tv_roe'),
        ]
        for label, loc_col, tv_col in metrics:
            total_pairs = 0
            within_5 = 0
            within_20 = 0
            for r in tv_rows:
                lv = _safe_float(r[loc_col])
                tv = _safe_float(r[tv_col])
                m5 = _is_within_pct(lv, tv, 0.05)
                if m5 is None:
                    continue
                total_pairs += 1
                if m5:
                    within_5 += 1
                if _is_within_pct(lv, tv, 0.20):
                    within_20 += 1
            tv_cross_check[label] = {
                'compared': total_pairs,
                'within_5_pct': round((within_5 / total_pairs) * 100.0, 1) if total_pairs else None,
                'within_20_pct': round((within_20 / total_pairs) * 100.0, 1) if total_pairs else None,
            }

        for r in tv_rows:
            sym = r['symbol']
            comp = companies.get(sym, {})
            l_pe, t_pe = _safe_float(r['local_pe']), _safe_float(r['tv_pe'])
            l_pb, t_pb = _safe_float(r['local_pb']), _safe_float(r['tv_pb'])
            l_roe, t_roe = _safe_float(r['local_roe']), _safe_float(r['tv_roe'])
            reasons: List[str] = []
            if l_pe is not None and t_pe is not None and l_pe > 0 and t_pe > 0:
                pe_ratio = max(l_pe / t_pe, t_pe / l_pe)
                if pe_ratio > 5.0:
                    reasons.append(f'P/E {pe_ratio:.1f}x diverge')
            if l_pb is not None and t_pb is not None and l_pb > 0 and t_pb > 0:
                pb_ratio = max(l_pb / t_pb, t_pb / l_pb)
                if pb_ratio > 5.0 or (l_pb > 100.0 and t_pb < 20.0):
                    reasons.append(f'P/B {pb_ratio:.1f}x diverge')
            if reasons:
                by_issue_type['tv_extreme_outlier'] += 1
                tv_outliers.append(
                    {
                        'symbol': sym,
                        'is_sp_sl20': bool(comp.get('is_sp_sl20', False)),
                        'sector': r['sector'] or comp.get('sector') or 'Unknown',
                        'local_pe': _safe_round(l_pe),
                        'tv_pe': _safe_round(t_pe),
                        'local_pb': _safe_round(l_pb),
                        'tv_pb': _safe_round(t_pb),
                        'local_roe': _safe_round(l_roe),
                        'tv_roe': _safe_round(t_roe),
                        'reason': '; '.join(reasons),
                    }
                )

    # Sort flagged rows: CRITICAL first, then S&P SL20, then most recent FY
    sev_order = {'CRITICAL': 0, 'HIGH': 1}
    flagged_rows.sort(
        key=lambda x: (
            sev_order.get(x['severity'], 9),
            0 if x['is_sp_sl20'] else 1,
            -int(x['fiscal_year'] or 0),
            x['symbol'],
            x['period'],
        )
    )
    tv_outliers.sort(key=lambda x: (0 if x['is_sp_sl20'] else 1, x['symbol']))

    clean_reports = total_reports - len(flagged_report_ids)
    clean_accuracy_pct = round((clean_reports / total_reports) * 100.0, 2) if total_reports else 100.0
    critical_count = sum(1 for r in flagged_rows if r['severity'] == 'CRITICAL') + len(tv_outliers)
    high_count = sum(1 for r in flagged_rows if r['severity'] == 'HIGH')

    by_fiscal_year = []
    for fy in sorted((y for y in fy_totals if y > 0), reverse=True):
        tot = fy_totals[fy]
        cln = fy_clean[fy]
        by_fiscal_year.append(
            {
                'fiscal_year': fy,
                'total': tot,
                'clean': cln,
                'accuracy_pct': round((cln / tot) * 100.0, 1) if tot else 100.0,
                'critical': fy_critical[fy],
                'high': fy_high[fy],
            }
        )

    return {
        'generated_at': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'summary': {
            'total_reports': total_reports,
            'clean_reports': clean_reports,
            'clean_accuracy_pct': clean_accuracy_pct,
            'critical_count': critical_count,
            'high_count': high_count,
            'auto_verified_count': auto_verified_count,
            'needs_review_count': needs_review_count,
            'by_issue_type': dict(by_issue_type.most_common()),
            'by_fiscal_year': by_fiscal_year,
            'tv_cross_check': tv_cross_check,
        },
        'flagged_rows': flagged_rows,
        'tv_outliers': tv_outliers,
    }
