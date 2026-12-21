import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional
from pydantic import BaseModel
from ..models import PriceBar, ReportRecord
from .math_utils import js_round

FINANCIAL_SECTOR_RE = re.compile(r'bank|diversified financial|finance|insurance', re.IGNORECASE)


class ReportValidationResult(BaseModel):
    usable: bool
    reasons: List[str]


class SelectedReportBundle(BaseModel):
    level_used: Optional[str] = None
    latest_annual_or_ttm: Optional[ReportRecord] = None
    prior_annual: Optional[ReportRecord] = None
    annual_history: List[ReportRecord]
    quarterly_history: List[ReportRecord]
    is_ttm: bool
    has_unconfirmed_units: bool
    has_unusable_reports: bool
    validation_notes: List[str]


class StaleStatus(BaseModel):
    stale_price: bool
    stale_report: bool
    price_age_days: Optional[int] = None
    report_age_months: Optional[int] = None


def is_financial_sector(sector: str) -> bool:
    return bool(FINANCIAL_SECTOR_RE.search(sector or ''))


def derive_report_liabilities(r: ReportRecord) -> Optional[float]:
    if r.total_liabilities is not None:
        return r.total_liabilities
    if r.current_liabilities is not None or r.non_current_liabilities is not None:
        return (r.current_liabilities or 0.0) + (r.non_current_liabilities or 0.0)
    if r.total_assets is not None and r.total_equity is not None:
        return r.total_assets - r.total_equity
    return None


def derive_report_shares(r: ReportRecord) -> Optional[float]:
    if r.shares_outstanding is not None and r.shares_outstanding > 0:
        return r.shares_outstanding
    if r.net_profit is not None and r.eps is not None and r.eps > 0:
        return r.net_profit / r.eps
    return None


def check_implausible_period(r: ReportRecord, today: Optional[date] = None) -> Optional[str]:
    ref_today = today or datetime.now(timezone.utc).date()
    max_valid_date = ref_today + timedelta(days=14)
    if r.period_end_date:
        try:
            end_dt = date.fromisoformat(str(r.period_end_date)[:10])
            if end_dt > max_valid_date:
                return f'Future period_end_date ({end_dt.isoformat()} > {ref_today.isoformat()})'
        except ValueError:
            pass

    if r.fiscal_year > ref_today.year + 1:
        return f'Implausible future fiscal_year ({r.fiscal_year})'

    fye = r.fiscal_year_end_month
    p_norm = str(r.period or '').strip().lower()
    if fye == 12 and r.fiscal_year > ref_today.year and not (ref_today.month == 12 and ref_today.day >= 18):
        return f'Implausible future fiscal_year ({r.fiscal_year}) for Dec FYE'
    if (
        not r.period_end_date
        and r.fiscal_year == ref_today.year + 1
        and p_norm in ('q3', 'q4', 'annual')
        and ref_today < date(r.fiscal_year - 1, 12, 18)
    ):
        return f'Implausible future period ({r.fiscal_year} {r.period})'
    return None


def validate_report_for_scoring(r: ReportRecord, today: Optional[date] = None) -> ReportValidationResult:
    reasons: List[str] = []

    future_reason = check_implausible_period(r, today=today)
    if future_reason:
        reasons.append(future_reason)

    if r.needs_unit_confirmation == 1 or r.units_source == 'legacy_unverified':
        reasons.append('Unit unconfirmed')

    if r.status != 'valid':
        reasons.append(f'Report status is {r.status}')

    if r.total_assets is not None and r.total_assets <= 0:
        reasons.append('Total assets must be positive')

    if r.revenue is not None and r.revenue < 0:
        reasons.append('Negative revenue')

    liab = derive_report_liabilities(r)
    if (
        r.total_assets is not None
        and r.total_assets > 0
        and r.total_equity is not None
        and liab is not None
    ):
        diff_ratio = abs(r.total_assets - (r.total_equity + liab)) / r.total_assets
        if diff_ratio > 0.05:
            reasons.append(f'Balance sheet mismatch ({diff_ratio * 100:.1f}%)')

    eps_profit_candidates = [
        p for p in (r.profit_attributable_to_parent, r.net_profit) if p is not None and p != 0
    ]
    if (
        r.shares_outstanding is not None
        and r.shares_outstanding > 0
        and eps_profit_candidates
        and r.eps is not None
        and r.eps != 0
    ):
        eps_diff = min(
            abs((p / r.shares_outstanding) - r.eps) / abs(r.eps) for p in eps_profit_candidates
        )
        if eps_diff > 0.25:
            reasons.append(f'EPS inconsistency ({eps_diff * 100:.1f}% diff vs Profit/Shares)')

    return ReportValidationResult(usable=len(reasons) == 0, reasons=reasons)


