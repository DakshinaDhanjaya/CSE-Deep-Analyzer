"""Lightweight thread-safe background job runner for Local Main operational actions.

Integrates directly with ``server.services.job_runtime`` so every long-running
maintenance, sync, recompute, macro, or pipeline task executes cleanly off the
FastAPI asyncio event loop with independent per-job state, duplicate-run guards,
and clean shutdown signaling.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

from ..utils.time_utils import now_sl_hms, now_sl_iso
from .job_runtime import JobControl, get_registered_jobs, register_job, unregister_job

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}
_threads: Dict[str, threading.Thread] = {}
_controls: Dict[str, JobControl] = {}

MAX_LOG_LINES = 100
MAX_FULL_LOG_LINES = 10000


def _classify_log_level(text: str) -> str:
    low = (text or '').lower()
    if any(k in low for k in ('[error]', 'error:', 'failed', '[gate_rejected]', 'gate_rejected', 'exception', 'traceback', 'timeout')):
        return 'error'
    if any(k in low for k in ('skipped', 'cooldown', 'paused', 'stopped', 'warning', 'unresolved', 'exhausted')):
        return 'warn'
    if any(k in low for k in ('[auto_verified]', 'verified', 'fixed by', 'completed')):
        return 'ok'
    return 'info'


def _append_job_log_unlocked(rec: Dict[str, Any], message: str, level: Optional[str] = None) -> None:
    stamp = now_sl_hms()
    clean_msg = str(message)[:2000]
    line = f'[{stamp}] {clean_msg}'
    lvl = level or _classify_log_level(clean_msg)

    full_logs: List[Dict[str, str]] = rec.setdefault('full_logs', [])
    full_logs.append({'ts': stamp, 'level': lvl, 'line': line})
    if len(full_logs) > MAX_FULL_LOG_LINES:
        del full_logs[: len(full_logs) - MAX_FULL_LOG_LINES]

    logs: List[str] = rec.setdefault('logs', [])
    logs.append(line)
    if len(logs) > MAX_LOG_LINES:
        del logs[:-MAX_LOG_LINES]

    rec['total_log_lines'] = len(full_logs)
    rec['error_log_count'] = sum(1 for e in full_logs if e.get('level') in ('error', 'warn'))


def format_transcript_text(
    *,
    label: str,
    started_at: Optional[str],
    state: str,
    processed: int,
    total: int,
    elapsed_sec: float,
    summary: Optional[str],
    entries: List[Dict[str, str]],
    errors_only: bool = False,
) -> Dict[str, Any]:
    selected = [e for e in entries if e.get('level') in ('error', 'warn')] if errors_only else entries
    filter_lbl = (
        f'ERRORS & REJECTIONS ONLY ({len(selected)} lines)'
        if errors_only
        else f'ALL LINES ({len(selected)} lines)'
    )
    header = [
        '=== CSE Batch Extraction Transcript ===',
        f'Job      : {label}',
        f'Started  : {started_at or "—"}',
        f'Status   : {state} ({processed} / {total} processed · {elapsed_sec:.1f}s)',
        f'Summary  : {summary or "—"}',
        f'Filter   : {filter_lbl}',
        '=======================================',
    ]
    body = [str(e.get('line') or '') for e in selected]
    if not body and errors_only:
        body = ['(No errors, rejections, or skips recorded in this run.)']
    return {
        'total_lines': len(entries),
        'error_lines': sum(1 for e in entries if e.get('level') in ('error', 'warn')),
        'returned_lines': len(selected),
        'errors_only': bool(errors_only),
        'text': '\n'.join(header + body),
    }


def _utc_iso() -> str:
    return now_sl_iso()


def _snapshot_unlocked(job_key: str) -> Optional[Dict[str, Any]]:
    rec = _jobs.get(job_key)
    if rec is None:
        return None
    out = dict(rec)
    full_logs = out.pop('full_logs', None) or []
    out['logs'] = list(rec.get('logs') or [])
    out['total_log_lines'] = len(full_logs) if full_logs else len(out['logs'])
    out['error_log_count'] = sum(1 for e in full_logs if e.get('level') in ('error', 'warn'))
    started_mono = out.pop('_started_mono', None)
    if out.get('running') and isinstance(started_mono, (int, float)):
        out['elapsed_sec'] = round(max(0.0, time.monotonic() - started_mono), 1)
    return out


def get_ops_job_log(job_key: str, *, errors_only: bool = False) -> Optional[Dict[str, Any]]:
    with _lock:
        rec = _jobs.get(job_key)
        if rec is None:
            return None
        full_logs = list(rec.get('full_logs') or [])
        if not full_logs and rec.get('logs'):
            full_logs = [{'ts': '', 'level': _classify_log_level(ln), 'line': ln} for ln in rec['logs']]
        started_mono = rec.get('_started_mono')
        elapsed = (
            round(max(0.0, time.monotonic() - started_mono), 1)
            if (rec.get('running') and isinstance(started_mono, (int, float)))
            else float(rec.get('elapsed_sec') or 0.0)
        )
        return {
            'job_key': job_key,
            **format_transcript_text(
                label=str(rec.get('label') or job_key),
                started_at=rec.get('started_at'),
                state=str(rec.get('state') or 'idle'),
                processed=int(rec.get('processed') or 0),
                total=int(rec.get('total') or 0),
                elapsed_sec=elapsed,
                summary=rec.get('summary') or rec.get('message'),
                entries=full_logs,
                errors_only=errors_only,
            ),
        }


def update_ops_job(
    job_key: str,
    *,
    stage: Optional[str] = None,
    progress_pct: Optional[float] = None,
    message: Optional[str] = None,
    log: Optional[str] = None,
    current_symbol: Optional[str] = None,
    processed: Optional[int] = None,
    total: Optional[int] = None,
    succeeded: Optional[int] = None,
    failed: Optional[int] = None,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> None:
    with _lock:
        rec = _jobs.get(job_key)
        if rec is None:
            return
        if stage is not None:
            rec['stage'] = stage
        if progress_pct is not None:
            rec['progress_pct'] = max(0.0, min(100.0, round(float(progress_pct), 1)))
        if message is not None:
            rec['message'] = str(message)[:280]
        if current_symbol is not None:
            rec['current_symbol'] = current_symbol
        if processed is not None:
            rec['processed'] = int(processed)
        if total is not None:
            rec['total'] = int(total)
        if succeeded is not None:
            rec['succeeded'] = int(succeeded)
        if failed is not None:
            rec['failed'] = int(failed)
        if extra_fields:
            for ek, ev in extra_fields.items():
                rec[ek] = ev
        if log:
            _append_job_log_unlocked(rec, str(log))
        rec['updated_at'] = _utc_iso()


def get_ops_job_control(job_key: str) -> Optional[JobControl]:
    with _lock:
        return _controls.get(job_key)


def get_ops_job(job_key: str) -> Optional[Dict[str, Any]]:
    with _lock:
        return _snapshot_unlocked(job_key)


def _collect_unified_pipeline_jobs() -> List[Dict[str, Any]]:
    """Build normalized list of active/recent heavy pipeline jobs across both hubs."""
    out: List[Dict[str, Any]] = []

    # 1. Include ops_jobs (recompute, macro, syncs, key verify, single AI retry, library reorg, fetch-symbol)
    with _lock:
        for k in sorted(_jobs.keys()):
            s = _snapshot_unlocked(k)
            if s is None:
                continue
            out.append({
                'job_key': s['job_key'],
                'job_type': s.get('job_type') or 'ops',
                'source_hub': s.get('source_hub') or 'system',
                'label': s['label'],
                'state': s['state'],
                'running': bool(s.get('running')),
                'stage': s.get('stage') or '',
                'current_symbol': s.get('current_symbol'),
                'processed': int(s.get('processed') or 0),
                'total': int(s.get('total') or 0),
                'succeeded': int(s.get('succeeded') or 0),
                'failed': int(s.get('failed') or 0),
                'progress_pct': float(s.get('progress_pct') or 0.0),
                'message': s.get('message') or '',
                'outcome': s.get('outcome'),
                'summary': s.get('summary'),
                'before_status': s.get('before_status'),
                'after_status': s.get('after_status'),
                'fields_updated': int(s.get('fields_updated') or 0),
                'error_reason': s.get('error_reason'),
                'error': s.get('error'),
                'fixed_by_python': int(s.get('fixed_by_python') or 0),
                'fixed_by_ai': int(s.get('fixed_by_ai') or 0),
                'ai_quota_skipped': int(s.get('ai_quota_skipped') or 0),
                'still_unresolved': int(s.get('still_unresolved') or 0),
                'ai_quota_exhausted': bool(s.get('ai_quota_exhausted', False)),
                'started_at': s.get('started_at'),
                'updated_at': s.get('updated_at'),
                'elapsed_sec': float(s.get('elapsed_sec') or 0.0),
                'logs': s.get('logs') or [],
                'total_log_lines': int(s.get('total_log_lines') or len(s.get('logs') or [])),
                'error_log_count': int(s.get('error_log_count') or 0),
                'cancellable': bool(s.get('running')),
            })

    # 2. Tier-3 AI Recovery batch
    try:
        from .tier3_backfill import get_extract_unlinked_status, get_tier3_backfill_status
        t3 = get_tier3_backfill_status()
        t3_state = str(t3.get('state') or 'idle')
        if t3.get('running') or t3_state in ('running', 'waiting_cooldown', 'paused', 'stopping', 'completed', 'stopped'):
            if int(t3.get('total') or 0) > 0 or t3.get('running') or t3_state in ('paused', 'waiting_cooldown', 'stopping'):
                tot = int(t3.get('total') or t3.get('limit') or 0)
                proc = int(t3.get('processed') or 0)
                pct = float(t3.get('completion_pct') or (round(proc * 100.0 / tot, 1) if tot > 0 else 0.0))
                t3_logs = [
                    f"[{str(ev.get('ts') or '')[11:19]}] [{ev.get('outcome')}] {ev.get('symbol')} {ev.get('period')} — {ev.get('detail')}"
                    for ev in (t3.get('recent_events') or [])[:25]
                ]
                out.append({
                    'job_key': 'tier3_backfill',
                    'job_type': 'ai_recovery',
                    'source_hub': 'coverage',
                    'label': 'AI Recovery Batch (Tier-3)',
                    'state': t3_state,
                    'running': bool(t3.get('running') or t3_state in ('running', 'waiting_cooldown', 'stopping')),
                    'stage': t3.get('cooldown_message') or t3.get('pause_reason') or str(t3.get('target') or 'partial_first'),
                    'current_symbol': t3.get('current_symbol') or t3.get('active_key_label'),
                    'processed': proc,
                    'total': tot,
                    'succeeded': int(t3.get('upgraded') or 0),
                    'failed': int(t3.get('errors') or 0) + int(t3.get('gate_rejected') or 0),
                    'progress_pct': pct,
                    'message': f"{proc}/{tot} · {t3.get('upgraded', 0)} verified · {t3.get('gate_rejected', 0)} gate-rej · {t3.get('errors', 0)} err",
                    'error': t3.get('last_error'),
                    'started_at': t3.get('started_at'),
                    'updated_at': t3.get('updated_at'),
                    'elapsed_sec': float(t3.get('elapsed_seconds') or 0.0),
                    'logs': list(reversed(t3_logs)),
                    'cancellable': bool(t3.get('running') or t3_state in ('running', 'waiting_cooldown', 'paused')),
                })

        # 3. Extract Unlinked PDFs (rule-only)
        ul = get_extract_unlinked_status()
        ul_state = str(ul.get('state') or 'idle')
        if ul.get('running') or int(ul.get('processed') or 0) > 0:
            tot = int(ul.get('total') or 0)
            proc = int(ul.get('processed') or 0)
            pct = round(proc * 100.0 / tot, 1) if tot > 0 else 0.0
            out.append({
                'job_key': 'extract_unlinked',
                'job_type': 'extract_unlinked',
                'source_hub': 'coverage',
                'label': 'Extract Unlinked PDFs (0 API)',
                'state': 'running' if ul.get('running') and ul_state == 'idle' else ul_state,
                'running': bool(ul.get('running')),
                'stage': ul.get('pause_reason') or ('Extracting unlinked PDFs' if ul.get('running') else ul_state),
                'current_symbol': ul.get('current_file') or ul.get('current_symbol'),
                'processed': proc,
                'total': tot,
                'succeeded': int(ul.get('auto_verified') or 0),
                'failed': int(ul.get('errors') or 0),
                'progress_pct': pct,
                'message': f"{proc}/{tot} · {ul.get('auto_verified', 0)} verified · {ul.get('needs_review', 0)} review · {ul.get('errors', 0)} err",
                'error': ul.get('last_error'),
                'started_at': ul.get('started_at'),
                'updated_at': ul.get('finished_at') or ul.get('started_at'),
                'elapsed_sec': float(ul.get('elapsed_sec') or 0.0),
                'logs': ul.get('logs') or [],
                'cancellable': bool(ul.get('running')),
            })
    except Exception:
        pass

    # 4. Local Python Re-Extraction (0 API)
    try:
        from .local_reextract import get_local_reextract_status
        lr = get_local_reextract_status()
        lr_state = str(lr.get('state') or 'idle')
        if lr.get('running') or int(lr.get('processed') or 0) > 0:
            tot = int(lr.get('total') or 0)
            proc = int(lr.get('processed') or 0)
            pct = round(proc * 100.0 / tot, 1) if tot > 0 else 0.0
            out.append({
                'job_key': 'local_reextract',
                'job_type': 'local_reextract',
                'source_hub': 'downloader',
                'label': f"Local Python Extract ({lr.get('mode', 'pending_and_review')})",
                'state': lr_state,
                'running': bool(lr.get('running')),
                'stage': lr.get('pause_reason') or lr.get('mode') or lr_state,
                'current_symbol': lr.get('current_symbol') or lr.get('current_file'),
                'processed': proc,
                'total': tot,
                'succeeded': int(lr.get('valid_count') or 0),
                'failed': int(lr.get('errors') or 0),
                'progress_pct': pct,
                'message': f"{proc}/{tot} · {lr.get('valid_count', 0)} valid · {lr.get('fields_filled', 0)} fields · {lr.get('errors', 0)} err",
                'error': lr.get('last_error'),
                'started_at': lr.get('started_at'),
                'updated_at': lr.get('finished_at') or lr.get('started_at'),
                'elapsed_sec': float(lr.get('elapsed_sec') or 0.0),
                'logs': lr.get('logs') or [],
                'cancellable': bool(lr.get('running')),
            })
    except Exception:
        pass

    # 5. Active / paused Download Jobs from SQLite
    try:
        from ..db.downloader import list_download_jobs
        for dj in list_download_jobs(8):
            if dj.status not in ('running', 'pending', 'paused'):
                continue
            tot = int(dj.total_items or 0)
            done = int(dj.completed_items or 0) + int(dj.skipped_items or 0) + int(dj.failed_items or 0)
            pct = round(done * 100.0 / tot, 1) if tot > 0 else 0.0
            out.append({
                'job_key': f'download:{dj.id}',
                'job_type': 'download',
                'source_hub': 'downloader',
                'label': f'Report Download ({dj.mode})',
                'state': dj.status,
                'running': dj.status in ('running', 'pending'),
                'stage': f'{dj.status} · {dj.id[:8]}',
                'current_symbol': None,
                'processed': done,
                'total': tot,
                'succeeded': int(dj.completed_items or 0) + int(dj.skipped_items or 0),
                'failed': int(dj.failed_items or 0),
                'progress_pct': pct,
                'message': f'{dj.completed_items} done · {dj.skipped_items} skip · {dj.failed_items} err / {tot}',
                'error': None,
                'started_at': dj.started_at or dj.created_at,
                'updated_at': dj.finished_at or dj.started_at or dj.created_at,
                'elapsed_sec': 0.0,
                'logs': list((dj.logs or [])[-30:]),
                'cancellable': dj.status in ('running', 'pending', 'paused'),
            })
    except Exception:
        pass

    out.sort(key=lambda j: (0 if j.get('running') else (1 if j.get('state') == 'paused' else 2), -(j.get('elapsed_sec') or 0.0), j.get('job_key') or ''))
    return out


def cancel_pipeline_job(job_key: str) -> Tuple[bool, str]:
    """Cooperatively cancel any job managed by the unified pipeline registry."""
    if job_key == 'tier3_backfill':
        from .tier3_backfill import stop_tier3_backfill
        stop_tier3_backfill()
        return True, 'Stop requested for AI Recovery batch (finishing active items).'
    if job_key == 'extract_unlinked':
        from .tier3_backfill import stop_extract_unlinked
        stop_extract_unlinked()
        return True, 'Stop requested for Extract Unlinked job.'
    if job_key == 'local_reextract':
        from .local_reextract import stop_local_reextract
        stop_local_reextract()
        return True, 'Stop requested for Local Python Extraction job.'
    if job_key.startswith('download:'):
        dl_id = job_key.split(':', 1)[1]
        from .downloader import cancel_download_job
        res = cancel_download_job(dl_id)
        if res is None:
            return False, f'Download job {dl_id} not found.'
        return True, f'Cancelled download job {dl_id[:8]}.'
    with _lock:
        ctrl = _controls.get(job_key)
        rec = _jobs.get(job_key)
        if ctrl is None or rec is None:
            return False, f'Unknown job: {job_key}'
        if not rec.get('running'):
            return False, f'Job {job_key} is not running.'
        ctrl.request_stop()
        rec['stage'] = 'Stopping'
        rec['message'] = f'Stop requested for {rec.get("label") or job_key}'
        rec['updated_at'] = _utc_iso()
    return True, f'Stop requested for {job_key}.'


def list_ops_jobs() -> Dict[str, Any]:
    with _lock:
        items = [s for k in sorted(_jobs.keys()) if (s := _snapshot_unlocked(k)) is not None]
    pipeline_jobs = _collect_unified_pipeline_jobs()
    active_count = sum(1 for item in items if item.get('running'))
    active_pipeline_count = sum(1 for item in pipeline_jobs if item.get('running'))
    paused_pipeline_count = sum(1 for item in pipeline_jobs if item.get('state') == 'paused')
    return {
        'active_count': active_count,
        'active_pipeline_count': active_pipeline_count,
        'paused_pipeline_count': paused_pipeline_count,
        'jobs': items,
        'pipeline_jobs': pipeline_jobs,
        'runtime': get_registered_jobs(),
    }


def start_ops_job(
    job_key: str,
    label: str,
    fn: Callable[[], Any],
    *,
    is_async_fn: bool = False,
    stage: str = 'Running',
    source_hub: str = 'system',
    job_type: str = 'ops',
    current_symbol: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Start an independent background job off the asyncio event loop.

    Returns ``(started, snapshot)``. If the exact same ``job_key`` is already
    running, returns ``(False, current_snapshot)`` without interrupting it.
    """
    with _lock:
        existing = _jobs.get(job_key)
        if existing and existing.get('running'):
            snap = _snapshot_unlocked(job_key)
            return False, snap or {}

        now_iso = _utc_iso()
        ctrl = JobControl(f'ops:{job_key}')
        ctrl.reset('running')
        _controls[job_key] = ctrl
        _jobs[job_key] = {
            'job_key': job_key,
            'source_hub': source_hub,
            'job_type': job_type,
            'current_symbol': current_symbol,
            'processed': 0,
            'total': 0,
            'succeeded': 0,
            'failed': 0,
            'label': label,
            'state': 'running',
            'running': True,
            'stage': stage,
            'progress_pct': 0.0,
            'message': f'Started {label}…',
            'error': None,
            'result': None,
            'started_at': now_iso,
            'finished_at': None,
            'updated_at': now_iso,
            'elapsed_sec': 0.0,
            '_started_mono': time.monotonic(),
            'logs': [],
            'full_logs': [],
            'total_log_lines': 0,
            'error_log_count': 0,
        }
        _append_job_log_unlocked(_jobs[job_key], f'Started {label}', level='info')
        initial_snap = _snapshot_unlocked(job_key) or {}

    def _worker() -> None:
        t0 = time.monotonic()
        try:
            if is_async_fn:
                coro: Coroutine[Any, Any, Any] = fn()
                res = asyncio.run(coro)
            else:
                res = fn()
            elapsed = round(max(0.0, time.monotonic() - t0), 1)
            msg = f'{label} completed in {elapsed:.1f}s.'
            outcome = 'updated'
            summary = msg
            before_status = None
            after_status = None
            fields_updated = 0
            error_reason = None
            if isinstance(res, dict):
                if res.get('outcome') in ('verified', 'updated', 'no_change', 'failed'):
                    outcome = str(res['outcome'])
                if res.get('summary'):
                    summary = str(res['summary'])[:280]
                    msg = summary
                elif res.get('message'):
                    msg = str(res['message'])[:280]
                    summary = msg
                elif res.get('ok') is False and res.get('error'):
                    raise RuntimeError(str(res['error']))
                elif res.get('error') and not res.get('success', True):
                    raise RuntimeError(str(res['error']))
                before_status = res.get('before_status')
                after_status = res.get('after_status')
                if isinstance(res.get('fields_updated'), int):
                    fields_updated = res['fields_updated']
                error_reason = res.get('error_reason')
                if res.get('ok') is False and outcome == 'failed':
                    error_reason = error_reason or str(res.get('error') or res.get('message') or 'Failed')
            with _lock:
                rec = _jobs.get(job_key)
                if rec is not None:
                    rec['state'] = 'failed' if (isinstance(res, dict) and res.get('ok') is False) else 'completed'
                    rec['running'] = False
                    rec['stage'] = 'Failed' if rec['state'] == 'failed' else 'Completed'
                    rec['progress_pct'] = 100.0
                    rec['message'] = msg
                    rec['outcome'] = 'failed' if rec['state'] == 'failed' else outcome
                    rec['summary'] = summary
                    rec['before_status'] = before_status
                    rec['after_status'] = after_status
                    rec['fields_updated'] = fields_updated
                    rec['error_reason'] = error_reason
                    rec['error'] = error_reason if rec['state'] == 'failed' else None
                    if isinstance(res, dict):
                        for tk in ('fixed_by_python', 'fixed_by_ai', 'ai_quota_skipped', 'still_unresolved', 'ai_quota_exhausted', 'processed', 'total'):
                            if tk in res:
                                rec[tk] = res[tk]
                        if 'fixed_by_python' in res or 'fixed_by_ai' in res:
                            rec['succeeded'] = int(res.get('fixed_by_python') or 0) + int(res.get('fixed_by_ai') or 0)
                            rec['failed'] = int(res.get('still_unresolved') or 0)
                        if ctrl.is_stopped():
                            rec['state'] = 'stopped'
                            rec['stage'] = 'Stopped'
                    rec['result'] = res if isinstance(res, (dict, list, str, int, float, bool)) or res is None else str(res)
                    rec['finished_at'] = _utc_iso()
                    rec['updated_at'] = rec['finished_at']
                    rec['elapsed_sec'] = elapsed
                    _append_job_log_unlocked(rec, f'Completed ({elapsed:.1f}s): {msg}', level='ok' if rec['state'] == 'completed' else 'error')
            ctrl.mark_completed()
        except Exception as exc:
            elapsed = round(max(0.0, time.monotonic() - t0), 1)
            err_msg = str(exc)[:300] or exc.__class__.__name__
            logger.exception('Background ops job %s failed: %s', job_key, err_msg)
            with _lock:
                rec = _jobs.get(job_key)
                if rec is not None:
                    rec['state'] = 'failed'
                    rec['running'] = False
                    rec['stage'] = 'Failed'
                    rec['error'] = err_msg
                    rec['outcome'] = 'failed'
                    rec['summary'] = f'Failed · {err_msg[:180]}'
                    rec['error_reason'] = err_msg[:200]
                    rec['message'] = f'{label} failed: {err_msg}'
                    rec['finished_at'] = _utc_iso()
                    rec['updated_at'] = rec['finished_at']
                    rec['elapsed_sec'] = elapsed
                    _append_job_log_unlocked(rec, f'ERROR: {err_msg}', level='error')
            ctrl.mark_failed(err_msg)
        finally:
            unregister_job(f'ops:{job_key}')
            with _lock:
                _threads.pop(job_key, None)

    thr = threading.Thread(target=_worker, name=f'ops-{job_key}', daemon=True)
    with _lock:
        _threads[job_key] = thr
    register_job(f'ops:{job_key}', ctrl, thr)
    thr.start()
    return True, initial_snap


def reset_ops_jobs_for_tests() -> None:
    with _lock:
        _jobs.clear()
        _threads.clear()
        _controls.clear()
