import base64
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import pymupdf
from pydantic import BaseModel, ConfigDict, Field
from ..db.companies import get_company_by_symbol, list_related_share_classes
from ..db.connection import get_db, transaction
from ..db.label_review import (
    get_learning_card_stats,
    insert_learned_alias,
    list_learned_aliases,
    revoke_learned_alias,
    revoke_learned_alias_batch,
    upsert_layout_memory,
)
from ..db.prices import get_latest_price, get_prices_by_symbol
from ..db.reports import list_reports_by_symbol
from ..db.unmapped_labels import get_grouped_unmapped_labels, update_unmapped_label_status
from ..extraction.aliases import (
    is_contradictory_field_candidate,
    load_alias_profile,
    normalize_label,
    score_label_to_field,
    select_profile_for_sector,
)
from ..extraction.term_library import (
    SLFRS_SYNONYM_LIBRARY,
    get_slfrs_aliases_for_field,
    is_non_review_noise_label,
    match_slfrs_candidate,
)
from ..extraction.pipeline import extract_and_save_pdf, extract_pdf
from .pdf_library import resolve_library_pdf_path

logger = logging.getLogger(__name__)


class ApprovalRollbackError(RuntimeError):
    pass

NON_MONEY_FIELDS: Set[str] = {'eps_basic', 'eps_diluted', 'dividends_per_share', 'ignore', 'later'}
PER_SHARE_OR_NOTE_RE = re.compile(
    r'(\beps\b|earnings\s+per\s+share|per\s+share|dividend\s+per\s+share|nav\s+per\s+share|'
    r'\(rs\.?\)|\(lkr\)|^notes?\b|note\s+ref)',
    re.IGNORECASE,
)
REGRESSION_FIELDS: Tuple[str, ...] = (
    'revenue',
    'net_profit',
    'total_assets',
    'total_equity',
    'total_liabilities',
    'eps',
    'operating_cash_flow',
)
GOLDEN_DIALOG_PATH = Path('tests/golden/dialog_q1_2026.json')


class LabelDecisionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    raw_label: str
    statement_type: str
    section: Optional[str] = None
    target_field: str
    scope: str = 'company'
    scope_value: Optional[str] = None
    report_ids: List[str] = Field(default_factory=list)


class ApproveLabelsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decisions: List[LabelDecisionInput]
    run_regression_guard: bool = True
    reextract_affected: bool = True


class RevokeAliasRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reason: str = 'user_revoked'


class ImportAliasesRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    aliases: List[Dict[str, Any]]


def is_per_share_or_note_label(label: str) -> bool:
    return bool(PER_SHARE_OR_NOTE_RE.search(label.strip()))


def list_canonical_fields() -> List[Dict[str, Any]]:
    seen: Dict[str, Dict[str, Any]] = {}
    for prof_name in ('general', 'bank_finance'):
        prof = load_alias_profile(prof_name)
        for fname, spec in (prof.get('fields') or {}).items():
            if fname not in seen:
                seen[fname] = {
                    'field_name': fname,
                    'statement_type': str(spec.get('statement') or ''),
                    'is_per_share': fname in ('eps_basic', 'eps_diluted', 'dividends_per_share'),
                    'sample_aliases': list(spec.get('aliases') or [])[:5],
                }
    fields = sorted(seen.values(), key=lambda x: (x['statement_type'], x['field_name']))
    fields.append(
        {
            'field_name': 'ignore',
            'statement_type': 'all',
            'is_per_share': False,
            'sample_aliases': [],
        }
    )
    return fields


def validate_decision(decision: LabelDecisionInput) -> None:
    if decision.scope not in ('company', 'sector', 'global'):
        raise ValueError(f'Invalid scope: {decision.scope}')
    if decision.scope == 'company' and not (decision.scope_value or '').strip():
        raise ValueError('Company scope requires a symbol in scope_value')
    if decision.scope == 'sector' and not (decision.scope_value or '').strip():
        raise ValueError('Sector scope requires a profile name in scope_value')

    valid_fields = {f['field_name']: f for f in list_canonical_fields()}
    if decision.target_field not in valid_fields and decision.target_field != 'later':
        raise ValueError(f'Unknown target_field: {decision.target_field}')

    if decision.target_field not in ('ignore', 'later'):
        fspec = valid_fields[decision.target_field]
        if fspec['statement_type'] != decision.statement_type:
            raise ValueError(
                f"Field {decision.target_field} belongs to {fspec['statement_type']}, not {decision.statement_type}"
            )

    if is_per_share_or_note_label(decision.raw_label) and decision.target_field not in NON_MONEY_FIELDS:
        raise ValueError(
            f'Safety guard: per-share or note-ref label "{decision.raw_label}" cannot map to money field "{decision.target_field}"'
        )


def _is_forbidden_hint(raw_lower: str, norm_lower: str, field_name: str) -> bool:
    if field_name == 'revenue' and any(k in norm_lower for k in ('reserve', 'reserves', 'tax', 'ratio')):
        return True
    if field_name == 'cost_of_sales' and any(
        k in norm_lower
        for k in ('impairment', 'associate', 'disposal', 'balances with central bank', 'loans and receivables')
    ):
        return True
    if field_name in ('interest_expense', 'finance_expense') and 'net finance' in norm_lower:
        return True
    if field_name in ('total_assets', 'non_current_assets', 'total_equity') and any(
        k in raw_lower for k in ('net assets', 'financial assets', 'deferred tax', 'public shareholders')
    ):
        return True
    return False


