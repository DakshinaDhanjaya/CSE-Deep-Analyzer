import json
import math
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from ..db.announcements import list_announcements_by_symbol
from ..db.companies import get_company_by_symbol, list_companies, sync_companies_bulk
from ..db.connection import get_db
from ..db.prices import get_latest_price
from ..db.reports import (
    count_reports_needing_unit_confirmation,
    get_report_by_id,
    list_reports_by_symbol,
    update_report_unit_conversion,
    upsert_report,
)
from ..db.unit_audit import insert_unit_audit
from ..extraction.tier3_ai import extract_with_tier3_ai
from ..models import (
    CompanyRecord,
    ConfirmUnitsRequest,
    ReportRecord,
    SyncCompaniesRequest,
    UnitMultiplier,
    UnitsSource,
)
from ..services.benchmarks import recompute_sector_benchmarks
from ..services.recompute import recompute_all_scores, recompute_score_for_symbol
from ..services.symbols import canonicalize_symbol
from ..services.validators import check_implausible_period, derive_report_liabilities, validate_report_for_scoring
from ..services.units import (
    MONETARY_FIELDS,
    detect_unit_multiplier,
    scale_monetary_fields,
    snapshot_monetary_values,
    unit_label_to_multiplier,
)

router = APIRouter(prefix='/api')


def _derive_verification_flags(units_source: Optional[str], checks_raw: Optional[str]) -> Dict[str, Any]:
    txt = checks_raw or ''
    if (units_source or '').strip().lower() == 'manual':
        method = 'manual'
    elif 'tier3_extraction_method' in txt or 'ai_math_verified' in txt:
        method = 'ai_verified'
    elif 'tier2_extraction_method' in txt or 'extraction_method=pdfplumber' in txt:
        method = 'pdfplumber'
    else:
        method = 'rule'
    return {
        'verification_method': method,
        'has_derived_component': 'derived_component' in txt,
        'has_ytd_adjustment': 'ytd_minus_prior_quarters' in txt,
    }


EDITABLE_REPORT_FIELDS = (
    # Income Statement
    'revenue',
    'cost_of_sales',
    'gross_profit',
    'results_from_operating_activities',
    'ebit',
    'finance_income',
    'interest_expense',
    'profit_before_tax',
    'income_tax_expense',
    'net_profit',
    'profit_attributable_to_parent',
    'depreciation_amortization',
    'fair_value_gains',
    'impairment_charges',
    # Balance Sheet
    'total_assets',
    'current_assets',
    'inventories',
    'trade_receivables',
    'cash_at_end',
    'total_equity',
    'equity_attributable_to_parent',
    'non_controlling_interest',
    'stated_capital',
    'retained_earnings',
    'total_liabilities',
    'current_liabilities',
    'non_current_liabilities',
    'short_term_debt',
    'long_term_debt',
    'lease_liabilities',
    'total_debt',
    # Cash Flow
    'operating_cash_flow',
    'investing_cash_flow',
    'financing_cash_flow',
    'capex',
    'free_cash_flow',
    'dividends_paid',
    # Per-share & Share Count
    'eps',
    'eps_diluted',
    'dividends_per_share',
    'shares_outstanding',
    # Bank / Financial Metrics
    'net_interest_income',
    'npl_ratio',
    'capital_adequacy_ratio',
)


