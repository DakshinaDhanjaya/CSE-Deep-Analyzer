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
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..db.companies import list_companies
from ..db.connection import get_db
from ..db.prices import get_prices_by_symbol
from ..db.settings import get_settings
from ..extraction.key_pool import get_pool_availability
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
    limit: Optional[int] = 50,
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
    if limit is None or int(limit) <= 0:
        return filtered[:5000]
    eff_limit = max(1, min(5000, int(limit)))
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


MAX_TRANSIENT_COOLDOWN_WAIT_SEC = 65
MAX_COOLDOWN_WAITS_PER_REPORT = 2


def _interruptible_sleep(seconds: float, ctrl: Optional[JobControl]) -> bool:
    """Sleep in 0.5s ticks; return True if cancelled early via ``ctrl.is_stopped()``."""
    deadline = time.monotonic() + max(0.0, float(seconds))
    while True:
        if ctrl is not None and ctrl.is_stopped():
            return True
        rem = deadline - time.monotonic()
        if rem <= 0:
            return False
        time.sleep(min(0.5, rem))


def _format_exhaustion_summary(avail: Dict[str, Any], *, requires_vision: bool) -> str:
    elig = int(avail.get('eligible_total') or 0)
    rpd = int(avail.get('rpd_exhausted') or 0)
    cd = int(avail.get('in_short_cooldown') or 0)
    scope = 'vision' if requires_vision else 'Tier-3'
    if elig == 0:
        return f'No eligible {scope} API keys configured/enabled'
    parts = [f'{avail.get("ready_now", 0)} ready']
    if rpd > 0:
        parts.append(f'{rpd} RPD')
    if cd > 0:
        parts.append(f'{cd} cooldown')
    return f'All {elig} eligible {scope} keys unavailable ({", ".join(parts)})'


