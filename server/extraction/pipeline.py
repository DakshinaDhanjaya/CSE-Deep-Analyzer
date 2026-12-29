import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import pymupdf

logger = logging.getLogger(__name__)
from ..db.companies import list_related_share_classes, set_company_fiscal_year_end_month
from ..db.label_review import get_active_learned_aliases_for_context, increment_layout_reuse, upsert_layout_memory
from ..db.prices import get_latest_price
from ..db.provenance import replace_report_provenance
from ..db.reports import list_reports_by_symbol, supersede_stale_sibling_reports, upsert_report
from ..db.unit_audit import insert_unit_audit
from ..db.unmapped_labels import clear_unmapped_labels_for_report, replace_unmapped_labels_for_report
from ..models import CompanyRecord, PriceBar, ReportRecord
from ..services.layout_memory import compute_fingerprint_hash, compute_statement_tokens, match_layout_memory
from ..services.recompute import recompute_all_scores
from ..services.validators import check_implausible_period
from .aliases import (
    _match_row_to_spec,
    apply_learned_and_layout_mappings,
    collect_unmapped_rows,
    load_alias_profile,
    map_rows_to_fields,
    normalize_label,
    select_profile_for_sector,
)
from .classify import classify_pdf
from .columns import resolve_columns
from .locate import locate_statements
from .tier2_fallback import extract_rows_with_pdfplumber
from .models import (
    ColumnSpec,
    ExtractionResult,
    LocatedStatements,
    TableRow,
    ValidationIssue,
    ValueProvenance,
)
from .period import (
    derive_fiscal_period,
    detect_fiscal_year_end_month,
    detect_months_covered_in_header,
    parse_period_end_date,
)
from .table_extract import extract_statement_page_rows
from .units import detect_pdf_header_unit, verify_units_with_anchors
from .validate import run_validation_suite

PER_SHARE_FIELDS = {'eps_basic', 'eps_diluted', 'dividends_per_share', 'dps', 'nav_per_share'}


def resolve_total_company_shares(
    company: Optional[CompanyRecord],
    related_companies: Optional[List[CompanyRecord]] = None,
    latest_prices_by_symbol: Optional[Dict[str, Optional[float]]] = None,
    fallback_last_price: Optional[float] = None,
) -> Tuple[Optional[float], Dict[str, float]]:
    if company is None and not related_companies:
        return None, {}
    classes: List[CompanyRecord] = []
    seen: set[str] = set()
    for c in ([company] if company else []) + (related_companies or []):
        if c is not None and c.symbol not in seen:
            seen.add(c.symbol)
            classes.append(c)

    breakdown: Dict[str, float] = {}
    price_map = latest_prices_by_symbol or {}
    for c in classes:
        if c.quantity_issued is not None and c.quantity_issued > 0:
            breakdown[c.symbol] = float(c.quantity_issued)
        else:
            lp = price_map.get(c.symbol)
            if lp is None and company is not None and c.symbol == company.symbol:
                lp = fallback_last_price
            if c.market_cap is not None and c.market_cap > 0 and lp is not None and lp > 0:
                breakdown[c.symbol] = float(c.market_cap) / float(lp)

    if not breakdown:
        return None, {}
    return sum(breakdown.values()), breakdown


def _extract_statement_with_resolved_cols(
    pdf_path: str,
    page_indices: List[int],
    statement_type: str,
    is_annual_filing: bool = False,
) -> Tuple[List[TableRow], Dict[int, List[ColumnSpec]]]:
    all_rows: List[TableRow] = []
    cols_by_page: Dict[int, List[ColumnSpec]] = {}
    fallback_cols: List[ColumnSpec] = []

    for pidx in page_indices:
        p_rows, p_cols = extract_statement_page_rows(pdf_path, [pidx], statement_type)
        resolved_cols = resolve_columns(
            pdf_path,
            pidx,
            p_cols,
            statement_type=statement_type,
            is_annual_filing=is_annual_filing,
        )
        if fallback_cols and all(c.entity_level == 'Unknown' for c in resolved_cols):
            if len(resolved_cols) == len(fallback_cols):
                resolved_cols = [
                    c.model_copy(
                        update={
                            'entity_level': fc.entity_level,
                            'period_role': fc.period_role,
                            'year': fc.year,
                            'month': fc.month,
                            'months_covered': fc.months_covered,
                        }
                    )
                    for c, fc in zip(resolved_cols, fallback_cols)
                ]
        elif resolved_cols and any(c.entity_level != 'Unknown' for c in resolved_cols):
            fallback_cols = resolved_cols
        cols_by_page[pidx] = resolved_cols
        all_rows.extend(p_rows)

    return all_rows, cols_by_page


def _pick_cell_for_role(
    row: TableRow,
    cols_by_page: Dict[int, List[ColumnSpec]],
    entity_level: str,
    period_role: str,
):
    page_cols = cols_by_page.get(row.page_index, [])
    target_col: Optional[ColumnSpec] = None
    for c in page_cols:
        if c.entity_level == entity_level and c.period_role == period_role:
            target_col = c
            break
    if target_col is None and entity_level == 'Group':
        unknown_cols = [c for c in page_cols if c.entity_level == 'Unknown' and c.period_role == period_role]
        if len(unknown_cols) == 1 and (
            len(page_cols) <= 2 or not any(c.entity_level in ('Group', 'Company') for c in page_cols)
        ):
            target_col = unknown_cols[0]
    if target_col is None:
        return None
    for cell in row.cells:
        if cell.col_index == target_col.col_index:
            return cell
    return None


def _fallback_extract_line_from_pages(
    pdf_path: str,
    page_indices: List[int],
    patterns: List[str],
    *,
    is_eps: bool = False,
) -> Optional[Tuple[int, float, str]]:
    if not page_indices:
        return None
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return None
    try:
        for pidx in page_indices:
            if pidx < 0 or pidx >= len(doc):
                continue
            txt = doc[pidx].get_text('text') or ''
            for raw_line in txt.splitlines():
                line = re.sub(r'\s+', ' ', raw_line).strip()
                low = line.lower()
                if not any(p in low for p in patterns):
                    continue
                if is_eps and ('annualised' in low or 'annualized' in low or 'dividend' in low or 'market' in low):
                    continue
                nums = re.findall(r'\(?-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?', line)
                for tok in nums:
                    clean = tok.strip()
                    neg = clean.startswith('(') and clean.endswith(')')
                    raw_num = clean.strip('()').replace(',', '')
                    try:
                        val = float(raw_num)
                    except ValueError:
                        continue
                    if neg:
                        val = -abs(val)
                    if is_eps and abs(val) > 5000:
                        continue
                    if not is_eps and abs(val) < 10:
                        continue
                    return pidx, val, line
    finally:
        doc.close()
    return None


