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

from .job_runtime import JobControl, get_registered_jobs, register_job, unregister_job

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_jobs: Dict[str, Dict[str, Any]] = {}
_threads: Dict[str, threading.Thread] = {}
_controls: Dict[str, JobControl] = {}

MAX_LOG_LINES = 100


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _snapshot_unlocked(job_key: str) -> Optional[Dict[str, Any]]:
    rec = _jobs.get(job_key)
    if rec is None:
        return None
    out = dict(rec)
    out['logs'] = list(rec.get('logs') or [])
    started_mono = out.pop('_started_mono', None)
    if out.get('running') and isinstance(started_mono, (int, float)):
        out['elapsed_sec'] = round(max(0.0, time.monotonic() - started_mono), 1)
    return out


def update_ops_job(
    job_key: str,
    *,
    stage: Optional[str] = None,
    progress_pct: Optional[float] = None,
    message: Optional[str] = None,
    log: Optional[str] = None,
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
        if log:
            logs: List[str] = rec.setdefault('logs', [])
            stamp = datetime.now(timezone.utc).strftime('%H:%M:%S')
            logs.append(f'[{stamp}] {str(log)[:280]}')
            if len(logs) > MAX_LOG_LINES:
                del logs[:-MAX_LOG_LINES]
        rec['updated_at'] = _utc_iso()


def get_ops_job(job_key: str) -> Optional[Dict[str, Any]]:
    with _lock:
        return _snapshot_unlocked(job_key)


def list_ops_jobs() -> Dict[str, Any]:
    with _lock:
        items = [s for k in sorted(_jobs.keys()) if (s := _snapshot_unlocked(k)) is not None]
    active_count = sum(1 for item in items if item.get('running'))
    return {
        'active_count': active_count,
        'jobs': items,
        'runtime': get_registered_jobs(),
    }


def start_ops_job(
    job_key: str,
    label: str,
    fn: Callable[[], Any],
    *,
    is_async_fn: bool = False,
    stage: str = 'Running',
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
            'logs': [f'[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Started {label}'],
        }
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
            if isinstance(res, dict):
                if res.get('message'):
                    msg = str(res['message'])[:280]
                elif res.get('error') and not res.get('success', True):
                    raise RuntimeError(str(res['error']))
            with _lock:
                rec = _jobs.get(job_key)
                if rec is not None:
                    rec['state'] = 'completed'
                    rec['running'] = False
                    rec['stage'] = 'Completed'
                    rec['progress_pct'] = 100.0
                    rec['message'] = msg
                    rec['result'] = res if isinstance(res, (dict, list, str, int, float, bool)) or res is None else str(res)
                    rec['finished_at'] = _utc_iso()
                    rec['updated_at'] = rec['finished_at']
                    rec['elapsed_sec'] = elapsed
                    logs = rec.setdefault('logs', [])
                    logs.append(f'[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] Completed ({elapsed:.1f}s): {msg}')
                    if len(logs) > MAX_LOG_LINES:
                        del logs[:-MAX_LOG_LINES]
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
                    rec['message'] = f'{label} failed: {err_msg}'
                    rec['finished_at'] = _utc_iso()
                    rec['updated_at'] = rec['finished_at']
                    rec['elapsed_sec'] = elapsed
                    logs = rec.setdefault('logs', [])
                    logs.append(f'[{datetime.now(timezone.utc).strftime("%H:%M:%S")}] ERROR: {err_msg}')
                    if len(logs) > MAX_LOG_LINES:
                        del logs[:-MAX_LOG_LINES]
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