def _map_report_to_legacy_shape(r: ReportRecord) -> Dict[str, Any]:
    validation = validate_report_for_scoring(r)
    vflags = _derive_verification_flags(r.units_source, r.extraction_checks_json)
    has_pdf = bool(r.pdf_path and os.path.isfile(r.pdf_path))
    return {
        '_id': r.id,
        'company_symbol': r.symbol,
        'fiscal_year': r.fiscal_year,
        'period_type': r.period,
        'reporting_level': r.level,
        'total_revenue': r.revenue,
        'cost_of_sales': r.cost_of_sales if r.cost_of_sales is not None else (
            (r.revenue - r.gross_profit) if r.revenue is not None and r.gross_profit is not None else None
        ),
        'gross_profit': r.gross_profit,
        'results_from_operating_activities': r.results_from_operating_activities if r.results_from_operating_activities is not None else r.ebit,
        'finance_income': r.finance_income,
        'income_tax_expense': r.income_tax_expense,
        'profit_before_tax': r.profit_before_tax,
        'net_profit': r.net_profit,
        'profit_attributable_to_parent': r.profit_attributable_to_parent,
        'depreciation_amortization': r.depreciation_amortization,
        'fair_value_gains': r.fair_value_gains,
        'impairment_charges': r.impairment_charges,
        'eps_basic': r.eps,
        'eps_diluted': r.eps_diluted,
        'dps': r.dividends_per_share,
        'dividends_per_share': r.dividends_per_share,
        'shares_outstanding': r.shares_outstanding,
        'total_assets': r.total_assets,
        'total_current_assets': r.current_assets,
        'inventories': r.inventories,
        'trade_receivables': r.trade_receivables,
        'total_equity': r.total_equity,
        'equity_attributable_to_parent': r.equity_attributable_to_parent,
        'non_controlling_interest': r.non_controlling_interest,
        'stated_capital': r.stated_capital,
        'retained_earnings': r.retained_earnings,
        'total_current_liabilities': r.current_liabilities,
        'total_non_current_liabilities': r.non_current_liabilities,
        'short_term_debt': r.short_term_debt,
        'long_term_debt': r.long_term_debt,
        'lease_liabilities': r.lease_liabilities,
        'total_debt': r.total_debt,
        'interest_expense': r.interest_expense,
        'ebit': r.ebit,
        'total_liabilities': r.total_liabilities,
        'operating_cash_flow': r.operating_cash_flow,
        'investing_cash_flow': r.investing_cash_flow,
        'financing_cash_flow': r.financing_cash_flow,
        'capex': r.capex,
        'free_cash_flow': r.free_cash_flow,
        'dividends_paid': r.dividends_paid,
        'cash_at_end': r.cash_at_end,
        'net_interest_income': r.net_interest_income,
        'npl_ratio': r.npl_ratio,
        'capital_adequacy_ratio': r.capital_adequacy_ratio,
        'needs_review': r.status != 'valid',
        'status': r.status,
        'extraction_status': r.extraction_status,
        'verified_at': r.verified_at,
        'created_at': r.created_at,
        'units_multiplier': r.units_multiplier,
        'units_source': r.units_source,
        'unit_check_json': r.unit_check_json,
        'needs_unit_confirmation': r.needs_unit_confirmation == 1,
        'period_end_date': r.period_end_date,
        'months_covered': r.months_covered,
        'fiscal_year_end_month': r.fiscal_year_end_month,
        'is_future_period': check_implausible_period(r) is not None,
        'validation_issues': validation.reasons,
        'has_pdf': has_pdf,
        'source_filename': os.path.basename(r.pdf_path) if r.pdf_path else None,
        'original_values_json': r.original_values_json,
        'cumulative_values_json': r.cumulative_values_json,
        'extraction_checks_json': r.extraction_checks_json,
        'verification_method': vflags['verification_method'],
        'has_derived_component': vflags['has_derived_component'],
        'has_ytd_adjustment': vflags['has_ytd_adjustment'],
        'profile_used': r.profile_used,
    }


def _parse_unit_multiplier(raw: Any) -> UnitMultiplier:
    if isinstance(raw, (int, float)) and raw in (1, 1000, 1000000):
        return int(raw)
    if isinstance(raw, str):
        try:
            as_num = int(float(raw))
            if as_num in (1, 1000, 1000000):
                return as_num
        except ValueError:
            pass
        return unit_label_to_multiplier(raw)
    return 1


def _num_or_none(val: Any) -> Optional[float]:
    if val is None or val == '':
        return None
    try:
        n = float(val)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


@router.get('/companies')
async def get_companies():
    return [c.model_dump() for c in list_companies()]


@router.post('/companies/sync')
async def sync_companies(body: SyncCompaniesRequest):
    count = sync_companies_bulk(
        [
            CompanyRecord(
                symbol=c.symbol,
                name=c.name or c.symbol,
                sector=c.sector or 'Unknown',
                isin=c.isin,
            )
            for c in body.companies
        ],
        preserve_spsl_default=True,
    )
    return {'success': True, 'count': count}


