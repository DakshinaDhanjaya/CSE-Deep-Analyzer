from functools import lru_cache
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from rapidfuzz import fuzz
from .models import TableRow
from .term_library import (
    CORE_INDICATOR_FIELDS,
    SLFRS_SYNONYM_LIBRARY,
    detect_parent_nci_ambiguity,
    get_slfrs_aliases_for_field,
    is_non_review_noise_label,
    match_slfrs_candidate,
    normalize_slfrs_label,
)

ALIASES_DIR = Path(__file__).parent / 'aliases'


def select_profile_for_sector(sector: Optional[str]) -> str:
    s = (sector or '').lower()
    if 'bank' in s:
        return 'bank'
    if 'insurance' in s:
        return 'insurance'
    if 'finance' in s or 'leasing' in s or 'diversified financial' in s:
        return 'finance'
    return 'general'


@lru_cache(maxsize=32)
def load_alias_profile(profile: str) -> Dict[str, Any]:
    path = ALIASES_DIR / f'{profile}.json'
    if not path.exists():
        path = ALIASES_DIR / 'general.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    parent_name = data.get('extends')
    if parent_name:
        parent = load_alias_profile(parent_name)
        merged_fields = dict(parent.get('fields', {}))
        merged_fields.update(data.get('fields', {}))
        return {
            'profile': data.get('profile', profile),
            'required_fields': data.get('required_fields', parent.get('required_fields', [])),
            'fields': merged_fields,
        }
    return data


def _normalize_label(text: str) -> str:
    return normalize_slfrs_label(text)


normalize_label = _normalize_label


def is_contradictory_field_candidate(norm_label: str, target_field: str) -> bool:
    if not norm_label:
        return True
    if 'cash generated from operations' in norm_label:
        return True
    if target_field not in ('eps_basic', 'eps_diluted', 'dividends_per_share'):
        if 'per share' in norm_label or re.search(r'\beps\b', norm_label) or norm_label.startswith('note '):
            return True
    if target_field in ('interest_expense', 'income_tax_expense', 'revenue', 'gross_profit', 'net_interest_income', 'operating_profit'):
        if any(w in norm_label for w in ('administrative', 'admin', 'selling', 'distribution', 'marketing', 'staff', 'depreciation')):
            return True
    if target_field == 'income_tax_expense':
        if (
            'total comprehensive income' in norm_label
            or 'other comprehensive income' in norm_label
            or 'profit after tax' in norm_label
            or 'profit after taxation' in norm_label
            or 'fee and commission' in norm_label
        ):
            return True
    if target_field in (
        'operating_cash_flow',
        'investing_cash_flow',
        'financing_cash_flow',
        'net_increase_in_cash',
        'cash_at_beginning',
        'cash_at_end',
        'capex',
    ):
        if any(
            w in norm_label
            for w in (
                'before income tax',
                'before taxation',
                'before tax',
                'before working capital',
                'working capital changes',
                'cash generated from operations',
            )
        ):
            return True
    if target_field in ('profit_for_period', 'gross_profit', 'operating_profit', 'profit_before_tax'):
        if 'before share of profit' not in norm_label and any(
            w in norm_label
            for w in (
                'share of profit',
                'equity accounted',
                'joint venture',
                'jointly controlled',
                'associates',
                'associate',
                'fair value',
                'fvtpl',
                'bargain purchase',
            )
        ):
            return True
    if target_field == 'operating_profit':
        if 'personnel' in norm_label or 'other operating expenses' in norm_label:
            return True
    if target_field == 'interest_expense':
        if 'profit before finance cost' in norm_label:
            return True
    if target_field == 'finance_income':
        if 'other operating income' in norm_label:
            return True
    return False


def score_label_to_field(norm_label: str, field_name: str, aliases: List[str]) -> float:
    if is_contradictory_field_candidate(norm_label, field_name):
        return 0.0
    for al in aliases:
        if norm_label == _normalize_label(str(al)):
            return 100.0
    best = float(fuzz.WRatio(norm_label, field_name.replace('_', ' ')))
    for al in aliases:
        s = float(fuzz.token_set_ratio(norm_label, _normalize_label(str(al))))
        if s > best:
            best = s
    return min(99.0, best)