def _apply_derived_subtotals(
    scaled_dict: Dict[str, Optional[float]],
    provenance_map: Dict[str, ValueProvenance],
    entity_lbl: str,
    role: str,
    pdf_path: str,
) -> None:
    if scaled_dict.get('total_assets') is None:
        ca = scaled_dict.get('current_assets')
        nca = scaled_dict.get('non_current_assets')
        if ca is not None and nca is not None:
            val = round(float(ca) + float(nca), 2)
            scaled_dict['total_assets'] = val
            provenance_map[f'{entity_lbl.lower()}.{role}.total_assets'] = ValueProvenance(
                field_name='total_assets',
                value=val,
                raw_text='derived(current_assets + non_current_assets)',
                pdf_path=pdf_path,
                page_index=1,
                source_line_text='Derived: current_assets + non_current_assets',
                method='derived',
                confidence=0.85,
                statement_type='financial_position',
                period_role=f'{entity_lbl.lower()}_{role}',
            )
    if scaled_dict.get('total_liabilities') is None:
        cl = scaled_dict.get('current_liabilities')
        ncl = scaled_dict.get('non_current_liabilities')
        if cl is not None and ncl is not None:
            val = round(float(cl) + float(ncl), 2)
            scaled_dict['total_liabilities'] = val
            provenance_map[f'{entity_lbl.lower()}.{role}.total_liabilities'] = ValueProvenance(
                field_name='total_liabilities',
                value=val,
                raw_text='derived(current_liabilities + non_current_liabilities)',
                pdf_path=pdf_path,
                page_index=1,
                source_line_text='Derived: current_liabilities + non_current_liabilities',
                method='derived',
                confidence=0.85,
                statement_type='financial_position',
                period_role=f'{entity_lbl.lower()}_{role}',
            )
        else:
            ta = scaled_dict.get('total_assets')
            te = scaled_dict.get('total_equity')
            if ta is not None and te is not None and float(ta) > 0.0 and float(ta) >= float(te):
                val = round(float(ta) - float(te), 2)
                scaled_dict['total_liabilities'] = val
                provenance_map[f'{entity_lbl.lower()}.{role}.total_liabilities'] = ValueProvenance(
                    field_name='total_liabilities',
                    value=val,
                    raw_text='derived(total_assets - total_equity)',
                    pdf_path=pdf_path,
                    page_index=1,
                    source_line_text='Derived: total_assets - total_equity',
                    method='derived',
                    confidence=0.85,
                    statement_type='financial_position',
                    period_role=f'{entity_lbl.lower()}_{role}',
                )
    if scaled_dict.get('total_equity') is not None:
        ta = scaled_dict.get('total_assets')
        tl = scaled_dict.get('total_liabilities')
        te = scaled_dict.get('total_equity')
        fp_nci = scaled_dict.get('non_controlling_interest')
        if (
            ta is not None
            and tl is not None
            and te is not None
            and fp_nci is not None
            and float(ta) > 0.0
            and abs(float(ta) - (float(te) + float(tl))) > max(1.0, 0.005 * float(ta))
            and abs(float(ta) - (float(te) + float(fp_nci) + float(tl))) <= max(1.0, 0.005 * float(ta))
        ):
            val = round(float(te) + float(fp_nci), 2)
            scaled_dict['total_equity'] = val
            provenance_map[f'{entity_lbl.lower()}.{role}.total_equity'] = ValueProvenance(
                field_name='total_equity',
                value=val,
                raw_text='derived(parent_equity + non_controlling_interest)',
                pdf_path=pdf_path,
                page_index=1,
                source_line_text='Derived: parent_equity + non_controlling_interest',
                method='derived',
                confidence=0.85,
                statement_type='financial_position',
                period_role=f'{entity_lbl.lower()}_{role}',
            )
    if scaled_dict.get('total_equity') is None:
        ta = scaled_dict.get('total_assets')
        tl = scaled_dict.get('total_liabilities')
        if ta is not None and tl is not None and float(ta) > 0.0:
            val = round(float(ta) - float(tl), 2)
            scaled_dict['total_equity'] = val
            provenance_map[f'{entity_lbl.lower()}.{role}.total_equity'] = ValueProvenance(
                field_name='total_equity',
                value=val,
                raw_text='derived(total_assets - total_liabilities)',
                pdf_path=pdf_path,
                page_index=1,
                source_line_text='Derived: total_assets - total_liabilities',
                method='derived',
                confidence=0.85,
                statement_type='financial_position',
                period_role=f'{entity_lbl.lower()}_{role}',
            )
    if scaled_dict.get('operating_profit') is None:
        pbt = scaled_dict.get('profit_before_tax')
        fc = scaled_dict.get('interest_expense')
        if pbt is not None and fc is not None:
            val = round(float(pbt) + abs(float(fc)), 2)
            scaled_dict['operating_profit'] = val
            provenance_map[f'{entity_lbl.lower()}.{role}.operating_profit'] = ValueProvenance(
                field_name='operating_profit',
                value=val,
                raw_text='derived(profit_before_tax + abs(interest_expense))',
                pdf_path=pdf_path,
                page_index=1,
                source_line_text='Derived: profit_before_tax + abs(finance_cost)',
                method='derived',
                confidence=0.85,
                statement_type='comprehensive_income',
                period_role=f'{entity_lbl.lower()}_{role}',
            )


def _sum_split_depreciation(
    cf_rows: List[TableRow],
    cf_cols: Dict[int, List[ColumnSpec]],
    entity_lbl: str,
    role: str,
    mult: int,
    target_scaled: Dict[str, Optional[float]],
) -> None:
    if target_scaled.get('depreciation_amortization') is None:
        return
    dep_sum = 0.0
    hits = 0
    seen_labels: set[str] = set()
    for row in cf_rows:
        if row.section not in ('operating', 'cash_breakdown', None):
            continue
        low = row.label.lower()
        if not any(k in low for k in ('depreciation', 'amortisation', 'amortization')):
            continue
        if any(k in low for k in ('profit', 'gain', 'loss', 'disposal', 'reversal', 'impairment')):
            continue
        norm_l = normalize_label(row.label)
        if norm_l in seen_labels:
            continue
        cell = _pick_cell_for_role(row, cf_cols, entity_lbl, role)
        if cell is not None and cell.value is not None:
            seen_labels.add(norm_l)
            dep_sum += abs(float(cell.value)) * float(mult)
            hits += 1
    if hits > 1:
        target_scaled['depreciation_amortization'] = round(dep_sum, 2)


def _scale_value(val: Optional[float], field_name: str, mult: int) -> Optional[float]:
    if val is None:
        return None
    if field_name in PER_SHARE_FIELDS:
        return val
    return val * float(mult)


def _is_ocr_garbled_text(text: str) -> bool:
    tokens = [t for t in re.split(r'\s+', text or '') if t]
    if len(tokens) < 20:
        return False
    garbled = 0
    for tok in tokens:
        if any(ch in tok for ch in ('{', '}', '~', '¦', '§', '¤')):
            garbled += 1
            continue
        if re.search(r'[A-Za-z]\?[A-Za-z0-9]|[0-9]\?[0-9]', tok):
            garbled += 1
            continue
        if re.search(r'\d+[A-Za-z]+\d+|\d{2,}[,.]\d+[A-Za-z]', tok):
            garbled += 1
            continue
    return garbled >= 4 and (garbled / len(tokens)) >= 0.02


def _read_pages_text(pdf_path: str, page_indices: List[int]) -> str:
    if not page_indices:
        return ''
    doc = pymupdf.open(pdf_path)
    try:
        chunks = []
        for idx in page_indices:
            if 1 <= idx <= len(doc):
                chunks.append(doc[idx - 1].get_text('text') or '')
        return '\n'.join(chunks)
    finally:
        doc.close()


def _infer_fiscal_year(
    cols_by_stmt: Dict[str, Dict[int, List[ColumnSpec]]],
    hint: Optional[int],
) -> Optional[int]:
    if hint is not None:
        return hint
    years: List[int] = []
    for cols_map in cols_by_stmt.values():
        for cols in cols_map.values():
            for c in cols:
                if c.period_role == 'current' and c.year is not None:
                    years.append(c.year)
    return max(years) if years else None