@router.get('/financials/unit-status')
async def financials_unit_status():
    return {'needs_confirmation_count': count_reports_needing_unit_confirmation()}


@router.post('/financials/check-units')
async def financials_check_units(body: Dict[str, Any]):
    symbol = canonicalize_symbol(str(body.get('company_symbol') or body.get('symbol') or ''))
    company = get_company_by_symbol(symbol)
    latest_price = get_latest_price(symbol)
    check = detect_unit_multiplier(
        net_profit=_num_or_none(body.get('net_profit')),
        total_equity=_num_or_none(body.get('total_equity')),
        total_assets=_num_or_none(body.get('total_assets')),
        eps=_num_or_none(body.get('eps_basic') if body.get('eps_basic') is not None else body.get('eps')),
        shares_outstanding=_num_or_none(body.get('shares_outstanding')),
        quantity_issued=company.quantity_issued if company else None,
        market_cap=company.market_cap if company else None,
        last_price=latest_price.close if latest_price else None,
        period=str(body.get('period_type') or body.get('period') or 'Annual'),
    )
    return check.model_dump()


@router.post('/financials/{report_id}/confirm-units')
async def confirm_units(report_id: str, body: ConfirmUnitsRequest):
    existing = get_report_by_id(report_id)
    if existing is None:
        return JSONResponse(status_code=404, content={'error': 'Report not found'})

    if existing.original_values_json:
        raw_snapshot = json.loads(existing.original_values_json)
    else:
        old_mult = existing.units_multiplier if existing.units_multiplier and existing.units_multiplier > 0 else 1
        raw_snapshot = {}
        existing_dict = existing.model_dump()
        for field in MONETARY_FIELDS:
            val = existing_dict.get(field)
            raw_snapshot[field] = val / old_mult if isinstance(val, (int, float)) and math.isfinite(val) else None

    scaled = scale_monetary_fields(raw_snapshot, body.units_multiplier)
    updated = update_report_unit_conversion(
        report_id,
        {
            **scaled,
            'units_multiplier': body.units_multiplier,
            'units_source': 'manual',
            'unit_check_json': existing.unit_check_json,
            'original_values_json': json.dumps(raw_snapshot),
            'needs_unit_confirmation': 0,
        },
    )
    insert_unit_audit(
        report_id=report_id,
        old_multiplier=existing.units_multiplier or 1,
        new_multiplier=body.units_multiplier,
        source='manual',
        reason=f'User confirmed unit multiplier x{body.units_multiplier}',
    )
    recompute_sector_benchmarks()
    recompute_all_scores()
    return {
        'success': True,
        'data': _map_report_to_legacy_shape(updated) if updated else None,
    }


@router.get('/financials/{symbol}')
async def get_financials_by_symbol(
    symbol: str,
    needsUnitConfirmation: Optional[str] = Query(default=None),
):
    canon = canonicalize_symbol(symbol)
    rows = list_reports_by_symbol(canon)
    if needsUnitConfirmation == 'true':
        rows = [
            r
            for r in rows
            if r.needs_unit_confirmation == 1 or r.units_source == 'legacy_unverified'
        ]
    mapped = [_map_report_to_legacy_shape(r) for r in rows]
    if mapped:
        db = get_db()
        existing_cols = {
            row['name'] for row in db.execute('PRAGMA table_info(reports)').fetchall()
        }
        extra_cols = [c for c in ('llm_assisted', 'sync_status', 'last_synced_at', 'updated_at') if c in existing_cols]
        if extra_cols:
            sel = ', '.join(['id', *extra_cols])
            meta_rows = db.execute(f'SELECT {sel} FROM reports WHERE symbol = ?', (canon,)).fetchall()
            meta_map = {mr['id']: dict(mr) for mr in meta_rows}
            for item in mapped:
                m = meta_map.get(item.get('_id'))
                if m:
                    for c in extra_cols:
                        item[c] = bool(m[c]) if c == 'llm_assisted' and m[c] is not None else m[c]
    return mapped