def _match_row_to_spec(
    row: TableRow,
    statement_type: str,
    spec: Dict[str, Any],
    field_name: Optional[str] = None,
) -> Optional[Tuple[str, float]]:
    if spec.get('statement') != statement_type:
        return None
    req_section = spec.get('section')
    if req_section and row.section != req_section:
        if field_name in ('eps_basic', 'eps_diluted'):
            if row.section not in ('eps', 'attributable_profit', 'attributable_oci', 'oci', None):
                return None
        elif field_name in ('retained_earnings', 'stated_capital', 'reserves', 'equity_attributable_to_parent'):
            if row.section not in ('equity', 'current_assets', None):
                return None
        else:
            return None

    raw_label = row.label.strip()
    if not raw_label:
        return None
    raw_lower = raw_label.lower()

    for bad in spec.get('forbidden', []):
        if bad.lower() in raw_lower:
            return None

    slfrs_extra = get_slfrs_aliases_for_field(field_name) if field_name else []
    aliases: List[str] = list(dict.fromkeys([str(a) for a in (spec.get('aliases') or [])] + slfrs_extra))
    if any(bad in raw_lower for bad in ('% change', 'variance %')):
        return None
    if detect_parent_nci_ambiguity(_normalize_label(raw_label)):
        return None
    if field_name in ('eps_basic', 'eps_diluted') and ('annualised' in raw_lower or 'annualized' in raw_lower):
        return None
    if field_name and is_contradictory_field_candidate(_normalize_label(raw_label), field_name):
        return None
    norm_label = _normalize_label(raw_label)
    if field_name == 'revenue' and norm_label == 'other operating revenue':
        return 'fuzzy', 0.89
    if field_name == 'operating_cash_flow' and norm_label == 'net cash generated' and row.section == 'operating':
        return 'normalized', 0.95
    if field_name == 'depreciation_amortization' and row.section not in ('operating', 'cash_breakdown', None):
        return None
    if field_name == 'dividends_paid' and (
        row.section not in ('financing', 'operating', None) or 'received' in raw_lower
    ):
        return None
    if norm_label in (
        'basic diluted earnings per share',
        'basic diluted earnings per ordinary share',
        'basic diluted earnings per share to equity holders',
        'basic diluted earnings deficit per share',
        'basic diluted deficit per share',
        'basic diluted loss per share',
        'basic diluted loss per ordinary share',
        'basic and diluted earnings per share',
        'basic and diluted earnings per ordinary share',
        'basic and diluted loss per share',
        'earnings per share basic diluted earnings per share',
        'basic diluted eps',
        'basic and diluted eps',
        'per share basic diluted',
        'loss per share - basic diluted',
        'earnings per share - basic diluted',
        'basic profit per share rs',
        'earnings per share - lkr',
        'loss per share for the period - rs',
    ) or (norm_label in ('basic diluted', 'basic and diluted') and row.section == 'eps'):
        if field_name != 'eps_basic' or not any(c.value is not None for c in row.cells):
            return None
        return 'fuzzy', 0.88
    for alias in aliases:
        if raw_lower == alias.lower().strip():
            return 'exact', 1.0

    if not norm_label:
        return None
    if any(bad in raw_lower for bad in ('% change', 'variance %')):
        return None
    for alias in aliases:
        if norm_label == _normalize_label(alias):
            return 'normalized', 0.98

    best_score = 0.0
    label_is_non = 'non-current' in raw_lower or 'non - current' in raw_lower or 'non current' in norm_label
    label_is_beg = 'beginning' in norm_label or '1 january' in norm_label or '01 january' in norm_label or '1 april' in norm_label
    label_is_end = 'at end' in norm_label or 'end of the' in norm_label
    label_is_diluted = (
        'diluted' in raw_lower
        and 'basic/diluted' not in raw_lower
        and 'basic/ diluted' not in raw_lower
        and 'basic / diluted' not in raw_lower
        and 'basic and diluted' not in raw_lower
        and 'diluted and basic' not in raw_lower
    )
    for alias in aliases:
        alias_lower = alias.lower()
        norm_alias = _normalize_label(alias)
        if not norm_alias:
            continue
        alias_is_non = 'non-current' in alias_lower or 'non current' in norm_alias
        if label_is_non != alias_is_non:
            continue
        alias_is_beg = 'beginning' in norm_alias or '1 january' in norm_alias or '01 january' in norm_alias or '1 april' in norm_alias
        alias_is_end = 'at end' in norm_alias or 'end of the' in norm_alias
        if (label_is_beg and alias_is_end) or (label_is_end and alias_is_beg):
            continue
        alias_is_diluted = (
            'diluted' in alias_lower
            and 'basic/diluted' not in alias_lower
            and 'basic/ diluted' not in alias_lower
            and 'basic / diluted' not in alias_lower
            and 'basic and diluted' not in alias_lower
            and 'diluted and basic' not in alias_lower
        )
        if label_is_diluted != alias_is_diluted:
            continue
        if 'held for sale' in raw_lower and 'held for sale' not in alias_lower:
            continue
        score = max(
            float(fuzz.ratio(norm_label, norm_alias)),
            float(fuzz.token_sort_ratio(norm_label, norm_alias)),
        )
        if score > best_score:
            best_score = score
    if best_score >= 88.0:
        return 'fuzzy', round(best_score / 100.0, 4)

    return None


