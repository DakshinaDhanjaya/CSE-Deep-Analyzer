import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from ..db.connection import get_db
from ..db.prices import get_latest_price
from ..db.provenance import replace_report_provenance
from ..db.reports import list_reports_by_symbol, supersede_stale_sibling_reports, upsert_report
from ..models import CompanyRecord
from .aliases import select_profile_for_sector
from .key_pool import get_ai_control_settings
from .models import ValidationIssue, ValueProvenance
from .tier3_ai import (
    Tier3ExtractionPayload,
    extract_missing_fields_pass2,
    extract_with_tier3_ai,
    is_placeholder_str,
    merge_tier3_payloads,
    repair_accounting_mismatch,
)
from .units import verify_units_with_anchors
from .validate import run_validation_suite

CORE_GROUNDING_FIELDS = (
    'revenue',
    'net_interest_income',
    'net_profit',
    'eps_basic',
    'total_assets',
    'total_equity',
    'total_liabilities',
    'operating_cash_flow',
)

PER_SHARE_FIELDS = {'eps_basic', 'eps_diluted', 'dps', 'dividends_per_share', 'nav_per_share'}
NON_SCALED_FIELDS = PER_SHARE_FIELDS | {
    'shares_outstanding',
    'weighted_avg_shares',
    'npl_ratio',
    'capital_adequacy_ratio',
}


def resolve_shares_outstanding_scale(
    raw_shares: float,
    *,
    company_quantity_issued: Optional[float] = None,
    attr_profit_scaled: Optional[float] = None,
    eps_basic: Optional[float] = None,
) -> Tuple[float, int]:
    """Keep extracted ``shares_outstanding`` unscaled by default.

    Only multiplies by 1,000 when the PDF note clearly printed shares in '000:
    i.e. unscaled value is off by ~1000x while ``raw_shares * 1000`` matches
    ``company_quantity_issued`` (within 5%) AND/OR ``attr_profit_scaled / eps_basic`` (within 15%).
    """
    if raw_shares <= 0:
        return raw_shares, 1

    def _matches_qty(val: float) -> bool:
        if company_quantity_issued is None or company_quantity_issued <= 0:
            return False
        return abs(val - float(company_quantity_issued)) / float(company_quantity_issued) <= 0.05

    def _matches_eps(val: float) -> bool:
        if attr_profit_scaled is None or eps_basic is None or abs(float(eps_basic)) <= 1e-9 or val <= 0:
            return False
        implied_eps = float(attr_profit_scaled) / val
        denom = max(abs(float(eps_basic)), 0.05)
        return abs(implied_eps - float(eps_basic)) / denom <= 0.15

    # If unscaled already matches either company share count or profit/eps, NEVER scale it.
    if _matches_qty(raw_shares) or _matches_eps(raw_shares):
        return raw_shares, 1

    cand_k = raw_shares * 1000.0
    qty_k = _matches_qty(cand_k)
    eps_k = _matches_eps(cand_k)
    has_qty = company_quantity_issued is not None and company_quantity_issued > 0
    has_eps = attr_profit_scaled is not None and eps_basic is not None and abs(float(eps_basic)) > 1e-9
    if (qty_k and eps_k) or (qty_k and not has_eps) or (eps_k and not has_qty):
        return cand_k, 1000

    return raw_shares, 1

_INVESTMENT_TRUST_NAME_TOKENS = (
    'investment trust',
    'equity fund',
    'unit trust',
    'fort investments',
    'guardian investment',
    'closed-end fund',
    'investment company',
)


def is_investment_trust_or_holding(company: CompanyRecord) -> bool:
    """Identify CSE Investment Trusts / Equity Funds under Diversified Financials (no bank NII)."""
    nm = (company.name or '').lower()
    sec = (company.sector or '').lower()
    if 'bank' in sec or 'bank' in nm:
        return False
    if any(tok in nm for tok in _INVESTMENT_TRUST_NAME_TOKENS):
        return True
    if 'diversified financial' in sec and nm.endswith('investments plc'):
        return True
    return False


def required_core_fields_for_company(
    company: CompanyRecord,
    profile_name: str,
    scaled_vals: Dict[str, Any],
) -> List[str]:
    """Return sector-accurate required core fields without loosening Bank/Finance NII."""
    base = ['revenue', 'profit_for_period', 'total_assets', 'total_equity', 'total_liabilities', 'eps_basic', 'operating_cash_flow']
    if profile_name == 'bank':
        return ['net_interest_income', 'profit_for_period', 'total_assets', 'total_equity', 'total_liabilities', 'eps_basic', 'operating_cash_flow']
    if profile_name == 'finance':
        if is_investment_trust_or_holding(company):
            return base
        if scaled_vals.get('net_interest_income') is None and scaled_vals.get('revenue') is not None:
            return base
        return ['net_interest_income', 'profit_for_period', 'total_assets', 'total_equity', 'total_liabilities', 'eps_basic', 'operating_cash_flow']
    return base


def _strip_num_token(raw: str) -> str:
    s = (raw or '').strip()
    # Normalize accounting negative formats, Unicode minus/dashes, and currency prefixes
    s = re.sub(r'(?i)\b(?:lkr|rs\.?)\b', '', s)
    s = s.replace('\u2212', '-').replace('\u2013', '-').replace('\u2014', '-')
    s = s.replace(',', '').replace('(', '').replace(')', '').replace(' ', '')
    s = s.lstrip('+-')
    return s


def _token_in_page_text(raw_verbatim: str, page_text: str) -> bool:
    if not raw_verbatim or not page_text:
        return False
    target = _strip_num_token(raw_verbatim)
    if not target:
        return False
    compact_text = re.sub(r'[,\s()+\-\u2212\u2013\u2014]', '', page_text)
    if target in compact_text:
        return True
    if '.' in target:
        trimmed = target.rstrip('0').rstrip('.')
        if trimmed and trimmed in compact_text:
            return True
    return False