@router.post('/financials')
async def save_financials(body: Dict[str, Any]):
    symbol = canonicalize_symbol(str(body.get('company_symbol') or body.get('symbol') or ''))
    raw_fy = body.get('fiscal_year')
    try:
        fiscal_year = int(raw_fy)
    except (TypeError, ValueError):
        fiscal_year = 0
    period = str(body.get('period_type') or body.get('period') or '').strip()
    level = str(body.get('reporting_level') or body.get('level') or '').strip()

    if not symbol or fiscal_year <= 0 or not period or not level:
        return JSONResponse(
            status_code=400,
            content={'error': 'Missing required fields: company_symbol, fiscal_year, period_type, reporting_level'},
        )

    status = 'needs_review' if body.get('needs_review') is True else 'valid'
    if body.get('_verify_only') is True and body.get('_id'):
        existing = get_report_by_id(str(body['_id']))
        if existing:
            next_ext_status = 'auto_verified' if status == 'valid' else existing.extraction_status
            data, updated = upsert_report({
                **existing.model_dump(),
                'status': status,
                'extraction_status': next_ext_status,
            })
            recompute_sector_benchmarks()
            recompute_score_for_symbol(symbol)
            recompute_all_scores()
            return {'success': True, 'data': _map_report_to_legacy_shape(data), 'updated': updated}

    revenue = _num_or_none(body.get('total_revenue') if body.get('total_revenue') is not None else body.get('revenue'))
    cost_of_sales = _num_or_none(body.get('cost_of_sales'))
    gross_profit = _num_or_none(body.get('gross_profit'))
    if gross_profit is None and revenue is not None and cost_of_sales is not None:
        gross_profit = revenue - cost_of_sales

    units_multiplier = _parse_unit_multiplier(
        body.get('units_multiplier') if body.get('units_multiplier') is not None else body.get('units')
    )
    raw_source = body.get('units_source')
    units_source: UnitsSource = raw_source if raw_source in ('extracted', 'manual') else 'manual'

    raw_monetary: Dict[str, Optional[float]] = {
        'revenue': revenue,
        'net_profit': _num_or_none(body.get('net_profit')),
        'total_assets': _num_or_none(body.get('total_assets')),
        'total_liabilities': _num_or_none(body.get('total_liabilities')),
        'total_equity': _num_or_none(body.get('total_equity')),
        'operating_cash_flow': _num_or_none(body.get('operating_cash_flow')),
        'cash_at_end': _num_or_none(body.get('cash_at_end')),
        'current_assets': _num_or_none(body.get('total_current_assets') if body.get('total_current_assets') is not None else body.get('current_assets')),
        'current_liabilities': _num_or_none(body.get('total_current_liabilities') if body.get('total_current_liabilities') is not None else body.get('current_liabilities')),
        'non_current_liabilities': _num_or_none(body.get('total_non_current_liabilities') if body.get('total_non_current_liabilities') is not None else body.get('non_current_liabilities')),
        'long_term_debt': _num_or_none(body.get('long_term_debt') if body.get('long_term_debt') is not None else body.get('total_non_current_liabilities')),
        'interest_expense': _num_or_none(body.get('interest_expense')),
        'ebit': _num_or_none(body.get('ebit') if body.get('ebit') is not None else body.get('results_from_operating_activities')),
        'retained_earnings': _num_or_none(body.get('retained_earnings')),
        'gross_profit': gross_profit,
        'profit_attributable_to_parent': _num_or_none(body.get('profit_attributable_to_parent')),
        'results_from_operating_activities': _num_or_none(body.get('results_from_operating_activities')),
        'profit_before_tax': _num_or_none(body.get('profit_before_tax')),
        'investing_cash_flow': _num_or_none(body.get('investing_cash_flow')),
        'financing_cash_flow': _num_or_none(body.get('financing_cash_flow')),
        'capex': _num_or_none(body.get('capex')),
        'free_cash_flow': _num_or_none(body.get('free_cash_flow')),
        'net_interest_income': _num_or_none(body.get('net_interest_income')),
    }

    original_snapshot = snapshot_monetary_values(raw_monetary)
    scaled = scale_monetary_fields(raw_monetary, units_multiplier)

    company = get_company_by_symbol(symbol)
    latest_price = get_latest_price(symbol)
    eps = _num_or_none(body.get('eps_basic') if body.get('eps_basic') is not None else body.get('eps'))
    shares_out = _num_or_none(body.get('shares_outstanding'))
    unit_check = detect_unit_multiplier(
        net_profit=raw_monetary['net_profit'],
        total_equity=raw_monetary['total_equity'],
        total_assets=raw_monetary['total_assets'],
        eps=eps,
        shares_outstanding=shares_out,
        quantity_issued=company.quantity_issued if company else None,
        market_cap=company.market_cap if company else None,
        last_price=latest_price.close if latest_price else None,
        period=period,
    )

    existing_for_merge = None
    if body.get('_id'):
        existing_for_merge = get_report_by_id(str(body['_id']))
    if existing_for_merge is None:
        for r in list_reports_by_symbol(symbol):
            if r.fiscal_year == fiscal_year and r.period == period and r.level == level:
                existing_for_merge = r
                break

    existing_dict = existing_for_merge.model_dump() if existing_for_merge is not None else {}
    preserved_extended = {
        k: existing_dict.get(k)
        for k in (
            'dividends_per_share', 'shares_outstanding', 'eps_diluted',
            'npl_ratio', 'capital_adequacy_ratio', 'cost_of_sales',
            'income_tax_expense', 'finance_income', 'equity_attributable_to_parent',
            'non_controlling_interest', 'stated_capital', 'short_term_debt',
            'lease_liabilities', 'total_debt', 'depreciation_amortization',
            'fair_value_gains', 'inventories', 'trade_receivables',
            'dividends_paid', 'impairment_charges',
        )
        if existing_for_merge is not None
    }
    optional_body_keys = {
        'dividends_per_share': ('dividends_per_share', 'dps'),
        'shares_outstanding': ('shares_outstanding',),
        'eps_diluted': ('eps_diluted',),
        'npl_ratio': ('npl_ratio',),
        'capital_adequacy_ratio': ('capital_adequacy_ratio',),
        'cost_of_sales': ('cost_of_sales',),
        'income_tax_expense': ('income_tax_expense',),
        'finance_income': ('finance_income',),
        'equity_attributable_to_parent': ('equity_attributable_to_parent',),
        'non_controlling_interest': ('non_controlling_interest',),
        'stated_capital': ('stated_capital',),
        'short_term_debt': ('short_term_debt',),
        'lease_liabilities': ('lease_liabilities',),
        'total_debt': ('total_debt',),
        'depreciation_amortization': ('depreciation_amortization',),
        'fair_value_gains': ('fair_value_gains',),
        'inventories': ('inventories',),
        'trade_receivables': ('trade_receivables',),
        'dividends_paid': ('dividends_paid',),
        'impairment_charges': ('impairment_charges',),
    }
    for col, aliases in optional_body_keys.items():
        for alias in aliases:
            if alias in body:
                preserved_extended[col] = _num_or_none(body.get(alias))
                break

    merged_scaled = dict(scaled)
    if existing_for_merge is not None:
        monetary_aliases = {
            'revenue': ('total_revenue', 'revenue'),
            'net_profit': ('net_profit',),
            'total_assets': ('total_assets',),
            'total_liabilities': ('total_liabilities',),
            'total_equity': ('total_equity',),
            'operating_cash_flow': ('operating_cash_flow',),
            'cash_at_end': ('cash_at_end',),
            'current_assets': ('total_current_assets', 'current_assets'),
            'current_liabilities': ('total_current_liabilities', 'current_liabilities'),
            'non_current_liabilities': ('total_non_current_liabilities', 'non_current_liabilities'),
            'long_term_debt': ('long_term_debt', 'total_non_current_liabilities'),
            'interest_expense': ('interest_expense',),
            'ebit': ('ebit', 'results_from_operating_activities'),
            'retained_earnings': ('retained_earnings',),
            'gross_profit': ('gross_profit', 'cost_of_sales'),
            'profit_attributable_to_parent': ('profit_attributable_to_parent',),
            'results_from_operating_activities': ('results_from_operating_activities',),
            'profit_before_tax': ('profit_before_tax',),
            'investing_cash_flow': ('investing_cash_flow',),
            'financing_cash_flow': ('financing_cash_flow',),
            'capex': ('capex',),
            'free_cash_flow': ('free_cash_flow',),
            'net_interest_income': ('net_interest_income',),
        }
        for col, aliases in monetary_aliases.items():
            if not any(a in body for a in aliases) and existing_dict.get(col) is not None:
                merged_scaled[col] = existing_dict.get(col)

    next_ext_status = 'auto_verified' if status == 'valid' else 'needs_review'

    data, updated = upsert_report(
        {
            'symbol': symbol,
            'fiscal_year': fiscal_year,
            'period': period,
            'level': level,
            **merged_scaled,
            **preserved_extended,
            'eps': eps if ('eps_basic' in body or 'eps' in body) else existing_dict.get('eps'),
            'status': status,
            'extraction_status': next_ext_status,
            'units_multiplier': units_multiplier,
            'units_source': units_source,
            'unit_check_json': json.dumps(unit_check.model_dump()),
            'original_values_json': json.dumps(original_snapshot),
            'needs_unit_confirmation': 0,
        },
        force_overwrite=True,
    )

    recompute_sector_benchmarks()
    recompute_score_for_symbol(symbol)
    recompute_all_scores()
    return {'success': True, 'data': _map_report_to_legacy_shape(data), 'updated': updated}