def compute_rapidfuzz_hints(label: str, statement_type: str, top_k: int = 3) -> List[Dict[str, Any]]:
    raw_lower = (label or '').strip().lower()
    norm = normalize_label(label)
    if not norm:
        return []
    candidates: List[Tuple[float, str, str]] = []
    seen_fields: Set[str] = set()
    for prof_name in ('general', 'bank_finance'):
        prof = load_alias_profile(prof_name)
        for fname, spec in (prof.get('fields') or {}).items():
            if str(spec.get('statement') or '') != statement_type or fname in seen_fields:
                continue
            seen_fields.add(fname)
            if _is_forbidden_hint(raw_lower, norm, fname):
                continue
            aliases_list = list(
                dict.fromkeys([str(a) for a in (spec.get('aliases') or [])] + get_slfrs_aliases_for_field(fname))
            )
            score = score_label_to_field(norm, fname, aliases_list)
            if score <= 0.0:
                continue
            best_phrase = aliases_list[0] if aliases_list else fname.replace('_', ' ')
            candidates.append((score, fname, best_phrase))
    for fname, entry in SLFRS_SYNONYM_LIBRARY.items():
        if str(entry.get('statement') or '') != statement_type or fname in seen_fields:
            continue
        seen_fields.add(fname)
        if _is_forbidden_hint(raw_lower, norm, fname):
            continue
        aliases_list = [str(a) for a in (entry.get('aliases') or [])]
        score = score_label_to_field(norm, fname, aliases_list)
        if score <= 0.0:
            continue
        best_phrase = aliases_list[0] if aliases_list else fname.replace('_', ' ')
        candidates.append((score, fname, best_phrase))
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [
        {'field_name': fname, 'score': round(score, 1), 'matched_alias': phrase}
        for score, fname, phrase in candidates[:top_k]
        if score >= 78.0
    ]


def get_review_queue(
    *,
    blocks_only: bool = False,
    statement_type: Optional[str] = None,
    search: Optional[str] = None,
    reason: Optional[str] = None,
    limit: int = 200,
) -> List[Dict[str, Any]]:
    groups = get_grouped_unmapped_labels(
        status='pending',
        blocks_only=blocks_only,
        statement_type=statement_type,
        search=search,
        limit=limit,
    )
    filtered_groups: List[Dict[str, Any]] = []
    prof_fields = (load_alias_profile('general').get('fields') or {})
    for g in groups:
        if is_non_review_noise_label(g['label'], g.get('section'), statement_type=g.get('statement_type')):
            continue
        g['hints'] = compute_rapidfuzz_hints(g['label'], g['statement_type'])
        g['is_per_share_or_note'] = is_per_share_or_note_label(g['label'])
        cand_res = match_slfrs_candidate(
            g['label'],
            g['statement_type'],
            prof_fields,
            is_contradictory_fn=is_contradictory_field_candidate,
        )
        g['review_reason'] = (
            'missing_core_field'
            if g.get('blocks_required_field')
            else (cand_res.get('reason') or 'low_confidence')
        )
        if reason and reason != 'all' and g['review_reason'] != reason:
            continue
        sym = g['symbols'][0] if g['symbols'] else None
        comp = get_company_by_symbol(sym) if sym else None
        g['company_name'] = comp.name if comp else (sym or '')
        g['default_sector_profile'] = select_profile_for_sector(comp.sector if comp else None)
        g['period_label'] = ''
        if g['report_ids']:
            db = get_db()
            rep_row = db.execute(
                'SELECT fiscal_year, period FROM reports WHERE id = ? LIMIT 1',
                (g['report_ids'][0],),
            ).fetchone()
            if rep_row:
                g['period_label'] = f"FY{rep_row['fiscal_year']} {rep_row['period']}"
        filtered_groups.append(g)
    return filtered_groups


def _values_equal(a: Optional[float], b: Optional[float]) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    tol = max(1e-6, abs(a) * 1e-6)
    return abs(a - b) <= tol