def map_rows_to_fields(
    rows_by_statement: Dict[str, List[TableRow]],
    profile_name: str,
) -> Tuple[Dict[str, Tuple[TableRow, Dict[str, Any], float]], List[str]]:
    profile = load_alias_profile(profile_name)
    fields_spec: Dict[str, Dict[str, Any]] = dict(profile.get('fields', {}))
    for fname, lib_spec in SLFRS_SYNONYM_LIBRARY.items():
        if fname not in fields_spec:
            fields_spec[fname] = {'statement': lib_spec['statement'], 'aliases': list(lib_spec['aliases'])}
    required_fields: List[str] = list(profile.get('required_fields', []))

    matched: Dict[str, Tuple[TableRow, Dict[str, Any], float]] = {}
    match_priority = {'exact': 3, 'normalized': 2, 'fuzzy': 1}

    for field_name, spec in fields_spec.items():
        stmt = spec.get('statement', '')
        rows = rows_by_statement.get(stmt, [])
        best: Optional[Tuple[int, float, int, TableRow]] = None
        for idx, row in enumerate(rows):
            if field_name == 'profit_for_period' and row.section in ('oci', 'attributable_oci', 'eps'):
                continue
            hit = _match_row_to_spec(row, stmt, spec, field_name=field_name)
            if hit is None:
                continue
            mode, conf = hit
            prio = match_priority[mode]
            tie = idx if field_name == 'profit_for_period' else -idx
            if best is None or (prio, conf, tie) > (best[0], best[1], best[2]):
                best = (prio, conf, tie, row)
        if best is not None:
            matched[field_name] = (best[3], spec, best[1])

    missing_required = [f for f in required_fields if f not in matched]
    return matched, missing_required


def _section_matches(alias_section: Optional[str], row_section: Optional[str]) -> bool:
    a_sec = (alias_section or '').strip()
    r_sec = (row_section or '').strip()
    if a_sec:
        return a_sec == r_sec
    return r_sec == ''


def apply_learned_and_layout_mappings(
    rows_by_statement: Dict[str, List[TableRow]],
    profile_name: str,
    matched: Dict[str, Tuple[TableRow, Dict[str, Any], float]],
    *,
    learned_aliases: List[Dict[str, Any]],
    layout_matches: Dict[str, Tuple[Dict[str, Any], float]],
) -> Tuple[
    Dict[str, Tuple[TableRow, Dict[str, Any], float]],
    List[str],
    Dict[str, str],
    set[Tuple[str, str, str]],
    List[str],
]:
    profile = load_alias_profile(profile_name)
    fields_spec: Dict[str, Dict[str, Any]] = dict(profile.get('fields', {}))
    for fname, lib_spec in SLFRS_SYNONYM_LIBRARY.items():
        if fname not in fields_spec:
            fields_spec[fname] = {'statement': lib_spec['statement'], 'aliases': list(lib_spec['aliases'])}
    required_fields: List[str] = list(profile.get('required_fields', []))
    method_by_field: Dict[str, str] = {f: 'rule' for f in matched}
    ignored_keys: set[Tuple[str, str, str]] = set()
    reused_layout_ids: List[str] = []

    for alias in learned_aliases:
        target = str(alias.get('target_field') or '').strip()
        stmt = str(alias.get('statement_type') or '').strip()
        norm_lbl = str(alias.get('normalized_label') or '').strip()
        a_sec = alias.get('section')
        if not norm_lbl or not stmt:
            continue
        if target == 'ignore':
            ignored_keys.add((stmt, (a_sec or '').strip(), norm_lbl))
            continue
        if target in matched:
            continue
        spec = fields_spec.get(target)
        if not spec or str(spec.get('statement', '')) != stmt:
            continue
        for row in rows_by_statement.get(stmt, []):
            if not row.cells:
                continue
            if normalize_label(row.label) == norm_lbl and _section_matches(a_sec, row.section):
                matched[target] = (row, spec, 0.96)
                method_by_field[target] = 'learned_alias'
                break

    for stmt, (tmpl, sim) in layout_matches.items():
        used_this_tmpl = False
        for m in tmpl.get('mappings') or []:
            target = str(m.get('field_name') or '').strip()
            norm_lbl = str(m.get('normalized_label') or '').strip()
            m_sec = m.get('section')
            if not target or target in matched or not norm_lbl:
                continue
            spec = fields_spec.get(target)
            if not spec or str(spec.get('statement', '')) != stmt:
                continue
            for row in rows_by_statement.get(stmt, []):
                if not row.cells:
                    continue
                if normalize_label(row.label) == norm_lbl and _section_matches(m_sec, row.section):
                    matched[target] = (row, spec, 0.95 if sim >= 0.999 else 0.92)
                    method_by_field[target] = 'layout_memory'
                    used_this_tmpl = True
                    break
        if used_this_tmpl and tmpl.get('id'):
            reused_layout_ids.append(str(tmpl['id']))

    missing_required = [f for f in required_fields if f not in matched]
    return matched, missing_required, method_by_field, ignored_keys, reused_layout_ids