def _is_ytd_series(latest_four: List[ReportRecord], field: str, check_months: bool = True) -> bool:
    if check_months:
        if any(q.period == 'Q4' and q.months_covered == 12 for q in latest_four):
            return True
        if any(q.cumulative_values_json for q in latest_four):
            return True
    vals_by_fy: Dict[int, Dict[str, float]] = {}
    for q in latest_four:
        v = getattr(q, field)
        if isinstance(v, (int, float)) and math.isfinite(v):
            vals_by_fy.setdefault(q.fiscal_year, {})[q.period] = abs(float(v))
    for fy_vals in vals_by_fy.values():
        q1 = fy_vals.get('Q1')
        q2 = fy_vals.get('Q2')
        q3 = fy_vals.get('Q3')
        q4 = fy_vals.get('Q4')
        if q1 is not None and q1 > 0:
            if check_months:
                if q4 is not None and q4 >= 1.5 * q1:
                    return True
                if q3 is not None and q3 >= 1.5 * q1:
                    return True
            else:
                if q2 is not None and q2 >= 1.70 * q1:
                    return True
                if q3 is not None and q3 >= 2.35 * q1 and (q2 is None or q3 >= q2):
                    return True
                if q4 is not None and q4 >= 3.0 * q1 and (q3 is None or q4 >= q3):
                    return True
    return False


def _is_ytd_cashflow_series(latest_four: List[ReportRecord], field: str) -> bool:
    return _is_ytd_series(latest_four, field, check_months=True)


def _synthesize_ttm_report(
    quarters: List[ReportRecord],
    annual_history: Optional[List[ReportRecord]] = None,
) -> Optional[ReportRecord]:
    by_period: Dict[str, ReportRecord] = {}
    sorted_q = sorted(quarters, key=lambda q: (q.fiscal_year, q.period), reverse=True)

    latest_four: List[ReportRecord] = []
    for q in sorted_q:
        key = f'{q.fiscal_year}-{q.period}'
        if key not in by_period:
            by_period[key] = q
            if len(latest_four) < 4:
                latest_four.append(q)

    if len(latest_four) < 4:
        return None
    if len({q.period for q in latest_four}) < 4:
        return None

    latest = latest_four[0]
    annual_by_fy = {a.fiscal_year: a for a in (annual_history or [])}

    def sum_nullable(field: str) -> Optional[float]:
        total = 0.0
        count = 0
        for q in latest_four:
            val = getattr(q, field)
            if isinstance(val, (int, float)) and math.isfinite(val):
                total += float(val)
                count += 1
        return total if count == 4 else None

    def ttm_flow(field: str, is_cashflow: bool = False) -> Optional[float]:
        latest_val = getattr(latest, field)
        if not isinstance(latest_val, (int, float)) or not math.isfinite(latest_val):
            return sum_nullable(field)
        if not _is_ytd_series(latest_four, field, check_months=is_cashflow):
            return sum_nullable(field)
        if latest.period == 'Q4':
            return float(latest_val)
        prev_fy = latest.fiscal_year - 1
        prior_fy_rep = annual_by_fy.get(prev_fy) or by_period.get(f'{prev_fy}-Q4')
        prior_same_rep = by_period.get(f'{prev_fy}-{latest.period}')
        if prior_fy_rep is not None and prior_same_rep is not None:
            fy_val = getattr(prior_fy_rep, field)
            same_val = getattr(prior_same_rep, field)
            if (
                isinstance(fy_val, (int, float))
                and math.isfinite(fy_val)
                and isinstance(same_val, (int, float))
                and math.isfinite(same_val)
            ):
                return float(latest_val) + float(fy_val) - float(same_val)
        if prior_fy_rep is not None:
            fy_val = getattr(prior_fy_rep, field)
            if isinstance(fy_val, (int, float)) and math.isfinite(fy_val):
                return float(fy_val)
        return None

    ocf_ttm = ttm_flow('operating_cash_flow', is_cashflow=True)
    capex_ttm = ttm_flow('capex', is_cashflow=True)
    fcf_ttm = (
        ocf_ttm - abs(capex_ttm)
        if ocf_ttm is not None and capex_ttm is not None
        else None
    )

    return latest.model_copy(
        update={
            'id': f'ttm-{latest.symbol}-{latest.fiscal_year}-{latest.period}',
            'period': 'TTM',
            'revenue': ttm_flow('revenue'),
            'cost_of_sales': ttm_flow('cost_of_sales'),
            'gross_profit': ttm_flow('gross_profit'),
            'ebit': ttm_flow('ebit'),
            'interest_expense': ttm_flow('interest_expense'),
            'finance_income': ttm_flow('finance_income'),
            'profit_before_tax': ttm_flow('profit_before_tax'),
            'income_tax_expense': ttm_flow('income_tax_expense'),
            'net_profit': ttm_flow('net_profit'),
            'profit_attributable_to_parent': ttm_flow('profit_attributable_to_parent'),
            'eps': ttm_flow('eps'),
            'depreciation_amortization': ttm_flow('depreciation_amortization'),
            'fair_value_gains': ttm_flow('fair_value_gains'),
            'impairment_charges': ttm_flow('impairment_charges'),
            'operating_cash_flow': ocf_ttm,
            'investing_cash_flow': ttm_flow('investing_cash_flow', is_cashflow=True),
            'financing_cash_flow': ttm_flow('financing_cash_flow', is_cashflow=True),
            'capex': capex_ttm,
            'free_cash_flow': fcf_ttm,
            'dividends_paid': ttm_flow('dividends_paid', is_cashflow=True),
            'dividends_per_share': ttm_flow('dividends_per_share'),
        }
    )