def run_regression_guard() -> Dict[str, Any]:
    failures: List[Dict[str, Any]] = []
    golden_checked = False

    if GOLDEN_DIALOG_PATH.exists():
        golden = json.loads(GOLDEN_DIALOG_PATH.read_text(encoding='utf-8'))
        sha = str(golden.get('pdf_sha256') or '')
        resolved = resolve_library_pdf_path(sha, golden.get('pdf_path'))
        if resolved and Path(resolved).exists():
            golden_checked = True
            sym = str(golden['symbol'])
            comp = get_company_by_symbol(sym)
            prices = get_prices_by_symbol(sym)
            res = extract_pdf(
                resolved,
                company=comp,
                prices=prices,
                symbol=sym,
                fiscal_year_hint=golden.get('fiscal_year'),
                period_hint=golden.get('period'),
            )
            expected_status = str(golden.get('extraction_status') or 'auto_verified')
            if res.extraction_status != expected_status:
                failures.append(
                    {
                        'target': f'golden:{sym}',
                        'reason': f'status {res.extraction_status} != {expected_status}',
                    }
                )
            per_share = set(golden.get('per_share_fields') or ())
            mult = float(golden.get('unit_multiplier') or 1000)
            expected_map = dict(golden.get('expected_group_current') or {})
            if not expected_map and golden.get('group_current_thousands'):
                for k, v in golden['group_current_thousands'].items():
                    expected_map[k] = float(v) if k in per_share else float(v) * mult
            for fname, exp_val in expected_map.items():
                got_val = res.group_current.get(fname)
                if not _values_equal(got_val, exp_val):
                    failures.append(
                        {
                            'target': f'golden:{sym}:{fname}',
                            'reason': f'value {got_val} != {exp_val}',
                        }
                    )

    db = get_db()
    verified_rows = db.execute(
        """SELECT id, symbol, fiscal_year, period, pdf_path, extraction_status,
                  revenue, net_profit, total_assets, total_equity, total_liabilities, eps, operating_cash_flow
           FROM reports
           WHERE extraction_status = 'auto_verified' AND pdf_path IS NOT NULL
           ORDER BY symbol, fiscal_year, period"""
    ).fetchall()

    checked = 0
    for r in verified_rows:
        pdf_p = str(r['pdf_path'])
        if not Path(pdf_p).exists():
            continue
        checked += 1
        sym = str(r['symbol'])
        comp = get_company_by_symbol(sym)
        prices = get_prices_by_symbol(sym)
        stored = list_reports_by_symbol(sym)
        related = list_related_share_classes(sym)
        latest_prices = {
            rc.symbol: (lp.close if (lp := get_latest_price(rc.symbol)) else None) for rc in related
        }
        if prices:
            latest_prices[sym] = prices[-1].close
        res = extract_pdf(
            pdf_p,
            company=comp,
            prices=prices,
            symbol=sym,
            fiscal_year_hint=r['fiscal_year'],
            period_hint=r['period'],
            stored_reports=stored,
            related_companies=related,
            latest_prices_by_symbol=latest_prices,
        )
        if res.extraction_status != 'auto_verified':
            failures.append(
                {
                    'target': f"{sym} {r['fiscal_year']} {r['period']}",
                    'reason': f'status regressed to {res.extraction_status}',
                }
            )
            continue
        rp = res.report_payload or {}
        for f in REGRESSION_FIELDS:
            if not _values_equal(rp.get(f), r[f]):
                failures.append(
                    {
                        'target': f"{sym} {r['fiscal_year']} {r['period']}:{f}",
                        'reason': f'value {rp.get(f)} != {r[f]}',
                    }
                )
                break

    return {
        'passed': len(failures) == 0,
        'golden_checked': golden_checked,
        'checked_reports': checked,
        'failures': failures,
    }


def approve_label_decisions(req: ApproveLabelsRequest) -> Dict[str, Any]:
    if not req.decisions:
        raise ValueError('No decisions supplied')
    for d in req.decisions:
        validate_decision(d)

    batch_id = str(uuid.uuid4())
    created_aliases: List[Dict[str, Any]] = []
    affected_report_ids: Set[str] = set()
    touched_groups: List[Tuple[str, str, Optional[str]]] = []

    for d in req.decisions:
        norm = normalize_label(d.raw_label)
        if d.target_field == 'later':
            update_unmapped_label_status(
                normalized_label=d.raw_label,
                statement_type=d.statement_type,
                section=d.section,
                new_status='later',
            )
            touched_groups.append((d.raw_label, d.statement_type, d.section))
            continue
        alias_row = insert_learned_alias(
            raw_label=d.raw_label,
            normalized_label=norm,
            section=d.section,
            statement_type=d.statement_type,
            target_field=d.target_field,
            scope=d.scope,
            scope_value=d.scope_value,
            batch_id=batch_id,
        )
        created_aliases.append(alias_row)
        new_st = 'ignored' if d.target_field == 'ignore' else 'approved'
        update_unmapped_label_status(
            normalized_label=d.raw_label,
            statement_type=d.statement_type,
            section=d.section,
            new_status=new_st,
        )
        touched_groups.append((d.raw_label, d.statement_type, d.section))
        affected_report_ids.update(d.report_ids)

    guard_result: Optional[Dict[str, Any]] = None
    if req.run_regression_guard:
        try:
            guard_result = run_regression_guard()
        except Exception as exc:
            logger.exception('Regression guard failed with exception; rolling back batch %s', batch_id)
            db = get_db()
            with transaction(db):
                db.execute('DELETE FROM learned_aliases WHERE batch_id = ?', (batch_id,))
            for raw_lbl, stmt_t, sec in touched_groups:
                update_unmapped_label_status(
                    normalized_label=raw_lbl,
                    statement_type=stmt_t,
                    section=sec,
                    new_status='pending',
                )
            raise ApprovalRollbackError(f'Regression guard error (rolled back): {exc}') from exc

        if not guard_result['passed']:
            revoked_cnt = revoke_learned_alias_batch(batch_id, reason='regression_guard_auto_revoke')
            for raw_lbl, stmt_t, sec in touched_groups:
                update_unmapped_label_status(
                    normalized_label=raw_lbl,
                    statement_type=stmt_t,
                    section=sec,
                    new_status='pending',
                )
            return {
                'batch_id': batch_id,
                'approved_count': 0,
                'auto_revoked': True,
                'revoked_count': revoked_cnt,
                'regression_guard': guard_result,
                'status_changes': [],
                'stats': get_learning_card_stats(),
            }

    status_changes: List[Dict[str, Any]] = []
    if req.reextract_affected and affected_report_ids:
        db = get_db()
        placeholders = ','.join('?' for _ in affected_report_ids)
        rows = db.execute(
            f"""SELECT id, symbol, fiscal_year, period, pdf_path, extraction_status
                FROM reports
                WHERE id IN ({placeholders}) AND pdf_path IS NOT NULL""",
            tuple(affected_report_ids),
        ).fetchall()
        for r in rows:
            pdf_p = str(r['pdf_path'])
            if not Path(pdf_p).exists():
                continue
            comp = get_company_by_symbol(str(r['symbol']))
            if comp is None:
                continue
            prices = get_prices_by_symbol(comp.symbol)
            res, _ = extract_and_save_pdf(
                pdf_p,
                company=comp,
                prices=prices,
                fiscal_year_hint=r['fiscal_year'],
                period_hint=r['period'],
                recompute=False,
            )
            status_changes.append(
                {
                    'report_id': str(r['id']),
                    'symbol': comp.symbol,
                    'fiscal_year': r['fiscal_year'],
                    'period': r['period'],
                    'old_status': str(r['extraction_status'] or 'unknown'),
                    'new_status': res.extraction_status,
                }
            )

    return {
        'batch_id': batch_id,
        'approved_count': len(created_aliases),
        'created_alias_ids': [a['id'] for a in created_aliases],
        'auto_revoked': False,
        'revoked_count': 0,
        'regression_guard': guard_result,
        'status_changes': status_changes,
        'stats': get_learning_card_stats(),
    }


