import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from ..models import ReportRecord
from ..services.symbols import canonicalize_symbol
from .connection import get_db, transaction

SELECT_COLS = (
    'id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets, '
    'total_liabilities, total_equity, eps, operating_cash_flow, cash_at_end, current_assets, '
    'current_liabilities, long_term_debt, interest_expense, ebit, retained_earnings, '
    'dividends_per_share, shares_outstanding, gross_profit, eps_diluted, '
    'profit_attributable_to_parent, results_from_operating_activities, profit_before_tax, '
    'investing_cash_flow, financing_cash_flow, capex, free_cash_flow, non_current_liabilities, '
    'net_interest_income, npl_ratio, capital_adequacy_ratio, '
    'cost_of_sales, income_tax_expense, finance_income, equity_attributable_to_parent, '
    'non_controlling_interest, stated_capital, short_term_debt, lease_liabilities, total_debt, '
    'depreciation_amortization, fair_value_gains, inventories, trade_receivables, dividends_paid, '
    'impairment_charges, '
    'status, verified_at, created_at, units_multiplier, units_source, unit_check_json, '
    'original_values_json, needs_unit_confirmation, extraction_status, extraction_checks_json, '
    'profile_used, pdf_path, period_end_date, months_covered, fiscal_year_end_month, cumulative_values_json'
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _num_or_none(val: Any) -> Optional[float]:
    if val is None or val == '':
        return None
    try:
        n = float(val)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _row_to_report(row) -> ReportRecord:
    return ReportRecord(**dict(row))


def _normalize_params(
    data: Dict[str, Any],
    report_id: str,
    status: str,
    verified_at: Optional[str],
    created_at: str,
) -> Dict[str, Any]:
    curr_liab = _num_or_none(data.get('current_liabilities'))
    non_curr_liab = _num_or_none(data.get('non_current_liabilities'))
    explicit_liab = _num_or_none(data.get('total_liabilities'))
    if explicit_liab is not None:
        computed_liab: Optional[float] = explicit_liab
    elif curr_liab is not None or non_curr_liab is not None:
        computed_liab = (curr_liab or 0.0) + (non_curr_liab or 0.0)
    else:
        computed_liab = None

    return {
        'id': report_id,
        'symbol': canonicalize_symbol(str(data['symbol'])),
        'fiscal_year': int(data['fiscal_year']),
        'period': str(data['period']),
        'level': str(data['level']),
        'revenue': _num_or_none(data.get('revenue')),
        'net_profit': _num_or_none(data.get('net_profit')),
        'total_assets': _num_or_none(data.get('total_assets')),
        'total_liabilities': computed_liab,
        'total_equity': _num_or_none(data.get('total_equity')),
        'eps': _num_or_none(data.get('eps')),
        'operating_cash_flow': _num_or_none(data.get('operating_cash_flow')),
        'cash_at_end': _num_or_none(data.get('cash_at_end')),
        'current_assets': _num_or_none(data.get('current_assets')),
        'current_liabilities': curr_liab,
        'long_term_debt': _num_or_none(data.get('long_term_debt')),
        'interest_expense': _num_or_none(data.get('interest_expense')),
        'ebit': _num_or_none(data.get('ebit')),
        'retained_earnings': _num_or_none(data.get('retained_earnings')),
        'dividends_per_share': _num_or_none(data.get('dividends_per_share')),
        'shares_outstanding': _num_or_none(data.get('shares_outstanding')),
        'gross_profit': _num_or_none(data.get('gross_profit')),
        'eps_diluted': _num_or_none(data.get('eps_diluted')),
        'profit_attributable_to_parent': _num_or_none(data.get('profit_attributable_to_parent')),
        'results_from_operating_activities': _num_or_none(data.get('results_from_operating_activities')),
        'profit_before_tax': _num_or_none(data.get('profit_before_tax')),
        'investing_cash_flow': _num_or_none(data.get('investing_cash_flow')),
        'financing_cash_flow': _num_or_none(data.get('financing_cash_flow')),
        'capex': _num_or_none(data.get('capex')),
        'free_cash_flow': _num_or_none(data.get('free_cash_flow')),
        'non_current_liabilities': non_curr_liab,
        'net_interest_income': _num_or_none(data.get('net_interest_income')),
        'npl_ratio': _num_or_none(data.get('npl_ratio')),
        'capital_adequacy_ratio': _num_or_none(data.get('capital_adequacy_ratio')),
        'cost_of_sales': _num_or_none(data.get('cost_of_sales')),
        'income_tax_expense': _num_or_none(data.get('income_tax_expense')),
        'finance_income': _num_or_none(data.get('finance_income')),
        'equity_attributable_to_parent': _num_or_none(data.get('equity_attributable_to_parent')),
        'non_controlling_interest': _num_or_none(data.get('non_controlling_interest')),
        'stated_capital': _num_or_none(data.get('stated_capital')),
        'short_term_debt': _num_or_none(data.get('short_term_debt')),
        'lease_liabilities': _num_or_none(data.get('lease_liabilities')),
        'total_debt': _num_or_none(data.get('total_debt')),
        'depreciation_amortization': _num_or_none(data.get('depreciation_amortization')),
        'fair_value_gains': _num_or_none(data.get('fair_value_gains')),
        'inventories': _num_or_none(data.get('inventories')),
        'trade_receivables': _num_or_none(data.get('trade_receivables')),
        'dividends_paid': _num_or_none(data.get('dividends_paid')),
        'impairment_charges': _num_or_none(data.get('impairment_charges')),
        'status': status,
        'verified_at': verified_at,
        'created_at': created_at,
        'units_multiplier': int(data.get('units_multiplier') or 1),
        'units_source': data.get('units_source') or 'legacy_unverified',
        'unit_check_json': data.get('unit_check_json'),
        'original_values_json': data.get('original_values_json'),
        'needs_unit_confirmation': int(data.get('needs_unit_confirmation') or 0),
        'extraction_status': data.get('extraction_status'),
        'extraction_checks_json': data.get('extraction_checks_json'),
        'profile_used': data.get('profile_used'),
        'pdf_path': data.get('pdf_path'),
        'period_end_date': data.get('period_end_date'),
        'months_covered': data.get('months_covered'),
        'fiscal_year_end_month': data.get('fiscal_year_end_month'),
        'cumulative_values_json': data.get('cumulative_values_json'),
    }


def list_reports_by_symbol(symbol: str) -> List[ReportRecord]:
    db = get_db()
    canon = canonicalize_symbol(symbol)
    rows = db.execute(
        f"""SELECT {SELECT_COLS}
            FROM reports
            WHERE symbol = ?
            ORDER BY
                fiscal_year DESC,
                CASE period
                    WHEN 'Annual' THEN 5
                    WHEN 'Q4' THEN 4
                    WHEN 'Q3' THEN 3
                    WHEN 'Q2' THEN 2
                    WHEN 'Q1' THEN 1
                    ELSE 0
                END DESC,
                COALESCE(period_end_date, '') DESC,
                CASE level WHEN 'Group' THEN 2 WHEN 'Company' THEN 1 ELSE 0 END DESC""",
        (canon,),
    ).fetchall()
    return [_row_to_report(r) for r in rows]


def list_all_reports() -> List[ReportRecord]:
    db = get_db()
    rows = db.execute(
        f'SELECT {SELECT_COLS} FROM reports ORDER BY symbol ASC, fiscal_year DESC'
    ).fetchall()
    return [_row_to_report(r) for r in rows]


def list_verified_reports() -> List[ReportRecord]:
    db = get_db()
    rows = db.execute(
        f"SELECT {SELECT_COLS} FROM reports WHERE status = 'valid' AND needs_unit_confirmation = 0 ORDER BY symbol ASC, fiscal_year DESC"
    ).fetchall()
    return [_row_to_report(r) for r in rows]


def get_report_by_id(report_id: str) -> Optional[ReportRecord]:
    db = get_db()
    row = db.execute(f'SELECT {SELECT_COLS} FROM reports WHERE id = ?', (report_id,)).fetchone()
    return _row_to_report(row) if row else None


def count_reports_needing_unit_confirmation() -> int:
    db = get_db()
    row = db.execute(
        'SELECT COUNT(*) as cnt FROM reports WHERE needs_unit_confirmation = 1'
    ).fetchone()
    return int(row['cnt'])


def insert_strict_report(data: Dict[str, Any]) -> ReportRecord:
    db = get_db()
    report_id = data.get('id') or str(uuid.uuid4())
    created_at = data.get('created_at') or _now_iso()
    status = data.get('status') or 'valid'
    if 'verified_at' in data and data['verified_at'] is None:
        verified_at = None
    elif status == 'valid':
        verified_at = data.get('verified_at') or created_at
    else:
        verified_at = None

    params = _normalize_params(data, report_id, status, verified_at, created_at)
    with transaction(db):
        db.execute(
            """INSERT INTO reports (
              id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets,
              total_liabilities, total_equity, eps, operating_cash_flow, cash_at_end,
              current_assets, current_liabilities, long_term_debt, interest_expense, ebit,
              retained_earnings, dividends_per_share, shares_outstanding, gross_profit,
              eps_diluted, profit_attributable_to_parent, results_from_operating_activities,
              profit_before_tax, investing_cash_flow, financing_cash_flow, capex,
              free_cash_flow, non_current_liabilities, net_interest_income, npl_ratio,
              capital_adequacy_ratio, cost_of_sales, income_tax_expense, finance_income,
              equity_attributable_to_parent, non_controlling_interest, stated_capital,
              short_term_debt, lease_liabilities, total_debt, depreciation_amortization,
              fair_value_gains, inventories, trade_receivables, dividends_paid,
              impairment_charges, status, verified_at, created_at,
              units_multiplier, units_source, unit_check_json, original_values_json, needs_unit_confirmation,
              extraction_status, extraction_checks_json, profile_used, pdf_path,
              period_end_date, months_covered, fiscal_year_end_month, cumulative_values_json
            ) VALUES (
              :id, :symbol, :fiscal_year, :period, :level, :revenue, :net_profit, :total_assets,
              :total_liabilities, :total_equity, :eps, :operating_cash_flow, :cash_at_end,
              :current_assets, :current_liabilities, :long_term_debt, :interest_expense, :ebit,
              :retained_earnings, :dividends_per_share, :shares_outstanding, :gross_profit,
              :eps_diluted, :profit_attributable_to_parent, :results_from_operating_activities,
              :profit_before_tax, :investing_cash_flow, :financing_cash_flow, :capex,
              :free_cash_flow, :non_current_liabilities, :net_interest_income, :npl_ratio,
              :capital_adequacy_ratio, :cost_of_sales, :income_tax_expense, :finance_income,
              :equity_attributable_to_parent, :non_controlling_interest, :stated_capital,
              :short_term_debt, :lease_liabilities, :total_debt, :depreciation_amortization,
              :fair_value_gains, :inventories, :trade_receivables, :dividends_paid,
              :impairment_charges, :status, :verified_at, :created_at,
              :units_multiplier, :units_source, :unit_check_json, :original_values_json, :needs_unit_confirmation,
              :extraction_status, :extraction_checks_json, :profile_used, :pdf_path,
              :period_end_date, :months_covered, :fiscal_year_end_month, :cumulative_values_json
            )""",
            params,
        )
    row = db.execute(f'SELECT {SELECT_COLS} FROM reports WHERE id = ?', (report_id,)).fetchone()
    return _row_to_report(row)


def report_trust_rank(
    *,
    units_source: Optional[str] = None,
    extraction_status: Optional[str] = None,
    extraction_checks_json: Optional[str] = None,
    status: Optional[str] = None,
) -> int:
    """Higher integer means strictly higher trust:
    4 = manual, 3 = ai_verified, 2 = pdfplumber (auto_verified), 1 = rule (auto_verified), 0 = needs_review.
    """
    if (units_source or '').strip().lower() == 'manual':
        return 4
    ext_st = (extraction_status or '').strip().lower()
    if ext_st == 'auto_verified':
        checks_txt = extraction_checks_json or ''
        if 'tier3_extraction_method' in checks_txt or 'ai_math_verified' in checks_txt:
            return 3
        if 'tier2_extraction_method' in checks_txt or 'extraction_method=pdfplumber' in checks_txt:
            return 2
        return 1
    return 0


def upsert_report(data: Dict[str, Any], *, force_overwrite: bool = False) -> Tuple[ReportRecord, bool]:
    db = get_db()
    canon = canonicalize_symbol(str(data['symbol']))
    existing = db.execute(
        f'SELECT {SELECT_COLS} FROM reports WHERE symbol = ? AND fiscal_year = ? AND period = ? AND level = ?',
        (canon, int(data['fiscal_year']), str(data['period']), str(data['level'])),
    ).fetchone()

    if existing is not None and not force_overwrite:
        existing_rank = report_trust_rank(
            units_source=existing['units_source'],
            extraction_status=existing['extraction_status'],
            extraction_checks_json=existing['extraction_checks_json'],
            status=existing['status'],
        )
        incoming_rank = report_trust_rank(
            units_source=data.get('units_source'),
            extraction_status=data.get('extraction_status'),
            extraction_checks_json=data.get('extraction_checks_json'),
            status=data.get('status'),
        )
        if incoming_rank < existing_rank:
            return _row_to_report(existing), True

    report_id = existing['id'] if existing else (data.get('id') or str(uuid.uuid4()))
    created_at = existing['created_at'] if existing else (data.get('created_at') or _now_iso())
    status = data.get('status') or 'valid'
    if 'verified_at' in data and data['verified_at'] is None:
        verified_at = None
    elif status == 'valid':
        verified_at = data.get('verified_at') or _now_iso()
    else:
        verified_at = None

    from ..extraction.units import apply_historical_unit_scale_guardrail

    guarded_data = dict(data)
    if int(guarded_data.get('units_multiplier') or 1) == 1:
        stored_for_guard = list_reports_by_symbol(canon)
        guarded_data, _, _ = apply_historical_unit_scale_guardrail(
            guarded_data,
            stored_for_guard,
            unit_multiplier=int(guarded_data.get('units_multiplier') or 1),
        )
        status = guarded_data.get('status') or status

    params = _normalize_params({**guarded_data, 'symbol': canon}, report_id, status, verified_at, created_at)
    with transaction(db):
        db.execute(
            """INSERT INTO reports (
              id, symbol, fiscal_year, period, level, revenue, net_profit, total_assets,
              total_liabilities, total_equity, eps, operating_cash_flow, cash_at_end,
              current_assets, current_liabilities, long_term_debt, interest_expense, ebit,
              retained_earnings, dividends_per_share, shares_outstanding, gross_profit,
              eps_diluted, profit_attributable_to_parent, results_from_operating_activities,
              profit_before_tax, investing_cash_flow, financing_cash_flow, capex,
              free_cash_flow, non_current_liabilities, net_interest_income, npl_ratio,
              capital_adequacy_ratio, cost_of_sales, income_tax_expense, finance_income,
              equity_attributable_to_parent, non_controlling_interest, stated_capital,
              short_term_debt, lease_liabilities, total_debt, depreciation_amortization,
              fair_value_gains, inventories, trade_receivables, dividends_paid,
              impairment_charges, status, verified_at, created_at,
              units_multiplier, units_source, unit_check_json, original_values_json, needs_unit_confirmation,
              extraction_status, extraction_checks_json, profile_used, pdf_path,
              period_end_date, months_covered, fiscal_year_end_month, cumulative_values_json
            ) VALUES (
              :id, :symbol, :fiscal_year, :period, :level, :revenue, :net_profit, :total_assets,
              :total_liabilities, :total_equity, :eps, :operating_cash_flow, :cash_at_end,
              :current_assets, :current_liabilities, :long_term_debt, :interest_expense, :ebit,
              :retained_earnings, :dividends_per_share, :shares_outstanding, :gross_profit,
              :eps_diluted, :profit_attributable_to_parent, :results_from_operating_activities,
              :profit_before_tax, :investing_cash_flow, :financing_cash_flow, :capex,
              :free_cash_flow, :non_current_liabilities, :net_interest_income, :npl_ratio,
              :capital_adequacy_ratio, :cost_of_sales, :income_tax_expense, :finance_income,
              :equity_attributable_to_parent, :non_controlling_interest, :stated_capital,
              :short_term_debt, :lease_liabilities, :total_debt, :depreciation_amortization,
              :fair_value_gains, :inventories, :trade_receivables, :dividends_paid,
              :impairment_charges, :status, :verified_at, :created_at,
              :units_multiplier, :units_source, :unit_check_json, :original_values_json, :needs_unit_confirmation,
              :extraction_status, :extraction_checks_json, :profile_used, :pdf_path,
              :period_end_date, :months_covered, :fiscal_year_end_month, :cumulative_values_json
            )
            ON CONFLICT(symbol, fiscal_year, period, level) DO UPDATE SET
              revenue = excluded.revenue,
              net_profit = excluded.net_profit,
              total_assets = excluded.total_assets,
              total_liabilities = excluded.total_liabilities,
              total_equity = excluded.total_equity,
              eps = excluded.eps,
              operating_cash_flow = excluded.operating_cash_flow,
              cash_at_end = excluded.cash_at_end,
              current_assets = excluded.current_assets,
              current_liabilities = excluded.current_liabilities,
              long_term_debt = excluded.long_term_debt,
              interest_expense = excluded.interest_expense,
              ebit = excluded.ebit,
              retained_earnings = excluded.retained_earnings,
              dividends_per_share = excluded.dividends_per_share,
              shares_outstanding = excluded.shares_outstanding,
              gross_profit = excluded.gross_profit,
              eps_diluted = excluded.eps_diluted,
              profit_attributable_to_parent = excluded.profit_attributable_to_parent,
              results_from_operating_activities = excluded.results_from_operating_activities,
              profit_before_tax = excluded.profit_before_tax,
              investing_cash_flow = excluded.investing_cash_flow,
              financing_cash_flow = excluded.financing_cash_flow,
              capex = excluded.capex,
              free_cash_flow = excluded.free_cash_flow,
              non_current_liabilities = excluded.non_current_liabilities,
              net_interest_income = excluded.net_interest_income,
              npl_ratio = excluded.npl_ratio,
              capital_adequacy_ratio = excluded.capital_adequacy_ratio,
              cost_of_sales = excluded.cost_of_sales,
              income_tax_expense = excluded.income_tax_expense,
              finance_income = excluded.finance_income,
              equity_attributable_to_parent = excluded.equity_attributable_to_parent,
              non_controlling_interest = excluded.non_controlling_interest,
              stated_capital = excluded.stated_capital,
              short_term_debt = excluded.short_term_debt,
              lease_liabilities = excluded.lease_liabilities,
              total_debt = excluded.total_debt,
              depreciation_amortization = excluded.depreciation_amortization,
              fair_value_gains = excluded.fair_value_gains,
              inventories = excluded.inventories,
              trade_receivables = excluded.trade_receivables,
              dividends_paid = excluded.dividends_paid,
              impairment_charges = excluded.impairment_charges,
              status = excluded.status,
              verified_at = excluded.verified_at,
              units_multiplier = excluded.units_multiplier,
              units_source = excluded.units_source,
              unit_check_json = excluded.unit_check_json,
              original_values_json = COALESCE(excluded.original_values_json, reports.original_values_json),
              needs_unit_confirmation = excluded.needs_unit_confirmation,
              extraction_status = COALESCE(excluded.extraction_status, reports.extraction_status),
              extraction_checks_json = COALESCE(excluded.extraction_checks_json, reports.extraction_checks_json),
              profile_used = COALESCE(excluded.profile_used, reports.profile_used),
              pdf_path = COALESCE(excluded.pdf_path, reports.pdf_path),
              period_end_date = COALESCE(excluded.period_end_date, reports.period_end_date),
              months_covered = COALESCE(excluded.months_covered, reports.months_covered),
              fiscal_year_end_month = COALESCE(excluded.fiscal_year_end_month, reports.fiscal_year_end_month),
              cumulative_values_json = COALESCE(excluded.cumulative_values_json, reports.cumulative_values_json)""",
            params,
        )

    row = db.execute(
        f'SELECT {SELECT_COLS} FROM reports WHERE symbol = ? AND fiscal_year = ? AND period = ? AND level = ?',
        (canon, int(data['fiscal_year']), str(data['period']), str(data['level'])),
    ).fetchone()
    if row is not None:
        rcols = {c[1] for c in db.execute('PRAGMA table_info(reports)').fetchall()}
        if 'sync_status' in rcols:
            now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
            with transaction(db):
                db.execute(
                    "UPDATE reports SET sync_status = 'pending', updated_at = ? WHERE id = ?",
                    (now_iso, row['id']),
                )
    return _row_to_report(row), existing is not None


def update_report_unit_conversion(report_id: str, converted: Dict[str, Any]) -> Optional[ReportRecord]:
    db = get_db()
    with transaction(db):
        db.execute(
            """UPDATE reports SET
              revenue = :revenue,
              net_profit = :net_profit,
              total_assets = :total_assets,
              total_liabilities = :total_liabilities,
              total_equity = :total_equity,
              operating_cash_flow = :operating_cash_flow,
              cash_at_end = :cash_at_end,
              current_assets = :current_assets,
              current_liabilities = :current_liabilities,
              long_term_debt = :long_term_debt,
              interest_expense = :interest_expense,
              ebit = :ebit,
              retained_earnings = :retained_earnings,
              gross_profit = :gross_profit,
              profit_attributable_to_parent = :profit_attributable_to_parent,
              results_from_operating_activities = :results_from_operating_activities,
              profit_before_tax = :profit_before_tax,
              investing_cash_flow = :investing_cash_flow,
              financing_cash_flow = :financing_cash_flow,
              capex = :capex,
              free_cash_flow = :free_cash_flow,
              non_current_liabilities = :non_current_liabilities,
              net_interest_income = :net_interest_income,
              units_multiplier = :units_multiplier,
              units_source = :units_source,
              unit_check_json = :unit_check_json,
              original_values_json = :original_values_json,
              needs_unit_confirmation = :needs_unit_confirmation
            WHERE id = :id""",
            {
                'id': report_id,
                'revenue': converted.get('revenue'),
                'net_profit': converted.get('net_profit'),
                'total_assets': converted.get('total_assets'),
                'total_liabilities': converted.get('total_liabilities'),
                'total_equity': converted.get('total_equity'),
                'operating_cash_flow': converted.get('operating_cash_flow'),
                'cash_at_end': converted.get('cash_at_end'),
                'current_assets': converted.get('current_assets'),
                'current_liabilities': converted.get('current_liabilities'),
                'long_term_debt': converted.get('long_term_debt'),
                'interest_expense': converted.get('interest_expense'),
                'ebit': converted.get('ebit'),
                'retained_earnings': converted.get('retained_earnings'),
                'gross_profit': converted.get('gross_profit'),
                'profit_attributable_to_parent': converted.get('profit_attributable_to_parent'),
                'results_from_operating_activities': converted.get('results_from_operating_activities'),
                'profit_before_tax': converted.get('profit_before_tax'),
                'investing_cash_flow': converted.get('investing_cash_flow'),
                'financing_cash_flow': converted.get('financing_cash_flow'),
                'capex': converted.get('capex'),
                'free_cash_flow': converted.get('free_cash_flow'),
                'non_current_liabilities': converted.get('non_current_liabilities'),
                'net_interest_income': converted.get('net_interest_income'),
                'units_multiplier': int(converted['units_multiplier']),
                'units_source': converted['units_source'],
                'unit_check_json': converted.get('unit_check_json'),
                'original_values_json': converted.get('original_values_json'),
                'needs_unit_confirmation': int(converted['needs_unit_confirmation']),
            },
        )
        rcols = {c[1] for c in db.execute('PRAGMA table_info(reports)').fetchall()}
        if 'sync_status' in rcols:
            now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
            db.execute(
                "UPDATE reports SET sync_status = 'pending', updated_at = ? WHERE id = ?",
                (now_iso, report_id),
            )
    return get_report_by_id(report_id)


def supersede_stale_sibling_reports(
    *,
    keep_report_id: str,
    symbol: str,
    fiscal_year: int,
    period: str,
    pdf_path: Optional[str] = None,
) -> int:
    sym = canonicalize_symbol(symbol)
    with transaction() as db:
        if pdf_path:
            rows = db.execute(
                "SELECT id FROM reports WHERE id != ? AND symbol = ? "
                "AND (extraction_status IS NULL OR extraction_status != 'auto_verified') "
                "AND (pdf_path = ? OR (fiscal_year = ? AND period = ?))",
                (keep_report_id, sym, pdf_path, int(fiscal_year), period),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id FROM reports WHERE id != ? AND symbol = ? "
                "AND (extraction_status IS NULL OR extraction_status != 'auto_verified') "
                "AND fiscal_year = ? AND period = ?",
                (keep_report_id, sym, int(fiscal_year), period),
            ).fetchall()
        stale_ids = [str(r['id']) for r in rows]
        if not stale_ids:
            return 0
        placeholders = ','.join('?' for _ in stale_ids)
        db.execute(f'DELETE FROM unmapped_labels WHERE report_id IN ({placeholders})', stale_ids)
        db.execute(f'DELETE FROM report_provenance WHERE report_id IN ({placeholders})', stale_ids)
        db.execute(f'DELETE FROM report_unit_audit WHERE report_id IN ({placeholders})', stale_ids)
        db.execute(f'DELETE FROM reports WHERE id IN ({placeholders})', stale_ids)
        return len(stale_ids)