def select_scoring_reports(reports: List[ReportRecord]) -> SelectedReportBundle:
    validation_notes: List[str] = []
    has_unconfirmed_units = False
    has_unusable_reports = False
    usable_reports: List[ReportRecord] = []

    for r in reports:
        if r.needs_unit_confirmation == 1 or r.units_source == 'legacy_unverified':
            has_unconfirmed_units = True
        v = validate_report_for_scoring(r)
        if v.usable:
            usable_reports.append(r)
        else:
            has_unusable_reports = True
            for reason in v.reasons:
                if reason not in validation_notes:
                    validation_notes.append(reason)

    has_group = any(r.level == 'Group' for r in usable_reports)
    level_used = 'Group' if has_group else (usable_reports[0].level if usable_reports else None)

    level_reports = [r for r in usable_reports if r.level == level_used] if level_used else []
    annual_history = sorted(
        [r for r in level_reports if r.period == 'Annual'],
        key=lambda r: r.fiscal_year,
        reverse=True,
    )
    quarterly_history = sorted(
        [r for r in level_reports if r.period in ('Q1', 'Q2', 'Q3', 'Q4')],
        key=lambda r: (r.fiscal_year, r.period),
        reverse=True,
    )

    ttm = _synthesize_ttm_report(quarterly_history, annual_history=annual_history)
    latest_annual = annual_history[0] if annual_history else None
    latest_annual_or_ttm = latest_annual
    is_ttm = False

    if ttm is not None and (latest_annual is None or ttm.fiscal_year > latest_annual.fiscal_year):
        latest_annual_or_ttm = ttm
        is_ttm = True

    if latest_annual_or_ttm is None and quarterly_history:
        validation_notes.append(
            'Only partial quarterly data available; need Annual or 4 quarters for TTM'
        )

    prior_annual = (
        annual_history[1]
        if len(annual_history) >= 2 and annual_history[0].fiscal_year == annual_history[1].fiscal_year + 1
        else None
    )

    return SelectedReportBundle(
        level_used=level_used,
        latest_annual_or_ttm=latest_annual_or_ttm,
        prior_annual=prior_annual,
        annual_history=annual_history,
        quarterly_history=quarterly_history,
        is_ttm=is_ttm,
        has_unconfirmed_units=has_unconfirmed_units,
        has_unusable_reports=has_unusable_reports,
        validation_notes=validation_notes,
    )


def _parse_iso_ms(iso_str: str) -> Optional[float]:
    try:
        clean = iso_str.strip()
        if len(clean) == 10 and clean[4] == '-' and clean[7] == '-':
            clean = f'{clean}T00:00:00+00:00'
        elif clean.endswith('Z'):
            clean = clean[:-1] + '+00:00'
        dt = datetime.fromisoformat(clean)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp() * 1000.0
    except ValueError:
        return None


def check_stale_data(
    prices: List[PriceBar],
    latest_report: Optional[ReportRecord],
    now_iso: str,
) -> StaleStatus:
    now_ms = _parse_iso_ms(now_iso) or (datetime.now(timezone.utc).timestamp() * 1000.0)
    stale_price = False
    price_age_days: Optional[int] = None

    if prices:
        sorted_p = sorted(prices, key=lambda p: p.date, reverse=True)
        latest_date_ms = _parse_iso_ms(f'{sorted_p[0].date}T00:00:00Z')
        if latest_date_ms is not None:
            price_age_days = max(0, js_round((now_ms - latest_date_ms) / (86400.0 * 1000.0)))
            if price_age_days > 8:
                stale_price = True

    stale_report = False
    report_age_months: Optional[int] = None
    if latest_report is not None:
        approx_ms = _parse_iso_ms(f'{latest_report.fiscal_year}-12-31T00:00:00Z')
        if approx_ms is not None:
            report_age_months = max(
                0, js_round((now_ms - approx_ms) / (30.4375 * 86400.0 * 1000.0))
            )
            if report_age_months > 15:
                stale_report = True

    return StaleStatus(
        stale_price=stale_price,
        stale_report=stale_report,
        price_age_days=price_age_days,
        report_age_months=report_age_months,
    )


def is_valid_valuation_ratio(ratio_type: str, value: float) -> bool:
    if not math.isfinite(value):
        return False
    if ratio_type == 'pe':
        return 0 < value <= 200
    if ratio_type == 'pb':
        return 0 < value <= 30
    return abs(value) <= 1.5