def revoke_alias_and_reopen(alias_id: str, reason: str = 'user_revoked') -> Dict[str, Any]:
    aliases = [a for a in list_learned_aliases() if a['id'] == alias_id]
    ok = revoke_learned_alias(alias_id, reason=reason)
    if ok and aliases:
        a = aliases[0]
        still_active = any(
            x['id'] != alias_id
            and x['status'] == 'active'
            and x['normalized_label'] == a['normalized_label']
            and x['statement_type'] == a['statement_type']
            and (x.get('section') or '') == (a.get('section') or '')
            for x in list_learned_aliases(status='active')
        )
        if not still_active:
            update_unmapped_label_status(
                normalized_label=str(a['raw_label']),
                statement_type=str(a['statement_type']),
                section=a.get('section'),
                new_status='pending',
            )
    return {'revoked': ok, 'stats': get_learning_card_stats()}


_PAGE_IMAGE_CACHE: Dict[Tuple[str, int, Tuple[float, ...], str], str] = {}
_PAGE_IMAGE_CACHE_MAX = 128


def _render_page_highlight_data_url(
    pdf_path: str,
    page_index: int,
    bbox: List[float],
    search_label: Optional[str] = None,
) -> Optional[str]:
    if not pdf_path or not Path(pdf_path).exists() or page_index < 1:
        return None
    cache_key = (
        str(pdf_path),
        int(page_index),
        tuple(round(float(x), 1) for x in bbox) if len(bbox) == 4 else (),
        (search_label or '').strip().lower(),
    )
    cached = _PAGE_IMAGE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        doc = pymupdf.open(pdf_path)
    except Exception:
        return None
    try:
        if page_index > len(doc):
            return None
        page = doc[page_index - 1]
        page_rect = page.rect
        eff_bbox = list(bbox) if len(bbox) == 4 else []
        if not eff_bbox and search_label:
            try:
                hits = page.search_for(search_label.strip())
                if hits:
                    r0 = hits[0]
                    eff_bbox = [float(r0.x0), float(r0.y0), float(r0.x1), float(r0.y1)]
            except Exception:
                eff_bbox = []

        clip_rect = None
        if len(eff_bbox) == 4:
            x0, y0, x1, y1 = (float(eff_bbox[0]), float(eff_bbox[1]), float(eff_bbox[2]), float(eff_bbox[3]))
            if x1 > x0 and y1 > y0:
                rect = pymupdf.Rect(max(float(page_rect.x0), x0 - 4.0), max(float(page_rect.y0), y0 - 3.0), min(float(page_rect.x1), x1 + 4.0), min(float(page_rect.y1), y1 + 3.0))
                if not rect.is_empty and rect.width > 0 and rect.height > 0:
                    page.draw_rect(rect, color=(0.9, 0.35, 0.0), fill=(1.0, 0.92, 0.4), fill_opacity=0.38, width=1.8)
                cand_clip = pymupdf.Rect(
                    max(float(page_rect.x0), 14.0),
                    max(float(page_rect.y0), y0 - 52.0),
                    min(float(page_rect.x1), float(page_rect.x1) - 14.0),
                    min(float(page_rect.y1), y1 + 52.0),
                )
                if not cand_clip.is_empty and cand_clip.width > 10 and cand_clip.height > 10:
                    clip_rect = cand_clip

        matrix = pymupdf.Matrix(2.0, 2.0) if clip_rect is not None else pymupdf.Matrix(1.2, 1.2)
        pix = page.get_pixmap(clip=clip_rect, matrix=matrix, alpha=False)
        b64 = base64.b64encode(pix.tobytes('png')).decode('ascii')
        data_url = f'data:image/png;base64,{b64}'
        if len(_PAGE_IMAGE_CACHE) >= _PAGE_IMAGE_CACHE_MAX:
            _PAGE_IMAGE_CACHE.pop(next(iter(_PAGE_IMAGE_CACHE)))
        _PAGE_IMAGE_CACHE[cache_key] = data_url
        return data_url
    except Exception:
        return None
    finally:
        doc.close()