@router.post('/financials/{report_id}/auto-verify')
async def auto_verify_report(report_id: str):
    existing = get_report_by_id(report_id)
    if existing is None:
        return JSONResponse(status_code=404, content={'error': 'Report not found'})

    reasons: List[str] = []
    if existing.net_profit is None and existing.eps is None:
        reasons.append('Missing core earnings (net_profit and eps)')
    if existing.total_assets is None and existing.total_equity is None:
        reasons.append('Missing balance sheet core (total_assets and total_equity)')

    eff_liab = derive_report_liabilities(existing)
    if existing.total_assets is not None and existing.total_equity is not None and eff_liab is not None:
        diff = abs(existing.total_assets - (existing.total_equity + eff_liab))
        denom = max(1.0, abs(existing.total_assets))
        if (diff / denom) > 0.03:
            reasons.append(f'Balance sheet mismatch ({(diff / denom) * 100:.1f}% diff)')

    val_res = validate_report_for_scoring(existing.model_copy(update={'status': 'valid'}))
    for r in val_res.reasons:
        if r not in reasons:
            reasons.append(r)

    if reasons:
        return {
            'success': False,
            'auto_verified': False,
            'reasons': reasons,
            'message': '; '.join(reasons),
            'data': _map_report_to_legacy_shape(existing),
        }

    updated_rec, _ = upsert_report({
        **existing.model_dump(),
        'status': 'valid',
        'extraction_status': 'auto_verified',
    })
    recompute_sector_benchmarks()
    recompute_score_for_symbol(existing.symbol)
    return {
        'success': True,
        'auto_verified': True,
        'reasons': [],
        'message': 'Auto-verified and score updated',
        'data': _map_report_to_legacy_shape(updated_rec),
    }