def collect_unmapped_rows(
    rows_by_statement: Dict[str, List[TableRow]],
    profile_name: str,
    *,
    matched: Optional[Dict[str, Tuple[TableRow, Dict[str, Any], float]]] = None,
    ignored_keys: Optional[set[Tuple[str, str, str]]] = None,
    missing_required: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    profile = load_alias_profile(profile_name)
    fields_spec: Dict[str, Dict[str, Any]] = profile.get('fields', {})
    matched_signatures: set[Tuple[str, str, str]] = set()
    if matched:
        for row, spec, _ in matched.values():
            matched_signatures.add((str(spec.get('statement', '')), (row.section or '').strip(), normalize_label(row.label)))
    unmapped: List[Dict[str, Any]] = []
    for stmt, rows in rows_by_statement.items():
        for idx, row in enumerate(rows, start=1):
            label = row.label.strip()
            if not label or not row.cells:
                continue
            if not any(c.value is not None and c.value != 0.0 for c in row.cells):
                continue
            if is_non_review_noise_label(label, row.section, statement_type=stmt):
                continue
            sig = (stmt, (row.section or '').strip(), normalize_label(label))
            if sig in matched_signatures:
                continue
            if ignored_keys and sig in ignored_keys:
                continue
            if any(_match_row_to_spec(row, stmt, spec, field_name=fname) is not None for fname, spec in fields_spec.items()):
                continue
            cand_res = match_slfrs_candidate(
                label,
                stmt,
                fields_spec,
                is_contradictory_fn=is_contradictory_field_candidate,
            )
            ctx_start = max(0, idx - 3)
            ctx_end = min(len(rows), idx + 2)
            nearby = [r.label.strip() for r in rows[ctx_start:ctx_end] if r.label.strip()]
            unmapped.append(
                {
                    'label': label,
                    'section': row.section,
                    'statement_type': stmt,
                    'page': row.page_index,
                    'line_number': row.line_number if row.line_number is not None else idx,
                    'nearby_context': nearby,
                    'blocks_required_field': False,
                    'review_reason': cand_res['reason'] or 'low_confidence',
                    'candidates': cand_res['candidates'],
                }
            )

    for req_field in (missing_required or []):
        if req_field not in CORE_INDICATOR_FIELDS:
            continue
        spec = fields_spec.get(req_field)
        if not spec:
            continue
        req_stmt = str(spec.get('statement') or '')
        req_sec = spec.get('section')
        aliases_list = [str(a) for a in (spec.get('aliases') or [])]
        best_idx: Optional[int] = None
        best_score = 0.0
        for u_idx, entry in enumerate(unmapped):
            if entry['statement_type'] != req_stmt:
                continue
            if req_sec and entry['section'] and entry['section'] != req_sec:
                continue
            norm_u = normalize_label(entry['label'])
            score = score_label_to_field(norm_u, req_field, aliases_list)
            if score > best_score:
                best_score = score
                best_idx = u_idx
        if best_idx is not None and best_score >= 45.0:
            unmapped[best_idx]['blocks_required_field'] = True
            unmapped[best_idx]['review_reason'] = 'missing_core_field'

    return unmapped