def _build_anchor_cross_checks(target_field: str, res: Any) -> Dict[str, Any]:
    vi = res.validator_inputs
    if target_field in ('eps_basic', 'eps_diluted'):
        return {
            'kind': 'eps',
            'reported_eps': vi.reported_eps if vi else None,
            'implied_eps': round(vi.implied_eps, 4) if (vi and vi.implied_eps is not None) else None,
            'eps_diff_pct': round(vi.eps_diff_pct, 2) if (vi and vi.eps_diff_pct is not None) else None,
            'profit_attributable': vi.profit_attributable_owners if vi else None,
            'shares_used': vi.shares_used if vi else None,
        }
    if target_field in ('operating_cash_flow', 'investing_cash_flow', 'financing_cash_flow'):
        primary = res.group_current if res.level == 'Group' else res.company_current
        ocf = primary.get('operating_cash_flow')
        icf = primary.get('investing_cash_flow')
        fcf = primary.get('financing_cash_flow')
        sum_three = (ocf or 0.0) + (icf or 0.0) + (fcf or 0.0) if any(v is not None for v in (ocf, icf, fcf)) else None
        return {
            'kind': 'cash_flow',
            'opening_cash': primary.get('cash_at_beginning'),
            'net_change': primary.get('net_increase_in_cash'),
            'fx_effect': primary.get('fx_translation_cash'),
            'closing_cash': primary.get('cash_at_end'),
            'sum_of_three_activities': sum_three,
        }
    return {
        'kind': 'validators',
        'failed_codes': [v.code for v in res.validation_issues],
        'failed_messages': [v.message for v in res.validation_issues],
    }


def preview_label_decision(
    decision: LabelDecisionInput,
    *,
    render_images: bool = True,
) -> Dict[str, Any]:
    norm = normalize_label(decision.raw_label)
    contradictory = is_contradictory_field_candidate(norm, decision.target_field)
    per_share_blocked = is_per_share_or_note_label(decision.raw_label) and decision.target_field not in NON_MONEY_FIELDS

    if decision.target_field != 'ignore':
        try:
            validate_decision(decision)
        except ValueError as exc:
            return {
                'raw_label': decision.raw_label,
                'target_field': decision.target_field,
                'verdict': 'Unsafe',
                'verdict_reason': str(exc),
                'reports': [],
            }

    db = get_db()
    rows: List[Any] = []
    if decision.report_ids:
        placeholders = ','.join('?' for _ in decision.report_ids)
        rows = db.execute(
            f"""SELECT id, symbol, fiscal_year, period, pdf_path, extraction_status
                FROM reports
                WHERE id IN ({placeholders}) AND pdf_path IS NOT NULL
                ORDER BY symbol, fiscal_year, period""",
            tuple(decision.report_ids),
        ).fetchall()
    elif decision.scope == 'company' and decision.scope_value:
        rows = db.execute(
            """SELECT id, symbol, fiscal_year, period, pdf_path, extraction_status
               FROM reports
               WHERE symbol = ? AND extraction_status = 'needs_review' AND pdf_path IS NOT NULL
               ORDER BY fiscal_year, period""",
            (decision.scope_value,),
        ).fetchall()

    proposed_alias = {
        'raw_label': decision.raw_label,
        'normalized_label': norm,
        'section': decision.section,
        'statement_type': decision.statement_type,
        'target_field': decision.target_field,
        'scope': decision.scope,
        'scope_value': decision.scope_value,
        'status': 'active',
    }

    report_previews: List[Dict[str, Any]] = []
    for idx, r in enumerate(rows[:3]):
        pdf_p = str(r['pdf_path'])
        if not Path(pdf_p).exists():
            resolved = resolve_library_pdf_path('', pdf_p)
            if resolved and Path(resolved).exists():
                pdf_p = resolved
            else:
                continue
        sym = str(r['symbol'])
        comp = get_company_by_symbol(sym)
        prices = get_prices_by_symbol(sym)
        stored = list_reports_by_symbol(sym)
        related = list_related_share_classes(sym)
        latest_prices = {
            rc.symbol: (lp.close if (lp := get_latest_price(rc.symbol)) else None) for rc in related
        }
        if prices:
            latest_prices[sym] = prices[-1].close

        before_res = extract_pdf(
            pdf_p,
            company=comp,
            prices=prices,
            symbol=sym,
            fiscal_year_hint=r['fiscal_year'],
            period_hint=r['period'],
            stored_reports=stored,
            related_companies=related,
            latest_prices_by_symbol=latest_prices,
        )
        after_res = extract_pdf(
            pdf_p,
            company=comp,
            prices=prices,
            symbol=sym,
            fiscal_year_hint=r['fiscal_year'],
            period_hint=r['period'],
            stored_reports=stored,
            related_companies=related,
            latest_prices_by_symbol=latest_prices,
            extra_learned_aliases=[proposed_alias],
        )

        lvl_key = after_res.level.lower()
        prov = after_res.provenance.get(f'{lvl_key}.current.{decision.target_field}')
        if prov is None:
            prov = next(
                (pv for pv in after_res.provenance.values() if pv.field_name == decision.target_field),
                None,
            )

        before_failed = [v.code for v in before_res.validation_issues]
        after_failed = [v.code for v in after_res.validation_issues]
        new_failures = [c for c in after_failed if c not in before_failed]

        before_primary = before_res.group_current if before_res.level == 'Group' else before_res.company_current
        after_primary = after_res.group_current if after_res.level == 'Group' else after_res.company_current
        other_changed: List[Dict[str, Any]] = []
        for fname in sorted(set(before_primary.keys()) | set(after_primary.keys())):
            if fname == decision.target_field:
                continue
            bv = before_primary.get(fname)
            av = after_primary.get(fname)
            if not _values_equal(bv, av):
                other_changed.append({'field_name': fname, 'before': bv, 'after': av})

        if contradictory or per_share_blocked or new_failures or other_changed:
            verdict = 'Unsafe'
            reason = (
                'Contradictory or per-share guard triggered'
                if (contradictory or per_share_blocked)
                else (f'New validator failure(s): {", ".join(new_failures)}' if new_failures else 'Unexpected side-effect on other fields')
            )
        elif decision.target_field != 'ignore' and prov is None:
            verdict = 'Warning'
            reason = 'Alias did not match a new value (field already matched by JSON rule or row missing)'
        elif after_res.extraction_status == 'auto_verified' or len(after_failed) < len(before_failed):
            verdict = 'Safe'
            reason = (
                f'Status improved {before_res.extraction_status} -> {after_res.extraction_status}'
                if after_res.extraction_status != before_res.extraction_status
                else 'Validators pass with reduced failures'
            )
        elif not after_failed:
            verdict = 'Safe'
            reason = 'All validators pass'
        else:
            verdict = 'Warning'
            reason = f'No new failures, but report remains {after_res.extraction_status} ({", ".join(after_failed)})'

        fallback_page = prov.page_index if prov is not None else None
        if fallback_page is None:
            ul_row = db.execute(
                'SELECT page FROM unmapped_labels WHERE report_id = ? AND LOWER(TRIM(label)) = ? LIMIT 1',
                (str(r['id']), decision.raw_label.strip().lower()),
            ).fetchone()
            if ul_row and ul_row['page']:
                fallback_page = int(ul_row['page'])

        page_img = (
            _render_page_highlight_data_url(
                pdf_p,
                fallback_page,
                prov.bbox if prov is not None else [],
                search_label=decision.raw_label,
            )
            if (render_images and idx == 0 and fallback_page is not None)
            else None
        )
        final_val = after_primary.get(decision.target_field) if decision.target_field != 'ignore' else None
        report_previews.append(
            {
                'report_id': str(r['id']),
                'symbol': sym,
                'fiscal_year': after_res.fiscal_year,
                'period': after_res.period,
                'status_before': before_res.extraction_status,
                'status_after': after_res.extraction_status,
                'failed_before': before_failed,
                'failed_after': after_failed,
                'column_used': f'{after_res.level} ({prov.period_role if prov else "current"})',
                'matched_row_label': prov.source_line_text if prov else None,
                'page_index': prov.page_index if prov else None,
                'bbox': prov.bbox if prov else [],
                'page_image_data_url': page_img,
                'raw_value': prov.raw_text if prov else None,
                'unit_multiplier': 1 if decision.target_field in NON_MONEY_FIELDS else (after_res.unit_multiplier or 1),
                'final_value': final_val,
                'anchor_checks': _build_anchor_cross_checks(decision.target_field, after_res),
                'other_changed_fields': other_changed,
                'verdict': verdict,
                'verdict_reason': reason,
            }
        )

    if any(rp['verdict'] == 'Unsafe' for rp in report_previews) or contradictory or per_share_blocked:
        overall_verdict = 'Unsafe'
    elif any(rp['verdict'] == 'Safe' for rp in report_previews):
        overall_verdict = 'Safe'
    else:
        overall_verdict = 'Warning'

    return {
        'raw_label': decision.raw_label,
        'target_field': decision.target_field,
        'scope': decision.scope,
        'scope_value': decision.scope_value,
        'verdict': overall_verdict,
        'verdict_reason': report_previews[0]['verdict_reason'] if report_previews else 'No affected reports found',
        'reports': report_previews,
    }