NON_SCALED_FIELDS = {
    'eps',
    'eps_diluted',
    'dividends_per_share',
    'shares_outstanding',
    'npl_ratio',
    'capital_adequacy_ratio',
}


def _safe_json_loads(raw: Any, default: Any):
    if raw is None or raw == '':
        return default
    if isinstance(raw, (list, dict)):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return default


@router.get('/reports/{report_id}')
def get_report_detail(report_id: str):
    existing = get_report_by_id(report_id)
    if existing is None:
        return JSONResponse(status_code=404, content={'error': 'Report not found'})
    return _map_report_to_legacy_shape(existing)


@router.patch('/reports/{report_id}')
def patch_report(report_id: str, body: Dict[str, Any]):
    existing = get_report_by_id(report_id)
    if existing is None:
        return JSONResponse(status_code=404, content={'error': 'Report not found'})

    existing_dict = existing.model_dump()
    raw_fields = body.get('fields') if isinstance(body.get('fields'), dict) else body
    recompute = bool(body.get('recompute', True))

    field_aliases = {
        'revenue': ('revenue', 'total_revenue'),
        'eps': ('eps', 'eps_basic'),
        'dividends_per_share': ('dividends_per_share', 'dps'),
        'current_assets': ('current_assets', 'total_current_assets'),
        'current_liabilities': ('current_liabilities', 'total_current_liabilities'),
        'non_current_liabilities': ('non_current_liabilities', 'total_non_current_liabilities'),
    }

    updated_fields: Dict[str, Any] = {}
    changed_keys: List[str] = []

    for col in EDITABLE_REPORT_FIELDS:
        aliases = field_aliases.get(col, (col,))
        for alias in aliases:
            if alias in raw_fields:
                new_val = _num_or_none(raw_fields.get(alias))
                old_val = existing_dict.get(col)
                updated_fields[col] = new_val
                if new_val != old_val:
                    changed_keys.append(col)
                break

    if not updated_fields:
        return JSONResponse(
            status_code=400,
            content={'error': 'No editable report fields provided'},
        )

    # Preserve original values snapshot before first manual overwrite
    orig_snapshot = existing.original_values_json
    if not orig_snapshot:
        orig_snapshot = json.dumps(
            {k: existing_dict.get(k) for k in EDITABLE_REPORT_FIELDS},
            default=str,
        )

    now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    merged_payload = {
        **existing_dict,
        **updated_fields,
        'status': 'valid',
        'extraction_status': 'auto_verified',
        'units_source': 'manual',
        'verified_at': now_iso,
        'needs_unit_confirmation': 0,
        'original_values_json': orig_snapshot,
    }

    # Re-derive total_liabilities only if caller didn't explicitly supply it
    if 'total_liabilities' not in updated_fields and (
        'current_liabilities' in updated_fields or 'non_current_liabilities' in updated_fields
    ):
        cl = merged_payload.get('current_liabilities')
        ncl = merged_payload.get('non_current_liabilities')
        if cl is not None or ncl is not None:
            merged_payload['total_liabilities'] = (cl or 0.0) + (ncl or 0.0)

    saved, _ = upsert_report(merged_payload, force_overwrite=True)

    recomputed = False
    if recompute:
        try:
            recompute_sector_benchmarks()
            recompute_score_for_symbol(saved.symbol)
            recomputed = True
        except Exception:
            recomputed = False

    return {
        'success': True,
        'changed_fields': changed_keys,
        'recomputed': recomputed,
        'data': _map_report_to_legacy_shape(saved),
    }