def extract_pdf(
    pdf_path: str,
    *,
    company: Optional[CompanyRecord] = None,
    prices: Optional[List[PriceBar]] = None,
    symbol: Optional[str] = None,
    fiscal_year_hint: Optional[int] = None,
    period_hint: Optional[str] = None,
    stored_reports: Optional[List[ReportRecord]] = None,
    related_companies: Optional[List[CompanyRecord]] = None,
    latest_prices_by_symbol: Optional[Dict[str, Optional[float]]] = None,
    ablate_fields: Optional[Sequence[str]] = None,
    extra_learned_aliases: Optional[List[Dict[str, Any]]] = None,
) -> ExtractionResult:
    classification = classify_pdf(pdf_path)
    profile_used = select_profile_for_sector(company.sector if company else None)
    eff_symbol = symbol or (company.symbol if company else None)
    is_annual_filing = (period_hint or '').strip().lower() == 'annual'

    if not classification.has_text_layer:
        issue = ValidationIssue(
            code='scanned_pdf_unsupported',
            message='PDF has no usable text layer; OCR is disabled in Phase 2',
        )
        return ExtractionResult(
            pdf_path=pdf_path,
            symbol=eff_symbol,
            classification=classification,
            located=LocatedStatements(),
            profile_used=profile_used,
            fiscal_year=fiscal_year_hint,
            period=period_hint,
            validation_issues=[issue],
            extraction_status='needs_review',
        )

    located = locate_statements(pdf_path, period_hint=period_hint)
    missing_statements: List[str] = []
    if not located.financial_position:
        missing_statements.append('financial_position')
    if not located.comprehensive_income:
        missing_statements.append('comprehensive_income')
    if not located.cash_flows:
        missing_statements.append('cash_flows')

    fp_rows, fp_cols = _extract_statement_with_resolved_cols(
        pdf_path, located.financial_position, 'financial_position', is_annual_filing=is_annual_filing
    )
    inc_rows, inc_cols = _extract_statement_with_resolved_cols(
        pdf_path, located.comprehensive_income, 'comprehensive_income', is_annual_filing=is_annual_filing
    )
    cf_rows, cf_cols = _extract_statement_with_resolved_cols(
        pdf_path, located.cash_flows, 'cash_flows', is_annual_filing=is_annual_filing
    )

    total_resolved_cols = sum(
        len(cols)
        for cols_map in (fp_cols, inc_cols, cf_cols)
        for cols in cols_map.values()
    )
    inc_resolved_cols = sum(len(cols) for cols in inc_cols.values())
    if total_resolved_cols == 0 or inc_resolved_cols == 0:
        probe_pages = sorted(set(located.financial_position + located.comprehensive_income + located.cash_flows))
        if probe_pages and _is_ocr_garbled_text(_read_pages_text(pdf_path, probe_pages)):
            issue = ValidationIssue(
                code='scanned_pdf_unsupported',
                message='PDF text layer is OCR-garbled; no reliable statement columns could be extracted',
            )
            return ExtractionResult(
                pdf_path=pdf_path,
                symbol=eff_symbol,
                classification=classification,
                located=located,
                profile_used=profile_used,
                fiscal_year=fiscal_year_hint,
                period=period_hint,
                validation_issues=[issue],
                extraction_status='needs_review',
            )

    cols_by_stmt = {
        'financial_position': fp_cols,
        'comprehensive_income': inc_cols,
        'cash_flows': cf_cols,
    }
    rows_by_stmt = {
        'financial_position': fp_rows,
        'comprehensive_income': inc_rows,
        'cash_flows': cf_rows,
    }

    has_group = any(
        c.entity_level == 'Group'
        for cols_map in cols_by_stmt.values()
        for cols in cols_map.values()
        for c in cols
    )
    has_company = any(
        c.entity_level == 'Company'
        for cols_map in cols_by_stmt.values()
        for cols in cols_map.values()
        for c in cols
    )
    level_pref: str = 'Group' if has_group else 'Company'
    allow_unknown_entity = not (has_group and has_company)

    matched, missing_required = map_rows_to_fields(rows_by_stmt, profile_used)
    learned_aliases = get_active_learned_aliases_for_context(
        symbol=eff_symbol,
        profile_name=profile_used,
    )
    if extra_learned_aliases:
        learned_aliases = list(extra_learned_aliases) + learned_aliases
    layout_matches: Dict[str, Tuple[Dict[str, Any], float]] = {}
    for stmt_key, stmt_rows in rows_by_stmt.items():
        lm_hit = match_layout_memory(symbol=eff_symbol, statement_type=stmt_key, rows=stmt_rows)
        if lm_hit is not None:
            layout_matches[stmt_key] = lm_hit
    matched, missing_required, method_by_field, ignored_keys, reused_layout_ids = apply_learned_and_layout_mappings(
        rows_by_stmt,
        profile_used,
        matched,
        learned_aliases=learned_aliases,
        layout_matches=layout_matches,
    )
    layout_snapshot: Dict[str, Dict[str, Any]] = {}
    for stmt_key, stmt_rows in rows_by_stmt.items():
        tokens = compute_statement_tokens(stmt_rows)
        if len(tokens) < 3:
            continue
        stmt_mappings = [
            {
                'field_name': fname,
                'normalized_label': normalize_label(r.label),
                'section': r.section,
            }
            for fname, (r, sp, _) in matched.items()
            if str(sp.get('statement', '')) == stmt_key
        ]
        if stmt_mappings:
            layout_snapshot[stmt_key] = {
                'fingerprint_hash': compute_fingerprint_hash(tokens),
                'labels': tokens,
                'mappings': stmt_mappings,
            }

    group_cur_raw: Dict[str, Optional[float]] = {}
    group_comp_raw: Dict[str, Optional[float]] = {}
    group_cum_raw: Dict[str, Optional[float]] = {}
    company_cur_raw: Dict[str, Optional[float]] = {}
    company_comp_raw: Dict[str, Optional[float]] = {}
    provenance_raw: Dict[str, ValueProvenance] = {}

    for field_name, (row, spec, conf) in matched.items():
        stmt_type = str(spec.get('statement', ''))
        stmt_cols = cols_by_stmt.get(stmt_type, {})
        use_abs = bool(spec.get('abs_value'))

        for entity_lbl, role, target_dict in (
            ('Group', 'current', group_cur_raw),
            ('Group', 'comparative', group_comp_raw),
            ('Group', 'cumulative_current', group_cum_raw),
            ('Company', 'current', company_cur_raw),
            ('Company', 'comparative', company_comp_raw),
        ):
            picked_row = row
            cell = _pick_cell_for_role(picked_row, stmt_cols, entity_lbl, role)
            if cell is None and len(stmt_cols) > 1:
                for alt_row in rows_by_stmt.get(stmt_type, []):
                    if alt_row.page_index == picked_row.page_index:
                        continue
                    alt_cell = _pick_cell_for_role(alt_row, stmt_cols, entity_lbl, role)
                    if alt_cell is not None and _match_row_to_spec(alt_row, stmt_type, spec, field_name=field_name) is not None:
                        picked_row = alt_row
                        cell = alt_cell
                        break
            if cell is None:
                continue
            val = abs(cell.value) if (use_abs and cell.value is not None) else cell.value
            target_dict[field_name] = val
            if role in ('current', 'comparative'):
                prov_key = f'{entity_lbl.lower()}.{role}.{field_name}'
                provenance_raw[prov_key] = ValueProvenance(
                    field_name=field_name,
                    value=val,
                    raw_text=cell.text,
                    pdf_path=pdf_path,
                    page_index=picked_row.page_index,
                    printed_page_label=picked_row.printed_page_label,
                    source_line_text=picked_row.source_line_text,
                    bbox=cell.bbox,
                    method=method_by_field.get(field_name, 'rule'),
                    confidence=conf,
                    statement_type=stmt_type,
                    section_name=picked_row.section,
                    period_role=f'{entity_lbl.lower()}_{role}',
                )

    cum_months_covered: Optional[int] = None
    for cols in inc_cols.values():
        for c in cols:
            if c.entity_level == level_pref and c.period_role == 'cumulative_current' and c.months_covered:
                cum_months_covered = c.months_covered
                break

    if located.cumulative_income and not group_cum_raw:
        cum_rows, cum_cols = _extract_statement_with_resolved_cols(
            pdf_path, located.cumulative_income, 'comprehensive_income', is_annual_filing=True
        )
        cum_matched, _ = map_rows_to_fields({'comprehensive_income': cum_rows}, profile_used)
        for field_name, (row, spec, _conf) in cum_matched.items():
            if spec.get('statement') != 'comprehensive_income':
                continue
            cell = _pick_cell_for_role(row, cum_cols, level_pref, 'current')
            if cell is not None:
                group_cum_raw[field_name] = cell.value
        for cols in cum_cols.values():
            for c in cols:
                if c.entity_level == level_pref and c.period_role == 'current' and c.months_covered:
                    cum_months_covered = c.months_covered
                    break

    stmt_pages = sorted(
        set(located.financial_position + located.comprehensive_income + located.cash_flows)
    )
    header_mult, header_label = detect_pdf_header_unit(
        pdf_path,
        stmt_pages,
        statement_pages={
            'financial_position': located.financial_position,
            'comprehensive_income': located.comprehensive_income,
            'cash_flows': located.cash_flows,
        },
    )

    fp_text = _read_pages_text(pdf_path, located.financial_position)
    inc_text = _read_pages_text(pdf_path, located.comprehensive_income)
    cf_text = _read_pages_text(pdf_path, located.cash_flows)
    notes_hint_pages = list(range(max(stmt_pages) + 1, max(stmt_pages) + 4)) if stmt_pages else []
    notes_text = _read_pages_text(pdf_path, notes_hint_pages)

    inferred_year = _infer_fiscal_year(cols_by_stmt, fiscal_year_hint)
    cur_inc_col = next(
        (
            c
            for cols in inc_cols.values()
            for c in cols
            if c.entity_level == level_pref and c.period_role == 'current'
        ),
        None,
    )
    if cur_inc_col is None:
        cur_inc_col = next(
            (
                c
                for cols in inc_cols.values()
                for c in cols
                if c.entity_level == 'Unknown' and c.period_role == 'current'
            ),
            None,
        )
    if cur_inc_col is None:
        cur_inc_col = next(
            (
                c
                for cols in inc_cols.values()
                for c in cols
                if c.period_role == 'current'
            ),
            None,
        )
    col_cal_year = (
        cur_inc_col.year
        if cur_inc_col and cur_inc_col.year is not None
        else _infer_fiscal_year(cols_by_stmt, None)
    )
    cal_fallback_year = col_cal_year if col_cal_year is not None else inferred_year
    explicit_period_end = (
        (parse_period_end_date(cur_inc_col.header_text, fallback_year=None) if cur_inc_col else None)
        or parse_period_end_date(inc_text, fallback_year=None)
    )
    period_end_date = (
        explicit_period_end
        or (parse_period_end_date(cur_inc_col.header_text, fallback_year=cal_fallback_year) if cur_inc_col else None)
        or parse_period_end_date(inc_text, fallback_year=cal_fallback_year)
        or parse_period_end_date(fp_text, fallback_year=cal_fallback_year)
        or parse_period_end_date(cf_text, fallback_year=cal_fallback_year)
    )
    if (
        explicit_period_end is None
        and col_cal_year is None
        and fiscal_year_hint is not None
        and period_end_date is not None
    ):
        hint_fye = company.fiscal_year_end_month if company else None
        if hint_fye is not None and hint_fye != 12:
            parts = period_end_date.split('-')
            if len(parts) == 3 and int(parts[0]) == fiscal_year_hint and int(parts[1]) > hint_fye:
                period_end_date = f'{fiscal_year_hint - 1}-{parts[1]}-{parts[2]}'

    inc_col_months: Optional[int] = (
        cur_inc_col.months_covered
        if cur_inc_col is not None and cur_inc_col.months_covered
        else None
    )
    if inc_col_months is None:
        for cols in inc_cols.values():
            for c in cols:
                if c.entity_level in (level_pref, 'Unknown') and c.period_role == 'current' and c.months_covered:
                    inc_col_months = c.months_covered
                    break
            if inc_col_months is not None:
                break

    eff_months = inc_col_months or detect_months_covered_in_header(inc_text, is_annual_filing=is_annual_filing)
    if is_annual_filing:
        eff_months = 12

    flat_fp_cols = [c for cols in fp_cols.values() for c in cols if c.entity_level == level_pref]
    if not flat_fp_cols:
        flat_fp_cols = [c for cols in fp_cols.values() for c in cols if c.entity_level == 'Unknown']
    period_end_month = int(period_end_date.split('-')[1]) if period_end_date else None
    fye_month = detect_fiscal_year_end_month(
        fp_columns=flat_fp_cols,
        fp_text=fp_text,
        notes_text=notes_text,
        is_annual_filing=is_annual_filing,
        period_end_month=period_end_month,
        company_fye_month=company.fiscal_year_end_month if company else None,
    )

    if cum_months_covered is not None and not is_annual_filing and fye_month is not None and period_end_month is not None:
        cum_col = next(
            (
                c
                for cols in inc_cols.values()
                for c in cols
                if c.entity_level == level_pref and c.period_role == 'cumulative_current'
            ),
            None,
        )
        if cum_col is not None:
            ht_l = cum_col.header_text.lower()
            if not any(k in ht_l for k in ('six months', '6 months', 'half year', 'nine months', '9 months', 'twelve months', '12 months')):
                cum_months_covered = ((period_end_month - fye_month) % 12) or 12

    derived_fy, derived_period = derive_fiscal_period(
        period_end_date, eff_months, fye_month, is_annual_filing=is_annual_filing
    )
    fiscal_year = derived_fy or inferred_year
    period = derived_period or period_hint or 'Annual'

    period_column_ambiguous = False
    if not is_annual_filing and period in ('Q2', 'Q3', 'Q4'):
        if inc_col_months != 3:
            period_column_ambiguous = True

    last_price = prices[-1].close if prices else None
    shares_ref, shares_breakdown = resolve_total_company_shares(
        company=company,
        related_companies=related_companies,
        latest_prices_by_symbol=latest_prices_by_symbol,
        fallback_last_price=last_price,
    )

    ref_raw = group_cur_raw if level_pref == 'Group' else company_cur_raw
    ref_profit = ref_raw.get('profit_attributable_owners')
    if ref_profit is None:
        ref_profit = ref_raw.get('profit_for_period')

    prior_assets: Optional[float] = None
    if stored_reports:
        for sr in sorted(stored_reports, key=lambda x: (x.fiscal_year, x.period == 'Annual'), reverse=True):
            if sr.total_assets is not None and sr.total_assets > 0 and sr.extraction_status == 'auto_verified':
                prior_assets = float(sr.total_assets)
                break

    eff_mult, unit_source, _anchor, unit_mismatch = verify_units_with_anchors(
        header_multiplier=header_mult,
        header_label=header_label,
        net_profit=ref_profit,
        total_equity=ref_raw.get('total_equity'),
        total_assets=ref_raw.get('total_assets'),
        eps=ref_raw.get('eps_basic'),
        shares_outstanding=shares_ref,
        quantity_issued=shares_ref,
        market_cap=company.market_cap if company else None,
        last_price=last_price,
        prior_total_assets=prior_assets,
    )

    mult = int(eff_mult or 1)
    group_cur = {k: _scale_value(v, k, mult) for k, v in group_cur_raw.items()}
    group_comp = {k: _scale_value(v, k, mult) for k, v in group_comp_raw.items()}
    group_cum = {k: _scale_value(v, k, mult) for k, v in group_cum_raw.items()}
    company_cur = {k: _scale_value(v, k, mult) for k, v in company_cur_raw.items()}
    company_comp = {k: _scale_value(v, k, mult) for k, v in company_comp_raw.items()}

    for target_scaled, target_raw, role_prefix in (
        (group_cur, group_cur_raw, 'group.current'),
        (group_comp, group_comp_raw, 'group.comparative'),
        (company_cur, company_cur_raw, 'company.current'),
        (company_comp, company_comp_raw, 'company.comparative'),
    ):
        if target_scaled.get('total_liabilities') is None:
            ta_v = target_scaled.get('total_assets')
            teal_v = target_scaled.get('total_equity_and_liabilities')
            te_v = target_scaled.get('total_equity')
            if ta_v is not None and teal_v is not None and te_v is not None and abs(ta_v - teal_v) <= max(2.5 * mult, 0.005 * abs(ta_v)):
                derived_liab = teal_v - te_v
                target_scaled['total_liabilities'] = derived_liab
                target_raw['total_liabilities'] = derived_liab / mult
                if role_prefix == 'group.current' and 'total_liabilities' in missing_required:
                    missing_required.remove('total_liabilities')
                ref_prov = provenance_raw.get(f'{role_prefix}.total_equity_and_liabilities')
                if ref_prov is not None:
                    provenance_raw[f'{role_prefix}.total_liabilities'] = ref_prov.model_copy(
                        update={
                            'field_name': 'total_liabilities',
                            'value': derived_liab / mult,
                            'raw_text': 'derived(total_equity_and_liabilities - total_equity)',
                        }
                    )

    if eff_months in (3, 6, 9, 12):
        for target_scaled, target_raw, ent_lvl in (
            (group_cur, group_cur_raw, 'Group'),
            (company_cur, company_cur_raw, 'Company'),
        ):
            if target_scaled.get('eps_basic') is not None:
                continue
            for inc_row in inc_rows:
                lbl_l = inc_row.label.lower()
                if ('annualised' in lbl_l or 'annualized' in lbl_l) and 'basic' in lbl_l and 'earnings per share' in lbl_l:
                    cell = _pick_cell_for_role(inc_row, inc_cols, ent_lvl, 'current')
                    if cell is None and allow_unknown_entity:
                        cell = _pick_cell_for_role(inc_row, inc_cols, 'Unknown', 'current')
                    if cell is not None and cell.value is not None:
                        deann = round(float(cell.value) * (float(eff_months) / 12.0), 4)
                        target_scaled['eps_basic'] = deann
                        target_raw['eps_basic'] = deann
                        if ent_lvl == level_pref and 'eps_basic' in missing_required:
                            missing_required.remove('eps_basic')
                        provenance_raw[f'{ent_lvl.lower()}.current.eps_basic'] = ValueProvenance(
                            field_name='eps_basic',
                            pdf_path=pdf_path,
                            page_index=inc_row.page_index,
                            printed_page_label=None,
                            source_line_text=inc_row.source_line_text,
                            bbox=cell.bbox,
                            raw_text=f'deannualised({cell.text} * {eff_months}/12)',
                            value=deann,
                            unit_multiplier=1,
                            entity_level=ent_lvl,
                            statement_type='comprehensive_income',
                            period_role='current',
                            method='rule',
                            confidence=0.9,
                        )
                        break

    scaled_provenance: Dict[str, ValueProvenance] = {}
    for pk, pv in provenance_raw.items():
        scaled_provenance[pk] = pv.model_copy(
            update={'value': _scale_value(pv.value, pv.field_name, mult)}
        )

    _apply_derived_subtotals(group_cur, scaled_provenance, 'Group', 'current', pdf_path)
    _apply_derived_subtotals(company_cur, scaled_provenance, 'Company', 'current', pdf_path)
    _apply_derived_subtotals(group_comp, scaled_provenance, 'Group', 'comparative', pdf_path)
    _sum_split_depreciation(cf_rows, cf_cols, 'Group', 'current', mult, group_cur)
    _sum_split_depreciation(cf_rows, cf_cols, 'Company', 'current', mult, company_cur)

    for target_scaled, target_raw, ent_lvl in (
        (group_cur, group_cur_raw, 'Group'),
        (company_cur, company_cur_raw, 'Company'),
    ):
        if target_scaled.get('total_equity') is None and target_scaled.get('equity_attributable_to_parent') is not None:
            parent_eq_v = target_scaled['equity_attributable_to_parent']
            nci_v = target_scaled.get('non_controlling_interest')
            ta_v = target_scaled.get('total_assets')
            tl_v = target_scaled.get('total_liabilities')
            derived_eq: Optional[float] = None
            if nci_v is not None:
                derived_eq = parent_eq_v + nci_v
            elif ta_v is not None and tl_v is not None and abs((ta_v - tl_v) - parent_eq_v) <= max(2.5 * mult, 0.005 * abs(ta_v)):
                derived_eq = parent_eq_v
            if derived_eq is not None:
                target_scaled['total_equity'] = derived_eq
                target_raw['total_equity'] = derived_eq / mult
                if ent_lvl == level_pref and 'total_equity' in missing_required:
                    missing_required.remove('total_equity')

    profile_req = list(load_alias_profile(profile_used).get('required_fields', []))
    primary = group_cur if level_pref == 'Group' else company_cur
    primary_raw = group_cur_raw if level_pref == 'Group' else company_cur_raw
    other_cur = company_cur if level_pref == 'Group' else group_cur
    other_raw = company_cur_raw if level_pref == 'Group' else group_cur_raw
    primary_req_hits = sum(1 for f in profile_req if primary.get(f) is not None)
    other_req_hits = sum(1 for f in profile_req if other_cur.get(f) is not None)
    if (not primary and other_cur) or (not (has_group and has_company) and other_req_hits > primary_req_hits):
        level_pref = 'Company' if level_pref == 'Group' else 'Group'
        primary = other_cur
        primary_raw = other_raw

    if primary.get('eps_basic') is None and located.comprehensive_income:
        eps_fb = _fallback_extract_line_from_pages(
            pdf_path,
            located.comprehensive_income,
            ['basic earnings per share', 'basic/diluted', 'basic / diluted', 'loss per share', 'earnings per share (rs', 'basic eps'],
            is_eps=True,
        )
        if eps_fb is not None:
            fb_page, fb_val, fb_line = eps_fb
            primary['eps_basic'] = fb_val
            primary_raw['eps_basic'] = fb_val
            if 'eps_basic' in missing_required:
                missing_required.remove('eps_basic')
            scaled_provenance[f'{level_pref.lower()}.current.eps_basic'] = ValueProvenance(
                field_name='eps_basic',
                pdf_path=pdf_path,
                page_index=fb_page,
                printed_page_label=None,
                source_line_text=fb_line,
                bbox=None,
                raw_text=f'page_fallback({fb_val})',
                value=fb_val,
                unit_multiplier=1,
                entity_level=level_pref,
                statement_type='comprehensive_income',
                period_role='current',
                method='rule',
                confidence=0.8,
            )

    if primary.get('operating_cash_flow') is None and located.cash_flows:
        ocf_fb = _fallback_extract_line_from_pages(
            pdf_path,
            located.cash_flows,
            ['net cash generated from operating activities', 'net cash flows from operating activities', 'net cash used in operating activities', 'net cash from operating activities'],
            is_eps=False,
        )
        if ocf_fb is not None:
            fb_page, fb_val, fb_line = ocf_fb
            scaled_ocf = fb_val * mult
            primary['operating_cash_flow'] = scaled_ocf
            primary_raw['operating_cash_flow'] = fb_val
            if 'operating_cash_flow' in missing_required:
                missing_required.remove('operating_cash_flow')
            scaled_provenance[f'{level_pref.lower()}.current.operating_cash_flow'] = ValueProvenance(
                field_name='operating_cash_flow',
                pdf_path=pdf_path,
                page_index=fb_page,
                printed_page_label=None,
                source_line_text=fb_line,
                bbox=None,
                raw_text=f'page_fallback({fb_val})',
                value=scaled_ocf,
                unit_multiplier=mult,
                entity_level=level_pref,
                statement_type='cash_flows',
                period_role='current',
                method='rule',
                confidence=0.8,
            )

    if profile_used == 'finance' and primary.get('net_interest_income') is None and primary.get('revenue') is not None and primary.get('gross_profit') is not None:
        if 'net_interest_income' in missing_required:
            missing_required.remove('net_interest_income')
        profile_req = [f for f in profile_req if f != 'net_interest_income']
    if ablate_fields:
        role_prefix = f'{level_pref.lower()}.current'
        for abl in ablate_fields:
            primary.pop(abl, None)
            primary_raw.pop(abl, None)
            provenance_raw.pop(f'{role_prefix}.{abl}', None)
            scaled_provenance.pop(f'{role_prefix}.{abl}', None)
            if abl not in missing_required:
                missing_required.append(abl)

    effective_missing = list(missing_required)
    for req_field in profile_req:
        if primary.get(req_field) is None and req_field not in effective_missing:
            effective_missing.append(req_field)

    if eff_mult == 1 and stored_reports:
        from .units import apply_historical_unit_scale_guardrail

        guarded_cur, guarded_mult, promoted = apply_historical_unit_scale_guardrail(
            group_cur,
            stored_reports,
            unit_multiplier=eff_mult,
        )
        if promoted:
            group_cur = guarded_cur
            eff_mult = guarded_mult
            mult = guarded_mult
            if company_cur:
                company_cur, _, _ = apply_historical_unit_scale_guardrail(
                    company_cur,
                    stored_reports,
                    unit_multiplier=1,
                )

    _eff_latest_px: Optional[float] = None
    if latest_prices_by_symbol and eff_symbol:
        _eff_latest_px = latest_prices_by_symbol.get(eff_symbol)
    if _eff_latest_px is None and prices:
        _eff_latest_px = prices[-1].close
    comp_fp_col = next((c for c in flat_fp_cols if c.period_role == 'comparative'), None)
    issues, val_inputs = run_validation_suite(
        group_current=group_cur,
        group_comparative=group_comp,
        company_current=company_cur,
        missing_required=effective_missing,
        missing_statements=missing_statements,
        unit_multiplier=eff_mult,
        unit_mismatch=unit_mismatch,
        shares_outstanding=shares_ref,
        shares_breakdown=shares_breakdown,
        fiscal_year=fiscal_year,
        period=period,
        level=level_pref,
        months_covered=eff_months,
        period_column_ambiguous=period_column_ambiguous,
        provenance=scaled_provenance,
        stored_reports=stored_reports,
        comparative_fp_month=comp_fp_col.month if comp_fp_col else None,
        fye_month=fye_month,
        is_financial=(profile_used in ('bank', 'finance', 'insurance')),
        latest_price=_eff_latest_px,
    )

    if not ablate_fields and any(
        i.severity == 'error'
        and i.code in ('alias_not_found', 'period_column_ambiguous', 'statement_not_found', 'scanned_pdf_unsupported')
        for i in issues
    ):
        t1_err_count = sum(1 for i in issues if i.severity == 'error')
        snap_primary = dict(primary)
        snap_primary_raw = dict(primary_raw)
        snap_missing = list(missing_required)
        snap_eff_missing = list(effective_missing)
        snap_prov = dict(scaled_provenance)
        t2_rows_by_stmt = {
            'comprehensive_income': extract_rows_with_pdfplumber(pdf_path, located.comprehensive_income, 'comprehensive_income', inc_cols),
            'financial_position': extract_rows_with_pdfplumber(pdf_path, located.financial_position, 'financial_position', fp_cols),
            'cash_flows': extract_rows_with_pdfplumber(pdf_path, located.cash_flows, 'cash_flows', cf_cols),
        }
        t2_matched, _ = map_rows_to_fields(t2_rows_by_stmt, profile_used)
        t2_recovered = False
        for t2_field, (t2_row, t2_spec, t2_conf) in t2_matched.items():
            if primary.get(t2_field) is not None:
                continue
            first_cell = next((c for c in t2_row.cells if c.value is not None), None)
            if first_cell is None or first_cell.value is None:
                continue
            raw_v = float(first_cell.value)
            scaled_v = _scale_value(raw_v, t2_field, mult)
            primary[t2_field] = scaled_v
            primary_raw[t2_field] = raw_v
            if t2_field in missing_required:
                missing_required.remove(t2_field)
            if t2_field in effective_missing:
                effective_missing.remove(t2_field)
            scaled_provenance[f'{level_pref.lower()}.current.{t2_field}'] = ValueProvenance(
                field_name=t2_field,
                pdf_path=pdf_path,
                page_index=t2_row.page_index,
                printed_page_label=None,
                source_line_text=t2_row.source_line_text,
                bbox=first_cell.bbox or [],
                raw_text=f'pdfplumber({first_cell.text})',
                value=scaled_v,
                unit_multiplier=1 if t2_field in ('eps_basic', 'eps_diluted', 'dps', 'nav_per_share') else mult,
                entity_level=level_pref,
                statement_type=str(t2_spec.get('statement') or 'comprehensive_income'),
                period_role=f'{level_pref.lower()}_current',
                method='rule',
                confidence=t2_conf,
            )
            t2_recovered = True
        if t2_recovered:
            _apply_derived_subtotals(primary, scaled_provenance, level_pref, 'current', pdf_path)
            effective_missing = [f for f in profile_req if primary.get(f) is None]
            t2_issues, t2_val_inputs = run_validation_suite(
                group_current=group_cur,
                group_comparative=group_comp,
                company_current=company_cur,
                missing_required=effective_missing,
                missing_statements=missing_statements,
                unit_multiplier=eff_mult,
                unit_mismatch=unit_mismatch,
                shares_outstanding=shares_ref,
                shares_breakdown=shares_breakdown,
                fiscal_year=fiscal_year,
                period=period,
                level=level_pref,
                months_covered=eff_months,
                period_column_ambiguous=period_column_ambiguous,
                provenance=scaled_provenance,
                stored_reports=stored_reports,
                comparative_fp_month=comp_fp_col.month if comp_fp_col else None,
                fye_month=fye_month,
                is_financial=(profile_used in ('bank', 'finance', 'insurance')),
                latest_price=_eff_latest_px,
            )
            t2_err_count = sum(1 for i in t2_issues if i.severity == 'error')
            if t2_err_count < t1_err_count and not any(i.code == 'level_mismatch' and i.severity == 'error' for i in t2_issues):
                issues = t2_issues
                val_inputs = t2_val_inputs
                issues.append(
                    ValidationIssue(
                        code='tier2_extraction_method',
                        severity='warning',
                        message='extraction_method=pdfplumber',
                    )
                )
            else:
                primary.clear()
                primary.update(snap_primary)
                primary_raw.clear()
                primary_raw.update(snap_primary_raw)
                missing_required[:] = snap_missing
                effective_missing[:] = snap_eff_missing
                scaled_provenance.clear()
                scaled_provenance.update(snap_prov)

    if fiscal_year is not None:
        future_err = check_implausible_period(
            ReportRecord(
                symbol=company.symbol if company else 'UNKNOWN',
                fiscal_year=int(fiscal_year),
                period=str(period),
                level=level_pref,
                period_end_date=period_end_date,
                fiscal_year_end_month=fye_month,
            )
        )
        if future_err:
            issues.append(
                ValidationIssue(
                    code='future_or_implausible_period',
                    severity='error',
                    message=future_err,
                )
            )

    extraction_status = 'auto_verified' if not any(i.severity == 'error' for i in issues) else 'needs_review'
    if extraction_status == 'needs_review':
        unmapped_rows = collect_unmapped_rows(
            rows_by_stmt,
            profile_used,
            matched=matched,
            ignored_keys=ignored_keys,
            missing_required=missing_required,
        )
        if unmapped_rows:
            target_issue = next(
                (i for i in issues if i.severity == 'error' and i.code in ('alias_not_found', 'statement_not_found')),
                next((i for i in issues if i.severity == 'error'), None),
            )
            if target_issue is not None:
                merged_details = dict(target_issue.details or {})
                merged_details['unmapped_labels'] = unmapped_rows
                target_issue.details = merged_details

    curr_debt = primary.get('current_borrowings')
    overdrafts = primary.get('bank_overdrafts')
    curr_lease = primary.get('current_lease_liabilities')
    non_curr_debt = primary.get('non_current_borrowings')
    non_curr_lease = primary.get('non_current_lease_liabilities')

    short_term_debt: Optional[float] = None
    if curr_debt is not None or overdrafts is not None:
        short_term_debt = (curr_debt or 0.0) + (overdrafts or 0.0)

    lease_liabilities: Optional[float] = None
    if curr_lease is not None or non_curr_lease is not None:
        lease_liabilities = (curr_lease or 0.0) + (non_curr_lease or 0.0)

    long_term_debt: Optional[float] = None
    if non_curr_debt is not None or non_curr_lease is not None:
        long_term_debt = (non_curr_debt or 0.0) + (non_curr_lease or 0.0)

    total_debt: Optional[float] = None
    if any(x is not None for x in (curr_debt, overdrafts, curr_lease, non_curr_debt, non_curr_lease)):
        total_debt = (
            (curr_debt or 0.0)
            + (overdrafts or 0.0)
            + (curr_lease or 0.0)
            + (non_curr_debt or 0.0)
            + (non_curr_lease or 0.0)
        )

    capex_val = primary.get('capex')
    ocf_val = primary.get('operating_cash_flow')
    free_cash_flow: Optional[float] = None
    if ocf_val is not None and capex_val is not None:
        free_cash_flow = round(float(ocf_val) - abs(float(capex_val)), 2)

    fp_nci = primary.get('non_controlling_interest')
    te_val = primary.get('total_equity')
    eq_parent = primary.get('equity_attributable_to_parent')
    if eq_parent is None and te_val is not None and fp_nci is not None:
        eq_parent = round(float(te_val) - float(fp_nci), 2)

    if pdf_path and (
        primary.get('dividends_per_share') is None
        or (profile_used in ('bank', 'finance', 'insurance') and (primary.get('npl_ratio') is None or primary.get('capital_adequacy_ratio') is None))
    ):
        try:
            from .highlights import extract_highlights_ratios_from_pdf
            hl_ratios = extract_highlights_ratios_from_pdf(
                pdf_path,
                is_bank_or_finance=(profile_used in ('bank', 'finance', 'insurance')),
            )
            for hk, hv in hl_ratios.items():
                if primary.get(hk) is None:
                    primary[hk] = hv
        except Exception as _hl_exc:
            logger.debug('Highlights ratio scan skipped for %s: %s', pdf_path, _hl_exc)

    report_payload: Optional[Dict[str, Any]] = None
    if eff_symbol and fiscal_year is not None:
        report_payload = {
            'symbol': eff_symbol,
            'fiscal_year': fiscal_year,
            'period': period,
            'level': level_pref,
            'revenue': primary.get('revenue'),
            'cost_of_sales': primary.get('cost_of_sales'),
            'gross_profit': primary.get('gross_profit'),
            'ebit': primary.get('operating_profit'),
            'results_from_operating_activities': primary.get('operating_profit'),
            'interest_expense': primary.get('interest_expense'),
            'finance_income': primary.get('finance_income'),
            'income_tax_expense': primary.get('income_tax_expense'),
            'profit_before_tax': primary.get('profit_before_tax'),
            'net_profit': primary.get('profit_for_period'),
            'profit_attributable_to_parent': primary.get('profit_attributable_owners'),
            'eps': primary.get('eps_basic'),
            'eps_diluted': primary.get('eps_diluted'),
            'total_assets': primary.get('total_assets'),
            'total_equity': te_val,
            'equity_attributable_to_parent': eq_parent,
            'non_controlling_interest': fp_nci,
            'stated_capital': primary.get('stated_capital'),
            'total_liabilities': primary.get('total_liabilities'),
            'current_assets': primary.get('current_assets'),
            'current_liabilities': primary.get('current_liabilities'),
            'non_current_liabilities': primary.get('non_current_liabilities'),
            'short_term_debt': short_term_debt,
            'lease_liabilities': lease_liabilities,
            'long_term_debt': long_term_debt,
            'total_debt': total_debt,
            'retained_earnings': primary.get('retained_earnings') or primary.get('reserves'),
            'operating_cash_flow': ocf_val,
            'capex': capex_val,
            'free_cash_flow': free_cash_flow,
            'investing_cash_flow': primary.get('investing_cash_flow'),
            'financing_cash_flow': primary.get('financing_cash_flow'),
            'cash_at_end': primary.get('cash_at_end_per_cash_flow_statement') or primary.get('balance_sheet_cash'),
            'net_interest_income': primary.get('net_interest_income'),
            'depreciation_amortization': primary.get('depreciation_amortization'),
            'fair_value_gains': primary.get('fair_value_gains'),
            'inventories': primary.get('inventories'),
            'trade_receivables': primary.get('trade_receivables'),
            'dividends_paid': primary.get('dividends_paid'),
            'dividends_per_share': primary.get('dividends_per_share'),
            'npl_ratio': primary.get('npl_ratio'),
            'capital_adequacy_ratio': primary.get('capital_adequacy_ratio'),
            'impairment_charges': primary.get('impairment_charges'),
            'shares_outstanding': shares_ref,
            'status': 'valid' if extraction_status == 'auto_verified' else 'needs_review',
            'units_multiplier': mult,
            'units_source': unit_source if unit_source in ('extracted', 'auto', 'manual') else 'legacy_unverified',
            'needs_unit_confirmation': 1 if unit_mismatch else 0,
            'original_values_json': json.dumps(group_cur_raw if level_pref == 'Group' else company_cur_raw),
            'extraction_status': extraction_status,
            'extraction_checks_json': json.dumps([i.model_dump(exclude_none=True) for i in issues]),
            'profile_used': profile_used,
            'pdf_path': pdf_path,
            'period_end_date': period_end_date,
            'months_covered': eff_months,
            'fiscal_year_end_month': fye_month,
            'cumulative_values_json': (
                json.dumps({'months_covered': cum_months_covered, 'values': group_cum})
                if group_cum
                else None
            ),
        }

    return ExtractionResult(
        pdf_path=pdf_path,
        symbol=eff_symbol,
        classification=classification,
        located=located,
        profile_used=profile_used,
        unit_label=header_label,
        unit_multiplier=eff_mult,
        unit_source=unit_source,
        fiscal_year=fiscal_year,
        period=period,
        period_end_date=period_end_date,
        months_covered=eff_months,
        fiscal_year_end_month=fye_month,
        level=level_pref,
        group_current=group_cur,
        group_comparative=group_comp,
        group_cumulative=group_cum,
        cumulative_months_covered=cum_months_covered,
        company_current=company_cur,
        company_comparative=company_comp,
        group_current_raw=group_cur_raw,
        group_comparative_raw=group_comp_raw,
        company_current_raw=company_cur_raw,
        validator_inputs=val_inputs,
        provenance=scaled_provenance,
        validation_issues=issues,
        extraction_status=extraction_status,
        report_payload=report_payload,
        reused_layout_ids=reused_layout_ids,
        layout_snapshot=layout_snapshot,
    )