def _derived_total_liabilities_verified(
    payload: Tier3ExtractionPayload,
    page_texts: Dict[int, str],
    all_text: str,
    is_image_only: bool,
) -> Optional[str]:
    """Return derivation basis if total_liabilities reconciles verbatim components (<=1%), else None."""
    tl_obj = payload.fields.get('total_liabilities')
    if tl_obj is None or tl_obj.value is None:
        return None
    try:
        tl_val = float(tl_obj.value)
    except (TypeError, ValueError):
        return None
    if tl_val <= 0:
        return None

    tol = max(1e-6, 0.01 * abs(tl_val))
    ncl_obj = payload.fields.get('non_current_liabilities')
    cl_obj = payload.fields.get('current_liabilities')
    if (
        ncl_obj is not None
        and cl_obj is not None
        and ncl_obj.value is not None
        and cl_obj.value is not None
        and _field_passes_grounding(ncl_obj, page_texts, all_text, is_image_only)
        and _field_passes_grounding(cl_obj, page_texts, all_text, is_image_only)
    ):
        try:
            comp_sum = float(ncl_obj.value) + float(cl_obj.value)
            if abs(comp_sum - tl_val) <= tol:
                return 'ncl_plus_cl'
        except (TypeError, ValueError):
            pass

    ta_obj = payload.fields.get('total_assets')
    te_obj = payload.fields.get('total_equity')
    if (
        ta_obj is not None
        and te_obj is not None
        and ta_obj.value is not None
        and te_obj.value is not None
        and _field_passes_grounding(ta_obj, page_texts, all_text, is_image_only)
        and _field_passes_grounding(te_obj, page_texts, all_text, is_image_only)
    ):
        try:
            diff_val = float(ta_obj.value) - float(te_obj.value)
            if abs(diff_val - tl_val) <= tol:
                return 'assets_minus_equity'
        except (TypeError, ValueError):
            pass

    return None


def _is_dash_zero(fobj: Optional[Any]) -> bool:
    if fobj is None or fobj.value is None:
        return False
    try:
        if abs(float(fobj.value)) != 0.0:
            return False
    except (TypeError, ValueError):
        return False
    return is_placeholder_str(fobj.raw_verbatim)


def _field_passes_grounding(
    fobj: Optional[Any],
    page_texts: Dict[int, str],
    all_text: str,
    is_image_only: bool,
) -> bool:
    if fobj is None or fobj.value is None:
        return False
    if _is_dash_zero(fobj):
        return True
    if is_image_only:
        return True
    verbatim = fobj.raw_verbatim or str(fobj.value)
    target_text = page_texts.get(fobj.page) or all_text
    return _token_in_page_text(verbatim, target_text) or _token_in_page_text(verbatim, all_text)


def gate1_verbatim_grounding(
    payload: Tier3ExtractionPayload,
    page_texts: Dict[int, str],
    is_image_only: bool,
    sector_profile: Optional[str] = None,
) -> Optional[str]:
    if is_image_only:
        return None
    all_text = '\n'.join(page_texts.values())
    for fname in CORE_GROUNDING_FIELDS:
        fobj = payload.fields.get(fname)
        if fobj is None or fobj.value is None or is_placeholder_str(fobj.value):
            continue
        if fname == 'net_interest_income' and sector_profile not in ('bank', 'finance', 'finance_lfc'):
            continue
        if _is_dash_zero(fobj):
            continue
        if not _field_passes_grounding(fobj, page_texts, all_text, is_image_only):
            if fname == 'total_liabilities' and _derived_total_liabilities_verified(payload, page_texts, all_text, is_image_only) is not None:
                continue
            verbatim = fobj.raw_verbatim or str(fobj.value)
            return f'verbatim_hallucination({fname}:{verbatim})'
    return None


def strip_ungrounded_secondary_fields(
    payload: Tier3ExtractionPayload,
    page_texts: Dict[int, str],
    is_image_only: bool,
) -> List[str]:
    """Full-schema verbatim grounding: strip any non-core AI field whose raw_verbatim is NOT on the page."""
    if is_image_only or not page_texts:
        return []
    all_text = '\n'.join(page_texts.values())
    stripped: List[str] = []
    for fname in list(payload.fields.keys()):
        if fname in CORE_GROUNDING_FIELDS:
            continue
        fobj = payload.fields.get(fname)
        if fobj is None or fobj.value is None or is_placeholder_str(fobj.value):
            continue
        if _is_dash_zero(fobj):
            continue
        if not _field_passes_grounding(fobj, page_texts, all_text, is_image_only):
            stripped.append(f'{fname}:{fobj.raw_verbatim or fobj.value}')
            del payload.fields[fname]
    return stripped