@router.post('/reports/{report_id}/ai-fill-missing')
def ai_fill_missing_report_fields(report_id: str):
    existing = get_report_by_id(report_id)
    if existing is None:
        return JSONResponse(status_code=404, content={'error': 'Report not found'})

    if not existing.pdf_path or not os.path.isfile(existing.pdf_path):
        return JSONResponse(
            status_code=400,
            content={
                'ok': False,
                'error': 'Source PDF file is not available on local disk for this report. Enter missing values manually or re-download the filing.',
                'proposals': [],
            },
        )

    existing_dict = existing.model_dump()
    missing_fields = [f for f in EDITABLE_REPORT_FIELDS if existing_dict.get(f) is None]
    if not missing_fields:
        return {
            'ok': True,
            'proposals': [],
            'message': 'All tracked fields are already populated for this report.',
        }

    try:
        payload, meta = extract_with_tier3_ai(
            pdf_path=existing.pdf_path,
            symbol=existing.symbol,
            fiscal_year=existing.fiscal_year,
            period=existing.period,
            group_only_override=(existing.level == 'Group'),
            report_id=existing.id,
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                'ok': False,
                'error': f'AI extraction failed: {str(exc)[:220]}',
                'proposals': [],
            },
        )

    if payload is None:
        raw_err = str((meta or {}).get('error') or 'AI extraction returned no data')
        if raw_err == 'no_eligible_api_keys':
            friendly = 'No active AI API keys available in the Key Pool. Add or enable a key in Data Coverage → AI Recovery & Keys.'
        elif raw_err == 'multimodal_disabled_for_scanned_pdf':
            friendly = 'This filing appears to be scanned/image-only and multimodal AI scanning is disabled in settings.'
        else:
            friendly = f'AI extraction could not fill missing fields: {raw_err}'
        return JSONResponse(
            status_code=422,
            content={
                'ok': False,
                'error': friendly,
                'proposals': [],
                'meta': {
                    'provider': (meta or {}).get('provider'),
                    'model': (meta or {}).get('model'),
                    'error': raw_err,
                },
            },
        )

    mult = int(payload.unit_multiplier or 1)
    ai_fields = payload.fields or {}
    proposals: List[Dict[str, Any]] = []

    for field in missing_fields:
        item = ai_fields.get(field)
        if item is None or item.value is None:
            continue
        raw_val = _num_or_none(item.value)
        if raw_val is None:
            continue
        scaled_val = raw_val if field in NON_SCALED_FIELDS else raw_val * mult
        note_parts: List[str] = []
        if item.page is not None:
            note_parts.append(f'p.{item.page}')
        if item.label_verbatim:
            note_parts.append(str(item.label_verbatim)[:60])
        if item.raw_verbatim:
            note_parts.append(f'raw: {item.raw_verbatim}')
        note = ' · '.join(note_parts) if note_parts else 'Extracted from PDF'
        proposals.append({
            'field': field,
            'proposed_value': scaled_val,
            'confidence': 'medium' if (meta or {}).get('provider') else 'low',
            'note': note,
        })

    return {
        'ok': True,
        'proposals': proposals,
        'missing_count': len(missing_fields),
        'proposed_count': len(proposals),
        'meta': {
            'provider': (meta or {}).get('provider'),
            'model': (meta or {}).get('model'),
            'unit_multiplier': mult,
            'reporting_level': payload.reporting_level,
        },
    }


