import json
import math
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from ..db.companies import get_company_by_symbol, list_companies, sync_companies_bulk
from ..db.prices import get_latest_price
from ..db.reports import (
    count_reports_needing_unit_confirmation,
    get_report_by_id,
    list_reports_by_symbol,
    update_report_unit_conversion,
    upsert_report,
)
from ..db.unit_audit import insert_unit_audit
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
from ..services.validators import validate_report_for_scoring

router = APIRouter(prefix='/api')


def _map_report_to_legacy_shape(r: ReportRecord) -> Dict[str, Any]:
    validation = validate_report_for_scoring(r)
    return {
        '_id': r.id,
        'company_symbol': r.symbol,
        'fiscal_year': r.fiscal_year,
        'period_type': r.period,
        'reporting_level': r.level,
        'total_revenue': r.revenue,
        'cost_of_sales': (r.revenue - r.gross_profit) if r.revenue is not None and r.gross_profit is not None else None,
        'gross_profit': r.gross_profit,
        'results_from_operating_activities': r.results_from_operating_activities if r.results_from_operating_activities is not None else r.ebit,
        'profit_before_tax': r.profit_before_tax,
        'net_profit': r.net_profit,
        'profit_attributable_to_parent': r.profit_attributable_to_parent,
        'eps_basic': r.eps,
        'eps_diluted': r.eps_diluted,
        'dps': r.dividends_per_share,
        'dividends_per_share': r.dividends_per_share,
        'shares_outstanding': r.shares_outstanding,
        'total_assets': r.total_assets,
        'total_current_assets': r.current_assets,
        'total_equity': r.total_equity,
        'retained_earnings': r.retained_earnings,
        'total_current_liabilities': r.current_liabilities,
        'total_non_current_liabilities': r.non_current_liabilities,
        'long_term_debt': r.long_term_debt,
        'interest_expense': r.interest_expense,
        'ebit': r.ebit,
        'total_liabilities': r.total_liabilities,
        'operating_cash_flow': r.operating_cash_flow,
        'investing_cash_flow': r.investing_cash_flow,
        'financing_cash_flow': r.financing_cash_flow,
        'capex': r.capex,
        'free_cash_flow': r.free_cash_flow,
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
    return [_map_report_to_legacy_shape(r) for r in rows]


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