def apply_deterministic_derivations(
    scaled_vals: Dict[str, float],
    provenance: Optional[Dict[str, ValueProvenance]] = None,
    *,
    pdf_path: str = '',
    lvl_prefix: str = 'group.current',
    reporting_level: str = 'Group',
    mult: int = 1,
) -> List[Tuple[str, str]]:
    """Run safe same-row deterministic math rules BEFORE checking required fields.

    Fills only missing/None fields without overwriting existing extracted values.
    """
    notes: List[Tuple[str, str]] = []

    def _set_derived(field: str, value: float, expr: str, stmt_type: str = 'comprehensive_income') -> None:
        scaled_vals[field] = value
        notes.append(('derived_component', f'{field} derived via {expr} ({value:,.2f})'))
        if provenance is not None:
            provenance[f'{lvl_prefix}.{field}'] = ValueProvenance(
                field_name=field,
                pdf_path=pdf_path,
                page_index=0,
                printed_page_label=None,
                source_line_text=f'derived:{expr}',
                bbox=[],
                raw_text=str(value),
                value=value,
                unit_multiplier=mult,
                entity_level=reporting_level,
                statement_type=stmt_type,
                period_role=f'{reporting_level.lower()}_current',
                method='derived',
                confidence=0.9,
            )

    # Profit aliases
    if scaled_vals.get('net_profit') is not None and scaled_vals.get('profit_for_period') is None:
        scaled_vals['profit_for_period'] = scaled_vals['net_profit']
    elif scaled_vals.get('profit_for_period') is not None and scaled_vals.get('net_profit') is None:
        scaled_vals['net_profit'] = scaled_vals['profit_for_period']

    # Operating profit <-> EBIT
    if scaled_vals.get('results_from_operating_activities') is None and scaled_vals.get('ebit') is not None:
        _set_derived('results_from_operating_activities', scaled_vals['ebit'], 'ebit')
    elif scaled_vals.get('ebit') is None and scaled_vals.get('results_from_operating_activities') is not None:
        _set_derived('ebit', scaled_vals['results_from_operating_activities'], 'results_from_operating_activities')

    # EBIT from PBT + interest_expense - finance_income
    if (
        scaled_vals.get('ebit') is None
        and scaled_vals.get('profit_before_tax') is not None
        and scaled_vals.get('interest_expense') is not None
    ):
        fin_inc = scaled_vals.get('finance_income') or 0.0
        _set_derived(
            'ebit',
            scaled_vals['profit_before_tax'] + abs(scaled_vals['interest_expense']) - fin_inc,
            'profit_before_tax+interest_expense-finance_income',
        )

    # Gross profit <-> revenue - cost_of_sales
    rev = scaled_vals.get('revenue')
    cos = scaled_vals.get('cost_of_sales')
    gp = scaled_vals.get('gross_profit')
    if gp is None and rev is not None and cos is not None:
        _set_derived('gross_profit', rev - abs(cos), 'revenue-cost_of_sales')
    elif cos is None and rev is not None and gp is not None:
        _set_derived('cost_of_sales', rev - gp, 'revenue-gross_profit')

    # Balance sheet identities
    ta = scaled_vals.get('total_assets')
    te = scaled_vals.get('total_equity')
    tl = scaled_vals.get('total_liabilities')
    if te is None and ta is not None and tl is not None:
        _set_derived('total_equity', ta - tl, 'total_assets-total_liabilities', 'financial_position')
        te = scaled_vals.get('total_equity')
    elif tl is None and ta is not None and te is not None:
        _set_derived('total_liabilities', ta - te, 'total_assets-total_equity', 'financial_position')
        tl = scaled_vals.get('total_liabilities')

    # Liabilities breakdown (only when non-negative)
    cl = scaled_vals.get('current_liabilities')
    ncl = scaled_vals.get('non_current_liabilities')
    if tl is not None:
        if cl is None and ncl is not None and tl - ncl >= 0:
            _set_derived('current_liabilities', tl - ncl, 'total_liabilities-non_current_liabilities', 'financial_position')
        elif ncl is None and cl is not None and tl - cl >= 0:
            _set_derived('non_current_liabilities', tl - cl, 'total_liabilities-current_liabilities', 'financial_position')

    # Equity breakdown
    eq_p = scaled_vals.get('equity_attributable_to_parent')
    nci = scaled_vals.get('non_controlling_interest')
    if te is not None:
        if nci is None and eq_p is not None:
            _set_derived('non_controlling_interest', te - eq_p, 'total_equity-equity_attributable_to_parent', 'financial_position')
        elif eq_p is None and nci is not None:
            _set_derived('equity_attributable_to_parent', te - nci, 'total_equity-non_controlling_interest', 'financial_position')

    # Total debt from components
    if scaled_vals.get('total_debt') is None:
        debt_parts = [
            scaled_vals.get(k)
            for k in ('short_term_debt', 'long_term_debt', 'lease_liabilities')
            if scaled_vals.get(k) is not None
        ]
        if debt_parts:
            _set_derived('total_debt', sum(float(x) for x in debt_parts), 'sum(debt_components)', 'financial_position')

    # Free cash flow
    ocf = scaled_vals.get('operating_cash_flow')
    capex = scaled_vals.get('capex')
    if scaled_vals.get('free_cash_flow') is None and ocf is not None and capex is not None:
        _set_derived('free_cash_flow', ocf - abs(capex), 'operating_cash_flow-abs(capex)', 'cash_flows')

    return notes


_CONSOLIDATED_STMT_HDR_RE = re.compile(
    r'\bconsolidated\s+(?:interim\s+)?(?:condensed\s+)?(?:statements?|income\s+statement)\s+of\s+'
    r'(?:profit|comprehensive|financial\s+position|cash\s+flows?|changes\s+in\s+equity)'
    r'|\bconsolidated\s+(?:income\s+statement|balance\s+sheet)\b',
    re.I,
)
_STMT_PAGE_TITLE_RE = re.compile(
    r'\b(?:statement\s+of\s+profit|statement\s+of\s+comprehensive|income\s+statement|'
    r'statement\s+of\s+financial\s+position|balance\s+sheet|statement\s+of\s+cash\s+flows?)\b',
    re.I,
)
_STMT_CORE_LINE_RE = re.compile(
    r'\b(?:total\s+assets|total\s+equity|operating\s+activities|revenue|net\s+interest\s+income)\b',
    re.I,
)
_GROUP_COL_LINE_RE = re.compile(
    r'^\s*group(?:\s+\d{4}|\s+rs\.?.*|\s+lkr.*|\s+unaudited|\s+audited|\s+as\s+at.*|\s+for\s+the.*)?$',
    re.I,
)
_CO_COL_LINE_RE = re.compile(
    r'^\s*(?:company|bank)(?:\s+\d{4}|\s+rs\.?.*|\s+lkr.*|\s+unaudited|\s+audited|\s+as\s+at.*|\s+for\s+the.*)?$',
    re.I,
)
_DUAL_COL_HDR_LINE_RE = re.compile(
    r'^\s*(?:group\s+(?:company|bank)|(?:company|bank)\s+group)(?:\s+\d{4}.*|\s+rs\.?.*|\s+lkr.*)?$',
    re.I,
)


def gate4_group_first(
    payload: Tier3ExtractionPayload,
    combined_text: str,
) -> Optional[str]:
    if payload.reporting_level != 'Company':
        return None
    text = combined_text or ''
    if not text.strip():
        return None
    if _CONSOLIDATED_STMT_HDR_RE.search(text):
        return 'group_first_violation(Company_returned_when_Group_exists)'

    chunks = re.split(r'---\s*PAGE\s+\d+\s*---', text, flags=re.I)
    for chunk in chunks:
        if not (_STMT_PAGE_TITLE_RE.search(chunk) and _STMT_CORE_LINE_RE.search(chunk)):
            continue
        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        has_grp_col = False
        has_co_col = False
        for ln in lines[:40]:
            if _DUAL_COL_HDR_LINE_RE.match(ln):
                return 'group_first_violation(Company_returned_when_Group_exists)'
            if _GROUP_COL_LINE_RE.match(ln):
                has_grp_col = True
            elif _CO_COL_LINE_RE.match(ln):
                has_co_col = True
        if has_grp_col and has_co_col:
            return 'group_first_violation(Company_returned_when_Group_exists)'
    return None


