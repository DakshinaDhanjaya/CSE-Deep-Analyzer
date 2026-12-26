"""Quota-safe Python -> AI waterfall recovery engine.

Runs deterministic Local Python extraction FIRST (0 API cost) on every target
report/company and falls back to Tier-3 AI recovery ONLY when Python fails or
leaves the report ``needs_review`` / unverified. If AI hits a quota, rate-limit,
key, or offline boundary, sets ``ai_quota_exhausted=True`` and keeps processing
remaining items in Python-only mode without crashing or aborting the batch.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..db.companies import list_companies
from ..db.connection import get_db
from ..db.prices import get_prices_by_symbol
from ..db.settings import get_settings
from ..extraction.key_pool import select_ordered_keys
from ..extraction.pipeline import extract_and_save_pdf
from .job_runtime import JobControl, PDF_EXTRACT_SEM
from .ops_jobs import get_ops_job_control, update_ops_job
from .pipeline_counts import load_deduplicated_classified_reports
from .recompute import recompute_all_scores
from .tier3_backfill import retry_single_report_tier3

logger = logging.getLogger(__name__)

_QUOTA_OR_UNAVAILABLE_MARKERS = (
    '429',
    'resource_exhausted',
    'quota',
    'rate_limit',
    'rate limit',
    'no_eligible_api_keys',
    'no active api keys',
    'offline',
    'invalid_key',
    '401',
    '403',
    'api key',
)


def is_quota_or_unavailable_error(err_text: Optional[str]) -> bool:
    low = (err_text or '').lower()
    return any(tok in low for tok in _QUOTA_OR_UNAVAILABLE_MARKERS)


def _is_resolved_status(status_val: Optional[str], ext_status_val: Optional[str]) -> bool:
    st = (status_val or '').strip().lower()
    est = (ext_status_val or '').strip().lower()
    return st == 'valid' or est == 'auto_verified'


def _select_waterfall_candidates(
    *,
    symbols: Optional[Sequence[str]] = None,
    report_ids: Optional[Sequence[str]] = None,
    bucket: Optional[str] = None,
    error_code: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    include_verified: bool = False,
) -> List[Dict[str, Any]]:
    items = load_deduplicated_classified_reports()
    sym_set = {s.strip().upper() for s in (symbols or []) if s and s.strip()}
    rid_set = {r.strip() for r in (report_ids or []) if r and r.strip()}

    filtered: List[Dict[str, Any]] = []
    for x in items:
        if (x.get('units_source') or '').lower() == 'manual':
            continue
        if rid_set and str(x['id']) not in rid_set:
            continue
        if sym_set and str(x['symbol']).upper() not in sym_set:
            continue
        if not include_verified and not rid_set and x['extraction_status'] == 'auto_verified':
            continue
        if bucket in ('partial', 'unverified', 'complete') and x['bucket'] != bucket:
            continue
        if error_code and error_code.strip() and error_code.strip() not in (x.get('error_codes') or []):
            continue
        if search and search.strip():
            q = search.strip().lower()
            if q not in str(x['symbol']).lower() and q not in str(x['fiscal_year']):
                continue
        if not x.get('pdf_path'):
            continue
        filtered.append(x)

    # Prioritize partial filings (closest to verified) and newest fiscal years
    filtered.sort(
        key=lambda x: (
            0 if x['bucket'] == 'partial' else 1,
            -int(x.get('core_fields_count') or 0),
            -int(x.get('fiscal_year') or 0),
            str(x.get('symbol') or ''),
        )
    )
    eff_limit = max(1, min(500, int(limit or 50)))
    return filtered[:eff_limit]


def _run_python_stage(
    cand: Dict[str, Any],
    company: Any,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """Run deterministic local Python PDF extraction (0 API) outside DB write txns.

    Returns ``(resolved, after_status, error_message)``.
    """
    pdf_path = str(cand.get('pdf_path') or '')
    if not pdf_path or not os.path.exists(pdf_path):
        return False, str(cand.get('extraction_status') or 'needs_review'), 'PDF file missing on disk'

    sym = str(cand['symbol'])
    prices = get_prices_by_symbol(sym, 120)
    try:
        with PDF_EXTRACT_SEM:
            ext_res, saved = extract_and_save_pdf(
                pdf_path,
                company=company,
                prices=prices,
                fiscal_year_hint=cand.get('fiscal_year'),
                period_hint=cand.get('period'),
                recompute=False,
                gemini_fallback=False,
            )
    except Exception as exc:
        return False, str(cand.get('extraction_status') or 'needs_review'), str(exc)[:200]

    # Check persisted status (or extraction result)
    saved_status = getattr(saved, 'status', None) if saved is not None else None
    saved_ext = getattr(saved, 'extraction_status', None) if saved is not None else getattr(ext_res, 'extraction_status', None)
    resolved = _is_resolved_status(saved_status, saved_ext)
    return resolved, str(saved_ext or saved_status or 'needs_review'), None


def recover_item_python_then_ai(
    cand: Dict[str, Any],
    company: Any,
    *,
    ai_quota_exhausted: bool = False,
    offline_mode: bool = False,
) -> Dict[str, Any]:
    """Execute the 2-stage Python -> AI waterfall on a single report row."""
    report_id = str(cand['id'])
    before_status = str(cand.get('extraction_status') or 'needs_review')

    # Stage 1 — Local Python Extract (0 API cost)
    py_resolved, py_after_status, py_err = _run_python_stage(cand, company)
    if py_resolved:
        return {
            'outcome': 'fixed_by_python',
            'resolved': True,
            'trigger_quota_exhausted': False,
            'before_status': before_status,
            'after_status': py_after_status or 'auto_verified',
            'fields_updated': 0,
            'summary': f'Fixed by Python (0 API) · {before_status} → {py_after_status or "auto_verified"}',
            'error_reason': None,
        }

    # Stage 2 — Conditional AI Recovery / Retry Fallback
    if offline_mode:
        return {
            'outcome': 'ai_quota_skipped',
            'resolved': False,
            'trigger_quota_exhausted': True,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': 'Offline mode — Python ran, AI fallback skipped',
            'error_reason': py_err or 'offline_mode',
        }

    if ai_quota_exhausted:
        return {
            'outcome': 'ai_quota_skipped',
            'resolved': False,
            'trigger_quota_exhausted': False,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': 'Python unresolved · AI skipped (quota exhausted)',
            'error_reason': py_err,
        }

    try:
        ai_res = retry_single_report_tier3(report_id)
    except Exception as exc:
        err_msg = str(exc)[:200]
        if is_quota_or_unavailable_error(err_msg):
            pool_has_more = False
            try:
                pool_has_more = bool(select_ordered_keys(is_image_only=False))
            except Exception:
                pool_has_more = False
            if not pool_has_more:
                return {
                    'outcome': 'ai_quota_skipped',
                    'resolved': False,
                    'trigger_quota_exhausted': True,
                    'before_status': before_status,
                    'after_status': py_after_status or before_status,
                    'fields_updated': 0,
                    'summary': f'AI quota/availability limit ({err_msg[:90]}) — skipped AI',
                    'error_reason': err_msg,
                }
            return {
                'outcome': 'still_unresolved',
                'resolved': False,
                'trigger_quota_exhausted': False,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': f'Single-key limit hit ({err_msg[:80]}) · pool still has ready keys',
                'error_reason': err_msg,
            }
        return {
            'outcome': 'still_unresolved',
            'resolved': False,
            'trigger_quota_exhausted': False,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': f'Unresolved · {err_msg[:120]}',
            'error_reason': err_msg,
        }

    if ai_res.get('ok'):
        after_st = str(ai_res.get('after_status') or 'auto_verified')
        f_upd = int(ai_res.get('fields_updated') or 0)
        suffix = f' (+{f_upd} field(s))' if f_upd > 0 else ''
        return {
            'outcome': 'fixed_by_ai',
            'resolved': True,
            'trigger_quota_exhausted': False,
            'before_status': before_status,
            'after_status': after_st,
            'fields_updated': f_upd,
            'summary': f'Fixed by AI fallback · {before_status} → {after_st}{suffix}',
            'error_reason': None,
        }

    ai_err = str(ai_res.get('error_reason') or ai_res.get('error') or ai_res.get('message') or 'AI verification failed')
    if is_quota_or_unavailable_error(ai_err):
        # Verify the pool genuinely has zero usable (key, model) pairs left before aborting AI fallback!
        pool_has_more = False
        try:
            pool_has_more = bool(select_ordered_keys(is_image_only=False))
        except Exception:
            pool_has_more = False
        if not pool_has_more:
            return {
                'outcome': 'ai_quota_skipped',
                'resolved': False,
                'trigger_quota_exhausted': True,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': f'AI pool exhausted ({ai_err[:90]}) — skipped AI',
                'error_reason': ai_err[:200],
            }
        # Other keys/models remain available in the pool -> treat only this item as unresolved, do NOT stop batch AI!
        return {
            'outcome': 'still_unresolved',
            'resolved': False,
            'trigger_quota_exhausted': False,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': f'Single-key limit hit ({ai_err[:80]}) · pool still has ready keys',
            'error_reason': ai_err[:200],
        }

    return {
        'outcome': 'still_unresolved',
        'resolved': False,
        'trigger_quota_exhausted': False,
        'before_status': before_status,
        'after_status': py_after_status or before_status,
        'fields_updated': 0,
        'summary': f'Unresolved after Python + AI · {ai_err[:100]}',
        'error_reason': ai_err[:200],
    }


def _format_waterfall_summary(
    *,
    fixed_by_python: int,
    fixed_by_ai: int,
    ai_quota_skipped: int,
    still_unresolved: int,
    total: int,
    cancelled: bool = False,
) -> str:
    if total == 0:
        return 'Completed · No eligible pending reports found'
    parts: List[str] = []
    if fixed_by_python > 0:
        parts.append(f'{fixed_by_python} fixed by Python (0 API)')
    if fixed_by_ai > 0:
        parts.append(f'{fixed_by_ai} by AI')
    if ai_quota_skipped > 0:
        parts.append(f'{ai_quota_skipped} skipped (AI quota)')
    if still_unresolved > 0:
        parts.append(f'{still_unresolved} unresolved')
    prefix = 'Stopped · ' if cancelled else ''
    return prefix + (' · '.join(parts) if parts else f'Checked {total} report(s)')


def run_smart_recover_waterfall(
    job_key: Optional[str] = None,
    *,
    symbols: Optional[Sequence[str]] = None,
    report_ids: Optional[Sequence[str]] = None,
    bucket: Optional[str] = None,
    error_code: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    auto_recompute: bool = True,
    ctrl: Optional[JobControl] = None,
) -> Dict[str, Any]:
    """Run quota-safe Python -> AI waterfall across filtered reports."""
    active_ctrl = ctrl or (get_ops_job_control(job_key) if job_key else None)
    try:
        offline_mode = bool(get_settings().offline_mode)
    except Exception:
        offline_mode = False

    candidates = _select_waterfall_candidates(
        symbols=symbols,
        report_ids=report_ids,
        bucket=bucket,
        error_code=error_code,
        search=search,
        limit=limit,
        include_verified=bool(report_ids),
    )
    comp_map = {c.symbol.upper(): c for c in list_companies()}
    total = len(candidates)

    fixed_by_python = 0
    fixed_by_ai = 0
    ai_quota_skipped = 0
    still_unresolved = 0
    processed = 0
    ai_quota_exhausted = offline_mode
    cancelled = False
    last_item_res: Optional[Dict[str, Any]] = None

    if job_key:
        update_ops_job(
            job_key,
            stage='python',
            processed=0,
            total=total,
            succeeded=0,
            failed=0,
            progress_pct=0.0 if total > 0 else 100.0,
            message=f'Queued {total} report(s) (Python -> AI waterfall)',
            log=(
                'Offline mode active — running Python-only mode'
                if offline_mode
                else f'Started Smart Recover waterfall on {total} report(s)'
            ),
            extra_fields={
                'fixed_by_python': 0,
                'fixed_by_ai': 0,
                'ai_quota_skipped': 0,
                'still_unresolved': 0,
                'ai_quota_exhausted': ai_quota_exhausted,
            },
        )

    for idx, cand in enumerate(candidates, start=1):
        if active_ctrl is not None and active_ctrl.is_stopped():
            cancelled = True
            if job_key:
                update_ops_job(job_key, log='Stop requested — halted cleanly between items')
            break

        sym = str(cand['symbol']).upper()
        period_lbl = f"{sym} {cand.get('fiscal_year')} {cand.get('period')}"
        company = comp_map.get(sym)
        if company is None:
            still_unresolved += 1
            processed += 1
            continue

        if job_key:
            update_ops_job(
                job_key,
                stage='python',
                current_symbol=period_lbl,
                processed=processed,
                total=total,
                message=f'[{idx}/{total}] Stage 1 Python: {period_lbl}',
                progress_pct=round((processed / max(1, total)) * 100.0, 1),
            )

        res = recover_item_python_then_ai(
            cand,
            company,
            ai_quota_exhausted=ai_quota_exhausted,
            offline_mode=offline_mode,
        )
        last_item_res = res
        processed += 1

        outcome_code = res['outcome']
        if outcome_code == 'fixed_by_python':
            fixed_by_python += 1
        elif outcome_code == 'fixed_by_ai':
            fixed_by_ai += 1
        elif outcome_code == 'ai_quota_skipped':
            ai_quota_skipped += 1
        else:
            still_unresolved += 1

        if res.get('trigger_quota_exhausted') and not ai_quota_exhausted:
            ai_quota_exhausted = True
            if job_key:
                update_ops_job(
                    job_key,
                    stage='python',
                    log='AI quota/availability limit reached — continuing remaining items in Python-only mode',
                )

        if job_key:
            update_ops_job(
                job_key,
                stage='ai_fallback' if outcome_code == 'fixed_by_ai' else 'python',
                current_symbol=period_lbl,
                processed=processed,
                total=total,
                succeeded=fixed_by_python + fixed_by_ai,
                failed=still_unresolved,
                progress_pct=round((processed / max(1, total)) * 100.0, 1),
                message=f'{fixed_by_python} Python · {fixed_by_ai} AI · {ai_quota_skipped} skipped · {still_unresolved} unresolved',
                log=f'{period_lbl} -> {res["summary"]}',
                extra_fields={
                    'fixed_by_python': fixed_by_python,
                    'fixed_by_ai': fixed_by_ai,
                    'ai_quota_skipped': ai_quota_skipped,
                    'still_unresolved': still_unresolved,
                    'ai_quota_exhausted': ai_quota_exhausted,
                },
            )

    if auto_recompute and not cancelled and (fixed_by_python + fixed_by_ai) > 0:
        try:
            recompute_all_scores()
        except Exception as exc:
            logger.warning('Auto-recompute after Smart Recover failed: %s', exc)

    summary = _format_waterfall_summary(
        fixed_by_python=fixed_by_python,
        fixed_by_ai=fixed_by_ai,
        ai_quota_skipped=ai_quota_skipped,
        still_unresolved=still_unresolved,
        total=total,
        cancelled=cancelled,
    )

    if total == 0:
        overall_outcome = 'no_change'
    elif fixed_by_python + fixed_by_ai > 0:
        overall_outcome = 'verified' if (still_unresolved == 0 and ai_quota_skipped == 0) else 'updated'
    elif ai_quota_skipped > 0 and still_unresolved == 0:
        overall_outcome = 'no_change'
    else:
        overall_outcome = 'failed' if (total == 1 and still_unresolved == 1) else 'no_change'

    return {
        'ok': overall_outcome != 'failed',
        'outcome': overall_outcome,
        'summary': summary,
        'message': summary,
        'processed': processed,
        'total': total,
        'fixed_by_python': fixed_by_python,
        'fixed_by_ai': fixed_by_ai,
        'ai_quota_skipped': ai_quota_skipped,
        'still_unresolved': still_unresolved,
        'ai_quota_exhausted': ai_quota_exhausted,
        'cancelled': cancelled,
        'before_status': last_item_res.get('before_status') if (total == 1 and last_item_res) else None,
        'after_status': last_item_res.get('after_status') if (total == 1 and last_item_res) else None,
        'fields_updated': last_item_res.get('fields_updated', 0) if (total == 1 and last_item_res) else (fixed_by_python + fixed_by_ai),
        'error_reason': last_item_res.get('error_reason') if (total == 1 and last_item_res) else None,
    }