def bridge_gemini_extraction_to_report(
    gemini_row: Dict[str, Any],
    *,
    company: CompanyRecord,
    prices: Optional[List[PriceBar]] = None,
    pdf_path: Optional[str] = None,
    recompute: bool = False,
) -> Tuple[Optional[ReportRecord], List[ValidationIssue], str]:
    mult = max(1, int(gemini_row.get('units_multiplier') or 1))
    profile_used = select_profile_for_sector(company.sector)
    raw_period_text = str(gemini_row.get('report_period') or '')
    raw_file_text = str(gemini_row.get('file_text') or '')
    filing_date = str(gemini_row.get('filing_date') or '')

    period_end_date = parse_period_end_date(raw_period_text) or parse_period_end_date(raw_file_text)
    fye_month = company.fiscal_year_end_month or 3
    months_covered = detect_months_covered_in_header(raw_period_text) or detect_months_covered_in_header(raw_file_text)
    is_annual = 'annual' in raw_file_text.lower() or months_covered == 12

    fiscal_year: Optional[int] = None
    period = 'Annual' if is_annual else 'Q1'
    if period_end_date:
        derived_fy, derived_period = derive_fiscal_period(
            period_end_date,
            months_covered,
            fye_month,
            is_annual_filing=is_annual,
        )
        fiscal_year = derived_fy
        if derived_period:
            period = derived_period
    else:
        year_match = re.search(r'(20\d{2})', raw_period_text or raw_file_text or filing_date)
        if year_match:
            fiscal_year = int(year_match.group(1))
        if not is_annual:
            q_match = re.search(r'\b(Q[1-4])\b', f'{raw_period_text} {raw_file_text}', re.IGNORECASE)
            if q_match:
                period = q_match.group(1).upper()

    def _scaled(val: Any) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            return float(val) * float(mult)
        except (TypeError, ValueError):
            return None

    def _unscaled(val: Any) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    group_cur: Dict[str, Optional[float]] = {
        'revenue': _scaled(gemini_row.get('revenue')),
        'gross_profit': _scaled(gemini_row.get('gross_profit')),
        'operating_profit': _scaled(gemini_row.get('operating_profit_ebit')),
        'interest_expense': _scaled(gemini_row.get('finance_cost')),
        'profit_before_tax': _scaled(gemini_row.get('profit_before_tax')),
        'profit_for_period': _scaled(gemini_row.get('net_profit')),
        'total_assets': _scaled(gemini_row.get('total_assets')),
        'total_liabilities': _scaled(gemini_row.get('total_liabilities')),
        'total_equity': _scaled(gemini_row.get('total_equity')),
        'eps_basic': _unscaled(gemini_row.get('basic_eps')),
    }

    gemini_core_required = ['revenue', 'profit_for_period', 'total_assets', 'total_equity', 'eps_basic']
    missing_required = [req_field for req_field in gemini_core_required if group_cur.get(req_field) is None]

    related = list_related_share_classes(company.symbol)
    latest_prices: Dict[str, Optional[float]] = {}
    for rc in related:
        lp = get_latest_price(rc.symbol)
        latest_prices[rc.symbol] = lp.close if lp else None
    fallback_px = prices[-1].close if prices else None
    if fallback_px is not None:
        latest_prices[company.symbol] = fallback_px
    shares_ref, shares_breakdown = resolve_total_company_shares(
        company,
        related_companies=related,
        latest_prices_by_symbol=latest_prices,
        fallback_last_price=fallback_px,
    )

    stored = list_reports_by_symbol(company.symbol)
    issues, _ = run_validation_suite(
        group_current=group_cur,
        group_comparative={},
        company_current={},
        missing_required=missing_required,
        missing_statements=[],
        unit_multiplier=mult,
        unit_mismatch=False,
        shares_outstanding=shares_ref,
        shares_breakdown=shares_breakdown,
        fiscal_year=fiscal_year,
        period=period,
        level='Group',
        months_covered=months_covered or (12 if period == 'Annual' else 3),
        period_column_ambiguous=False,
        provenance={},
        stored_reports=stored,
        fye_month=fye_month,
        latest_price=latest_prices.get(company.symbol) or fallback_px,
    )
    if fiscal_year is not None:
        future_err = check_implausible_period(
            ReportRecord(
                symbol=company.symbol,
                fiscal_year=int(fiscal_year),
                period=str(period),
                level='Group',
                period_end_date=period_end_date,
                fiscal_year_end_month=fye_month,
            )
        )
        if future_err:
            issues.append(
                ValidationIssue(
                    code='future_or_implausible_period',
                    severity='error',
                    message=future_err,
                )
            )

    extraction_status = 'auto_verified' if not any(i.severity == 'error' for i in issues) else 'needs_review'

    saved_report: Optional[ReportRecord] = None
    if fiscal_year is not None:
        payload: Dict[str, Any] = {
            'symbol': company.symbol,
            'fiscal_year': fiscal_year,
            'period': period,
            'level': 'Group',
            'revenue': group_cur.get('revenue'),
            'gross_profit': group_cur.get('gross_profit'),
            'ebit': group_cur.get('operating_profit'),
            'results_from_operating_activities': group_cur.get('operating_profit'),
            'interest_expense': group_cur.get('interest_expense'),
            'profit_before_tax': group_cur.get('profit_before_tax'),
            'net_profit': group_cur.get('profit_for_period'),
            'eps': group_cur.get('eps_basic'),
            'total_assets': group_cur.get('total_assets'),
            'total_equity': group_cur.get('total_equity'),
            'total_liabilities': group_cur.get('total_liabilities'),
            'shares_outstanding': shares_ref,
            'status': 'valid' if extraction_status == 'auto_verified' else 'needs_review',
            'units_multiplier': mult,
            'units_source': 'auto',
            'needs_unit_confirmation': 0,
            'original_values_json': json.dumps({k: gemini_row.get(k) for k in (
                'revenue', 'gross_profit', 'operating_profit_ebit', 'finance_cost',
                'profit_before_tax', 'net_profit', 'total_assets', 'total_liabilities',
                'total_equity', 'basic_eps',
            )}),
            'extraction_status': extraction_status,
            'extraction_checks_json': json.dumps([i.model_dump(exclude_none=True) for i in issues]),
            'profile_used': f'{profile_used}:gemini_bridge',
            'pdf_path': pdf_path or str(gemini_row.get('pdf_url') or ''),
            'period_end_date': period_end_date,
            'months_covered': months_covered or (12 if period == 'Annual' else 3),
            'fiscal_year_end_month': fye_month,
        }
        saved_report, _ = upsert_report(payload)
        insert_unit_audit(
            report_id=saved_report.id,
            old_multiplier=None,
            new_multiplier=mult,
            source='auto',
            reason=f'Gemini-to-reports bridge ({extraction_status})',
        )
        if recompute:
            recompute_all_scores()

    return saved_report, issues, extraction_status