@router.get('/companies/{symbol}/ratios-news')
def get_company_ratios_and_news(symbol: str):
    canon = canonicalize_symbol(symbol)
    db = get_db()

    ratio_row = db.execute(
        'SELECT * FROM computed_ratios WHERE symbol = ?',
        (canon,),
    ).fetchone()
    ratio = dict(ratio_row) if ratio_row else None

    std_sym = (ratio.get('std_symbol') if ratio else None) or canon.split('.')[0]
    merged_row = db.execute(
        'SELECT * FROM merged_fundamentals WHERE std_symbol = ? OR UPPER(cse_symbol) = ? OR UPPER(std_symbol) = ? LIMIT 1',
        (std_sym, canon, canon),
    ).fetchone()
    merged = dict(merged_row) if merged_row else None

    if ratio is None and merged is None:
        exists = db.execute('SELECT 1 FROM companies WHERE symbol = ?', (canon,)).fetchone()
        if not exists:
            return JSONResponse(status_code=404, content={'error': f'Company not found: {canon}'})

    scan_rows = db.execute(
        """
        SELECT id, report_id, ticker AS symbol, scanned_at, provider_model, status, overall_risk_level, summary_short,
               total_one_off_net_lkr, one_off_items_json, red_flags_json, catalysts_json
        FROM report_qualitative_scans
        WHERE ticker = ?
        ORDER BY scanned_at DESC
        LIMIT 5
        """,
        (canon,),
    ).fetchall()
    scans = []
    for sr in scan_rows:
        d = dict(sr)
        d['one_off_items_json'] = _safe_json_loads(d.get('one_off_items_json'), [])
        d['red_flags_json'] = _safe_json_loads(d.get('red_flags_json'), [])
        d['catalysts_json'] = _safe_json_loads(d.get('catalysts_json'), [])
        scans.append(d)

    announcements = [a.model_dump() for a in list_announcements_by_symbol(canon)]

    return {
        'symbol': canon,
        'ratio': ratio,
        'merged': merged,
        'scans': scans,
        'announcements': announcements,
    }