def verify_and_persist_tier3(
    *,
    pdf_path: str,
    company: CompanyRecord,
    fiscal_year: int,
    period: str,
    payload: Tier3ExtractionPayload,
    meta: Dict[str, Any],
    existing_report_id: Optional[str] = None,
    period_end_date: Optional[str] = None,
    fiscal_year_end_month: Optional[int] = None,
) -> Tuple[bool, str, Optional[str]]:
    ctx = meta.get('context') or {}
    page_texts: Dict[int, str] = ctx.get('page_texts') or {}
    combined_text: str = ctx.get('combined_text') or ''
    is_image_only: bool = bool(meta.get('is_image_only'))
    provider: str = str(meta.get('provider') or 'ai')
    profile_name = select_profile_for_sector(company.sector)

    db = get_db()
    prev_row = None
    if existing_report_id:
        cand = db.execute('SELECT * FROM reports WHERE id = ?', (existing_report_id,)).fetchone()
        if cand is not None and str(cand['level'] or 'Group') == payload.reporting_level:
            prev_row = cand
    if prev_row is None:
        prev_row = db.execute(
            'SELECT * FROM reports WHERE symbol = ? AND fiscal_year = ? AND period = ? AND level = ? ORDER BY verified_at DESC LIMIT 1',
            (company.symbol, fiscal_year, period, payload.reporting_level),
        ).fetchone()
    if prev_row is None:
        level_rows = db.execute(
            'SELECT * FROM reports WHERE symbol = ? AND fiscal_year = ? AND period = ?',
            (company.symbol, fiscal_year, period),
        ).fetchall()
        if len(level_rows) == 1:
            prev_row = level_rows[0]

    merge_map = (
        ('revenue', 'revenue'),
        ('cost_of_sales', 'cost_of_sales'),
        ('gross_profit', 'gross_profit'),
        ('ebit', 'ebit'),
        ('interest_expense', 'interest_expense'),
        ('finance_income', 'finance_income'),
        ('profit_before_tax', 'profit_before_tax'),
        ('income_tax_expense', 'income_tax_expense'),
        ('net_profit', 'net_profit'),
        ('profit_attributable_to_parent', 'profit_attributable_to_parent'),
        ('eps_basic', 'eps'),
        ('net_interest_income', 'net_interest_income'),
        ('impairment_charges', 'impairment_charges'),
        ('fair_value_gains', 'fair_value_gains'),
        ('total_assets', 'total_assets'),
        ('current_assets', 'current_assets'),
        ('cash_at_end', 'cash_at_end'),
        ('inventories', 'inventories'),
        ('trade_receivables', 'trade_receivables'),
        ('total_equity', 'total_equity'),
        ('equity_attributable_to_parent', 'equity_attributable_to_parent'),
        ('non_controlling_interest', 'non_controlling_interest'),
        ('retained_earnings', 'retained_earnings'),
        ('stated_capital', 'stated_capital'),
        ('total_liabilities', 'total_liabilities'),
        ('current_liabilities', 'current_liabilities'),
        ('non_current_liabilities', 'non_current_liabilities'),
        ('short_term_debt', 'short_term_debt'),
        ('long_term_debt', 'long_term_debt'),
        ('lease_liabilities', 'lease_liabilities'),
        ('total_debt', 'total_debt'),
        ('operating_cash_flow', 'operating_cash_flow'),
        ('investing_cash_flow', 'investing_cash_flow'),
        ('financing_cash_flow', 'financing_cash_flow'),
        ('capex', 'capex'),
        ('depreciation_amortization', 'depreciation_amortization'),
        ('dividends_paid', 'dividends_paid'),
    )
    if prev_row is not None:
        prev_keys = set(prev_row.keys())
        for skey, col in merge_map:
            if skey in payload.fields and _is_dash_zero(payload.fields[skey]) and col in prev_keys and prev_row[col] is not None:
                # Preserve explicit genuine zero-revenue rows (e.g. ALHP/YORK renovation/dormant periods)
                if skey == 'revenue' and float(prev_row[col]) == 0.0:
                    continue
                del payload.fields[skey]
        if profile_name not in ('bank', 'finance', 'finance_lfc') and 'net_interest_income' in payload.fields:
            del payload.fields['net_interest_income']

    g1_err = gate1_verbatim_grounding(payload, page_texts, is_image_only, sector_profile=profile_name)
    if g1_err:
        return False, f'ai_gate_failed:{g1_err}', None

    # Full-schema verbatim grounding: strip any hallucinated non-core fields before persisting
    stripped_ungrounded = strip_ungrounded_secondary_fields(payload, page_texts, is_image_only)

    g4_err = gate4_group_first(payload, combined_text)
    if g4_err and not meta.get('_g4_retried') and pdf_path and os.path.exists(pdf_path):
        try:
            retry_payload, retry_meta = extract_with_tier3_ai(
                pdf_path=pdf_path,
                symbol=company.symbol,
                fiscal_year=fiscal_year,
                period=period,
                group_only_override=True,
                prefer_stronger=True,
                report_id=existing_report_id,
            )
        except Exception:
            retry_payload, retry_meta = None, {}
        if retry_payload is not None:
            payload = retry_payload
            retry_ctx = retry_meta.get('context') or ctx
            page_texts = retry_ctx.get('page_texts') or page_texts
            combined_text = retry_ctx.get('combined_text') or combined_text
            is_image_only = bool(retry_meta.get('is_image_only', is_image_only))
            provider = str(retry_meta.get('provider') or provider)
            g1_retry_err = gate1_verbatim_grounding(payload, page_texts, is_image_only, sector_profile=profile_name)
            if g1_retry_err:
                return False, f'ai_gate_failed:{g1_retry_err}', None
            g4_err = gate4_group_first(payload, combined_text)
    if g4_err:
        return False, f'ai_gate_failed:{g4_err}', None

    from .units import apply_historical_unit_scale_guardrail

    mult = int(payload.unit_multiplier)
    if mult == 1:
        probe_vals = {
            fname: float(fobj.value)
            for fname, fobj in payload.fields.items()
            if fobj.value is not None and fname not in NON_SCALED_FIELDS
        }
        stored_for_guard = list_reports_by_symbol(company.symbol)
        _, mult, _ = apply_historical_unit_scale_guardrail(probe_vals, stored_for_guard, unit_multiplier=mult)
    raw_vals: Dict[str, float] = {}
    scaled_vals: Dict[str, float] = {}
    provenance: Dict[str, ValueProvenance] = {}
    lvl_prefix = f'{payload.reporting_level.lower()}.current'

    # Pre-compute scaled attributable profit & raw EPS for smart shares_outstanding scale guard
    _eps_f = payload.fields.get('eps_basic') or payload.fields.get('eps')
    _eps_raw = float(_eps_f.value) if (_eps_f is not None and _eps_f.value is not None) else None
    _prof_f = payload.fields.get('profit_attributable_to_parent') or payload.fields.get('net_profit') or payload.fields.get('profit_for_period')
    _prof_scaled = float(_prof_f.value) * mult if (_prof_f is not None and _prof_f.value is not None) else None

    for fname, fobj in payload.fields.items():
        if fobj.value is None:
            continue
        raw_v = float(fobj.value)
        raw_vals[fname] = raw_v
        if fname in ('shares_outstanding', 'weighted_avg_shares'):
            scaled_v, field_mult = resolve_shares_outstanding_scale(
                raw_v,
                company_quantity_issued=company.quantity_issued,
                attr_profit_scaled=_prof_scaled,
                eps_basic=_eps_raw,
            )
        elif fname in NON_SCALED_FIELDS:
            scaled_v = raw_v
            field_mult = 1
        else:
            scaled_v = raw_v * mult
            field_mult = mult
        scaled_vals[fname] = scaled_v
        provenance[f'{lvl_prefix}.{fname}'] = ValueProvenance(
            field_name=fname,
            pdf_path=pdf_path,
            page_index=int(fobj.page or 0),
            printed_page_label=None,
            source_line_text=fobj.label_verbatim or fname,
            bbox=[],
            raw_text=fobj.raw_verbatim or str(raw_v),
            value=scaled_v,
            unit_multiplier=field_mult,
            entity_level=payload.reporting_level,
            statement_type='comprehensive_income',
            period_role=f'{payload.reporting_level.lower()}_current',
            method='ai_verified',
            confidence=0.95,
        )

    if 'net_profit' in scaled_vals and 'profit_for_period' not in scaled_vals:
        scaled_vals['profit_for_period'] = scaled_vals['net_profit']
    elif 'profit_for_period' in scaled_vals and 'net_profit' not in scaled_vals:
        scaled_vals['net_profit'] = scaled_vals['profit_for_period']
    if 'eps' in scaled_vals and 'eps_basic' not in scaled_vals:
        scaled_vals['eps_basic'] = scaled_vals['eps']

    all_text = '\n'.join(page_texts.values())
    liab_ok = _field_passes_grounding(payload.fields.get('total_liabilities'), page_texts, all_text, is_image_only)
    derived_tl_basis = (
        None
        if liab_ok
        else _derived_total_liabilities_verified(payload, page_texts, all_text, is_image_only)
    )
    if (not liab_ok) and derived_tl_basis == 'assets_minus_equity' and 'total_assets' in raw_vals and 'total_equity' in raw_vals:
        derived_raw = raw_vals['total_assets'] - raw_vals['total_equity']
        derived_scaled = scaled_vals['total_assets'] - scaled_vals['total_equity']
        raw_vals['total_liabilities'] = derived_raw
        scaled_vals['total_liabilities'] = derived_scaled
        provenance[f'{lvl_prefix}.total_liabilities'] = ValueProvenance(
            field_name='total_liabilities',
            pdf_path=pdf_path,
            page_index=0,
            printed_page_label=None,
            source_line_text='derived:total_assets-total_equity',
            bbox=[],
            raw_text=str(derived_raw),
            value=derived_scaled,
            unit_multiplier=mult,
            entity_level=payload.reporting_level,
            statement_type='financial_position',
            period_role=f'{payload.reporting_level.lower()}_current',
            method='derived',
            confidence=0.9,
        )
    elif (not liab_ok) and derived_tl_basis == 'ncl_plus_cl' and 'non_current_liabilities' in raw_vals and 'current_liabilities' in raw_vals:
        derived_raw = raw_vals['non_current_liabilities'] + raw_vals['current_liabilities']
        derived_scaled = scaled_vals['non_current_liabilities'] + scaled_vals['current_liabilities']
        raw_vals['total_liabilities'] = derived_raw
        scaled_vals['total_liabilities'] = derived_scaled
        provenance[f'{lvl_prefix}.total_liabilities'] = ValueProvenance(
            field_name='total_liabilities',
            pdf_path=pdf_path,
            page_index=0,
            printed_page_label=None,
            source_line_text='derived:non_current_liabilities+current_liabilities',
            bbox=[],
            raw_text=str(derived_raw),
            value=derived_scaled,
            unit_multiplier=mult,
            entity_level=payload.reporting_level,
            statement_type='financial_position',
            period_role=f'{payload.reporting_level.lower()}_current',
            method='derived',
            confidence=0.9,
        )

    latest_px = get_latest_price(company.symbol)
    eff_mult, _, _anchor, unit_mismatch = verify_units_with_anchors(
        header_multiplier=payload.unit_multiplier,
        header_label=None,
        net_profit=raw_vals.get('net_profit') or raw_vals.get('profit_for_period'),
        total_equity=raw_vals.get('total_equity'),
        total_assets=raw_vals.get('total_assets'),
        eps=raw_vals.get('eps_basic'),
        quantity_issued=company.quantity_issued,
        market_cap=company.market_cap,
        last_price=latest_px.close if latest_px else None,
    )
    if unit_mismatch or (eff_mult is not None and int(eff_mult) != mult):
        return False, f'ai_gate_failed:unit_anchor_mismatch(extracted_scale={mult},anchor_scale={eff_mult})', None

    if prev_row is not None:
        prev_keys = set(prev_row.keys())
        for skey, col in merge_map:
            if scaled_vals.get(skey) is None and col in prev_keys and prev_row[col] is not None:
                val = float(prev_row[col])
                scaled_vals[skey] = val
                provenance[f'{lvl_prefix}.{skey}'] = ValueProvenance(
                    field_name=skey,
                    pdf_path=pdf_path,
                    page_index=0,
                    printed_page_label=None,
                    source_line_text=f'tier1_merged:{col}',
                    bbox=[],
                    raw_text=str(val),
                    value=val,
                    unit_multiplier=1 if skey in PER_SHARE_FIELDS else mult,
                    entity_level=payload.reporting_level,
                    statement_type='comprehensive_income',
                    period_role=f'{payload.reporting_level.lower()}_current',
                    method='rule',
                    confidence=0.85,
                )
        if 'net_profit' in scaled_vals and 'profit_for_period' not in scaled_vals:
            scaled_vals['profit_for_period'] = scaled_vals['net_profit']

    if profile_name == 'finance' and scaled_vals.get('net_interest_income') is None:
        fin_inc = scaled_vals.get('finance_income')
        if fin_inc is None:
            fin_inc = scaled_vals.get('interest_income')
        int_exp = scaled_vals.get('interest_expense')
        if fin_inc is not None and int_exp is not None:
            scaled_vals['net_interest_income'] = fin_inc - abs(int_exp)

    # Step 4: Run deterministic same-row math BEFORE checking required fields
    pre_gate_derived_notes = apply_deterministic_derivations(
        scaled_vals,
        provenance=provenance,
        pdf_path=pdf_path,
        lvl_prefix=lvl_prefix,
        reporting_level=payload.reporting_level,
        mult=mult,
    )

    req_fields = required_core_fields_for_company(company, profile_name, scaled_vals)

    missing_req = [f for f in req_fields if scaled_vals.get(f) is None]

    # Step 3: Two-pass targeted gap-fill when core statements succeeded and only 1-2 fields are missing
    has_core_statements = (
        (scaled_vals.get('revenue') is not None or scaled_vals.get('net_interest_income') is not None)
        and (scaled_vals.get('net_profit') is not None or scaled_vals.get('profit_for_period') is not None)
        and scaled_vals.get('total_assets') is not None
    )
    if (
        missing_req
        and len(missing_req) <= 2
        and has_core_statements
        and not meta.get('_gap_fill_retried')
        and pdf_path
        and os.path.exists(pdf_path)
    ):
        pass1_pages = set(ctx.get('pages') or [])
        try:
            p2_payload, p2_meta = extract_missing_fields_pass2(
                pdf_path=pdf_path,
                symbol=company.symbol,
                fiscal_year=fiscal_year,
                period=period,
                missing_fields=missing_req,
                exclude_pages=pass1_pages,
                force_vision=is_image_only,
                report_id=existing_report_id,
            )
        except Exception:
            p2_payload, p2_meta = None, {}
        if p2_payload is not None and p2_payload.fields:
            merged_payload = merge_tier3_payloads(payload, p2_payload)
            p2_ctx = p2_meta.get('context') or {}
            merged_page_texts = {**page_texts, **(p2_ctx.get('page_texts') or {})}
            merged_pages = sorted(set(ctx.get('pages') or []) | set(p2_ctx.get('pages') or []))
            merged_ctx = {**ctx, 'pages': merged_pages, 'page_texts': merged_page_texts}
            return verify_and_persist_tier3(
                pdf_path=pdf_path,
                company=company,
                fiscal_year=fiscal_year,
                period=period,
                payload=merged_payload,
                meta={
                    **meta,
                    'context': merged_ctx,
                    'provider': f"{provider}+pass2({p2_meta.get('provider') or 'ai'})",
                    '_gap_fill_retried': True,
                    '_g4_retried': True,
                },
                existing_report_id=existing_report_id,
                period_end_date=period_end_date,
                fiscal_year_end_month=fiscal_year_end_month,
            )

    if missing_req:
        ai_cfg = get_ai_control_settings()
        if (
            ai_cfg.get('smart_vision_routing', True)
            and ai_cfg.get('multimodal_enabled', True)
            and not is_image_only
            and not meta.get('_vision_retried')
            and pdf_path
            and os.path.exists(pdf_path)
        ):
            try:
                vis_payload, vis_meta = extract_with_tier3_ai(
                    pdf_path=pdf_path,
                    symbol=company.symbol,
                    fiscal_year=fiscal_year,
                    period=period,
                    force_vision=True,
                    report_id=existing_report_id,
                )
            except Exception:
                vis_payload, vis_meta = None, {}
            if vis_payload is not None:
                return verify_and_persist_tier3(
                    pdf_path=pdf_path,
                    company=company,
                    fiscal_year=fiscal_year,
                    period=period,
                    payload=vis_payload,
                    meta={**vis_meta, '_vision_retried': True, '_g4_retried': True},
                    existing_report_id=existing_report_id,
                    period_end_date=period_end_date,
                    fiscal_year_end_month=fiscal_year_end_month,
                )
        return False, f'ai_gate_failed:missing_required({",".join(missing_req)})', None

    stored_reports = list_reports_by_symbol(company.symbol)

    derived_component = bool(pre_gate_derived_notes)
    derived_notes: List[Tuple[str, str]] = list(pre_gate_derived_notes)
    ta_v = scaled_vals.get('total_assets')
    te_v = scaled_vals.get('total_equity')
    tl_v = scaled_vals.get('total_liabilities')
    if ta_v is not None and te_v is not None and tl_v is not None and abs((te_v + tl_v) - ta_v) <= max(1e-6, 0.015 * abs(ta_v)):
        cl_v = scaled_vals.get('current_liabilities')
        ncl_v = scaled_vals.get('non_current_liabilities')
        if (cl_v is None or cl_v == 0.0) and (ncl_v is not None and ncl_v > 0.0) and tl_v > ncl_v:
            derived_cl = tl_v - ncl_v
            scaled_vals['current_liabilities'] = derived_cl
            derived_component = True
            derived_notes.append(('derived_component', f'current_liabilities derived as total_liabilities - non_current_liabilities ({derived_cl:,.2f})'))
            provenance[f'{lvl_prefix}.current_liabilities'] = ValueProvenance(
                field_name='current_liabilities',
                pdf_path=pdf_path,
                page_index=0,
                printed_page_label=None,
                source_line_text='derived:total_liabilities-non_current_liabilities',
                bbox=[],
                raw_text=str(derived_cl),
                value=derived_cl,
                unit_multiplier=mult,
                entity_level=payload.reporting_level,
                statement_type='financial_position',
                period_role=f'{payload.reporting_level.lower()}_current',
                method='derived',
                confidence=0.9,
            )
        elif (ncl_v is None or ncl_v == 0.0) and (cl_v is not None and cl_v > 0.0) and tl_v > cl_v:
            derived_ncl = tl_v - cl_v
            scaled_vals['non_current_liabilities'] = derived_ncl
            derived_component = True
            derived_notes.append(('derived_component', f'non_current_liabilities derived as total_liabilities - current_liabilities ({derived_ncl:,.2f})'))
            provenance[f'{lvl_prefix}.non_current_liabilities'] = ValueProvenance(
                field_name='non_current_liabilities',
                pdf_path=pdf_path,
                page_index=0,
                printed_page_label=None,
                source_line_text='derived:total_liabilities-current_liabilities',
                bbox=[],
                raw_text=str(derived_ncl),
                value=derived_ncl,
                unit_multiplier=mult,
                entity_level=payload.reporting_level,
                statement_type='financial_position',
                period_role=f'{payload.reporting_level.lower()}_current',
                method='derived',
                confidence=0.9,
            )

    if period in ('Q2', 'Q3', 'Q4'):
        by_yr = {
            r.period: r
            for r in stored_reports
            if r.fiscal_year == fiscal_year and r.extraction_status in ('auto_verified', 'verified')
        }
        ann_rec = by_yr.get('Annual')
        prior_map = {'Q2': ('Q1',), 'Q3': ('Q1', 'Q2'), 'Q4': ('Q1', 'Q2', 'Q3')}
        prior_qs = prior_map[period]
        if ann_rec is not None and all(q in by_yr for q in ('Q1', 'Q2', 'Q3', 'Q4') if q != period):
            for fkey, ann_attr in (('revenue', 'revenue'), ('net_profit', 'net_profit')):
                ann_val = getattr(ann_rec, ann_attr, None)
                ext_val = scaled_vals.get(fkey)
                if ann_val is None or ext_val is None:
                    continue
                other_vals = [getattr(by_yr[q], ann_attr, None) for q in ('Q1', 'Q2', 'Q3', 'Q4') if q != period]
                prior_vals = [getattr(by_yr[q], ann_attr, None) for q in prior_qs]
                if any(v is None for v in other_vals) or any(v is None for v in prior_vals):
                    continue
                raw_sum = float(ext_val) + sum(float(v) for v in other_vals if v is not None)
                tol = max(1e-6, 0.02 * abs(float(ann_val)))
                if abs(raw_sum - float(ann_val)) > tol:
                    prior_sum = sum(float(v) for v in prior_vals if v is not None)
                    standalone_val = float(ext_val) - prior_sum
                    adj_sum = standalone_val + sum(float(v) for v in other_vals if v is not None)
                    if abs(adj_sum - float(ann_val)) <= tol:
                        scaled_vals[fkey] = standalone_val
                        if fkey == 'net_profit':
                            scaled_vals['profit_for_period'] = standalone_val
                        derived_notes.append(('ytd_minus_prior_quarters', f'{fkey} adjusted from cumulative YTD ({ext_val:,.2f}) minus prior quarters ({prior_sum:,.2f}) = {standalone_val:,.2f}'))
                        provenance[f'{lvl_prefix}.{fkey}'] = ValueProvenance(
                            field_name=fkey,
                            pdf_path=pdf_path,
                            page_index=0,
                            printed_page_label=None,
                            source_line_text='derived:ytd_minus_prior_quarters',
                            bbox=[],
                            raw_text=str(standalone_val),
                            value=standalone_val,
                            unit_multiplier=mult,
                            entity_level=payload.reporting_level,
                            statement_type='comprehensive_income',
                            period_role=f'{payload.reporting_level.lower()}_current',
                            method='derived',
                            confidence=0.9,
                        )

    if derived_component:
        meta = {**meta, 'derived_component': True}

    issues, _ = run_validation_suite(
        group_current=scaled_vals if payload.reporting_level == 'Group' else {},
        group_comparative={},
        company_current=scaled_vals if payload.reporting_level == 'Company' else {},
        missing_required=missing_req,
        missing_statements=[],
        unit_multiplier=mult,
        unit_mismatch=False,
        shares_outstanding=company.quantity_issued,
        shares_breakdown=None,
        fiscal_year=fiscal_year,
        period=period,
        level=payload.reporting_level,
        months_covered=payload.period_months,
        period_column_ambiguous=False,
        provenance=provenance,
        stored_reports=stored_reports,
        fye_month=fiscal_year_end_month,
        is_financial=(profile_name in ('bank', 'finance', 'insurance') or is_investment_trust_or_holding(company)),
        latest_price=latest_px.close if latest_px else None,
    )
    blocking = [i for i in issues if i.severity == 'error']
    if blocking:
        repairable_codes = {
            'balance_sheet_imbalance',
            'unit_mismatch',
            'component_sum_mismatch',
            'gp_gt_revenue',
            'gross_profit_exceeds_revenue',
            'eps_consistency_mismatch',
        }
        first_err = blocking[0]
        if first_err.code in repairable_codes and not meta.get('_repair_retried'):
            try:
                rep_payload, rep_meta = repair_accounting_mismatch(
                    symbol=company.symbol,
                    fiscal_year=fiscal_year,
                    period=period,
                    error_code=first_err.code,
                    error_message=first_err.message,
                    current_payload=payload,
                    combined_text=combined_text,
                    is_image_only=is_image_only,
                    page_images=ctx.get('page_images'),
                    report_id=existing_report_id,
                )
            except Exception:
                rep_payload, rep_meta = None, {}
            if rep_payload is not None:
                return verify_and_persist_tier3(
                    pdf_path=pdf_path,
                    company=company,
                    fiscal_year=fiscal_year,
                    period=period,
                    payload=rep_payload,
                    meta={
                        **meta,
                        'provider': f"{provider}+repair({rep_meta.get('provider') or 'ai'})",
                        '_repair_retried': True,
                        '_g4_retried': True,
                        '_gap_fill_retried': True,
                        '_vision_retried': True,
                    },
                    existing_report_id=existing_report_id,
                    period_end_date=period_end_date,
                    fiscal_year_end_month=fiscal_year_end_month,
                )
        return False, f'ai_gate_failed:accounting_math({first_err.code}:{first_err.message})', None

    if stripped_ungrounded:
        issues.append(
            ValidationIssue(
                code='secondary_ungrounded_stripped',
                severity='warning',
                message=f'Stripped ungrounded secondary AI fields: {", ".join(stripped_ungrounded[:10])}',
            )
        )

    issues.append(
        ValidationIssue(
            code='tier3_extraction_method',
            severity='warning',
            message=f'extraction_method=ai_math_verified;provider={provider}',
        )
    )
    for note_code, note_msg in derived_notes:
        issues.append(
            ValidationIssue(
                code=note_code,
                severity='warning',
                message=note_msg,
            )
        )
    capex_v = scaled_vals.get('capex')
    ocf_v = scaled_vals.get('operating_cash_flow')
    fcf_v = (ocf_v - abs(capex_v)) if (ocf_v is not None and capex_v is not None) else None
    std_v = scaled_vals.get('short_term_debt')
    ltd_v = scaled_vals.get('long_term_debt')
    lease_v = scaled_vals.get('lease_liabilities')
    tdebt_v = scaled_vals.get('total_debt')
    if tdebt_v is None and any(x is not None for x in (std_v, ltd_v, lease_v)):
        tdebt_v = sum(x for x in (std_v, ltd_v, lease_v) if x is not None)

    payload_warnings = list(getattr(payload, 'validation_warnings', None) or [])
    for pw in payload_warnings:
        issues.append(
            ValidationIssue(
                code='ai_payload_warning',
                severity='warning',
                message=str(pw),
            )
        )
    has_payload_warnings = bool(payload_warnings)
    persisted_status = 'needs_review' if has_payload_warnings else 'valid'
    persisted_extraction_status = 'needs_review' if has_payload_warnings else 'auto_verified'

    now_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    report_payload: Dict[str, Any] = {
        'symbol': company.symbol,
        'fiscal_year': fiscal_year,
        'period': period,
        'level': payload.reporting_level,
        'units_multiplier': mult,
        'units_source': 'extracted',
        'needs_unit_confirmation': 0,
        'extraction_status': persisted_extraction_status,
        'extraction_checks_json': json.dumps([i.model_dump() for i in issues]),
        'profile_used': profile_name,
        'pdf_path': pdf_path,
        'period_end_date': period_end_date,
        'months_covered': payload.period_months,
        'fiscal_year_end_month': fiscal_year_end_month,
        'verified_at': None if has_payload_warnings else now_iso,
        'status': persisted_status,
        'revenue': scaled_vals.get('revenue'),
        'cost_of_sales': scaled_vals.get('cost_of_sales'),
        'gross_profit': scaled_vals.get('gross_profit'),
        'ebit': scaled_vals.get('ebit'),
        'interest_expense': scaled_vals.get('interest_expense'),
        'finance_income': scaled_vals.get('finance_income'),
        'profit_before_tax': scaled_vals.get('profit_before_tax'),
        'income_tax_expense': scaled_vals.get('income_tax_expense'),
        'net_profit': scaled_vals.get('net_profit'),
        'profit_attributable_to_parent': scaled_vals.get('profit_attributable_to_parent'),
        'eps': scaled_vals.get('eps_basic'),
        'net_interest_income': scaled_vals.get('net_interest_income'),
        'impairment_charges': scaled_vals.get('impairment_charges'),
        'fair_value_gains': scaled_vals.get('fair_value_gains'),
        'total_assets': scaled_vals.get('total_assets'),
        'current_assets': scaled_vals.get('current_assets'),
        'cash_at_end': scaled_vals.get('cash_at_end'),
        'inventories': scaled_vals.get('inventories'),
        'trade_receivables': scaled_vals.get('trade_receivables'),
        'total_equity': scaled_vals.get('total_equity'),
        'equity_attributable_to_parent': scaled_vals.get('equity_attributable_to_parent'),
        'non_controlling_interest': scaled_vals.get('non_controlling_interest'),
        'retained_earnings': scaled_vals.get('retained_earnings'),
        'stated_capital': scaled_vals.get('stated_capital'),
        'total_liabilities': scaled_vals.get('total_liabilities'),
        'current_liabilities': scaled_vals.get('current_liabilities'),
        'non_current_liabilities': scaled_vals.get('non_current_liabilities'),
        'short_term_debt': std_v,
        'long_term_debt': ltd_v,
        'lease_liabilities': lease_v,
        'total_debt': tdebt_v,
        'operating_cash_flow': ocf_v,
        'investing_cash_flow': scaled_vals.get('investing_cash_flow'),
        'financing_cash_flow': scaled_vals.get('financing_cash_flow'),
        'capex': capex_v,
        'free_cash_flow': fcf_v,
        'depreciation_amortization': scaled_vals.get('depreciation_amortization'),
        'dividends_paid': scaled_vals.get('dividends_paid'),
        'shares_outstanding': company.quantity_issued,
    }
    saved, _ = upsert_report(report_payload)
    try:
        replace_report_provenance(saved.id, [pv.model_dump() for pv in provenance.values()])
    except Exception:
        pass
    supersede_stale_sibling_reports(
        keep_report_id=saved.id,
        symbol=company.symbol,
        fiscal_year=fiscal_year,
        period=period,
        pdf_path=pdf_path,
    )
    # Keep download_items.extraction_status aligned with verified reports
    try:
        norm_pdf = str(Path(pdf_path).resolve()).lower()
        rows = db.execute(
            "SELECT id, target_path FROM download_items WHERE target_path IS NOT NULL AND TRIM(target_path) != ''"
        ).fetchall()
        matched_ids = [
            r['id'] for r in rows
            if str(Path(r['target_path']).resolve()).lower() == norm_pdf
        ]
        if matched_ids:
            for mid in matched_ids:
                db.execute(
                    "UPDATE download_items SET extraction_status = ? WHERE id = ?",
                    (persisted_extraction_status, mid),
                )
            db.commit()
    except Exception:
        pass
    if has_payload_warnings:
        return False, f"needs_review:ai_payload_warning({payload_warnings[0]})", saved.id
    return True, f'auto_verified({provider})', saved.id