def preview_all_blockers() -> Dict[str, Any]:
    blockers = get_review_queue(blocks_only=True, limit=25)
    rows: List[Dict[str, Any]] = []
    for g in blockers:
        sym = g['symbols'][0] if g['symbols'] else ''
        best_hint = g['hints'][0] if g['hints'] else None
        if not best_hint:
            rows.append(
                {
                    'raw_label': g['label'],
                    'statement_type': g['statement_type'],
                    'section': g['section'],
                    'symbols': g['symbols'],
                    'report_ids': g['report_ids'],
                    'suggested_field': '',
                    'hint_score': 0.0,
                    'scope': 'company',
                    'scope_value': sym,
                    'verdict': 'Warning',
                    'verdict_reason': 'No non-contradictory field suggestion',
                    'status_before': 'needs_review',
                    'status_after': 'needs_review',
                }
            )
            continue

        d = LabelDecisionInput(
            raw_label=g['label'],
            statement_type=g['statement_type'],
            section=g['section'],
            target_field=best_hint['field_name'],
            scope='company',
            scope_value=sym,
            report_ids=g['report_ids'],
        )
        try:
            prev = preview_label_decision(d, render_images=False)
        except Exception as exc:
            rows.append(
                {
                    'raw_label': g['label'],
                    'statement_type': g['statement_type'],
                    'section': g['section'],
                    'symbols': g['symbols'],
                    'report_ids': g['report_ids'],
                    'suggested_field': best_hint['field_name'],
                    'hint_score': best_hint['score'],
                    'scope': 'company',
                    'scope_value': sym,
                    'verdict': 'Warning',
                    'verdict_reason': f'Preview skipped: {exc}',
                    'status_before': 'needs_review',
                    'status_after': 'needs_review',
                }
            )
            continue
        first_rep = prev['reports'][0] if prev['reports'] else None
        rows.append(
            {
                'raw_label': g['label'],
                'statement_type': g['statement_type'],
                'section': g['section'],
                'symbols': g['symbols'],
                'report_ids': g['report_ids'],
                'suggested_field': best_hint['field_name'],
                'hint_score': best_hint['score'],
                'scope': 'company',
                'scope_value': sym,
                'verdict': prev['verdict'],
                'verdict_reason': prev['verdict_reason'],
                'status_before': first_rep['status_before'] if first_rep else 'needs_review',
                'status_after': first_rep['status_after'] if first_rep else 'needs_review',
            }
        )
    return {'items': rows, 'safe_count': sum(1 for r in rows if r['verdict'] == 'Safe')}