def extract_and_save_pdf(
    pdf_path: str,
    *,
    company: Optional[CompanyRecord] = None,
    prices: Optional[List[PriceBar]] = None,
    fiscal_year_hint: Optional[int] = None,
    period_hint: Optional[str] = None,
    recompute: bool = True,
    gemini_fallback: bool = False,
) -> Tuple[ExtractionResult, Optional[ReportRecord]]:
    if company is None:
        raise ValueError('company is required')
    stored = list_reports_by_symbol(company.symbol)
    related = list_related_share_classes(company.symbol)
    latest_prices: Dict[str, Optional[float]] = {}
    for rc in related:
        lp = get_latest_price(rc.symbol)
        latest_prices[rc.symbol] = lp.close if lp else None
    if prices:
        latest_prices[company.symbol] = prices[-1].close

    res = extract_pdf(
        pdf_path,
        company=company,
        prices=prices,
        symbol=company.symbol,
        fiscal_year_hint=fiscal_year_hint,
        period_hint=period_hint,
        stored_reports=stored,
        related_companies=related,
        latest_prices_by_symbol=latest_prices,
    )
    saved_report: Optional[ReportRecord] = None
    if res.report_payload is None:
        stub_fy = res.fiscal_year or fiscal_year_hint
        stub_period = res.period or period_hint or 'Annual'
        if stub_period not in ('Annual', 'Q1', 'Q2', 'Q3', 'Q4'):
            stub_period = 'Annual'
        if stub_fy is not None and int(stub_fy) > 0:
            stub_checks = [i.model_dump(exclude_none=True) for i in (res.validation_issues or [])]
            if not any(c.get('severity') == 'error' for c in stub_checks):
                stub_checks.append({
                    'code': 'statement_not_found',
                    'severity': 'error',
                    'message': 'Deterministic extraction produced no report payload; queued for Tier-3 AI recovery.',
                })
            stub_payload: Dict[str, Any] = {
                'symbol': company.symbol,
                'fiscal_year': int(stub_fy),
                'period': str(stub_period),
                'level': 'Group',
                'status': 'needs_review',
                'units_multiplier': int(res.unit_multiplier or 1),
                'units_source': 'extracted',
                'needs_unit_confirmation': 0,
                'extraction_status': 'needs_review',
                'extraction_checks_json': json.dumps(stub_checks),
                'profile_used': res.profile_used or 'stub_fallback',
                'pdf_path': pdf_path,
                'period_end_date': res.period_end_date,
                'months_covered': res.months_covered,
                'fiscal_year_end_month': res.fiscal_year_end_month or company.fiscal_year_end_month,
            }
            saved_report, _ = upsert_report(stub_payload)
    else:
        # Only populate an unset company FYE from an auto_verified quarter-end filing.
        # Existing company FYEs are reconciled solely by reconcile_company_fiscal_year_end_months()
        # across agreeing verified Annual filings so a mis-parsed/needs_review report can never regress them.
        if (
            company.fiscal_year_end_month is None
            and res.extraction_status == 'auto_verified'
            and res.fiscal_year_end_month in (3, 6, 9, 12)
        ):
            set_company_fiscal_year_end_month(company.symbol, res.fiscal_year_end_month)
        # 0-API secondary deterministic fill for missing dividends_paid / dividends_per_share / shares_outstanding
        if (
            res.report_payload.get('dividends_paid') is None
            or res.report_payload.get('dividends_per_share') is None
            or res.report_payload.get('shares_outstanding') is None
        ):
            try:
                from .secondary import extract_secondary_fields_deterministic
                sec_found, _sec_prov = extract_secondary_fields_deterministic(
                    pdf_path,
                    unit_multiplier=int(res.unit_multiplier or 1),
                    existing_values=res.report_payload,
                    reference_shares=company.quantity_issued,
                )
                for sk, sv in sec_found.items():
                    if res.report_payload.get(sk) is None and sv is not None:
                        res.report_payload[sk] = sv
            except Exception as sec_exc:
                logger.debug('Secondary deterministic fill skipped for %s: %s', company.symbol, sec_exc)
        if res.report_payload.get('shares_outstanding') is not None:
            res.report_payload['shares_outstanding'] = float(round(float(res.report_payload['shares_outstanding'])))
        saved_report, _ = upsert_report(res.report_payload)
        supersede_stale_sibling_reports(
            keep_report_id=saved_report.id,
            symbol=company.symbol,
            fiscal_year=res.fiscal_year,
            period=res.period,
            pdf_path=pdf_path,
        )
        prov_entries = [pv.model_dump() for pv in res.provenance.values()]
        replace_report_provenance(saved_report.id, prov_entries)
        insert_unit_audit(
            report_id=saved_report.id,
            old_multiplier=None,
            new_multiplier=int(res.unit_multiplier or 1),
            source=res.unit_source,
            reason=f'Phase 2 deterministic extraction ({res.extraction_status})',
        )
        if res.extraction_status == 'needs_review':
            unmapped_entries: List[Dict[str, Any]] = []
            for issue in res.validation_issues:
                if issue.details and isinstance(issue.details.get('unmapped_labels'), list):
                    unmapped_entries.extend(issue.details['unmapped_labels'])
            replace_unmapped_labels_for_report(
                report_id=saved_report.id,
                symbol=company.symbol,
                fiscal_year=res.fiscal_year,
                period=res.period,
                pdf_path=pdf_path,
                entries=unmapped_entries,
                blocks_required_field=False,
            )
        else:
            clear_unmapped_labels_for_report(saved_report.id)
            for stmt_key, snap in res.layout_snapshot.items():
                upsert_layout_memory(
                    symbol=company.symbol,
                    statement_type=stmt_key,
                    fingerprint_hash=str(snap['fingerprint_hash']),
                    labels=list(snap['labels']),
                    mappings=list(snap['mappings']),
                    source_report_id=saved_report.id,
                )
        for lid in res.reused_layout_ids:
            increment_layout_reuse(lid)
        if recompute:
            recompute_all_scores()

    if (
        gemini_fallback
        and res.extraction_status == 'needs_review'
        and os.environ.get('GEMINI_API_KEY')
    ):
        try:
            from scripts.extract_cse_gemini import extract_pdf_bytes_with_gemini_fallback

            pdf_bytes = Path(pdf_path).read_bytes()
            gemini_row = extract_pdf_bytes_with_gemini_fallback(
                pdf_bytes=pdf_bytes,
                symbol=company.symbol,
                file_text=f'{fiscal_year_hint or ""} {period_hint or ""}'.strip(),
                filing_date='',
                pdf_url=pdf_path,
            )
            if gemini_row is not None:
                b_rep, b_issues, b_status = bridge_gemini_extraction_to_report(
                    gemini_row,
                    company=company,
                    prices=prices,
                    pdf_path=pdf_path,
                    recompute=recompute,
                )
                if b_rep is not None and (b_status == 'auto_verified' or saved_report is None):
                    saved_report = b_rep
                    res.extraction_status = b_status
                    res.validation_issues = b_issues
        except Exception as exc:
            logger.warning(
                'Legacy Gemini fallback failed for %s (%s): %s',
                company.symbol,
                pdf_path,
                exc,
            )
    return res, saved_report