def recover_item_python_then_ai(
    cand: Dict[str, Any],
    company: Any,
    *,
    ai_quota_exhausted: bool = False,
    vision_quota_exhausted: bool = False,
    offline_mode: bool = False,
    ctrl: Optional[JobControl] = None,
    job_key: Optional[str] = None,
    max_cooldown_waits: int = MAX_COOLDOWN_WAITS_PER_REPORT,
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
            'trigger_vision_exhausted': False,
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
            'trigger_vision_exhausted': True,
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
            'trigger_vision_exhausted': False,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': 'Python unresolved · AI skipped (all eligible Tier-3 keys exhausted)',
            'error_reason': py_err,
        }

    waits_done = 0
    while True:
        if ctrl is not None and ctrl.is_stopped():
            return {
                'outcome': 'still_unresolved',
                'resolved': False,
                'trigger_quota_exhausted': False,
                'trigger_vision_exhausted': False,
                'cancelled': True,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': 'Stopped by user during AI fallback',
                'error_reason': 'stopped_by_user',
            }

        try:
            ai_res = retry_single_report_tier3(report_id)
        except Exception as exc:
            err_msg = str(exc)[:200]
            if not is_quota_or_unavailable_error(err_msg):
                return {
                    'outcome': 'still_unresolved',
                    'resolved': False,
                    'trigger_quota_exhausted': False,
                    'trigger_vision_exhausted': False,
                    'before_status': before_status,
                    'after_status': py_after_status or before_status,
                    'fields_updated': 0,
                    'summary': f'Unresolved · {err_msg[:120]}',
                    'error_reason': err_msg,
                }
            ai_res = {'ok': False, 'error': err_msg, 'requires_vision': False}

        if ai_res.get('ok'):
            after_st = str(ai_res.get('after_status') or 'auto_verified')
            f_upd = int(ai_res.get('fields_updated') or 0)
            suffix = f' (+{f_upd} field(s))' if f_upd > 0 else ''
            return {
                'outcome': 'fixed_by_ai',
                'resolved': True,
                'trigger_quota_exhausted': False,
                'trigger_vision_exhausted': False,
                'before_status': before_status,
                'after_status': after_st,
                'fields_updated': f_upd,
                'summary': f'Fixed by AI fallback · {before_status} → {after_st}{suffix}',
                'error_reason': None,
            }

        ai_err = str(ai_res.get('error_reason') or ai_res.get('error') or ai_res.get('message') or 'AI verification failed')
        if not is_quota_or_unavailable_error(ai_err):
            return {
                'outcome': 'still_unresolved',
                'resolved': False,
                'trigger_quota_exhausted': False,
                'trigger_vision_exhausted': False,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': f'Unresolved after Python + AI · {ai_err}',
                'error_reason': ai_err[:2000],
            }

        req_vision = bool(ai_res.get('requires_vision', False))
        try:
            avail = ai_res.get('pool_availability') or get_pool_availability(task='tier3', is_image_only=req_vision)
        except Exception:
            avail = {'eligible_total': 0, 'ready_now': 0, 'in_short_cooldown': 0, 'rpd_exhausted': 0, 'next_ready_in_sec': None}

        ready_now = int(avail.get('ready_now') or 0)
        wait_sec = avail.get('next_ready_in_sec')

        # Wait interruptibly if eligible keys are temporarily in short RPM cooldown
        if ready_now == 0 and wait_sec is not None and 0 < int(wait_sec) <= MAX_TRANSIENT_COOLDOWN_WAIT_SEC and waits_done < max_cooldown_waits:
            waits_done += 1
            slot_lbl = str(avail.get('next_ready_label') or 'next key')
            slot_mod = str(avail.get('next_ready_model') or '')
            slot_desc = f'{slot_lbl} · {slot_mod}' if slot_mod else slot_lbl
            scope_lbl = 'vision AI' if req_vision else 'AI'
            if job_key:
                update_ops_job(
                    job_key,
                    stage='cooldown_wait',
                    message=f'RPM cooldown — waiting {int(wait_sec)}s ({slot_desc})',
                    log=f'All eligible {scope_lbl} slots in RPM cooldown — waiting {int(wait_sec)}s for {slot_desc}',
                )
            stopped = _interruptible_sleep(float(wait_sec), ctrl)
            if stopped:
                return {
                    'outcome': 'still_unresolved',
                    'resolved': False,
                    'trigger_quota_exhausted': False,
                    'trigger_vision_exhausted': False,
                    'cancelled': True,
                    'before_status': before_status,
                    'after_status': py_after_status or before_status,
                    'fields_updated': 0,
                    'summary': 'Stopped by user during RPM cooldown wait',
                    'error_reason': 'stopped_by_user',
                }
            continue

        # Genuine filter-matched exhaustion (or long cooldown > 65s / waits exhausted)
        if req_vision:
            # Check whether non-vision text keys are still available before aborting whole batch!
            try:
                text_avail = get_pool_availability(task='tier3', is_image_only=False)
            except Exception:
                text_avail = {'ready_now': 0, 'next_ready_in_sec': None}
            has_text_path = (int(text_avail.get('ready_now') or 0) > 0) or (
                text_avail.get('next_ready_in_sec') is not None and int(text_avail['next_ready_in_sec']) <= MAX_TRANSIENT_COOLDOWN_WAIT_SEC
            )
            ex_summary = _format_exhaustion_summary(avail, requires_vision=True)
            if has_text_path:
                return {
                    'outcome': 'ai_quota_skipped',
                    'resolved': False,
                    'trigger_quota_exhausted': False,
                    'trigger_vision_exhausted': True,
                    'before_status': before_status,
                    'after_status': py_after_status or before_status,
                    'fields_updated': 0,
                    'summary': f'{ex_summary} — skipped vision PDF (text keys remain active)',
                    'error_reason': ai_err[:200],
                }
            return {
                'outcome': 'ai_quota_skipped',
                'resolved': False,
                'trigger_quota_exhausted': True,
                'trigger_vision_exhausted': True,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': f'{ex_summary} — continuing in Python-only mode',
                'error_reason': ai_err[:200],
            }

        ex_summary = _format_exhaustion_summary(avail, requires_vision=req_vision)
        if ready_now > 0:
            # A compatible key WAS ready right after failure; stop looping after single attempt and report honestly
            return {
                'outcome': 'still_unresolved',
                'resolved': False,
                'trigger_quota_exhausted': False,
                'trigger_vision_exhausted': False,
                'before_status': before_status,
                'after_status': py_after_status or before_status,
                'fields_updated': 0,
                'summary': f'AI retry failed ({ai_err[:90]}) · {ready_now} eligible key(s) ready',
                'error_reason': ai_err[:200],
            }

        return {
            'outcome': 'ai_quota_skipped',
            'resolved': False,
            'trigger_quota_exhausted': True,
            'trigger_vision_exhausted': req_vision,
            'before_status': before_status,
            'after_status': py_after_status or before_status,
            'fields_updated': 0,
            'summary': f'{ex_summary} — continuing in Python-only mode',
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
    limit: Optional[int] = 50,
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
        include_verified=bool(report_ids) or (bucket == 'complete'),
    )
    comp_map = {c.symbol.upper(): c for c in list_companies()}
    total = len(candidates)

    fixed_by_python = 0
    fixed_by_ai = 0
    ai_quota_skipped = 0
    still_unresolved = 0
    processed = 0
    ai_quota_exhausted = offline_mode
    vision_quota_exhausted = offline_mode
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
            vision_quota_exhausted=vision_quota_exhausted,
            offline_mode=offline_mode,
            ctrl=active_ctrl,
            job_key=job_key,
        )
        last_item_res = res
        if res.get('cancelled'):
            cancelled = True
            if job_key:
                update_ops_job(job_key, log='Stop requested — halted cleanly during AI fallback')
            break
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

        if res.get('trigger_vision_exhausted') and not vision_quota_exhausted:
            vision_quota_exhausted = True
            if job_key and not res.get('trigger_quota_exhausted'):
                update_ops_job(
                    job_key,
                    log='All eligible vision AI keys exhausted — skipping vision-only PDFs while keeping text AI keys active',
                )

        if res.get('trigger_quota_exhausted') and not ai_quota_exhausted:
            ai_quota_exhausted = True
            if job_key:
                update_ops_job(
                    job_key,
                    stage='python',
                    log=f'{res["summary"]}',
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