def import_learned_aliases(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    imported = 0
    skipped = 0
    errors: List[str] = []
    existing = {
        (a['normalized_label'], a['statement_type'], a.get('section') or '', a['scope'], a.get('scope_value') or '')
        for a in list_learned_aliases(status='active')
    }
    for item in items:
        try:
            d = LabelDecisionInput(
                raw_label=str(item.get('raw_label') or ''),
                statement_type=str(item.get('statement_type') or ''),
                section=item.get('section'),
                target_field=str(item.get('target_field') or ''),
                scope=str(item.get('scope') or 'company'),
                scope_value=item.get('scope_value'),
            )
            validate_decision(d)
            norm = normalize_label(d.raw_label)
            key = (norm, d.statement_type, d.section or '', d.scope, d.scope_value or '')
            if key in existing:
                skipped += 1
                continue
            insert_learned_alias(
                raw_label=d.raw_label,
                normalized_label=norm,
                section=d.section,
                statement_type=d.statement_type,
                target_field=d.target_field,
                scope=d.scope,
                scope_value=d.scope_value,
                batch_id='import',
            )
            existing.add(key)
            imported += 1
        except Exception as exc:
            errors.append(str(exc))
    return {'imported': imported, 'skipped': skipped, 'errors': errors, 'stats': get_learning_card_stats()}


def seed_layout_memory_from_verified() -> Dict[str, Any]:
    db = get_db()
    rows = db.execute(
        """SELECT id, symbol, fiscal_year, period, pdf_path
           FROM reports
           WHERE extraction_status = 'auto_verified' AND pdf_path IS NOT NULL
           ORDER BY symbol, fiscal_year, period"""
    ).fetchall()
    indexed_reports = 0
    templates_saved = 0
    for r in rows:
        pdf_p = str(r['pdf_path'])
        if not Path(pdf_p).exists():
            resolved = resolve_library_pdf_path('', pdf_p)
            if resolved and Path(resolved).exists():
                pdf_p = resolved
            else:
                continue
        sym = str(r['symbol'])
        comp = get_company_by_symbol(sym)
        if comp is None:
            continue
        prices = get_prices_by_symbol(sym)
        res = extract_pdf(
            pdf_p,
            company=comp,
            prices=prices,
            symbol=sym,
            fiscal_year_hint=r['fiscal_year'],
            period_hint=r['period'],
        )
        if res.extraction_status != 'auto_verified':
            continue
        indexed_reports += 1
        for stmt_key, snap in res.layout_snapshot.items():
            upsert_layout_memory(
                symbol=sym,
                statement_type=stmt_key,
                fingerprint_hash=str(snap['fingerprint_hash']),
                labels=list(snap['labels']),
                mappings=list(snap['mappings']),
                source_report_id=str(r['id']),
            )
            templates_saved += 1
    return {
        'indexed_reports': indexed_reports,
        'templates_saved': templates_saved,
        'stats': get_learning_card_stats(),
    }


_ACCOUNTING_UNIT_ERROR_CODES = {
    'unit_mismatch',
    'eps_consistency_mismatch',
    'component_sum_mismatch',
    'profit_attribution_mismatch',
    'balance_sheet_imbalance',
    'company_balance_sheet_imbalance',
    'cash_flow_reconciliation_mismatch',
    'comparative_mismatch',
    'sign_and_range_sanity',
    'q_sum_vs_annual_mismatch',
    'period_column_ambiguous',
}


def get_needs_review_blocker_breakdown() -> Dict[str, Any]:
    db = get_db()
    auto_verified_count = int(
        db.execute("SELECT COUNT(*) FROM reports WHERE extraction_status = 'auto_verified'").fetchone()[0]
    )
    needs_rows = db.execute(
        "SELECT id, symbol, extraction_checks_json FROM reports WHERE extraction_status = 'needs_review'"
    ).fetchall()
    pending_unmapped = int(
        db.execute("SELECT COUNT(*) FROM unmapped_labels WHERE status = 'pending'").fetchone()[0]
    )
    pending_blocking = int(
        db.execute(
            "SELECT COUNT(*) FROM unmapped_labels WHERE status = 'pending' AND blocks_required_field = 1"
        ).fetchone()[0]
    )

    error_code_counts: Dict[str, int] = {}
    blocked_by_unmapped = 0
    blocked_by_accounting_or_units = 0
    blocked_by_scanned_pdf = 0

    for row in needs_rows:
        try:
            checks = json.loads(row['extraction_checks_json'] or '[]')
        except Exception:
            checks = []
        err_codes = {
            str(c.get('code') or 'unknown')
            for c in checks
            if isinstance(c, dict) and c.get('severity', 'error') == 'error'
        }
        for code in err_codes:
            error_code_counts[code] = error_code_counts.get(code, 0) + 1
        if 'scanned_pdf_unsupported' in err_codes:
            blocked_by_scanned_pdf += 1
        if 'alias_not_found' in err_codes or 'statement_not_found' in err_codes:
            blocked_by_unmapped += 1
        if err_codes & _ACCOUNTING_UNIT_ERROR_CODES:
            blocked_by_accounting_or_units += 1

    sorted_codes = dict(sorted(error_code_counts.items(), key=lambda x: x[1], reverse=True))
    return {
        'total_auto_verified_reports': auto_verified_count,
        'total_needs_review_reports': len(needs_rows),
        'blocked_by_unmapped_labels': blocked_by_unmapped,
        'blocked_by_accounting_or_units': blocked_by_accounting_or_units,
        'blocked_by_scanned_pdf': blocked_by_scanned_pdf,
        'pending_unmapped_rows': pending_unmapped,
        'pending_blocking_rows': pending_blocking,
        'error_code_counts': sorted_codes,
    }


def reevaluate_needs_review_reports(
    *,
    reextract_pdfs: bool = False,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    db = get_db()
    prof_fields = load_alias_profile('general').get('fields') or {}

    pending_rows = db.execute(
        "SELECT id, label, section, statement_type FROM unmapped_labels WHERE status = 'pending'"
    ).fetchall()

    noise_ids: List[str] = []
    resolved_ids: List[str] = []
    cache: Dict[Tuple[str, str, str], str] = {}

    for row in pending_rows:
        lbl = str(row['label'] or '')
        sec = str(row['section'] or '')
        stmt = str(row['statement_type'] or '')
        key = (stmt, sec, lbl.strip().lower())
        outcome = cache.get(key)
        if outcome is None:
            if is_non_review_noise_label(lbl, row['section'], statement_type=stmt):
                outcome = 'ignored'
            else:
                cand = match_slfrs_candidate(
                    lbl,
                    stmt,
                    prof_fields,
                    is_contradictory_fn=is_contradictory_field_candidate,
                )
                outcome = 'resolved' if (cand.get('matched_field') and cand.get('reason') is None) else 'keep'
            cache[key] = outcome
        if outcome == 'ignored':
            noise_ids.append(str(row['id']))
        elif outcome == 'resolved':
            resolved_ids.append(str(row['id']))

    with transaction(db):
        for i in range(0, len(noise_ids), 500):
            chunk = noise_ids[i : i + 500]
            ph = ','.join('?' for _ in chunk)
            db.execute(f"UPDATE unmapped_labels SET status = 'ignored' WHERE id IN ({ph})", tuple(chunk))
        for i in range(0, len(resolved_ids), 500):
            chunk = resolved_ids[i : i + 500]
            ph = ','.join('?' for _ in chunk)
            db.execute(f"UPDATE unmapped_labels SET status = 'resolved' WHERE id IN ({ph})", tuple(chunk))

        core_complete_rows = db.execute(
            """
            SELECT id FROM reports
            WHERE (revenue IS NOT NULL OR net_interest_income IS NOT NULL)
              AND (ebit IS NOT NULL OR profit_before_tax IS NOT NULL)
              AND (net_profit IS NOT NULL OR profit_attributable_to_parent IS NOT NULL)
              AND eps IS NOT NULL
              AND total_assets IS NOT NULL
              AND total_equity IS NOT NULL
              AND total_liabilities IS NOT NULL
              AND operating_cash_flow IS NOT NULL
            """
        ).fetchall()
        core_complete_ids = [str(r['id']) for r in core_complete_rows]
        for i in range(0, len(core_complete_ids), 500):
            chunk = core_complete_ids[i : i + 500]
            ph = ','.join('?' for _ in chunk)
            db.execute(
                f"UPDATE unmapped_labels SET blocks_required_field = 0 WHERE status = 'pending' AND blocks_required_field = 1 AND report_id IN ({ph})",
                tuple(chunk),
            )

    reextracted_reports = 0
    upgraded_to_verified = 0
    if reextract_pdfs:
        q = """
            SELECT id, symbol, fiscal_year, period, pdf_path
            FROM reports
            WHERE extraction_status = 'needs_review' AND pdf_path IS NOT NULL
            ORDER BY symbol, fiscal_year, period
        """
        rep_rows = db.execute(f'{q} LIMIT ?', (int(limit),)).fetchall() if limit else db.execute(q).fetchall()
        for r in rep_rows:
            pdf_p = str(r['pdf_path'])
            if not Path(pdf_p).exists():
                resolved_p = resolve_library_pdf_path('', pdf_p)
                if resolved_p and Path(resolved_p).exists():
                    pdf_p = resolved_p
                else:
                    continue
            comp = get_company_by_symbol(str(r['symbol']))
            if comp is None:
                continue
            prices = get_prices_by_symbol(str(r['symbol']))
            ext_res, _ = extract_and_save_pdf(
                pdf_p,
                company=comp,
                prices=prices,
                fiscal_year_hint=r['fiscal_year'],
                period_hint=r['period'],
                recompute=False,
            )
            reextracted_reports += 1
            if ext_res.extraction_status == 'auto_verified':
                upgraded_to_verified += 1
        if upgraded_to_verified > 0:
            from .recompute import recompute_all_scores

            recompute_all_scores()

    return {
        'ignored_noise_rows': len(noise_ids),
        'resolved_unmapped_rows': len(resolved_ids),
        'reextracted_reports': reextracted_reports,
        'upgraded_to_verified': upgraded_to_verified,
        'blocker_breakdown': get_needs_review_blocker_breakdown(),
        'stats': get_learning_card_stats(),
    }
